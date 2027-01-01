"""Windows desktop controls, multi-monitor/fullscreen detection, clipboard, and app/folder/WhatsApp launchers."""

from __future__ import annotations

import base64
import ctypes
from ctypes import wintypes
import datetime
import difflib
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
import time
import urllib.parse
import webbrowser
from typing import Any, Callable, Optional

import win32api
import win32clipboard
import win32gui
import win32process


user32 = ctypes.windll.user32

SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79
MONITOR_DEFAULTTONEAREST = 2


class RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", RECT), ("rcWork", RECT), ("dwFlags", wintypes.DWORD)]


def get_virtual_desktop_bounds() -> tuple[int, int, int, int]:
    """Return (vx, vy, vw, vh) spanning all connected monitors."""
    try:
        vx = int(user32.GetSystemMetrics(SM_XVIRTUALSCREEN))
        vy = int(user32.GetSystemMetrics(SM_YVIRTUALSCREEN))
        vw = int(user32.GetSystemMetrics(SM_CXVIRTUALSCREEN))
        vh = int(user32.GetSystemMetrics(SM_CYVIRTUALSCREEN))
        if vw > 0 and vh > 0:
            return vx, vy, vw, vh
    except Exception:
        pass
    return 0, 0, int(user32.GetSystemMetrics(0)), int(user32.GetSystemMetrics(1))


def get_primary_work_area() -> tuple[int, int, int, int]:
    """Return primary monitor work area (left, top, right, bottom) excluding taskbar."""
    try:
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        hmon = user32.MonitorFromPoint(wintypes.POINT(10, 10), MONITOR_DEFAULTTONEAREST)
        if user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
            return mi.rcWork.left, mi.rcWork.top, mi.rcWork.right, mi.rcWork.bottom
    except Exception:
        pass
    return 0, 0, int(user32.GetSystemMetrics(0)), int(user32.GetSystemMetrics(1)) - 48


def is_fullscreen_app_active(own_hwnds: set[int]) -> bool:
    """Return True if a non-desktop foreground window covers its entire monitor (videos, games, slides)."""
    try:
        fg = win32gui.GetForegroundWindow()
        if not fg or fg in own_hwnds or not win32gui.IsWindowVisible(fg):
            return False
        cls = (win32gui.GetClassName(fg) or "").strip()
        title = (win32gui.GetWindowText(fg) or "").strip()
        if cls in ("Progman", "WorkerW", "Shell_TrayWnd", "Windows.UI.Core.CoreWindow"):
            return False
        if not title or title in ("Program Manager", "Windows Input Experience"):
            return False

        l, t, r, b = win32gui.GetWindowRect(fg)
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        hmon = user32.MonitorFromWindow(fg, MONITOR_DEFAULTTONEAREST)
        if not user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
            return False
        mr = mi.rcMonitor
        # Exact or overscan fullscreen coverage (excluding regular maximized windows which leave taskbar exposed)
        return (l <= mr.left and t <= mr.top and r >= mr.right and b >= mr.bottom)
    except Exception:
        return False


def discover_installed_shortcuts() -> dict[str, Path]:
    roots = [
        Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
        Path(os.environ.get("PROGRAMDATA", "C:/ProgramData")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
        Path.home() / "Desktop",
    ]
    found: dict[str, Path] = {}
    for root in roots:
        try:
            if not root.exists():
                continue
            for lnk in root.rglob("*.lnk"):
                try:
                    key = lnk.stem.lower().strip()
                    if key not in found:
                        found[key] = lnk
                except OSError:
                    continue
        except OSError:
            continue
    return found


def discover_apps_folder() -> dict[str, tuple[str, str]]:
    """Query Windows shell:AppsFolder for installed desktop & Store/UWP apps."""
    ps = (
        '[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; '
        '(New-Object -ComObject Shell.Application).NameSpace("shell:AppsFolder").Items() | '
        'ForEach-Object { $_.Name + "|" + $_.Path }'
    )
    enc = base64.b64encode(ps.encode("utf-16le")).decode("ascii")
    apps: dict[str, tuple[str, str]] = {}
    try:
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-EncodedCommand", enc],
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            encoding="utf-8",
            errors="replace",
            timeout=6,
        )
        for line in out.splitlines():
            if "|" not in line:
                continue
            name, app_id = line.split("|", 1)
            name, app_id = name.strip(), app_id.strip()
            if name and app_id:
                apps[name.lower()] = (name, app_id)
    except Exception:
        pass
    return apps


