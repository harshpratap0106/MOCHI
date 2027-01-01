"""Mochi - World-Class Modular Voice & Desktop Bird Companion for Windows.

Architecture:
- Pure Win32 per-pixel alpha layered window (CreateWindowEx + UpdateLayeredWindow).
- Strict Finite State Machine (mood_fsm.PetState) + silent organic Mood Engine.
- Multi-monitor virtual desktop bounds, taskbar walking, and smart fullscreen auto-hide.
- Audio-reactive RMS lip sync + instant barge-in interruption + interactive mini-cards.
- Opt-in privacy controls and a Visual Memory Manager inside Settings.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import datetime
import difflib
import faulthandler
import math
import os
from pathlib import Path
import queue
import random
import re
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Any, Callable, Optional

from PIL import Image, ImageOps
import win32api
import win32con
import win32gui

from brain import CompanionBrain
from memory_store import SecretEncryptionError
from mood_fsm import MoodAndCareEngine, PetState
from pc_controls import (
    ScreenRecorder,
    discover_apps_folder,
    get_battery_status,
    get_primary_work_area,
    get_virtual_desktop_bounds,
    is_fullscreen_app_active,
    is_music_app_active,
    take_screenshot_now,
)
from sprite_builder import COLOR_THEMES
from voice_engine import BirdSFX, SpeechListener, SpeechSpeaker, VOICE_PROFILES, list_usable_microphones


def _resolve_writable_base_dir() -> Path:
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        try:
            probe = exe_dir / ".mochi_write_test"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink(missing_ok=True)
            return exe_dir
        except Exception:
            fallback = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "MochiCompanion"
            fallback.mkdir(parents=True, exist_ok=True)
            return fallback
    return Path(__file__).resolve().parent


RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
BASE_DIR = _resolve_writable_base_dir()
SPRITES_DIR = RESOURCE_DIR / "assets" / "sprites"
LOG_PATH = BASE_DIR / "app.log"
CRASH_PATH = BASE_DIR / "crash.log"


def log_msg(msg: str) -> None:
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%H:%M:%S')}] {msg}\n")
    except Exception:
        pass


WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOPMOST = 0x00000008
WS_EX_TOOLWINDOW = 0x00000080
ULW_ALPHA = 0x00000002
AC_SRC_OVER = 0x00
AC_SRC_ALPHA = 0x01
DIB_RGB_COLORS = 0
BI_RGB = 0
GA_ROOT = 2
HWND_TOPMOST = -1
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
WM_TRAYICON = win32con.WM_USER + 20
WM_HOTKEY = 0x0312
HOTKEY_SUMMON_ID = 1
MOD_CONTROL = 0x0002
MOD_NOREPEAT = 0x4000

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
kernel32 = ctypes.windll.kernel32
shell32 = ctypes.windll.shell32


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class SIZE(ctypes.Structure):
    _fields_ = [("cx", ctypes.c_long), ("cy", ctypes.c_long)]


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [
        ("BlendOp", ctypes.c_ubyte),
        ("BlendFlags", ctypes.c_ubyte),
        ("SourceConstantAlpha", ctypes.c_ubyte),
        ("AlphaFormat", ctypes.c_ubyte),
    ]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 3)]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("hWnd", wintypes.HWND),
        ("uID", wintypes.UINT),
        ("uFlags", wintypes.UINT),
        ("uCallbackMessage", wintypes.UINT),
        ("hIcon", wintypes.HICON),
        ("szTip", wintypes.WCHAR * 128),
        ("dwState", wintypes.DWORD),
        ("dwStateMask", wintypes.DWORD),
        ("szInfo", wintypes.WCHAR * 256),
        ("uVersion", wintypes.UINT),
        ("szInfoTitle", wintypes.WCHAR * 64),
        ("dwInfoFlags", wintypes.DWORD),
    ]


user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetAncestor.restype = wintypes.HWND
user32.GetDC.argtypes = [wintypes.HWND]
user32.GetDC.restype = wintypes.HDC
user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
user32.ReleaseDC.restype = ctypes.c_int
user32.LoadImageW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT, ctypes.c_int, ctypes.c_int, wintypes.UINT]
user32.LoadImageW.restype = wintypes.HICON
user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
user32.RegisterHotKey.restype = wintypes.BOOL
user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
user32.UnregisterHotKey.restype = wintypes.BOOL
gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
gdi32.CreateCompatibleDC.restype = wintypes.HDC
gdi32.DeleteDC.argtypes = [wintypes.HDC]
gdi32.DeleteDC.restype = wintypes.BOOL
gdi32.CreateDIBSection.argtypes = [wintypes.HDC, ctypes.POINTER(BITMAPINFO), wintypes.UINT, ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD]
gdi32.CreateDIBSection.restype = wintypes.HBITMAP
gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
gdi32.SelectObject.restype = wintypes.HGDIOBJ
gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
gdi32.DeleteObject.restype = wintypes.BOOL
user32.UpdateLayeredWindow.argtypes = [
    wintypes.HWND, wintypes.HDC, ctypes.POINTER(POINT), ctypes.POINTER(SIZE),
    wintypes.HDC, ctypes.POINTER(POINT), wintypes.COLORREF, ctypes.POINTER(BLENDFUNCTION), wintypes.DWORD
]
user32.UpdateLayeredWindow.restype = wintypes.BOOL
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
user32.SetWindowPos.restype = wintypes.BOOL
user32.DestroyIcon.argtypes = [wintypes.HICON]
user32.DestroyIcon.restype = wintypes.BOOL
user32.GetThreadDesktop.argtypes = [wintypes.DWORD]
user32.GetThreadDesktop.restype = wintypes.HANDLE
user32.GetUserObjectInformationW.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
user32.GetUserObjectInformationW.restype = wintypes.BOOL
shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
shell32.Shell_NotifyIconW.restype = wintypes.BOOL
kernel32.GetCurrentThreadId.argtypes = []
kernel32.GetCurrentThreadId.restype = wintypes.DWORD
kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.CreateMutexW.restype = wintypes.HANDLE
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL
kernel32.GetLastError.argtypes = []
kernel32.GetLastError.restype = wintypes.DWORD
kernel32.SetLastError.argtypes = [wintypes.DWORD]
kernel32.SetLastError.restype = None


def pil_to_premul_bgra(im: Image.Image) -> tuple[bytes, int, int]:
    rgba = im.convert("RGBA")
    w, h = rgba.size
    raw = bytearray(rgba.tobytes("raw", "BGRA"))
    for i in range(0, len(raw), 4):
        a = raw[i + 3]
        if a == 0:
            raw[i] = 0
            raw[i + 1] = 0
            raw[i + 2] = 0
        elif a < 255:
            raw[i] = (raw[i] * a) // 255
            raw[i + 1] = (raw[i + 1] * a) // 255
            raw[i + 2] = (raw[i + 2] * a) // 255
    return bytes(raw), w, h


def get_startup_shortcut_path() -> Path:
    appdata = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    return appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "Mochi Bird.lnk"


def set_windows_startup(enable: bool) -> bool:
    lnk = get_startup_shortcut_path()
    if not enable:
        if lnk.exists():
            lnk.unlink()
        return False
    if not lnk.parent.exists():
        lnk.parent.mkdir(parents=True, exist_ok=True)
    if getattr(sys, "frozen", False):
        target_exe = Path(sys.executable).resolve()
        arg_str = ""
    else:
        pythonw = Path(sys.executable).with_name("pythonw.exe")
        if not pythonw.exists():
            pythonw = Path(sys.executable)
        target_exe = pythonw
        arg_str = f'`"{BASE_DIR / "app.py"}`"'
    icon_path = SPRITES_DIR / "bird.ico"
    ps = (
        f'$ws = New-Object -ComObject WScript.Shell; '
        f'$sc = $ws.CreateShortcut("{lnk}"); '
        f'$sc.TargetPath = "{target_exe}"; '
        f'$sc.Arguments = "{arg_str}"; '
        f'$sc.WorkingDirectory = "{BASE_DIR}"; '
        f'$sc.IconLocation = "{icon_path}"; '
        f'$sc.Description = "Mochi - Live Baby Bird Companion"; '
        f'$sc.Save()'
    )
    subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
        creationflags=subprocess.CREATE_NO_WINDOW,
        check=True,
    )
    return True


def get_current_desktop_name() -> str:
    try:
        h = user32.GetThreadDesktop(kernel32.GetCurrentThreadId())
        buf = ctypes.create_unicode_buffer(128)
        need = wintypes.DWORD()
        user32.GetUserObjectInformationW(h, 2, buf, 256, ctypes.byref(need))
        return buf.value or "Default"
    except Exception:
        return "Default"


class BirdCompanionApp:
    """Main desktop companion orchestrating FSM, sprites, voice lip-sync, mini-cards, and Windows integration."""

    def __init__(self) -> None:
        self._quitting = False
        self._tray_hicon: Optional[int] = None
        self._ui_queue: queue.Queue[Callable[[], None]] = queue.Queue()

        self.brain = CompanionBrain(BASE_DIR)
        if str(self.brain.config.get("voice_style", "natural")) not in VOICE_PROFILES:
            self.brain.config["voice_style"] = "natural"
            self.brain.save_config()
        self.fsm = MoodAndCareEngine(self.brain.memory)

        self.talk_rms = 0.0
        self.speaker = SpeechSpeaker(
            on_talk_start=lambda: self._post_ui(self._on_talk_start),
            on_talk_end=lambda: self._post_ui(self._on_talk_end),
            on_talk_level=self._on_talk_level,
            voice_style=str(self.brain.config.get("voice_style", "natural")),
        )
        self.listener = SpeechListener(
            primary_mic=str(self.brain.config.get("primary_mic", "auto")),
            backup_mic=str(self.brain.config.get("backup_mic", "Microphone Array (Intel® Smart Sound Technology for Digital Microphones)")),
        )

        self.root = tk.Tk()
        self.root.title(f"{self.brain.bird_name} Companion")
        self.root.withdraw()

        self.sprites: dict[str, tuple[bytes, int, int]] = {}
        self.sprites_flipped: dict[str, tuple[bytes, int, int]] = {}
        self.berry_frames: list[tuple[bytes, int, int]] = []
        self.custom_props: dict[str, tuple[bytes, int, int]] = {}
        self.ball_sprite: Optional[tuple[bytes, int, int]] = None
        self.goal_sprite_right: Optional[tuple[bytes, int, int]] = None
        self.goal_sprite_left: Optional[tuple[bytes, int, int]] = None
        self._load_sprites()
        self._load_custom_props()

        # Multi-monitor virtual desktop bounds + primary work area
        self.vx, self.vy, self.vw, self.vh = get_virtual_desktop_bounds()
        self.screen_w = self.root.winfo_screenwidth()
        self.screen_h = self.root.winfo_screenheight()

        self.x = float(max(60, self.screen_w - self.sprite_w - 100))
        self.y = float(max(60, self.screen_h // 2 - self.sprite_h // 2))
        self.facing_left = False
        self.is_talking = False
        self.is_listening = False
        self.is_sleeping = False
        self.hidden_fullscreen = False
        self._explicit_listen_once = False
        self._restart_explicit = False
        self.last_heard_preview = ""
        self.listen_loop_active = bool(self.brain.config.get("always_listening", True)) and bool(self.brain.config.get("allow_mic", True))

        self.blink_until = 0.0
        self.next_blink_at = time.time() + random.uniform(2.5, 5.5)
        self.happy_until = 0.0
        self.smile_until = 0.0
        self.laugh_until = 0.0
        self.alert_until = 0.0
        self.sad_until = 0.0
        self.eat_until = 0.0
        self.heart_until = 0.0
        self.headphones_until = 0.0
        self.guitar_until = 0.0
        self.football_until = 0.0
        self.water_until = 0.0
        self.sneeze_until = 0.0
        self.stretch_until = 0.0
        self.spin_until = 0.0
        self.back_until = 0.0
        self.curious_until = 0.0
        self.wave_until = 0.0

        self.pomodoro_end_at: Optional[float] = None
        self._manual_wake_until = 0.0
        self._night_slept_date = ""
        self.frame_tick = 0

        # Flight & physics
        self.flying = False
        self.fly_start = (self.x, self.y)
        self.fly_target = (self.x, self.y)
        self.fly_t = 0.0
        self.fly_duration = 1.4
        self.fling_active = False
        self.taskbar_walk_until = 0.0
        self.taskbar_walk_dir = 1.0
        self.vx_vel = 0.0
        self.vy_vel = 0.0
        self.last_manual_drag = 0.0
        self.last_auto_fly = time.time()
        self.last_perched_hwnd = 0
        self.last_distraction_warn: dict[int, float] = {}
        self._poke_times: list[float] = []

        self._dragging = False
        self._drag_start_cursor = (0, 0)
        self._drag_start_pos = (0.0, 0.0)
        self._drag_prev_sample = (0, 0, 0.0)
        self._drag_vel = (0.0, 0.0)
        self._drag_moved = False
        self._pending_click_at: Optional[float] = None

        self.hwnd = self._create_bird_window()
        self.berry_hwnd = win32gui.CreateWindowEx(
            WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOPMOST | WS_EX_TOOLWINDOW,
            "STATIC", "", win32con.WS_POPUP, 0, 0, 78, 78, 0, 0, win32api.GetModuleHandle(None), None,
        )
        self.berry_active = False
        self._berry_after_ids: list[str] = []
        self.custom_prop_name = ""
        self.custom_prop_until = 0.0
        self.ball_hwnd = self._create_ball_window()
        self.goal_hwnd = win32gui.CreateWindowEx(
            WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOPMOST | WS_EX_TOOLWINDOW,
            "STATIC", "", win32con.WS_POPUP, 0, 0, 180, 130, 0, 0, win32api.GetModuleHandle(None), None,
        )
        self.fx_hwnd = win32gui.CreateWindowEx(
            WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOPMOST | WS_EX_TOOLWINDOW,
            "STATIC", "", win32con.WS_POPUP, 0, 0, 240, 220, 0, 0, win32api.GetModuleHandle(None), None,
        )
        self._particles: list[dict[str, Any]] = []
        self._fx_after_id: Optional[str] = None
        self._fx_origin = (0, 0)
        self._fx_size = (240, 220)
        self.ball_active = False
        self.ball_x = 0.0
        self.ball_y = 0.0
        self.ball_vx = 0.0
        self.ball_vy = 0.0
        self.ball_streak = 0
        self.ball_goals = 0
        self.ball_last_touch = 0.0
        self.ball_last_mochi_kick = 0.0
        self.ball_goal_pause_until = 0.0
        self.ball_last_goal_at = 0.0
        self.goal_side = "right"
        self.goal_rect = (0, 0, 176, 126)
        self.ball_dragging = False
        self._ball_drag_start = (0, 0)
        self._ball_drag_prev = (0, 0, 0.0)
        self._ball_drag_vel = (0.0, 0.0)
        self._ball_drag_moved = False
        self._ball_drag_offset = (28, 28)
        self.ball_mochi_flying = False
        self.ball_throw_chase_until = 0.0
        self.ball_hud: Optional[tk.Toplevel] = None
        self.ball_hud_var: Optional[tk.StringVar] = None
        self._ball_after_id: Optional[str] = None
        self._last_music_check = 0.0
        self._last_battery_check = 0.0
        self._low_batt_warned = False
        self._music_headphones_active = False
        self.hotkey_ok = bool(user32.RegisterHotKey(self.hwnd, HOTKEY_SUMMON_ID, MOD_CONTROL | MOD_NOREPEAT, 0x4D))
        log_msg(f"Bird hwnd={hex(self.hwnd)} Ctrl+M_hotkey={self.hotkey_ok}")

        # UI Windows
        self.pill_win: Optional[tk.Toplevel] = None
        self.pill_visible = False
        self.pill_hide_after_id: Optional[str] = None
        self.card_win: Optional[tk.Toplevel] = None
        self.pomo_win: Optional[tk.Toplevel] = None
        self.pomo_var: Optional[tk.StringVar] = None
        self.recorder = ScreenRecorder()
        self.rec_win: Optional[tk.Toplevel] = None
        self.rec_var: Optional[tk.StringVar] = None
        self.command_win: Optional[tk.Toplevel] = None
        self.ctx_win: Optional[tk.Toplevel] = None
        self.settings_win: Optional[tk.Toplevel] = None

        self._build_subtitle_pill()
        self._install_tray_icon()

        self._render_sprite("idle_0")
        self._keep_topmost()

        threading.Thread(target=self._prewarm_apps, daemon=True).start()

        self.root.after(350, self._startup_greeting)
        self.root.after(33, self._tick_animation)
        self.root.after(650, self._watch_active_window)

    def _post_ui(self, fn: Callable[[], None]) -> None:
        if not getattr(self, "_quitting", False):
            self._ui_queue.put(fn)

    def _prewarm_apps(self) -> None:
        try:
            self.brain._apps_folder_cache = discover_apps_folder()
        except Exception:
            pass

    def _create_bird_window(self) -> int:
        hinst = win32api.GetModuleHandle(None)
        class_name = f"MochiBirdOverlay_{os.getpid()}"

        def wnd_proc(hwnd: int, msg: int, wparam: int, lparam: int) -> int:
            try:
                if msg == WM_HOTKEY and wparam == HOTKEY_SUMMON_ID:
                    self._post_ui(self.summon_center)
                    return 0

                if msg == win32con.WM_LBUTTONDOWN:
                    self.flying = False
                    self.fling_active = False
                    self.taskbar_walk_until = 0.0
                    self._dragging = True
                    self._drag_moved = False
                    cx, cy = win32gui.GetCursorPos()
                    self._drag_start_cursor = (cx, cy)
                    self._drag_prev_sample = (cx, cy, time.time())
                    self._drag_vel = (0.0, 0.0)
                    self._drag_start_pos = (self.x, self.y)
                    win32gui.SetCapture(hwnd)
                    return 0

                if msg == win32con.WM_MOUSEMOVE and self._dragging:
                    cx, cy = win32gui.GetCursorPos()
                    now_m = time.time()
                    dt = max(0.015, now_m - self._drag_prev_sample[2])
                    self._drag_vel = ((cx - self._drag_prev_sample[0]) / dt, (cy - self._drag_prev_sample[1]) / dt)
                    self._drag_prev_sample = (cx, cy, now_m)
                    dx = cx - self._drag_start_cursor[0]
                    dy = cy - self._drag_start_cursor[1]
                    if (abs(dx) > 6 or abs(dy) > 6) and not self._drag_moved:
                        self._drag_moved = True
                        if not self.is_sleeping:
                            BirdSFX.chirp_pickup()
                    # Multi-monitor virtual desktop bounds
                    self.x = max(float(self.vx), min(float(self.vx + self.vw - self.sprite_w), self._drag_start_pos[0] + dx))
                    self.y = max(float(self.vy), min(float(self.vy + self.vh - self.sprite_h), self._drag_start_pos[1] + dy))
                    self.last_manual_drag = now_m
                    self._post_ui(self._position_pill)
                    return 0

                if msg == win32con.WM_LBUTTONUP:
                    if self._dragging:
                        self._dragging = False
                        try:
                            win32gui.ReleaseCapture()
                        except Exception:
                            pass
                        if self._drag_moved:
                            vx, vy = self._drag_vel
                            speed = math.hypot(vx, vy)
                            if speed > 300.0 and not self.is_sleeping:
                                svx = max(-32.0, min(32.0, vx * 0.020))
                                svy = max(-32.0, min(32.0, vy * 0.020))
                                self._post_ui(lambda: self._launch_fling(svx, svy))
                            elif not self.is_sleeping:
                                BirdSFX.chirp_happy()
                        else:
                            self._pending_click_at = time.time() + 0.26
                    return 0

                if msg == win32con.WM_LBUTTONDBLCLK:
                    self._pending_click_at = None
                    self._dragging = False
                    try:
                        win32gui.ReleaseCapture()
                    except Exception:
                        pass
                    self._post_ui(self._open_quick_card)
                    return 0

                if msg == win32con.WM_RBUTTONUP:
                    rx, ry = win32gui.GetCursorPos()
                    self._post_ui(lambda: self._show_context_menu_at(rx, ry))
                    return 0

                if msg == WM_TRAYICON:
                    if lparam == win32con.WM_LBUTTONUP:
                        self._post_ui(self.summon_center)
                    elif lparam == win32con.WM_LBUTTONDBLCLK:
                        self._post_ui(self._open_quick_card)
                    elif lparam == win32con.WM_RBUTTONUP:
                        rx, ry = win32gui.GetCursorPos()
                        self._post_ui(lambda: self._show_context_menu_at(rx, ry))
                    return 0
            except Exception as exc:
                log_msg(f"wnd_proc error: {exc}")

            return win32gui.DefWindowProc(hwnd, msg, wparam, lparam)

        self._wnd_proc_ref = wnd_proc
        wc = win32gui.WNDCLASS()
        wc.style = win32con.CS_DBLCLKS
        wc.lpfnWndProc = self._wnd_proc_ref
        wc.hInstance = hinst
        wc.hCursor = win32gui.LoadCursor(0, win32con.IDC_HAND)
        wc.lpszClassName = class_name
        self._wnd_class_atom = win32gui.RegisterClass(wc)

        ex_style = WS_EX_LAYERED | WS_EX_TOPMOST | WS_EX_TOOLWINDOW
        style = win32con.WS_POPUP | win32con.WS_VISIBLE
        hwnd = win32gui.CreateWindowEx(
            ex_style, class_name, f"{self.brain.bird_name} Bird", style,
            int(self.x), int(self.y), self.sprite_w, self.sprite_h, 0, 0, hinst, None,
        )
        win32gui.ShowWindow(hwnd, win32con.SW_SHOWNOACTIVATE)
        return hwnd

    def _load_sprites(self) -> None:
        color = str(self.brain.config.get("bird_color", "blue")).lower()
        if color not in COLOR_THEMES:
            color = "blue"
        theme_dir = SPRITES_DIR / color
        if not theme_dir.exists():
            theme_dir = SPRITES_DIR / "blue"

        scale = max(0.55, min(1.6, float(self.brain.config.get("bird_scale", 1.0))))
        names = [
            "idle_0", "idle_1", "idle_2",
            "blink", "talk_1", "talk_2",
            "fly_0", "fly_1", "fly_2",
            "wave_0", "wave_1", "happy",
            "smile", "laugh", "curious", "alert",
            "sleep_0", "sleep_1", "sad", "study", "eat",
            "heart", "headphones", "guitar", "football", "water",
            "sneeze", "stretch", "back",
            "turn_0", "turn_1", "turn_2", "turn_3", "turn_4", "turn_5", "turn_6", "turn_7",
        ]
        self.sprites.clear()
        self.sprites_flipped.clear()
        for name in names:
            im = Image.open(theme_dir / f"{name}.png").convert("RGBA")
            if abs(scale - 1.0) > 0.02:
                im = im.resize((int(im.width * scale), int(im.height * scale)), Image.Resampling.LANCZOS)
            self.sprites[name] = pil_to_premul_bgra(im)
            self.sprites_flipped[name] = pil_to_premul_bgra(ImageOps.mirror(im))
        _, self.sprite_w, self.sprite_h = self.sprites["idle_0"]

        self.berry_frames.clear()
        berry_path = RESOURCE_DIR / "assets" / "berry.png"
        if berry_path.exists():
            b_im = Image.open(berry_path).convert("RGBA")
            for mul in (1.0, 0.72, 0.42):
                tw = max(16, int(round(b_im.width * scale * mul)))
                th = max(16, int(round(b_im.height * scale * mul)))
                fr = b_im.resize((tw, th), Image.Resampling.LANCZOS)
                self.berry_frames.append(pil_to_premul_bgra(fr))

        ball_path = RESOURCE_DIR / "assets" / "props" / "football.png"
        if ball_path.exists():
            f_im = Image.open(ball_path).convert("RGBA")
        else:
            from PIL import ImageDraw
            f_im = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
            d = ImageDraw.Draw(f_im)
            d.ellipse((4, 4, 59, 59), fill=(248, 250, 252, 255), outline=(15, 23, 42, 255), width=3)
            d.polygon([(32, 20), (42, 28), (38, 40), (26, 40), (22, 28)], fill=(15, 23, 42, 255))
        bw = max(44, int(round(56 * scale)))
        self.ball_sprite = pil_to_premul_bgra(f_im.resize((bw, bw), Image.Resampling.LANCZOS))

        g_im = self._build_goal_net_image(scale)
        self.goal_sprite_right = pil_to_premul_bgra(g_im)
        self.goal_sprite_left = pil_to_premul_bgra(ImageOps.mirror(g_im))

    def _build_goal_net_image(self, scale: float) -> Image.Image:
        """Render a crisp transparent 3D-perspective football ground goal net + turf strip."""
        from PIL import ImageDraw

        gw, gh = 180, 128
        im = Image.new("RGBA", (gw, gh), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)

        # Ground green football pitch strip + white goal-line chalk
        d.polygon([(8, gh - 14), (gw - 2, gh - 14), (gw - 2, gh - 2), (2, gh - 2)], fill=(22, 163, 74, 235))
        for sx in range(14, gw - 16, 36):
            d.rectangle((sx, gh - 14, sx + 18, gh - 3), fill=(21, 128, 61, 215))
        d.line([(18, gh - 12), (gw - 10, gh - 12)], fill=(255, 255, 255, 235), width=3)

        # Back shadow inside goal mouth
        d.polygon([(26, 26), (144, 14), (170, gh - 14), (56, gh - 14)], fill=(15, 23, 42, 65))

        # Back & top net nylon mesh (diagonal + grid cords)
        net_col = (241, 245, 249, 185)
        for t in range(0, 11):
            frac = t / 10.0
            # Back wall vertical & horizontal mesh
            bx = int(58 + frac * (166 - 58))
            tx = int(26 + frac * (142 - 26))
            d.line([(bx, gh - 14), (tx, 14 + int((1 - frac) * 10))], fill=net_col, width=1)
            by = int(26 + frac * (gh - 14 - 26))
            ry = int(14 + frac * (gh - 14 - 14))
            d.line([(26 + int(frac * 32), by), (142 + int(frac * 24), ry)], fill=net_col, width=1)
        # Side net mesh (near opening)
        for t in range(1, 8):
            frac = t / 7.0
            d.line([(26 + int(frac * 30), gh - 14), (26, int(26 + frac * (gh - 40)))], fill=net_col, width=1)

        # Back ground & depth bars
        d.line([(56, gh - 14), (168, gh - 14)], fill=(203, 213, 225, 245), width=4)
        d.line([(26, gh - 14), (56, gh - 14)], fill=(203, 213, 225, 245), width=4)
        d.line([(142, 14), (168, gh - 14)], fill=(203, 213, 225, 245), width=4)
        d.line([(26, 26), (56, 40)], fill=(226, 232, 240, 235), width=3)
        d.line([(56, 40), (56, gh - 14)], fill=(226, 232, 240, 220), width=3)

        # Front steel goal frame (left post, right post, crossbar) with dark outer rim for bright wallpapers
        for pts, w in (([(26, gh - 14), (26, 26), (142, 14), (142, gh - 14)], 7),):
            d.line(pts, fill=(15, 23, 42, 180), width=w + 2)
            d.line(pts, fill=(255, 255, 255, 255), width=w - 1)

        tw = max(120, int(round(gw * scale)))
        th = max(86, int(round(gh * scale)))
        return im.resize((tw, th), Image.Resampling.LANCZOS)

    def _load_custom_props(self) -> None:
        self.custom_props.clear()
        dirs = [BASE_DIR / "assets" / "custom_props"]
        if RESOURCE_DIR != BASE_DIR:
            dirs.append(RESOURCE_DIR / "assets" / "custom_props")
        scale = max(0.55, min(1.6, float(self.brain.config.get("bird_scale", 1.0))))
        max_side = max(44, int(round(62 * scale)))
        for p_dir in dirs:
            if not p_dir.exists():
                continue
            for png in sorted(p_dir.glob("*.png"))[:12]:
                if png.stem in self.custom_props:
                    continue
                try:
                    im = Image.open(png).convert("RGBA")
                    ratio = min(max_side / max(1, im.width), max_side / max(1, im.height))
                    nw = max(18, int(round(im.width * ratio)))
                    nh = max(18, int(round(im.height * ratio)))
                    self.custom_props[png.stem] = pil_to_premul_bgra(im.resize((nw, nh), Image.Resampling.LANCZOS))
                except Exception:
                    pass

    def _create_ball_window(self) -> int:
        hinst = win32api.GetModuleHandle(None)
        cls = f"MochiBallOverlay_{os.getpid()}"

        def ball_proc(hwnd: int, msg: int, wparam: int, lparam: int) -> int:
            try:
                if msg == win32con.WM_LBUTTONDOWN:
                    if not self.ball_active or time.time() < self.ball_goal_pause_until:
                        return 0
                    cx, cy = win32gui.GetCursorPos()
                    bw = self.ball_sprite[1] if self.ball_sprite else 56
                    bh = self.ball_sprite[2] if self.ball_sprite else 56
                    self.ball_dragging = True
                    self._ball_drag_moved = False
                    self._ball_drag_start = (cx, cy)
                    self._ball_drag_prev = (cx, cy, time.time())
                    self._ball_drag_vel = (0.0, 0.0)
                    self._ball_drag_offset = (int(cx - self.ball_x), int(cy - self.ball_y))
                    if not (0 <= self._ball_drag_offset[0] <= bw and 0 <= self._ball_drag_offset[1] <= bh):
                        self._ball_drag_offset = (bw // 2, bh // 2)
                    win32gui.SetCapture(hwnd)
                    return 0
                if msg == win32con.WM_MOUSEMOVE and self.ball_dragging:
                    cx, cy = win32gui.GetCursorPos()
                    now_m = time.time()
                    dt = max(0.014, now_m - self._ball_drag_prev[2])
                    raw_vx = (cx - self._ball_drag_prev[0]) / dt
                    raw_vy = (cy - self._ball_drag_prev[1]) / dt
                    self._ball_drag_vel = (
                        self._ball_drag_vel[0] * 0.35 + raw_vx * 0.65,
                        self._ball_drag_vel[1] * 0.35 + raw_vy * 0.65,
                    )
                    self._ball_drag_prev = (cx, cy, now_m)
                    if abs(cx - self._ball_drag_start[0]) > 5 or abs(cy - self._ball_drag_start[1]) > 5:
                        self._ball_drag_moved = True
                    wl, wt, wr, wb = get_primary_work_area()
                    bw = self.ball_sprite[1] if self.ball_sprite else 56
                    bh = self.ball_sprite[2] if self.ball_sprite else 56
                    self.ball_x = max(float(wl + 6), min(float(wr - bw - 6), float(cx - self._ball_drag_offset[0])))
                    self.ball_y = max(float(wt + 6), min(float(wb - bh - 6), float(cy - self._ball_drag_offset[1])))
                    self.ball_last_touch = now_m
                    return 0
                if msg == win32con.WM_LBUTTONUP and self.ball_dragging:
                    self.ball_dragging = False
                    try:
                        win32gui.ReleaseCapture()
                    except Exception:
                        pass
                    self._post_ui(self._on_ball_release)
                    return 0
                if msg in (win32con.WM_RBUTTONDOWN, win32con.WM_LBUTTONDBLCLK):
                    self._post_ui(self.stop_football_game)
                    return 0
            except Exception:
                pass
            return win32gui.DefWindowProc(hwnd, msg, wparam, lparam)

        self._ball_proc_ref = ball_proc
        wc = win32gui.WNDCLASS()
        wc.style = win32con.CS_DBLCLKS
        wc.lpfnWndProc = self._ball_proc_ref
        wc.hInstance = hinst
        wc.hCursor = win32gui.LoadCursor(0, win32con.IDC_HAND)
        wc.lpszClassName = cls
        self._ball_class_atom = win32gui.RegisterClass(wc)
        return win32gui.CreateWindowEx(
            WS_EX_LAYERED | WS_EX_TOPMOST | WS_EX_TOOLWINDOW,
            cls, "", win32con.WS_POPUP, 0, 0, 64, 64, 0, 0, hinst, None,
        )

    def _blit_layered(self, hwnd: int, buf: bytes, w: int, h: int, x: int, y: int) -> int:
        if self._quitting or not hwnd or w <= 0 or h <= 0 or not buf:
            return 0
        expected_bytes = int(w) * int(h) * 4
        if len(buf) != expected_bytes:
            log_msg(f"_blit_layered size mismatch: got={len(buf)} expected={expected_bytes} ({w}x{h})")
            if len(buf) < expected_bytes:
                return 0

        screen_dc = 0
        mem_dc = 0
        hbmp = 0
        old_bmp = 0
        try:
            screen_dc = user32.GetDC(None)
            if not screen_dc:
                return 0
            mem_dc = gdi32.CreateCompatibleDC(screen_dc)
            if not mem_dc:
                return 0

            bmi = BITMAPINFO()
            bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
            bmi.bmiHeader.biWidth = w
            bmi.bmiHeader.biHeight = -h
            bmi.bmiHeader.biPlanes = 1
            bmi.bmiHeader.biBitCount = 32
            bmi.bmiHeader.biCompression = BI_RGB

            bits_ptr = ctypes.c_void_p()
            hbmp = gdi32.CreateDIBSection(screen_dc, ctypes.byref(bmi), DIB_RGB_COLORS, ctypes.byref(bits_ptr), None, 0)
            if not hbmp or not bits_ptr.value:
                return 0

            old_bmp = gdi32.SelectObject(mem_dc, hbmp)
            ctypes.memmove(bits_ptr.value, buf, expected_bytes)

            pt_dst = POINT(int(x), int(y))
            sz = SIZE(w, h)
            pt_src = POINT(0, 0)
            blend = BLENDFUNCTION(AC_SRC_OVER, 0, 255, AC_SRC_ALPHA)

            kernel32.SetLastError(0)
            ok = user32.UpdateLayeredWindow(
                hwnd, screen_dc, ctypes.byref(pt_dst), ctypes.byref(sz),
                mem_dc, ctypes.byref(pt_src), 0, ctypes.byref(blend), ULW_ALPHA
            )
            return int(ok)
        except Exception as exc:
            log_msg(f"_blit_layered exception: {exc}")
            return 0
        finally:
            if mem_dc and old_bmp:
                gdi32.SelectObject(mem_dc, old_bmp)
            if hbmp:
                gdi32.DeleteObject(hbmp)
            if mem_dc:
                gdi32.DeleteDC(mem_dc)
            if screen_dc:
                user32.ReleaseDC(None, screen_dc)

    def _render_sprite(self, name: str) -> None:
        if self.hidden_fullscreen:
            return
        buf, w, h = (self.sprites_flipped if self.facing_left else self.sprites)[name]
        # Subtle syllable hop when speaking for realistic, lively delivery
        bob_y = -int(round(self.talk_rms * 5.0)) if self.is_talking else 0
        ok = self._blit_layered(self.hwnd, buf, w, h, int(self.x), int(self.y) + bob_y)
        if not getattr(self, "_logged_ulw", False):
            self._logged_ulw = True
            log_msg(f"First UpdateLayeredWindow ok={ok} err={ctypes.GetLastError()} pos=({int(self.x)},{int(self.y)}) size=({w},{h})")

    def _keep_topmost(self) -> None:
        if self.hidden_fullscreen:
            return
        user32.SetWindowPos(self.hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
        if self.berry_active or time.time() < self.custom_prop_until:
            user32.SetWindowPos(self.berry_hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
        if self.ball_active:
            user32.SetWindowPos(self.goal_hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
            user32.SetWindowPos(self.ball_hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
        if getattr(self, "_particles", None):
            user32.SetWindowPos(self.fx_hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
        for win in (self.pill_win, self.command_win, self.ctx_win, self.card_win, self.pomo_win, self.rec_win, self.ball_hud):
            if win is not None:
                try:
                    if win.winfo_exists() and win.state() != "withdrawn":
                        w_hwnd = user32.GetAncestor(win.winfo_id(), GA_ROOT) or win.winfo_id()
                        user32.SetWindowPos(w_hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
                except Exception:
                    pass

    def _install_tray_icon(self) -> None:
        try:
            color = str(self.brain.config.get("bird_color", "blue")).lower()
            ico_file = SPRITES_DIR / color / "bird.ico"
            if not ico_file.exists():
                ico_file = SPRITES_DIR / "bird.ico"
            hicon = user32.LoadImageW(None, str(ico_file), 1, 16, 16, 0x00000010)
            if hicon:
                nid = NOTIFYICONDATAW()
                nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
                nid.hWnd = self.hwnd
                nid.uID = 101
                nid.uFlags = 0x00000001 | 0x00000002 | 0x00000004
                nid.uCallbackMessage = WM_TRAYICON
                nid.hIcon = hicon
                mic_txt = "Mic ON" if self.brain.config.get("allow_mic", True) else "Mic OFF"
                nid.szTip = f"{self.brain.bird_name} ({mic_txt} | Ctrl+M)"
                shell32.Shell_NotifyIconW(0x00000000, ctypes.byref(nid))
                self._tray_nid = nid
                self._tray_hicon = int(hicon)
            else:
                self._tray_nid = None
        except Exception:
            self._tray_nid = None

    def _remove_tray_icon(self) -> None:
        if getattr(self, "_tray_nid", None) is not None:
            try:
                shell32.Shell_NotifyIconW(0x00000002, ctypes.byref(self._tray_nid))
            except Exception:
                pass
            self._tray_nid = None
        if getattr(self, "_tray_hicon", None):
            try:
                user32.DestroyIcon(self._tray_hicon)
            except Exception:
                pass
            self._tray_hicon = None

    def _build_subtitle_pill(self) -> None:
        win = tk.Toplevel(self.root)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.configure(bg="#FFFDF7")
        win.withdraw()
        self.pill_win = win

        card = tk.Frame(win, bg="#FFFDF7", padx=11, pady=6, highlightthickness=2, highlightbackground="#4CB8FF")
        card.pack(fill="both", expand=True)

        row = tk.Frame(card, bg="#FFFDF7")
        row.pack(fill="x")
        self.state_dot = tk.Label(row, text="●", font=("Segoe UI", 8), bg="#FFFDF7", fg="#38BDF8")
        self.state_dot.pack(side="left", padx=(0, 5))

        self.pill_var = tk.StringVar(value="")
        self.pill_lbl = tk.Label(
            row, textvariable=self.pill_var, font=("Segoe UI", 9, "bold"),
            bg="#FFFDF7", fg="#102A43", wraplength=255, justify="left"
        )
        self.pill_lbl.pack(side="left")
        self.pill_lbl.bind("<Button-1>", lambda e: self._hide_pill())

    def _show_pill(self, text: str, auto_hide_ms: int = 5500, dot_color: str = "#38BDF8") -> None:
        if self.hidden_fullscreen or not self.brain.config.get("show_subtitle_pill", True) or self.pill_win is None:
            return
        self.state_dot.configure(fg=dot_color)
        self.pill_var.set(text)
        self.pill_visible = True
        self._position_pill()
        self.pill_win.deiconify()
        self._keep_topmost()
        if self.pill_hide_after_id is not None:
            try:
                self.root.after_cancel(self.pill_hide_after_id)
            except Exception:
                pass
        if auto_hide_ms > 0:
            self.pill_hide_after_id = self.root.after(auto_hide_ms, self._hide_pill)

    def _hide_pill(self) -> None:
        self.pill_visible = False
        if self.pill_win is not None:
            self.pill_win.withdraw()

    def _position_pill(self) -> None:
        if not self.pill_visible or self.pill_win is None:
            return
        self.pill_win.update_idletasks()
        pw = max(140, self.pill_win.winfo_reqwidth())
        ph = max(34, self.pill_win.winfo_reqheight())
        px = int(self.x + (self.sprite_w - pw) / 2)
        px = max(self.vx + 12, min(self.vx + self.vw - pw - 12, px))
        py = int(self.y - ph - 6)
        if py < self.vy + 10:
            py = int(self.y + self.sprite_h + 6)
        self.pill_win.geometry(f"{pw}x{ph}+{px}+{py}")

    # --- Interactive Action Mini-Cards (Item 5) ---
    def _show_answer_card(self, title: str, body: str) -> None:
        if self.hidden_fullscreen:
            return
        if self.card_win is not None and self.card_win.winfo_exists():
            self.card_win.destroy()

        win = tk.Toplevel(self.root)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.configure(bg="#FFFDF7")
        self.card_win = win

        frame = tk.Frame(win, bg="#FFFDF7", padx=12, pady=10, highlightthickness=2, highlightbackground="#0EA5E9")
        frame.pack(fill="both", expand=True)
        hdr = tk.Frame(frame, bg="#FFFDF7")
        hdr.pack(fill="x", pady=(0, 5))
        tk.Label(hdr, text=title, font=("Segoe UI", 9, "bold"), bg="#FFFDF7", fg="#0369A1").pack(side="left")
        tk.Button(hdr, text="×", font=("Segoe UI", 9, "bold"), bg="#FFFDF7", fg="#64748B", relief="flat", command=win.destroy).pack(side="right")

        tk.Label(frame, text=body, font=("Segoe UI", 9), bg="#F0F9FF", fg="#0F172A", wraplength=270, justify="left", padx=8, pady=6).pack(fill="x", pady=(0, 7))

        btns = tk.Frame(frame, bg="#FFFDF7")
        btns.pack(fill="x")
        copy_btn = tk.Button(btns, text="📋 Copy Answer", font=("Segoe UI", 8, "bold"), bg="#0284C7", fg="white", relief="flat", padx=8, pady=3, cursor="hand2")

        def do_copy() -> None:
            self.root.clipboard_clear()
            self.root.clipboard_append(body)
            copy_btn.configure(text="Copied!", bg="#10B981")

        copy_btn.configure(command=do_copy)
        copy_btn.pack(side="left")
        tk.Button(btns, text="Dismiss", font=("Segoe UI", 8), bg="#E2E8F0", fg="#334155", relief="flat", padx=8, pady=3, command=win.destroy).pack(side="right")

        cx = max(20, min(self.screen_w - 320, int(self.x - 10)))
        cy = max(20, min(self.screen_h - 210, int(self.y + self.sprite_h + 48)))
        win.geometry(f"+{cx}+{cy}")
        self._keep_topmost()
        self.root.after(18000, lambda: win.destroy() if win.winfo_exists() else None)

    def _show_goals_card(self, goals: list[str]) -> None:
        if self.hidden_fullscreen or not goals:
            return
        if self.card_win is not None and self.card_win.winfo_exists():
            self.card_win.destroy()

        win = tk.Toplevel(self.root)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.configure(bg="#FFFDF7")
        self.card_win = win

        frame = tk.Frame(win, bg="#FFFDF7", padx=12, pady=10, highlightthickness=2, highlightbackground="#10B981")
        frame.pack(fill="both", expand=True)
        hdr = tk.Frame(frame, bg="#FFFDF7")
        hdr.pack(fill="x", pady=(0, 6))
        tk.Label(hdr, text="🎯 Your Goals", font=("Segoe UI", 9, "bold"), bg="#FFFDF7", fg="#047857").pack(side="left")
        tk.Button(hdr, text="×", font=("Segoe UI", 9, "bold"), bg="#FFFDF7", fg="#64748B", relief="flat", command=win.destroy).pack(side="right")

        for g in goals[:6]:
            var = tk.BooleanVar(value=False)
            tk.Checkbutton(frame, text=g, variable=var, font=("Segoe UI", 9), bg="#FFFDF7", fg="#1E293B", anchor="w").pack(fill="x")

        cx = max(20, min(self.screen_w - 300, int(self.x - 10)))
        cy = max(20, min(self.screen_h - 220, int(self.y + self.sprite_h + 48)))
        win.geometry(f"+{cx}+{cy}")
        self._keep_topmost()

    def _update_pomodoro_card(self) -> None:
        if self.pomodoro_end_at is None or self.hidden_fullscreen:
            if self.pomo_win is not None and self.pomo_win.winfo_exists():
                self.pomo_win.destroy()
                self.pomo_win = None
            return
        rem = max(0, int(self.pomodoro_end_at - time.time()))
        mm, ss = divmod(rem, 60)
        if self.pomo_win is None or not self.pomo_win.winfo_exists():
            win = tk.Toplevel(self.root)
            win.overrideredirect(True)
            win.attributes("-topmost", True)
            win.configure(bg="#EFF6FF")
            self.pomo_win = win
            box = tk.Frame(win, bg="#EFF6FF", padx=10, pady=5, highlightthickness=2, highlightbackground="#3B82F6")
            box.pack()
            self.pomo_var = tk.StringVar()
            tk.Label(box, textvariable=self.pomo_var, font=("Segoe UI", 9, "bold"), bg="#EFF6FF", fg="#1E3A8A").pack(side="left", padx=(0, 8))
            tk.Button(box, text="Stop", font=("Segoe UI", 8), bg="#DBEAFE", fg="#1E40AF", relief="flat", command=self.stop_pomodoro).pack(side="right")
            win.geometry(f"+{max(16, self.screen_w - 190)}+18")
        if self.pomo_var is not None:
            self.pomo_var.set(f"📚 {mm:02d}:{ss:02d}")

    def _update_rec_card(self) -> None:
        if not self.recorder.is_recording:
            if self.rec_win is not None and self.rec_win.winfo_exists():
                self.rec_win.destroy()
                self.rec_win = None
            return
        mm, ss = divmod(int(self.recorder.elapsed_seconds), 60)
        if self.rec_win is None or not self.rec_win.winfo_exists():
            win = tk.Toplevel(self.root)
            win.overrideredirect(True)
            win.attributes("-topmost", True)
            win.configure(bg="#450A0A")
            self.rec_win = win
            box = tk.Frame(win, bg="#450A0A", padx=10, pady=5, highlightthickness=2, highlightbackground="#EF4444")
            box.pack()
            self.rec_var = tk.StringVar()
            tk.Label(box, textvariable=self.rec_var, font=("Segoe UI", 9, "bold"), bg="#450A0A", fg="#FECACA").pack(side="left", padx=(0, 8))
            tk.Button(box, text="Stop", font=("Segoe UI", 8, "bold"), bg="#EF4444", fg="white", relief="flat", cursor="hand2", command=self.stop_screen_recording).pack(side="right")
            win.geometry(f"+{max(16, self.screen_w - 200)}+58")
        if self.rec_var is not None:
            dot = "🔴" if (self.frame_tick // 12) % 2 == 0 else "⭕"
            self.rec_var.set(f"{dot} REC {mm:02d}:{ss:02d}")

    def take_screenshot(self) -> None:
        ok, info = take_screenshot_now()
        if ok:
            BirdSFX.chirp_happy()
            self.laugh_until = time.time() + 2.2
            self._show_pill(f"📸 Saved screenshot: {Path(info).name}", auto_hide_ms=3500, dot_color="#10B981")
        else:
            self._show_pill("Screenshot could not be captured.", auto_hide_ms=3000, dot_color="#EF4444")

    def start_screen_recording(self) -> None:
        if self.recorder.is_recording:
            return
        out = self.recorder.start()
        if out is not None:
            self._update_rec_card()
            BirdSFX.chirp_happy()
            self._show_pill("🔴 Recording screen (click red REC badge to stop)", auto_hide_ms=3500, dot_color="#EF4444")
        else:
            self._show_pill("Could not start screen recording.", auto_hide_ms=3000, dot_color="#EF4444")

    def stop_screen_recording(self) -> None:
        res = self.recorder.stop()
        self._update_rec_card()
        if res is not None:
            path, dur = res
            BirdSFX.chirp_happy()
            self._show_pill(f"🎥 Saved {int(dur)}s video: {path.name}", auto_hide_ms=4200, dot_color="#10B981")

    def toggle_screen_recording(self) -> None:
        if self.recorder.is_recording:
            self.stop_screen_recording()
        else:
            self.start_screen_recording()

    # --- Startup, Sleep, Barge-In, Physics, Props ---
    def _startup_greeting(self) -> None:
        cx = self.screen_w * 0.52 - self.sprite_w / 2
        cy = self.screen_h * 0.38 - self.sprite_h / 2
        self.fly_to(cx, cy, duration=1.0)
        self.wave_until = time.time() + 4.2

        def _fetch_and_greet() -> None:
            if 5 <= datetime.datetime.now().hour < 12:
                msg = self.brain.get_morning_briefing()
            else:
                msg = self.brain.startup_greeting()
            self._post_ui(lambda: self._say(msg, mood="wave", chirp=True))

        threading.Thread(target=_fetch_and_greet, daemon=True).start()

    def summon_center(self) -> None:
        if self.hidden_fullscreen:
            return
        if self.speaker.is_speaking:
            self.barge_in()
            return
        if self.is_sleeping:
            self.wake_up()
            return
        self._keep_topmost()
        cx = self.screen_w * 0.5 - self.sprite_w / 2
        cy = self.screen_h * 0.42 - self.sprite_h / 2
        self.fly_to(cx, cy, duration=0.8)
        self.wave_until = time.time() + 3.0
        self._say(f"Hiii {self.brain.user_name}! Right here!", mood="wave", chirp=True)

    def barge_in(self) -> None:
        """Instant mid-sentence interruption: cut TTS and switch straight to listening."""
        self.speaker.stop_speaking()
        self.is_talking = False
        self.talk_rms = 0.0
        self.fsm.set_state(PetState.LISTENING)
        self._explicit_listen_once = True
        self._show_pill(f"Listening to {self.brain.user_name}...", auto_hide_ms=3000, dot_color="#22C55E")
        if not self.is_listening:
            self.start_voice_turn()

    def go_to_sleep(self) -> None:
        self.is_sleeping = True
        self.fsm.set_state(PetState.SLEEPING)
        self.flying = False
        self.fling_active = False
        self.taskbar_walk_until = 0.0
        self.listener.stop()
        self.speaker.stop_speaking()
        self.fsm.adjust_care(d_energy=+25)
        self.brain.save_memory()
        BirdSFX.chirp_sleep()
        _, _, wr, wb = get_primary_work_area()
        self.fly_to(wr - self.sprite_w - 30, wb - self.sprite_h - 6, duration=1.1)
        self._show_pill(f"{self.brain.bird_name} is sleeping... (double-click or Ctrl+M to wake)", auto_hide_ms=3500, dot_color="#818CF8")

    def wake_up(self) -> None:
        if not self.is_sleeping:
            return
        self.is_sleeping = False
        self.fsm.set_state(PetState.IDLE)
        self._manual_wake_until = time.time() + 1800.0
        self.wave_until = time.time() + 3.2
        self._say(f"Yawn! Good to be awake, {self.brain.user_name}!", mood="wave", chirp=True)

    def _hide_berry(self) -> None:
        for aid in self._berry_after_ids:
            try:
                self.root.after_cancel(aid)
            except Exception:
                pass
        self._berry_after_ids.clear()
        self.berry_active = False
        try:
            win32gui.ShowWindow(self.berry_hwnd, win32con.SW_HIDE)
        except Exception:
            pass

    def spawn_berry(self) -> None:
        if self.is_sleeping:
            self.wake_up()
        self.custom_prop_until = 0.0
        self._hide_berry()

        wl, wt, wr, wb = get_primary_work_area()
        bw = self.berry_frames[0][1] if self.berry_frames else 54
        bh = self.berry_frames[0][2] if self.berry_frames else 54

        # Spawn at a genuinely different, distant spot across the desktop so Mochi flies over to eat it
        min_x = wl + 45
        max_x = max(min_x + 40, wr - bw - 45)
        min_y = wt + 55
        max_y = max(min_y + 40, wb - bh - 55)
        min_dist = min(460.0, max(220.0, (wr - wl) * 0.34))
        best_bx, best_by, best_dist = min_x, min_y, -1.0
        for _ in range(18):
            cx = random.randint(min_x, max_x)
            cy = random.randint(min_y, max_y)
            d = math.hypot(cx - self.x, cy - self.y)
            if d >= min_dist:
                best_bx, best_by, best_dist = cx, cy, d
                break
            if d > best_dist:
                best_bx, best_by, best_dist = cx, cy, d
        bx, by = best_bx, best_by

        fly_dur = max(1.05, min(1.85, 0.75 + best_dist / 650.0))

        if self.berry_frames:
            self.berry_active = True
            win32gui.ShowWindow(self.berry_hwnd, win32con.SW_SHOWNOACTIVATE)
            buf, w, h = self.berry_frames[0]
            self._blit_layered(self.berry_hwnd, buf, w, h, bx, by)
            self._keep_topmost()

            start_t = time.time()

            def bob() -> None:
                if not self.berry_active or self.hidden_fullscreen:
                    return
                dt = time.time() - start_t
                if dt < fly_dur - 0.04:
                    dy = int(round(math.sin(dt * 10.0) * 5))
                    f_buf, fw, fh = self.berry_frames[0]
                    self._blit_layered(self.berry_hwnd, f_buf, fw, fh, bx, by + dy)
                    self._berry_after_ids.append(self.root.after(33, bob))

            self._berry_after_ids.append(self.root.after(33, bob))

        self.fly_to(max(wl + 10, bx + bw // 2 - self.sprite_w // 2), max(wt + 10, by + bh // 2 - self.sprite_h // 2), duration=fly_dur)

        def gobble(step: int = 0) -> None:
            if step == 0:
                self.eat_until = time.time() + 2.6
                self.fsm.adjust_care(d_energy=+18, d_happiness=+12)
                self.brain.save_memory()
                BirdSFX.chirp_happy()
                self.spawn_particles("crumbs", bx + bw * 0.5, by + bh * 0.5, count=14)
            idx = step + 1
            if self.berry_active and idx < len(self.berry_frames):
                f_buf, fw, fh = self.berry_frames[idx]
                cx = bx + (bw - fw) // 2
                cy = by + (bh - fh) // 2
                self._blit_layered(self.berry_hwnd, f_buf, fw, fh, cx, cy)
                self._berry_after_ids.append(self.root.after(95, lambda s=step + 1: gobble(s)))
            else:
                self._hide_berry()

        self._berry_after_ids.append(self.root.after(int(fly_dur * 1000) + 20, lambda: gobble(0)))

    def start_pomodoro(self, minutes: int = 25) -> None:
        self.pomodoro_end_at = time.time() + minutes * 60.0
        self.brain.memory["studying_mode"] = True
        self.brain.save_memory()
        self._update_pomodoro_card()
        self._show_pill(f"Study Timer: {minutes} min started!", auto_hide_ms=3500, dot_color="#3B82F6")

    def stop_pomodoro(self) -> None:
        self.pomodoro_end_at = None
        self.brain.memory["studying_mode"] = False
        self.brain.save_memory()
        self._update_pomodoro_card()

    def spawn_particles(
        self,
        kind: str = "sparkles",
        cx: Optional[float] = None,
        cy: Optional[float] = None,
        count: int = 14,
    ) -> None:
        """Spawn a click-through Win32 particle burst (hearts, confetti, crumbs, sparkles) around Mochi."""
        if getattr(self, "_quitting", False) or self.hidden_fullscreen:
            return
        fx_w, fx_h = self._fx_size
        target_cx = float(cx if cx is not None else self.x + self.sprite_w * 0.5)
        target_cy = float(cy if cy is not None else self.y + self.sprite_h * 0.42)
        ox = int(round(target_cx - fx_w * 0.5))
        oy = int(round(target_cy - fx_h * 0.5))
        self._fx_origin = (ox, oy)
        lx0, ly0 = fx_w * 0.5, fx_h * 0.5

        palettes = {
            "hearts": [(244, 63, 94), (251, 113, 133), (236, 72, 153), (249, 168, 212)],
            "confetti": [(56, 189, 248), (250, 204, 21), (244, 114, 182), (52, 211, 153), (167, 139, 250)],
            "crumbs": [(225, 29, 72), (190, 24, 93), (244, 63, 94), (101, 163, 13)],
            "sparkles": [(250, 204, 21), (56, 189, 248), (254, 240, 138), (255, 255, 255)],
        }
        cols = palettes.get(kind, palettes["sparkles"])
        for _ in range(min(28, max(4, count))):
            if len(self._particles) >= 40:
                self._particles.pop(0)
            if kind == "hearts":
                vx = random.uniform(-2.6, 2.6)
                vy = random.uniform(-4.4, -1.8)
                grav = -0.02
                mlife = random.randint(22, 34)
                sz = random.uniform(4.5, 7.0)
            elif kind == "confetti":
                ang = random.uniform(-math.pi * 0.92, -math.pi * 0.08)
                spd = random.uniform(2.8, 7.5)
                vx = math.cos(ang) * spd
                vy = math.sin(ang) * spd
                grav = 0.24
                mlife = random.randint(26, 40)
                sz = random.uniform(4.0, 7.0)
            elif kind == "crumbs":
                ang = random.uniform(0, math.tau)
                spd = random.uniform(2.0, 5.5)
                vx = math.cos(ang) * spd
                vy = math.sin(ang) * spd - 2.0
                grav = 0.30
                mlife = random.randint(15, 24)
                sz = random.uniform(3.0, 5.0)
            else:
                ang = random.uniform(0, math.tau)
                spd = random.uniform(1.6, 4.6)
                vx = math.cos(ang) * spd
                vy = math.sin(ang) * spd - 1.2
                grav = 0.05
                mlife = random.randint(18, 28)
                sz = random.uniform(4.0, 6.5)
            self._particles.append({
                "kind": kind,
                "x": lx0 + random.uniform(-16, 16),
                "y": ly0 + random.uniform(-12, 12),
                "vx": vx,
                "vy": vy,
                "g": grav,
                "sz": sz,
                "col": random.choice(cols),
                "life": mlife,
                "max_life": mlife,
                "phase": random.uniform(0, math.tau),
            })

        try:
            win32gui.ShowWindow(self.fx_hwnd, win32con.SW_SHOWNOACTIVATE)
        except Exception:
            pass
        if self._fx_after_id is None:
            self._tick_particles()

    def _tick_particles(self) -> None:
        self._fx_after_id = None
        if getattr(self, "_quitting", False) or self.hidden_fullscreen or not self._particles:
            self._particles.clear()
            try:
                win32gui.ShowWindow(self.fx_hwnd, win32con.SW_HIDE)
            except Exception:
                pass
            return

        from PIL import ImageDraw

        fx_w, fx_h = self._fx_size
        im = Image.new("RGBA", (fx_w, fx_h), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)

        kept: list[dict[str, Any]] = []
        for p in self._particles:
            p["life"] -= 1
            if p["life"] <= 0:
                continue
            p["vy"] += p["g"]
            p["vx"] *= 0.97
            p["x"] += p["vx"]
            p["y"] += p["vy"]
            if p["kind"] == "hearts":
                p["x"] += math.sin(p["phase"] + (p["max_life"] - p["life"]) * 0.25) * 0.65
            px, py = p["x"], p["y"]
            if not (4 <= px <= fx_w - 4 and 4 <= py <= fx_h - 4):
                continue
            kept.append(p)
            alpha = max(0, min(255, int(255 * (p["life"] / max(1, p["max_life"])))))
            r, g, b = p["col"]
            s = p["sz"]
            fill = (r, g, b, alpha)
            if p["kind"] == "hearts":
                hr = max(2, int(round(s * 0.48)))
                d.ellipse((px - s, py - hr, px, py + hr), fill=fill)
                d.ellipse((px, py - hr, px + s, py + hr), fill=fill)
                d.polygon([(px - s, py + 1), (px + s, py + 1), (px, py + s * 1.15)], fill=fill)
            elif p["kind"] == "confetti":
                tilt = math.sin(p["phase"] + p["life"] * 0.35) * s
                d.polygon([
                    (px - s * 0.7, py - s * 0.35),
                    (px + tilt * 0.6, py - s * 0.55),
                    (px + s * 0.7, py + s * 0.35),
                    (px - tilt * 0.6, py + s * 0.55),
                ], fill=fill)
            elif p["kind"] == "sparkles":
                d.polygon([(px, py - s * 1.25), (px + s * 0.4, py), (px, py + s * 1.25), (px - s * 0.4, py)], fill=fill)
                d.polygon([(px - s * 1.25, py), (px, py - s * 0.4), (px + s * 1.25, py), (px, py + s * 0.4)], fill=fill)
            else:
                d.ellipse((px - s, py - s, px + s, py + s), fill=fill)

        self._particles = kept
        if self._particles:
            buf, bw, bh = pil_to_premul_bgra(im)
            ox, oy = self._fx_origin
            self._blit_layered(self.fx_hwnd, buf, bw, bh, ox, oy)
            self._fx_after_id = self.root.after(33, self._tick_particles)
        else:
            try:
                win32gui.ShowWindow(self.fx_hwnd, win32con.SW_HIDE)
            except Exception:
                pass

    def show_custom_prop(self, name: str) -> None:
        """Display a user-supplied custom PNG sticker/prop next to Mochi for ~5.5 seconds."""
        self._load_custom_props()
        if name not in self.custom_props:
            return
        if self.is_sleeping:
            self.wake_up()
        self._hide_berry()
        now = time.time()
        self.custom_prop_name = name
        self.custom_prop_until = now + 5.5
        self.happy_until = max(self.happy_until, now + 5.0)
        BirdSFX.chirp_happy()
        self.spawn_particles("sparkles", count=12)
        win32gui.ShowWindow(self.berry_hwnd, win32con.SW_SHOWNOACTIVATE)
        self._keep_topmost()

    def _update_ball_hud(self, note: str = "") -> None:
        if not self.ball_active:
            if self.ball_hud is not None:
                try:
                    self.ball_hud.destroy()
                except Exception:
                    pass
                self.ball_hud = None
            return
        best = int(self.brain.memory.get("football_best_streak", 0))
        txt = f"⚽ GOALS: {self.ball_goals}   |   🔥 STREAK: {self.ball_streak}   |   🏆 BEST: {best}"
        if note:
            txt += f"   •   {note}"
        if self.ball_hud is None or not self.ball_hud.winfo_exists():
            win = tk.Toplevel(self.root)
            win.overrideredirect(True)
            win.attributes("-topmost", True)
            win.configure(bg="#10B981", padx=2, pady=2)
            row = tk.Frame(win, bg="#0F172A", padx=14, pady=7)
            row.pack()
            var = tk.StringVar(value=txt)
            lbl = tk.Label(row, textvariable=var, font=("Segoe UI", 10, "bold"), bg="#0F172A", fg="#F8FAFC")
            lbl.pack(side="left", padx=(0, 12))
            tk.Button(
                row, text="End Match ✕", font=("Segoe UI", 8, "bold"),
                bg="#1E293B", fg="#F8FAFC", activebackground="#EF4444", activeforeground="white",
                relief="flat", bd=0, padx=8, pady=2, cursor="hand2", command=self.stop_football_game,
            ).pack(side="right")
            self.ball_hud = win
            self.ball_hud_var = var
            self._bind_drag(win, row)
            self._bind_drag(win, lbl)
            win.update_idletasks()
            wl, wt, wr, _ = get_primary_work_area()
            win.geometry(f"+{max(wl + 12, (wl + wr) // 2 - win.winfo_reqwidth() // 2)}+{wt + 14}")
            win.deiconify()
            win.lift()
            try:
                w_hwnd = user32.GetAncestor(win.winfo_id(), GA_ROOT) or win.winfo_id()
                user32.SetWindowPos(w_hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
            except Exception:
                pass
        else:
            if self.ball_hud_var is not None:
                self.ball_hud_var.set(txt)
            self.ball_hud.update_idletasks()
            wl, wt, wr, _ = get_primary_work_area()
            self.ball_hud.geometry(f"+{max(wl + 12, (wl + wr) // 2 - self.ball_hud.winfo_reqwidth() // 2)}+{wt + 14}")
            try:
                w_hwnd = user32.GetAncestor(self.ball_hud.winfo_id(), GA_ROOT) or self.ball_hud.winfo_id()
                user32.SetWindowPos(w_hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
            except Exception:
                pass

    def _register_ball_hit(self, vx_kick: float, vy_kick: float = -12.6, note: str = "") -> None:
        now = time.time()
        self.ball_vy = vy_kick
        self.ball_vx = vx_kick
        self.ball_streak += 1
        self.ball_last_touch = now
        self.football_until = max(self.football_until, now + 6.0)
        best = int(self.brain.memory.get("football_best_streak", 0))
        if self.ball_streak > best:
            self.brain.memory["football_best_streak"] = self.ball_streak
            self.brain.save_memory()
            self.laugh_until = now + 2.0
            self.spawn_particles("confetti", count=16)
            note = "New Streak Record!"
        BirdSFX.chirp_happy()
        self._update_ball_hud(note)

    def _kick_ball_from_click(self) -> None:
        if not self.ball_active or time.time() < self.ball_goal_pause_until:
            return
        bw = self.ball_sprite[1] if self.ball_sprite else 56
        bcx = self.ball_x + bw * 0.5
        mcx = self.x + self.sprite_w * 0.5
        # Pass the ball cleanly in a playable arc back toward Mochi!
        vx = max(-11.5, min(11.5, (mcx - bcx) / 18.0))
        if abs(vx) < 2.2:
            vx = 4.0 if mcx >= bcx else -4.0
        self.ball_throw_chase_until = time.time() + 2.0
        self._register_ball_hit(vx, vy_kick=-12.8, note="Passed to Mochi!")

    def _on_ball_release(self) -> None:
        if not self.ball_active or time.time() < self.ball_goal_pause_until:
            return
        if not self._ball_drag_moved:
            self._kick_ball_from_click()
            return
        tvx, tvy = self._ball_drag_vel
        # Slow careful release? Give a gentle toss toward wherever user dropped it; fast swipe? Fling it!
        vx = max(-22.0, min(22.0, tvx * 0.026))
        vy = max(-19.0, min(16.0, tvy * 0.026))
        if abs(vx) < 1.8 and abs(vy) < 1.8:
            vy = -6.5
        self.ball_throw_chase_until = time.time() + 2.6
        self._register_ball_hit(vx, vy_kick=vy, note="Nice throw! Mochi is flying for it!")

    def _reset_ball_kickoff(self) -> None:
        wl, wt, wr, wb = get_primary_work_area()
        bw = self.ball_sprite[1] if self.ball_sprite else 56
        bh = self.ball_sprite[2] if self.ball_sprite else 56
        gx, _, gw, _ = self.goal_rect
        mid_x = (gx - 220) if self.goal_side == "right" else (gx + gw + 180)
        self.ball_x = float(max(wl + 60, min(wr - bw - 60, mid_x)))
        self.ball_y = float(max(wt + 60, wb - bh - 120))
        self.ball_vx = -4.0 if self.goal_side == "right" else 4.0
        self.ball_vy = -8.5
        self.ball_last_touch = time.time()

    def _tick_football(self) -> None:
        if not self.ball_active:
            return
        if self.hidden_fullscreen:
            try:
                win32gui.ShowWindow(self.ball_hwnd, win32con.SW_HIDE)
                win32gui.ShowWindow(self.goal_hwnd, win32con.SW_HIDE)
            except Exception:
                pass
            self._ball_after_id = self.root.after(200, self._tick_football)
            return

        now = time.time()
        if now - self.ball_last_touch > 45.0:
            self.stop_football_game()
            return

        wl, wt, wr, wb = get_primary_work_area()
        buf, bw, bh = self.ball_sprite or (b"", 56, 56)
        gx, gy, gw, gh = self.goal_rect

        # Hold ball cleanly inside goal net for 1.3s celebration, then drop fresh kickoff ball
        if self.ball_goal_pause_until > 0.0:
            if now < self.ball_goal_pause_until:
                self.ball_vy = min(self.ball_vy + 0.35, 3.0)
                self.ball_x = max(gx + 16.0, min(gx + gw - bw - 16.0, self.ball_x + self.ball_vx * 0.25))
                self.ball_y = min(wb - bh - 12.0, self.ball_y + self.ball_vy)
                if buf:
                    self._blit_layered(self.ball_hwnd, buf, bw, bh, int(self.ball_x), int(self.ball_y))
                self._ball_after_id = self.root.after(28, self._tick_football)
                return
            self.ball_goal_pause_until = 0.0
            self._reset_ball_kickoff()
            self._update_ball_hud("Kickoff! Click ball to pass")

        if self.ball_dragging:
            self.ball_last_touch = now
            self.football_until = max(self.football_until, now + 4.0)
        else:
            self.ball_vy += 0.56
            self.ball_vx *= 0.994
            self.ball_x += self.ball_vx
            self.ball_y += self.ball_vy

            if self.ball_x < wl + 10:
                self.ball_x = float(wl + 10)
                self.ball_vx = abs(self.ball_vx) * 0.85
            elif self.ball_x > wr - bw - 10:
                self.ball_x = float(wr - bw - 10)
                self.ball_vx = -abs(self.ball_vx) * 0.85
            if self.ball_y < wt + 10:
                self.ball_y = float(wt + 10)
                self.ball_vy = abs(self.ball_vy) * 0.76

        bcx, bcy = self.ball_x + bw * 0.5, self.ball_y + bh * 0.5
        mcx, mcy = self.x + self.sprite_w * 0.5, self.y + self.sprite_h * 0.5

        # Goal Net Mouth Scoring Check!
        mouth_x0 = gx + (28 if self.goal_side == "right" else 14)
        mouth_x1 = gx + gw - (14 if self.goal_side == "right" else 28)
        mouth_y0 = gy + 18
        mouth_y1 = gy + gh - 8
        if (not self.ball_dragging) and (now - self.ball_last_goal_at > 1.6) and (mouth_x0 <= bcx <= mouth_x1) and (mouth_y0 <= bcy <= mouth_y1):
            self.ball_last_goal_at = now
            self.ball_goal_pause_until = now + 1.4
            self.ball_goals += 1
            self.ball_streak += 1
            self.ball_last_touch = now
            self.brain.memory["football_total_goals"] = int(self.brain.memory.get("football_total_goals", 0)) + 1
            if self.ball_streak > int(self.brain.memory.get("football_best_streak", 0)):
                self.brain.memory["football_best_streak"] = self.ball_streak
            self.brain.save_memory()
            self.laugh_until = now + 2.8
            self.spin_until = now + 1.25
            self.vy_vel = -10.5
            self.fling_active = True
            BirdSFX.chirp_happy()
            self.spawn_particles("confetti", cx=gx + gw * 0.5, cy=gy + gh * 0.45, count=24)
            self._update_ball_hud("🎉 GOOOAAAL!!")
            self._show_pill(f"🎉 GOOOAL! Goals: {self.ball_goals} | Streak: {self.ball_streak}", auto_hide_ms=2600, dot_color="#10B981")
        elif (not self.ball_dragging) and (now - self.ball_last_mochi_kick > 0.42) and abs(bcx - mcx) < self.sprite_w * 0.64 and abs(bcy - mcy) < self.sprite_h * 0.72:
            self.ball_last_mochi_kick = now
            self.do_jump()
            # Every 2nd touch (or when aligned), Mochi shoots cleanly toward the Goal Net!
            goal_target_x = gx + gw * (0.58 if self.goal_side == "right" else 0.42)
            goal_target_y = gy + gh * 0.55
            if self.ball_streak >= 1 and (self.ball_streak % 2 == 1 or abs(bcx - goal_target_x) < 420):
                shot_vx = max(-15.5, min(15.5, (goal_target_x - bcx) / 20.0))
                shot_vy = max(-13.5, min(-8.5, (goal_target_y - bcy) / 14.0 - 4.8))
                self._register_ball_hit(shot_vx, vy_kick=shot_vy, note="Mochi shoots!! 🥅")
            else:
                pass_vx = max(-9.0, min(9.0, ((wl + wr) * 0.5 - bcx) / 22.0))
                self._register_ball_hit(pass_vx, vy_kick=-12.8, note="Mochi passed! Grab or click ball!")
        elif (not self.ball_dragging) and self.ball_y >= wb - bh - 6:
            self.ball_y = float(wb - bh - 6)
            if abs(self.ball_vy) > 3.2:
                self.ball_vy = -abs(self.ball_vy) * 0.72
            else:
                self.ball_vy = 0.0
                self.ball_vx *= 0.90
                if self.ball_streak > 0 and (now - self.ball_last_touch > 1.8):
                    self.ball_streak = 0
                    self._update_ball_hud("Ball stopped! Grab & throw or click ball")

        # Keep goal net rendered cleanly underneath the ball
        g_pack = self.goal_sprite_right if self.goal_side == "right" else self.goal_sprite_left
        if g_pack:
            self._blit_layered(self.goal_hwnd, g_pack[0], g_pack[1], g_pack[2], gx, gy)
        if buf:
            self._blit_layered(self.ball_hwnd, buf, bw, bh, int(self.ball_x), int(self.ball_y))
        self._keep_topmost()
        self._ball_after_id = self.root.after(28, self._tick_football)

    def start_football_game(self) -> None:
        if self.is_sleeping:
            self.wake_up()
        if self._ball_after_id is not None:
            try:
                self.root.after_cancel(self._ball_after_id)
            except Exception:
                pass
            self._ball_after_id = None

        wl, wt, wr, wb = get_primary_work_area()
        self.goal_side = "right" if (self.x + self.sprite_w * 0.5) < (wl + wr) * 0.62 else "left"
        g_pack = self.goal_sprite_right if self.goal_side == "right" else self.goal_sprite_left
        gw, gh = (g_pack[1], g_pack[2]) if g_pack else (180, 128)
        gx = (wr - gw - 24) if self.goal_side == "right" else (wl + 24)
        gy = wb - gh + 2
        self.goal_rect = (gx, gy, gw, gh)

        if g_pack:
            win32gui.ShowWindow(self.goal_hwnd, win32con.SW_SHOWNOACTIVATE)
            self._blit_layered(self.goal_hwnd, g_pack[0], gw, gh, gx, gy)

        bw = self.ball_sprite[1] if self.ball_sprite else 56
        bh = self.ball_sprite[2] if self.ball_sprite else 56
        self.ball_x = float(max(wl + 40, min(wr - bw - 40, int(self.x + self.sprite_w * 0.5 - bw * 0.5))))
        self.ball_y = float(max(wt + 40, int(self.y - bh - 34)))
        self.ball_vx = (3.8 if self.goal_side == "right" else -3.8)
        self.ball_vy = -10.5
        self.ball_streak = 0
        self.ball_goals = 0
        self.ball_last_touch = time.time()
        self.ball_last_mochi_kick = 0.0
        self.ball_goal_pause_until = 0.0
        self.ball_last_goal_at = 0.0
        self.ball_dragging = False
        self.ball_mochi_flying = False
        self.ball_throw_chase_until = 0.0
        self.ball_active = True
        self.football_until = time.time() + 10.0
        win32gui.ShowWindow(self.ball_hwnd, win32con.SW_SHOWNOACTIVATE)
        self._update_ball_hud("Click ball to pass to Mochi!")
        self._keep_topmost()
        self._tick_football()

    def stop_football_game(self) -> None:
        self.ball_active = False
        self.ball_dragging = False
        self.ball_mochi_flying = False
        try:
            win32gui.ReleaseCapture()
        except Exception:
            pass
        if self._ball_after_id is not None:
            try:
                self.root.after_cancel(self._ball_after_id)
            except Exception:
                pass
            self._ball_after_id = None
        for hw in (self.ball_hwnd, self.goal_hwnd):
            try:
                win32gui.ShowWindow(hw, win32con.SW_HIDE)
            except Exception:
                pass
        self._update_ball_hud()

    def _launch_fling(self, vx: float, vy: float) -> None:
        self.vx_vel = vx
        self.vy_vel = vy
        self.facing_left = self.vx_vel < 0
        self.fling_active = True
        self.fsm.adjust_care(d_happiness=+3, d_energy=-2)
        BirdSFX.chirp_wheee()

    def do_jump(self) -> None:
        if self.is_sleeping:
            self.wake_up()
        self.flying = False
        self.taskbar_walk_until = 0.0
        self.vx_vel = random.choice([-3.0, 3.0])
        self.vy_vel = -21.0
        self.fling_active = True
        self.laugh_until = time.time() + 2.0
        self.fsm.adjust_care(d_happiness=+5, d_energy=-3)
        BirdSFX.chirp_happy()

    def do_dance(self) -> None:
        if self.is_sleeping:
            self.wake_up()
        self.laugh_until = time.time() + 3.5
        self.fsm.adjust_care(d_happiness=+10, d_energy=-4)
        BirdSFX.chirp_happy()
        self.vy_vel = -14.0
        self.vx_vel = 5.5
        self.fling_active = True
        self.root.after(450, lambda: (setattr(self, "vx_vel", -6.0), setattr(self, "vy_vel", -14.0), setattr(self, "fling_active", True), BirdSFX.chirp_happy()))
        self.root.after(900, lambda: (setattr(self, "vx_vel", 4.0), setattr(self, "vy_vel", -14.0), setattr(self, "fling_active", True), BirdSFX.chirp_happy()))

    def _on_bird_clicked(self) -> None:
        if self.is_sleeping:
            self.wake_up()
            return
        if self.speaker.is_speaking:
            self.barge_in()
            return

        now = time.time()
        self._poke_times = [t for t in self._poke_times if now - t < 2.2]
        self._poke_times.append(now)

        if len(self._poke_times) >= 3:
            self._poke_times.clear()
            self.alert_until = now + 2.2
            self.fsm.adjust_care(d_happiness=-4)
            BirdSFX.chirp_angry()
            self.vy_vel = -12.0
            self.vx_vel = random.choice([-6.0, 6.0])
            self.fling_active = True
            self._show_pill("Hey! Watch the feathers!", auto_hide_ms=2500, dot_color="#EF4444")
            return

        BirdSFX.chirp_happy()
        self.smile_until = now + 2.5
        self.spawn_particles("hearts", count=8)
        self._start_explicit_listen()

    def _start_explicit_listen(self) -> None:
        if not self.brain.config.get("allow_mic", True):
            self._show_pill("Microphone is disabled in Settings.", auto_hide_ms=2500, dot_color="#94A3B8")
            return
        self._explicit_listen_once = True
        self.fsm.set_state(PetState.LISTENING)
        self._show_pill(f"Listening to {self.brain.user_name}...", auto_hide_ms=4000, dot_color="#22C55E")
        if self.is_listening:
            # Interrupt stale passive mic turn so a fresh 9.5s active turn starts immediately
            self._restart_explicit = True
            self.listener.stop()
        else:
            self.start_voice_turn()

    def _say(self, text: str, mood: str = "normal", chirp: bool = False) -> None:
        if not text:
            return
        self._show_pill(f"{self.brain.bird_name}: {text}", auto_hide_ms=max(4500, len(text) * 75), dot_color="#0EA5E9")
        now = time.time()
        if mood == "wave":
            self.wave_until = now + 3.2
        elif mood == "laugh":
            self.laugh_until = now + 3.0
        elif mood == "smile":
            self.smile_until = now + 3.4
        elif mood == "alert":
            self.alert_until = now + 4.2
        elif mood == "sad":
            self.sad_until = now + 4.5
        elif mood == "heart":
            self.heart_until = now + 4.8
            self.spawn_particles("hearts", count=14)
            self.fsm.adjust_care(d_happiness=+10)
        elif mood == "headphones":
            self.headphones_until = now + 7.5
            self.fsm.adjust_care(d_happiness=+6)
        elif mood == "guitar":
            self.guitar_until = now + 5.5
            self.fsm.adjust_care(d_happiness=+8)
        elif mood == "football":
            self.football_until = now + 5.0
            self.fsm.adjust_care(d_happiness=+8, d_energy=-4)
        elif mood == "water":
            self.water_until = now + 4.5
            self.fsm.adjust_care(d_energy=+6)
        elif mood == "spin":
            self.spin_until = now + 1.4
        elif mood == "back":
            self.back_until = now + 3.2
        elif mood == "study":
            self.smile_until = now + 2.5
        elif mood == "happy":
            self.happy_until = now + 2.4
        elif mood == "fly":
            self.fly_to_random()
        self.speaker.speak(text, chirp=chirp)

    def _on_talk_start(self) -> None:
        self.is_talking = True
        self.fsm.set_state(PetState.SPEAKING)
        self.listener.stop()

    def _on_talk_level(self, rms: float) -> None:
        self.talk_rms = rms

    def _on_talk_end(self) -> None:
        self.is_talking = False
        self.talk_rms = 0.0
        if not self.is_sleeping and not self.hidden_fullscreen:
            self.fsm.set_state(PetState.IDLE)
        if self.listen_loop_active and not self.is_sleeping and not self.hidden_fullscreen and self.brain.config.get("allow_mic", True):
            self.root.after(950, self.start_voice_turn)

    def start_voice_turn(self) -> None:
        if self.is_listening or self.is_talking or self.is_sleeping or self.hidden_fullscreen or not self.brain.config.get("allow_mic", True):
            return
        self.is_listening = True
        passive_wake = bool(self.brain.config.get("wake_word_only", True)) and not self._explicit_listen_once
        if not passive_wake:
            self.fsm.set_state(PetState.LISTENING)

        def on_heard() -> None:
            if not (bool(self.brain.config.get("wake_word_only", True)) and not self._explicit_listen_once):
                self._post_ui(lambda: (
                    setattr(self, "curious_until", time.time() + 2.0),
                    self._show_pill(f"Hearing {self.brain.user_name}...", auto_hide_ms=3000, dot_color="#22C55E"),
                ))

        def worker() -> None:
            pcm = self.listener.record_utterance(max_seconds=9.5, silence_seconds=1.15, on_speech_detected=on_heard)
            if pcm is None:
                self._post_ui(self._on_listen_silence)
                return
            if not (bool(self.brain.config.get("wake_word_only", True)) and not self._explicit_listen_once):
                self._post_ui(lambda: (self.fsm.set_state(PetState.THINKING), self._show_pill("Thinking...", auto_hide_ms=2500, dot_color="#F59E0B")))
            text, _ = self.listener.transcribe(pcm)
            self._post_ui(lambda: self._finish_voice(text))

        threading.Thread(target=worker, daemon=True).start()

    def _on_listen_silence(self) -> None:
        self.is_listening = False
        if self._restart_explicit:
            self._restart_explicit = False
            self._explicit_listen_once = True
            self.root.after(20, self.start_voice_turn)
            return
        if self._explicit_listen_once:
            self._explicit_listen_once = False
            self._show_pill("Did not catch voice — check mic or speak louder.", auto_hide_ms=2400, dot_color="#94A3B8")
        if not self.is_sleeping and not self.hidden_fullscreen:
            self.fsm.set_state(PetState.IDLE)
        if self.listen_loop_active and not self.is_talking and not self.is_sleeping and not self.hidden_fullscreen:
            self.root.after(350, self.start_voice_turn)

    def _finish_voice(self, text: Optional[str]) -> None:
        self.is_listening = False
        if self._restart_explicit:
            self._restart_explicit = False
            self._explicit_listen_once = True
            self.root.after(20, self.start_voice_turn)
            return
        explicit = self._explicit_listen_once
        self._explicit_listen_once = False
        if text:
            self.last_heard_preview = text
            if self.brain.config.get("log_transcripts", False):
                log_msg(f"Heard: {text}")
            last_said = (self.speaker.last_spoken_text or "").lower().strip()
            heard = text.lower().strip()
            if last_said and (time.time() - self.speaker.last_spoken_at) < 4.0:
                sim = difflib.SequenceMatcher(None, last_said, heard).ratio()
                if sim > 0.55 or (len(heard) > 8 and heard in last_said):
                    if self.listen_loop_active and not self.is_talking and not self.is_sleeping:
                        self.root.after(450, self.start_voice_turn)
                    return

            bname = self.brain.bird_name.lower()
            wake_aliases = {bname}
            if bname == "mochi":
                wake_aliases.update({"mochi", "mochy", "moti", "moche", "moschi", "moshi", "moci", "muchi", "machi", "marche", "mo ji"})
            has_wake = any(w in heard.split() or w in heard for w in wake_aliases)

            if self.brain.config.get("wake_word_only", True) and not explicit and not has_wake:
                self._show_pill(f'Heard "{text[:28]}" — say "Hey {self.brain.bird_name}"', auto_hide_ms=2200, dot_color="#94A3B8")
                self.fsm.set_state(PetState.IDLE)
                if self.listen_loop_active and not self.is_talking and not self.is_sleeping:
                    self.root.after(250, self.start_voice_turn)
                return

            alias_pat = "|".join(re.escape(a) for a in wake_aliases)
            cleaned = re.sub(rf"^(?:hey|hi|ok|okay|hello)?\s*(?:{alias_pat})[\s,:\.\-]+", "", text, flags=re.IGNORECASE).strip()
            cleaned = re.sub(rf"[\s,:\.\-]+(?:{alias_pat})$", "", cleaned, flags=re.IGNORECASE).strip()
            self.curious_until = time.time() + 1.2
            self._handle_user_message(cleaned or text)
        else:
            if explicit:
                self._show_pill("Heard audio, but could not recognize words.", auto_hide_ms=2200, dot_color="#94A3B8")
            self.fsm.set_state(PetState.IDLE)
            if self.listen_loop_active and not self.is_talking and not self.is_sleeping:
                self.root.after(350, self.start_voice_turn)

    def _handle_user_message(self, user_text: str) -> None:
        self.fsm.set_state(PetState.THINKING)

        def run_brain() -> None:
            def on_action(kind: str, payload: Any) -> None:
                if kind == "fly":
                    self._post_ui(self.fly_to_random)
                elif kind == "sleep":
                    self._post_ui(self.go_to_sleep)
                elif kind == "wake":
                    self._post_ui(self.wake_up)
                elif kind == "jump":
                    self._post_ui(self.do_jump)
                elif kind == "dance":
                    self._post_ui(self.do_dance)
                elif kind == "feed":
                    self._post_ui(self.spawn_berry)
                elif kind == "stop_talking":
                    self._post_ui(self.barge_in)
                elif kind == "answer_card":
                    title, body = payload
                    self._post_ui(lambda: self._show_answer_card(title, body))
                elif kind == "goals_card":
                    self._post_ui(lambda: self._show_goals_card(list(payload)))
                elif kind == "pomodoro_start":
                    self._post_ui(lambda: self.start_pomodoro(int(payload)))
                elif kind == "pomodoro_stop":
                    self._post_ui(self.stop_pomodoro)
                elif kind == "pomodoro_status":
                    def _report() -> None:
                        if self.pomodoro_end_at:
                            rem = max(1, int((self.pomodoro_end_at - time.time()) // 60) + 1)
                            self._say(f"About {rem} minutes left in your study session, {self.brain.user_name}!", mood="study")
                        else:
                            self._say("No study timer is running right now.", mood="normal")
                    self._post_ui(_report)
                elif kind == "heart":
                    self._post_ui(lambda: (setattr(self, "heart_until", time.time() + 4.8), BirdSFX.chirp_heart()))
                elif kind == "guitar":
                    self._post_ui(lambda: (setattr(self, "guitar_until", time.time() + 5.5), BirdSFX.chirp_guitar()))
                elif kind == "football":
                    self._post_ui(lambda: self._trigger_toy("football"))
                elif kind == "custom_prop":
                    self._post_ui(lambda p=str(payload): self.show_custom_prop(p))
                elif kind == "headphones":
                    self._post_ui(lambda: setattr(self, "headphones_until", time.time() + 7.5))
                elif kind == "water":
                    self._post_ui(lambda: setattr(self, "water_until", time.time() + 4.5))
                elif kind == "spin":
                    self._post_ui(lambda: (setattr(self, "spin_until", time.time() + 1.4), BirdSFX.chirp_happy()))
                elif kind == "show_back":
                    self._post_ui(lambda: (setattr(self, "back_until", time.time() + 3.2), BirdSFX.chirp_happy()))
                elif kind == "angry":
                    self._post_ui(lambda: (setattr(self, "alert_until", time.time() + 4.2), BirdSFX.chirp_angry()))
                elif kind == "sad":
                    self._post_ui(lambda: (setattr(self, "sad_until", time.time() + 4.5), BirdSFX.chirp_sleep()))
                elif kind == "laugh":
                    self._post_ui(lambda: (setattr(self, "laugh_until", time.time() + 3.5), BirdSFX.chirp_happy()))
                elif kind == "wave":
                    self._post_ui(lambda: setattr(self, "wave_until", time.time() + 3.0))
                elif kind == "color":
                    self._post_ui(self._reload_color_sprites)
                elif kind == "remind":
                    delay_ms, task = payload
                    self._post_ui(lambda: self.root.after(delay_ms, lambda: self._trigger_reminder(task)))
                elif kind == "screenshot":
                    self._post_ui(self.take_screenshot)
                elif kind == "screen_record_start":
                    self._post_ui(self.start_screen_recording)
                elif kind == "screen_record_stop":
                    self._post_ui(self.stop_screen_recording)

            reply_txt, mood = self.brain.reply(user_text, on_action=on_action)
            if self.brain.config.get("log_transcripts", False):
                log_msg(f"Reply ({mood}): {reply_txt}")
            if mood == "sleep" or not reply_txt:
                return
            self._post_ui(lambda: self._say(reply_txt, mood=mood, chirp=(mood in ("wave", "laugh"))))

        threading.Thread(target=run_brain, daemon=True).start()

    def _reload_color_sprites(self) -> None:
        self._load_sprites()
        self._remove_tray_icon()
        self._install_tray_icon()

    def _trigger_reminder(self, task: str) -> None:
        self.fly_to_random()
        self._say(f"Chirp chirp {self.brain.user_name}! Friendly reminder to {task}!", mood="wave", chirp=True)

    def fly_to(self, tx: float, ty: float, duration: float = 1.4) -> None:
        tx = max(float(self.vx + 10), min(float(self.vx + self.vw - self.sprite_w - 10), float(tx)))
        ty = max(float(self.vy + 10), min(float(self.vy + self.vh - self.sprite_h - 48), float(ty)))
        if abs(tx - self.x) < 12 and abs(ty - self.y) < 12:
            return
        self.facing_left = tx < self.x
        self.fly_start = (self.x, self.y)
        self.fly_target = (tx, ty)
        self.fly_t = 0.0
        self.fly_duration = max(0.65, duration)
        self.flying = True
        self.taskbar_walk_until = 0.0
        if not self.is_sleeping and not self.hidden_fullscreen:
            self.fsm.set_state(PetState.FLYING)

    def fly_to_random(self) -> None:
        tx = random.uniform(40, max(60, self.screen_w - self.sprite_w - 40))
        ty = random.uniform(35, max(80, self.screen_h - self.sprite_h - 90))
        self.fly_to(tx, ty, duration=random.uniform(1.1, 1.9))
        self.last_auto_fly = time.time()

    def _set_fullscreen_hidden(self, hide: bool) -> None:
        if hide == self.hidden_fullscreen:
            return
        self.hidden_fullscreen = hide
        if hide:
            self.fsm.set_state(PetState.HIDDEN_FULLSCREEN)
            self.listener.stop()
            win32gui.ShowWindow(self.hwnd, win32con.SW_HIDE)
            win32gui.ShowWindow(self.fx_hwnd, win32con.SW_HIDE)
            self._particles.clear()
            self._hide_berry()
            self._hide_pill()
            for w in (self.card_win, self.pomo_win, self.ctx_win, self.command_win):
                if w is not None and w.winfo_exists():
                    w.withdraw()
        else:
            win32gui.ShowWindow(self.hwnd, win32con.SW_SHOWNOACTIVATE)
            self.fsm.set_state(PetState.SLEEPING if self.is_sleeping else PetState.IDLE)
            self._keep_topmost()
            if self.pomo_win is not None and self.pomo_win.winfo_exists():
                self.pomo_win.deiconify()
            if self.listen_loop_active and not self.is_sleeping and not self.is_listening and self.brain.config.get("allow_mic", True):
                self.root.after(450, self.start_voice_turn)

    def _watch_active_window(self) -> None:
        if getattr(self, "_quitting", False):
            return
        try:
            now = time.time()
            own_hwnds = {self.hwnd, self.berry_hwnd, self.ball_hwnd, self.goal_hwnd, self.fx_hwnd}
            for win in (self.pill_win, self.command_win, self.ctx_win, self.settings_win, self.card_win, self.pomo_win, self.rec_win, self.ball_hud):
                if win is not None and win.winfo_exists():
                    own_hwnds.add(user32.GetAncestor(win.winfo_id(), GA_ROOT) or win.winfo_id())

            # Smart Fullscreen Auto-Hide (Item 1)
            if self.brain.config.get("auto_hide_fullscreen", True):
                fs = is_fullscreen_app_active(own_hwnds)
                if fs != self.hidden_fullscreen:
                    self._set_fullscreen_hidden(fs)

            self._update_rec_card()
            if not self.hidden_fullscreen:
                self._keep_topmost()
                self._update_pomodoro_card()

            # Pomodoro completion
            if self.pomodoro_end_at is not None and now >= self.pomodoro_end_at:
                self.pomodoro_end_at = None
                self.brain.memory["studying_mode"] = False
                self.brain.save_memory()
                self._update_pomodoro_card()
                self.do_dance()
                self.spawn_particles("confetti", count=22)
                self._say(f"Awesome job {self.brain.user_name}! Study time is up! Take a break, stretch, and drink some water!", mood="laugh", chirp=True)

            # Natural pet care decay (Happiness cools down when idle/ignored, Energy balances)
            busy_now = self.is_talking or self.ball_active or (now < max(self.guitar_until, self.headphones_until, self.eat_until))
            if self.fsm.tick_care_decay(now, is_sleeping=self.is_sleeping, busy=busy_now):
                self.brain.save_memory()

            # Daily recurring routines
            for task in self.brain.check_due_routines():
                self.fly_to_random()
                self._say(f"Daily reminder {self.brain.user_name}! Time to {task}!", mood="wave", chirp=True)

            # Opt-in Auto-Music Headphones Mode (every ~4s)
            if now - self._last_music_check >= 4.0:
                self._last_music_check = now
                if self.brain.config.get("auto_music_headphones", True) and not self.is_sleeping and not self.hidden_fullscreen:
                    playing, _ = is_music_app_active()
                    if playing:
                        self._music_headphones_active = True
                        if now >= max(self.guitar_until, self.football_until, self.water_until, self.eat_until):
                            self.headphones_until = max(self.headphones_until, now + 5.2)
                    elif self._music_headphones_active:
                        self._music_headphones_active = False

            # Low-Battery Alert (every ~15s)
            if now - self._last_battery_check >= 15.0:
                self._last_battery_check = now
                if self.brain.config.get("auto_battery_alert", True):
                    pct, plugged = get_battery_status()
                    if plugged or (pct is not None and pct >= 26):
                        self._low_batt_warned = False
                    elif not plugged and pct is not None and pct <= 20 and not self._low_batt_warned:
                        self._low_batt_warned = True
                        if not self.is_sleeping and not self.hidden_fullscreen:
                            self.alert_until = now + 4.5
                            BirdSFX.chirp_angry()
                            self._say(f"Psst {self.brain.user_name}! Battery is at {pct}% — plug in your charger soon!", mood="alert")

            # Late-night auto-sleep
            if self.brain.config.get("auto_night_sleep", True) and not self.is_sleeping and now > self._manual_wake_until:
                cur_dt = datetime.datetime.now()
                today_s = cur_dt.strftime("%Y-%m-%d")
                if ((cur_dt.hour == 23 and cur_dt.minute >= 30) or cur_dt.hour < 5) and self._night_slept_date != today_s:
                    self._night_slept_date = today_s
                    self._say(f"Getting late {self.brain.user_name}... yawning for sleep now. Night night!", mood="sad")
                    self.root.after(2200, self.go_to_sleep)

            # Self-healing mic watchdog
            if (
                self.listen_loop_active
                and self.brain.config.get("allow_mic", True)
                and not self.hidden_fullscreen
                and not self.is_sleeping
                and not self.is_listening
                and not self.is_talking
                and not self.speaker.is_speaking
                and (now - self.speaker.last_spoken_at) > 1.2
            ):
                self.start_voice_turn()

            fg_hwnd = win32gui.GetForegroundWindow()
            if not self.hidden_fullscreen and fg_hwnd and fg_hwnd not in own_hwnds and win32gui.IsWindowVisible(fg_hwnd):
                title = (win32gui.GetWindowText(fg_hwnd) or "").strip()
                if title and title not in ("Program Manager", "Windows Input Experience"):
                    self.brain.active_app_title = title

                    # Study/Coding 45-min focus streak hydration reminder (Item 7)
                    if self.fsm.update_coding_streak(title, bool(self.brain.memory.get("studying_mode", False)), now):
                        self._say(f"45 minutes of awesome focus, {self.brain.user_name}! Time for a quick sip of water!", mood="water", chirp=True)

                    warn = self.brain.check_distraction(title)
                    if warn and not self.is_sleeping and (now - self.last_distraction_warn.get(fg_hwnd, 0.0)) > 18.0:
                        self.last_distraction_warn[fg_hwnd] = now
                        rect = win32gui.GetWindowRect(fg_hwnd)
                        cx = max(20, min(self.screen_w - self.sprite_w - 20, (rect[0] + rect[2]) // 2 - self.sprite_w // 2))
                        cy = max(20, min(self.screen_h - self.sprite_h - 60, rect[1] + 90))
                        self.fly_to(cx, cy, duration=0.85)
                        self.alert_until = now + 4.5
                        BirdSFX.chirp_angry()
                        self._say(warn, mood="alert", chirp=False)
                    elif (
                        not self.is_sleeping
                        and self.brain.config.get("perch_on_apps", True)
                        and fg_hwnd != self.last_perched_hwnd
                        and (now - self.last_manual_drag) > 5.0
                    ):
                        rect = win32gui.GetWindowRect(fg_hwnd)
                        l, t, r, b = rect
                        if (r - l) > 320 and (b - t) > 220:
                            self.last_perched_hwnd = fg_hwnd
                            # Sit cleanly on the window's top border!
                            perch_x = min(self.vx + self.vw - self.sprite_w - 16, max(self.vx + 20, r - self.sprite_w - 170))
                            perch_y = max(self.vy + 4, t - self.sprite_h + 18)
                            if perch_y < self.vy + 6:
                                perch_y = t + 36
                            self.fly_to(perch_x, perch_y, duration=1.2)
        except Exception:
            pass
        self.root.after(650, self._watch_active_window)

    def _run_autonomous_behavior(self, now: float) -> None:
        if (
            self.hidden_fullscreen
            or self.is_sleeping
            or self.flying
            or self.fling_active
            or self.is_talking
            or self._dragging
            or now < self.wave_until
            or now < self.fsm.next_random_action
        ):
            return

        act = self.fsm.pick_autonomous_action(now)
        if act == "sneeze":
            self.sneeze_until = now + 0.85
            self.vy_vel = -8.0
            self.vx_vel = random.choice([-2.5, 2.5])
            self.fling_active = True
            BirdSFX.chirp_sneeze()
        elif act == "spin":
            self.spin_until = now + 1.25
            self.vy_vel = -8.0
            self.vx_vel = 0.0
            self.fling_active = True
            BirdSFX.chirp_happy()
        elif act == "fall":
            self.vx_vel = random.choice([-4.5, 4.5])
            self.vy_vel = 5.0
            self.fling_active = True
        elif act == "stretch":
            self.stretch_until = now + 1.4
        elif act == "curious_tilt":
            self.curious_until = now + 2.0
        elif act == "walk_taskbar":
            _, _, wr, wb = get_primary_work_area()
            target_y = wb - self.sprite_h + 4
            if abs(self.y - target_y) > 45:
                self.fly_to(random.uniform(80, max(120, wr - self.sprite_w - 80)), target_y, duration=1.1)
            else:
                self.taskbar_walk_until = now + 2.6
                self.taskbar_walk_dir = -1.0 if self.x > wr * 0.5 else 1.0
        elif act == "hop":
            try:
                mx, _ = win32gui.GetCursorPos()
                self.vx_vel = -4.0 if mx < self.x else 4.0
            except Exception:
                self.vx_vel = random.choice([-4.0, 4.0])
            self.vy_vel = -11.0
            self.fling_active = True
        elif act == "fly" and self.brain.config.get("auto_fly", True):
            self.fly_to_random()

    def _tick_animation(self) -> None:
        if getattr(self, "_quitting", False):
            return
        while True:
            try:
                fn = self._ui_queue.get_nowait()
                fn()
            except queue.Empty:
                break
            except Exception as exc:
                log_msg(f"UI queue callback error: {exc}")

        now = time.time()
        self.frame_tick += 1

        if self._pending_click_at is not None and now >= self._pending_click_at:
            self._pending_click_at = None
            self._on_bird_clicked()

        self._run_autonomous_behavior(now)

        self.ball_mochi_flying = False
        if self.fling_active:
            self.vy_vel += 1.35
            self.vx_vel *= 0.985
            self.x += self.vx_vel
            self.y += self.vy_vel
            min_x, min_y = float(self.vx + 10), float(self.vy + 10)
            max_x = float(self.vx + self.vw - self.sprite_w - 10)
            max_y = float(self.vy + self.vh - self.sprite_h - 48)
            if self.x < min_x:
                self.x = min_x
                self.vx_vel = abs(self.vx_vel) * 0.65
            elif self.x > max_x:
                self.x = max_x
                self.vx_vel = -abs(self.vx_vel) * 0.65
            if self.y < min_y:
                self.y = min_y
                self.vy_vel = abs(self.vy_vel) * 0.55
            elif self.y >= max_y:
                self.y = max_y
                if abs(self.vy_vel) > 4.5:
                    self.vy_vel = -abs(self.vy_vel) * 0.52
                else:
                    self.vy_vel = 0.0
                    self.vx_vel *= 0.72
                    if abs(self.vx_vel) < 0.8:
                        self.fling_active = False
                        self.facing_left = False
            self._position_pill()
        elif self.flying:
            self.fly_t += 0.033 / self.fly_duration
            if self.fly_t >= 1.0:
                self.x, self.y = self.fly_target
                self.flying = False
                self.facing_left = False
                if not self.is_sleeping and not self.hidden_fullscreen:
                    self.fsm.set_state(PetState.IDLE)
            else:
                u = self.fly_t
                ease = 3 * u * u - 2 * u * u * u
                arc = math.sin(u * math.pi) * -46.0
                self.x = self.fly_start[0] + (self.fly_target[0] - self.fly_start[0]) * ease
                self.y = self.fly_start[1] + (self.fly_target[1] - self.fly_start[1]) * ease + arc
                self.y = max(float(self.vy + 4), self.y)
            self._position_pill()
        elif self.ball_active and not self._dragging and not self.is_sleeping and now >= self.ball_goal_pause_until:
            wl, wt, wr, wb = get_primary_work_area()
            bw = self.ball_sprite[1] if self.ball_sprite else 56
            bh = self.ball_sprite[2] if self.ball_sprite else 56
            gx, _, gw, _ = self.goal_rect
            target_x = self.ball_x + bw * 0.5 - self.sprite_w * 0.5
            pitch_y = float(wb - self.sprite_h + 2)
            # Keep Mochi on the playing side of the goal line unless ball is high in the air
            if self.ball_y > wb - 170:
                if self.goal_side == "right":
                    target_x = min(target_x, gx - self.sprite_w + 18)
                else:
                    target_x = max(target_x, gx + gw - 18)
            target_x = max(wl + 10.0, min(wr - self.sprite_w - 10.0, target_x))
            target_y = pitch_y
            if not self.ball_dragging and (self.ball_y < wb - self.sprite_h * 1.12 or now < self.ball_throw_chase_until):
                target_y = max(float(wt + 8), min(pitch_y, self.ball_y + bh * 0.5 - self.sprite_h * 0.5))

            dx_b = target_x - self.x
            dy_b = target_y - self.y
            self.facing_left = dx_b < 0
            if not self.ball_dragging and (abs(dx_b) > 6.0 or abs(dy_b) > 6.0):
                flying_chase = (target_y < pitch_y - 24) or (abs(dx_b) > 130) or (now < self.ball_throw_chase_until)
                self.ball_mochi_flying = flying_chase
                spd_x = 12.0 if flying_chase else 7.2
                spd_y = 9.5 if flying_chase else 5.0
                self.x += max(-spd_x, min(spd_x, dx_b * 0.16))
                self.y += max(-spd_y, min(spd_y, dy_b * 0.16))
            else:
                self.y += (pitch_y - self.y) * 0.14
            self._position_pill()
        elif now < self.taskbar_walk_until:
            self.facing_left = self.taskbar_walk_dir < 0
            self.x += self.taskbar_walk_dir * 2.4
            if self.x < 40 or self.x > self.screen_w - self.sprite_w - 40:
                self.taskbar_walk_dir *= -1.0
            self._position_pill()
        elif not self.is_sleeping and not self._dragging and self.frame_tick % 35 == 0:
            try:
                mx, _ = win32gui.GetCursorPos()
                self.facing_left = mx < (self.x + self.sprite_w / 2)
            except Exception:
                pass

        # Sprite frame selection driven by FSM + audio-reactive RMS lip-sync
        if now < self.spin_until:
            sprite = f"turn_{(self.frame_tick // 2) % 8}"
        elif now < self.back_until:
            sprite = "back"
        elif now < self.sneeze_until:
            sprite = "sneeze"
        elif now < self.stretch_until:
            sprite = "stretch"
        elif self.flying or self.fling_active or self.ball_mochi_flying:
            sprite = f"fly_{(self.frame_tick // 3) % 3}"
        elif self.is_sleeping:
            sprite = f"sleep_{(self.frame_tick // 28) % 2}"
        elif now < self.eat_until:
            sprite = "eat" if (self.frame_tick // 5) % 2 == 0 else "smile"
        elif now < self.heart_until:
            sprite = "heart"
        elif now < self.headphones_until:
            sprite = "headphones"
        elif now < self.guitar_until:
            sprite = "guitar"
        elif now < self.football_until:
            sprite = "football"
        elif now < self.water_until:
            sprite = "water"
        elif self.is_talking:
            if now < self.alert_until:
                sprite = "alert" if self.talk_rms < 0.25 else "talk_2"
            elif now < self.sad_until:
                sprite = "sad" if self.talk_rms < 0.25 else "talk_1"
            elif self.talk_rms > 0.38:
                sprite = "talk_2"
            elif self.talk_rms > 0.10:
                sprite = "talk_1"
            else:
                sprite = "smile"
        elif now < self.wave_until:
            sprite = f"wave_{(self.frame_tick // 6) % 2}"
        elif now < self.alert_until:
            sprite = "alert"
        elif now < self.sad_until:
            sprite = "sad"
        elif now < self.laugh_until:
            sprite = "laugh" if (self.frame_tick // 6) % 2 == 0 else "smile"
        elif now < self.curious_until or (self.fsm.mood == "curious" and (self.frame_tick // 30) % 5 == 0):
            sprite = "curious"
        elif self.ball_active:
            sprite = "football"
        elif now < self.taskbar_walk_until:
            sprite = "idle_1" if (self.frame_tick // 5) % 2 == 0 else "idle_2"
        elif now < self.smile_until or self.fsm.mood in ("happy", "excited"):
            if now >= self.next_blink_at:
                self.blink_until = now + 0.16
                self.next_blink_at = now + random.uniform(2.8, 6.2)
                sprite = "blink"
            elif now < self.blink_until:
                sprite = "blink"
            else:
                sprite = "smile" if (self.frame_tick // 16) % 2 == 0 else "idle_0"
        elif now < self.happy_until:
            sprite = "happy" if (self.frame_tick // 5) % 2 == 0 else "smile"
        elif now < self.blink_until:
            sprite = "blink"
        elif self.brain.memory.get("studying_mode", False) or self.pomodoro_end_at is not None:
            sprite = "study"
        else:
            if now >= self.next_blink_at:
                self.blink_until = now + 0.16
                self.next_blink_at = now + (random.uniform(1.5, 3.0) if self.fsm.mood == "sleepy" else random.uniform(2.8, 6.2))
                sprite = "blink"
            else:
                breath = ["idle_0", "idle_0", "smile", "idle_1", "idle_2", "idle_0"]
                sprite = breath[(self.frame_tick // 10) % len(breath)]

        if not self.berry_active:
            if now < self.custom_prop_until and self.custom_prop_name in self.custom_props and not self.hidden_fullscreen:
                p_buf, pw, ph = self.custom_props[self.custom_prop_name]
                px = int(self.x + self.sprite_w - 18)
                py = int(self.y + 18 + round(math.sin(self.frame_tick * 0.16) * 5))
                self._blit_layered(self.berry_hwnd, p_buf, pw, ph, px, py)
            elif self.custom_prop_name:
                self.custom_prop_name = ""
                try:
                    win32gui.ShowWindow(self.berry_hwnd, win32con.SW_HIDE)
                except Exception:
                    pass

        self._render_sprite(sprite)
        self.root.after(33, self._tick_animation)

    def _bind_drag(self, win: tk.Toplevel, handle: tk.Widget) -> None:
        """Allow dragging a borderless floating Tkinter card smoothly by its header."""
        state = {"x": 0, "y": 0}

        def start(e: tk.Event) -> None:
            state["x"] = e.x_root - win.winfo_x()
            state["y"] = e.y_root - win.winfo_y()

        def move(e: tk.Event) -> None:
            win.geometry(f"+{e.x_root - state['x']}+{e.y_root - state['y']}")

        handle.bind("<ButtonPress-1>", start)
        handle.bind("<B1-Motion>", move)

    def _trigger_toy(self, toy: str) -> None:
        """Trigger an expressive prop/toy animation cleanly and boost Mochi's care stats."""
        if self.is_sleeping:
            self.wake_up()
        now = time.time()
        if toy == "guitar":
            self.guitar_until = now + 5.5
            BirdSFX.chirp_guitar()
            self.fsm.adjust_care(d_happiness=+6)
        elif toy == "football":
            self.football_until = now + 5.5
            self.do_jump()
            self.start_football_game()
            self.fsm.adjust_care(d_energy=-4, d_happiness=+9)
        elif toy == "headphones":
            self.headphones_until = now + 7.5
            BirdSFX.chirp_happy()
            self.fsm.adjust_care(d_happiness=+5)
        elif toy == "water":
            self.water_until = now + 5.2
            BirdSFX.chirp_happy()
            self.fsm.adjust_care(d_energy=+10)
        elif toy == "heart":
            self.heart_until = now + 4.8
            BirdSFX.chirp_heart()
            self.fsm.adjust_care(d_happiness=+8)
        elif toy == "spin":
            self.spin_until = now + 3.2
            BirdSFX.chirp_happy()
        self.brain.save_memory()

    def _open_quick_card(self) -> None:
        if self.command_win is not None and self.command_win.winfo_exists():
            self.command_win.destroy()
            self.command_win = None
        if self.ctx_win is not None and self.ctx_win.winfo_exists():
            self.ctx_win.destroy()
            self.ctx_win = None

        win = tk.Toplevel(self.root)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.configure(bg="#334155", padx=1, pady=1)
        self.command_win = win

        card = tk.Frame(win, bg="#0F172A", padx=14, pady=12)
        card.pack(fill="both", expand=True)

        # Draggable header bar with live mood/state badge + close button
        hdr = tk.Frame(card, bg="#0F172A", cursor="fleur")
        hdr.pack(fill="x", pady=(0, 8))
        title_lbl = tk.Label(
            hdr, text=f"🐦 {self.brain.bird_name} Hub",
            font=("Segoe UI", 10, "bold"), bg="#0F172A", fg="#F8FAFC",
        )
        title_lbl.pack(side="left")

        state_txt = f"{self.fsm.mood.capitalize()} • {'Sleeping' if self.is_sleeping else 'Awake'}"
        badge = tk.Label(
            hdr, text=state_txt, font=("Segoe UI", 8, "bold"),
            bg="#1E293B", fg="#38BDF8", padx=7, pady=2,
        )
        badge.pack(side="left", padx=(8, 0))
        close_btn = tk.Button(
            hdr, text="✕", font=("Segoe UI", 9, "bold"),
            bg="#1E293B", fg="#94A3B8", activebackground="#EF4444", activeforeground="white",
            relief="flat", bd=0, padx=6, pady=1, cursor="hand2", command=win.destroy,
        )
        close_btn.pack(side="right")
        self._bind_drag(win, hdr)
        self._bind_drag(win, title_lbl)

        # Animated Energy & Happiness progress bars
        care_box = tk.Frame(card, bg="#1E293B", padx=10, pady=8)
        care_box.pack(fill="x", pady=(0, 10))
        bars_meta: dict[str, tuple[tk.Canvas, tk.Label, str]] = {}

        def make_bar(parent: tk.Frame, key: str, label: str, fill_col: str, col_idx: int) -> None:
            f = tk.Frame(parent, bg="#1E293B")
            f.grid(row=0, column=col_idx, sticky="ew", padx=(0, 6) if col_idx == 0 else (6, 0))
            top = tk.Frame(f, bg="#1E293B")
            top.pack(fill="x", pady=(0, 3))
            tk.Label(top, text=label, font=("Segoe UI", 8, "bold"), bg="#1E293B", fg="#CBD5E1").pack(side="left")
            val_lbl = tk.Label(top, text="0%", font=("Segoe UI", 8, "bold"), bg="#1E293B", fg=fill_col)
            val_lbl.pack(side="right")
            cv = tk.Canvas(f, width=126, height=7, bg="#0F172A", highlightthickness=0, bd=0)
            cv.pack(fill="x")
            bars_meta[key] = (cv, val_lbl, fill_col)

        care_box.columnconfigure(0, weight=1)
        care_box.columnconfigure(1, weight=1)
        make_bar(care_box, "energy", "⚡ Energy", "#F59E0B", 0)
        make_bar(care_box, "happiness", "💖 Happy", "#FB7185", 1)

        def refresh_care() -> None:
            if not win.winfo_exists():
                return
            for key, pct in (("energy", self.fsm.energy), ("happiness", self.fsm.happiness)):
                cv, lbl, col = bars_meta[key]
                lbl.config(text=f"{pct}%")
                cv.delete("all")
                cw = max(120, cv.winfo_width() or 126)
                cv.create_rectangle(0, 0, cw, 7, fill="#0B1220", outline="")
                fill_w = max(4, int(cw * max(0, min(100, pct)) / 100.0))
                cv.create_rectangle(0, 0, fill_w, 7, fill=col, outline="")
            badge.config(text=f"{self.fsm.mood.capitalize()} • {'Sleeping' if self.is_sleeping else 'Awake'}")

        def poll_care() -> None:
            if win.winfo_exists():
                refresh_care()
                win.after(2000, poll_care)

        poll_care()

        # Primary 2x2 Action Tiles
        core_grid = tk.Frame(card, bg="#0F172A")
        core_grid.pack(fill="x", pady=(0, 8))
        core_grid.columnconfigure(0, weight=1)
        core_grid.columnconfigure(1, weight=1)

        def feed_now() -> None:
            win.destroy()
            self.spawn_berry()

        def toggle_sleep_now() -> None:
            win.destroy()
            if self.is_sleeping:
                self.wake_up()
            else:
                self.go_to_sleep()

        def toggle_pomo_now() -> None:
            if self.pomodoro_end_at:
                self.stop_pomodoro()
            else:
                self.start_pomodoro(25)
            pomo_btn.config(
                text="⏹ Stop Timer" if self.pomodoro_end_at else "📚 25m Timer",
                bg="#991B1B" if self.pomodoro_end_at else "#1D4ED8",
            )

        tk.Button(
            core_grid, text="🍓 Feed Berry", font=("Segoe UI", 9, "bold"),
            bg="#BE185D", fg="white", activebackground="#DB2777", activeforeground="white",
            relief="flat", bd=0, pady=6, cursor="hand2", command=feed_now,
        ).grid(row=0, column=0, sticky="ew", padx=(0, 4), pady=(0, 5))

        tk.Button(
            core_grid,
            text="☀️ Wake Up" if self.is_sleeping else "🌙 Sleep (Zzz)",
            font=("Segoe UI", 9, "bold"),
            bg="#059669" if self.is_sleeping else "#4F46E5",
            fg="white", activebackground="#6366F1", activeforeground="white",
            relief="flat", bd=0, pady=6, cursor="hand2", command=toggle_sleep_now,
        ).grid(row=0, column=1, sticky="ew", padx=(4, 0), pady=(0, 5))

        pomo_btn = tk.Button(
            core_grid,
            text="⏹ Stop Timer" if self.pomodoro_end_at else "📚 25m Timer",
            font=("Segoe UI", 9, "bold"),
            bg="#991B1B" if self.pomodoro_end_at else "#1D4ED8",
            fg="white", activebackground="#2563EB", activeforeground="white",
            relief="flat", bd=0, pady=6, cursor="hand2", command=toggle_pomo_now,
        )
        pomo_btn.grid(row=1, column=0, sticky="ew", padx=(0, 4))

        tk.Button(
            core_grid, text="🪁 Fly Around", font=("Segoe UI", 9, "bold"),
            bg="#0F766E", fg="white", activebackground="#0D9488", activeforeground="white",
            relief="flat", bd=0, pady=6, cursor="hand2",
            command=lambda: (win.destroy(), self.fly_to_random()),
        ).grid(row=1, column=1, sticky="ew", padx=(4, 0))

        # Capture & Screen Recording Row
        cap_grid = tk.Frame(card, bg="#0F172A")
        cap_grid.pack(fill="x", pady=(0, 8))
        cap_grid.columnconfigure(0, weight=1)
        cap_grid.columnconfigure(1, weight=1)

        tk.Button(
            cap_grid, text="📸 Screenshot", font=("Segoe UI", 8, "bold"),
            bg="#334155", fg="#F8FAFC", activebackground="#475569", activeforeground="white",
            relief="flat", bd=0, pady=5, cursor="hand2",
            command=lambda: (win.destroy(), self.root.after(140, self.take_screenshot)),
        ).grid(row=0, column=0, sticky="ew", padx=(0, 4))

        rec_btn = tk.Button(cap_grid, font=("Segoe UI", 8, "bold"), relief="flat", bd=0, pady=5, cursor="hand2")
        rec_btn.grid(row=0, column=1, sticky="ew", padx=(4, 0))

        def sync_rec_btn() -> None:
            rec_on = self.recorder.is_recording
            rec_btn.config(
                text="⏹ Stop Rec" if rec_on else "🔴 Record Screen",
                bg="#DC2626" if rec_on else "#334155",
                fg="white" if rec_on else "#FCA5A5",
            )

        def on_toggle_rec() -> None:
            self.toggle_screen_recording()
            if win.winfo_exists():
                sync_rec_btn()

        rec_btn.config(command=on_toggle_rec)
        sync_rec_btn()

        # 1-Click Wake-Word Mode Toggle right in Hub
        wake_btn = tk.Button(card, font=("Segoe UI", 8, "bold"), relief="flat", bd=0, pady=4, cursor="hand2")
        wake_btn.pack(fill="x", pady=(0, 8))

        def sync_wake_btn() -> None:
            on = bool(self.brain.config.get("wake_word_only", True))
            wake_btn.config(
                text=f"🗣️ Wake-Word: ON (Say 'Hey {self.brain.bird_name}') — Click for Direct Reply" if on else "🗣️ Direct Voice: ON (Replies Without 'Hey Mochi')",
                bg="#1E293B" if on else "#065F46",
                fg="#93C5FD" if on else "#A7F3D0",
            )

        def toggle_wake_hub() -> None:
            self._set_cfg("wake_word_only", not self.brain.config.get("wake_word_only", True))
            sync_wake_btn()

        wake_btn.config(command=toggle_wake_hub)
        sync_wake_btn()

        # Live Interactive Toy Bar (plays immediately while keeping Hub responsive)
        tk.Label(card, text="Play & Props (1-Click)", font=("Segoe UI", 8, "bold"), bg="#0F172A", fg="#94A3B8").pack(anchor="w", pady=(2, 4))
        toy_row = tk.Frame(card, bg="#0F172A")
        toy_row.pack(fill="x", pady=(0, 9))
        toys = [
            ("guitar", "🎸 Guitar"),
            ("football", "⚽ Ball"),
            ("headphones", "🎧 Music"),
            ("water", "🥤 Sip"),
            ("spin", "🌀 Spin"),
            ("heart", "💖 Love"),
        ]
        for idx, (tkey, tlbl) in enumerate(toys):
            tk.Button(
                toy_row, text=tlbl, font=("Segoe UI", 8, "bold"),
                bg="#1E293B", fg="#E2E8F0", activebackground="#334155", activeforeground="#38BDF8",
                relief="flat", bd=0, pady=5, cursor="hand2",
                command=lambda t=tkey: (self._trigger_toy(t), refresh_care()),
            ).grid(row=idx // 3, column=idx % 3, sticky="ew", padx=2, pady=2)
        for ci in range(3):
            toy_row.columnconfigure(ci, weight=1)

        # Custom Stickers / Props Pack (assets/custom_props/*.png)
        self._load_custom_props()
        cp_hdr = tk.Frame(card, bg="#0F172A")
        cp_hdr.pack(fill="x", pady=(0, 3))
        tk.Label(cp_hdr, text="Custom Stickers Pack", font=("Segoe UI", 8, "bold"), bg="#0F172A", fg="#94A3B8").pack(side="left")

        def open_custom_folder() -> None:
            cdir = BASE_DIR / "assets" / "custom_props"
            cdir.mkdir(parents=True, exist_ok=True)
            try:
                os.startfile(str(cdir))
            except Exception:
                pass

        tk.Button(
            cp_hdr, text="+ Folder", font=("Segoe UI", 7, "bold"),
            bg="#1E293B", fg="#38BDF8", relief="flat", bd=0, padx=6, pady=1, cursor="hand2",
            command=open_custom_folder,
        ).pack(side="right")

        cp_row = tk.Frame(card, bg="#0F172A")
        cp_row.pack(fill="x", pady=(0, 8))
        cp_names = list(self.custom_props.keys())[:4]
        if cp_names:
            for idx_cp, cp_name in enumerate(cp_names):
                pretty = cp_name.replace("_", " ").title()[:14]
                tk.Button(
                    cp_row, text=f"✨ {pretty}", font=("Segoe UI", 8, "bold"),
                    bg="#1E293B", fg="#FDE68A", activebackground="#334155", activeforeground="white",
                    relief="flat", bd=0, pady=4, cursor="hand2",
                    command=lambda n=cp_name: self.show_custom_prop(n),
                ).grid(row=0, column=idx_cp, sticky="ew", padx=2)
                cp_row.columnconfigure(idx_cp, weight=1)
        else:
            tk.Label(cp_row, text="Drop .png files in assets/custom_props", font=("Segoe UI", 7), bg="#0F172A", fg="#64748B").pack(anchor="w")

        # Feather Color Swatches with Active Highlight
        tk.Label(card, text="Feather Color", font=("Segoe UI", 8, "bold"), bg="#0F172A", fg="#94A3B8").pack(anchor="w", pady=(0, 4))
        col_frame = tk.Frame(card, bg="#0F172A")
        col_frame.pack(fill="x", pady=(0, 9))
        swatches = [
            ("blue", "Blue", "#38BDF8", "#082F49"),
            ("pink", "Pink", "#F472B6", "#500724"),
            ("green", "Green", "#4ADE80", "#052E16"),
            ("white", "White", "#F1F5F9", "#0F172A"),
            ("yellow", "Yellow", "#FACC15", "#422006"),
            ("purple", "Purple", "#C084FC", "#3B0764"),
        ]
        cur_col = str(self.brain.config.get("bird_color", "blue")).lower()
        color_btns: dict[str, tk.Button] = {}

        def pick_color(c: str) -> None:
            self._set_color(c)
            for k, btn in color_btns.items():
                base_lbl = dict((s[0], s[1]) for s in swatches)[k]
                btn.config(text=f"✓ {base_lbl}" if k == c else base_lbl)

        for idx, (ckey, clbl, cbg, cfg) in enumerate(swatches):
            b = tk.Button(
                col_frame,
                text=f"✓ {clbl}" if ckey == cur_col else clbl,
                font=("Segoe UI", 8, "bold"),
                bg=cbg, fg=cfg, relief="flat", bd=0, pady=4, cursor="hand2",
                command=lambda c=ckey: pick_color(c),
            )
            b.grid(row=idx // 3, column=idx % 3, padx=2, pady=2, sticky="ew")
            color_btns[ckey] = b
        for c_i in range(3):
            col_frame.columnconfigure(c_i, weight=1)

        # Sleek Interactive Chat + Mic Bar
        inp_frame = tk.Frame(card, bg="#1E293B", padx=6, pady=5)
        inp_frame.pack(fill="x", pady=(0, 8))
        placeholder = "Chat or ask a question..."
        ent = tk.Entry(
            inp_frame, font=("Segoe UI", 9), bg="#0B1220", fg="#64748B",
            insertbackground="#38BDF8", relief="flat", bd=4, width=21,
        )
        ent.insert(0, placeholder)
        ent.pack(side="left", fill="x", expand=True, padx=(0, 5))

        def on_focus_in(_e: Any = None) -> None:
            if ent.get() == placeholder:
                ent.delete(0, tk.END)
                ent.config(fg="#F8FAFC")

        def on_focus_out(_e: Any = None) -> None:
            if not ent.get().strip():
                ent.insert(0, placeholder)
                ent.config(fg="#64748B")

        def submit(_e: Any = None) -> None:
            raw = ent.get().strip()
            txt = "" if raw == placeholder else raw
            win.destroy()
            if txt:
                if self.is_sleeping:
                    self.wake_up()
                self._handle_user_message(txt)

        ent.bind("<FocusIn>", on_focus_in)
        ent.bind("<FocusOut>", on_focus_out)
        ent.bind("<Return>", submit)
        win.bind("<Escape>", lambda _e: win.destroy())

        if self.brain.config.get("allow_mic", True):
            tk.Button(
                inp_frame, text="🎙", font=("Segoe UI", 9, "bold"),
                bg="#334155", fg="#38BDF8", activebackground="#475569", activeforeground="white",
                relief="flat", bd=0, padx=7, pady=3, cursor="hand2",
                command=lambda: (win.destroy(), self._start_explicit_listen()),
            ).pack(side="left", padx=(0, 4))

        tk.Button(
            inp_frame, text="Ask", font=("Segoe UI", 8, "bold"),
            bg="#0284C7", fg="white", activebackground="#0369A1", activeforeground="white",
            relief="flat", bd=0, padx=10, pady=4, cursor="hand2", command=submit,
        ).pack(side="right")

        # Footer Links
        foot = tk.Frame(card, bg="#0F172A")
        foot.pack(fill="x")
        tk.Button(
            foot, text="⚙️ Settings & Memory", font=("Segoe UI", 8, "bold"),
            bg="#1E293B", fg="#93C5FD", activebackground="#334155", activeforeground="white",
            relief="flat", bd=0, padx=8, pady=4, cursor="hand2",
            command=lambda: (win.destroy(), self._open_settings()),
        ).pack(side="left")
        tk.Button(
            foot, text="☰ All Toggles", font=("Segoe UI", 8, "bold"),
            bg="#1E293B", fg="#CBD5E1", activebackground="#334155", activeforeground="white",
            relief="flat", bd=0, padx=8, pady=4, cursor="hand2",
            command=lambda: (wx0 := win.winfo_x(), wy0 := win.winfo_y(), win.destroy(), self._show_context_menu_at(wx0, wy0)),
        ).pack(side="right")

        win.update_idletasks()
        cw = win.winfo_reqwidth()
        ch = win.winfo_reqheight()
        wl, wt, wr, wb = get_primary_work_area()
        cand_x = int(self.x - cw - 12) if (self.x - cw - 12 >= wl + 12) else int(self.x + self.sprite_w + 12)
        wx = max(wl + 12, min(wr - cw - 12, cand_x))
        wy = max(wt + 12, min(wb - ch - 12, int(self.y - 20)))
        win.geometry(f"+{wx}+{wy}")
        win.deiconify()
        win.lift()
        self._keep_topmost()

    def _show_context_menu_at(self, rx: int, ry: int) -> None:
        if self.ctx_win is not None and self.ctx_win.winfo_exists():
            self.ctx_win.destroy()
            self.ctx_win = None

        win = tk.Toplevel(self.root)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.configure(bg="#334155", padx=1, pady=1)
        self.ctx_win = win

        box = tk.Frame(win, bg="#0F172A", padx=12, pady=10)
        box.pack(fill="both", expand=True)

        # Header
        hdr = tk.Frame(box, bg="#0F172A", cursor="fleur")
        hdr.pack(fill="x", pady=(0, 8))
        hlbl = tk.Label(
            hdr, text=f"🐦 {self.brain.bird_name} Menu",
            font=("Segoe UI", 10, "bold"), bg="#0F172A", fg="#F8FAFC",
        )
        hlbl.pack(side="left")
        tk.Button(
            hdr, text="✕", font=("Segoe UI", 8, "bold"),
            bg="#1E293B", fg="#94A3B8", activebackground="#EF4444", activeforeground="white",
            relief="flat", bd=0, padx=6, pady=1, cursor="hand2", command=win.destroy,
        ).pack(side="right")
        self._bind_drag(win, hdr)
        self._bind_drag(win, hlbl)

        # Row 1: Quick Action Chips
        act = tk.Frame(box, bg="#0F172A")
        act.pack(fill="x", pady=(0, 6))
        chips = [
            ("🎯 Summon", lambda: (win.destroy(), self.summon_center())),
            ("☀️ Wake" if self.is_sleeping else "🌙 Sleep", lambda: (win.destroy(), self.wake_up() if self.is_sleeping else self.go_to_sleep())),
            ("🎛️ Hub", lambda: (win.destroy(), self._open_quick_card())),
            ("🪁 Fly", lambda: (win.destroy(), self.fly_to_random())),
            ("🍓 Berry", lambda: (win.destroy(), self.spawn_berry())),
            ("📸 Shot", lambda: (win.destroy(), self.root.after(140, self.take_screenshot))),
        ]
        for idx, (lbl, cmd) in enumerate(chips):
            tk.Button(
                act, text=lbl, font=("Segoe UI", 8, "bold"),
                bg="#1E293B", fg="#E2E8F0", activebackground="#0284C7", activeforeground="white",
                relief="flat", bd=0, padx=7, pady=5, cursor="hand2", command=cmd,
            ).grid(row=0, column=idx, padx=2, sticky="ew")
            act.columnconfigure(idx, weight=1)

        # Row 2: Mini Interactive Props
        toy_bar = tk.Frame(box, bg="#0F172A")
        toy_bar.pack(fill="x", pady=(0, 8))
        for idx, (tkey, icon) in enumerate([("guitar", "🎸"), ("football", "⚽"), ("headphones", "🎧"), ("water", "🥤"), ("spin", "🌀"), ("heart", "💖")]):
            tk.Button(
                toy_bar, text=icon, font=("Segoe UI", 10),
                bg="#1E293B", fg="#F8FAFC", activebackground="#334155",
                relief="flat", bd=0, pady=3, cursor="hand2",
                command=lambda t=tkey: (win.destroy(), self._trigger_toy(t)),
            ).grid(row=0, column=idx, padx=2, sticky="ew")
            toy_bar.columnconfigure(idx, weight=1)

        # Row 3: Inline Feather Colors
        c_row = tk.Frame(box, bg="#1E293B", padx=6, pady=6)
        c_row.pack(fill="x", pady=(0, 8))
        tk.Label(c_row, text="Color", font=("Segoe UI", 8, "bold"), bg="#1E293B", fg="#94A3B8").pack(side="left", padx=(0, 6))
        cur_col = str(self.brain.config.get("bird_color", "blue")).lower()
        dot_cols = [("blue", "#38BDF8"), ("pink", "#F472B6"), ("green", "#4ADE80"), ("white", "#F1F5F9"), ("yellow", "#FACC15"), ("purple", "#C084FC")]
        for ck, hex_c in dot_cols:
            is_sel = ck == cur_col
            tk.Button(
                c_row, text="✓" if is_sel else " ", font=("Segoe UI", 8, "bold"),
                bg=hex_c, fg="#0F172A", width=2, relief="flat", bd=0, cursor="hand2",
                command=lambda c=ck: (win.destroy(), self._set_color(c)),
            ).pack(side="left", padx=2)

        # Row 4: Persistent Inline Voice & Mood Tone Pills (never closes prematurely like Combobox popdowns!)
        vp_box = tk.Frame(box, bg="#1E293B", padx=8, pady=6)
        vp_box.pack(fill="x", pady=(0, 8))

        tk.Label(vp_box, text="Voice Style", font=("Segoe UI", 8, "bold"), bg="#1E293B", fg="#94A3B8").pack(anchor="w", pady=(0, 3))
        v_grid = tk.Frame(vp_box, bg="#1E293B")
        v_grid.pack(fill="x", pady=(0, 6))
        v_short = [
            ("playful_fast", "Bouncy"),
            ("natural", "Natural"),
        ]
        v_btns: dict[str, tk.Button] = {}

        def sync_voice_pills() -> None:
            cur_v = str(self.brain.config.get("voice_style", "natural"))
            for vk, vbtn in v_btns.items():
                sel = vk == cur_v
                vbtn.config(bg="#0284C7" if sel else "#0F172A", fg="white" if sel else "#CBD5E1")

        for idx, (vk, vlbl) in enumerate(v_short):
            vb = tk.Button(
                v_grid, text=vlbl, font=("Segoe UI", 8, "bold"),
                relief="flat", bd=0, padx=8, pady=4, cursor="hand2",
                command=lambda k=vk: (self._set_voice_style(k), sync_voice_pills()),
            )
            vb.grid(row=0, column=idx, padx=2, pady=2, sticky="ew")
            v_btns[vk] = vb
        for ci in range(len(v_short)):
            v_grid.columnconfigure(ci, weight=1)
        sync_voice_pills()

        tk.Label(vp_box, text="Mood Tone", font=("Segoe UI", 8, "bold"), bg="#1E293B", fg="#94A3B8").pack(anchor="w", pady=(0, 3))
        p_grid = tk.Frame(vp_box, bg="#1E293B")
        p_grid.pack(fill="x")
        p_map = [("sweet", "Sweet"), ("funny", "Funny"), ("study_buddy", "Study"), ("calm", "Calm")]
        p_btns: dict[str, tk.Button] = {}

        def sync_mood_pills() -> None:
            cur_m = str(self.brain.config.get("personality", "sweet"))
            for pk, pbtn in p_btns.items():
                sel = pk == cur_m
                pbtn.config(bg="#7C3AED" if sel else "#0F172A", fg="white" if sel else "#CBD5E1")

        for idx, (pk, plbl) in enumerate(p_map):
            pb = tk.Button(
                p_grid, text=plbl, font=("Segoe UI", 7, "bold"),
                relief="flat", bd=0, padx=6, pady=3, cursor="hand2",
                command=lambda p=pk: (self._set_cfg("personality", p), sync_mood_pills()),
            )
            pb.grid(row=0, column=idx, padx=2, sticky="ew")
            p_grid.columnconfigure(idx, weight=1)
            p_btns[pk] = pb
        sync_mood_pills()

        # Row 5: Interactive Pill Switches
        toggles_box = tk.Frame(box, bg="#1E293B", padx=8, pady=6)
        toggles_box.pack(fill="x", pady=(0, 8))

        def add_switch(label: str, get_fn: Callable[[], bool], toggle_fn: Callable[[], None]) -> None:
            r = tk.Frame(toggles_box, bg="#1E293B")
            r.pack(fill="x", pady=2)
            tk.Label(r, text=label, font=("Segoe UI", 8), bg="#1E293B", fg="#E2E8F0").pack(side="left")
            pill_btn = tk.Button(r, font=("Segoe UI", 7, "bold"), relief="flat", bd=0, padx=8, pady=1, cursor="hand2")
            pill_btn.pack(side="right")

            def sync_btn() -> None:
                on = bool(get_fn())
                pill_btn.config(
                    text="ON" if on else "OFF",
                    bg="#10B981" if on else "#334155",
                    fg="white" if on else "#94A3B8",
                )

            def on_click() -> None:
                toggle_fn()
                if win.winfo_exists():
                    sync_btn()

            pill_btn.config(command=on_click)
            sync_btn()

        add_switch("🎙 Allow Microphone (Opt-in)", lambda: bool(self.brain.config.get("allow_mic", True)), self._toggle_allow_mic)
        mic_info = tk.Frame(toggles_box, bg="#1E293B")
        mic_info.pack(fill="x", pady=(0, 3))
        short_mic = (self.listener.active_mic_label or "Auto Mic")[:34]
        tk.Label(mic_info, text=f"   Using: {short_mic}", font=("Segoe UI", 7), bg="#1E293B", fg="#94A3B8").pack(side="left")
        tk.Button(
            mic_info, text="Change Mic", font=("Segoe UI", 7, "bold"),
            bg="#0F172A", fg="#38BDF8", relief="flat", bd=0, padx=6, pady=1, cursor="hand2",
            command=lambda: (win.destroy(), self._open_settings()),
        ).pack(side="right")
        add_switch(
            f"🗣️ Wake-Word ('Hey {self.brain.bird_name}')",
            lambda: bool(self.brain.config.get("wake_word_only", True)),
            lambda: self._set_cfg("wake_word_only", not self.brain.config.get("wake_word_only", True)),
        )
        add_switch("🔴 Record Screen (Opt-in)", lambda: bool(self.recorder.is_recording), self.toggle_screen_recording)
        add_switch(
            "🎧 Auto-Headphones on Music",
            lambda: bool(self.brain.config.get("auto_music_headphones", True)),
            lambda: self._set_cfg("auto_music_headphones", not self.brain.config.get("auto_music_headphones", True)),
        )
        add_switch(
            "🔋 Low-Battery Warning",
            lambda: bool(self.brain.config.get("auto_battery_alert", True)),
            lambda: self._set_cfg("auto_battery_alert", not self.brain.config.get("auto_battery_alert", True)),
        )
        add_switch(
            "📝 Save Chat History (Opt-in)",
            lambda: bool(self.brain.config.get("log_transcripts", False)),
            lambda: self._toggle_log_transcripts(),
        )
        add_switch("📚 Study Mode (Block Distractions)", lambda: bool(self.brain.memory.get("studying_mode", False)), self._toggle_study_mode)
        add_switch(
            "🛡️ Confirm Sensitive Voice Actions",
            lambda: bool(self.brain.config.get("confirm_sensitive_actions", True)),
            lambda: self._set_cfg("confirm_sensitive_actions", not self.brain.config.get("confirm_sensitive_actions", True)),
        )
        add_switch(
            "🖥️ Auto-Hide Fullscreen",
            lambda: bool(self.brain.config.get("auto_hide_fullscreen", True)),
            lambda: self._set_cfg("auto_hide_fullscreen", not self.brain.config.get("auto_hide_fullscreen", True)),
        )
        add_switch(
            "🌙 Night Auto-Sleep",
            lambda: bool(self.brain.config.get("auto_night_sleep", True)),
            lambda: self._set_cfg("auto_night_sleep", not self.brain.config.get("auto_night_sleep", True)),
        )
        add_switch(
            "🪟 Perch on Open Windows",
            lambda: bool(self.brain.config.get("perch_on_apps", True)),
            lambda: self._set_cfg("perch_on_apps", not self.brain.config.get("perch_on_apps", True)),
        )
        add_switch("🚀 Launch on Startup", lambda: get_startup_shortcut_path().exists(), self._toggle_startup)

        # Footer Buttons
        foot = tk.Frame(box, bg="#0F172A")
        foot.pack(fill="x")
        tk.Button(
            foot,
            text="⏹ Stop 25m Timer" if self.pomodoro_end_at else "📚 25m Timer",
            font=("Segoe UI", 8, "bold"),
            bg="#1D4ED8", fg="white", relief="flat", bd=0, padx=7, pady=4, cursor="hand2",
            command=lambda: (win.destroy(), self.stop_pomodoro() if self.pomodoro_end_at else self.start_pomodoro(25)),
        ).pack(side="left")
        tk.Button(
            foot, text="⚙️ Settings & Memory", font=("Segoe UI", 8, "bold"),
            bg="#1E293B", fg="#93C5FD", relief="flat", bd=0, padx=7, pady=4, cursor="hand2",
            command=lambda: (win.destroy(), self._open_settings()),
        ).pack(side="left", padx=5)
        tk.Button(
            foot, text="⏻ Quit", font=("Segoe UI", 8, "bold"),
            bg="#7F1D1D", fg="#FECACA", relief="flat", bd=0, padx=8, pady=4, cursor="hand2",
            command=lambda: (win.destroy(), self.quit()),
        ).pack(side="right")

        win.bind("<Escape>", lambda _e: win.destroy())
        win.update_idletasks()
        cw = win.winfo_reqwidth()
        ch = win.winfo_reqheight()
        wl, wt, wr, wb = get_primary_work_area()
        wx = max(wl + 8, min(wr - cw - 8, int(rx)))
        wy = max(wt + 8, min(wb - ch - 8, int(ry)))
        win.geometry(f"+{wx}+{wy}")
        win.deiconify()
        win.lift()
        win.focus_force()
        self._keep_topmost()

    def _set_color(self, color: str) -> None:
        self.brain.config["bird_color"] = color
        self.brain.save_config()
        self._reload_color_sprites()
        self.wave_until = time.time() + 2.5
        self.spawn_particles("sparkles", count=14)
        self._say(f"Yay! Now I am {COLOR_THEMES[color]['label']}!", mood="wave", chirp=True)

    def _set_voice_style(self, style: str) -> None:
        self.brain.config["voice_style"] = style
        self.brain.save_config()
        self.speaker.set_voice_style(style)
        self._say(f"Hi {self.brain.user_name}, how does my voice sound now?", mood="smile")

    def _toggle_allow_mic(self) -> None:
        cur = bool(self.brain.config.get("allow_mic", True))
        new_val = not cur
        self.brain.config["allow_mic"] = new_val
        self.brain.save_config()
        if not new_val:
            self.listener.stop()
            self.listen_loop_active = False
            self._show_pill("Microphone OFF (Privacy mode)", auto_hide_ms=2500, dot_color="#94A3B8")
        else:
            self.listen_loop_active = bool(self.brain.config.get("always_listening", True))
            self._show_pill(f"Microphone ON (Say '{self.brain.bird_name}')", auto_hide_ms=2500, dot_color="#22C55E")
        self._remove_tray_icon()
        self._install_tray_icon()

    def _toggle_study_mode(self) -> None:
        cur = bool(self.brain.memory.get("studying_mode", False))
        self.brain.memory["studying_mode"] = not cur
        self.brain.save_memory()
        if not cur:
            self._say(f"Study mode on! I am watching out for distractions, {self.brain.user_name}.", mood="study", chirp=True)
        else:
            self._say("Study mode off! Great work.", mood="smile")

    def _toggle_log_transcripts(self) -> None:
        new_val = not bool(self.brain.config.get("log_transcripts", False))
        self.brain.config["log_transcripts"] = new_val
        self.brain.save_config()
        if not new_val:
            self.brain.memory["history"] = []
            self.brain.save_memory()
            self._show_pill("Chat History OFF (cleared saved turns)", auto_hide_ms=2500, dot_color="#94A3B8")
        else:
            self._show_pill("Chat History ON (saves turns locally)", auto_hide_ms=2500, dot_color="#3B82F6")

    def _set_cfg(self, key: str, value: Any) -> None:
        self.brain.config[key] = value
        self.brain.save_config()

    def _toggle_startup(self) -> None:
        cur = get_startup_shortcut_path().exists()
        try:
            new_state = set_windows_startup(not cur)
            msg = (
                f"Yay! I will pop up automatically every time you open your laptop, {self.brain.user_name}!"
                if new_state
                else "Okay! Removed from Windows Startup."
            )
            self._say(msg, mood="smile")
        except Exception as exc:
            messagebox.showerror("Startup Setting", f"Could not update startup shortcut:\n{exc}")

    # --- Settings + Visual Memory Manager (Item 9) ---
    def _open_settings(self) -> None:
        if self.settings_win is not None and self.settings_win.winfo_exists():
            self.settings_win.lift()
            return

        win = tk.Toplevel(self.root)
        win.title(f"{self.brain.bird_name} Settings & Memory Manager")
        win.attributes("-topmost", True)
        win.resizable(False, False)
        win.configure(bg="#FFFDF7", padx=12, pady=10)
        self.settings_win = win

        nb = ttk.Notebook(win)
        nb.pack(fill="both", expand=True)

        tab_gen = tk.Frame(nb, bg="#FFFDF7", padx=12, pady=10)
        tab_mem = tk.Frame(nb, bg="#FFFDF7", padx=12, pady=10)
        nb.add(tab_gen, text="General & AI")
        nb.add(tab_mem, text="Saved Memories")

        cfg = self.brain.config
        mem = self.brain.memory
        vars_map: dict[str, tk.Variable] = {
            "bird_name": tk.StringVar(value=str(cfg.get("bird_name", "Mochi"))),
            "user_name": tk.StringVar(value=str(mem.get("user_name", "Friend"))),
            "bird_color": tk.StringVar(value=str(cfg.get("bird_color", "blue"))),
            "voice_style": tk.StringVar(value=str(cfg.get("voice_style", "natural") if cfg.get("voice_style") in VOICE_PROFILES else "natural")),
            "personality": tk.StringVar(value=str(cfg.get("personality", "sweet"))),
            "bird_scale": tk.DoubleVar(value=float(cfg.get("bird_scale", 1.0))),
            "blocked": tk.StringVar(value=", ".join(mem.get("blocked_distractions", []))),
            "ai_provider": tk.StringVar(value=str(cfg.get("ai_provider", "auto"))),
            "gemini_api_key": tk.StringVar(value=str(cfg.get("gemini_api_key", ""))),
            "openai_api_key": tk.StringVar(value=str(cfg.get("openai_api_key", ""))),
            "primary_mic": tk.StringVar(value=str(cfg.get("primary_mic", "auto"))),
            "backup_mic": tk.StringVar(value=str(cfg.get("backup_mic", "Microphone Array (Intel® Smart Sound Technology for Digital Microphones)"))),
        }

        def add_row(row: int, label: str, widget_fn: Any) -> None:
            tk.Label(tab_gen, text=label, font=("Segoe UI", 9, "bold"), bg="#FFFDF7", fg="#102A43").grid(
                row=row, column=0, sticky="w", pady=4, padx=(0, 10)
            )
            widget_fn(tab_gen).grid(row=row, column=1, sticky="ew", pady=4)

        add_row(0, "Bird Name:", lambda p: tk.Entry(p, textvariable=vars_map["bird_name"], width=28))
        add_row(1, "Your Name:", lambda p: tk.Entry(p, textvariable=vars_map["user_name"], width=28))
        add_row(2, "Feather Color:", lambda p: ttk.Combobox(p, textvariable=vars_map["bird_color"], values=list(COLOR_THEMES.keys()), state="readonly"))
        add_row(3, "Voice Style:", lambda p: ttk.Combobox(p, textvariable=vars_map["voice_style"], values=list(VOICE_PROFILES.keys()), state="readonly"))
        add_row(4, "Personality:", lambda p: ttk.Combobox(p, textvariable=vars_map["personality"], values=["sweet", "funny", "study_buddy", "calm"], state="readonly"))
        add_row(5, "Bird Size (0.6 - 1.5):", lambda p: tk.Scale(p, variable=vars_map["bird_scale"], from_=0.6, to=1.5, resolution=0.1, orient="horizontal", bg="#FFFDF7"))
        add_row(6, "Stop Me If I Open:", lambda p: tk.Entry(p, textvariable=vars_map["blocked"], width=28))
        add_row(7, "AI Brain Mode:", lambda p: ttk.Combobox(p, textvariable=vars_map["ai_provider"], values=["auto", "builtin", "gemini", "openai", "ollama"], state="readonly"))
        add_row(8, "Gemini API Key:", lambda p: tk.Entry(p, textvariable=vars_map["gemini_api_key"], width=28, show="*"))
        add_row(9, "OpenAI API Key:", lambda p: tk.Entry(p, textvariable=vars_map["openai_api_key"], width=28, show="*"))

        mic_labels = [m["label"] for m in list_usable_microphones(refresh=False)]
        primary_choices = ["auto"] + list(dict.fromkeys(mic_labels))
        backup_choices = list(dict.fromkeys(([str(vars_map["backup_mic"].get())] if vars_map["backup_mic"].get() else []) + mic_labels))

        tk.Label(tab_gen, text="Primary Mic:", font=("Segoe UI", 9, "bold"), bg="#FFFDF7", fg="#102A43").grid(row=10, column=0, sticky="w", pady=4, padx=(0, 10))
        pmic_cb = ttk.Combobox(tab_gen, textvariable=vars_map["primary_mic"], values=primary_choices, state="readonly", width=30)
        pmic_cb.grid(row=10, column=1, sticky="ew", pady=4)

        tk.Label(tab_gen, text="Backup Mic (Saved):", font=("Segoe UI", 9, "bold"), bg="#FFFDF7", fg="#102A43").grid(row=11, column=0, sticky="w", pady=4, padx=(0, 10))
        bmic_cb = ttk.Combobox(tab_gen, textvariable=vars_map["backup_mic"], values=backup_choices, state="readonly", width=30)
        bmic_cb.grid(row=11, column=1, sticky="ew", pady=4)

        mic_status_var = tk.StringVar(value=f"Active right now: {self.listener.active_mic_label}")
        tk.Label(tab_gen, textvariable=mic_status_var, font=("Segoe UI", 8), bg="#FFFDF7", fg="#0369A1", wraplength=300, justify="left").grid(row=12, column=0, columnspan=2, sticky="w", pady=(2, 4))

        mic_btns = tk.Frame(tab_gen, bg="#FFFDF7")
        mic_btns.grid(row=13, column=0, columnspan=2, sticky="ew", pady=(0, 6))

        def refresh_mics() -> None:
            fresh = [m["label"] for m in list_usable_microphones(refresh=True)]
            pmic_cb["values"] = ["auto"] + list(dict.fromkeys(fresh))
            bmic_cb["values"] = list(dict.fromkeys(([str(vars_map["backup_mic"].get())] if vars_map["backup_mic"].get() else []) + fresh))
            mic_status_var.set(f"Found {len(fresh)} usable mic(s). Plug in any USB/Bluetooth mic & select above.")

        def test_primary_mic() -> None:
            mic_status_var.set("Recording 2 seconds... say 'Hey Mochi' now!")
            def _run() -> None:
                ok, info, _ = self.listener.test_microphone(str(vars_map["primary_mic"].get()), seconds=2.0)
                self._post_ui(lambda: mic_status_var.set(("✅ " if ok else "⚠️ ") + info) if win.winfo_exists() else None)
            threading.Thread(target=_run, daemon=True).start()

        tk.Button(mic_btns, text="🔄 Scan New Mics", font=("Segoe UI", 8, "bold"), bg="#E1F0FF", fg="#0A558C", relief="flat", padx=8, pady=4, command=refresh_mics).pack(side="left", padx=(0, 6))
        tk.Button(mic_btns, text="🎙 Test Primary Mic (2s)", font=("Segoe UI", 8, "bold"), bg="#10B981", fg="white", relief="flat", padx=8, pady=4, command=test_primary_mic).pack(side="left")

        def save_and_close() -> None:
            cfg["bird_name"] = vars_map["bird_name"].get()
            cfg["bird_color"] = vars_map["bird_color"].get()
            cfg["voice_style"] = vars_map["voice_style"].get()
            cfg["personality"] = vars_map["personality"].get()
            cfg["bird_scale"] = vars_map["bird_scale"].get()
            cfg["ai_provider"] = vars_map["ai_provider"].get()
            cfg["gemini_api_key"] = vars_map["gemini_api_key"].get()
            cfg["openai_api_key"] = vars_map["openai_api_key"].get()
            cfg["primary_mic"] = vars_map["primary_mic"].get()
            cfg["backup_mic"] = vars_map["backup_mic"].get()
            mem["user_name"] = vars_map["user_name"].get().strip() or "Friend"
            mem["blocked_distractions"] = [s.strip().lower() for s in str(vars_map["blocked"].get()).split(",") if s.strip()]
            try:
                self.brain.save_config()
            except SecretEncryptionError as exc:
                messagebox.showerror("Encryption Required", str(exc))
                return
            self.brain.save_memory()
            self.speaker.set_voice_style(str(cfg["voice_style"]))
            self.listener.set_microphones(str(cfg["primary_mic"]), str(cfg["backup_mic"]))
            self._reload_color_sprites()
            win.destroy()
            self._say(f"All saved, {self.brain.user_name}!", mood="wave", chirp=True)

        tk.Button(
            tab_gen, text="Save Settings", font=("Segoe UI", 9, "bold"),
            bg="#0084FF", fg="white", relief="flat", padx=16, pady=6, command=save_and_close
        ).grid(row=14, column=0, columnspan=2, pady=(8, 0))

        # Visual Memory Manager Tab (Item 9)
        tk.Label(tab_mem, text="View or delete anything Mochi remembers:", font=("Segoe UI", 9, "bold"), bg="#FFFDF7", fg="#0A558C").pack(anchor="w", pady=(0, 6))
        mem_list = tk.Listbox(tab_mem, width=48, height=13, font=("Segoe UI", 9))
        mem_list.pack(fill="both", expand=True, pady=(0, 8))

        item_refs: list[tuple[str, Any]] = []

        def refresh_mem_list() -> None:
            mem_list.delete(0, tk.END)
            item_refs.clear()
            for cat, label in [
                ("preferences", "Pref"), ("goals", "Goal"), ("projects", "Project"),
                ("habits", "Habit"), ("important_dates", "Date"), ("birthdays", "Birthday"),
                ("friends", "Friend"), ("contacts", "WhatsApp"), ("notes", "Note"),
            ]:
                bucket = self.brain.memory.get(cat)
                if isinstance(bucket, dict):
                    for k, v in bucket.items():
                        mem_list.insert(tk.END, f"[{label}] {k}: {v}")
                        item_refs.append((cat, k))
                elif isinstance(bucket, list):
                    for idx_i, val in enumerate(bucket):
                        mem_list.insert(tk.END, f"[{label}] {val}")
                        item_refs.append((cat, idx_i))
            if not item_refs:
                mem_list.insert(tk.END, "(No saved memories yet)")

        def delete_selected() -> None:
            sel = mem_list.curselection()
            if not sel or sel[0] >= len(item_refs):
                return
            cat, key = item_refs[sel[0]]
            if self.brain.store.delete_memory_entry(cat, key):
                refresh_mem_list()

        refresh_mem_list()
        mem_btns = tk.Frame(tab_mem, bg="#FFFDF7")
        mem_btns.pack(fill="x")

        def export_bak() -> None:
            dest = filedialog.askdirectory(title="Choose Folder to Save Mochi Backup")
            if not dest:
                return
            out = self.brain.store.export_backup(Path(dest))
            messagebox.showinfo("Backup Saved", f"Saved Mochi backup to:\n{out}")

        def restore_bak() -> None:
            src = filedialog.askopenfilename(title="Select Mochi Backup JSON", filetypes=[("JSON files", "*.json")])
            if not src:
                return
            if self.brain.store.restore_backup(Path(src)):
                self.brain.config = self.brain.store.config
                self.brain.memory = self.brain.store.memory
                refresh_mem_list()
                messagebox.showinfo("Restored", "Mochi memories and settings restored cleanly!")
            else:
                messagebox.showerror("Restore Failed", "Selected file is not a valid Mochi backup.")

        tk.Button(mem_btns, text="💾 Export Backup", font=("Segoe UI", 8, "bold"), bg="#DBEAFE", fg="#1E3A8A", relief="flat", padx=10, pady=5, command=export_bak).pack(side="left")
        tk.Button(mem_btns, text="♻️ Restore Backup", font=("Segoe UI", 8, "bold"), bg="#DCFCE7", fg="#166534", relief="flat", padx=10, pady=5, command=restore_bak).pack(side="left", padx=6)
        tk.Button(mem_btns, text="Delete Selected Memory", font=("Segoe UI", 9, "bold"), bg="#EF4444", fg="white", relief="flat", padx=12, pady=5, command=delete_selected).pack(side="right")

    def quit(self) -> None:
        if getattr(self, "_quitting", False):
            return
        self._quitting = True
        log_msg("quit() called")
        self.listen_loop_active = False
        self.listener.stop()
        try:
            # Wait briefly for any in-flight PortAudio InputStream capture to exit cleanly before heap teardown
            if self.listener._mic_lock.acquire(timeout=0.6):
                self.listener._mic_lock.release()
        except Exception:
            pass
        self.recorder.stop()
        self.speaker.close()
        try:
            user32.UnregisterHotKey(self.hwnd, HOTKEY_SUMMON_ID)
        except Exception:
            pass
        self._hide_berry()
        self.stop_football_game()
        self._particles.clear()
        if self._fx_after_id is not None:
            try:
                self.root.after_cancel(self._fx_after_id)
            except Exception:
                pass
            self._fx_after_id = None
        self._remove_tray_icon()
        for win in (self.pill_win, self.command_win, self.ctx_win, self.card_win, self.pomo_win, self.rec_win, self.ball_hud, self.settings_win):
            if win is not None:
                try:
                    if win.winfo_exists():
                        win.destroy()
                except Exception:
                    pass
        for hw in (self.berry_hwnd, self.ball_hwnd, self.goal_hwnd, self.fx_hwnd, self.hwnd):
            try:
                if hw:
                    win32gui.DestroyWindow(hw)
            except Exception:
                pass
        hinst = win32api.GetModuleHandle(None)
        for atom in (getattr(self, "_ball_class_atom", None), getattr(self, "_wnd_class_atom", None)):
            if atom:
                try:
                    win32gui.UnregisterClass(atom, hinst)
                except Exception:
                    pass
        try:
            self.root.quit()
        except Exception:
            pass
        try:
            self.root.destroy()
        except Exception:
            pass

    def run(self) -> None:
        self.root.mainloop()


def acquire_single_instance() -> Optional[int]:
    desk = get_current_desktop_name().replace("\\", "_")
    mutex = kernel32.CreateMutexW(None, False, f"Local\\MochiBirdCompanionMutex_{desk}")
    if kernel32.GetLastError() == 183:
        return None
    return mutex


def main() -> None:
    try:
        LOG_PATH.write_text("", encoding="utf-8")
        if sys.stdout is None:
            sys.stdout = open(LOG_PATH, "a", encoding="utf-8", buffering=1)
        if sys.stderr is None:
            sys.stderr = open(LOG_PATH, "a", encoding="utf-8", buffering=1)
        try:
            crash_f = open(CRASH_PATH, "w", encoding="utf-8")
            faulthandler.enable(file=crash_f)
        except Exception:
            pass

        desk = get_current_desktop_name()
        log_msg(f"Starting Mochi pid={os.getpid()} desktop={desk} exe={sys.executable}")
        mutex = acquire_single_instance()
        if mutex is None:
            log_msg("Another instance is already running on this desktop; exiting.")
            return
        app = BirdCompanionApp()
        log_msg("Entering Tk mainloop")
        app.run()
    except Exception as exc:
        import traceback
        log_msg(f"FATAL: {exc}\n{traceback.format_exc()}")


if __name__ == "__main__":
    main()