def find_and_open_folder(raw_query: str) -> Optional[str]:
    q = raw_query.lower().strip()
    for phrase in ("from this pc", "in this pc", "from laptop", "on laptop", "in laptop", "from my pc", "in my pc", "the ", "my "):
        q = q.replace(phrase, " ")
    q = re.sub(r"\bfolders?\b", " ", q).strip()
    q = " ".join(q.split())
    if not q:
        return None

    skip_dirs = {
        "windows", "program files", "program files (x86)", "programdata", "appdata",
        "$recycle.bin", "system volume information", "recovery", "perflogs",
        "node_modules", ".git", ".venv", "venv", "__pycache__", "site-packages",
        ".ssh", ".aws", ".gnupg", ".kube", ".azure", "credentials", "secrets",
    }
    roots: list[tuple[Path, int]] = [
        (Path.home() / "Desktop", 4),
        (Path.home() / "Documents", 4),
        (Path.home() / "Downloads", 4),
        (Path.home(), 3),
    ]
    for letter in ("D", "E", "F", "C"):
        drv = Path(f"{letter}:\\")
        if drv.exists():
            roots.append((drv, 5 if letter != "C" else 3))

    exact_match: Optional[Path] = None
    partial_match: Optional[Path] = None
    seen: set[str] = set()

    def walk_dir(base: Path, max_depth: int) -> None:
        nonlocal exact_match, partial_match
        stack: list[tuple[Path, int]] = [(base, 0)]
        while stack:
            cur, depth = stack.pop()
            key = str(cur).lower()
            if key in seen:
                continue
            seen.add(key)
            try:
                with os.scandir(cur) as it:
                    for entry in it:
                        if not entry.is_dir(follow_symlinks=False):
                            continue
                        low_name = entry.name.lower()
                        if low_name in skip_dirs or low_name.startswith("."):
                            continue
                        p = Path(entry.path)
                        if low_name == q:
                            exact_match = p
                            return
                        if partial_match is None and q in low_name:
                            partial_match = p
                        if depth + 1 < max_depth:
                            stack.append((p, depth + 1))
            except Exception:
                continue

    for root, max_d in roots:
        if root.exists():
            walk_dir(root, max_d)
            if exact_match is not None:
                break

    chosen = exact_match or partial_match
    if chosen is not None:
        subprocess.Popen(["explorer.exe", str(chosen)])
        return f"{chosen.name} ({chosen.parent.name or chosen.drive})"
    return None


def _sanitize_http_url(raw_url: str) -> Optional[str]:
    """Validate strictly http/https URLs with zero shell metacharacters, whitespace, or quotes."""
    cand = raw_url.strip()
    if any(ch in cand for ch in ('"', "'", "&", "|", ";", "`", "$", ">", "<", "^", "\n", "\r", " ")):
        return None
    parsed = urllib.parse.urlparse(cand)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        return None
    return cand


def _resolve_browser_exe(b_exe: str) -> Optional[str]:
    """Resolve browser executable cleanly on Windows without shell=True."""
    found = shutil.which(b_exe)
    if found:
        return found
    candidates = {
        "msedge": [
            Path(os.environ.get("PROGRAMFILES(X86)", "C:/Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe",
            Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "Microsoft/Edge/Application/msedge.exe",
        ],
        "chrome": [
            Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "Google/Chrome/Application/chrome.exe",
            Path(os.environ.get("PROGRAMFILES(X86)", "C:/Program Files (x86)")) / "Google/Chrome/Application/chrome.exe",
            Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe",
        ],
        "brave": [
            Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "BraveSoftware/Brave-Browser/Application/brave.exe",
            Path(os.environ.get("LOCALAPPDATA", "")) / "BraveSoftware/Brave-Browser/Application/brave.exe",
        ],
        "firefox": [
            Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "Mozilla Firefox/firefox.exe",
        ],
    }
    for p in candidates.get(b_exe, []):
        if p.exists():
            return str(p)
    return None


def open_site_in_browser(site_raw: str, browser_raw: str) -> Optional[str]:
    site = site_raw.lower().strip().rstrip(".!?")
    for prefix in ("the ", "my ", "website ", "site "):
        if site.startswith(prefix):
            site = site[len(prefix):].strip()

    browser = browser_raw.lower().strip().rstrip(".!?")
    browser_map = {
        "microsoft edge": ("msedge", "Microsoft Edge"),
        "edge": ("msedge", "Microsoft Edge"),
        "msedge": ("msedge", "Microsoft Edge"),
        "google chrome": ("chrome", "Google Chrome"),
        "chrome": ("chrome", "Google Chrome"),
        "brave": ("brave", "Brave"),
        "brave browser": ("brave", "Brave"),
        "firefox": ("firefox", "Firefox"),
    }
    b_tuple = browser_map.get(browser) or next((v for k, v in browser_map.items() if k in browser), None)
    if not b_tuple:
        return None

    site_urls = {
        "chatgpt": ("https://chatgpt.com", "ChatGPT"),
        "chat gpt": ("https://chatgpt.com", "ChatGPT"),
        "gpt": ("https://chatgpt.com", "ChatGPT"),
        "gemini": ("https://gemini.google.com", "Gemini"),
        "claude": ("https://claude.ai", "Claude"),
        "youtube": ("https://www.youtube.com", "YouTube"),
        "instagram": ("https://www.instagram.com", "Instagram"),
        "whatsapp": ("https://web.whatsapp.com", "WhatsApp"),
        "whatsapp web": ("https://web.whatsapp.com", "WhatsApp"),
        "gmail": ("https://mail.google.com", "Gmail"),
        "google": ("https://www.google.com", "Google"),
        "github": ("https://github.com", "GitHub"),
        "linkedin": ("https://www.linkedin.com", "LinkedIn"),
        "netflix": ("https://www.netflix.com", "Netflix"),
        "spotify": ("https://open.spotify.com", "Spotify"),
        "facebook": ("https://www.facebook.com", "Facebook"),
        "leetcode": ("https://leetcode.com", "LeetCode"),
        "codeforces": ("https://codeforces.com", "Codeforces"),
    }
    if site in site_urls:
        url, site_label = site_urls[site]
    elif "." in site and " " not in site and not any(c in site for c in ('"', "'", "&", "|", ";", "`", "$", ">", "<")):
        raw_u = site if site.startswith(("http://", "https://")) else f"https://{site}"
        safe_u = _sanitize_http_url(raw_u)
        if safe_u:
            url, site_label = safe_u, site
        else:
            url = f"https://www.google.com/search?q={urllib.parse.quote_plus(site)}"
            site_label = site
    else:
        url = f"https://www.google.com/search?q={urllib.parse.quote_plus(site)}"
        site_label = site

    b_exe, b_label = b_tuple
    exe_path = _resolve_browser_exe(b_exe)
    if exe_path:
        subprocess.Popen([exe_path, url], close_fds=True)
    else:
        webbrowser.open(url)
    return f"{site_label} in {b_label}"


def open_whatsapp_chat(contact_raw: str, contacts_mem: dict[str, Any], apps_cache: dict[str, tuple[str, str]], message_text: str = "") -> str:
    contact = contact_raw.strip().rstrip(".!?")
    for prefix in ("to ", "my friend ", "the "):
        if contact.lower().startswith(prefix):
            contact = contact[len(prefix):].strip()

    saved_num = contacts_mem.get(contact.lower())
    if saved_num:
        digits = re.sub(r"[^\d]", "", str(saved_num))
        url = f"whatsapp://send?phone={digits}"
        if message_text:
            url += f"&text={urllib.parse.quote(message_text)}"
        os.startfile(url)
        return f"Opening {contact.capitalize()}'s chat in WhatsApp!"

    wa_entry = apps_cache.get("whatsapp")
    if wa_entry:
        subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{wa_entry[1]}"])
    else:
        return "WhatsApp is not found on your laptop."

    def _focus_and_search() -> None:
        time.sleep(1.8)
        safe_name = re.sub(r"[+^%~()\[\]{}\r\n]", "", contact)[:64]
        safe_msg = re.sub(r"[+^%~()\[\]{}\r\n]", "", message_text)[:300]
        # Pass user text safely via Base64 so single quotes or PS syntax can never inject
        b64_name = base64.b64encode(safe_name.encode("utf-8")).decode("ascii")
        b64_msg = base64.b64encode(safe_msg.encode("utf-8")).decode("ascii")
        ps_lines = [
            "$ws = New-Object -ComObject WScript.Shell;",
            "for ($i=0; $i -lt 10; $i++) { if ($ws.AppActivate('WhatsApp')) { break }; Start-Sleep -Milliseconds 250 };",
            "Start-Sleep -Milliseconds 300;",
            "$ws.SendKeys('^f');",
            "Start-Sleep -Milliseconds 350;",
            "$ws.SendKeys('^a');",
            f"$n = [System.Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{b64_name}'));",
            "$ws.SendKeys($n);",
            "Start-Sleep -Milliseconds 750;",
            "$ws.SendKeys('{DOWN}');",
            "Start-Sleep -Milliseconds 150;",
            "$ws.SendKeys('{ENTER}');",
        ]
        if safe_msg:
            ps_lines.extend([
                "Start-Sleep -Milliseconds 350;",
                f"$m = [System.Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{b64_msg}'));",
                "$ws.SendKeys($m);",
            ])
        enc = base64.b64encode(" ".join(ps_lines).encode("utf-16le")).decode("ascii")
        subprocess.Popen(
            ["powershell", "-NoProfile", "-EncodedCommand", enc],
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )

    threading.Thread(target=_focus_and_search, daemon=True).start()
    return f"Opening {contact.capitalize()}'s chat in WhatsApp!"


def _normalize_app_text(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def score_app_match(query: str, cand: str) -> float:
    """Return a [0.0..1.0] confidence score matching an app query against a display/executable name."""
    q = _normalize_app_text(query)
    c = _normalize_app_text(cand)
    if not q or not c:
        return 0.0
    if q == c or q.replace(" ", "") == c.replace(" ", ""):
        return 1.0

    q_words = q.split()
    c_words = c.split()
    if all(w in c_words for w in q_words):
        extra = len(c_words) - len(q_words)
        if c.startswith(q + " ") and extra <= 1:
            return 0.92
        if extra <= 1:
            return 0.87
        return max(0.70, 0.84 - extra * 0.05)

    # Leading exact app name with trailing STT wake-word noise (e.g. "whatsapp <noise>")
    if len(c) >= 5 and len(q_words) > len(c_words) and q_words[:len(c_words)] == c_words and len(q_words) - len(c_words) <= 2:
        return 0.86

    # Strong prefix or fuzzy similarity only (never weak arbitrary 4-char substrings)
    seq = difflib.SequenceMatcher(None, q, c).ratio()
    pref = 0.74 if (len(q) >= 4 and len(q_words) == 1 and c_words[0].startswith(q)) else 0.0
    tok_overlap = len(set(q_words) & set(c_words)) / max(1, len(set(q_words) | set(c_words)))
    best = round(max(seq if seq >= 0.70 else 0.0, pref, tok_overlap * 0.82), 3)
    return best if best >= 0.62 else 0.0


def resolve_app_matches(
    target: str,
    apps_cache: dict[str, tuple[str, str]],
    shortcut_cache: dict[str, Path],
) -> tuple[str, list[tuple[float, str, Callable[[], None]]]]:
    """
    Resolve candidate launchers sorted by confidence.
    Returns (status, [(score, label, launcher_fn), ...]) where status is 'launch', 'confirm', or 'none'.
    """
    clean = target.lower().strip().rstrip(".!?")
    for prefix in ("the ", "my ", "an ", "a "):
        if clean.startswith(prefix):
            clean = clean[len(prefix):].strip()
    for phrase in ("on my laptop", "in my laptop", "on laptop", "in laptop", "on pc", "in pc", "desktop app", "app", "application", "software", "program", "for me", "please", "now"):
        if clean.endswith(" " + phrase):
            clean = clean[:-(len(phrase) + 1)].strip()
    if not clean:
        return "none", []

    local_aliases: dict[str, tuple[list[str], str]] = {
        "file manager": (["explorer.exe"], "File Manager"),
        "file explorer": (["explorer.exe"], "File Manager"),
        "explorer": (["explorer.exe"], "File Manager"),
        "files": (["explorer.exe"], "File Manager"),
        "my computer": (["explorer.exe"], "File Manager"),
        "this pc": (["explorer.exe"], "File Manager"),
        "chrome": ([_resolve_browser_exe("chrome") or "chrome"], "Google Chrome"),
        "google chrome": ([_resolve_browser_exe("chrome") or "chrome"], "Google Chrome"),
        "brave": ([_resolve_browser_exe("brave") or "brave"], "Brave"),
        "edge": ([_resolve_browser_exe("msedge") or "msedge"], "Microsoft Edge"),
        "microsoft edge": ([_resolve_browser_exe("msedge") or "msedge"], "Microsoft Edge"),
        "notepad": (["notepad.exe"], "Notepad"),
        "calculator": (["calc.exe"], "Calculator"),
        "calc": (["calc.exe"], "Calculator"),
        "paint": (["mspaint.exe"], "Paint"),
        "vs code": ([shutil.which("code") or "code.cmd"], "VS Code"),
        "vscode": ([shutil.which("code") or "code.cmd"], "VS Code"),
        "visual studio code": ([shutil.which("code") or "code.cmd"], "VS Code"),
        "cmd": (["cmd.exe"], "Command Prompt"),
        "command prompt": (["cmd.exe"], "Command Prompt"),
        "terminal": (["wt.exe"], "Windows Terminal"),
        "task manager": (["taskmgr.exe"], "Task Manager"),
    }
    if clean == "settings":
        return "launch", [(1.0, "Windows Settings", lambda: os.startfile("ms-settings:"))]
    if clean in local_aliases:
        argv, label = local_aliases[clean]
        return "launch", [(1.0, label, lambda a=argv: subprocess.Popen(a, close_fds=True))]

    if clean in ("antigravity", "anti gravity"):
        ag_exe = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "antigravity" / "Antigravity.exe"
        if ag_exe.exists():
            return "launch", [(1.0, "Antigravity", lambda p=str(ag_exe): subprocess.Popen([p], close_fds=True))]

    best_by_name: dict[str, tuple[float, str, Callable[[], None]]] = {}

    def _consider(label: str, score: float, launcher: Callable[[], None]) -> None:
        if score < 0.62:
            return
        k = _normalize_app_text(label)
        prev = best_by_name.get(k)
        if prev is None or score > prev[0]:
            best_by_name[k] = (score, label, launcher)

    for app_key, (disp_name, app_id) in apps_cache.items():
        sc = max(score_app_match(clean, app_key), score_app_match(clean, disp_name))
        if sc >= 0.62:
            def _launch_app(aid: str = app_id) -> None:
                if os.path.exists(aid):
                    os.startfile(aid)
                else:
                    subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{aid}"])
            _consider(disp_name, sc, _launch_app)

    for name, lnk in shortcut_cache.items():
        sc = max(score_app_match(clean, name), score_app_match(clean, lnk.stem))
        if sc >= 0.62:
            _consider(lnk.stem, sc, lambda p=str(lnk): os.startfile(p))

    local_progs = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs"
    if local_progs.exists():
        for exe in local_progs.rglob("*.exe"):
            stem = exe.stem.lower()
            if "uninstall" in stem or "update" in stem:
                continue
            sc = score_app_match(clean, stem)
            if sc >= 0.62:
                _consider(exe.stem, sc, lambda p=str(exe): subprocess.Popen([p], close_fds=True))

    ranked = sorted(best_by_name.values(), key=lambda x: (-x[0], len(x[1]), x[1].lower()))
    if ranked:
        top_score = ranked[0][0]
        # Ambiguous if runner-up is close or top score is below high-confidence threshold
        if len(ranked) > 1 and top_score < 1.0 and ranked[1][0] >= 0.72 and (top_score - ranked[1][0]) < 0.12:
            return "confirm", ranked[:4]
        if top_score < 0.85:
            return "confirm", ranked[:4]
        return "launch", [ranked[0]]

    web_only = {
        "youtube": ("https://www.youtube.com", "YouTube"),
        "instagram": ("https://www.instagram.com", "Instagram"),
        "google": ("https://www.google.com", "Google"),
        "gmail": ("https://mail.google.com", "Gmail"),
        "whatsapp web": ("https://web.whatsapp.com", "WhatsApp Web"),
    }
    if clean in web_only:
        url, label = web_only[clean]
        return "launch", [(1.0, label, lambda u=url: webbrowser.open(u))]
    return "none", []


def open_app_by_name(target: str, apps_cache: dict[str, tuple[str, str]], shortcut_cache: dict[str, Path]) -> Optional[str]:
    """Launch an installed app ONLY on high-confidence unique matches; ambiguous matches require explicit confirmation."""
    status, cands = resolve_app_matches(target, apps_cache, shortcut_cache)
    if status != "launch" or not cands:
        return None
    _, label, launcher = cands[0]
    try:
        launcher()
        return label
    except Exception:
        return None


def read_clipboard_text() -> str:
    """Explicit on-demand clipboard read (never called in background)."""
    try:
        win32clipboard.OpenClipboard()
        try:
            if win32clipboard.IsClipboardFormatAvailable(win32clipboard.CF_UNICODETEXT):
                return str(win32clipboard.GetClipboardData(win32clipboard.CF_UNICODETEXT) or "").strip()
        finally:
            win32clipboard.CloseClipboard()
    except Exception:
        pass
    return ""


def take_screenshot_now() -> tuple[bool, str]:
    """Capture an explicit user-triggered screenshot into Pictures/Screenshots cleanly."""
    try:
        from PIL import ImageGrab
        shots_dir = Path.home() / "Pictures" / "Screenshots"
        shots_dir.mkdir(parents=True, exist_ok=True)
        out_file = shots_dir / f"Mochi_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
        ImageGrab.grab().save(out_file)
        return True, str(out_file)
    except Exception as exc:
        return False, str(exc)


class ScreenRecorder:
    """Explicit opt-in local screen recorder saving MP4/AVI into Videos/MochiRecordings."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stop_evt = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.is_recording = False
        self.started_at = 0.0
        self.current_path: Optional[Path] = None
        self.last_saved_path: Optional[Path] = None

    @property
    def elapsed_seconds(self) -> float:
        return max(0.0, time.time() - self.started_at) if self.is_recording else 0.0

    def start(self, fps: float = 12.0, max_minutes: float = 10.0) -> Optional[Path]:
        with self._lock:
            if self.is_recording:
                return self.current_path
            try:
                import cv2
                import numpy as np
                from PIL import ImageGrab

                probe = ImageGrab.grab()
                w, h = probe.size
                rec_dir = Path.home() / "Videos" / "MochiRecordings"
                rec_dir.mkdir(parents=True, exist_ok=True)
                stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
                out_path = rec_dir / f"Mochi_Rec_{stamp}.mp4"
                writer = cv2.VideoWriter(str(out_path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
                if not writer.isOpened():
                    out_path = rec_dir / f"Mochi_Rec_{stamp}.avi"
                    writer = cv2.VideoWriter(str(out_path), cv2.VideoWriter_fourcc(*"XVID"), fps, (w, h))
                if not writer.isOpened():
                    return None
            except Exception:
                return None

            self._stop_evt.clear()
            self.is_recording = True
            self.started_at = time.time()
            self.current_path = out_path
            max_sec = max(10.0, max_minutes * 60.0)

            def _loop() -> None:
                frame_period = 1.0 / max(2.0, fps)
                try:
                    while not self._stop_evt.is_set() and (time.time() - self.started_at) < max_sec:
                        t0 = time.time()
                        try:
                            snap = ImageGrab.grab()
                            if snap.size != (w, h):
                                snap = snap.resize((w, h))
                            bgr = cv2.cvtColor(np.asarray(snap), cv2.COLOR_RGB2BGR)
                            writer.write(bgr)
                        except Exception:
                            pass
                        rem = frame_period - (time.time() - t0)
                        if rem > 0.002:
                            self._stop_evt.wait(rem)
                finally:
                    try:
                        writer.release()
                    except Exception:
                        pass
                    self.is_recording = False
                    self.last_saved_path = out_path

            self._thread = threading.Thread(target=_loop, daemon=True)
            self._thread.start()
            return out_path

    def stop(self) -> Optional[tuple[Path, float]]:
        thr: Optional[threading.Thread] = None
        dur = self.elapsed_seconds
        path = self.current_path
        with self._lock:
            if not self.is_recording and self._thread is None:
                return None
            self._stop_evt.set()
            thr = self._thread
        if thr is not None:
            thr.join(timeout=3.0)
        with self._lock:
            self._thread = None
            self.is_recording = False
        return (path, dur) if path is not None else None


def run_laptop_control(low: str) -> Optional[tuple[str, str]]:
    """Handle explicit voice laptop controls (volume, media, brightness, battery, on-demand screenshot)."""
    if any(p in low for p in ["volume up", "increase volume", "louder", "turn up volume"]):
        for _ in range(5):
            win32api.keybd_event(0xAF, 0, 0, 0)
            win32api.keybd_event(0xAF, 0, 2, 0)
        return "Turned the volume up!", "smile"

    if any(p in low for p in ["volume down", "decrease volume", "quieter", "lower volume", "turn down volume"]):
        for _ in range(5):
            win32api.keybd_event(0xAE, 0, 0, 0)
            win32api.keybd_event(0xAE, 0, 2, 0)
        return "Turned the volume down.", "smile"

    if any(p in low for p in ["unmute", "mute volume", "mute audio", "mute sound"]) or low == "mute":
        win32api.keybd_event(0xAD, 0, 0, 0)
        win32api.keybd_event(0xAD, 0, 2, 0)
        return "Toggled mute!", "smile"

    if any(p in low for p in ["pause music", "stop music", "play music", "resume music", "pause song", "play song"]):
        win32api.keybd_event(0xB3, 0, 0, 0)
        win32api.keybd_event(0xB3, 0, 2, 0)
        return "Toggled playback!", "smile"

    if any(p in low for p in ["next song", "next track", "skip song"]):
        win32api.keybd_event(0xB0, 0, 0, 0)
        win32api.keybd_event(0xB0, 0, 2, 0)
        return "Skipped to the next track!", "smile"

    if any(p in low for p in ["previous song", "previous track", "last song"]):
        win32api.keybd_event(0xB1, 0, 0, 0)
        win32api.keybd_event(0xB1, 0, 2, 0)
        return "Back to the previous track!", "smile"

    m_br = re.search(r"brightness\s+(?:to\s+)?(\d{1,3})\s*%?", low)
    if m_br or any(p in low for p in ["brightness up", "increase brightness", "brighter", "brightness down", "decrease brightness", "dim screen"]):
        if m_br:
            level = max(5, min(100, int(m_br.group(1))))
            ps = f"(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightnessMethods).WmiSetBrightness(1, {level})"
            msg = f"Set screen brightness to {level} percent!"
        elif any(p in low for p in ["up", "increase", "brighter"]):
            ps = "$b=(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightness).CurrentBrightness; (Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightnessMethods).WmiSetBrightness(1, [Math]::Min(100, $b+20))"
            msg = "Increased brightness!"
        else:
            ps = "$b=(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightness).CurrentBrightness; (Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightnessMethods).WmiSetBrightness(1, [Math]::Max(10, $b-20))"
            msg = "Lowered brightness."
        try:
            subprocess.Popen(["powershell", "-NoProfile", "-Command", ps], creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
            return msg, "smile"
        except Exception:
            pass

    if "battery" in low:
        pct, plugged = get_battery_status()
        if pct is not None:
            charging = "and plugged in" if plugged else "on battery"
            return f"Your battery is at {pct} percent {charging}.", "smile"
        return "Your laptop is running on AC power.", "smile"

    if any(p in low for p in ["take a screenshot", "take screenshot", "capture screen", "screenshot", "screen shot"]):
        ok, info = take_screenshot_now()
        if ok:
            return f"Snap! Saved your screenshot to Screenshots as {Path(info).name}.", "laugh"
        return "I tried taking a screenshot, but the screen capture was blocked.", "normal"

    return None


def get_battery_status() -> tuple[Optional[int], bool]:
    """Return (battery_percent_0_100_or_None, is_plugged_in) via Win32 GetSystemPowerStatus."""
    class SYSTEM_POWER_STATUS(ctypes.Structure):
        _fields_ = [
            ("ACLineStatus", ctypes.c_byte),
            ("BatteryFlag", ctypes.c_byte),
            ("BatteryLifePercent", ctypes.c_byte),
            ("SystemStatusFlag", ctypes.c_byte),
            ("BatteryLifeTime", ctypes.c_ulong),
            ("BatteryFullLifeTime", ctypes.c_ulong),
        ]

    try:
        sps = SYSTEM_POWER_STATUS()
        if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(sps)):
            plugged = sps.ACLineStatus == 1
            pct = int(sps.BatteryLifePercent) if 0 <= int(sps.BatteryLifePercent) <= 100 else None
            return pct, plugged
    except Exception:
        pass
    return None, True


def _get_process_exe_name(pid: int) -> str:
    """Resolve executable basename for a PID without spawning subprocesses."""
    try:
        hproc = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not hproc:
            return ""
        try:
            buf = ctypes.create_unicode_buffer(512)
            size = ctypes.c_ulong(len(buf))
            if ctypes.windll.kernel32.QueryFullProcessImageNameW(hproc, 0, buf, ctypes.byref(size)):
                return Path(buf.value).name.lower()
        finally:
            ctypes.windll.kernel32.CloseHandle(hproc)
    except Exception:
        pass
    return ""


def is_music_app_active() -> tuple[bool, str]:
    """Detect actively playing desktop/browser music windows cleanly (<1ms Win32 scan, zero audio capture)."""
    matched: list[str] = []

    def _cb(hwnd: int, _extra: int) -> bool:
        try:
            if not win32gui.IsWindowVisible(hwnd):
                return True
            title = (win32gui.GetWindowText(hwnd) or "").strip()
            if not title:
                return True
            low = title.lower()
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            exe = _get_process_exe_name(pid)
            if exe == "spotify.exe":
                if low not in ("spotify", "spotify free", "spotify premium", "spotify free - web player"):
                    matched.append(title)
                    return False
            elif exe in ("vlc.exe", "foobar2000.exe", "aimp.exe", "music.ui.exe", "applemusic.exe"):
                if " - vlc media player" in low or ("foobar2000" in low and low != "foobar2000") or exe != "vlc.exe":
                    matched.append(title)
                    return False
            elif any(tok in low for tok in ("youtube music", "spotify \u2013", "spotify - web player", "soundcloud", "apple music")):
                # Ignore idle home pages lacking track/artist separators
                if " - " in title or " | " in title or low.endswith("- youtube music"):
                    matched.append(title)
                    return False
        except Exception:
            pass
        return True

    try:
        win32gui.EnumWindows(_cb, 0)
    except Exception:
        pass
    return (bool(matched), matched[0] if matched else "")
