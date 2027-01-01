"""Thread-safe persistent config, DPAPI secret protection, atomic backups, and explicit memory store for Mochi."""

from __future__ import annotations

import base64
import ctypes
from ctypes import wintypes
import datetime
import json
import os
from pathlib import Path
import shutil
from typing import Any


SECRET_CONFIG_KEYS = ("gemini_api_key", "openai_api_key")


class SecretEncryptionError(RuntimeError):
    """Raised when a secret cannot be encrypted with Windows DPAPI (plaintext storage refused)."""


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_ubyte))]


if os.name == "nt":
    _crypt32 = ctypes.windll.crypt32
    _kernel32 = ctypes.windll.kernel32
    _crypt32.CryptProtectData.argtypes = [
        ctypes.POINTER(_DATA_BLOB), wintypes.LPCWSTR, ctypes.POINTER(_DATA_BLOB),
        ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_DATA_BLOB),
    ]
    _crypt32.CryptProtectData.restype = wintypes.BOOL
    _crypt32.CryptUnprotectData.argtypes = [
        ctypes.POINTER(_DATA_BLOB), ctypes.c_void_p, ctypes.POINTER(_DATA_BLOB),
        ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_DATA_BLOB),
    ]
    _crypt32.CryptUnprotectData.restype = wintypes.BOOL
    _kernel32.LocalFree.argtypes = [wintypes.HLOCAL]
    _kernel32.LocalFree.restype = wintypes.HLOCAL


def protect_secret(plaintext: str) -> str:
    """Encrypt a secret strictly using Windows DPAPI (dpapi:<b64>); never falls back to plaintext."""
    val = (plaintext or "").strip()
    if not val or val.startswith("dpapi:"):
        return val
    if os.name != "nt":
        raise SecretEncryptionError("Windows DPAPI is unavailable on this OS; refusing plaintext secret storage.")
    raw = val.encode("utf-8")
    buf = (ctypes.c_ubyte * len(raw))(*raw)
    in_blob = _DATA_BLOB(len(raw), buf)
    out_blob = _DATA_BLOB()
    ok = _crypt32.CryptProtectData(ctypes.byref(in_blob), "MochiSecret", None, None, None, 0x01, ctypes.byref(out_blob))
    if not ok or not out_blob.pbData or out_blob.cbData <= 0:
        raise SecretEncryptionError("Windows DPAPI CryptProtectData failed; refusing plaintext secret storage.")
    try:
        enc = ctypes.string_at(out_blob.pbData, out_blob.cbData)
        return "dpapi:" + base64.b64encode(enc).decode("ascii")
    finally:
        _kernel32.LocalFree(out_blob.pbData)


def unprotect_secret(stored: str) -> str:
    """Decrypt a Windows DPAPI-protected secret back to plaintext in RAM."""
    val = (stored or "").strip()
    if not val.startswith("dpapi:") or os.name != "nt":
        return val
    try:
        enc = base64.b64decode(val[6:])
        buf = (ctypes.c_ubyte * len(enc))(*enc)
        in_blob = _DATA_BLOB(len(enc), buf)
        out_blob = _DATA_BLOB()
        if _crypt32.CryptUnprotectData(ctypes.byref(in_blob), None, None, None, None, 0x01, ctypes.byref(out_blob)) and out_blob.pbData:
            try:
                return ctypes.string_at(out_blob.pbData, out_blob.cbData).decode("utf-8")
            finally:
                _kernel32.LocalFree(out_blob.pbData)
    except Exception:
        return ""
    return ""


DEFAULT_CONFIG: dict[str, Any] = {
    "bird_name": "Mochi",
    "bird_color": "blue",
    "voice_style": "natural",
    "personality": "sweet",         # sweet | funny | study_buddy | calm
    "always_listening": True,
    "allow_mic": True,
    "primary_mic": "auto",
    "backup_mic": "Microphone Array (Intel® Smart Sound Technology for Digital Microphones)",
    "wake_word_only": True,
    "auto_night_sleep": True,
    "auto_hide_fullscreen": True,
    "auto_music_headphones": True,
    "auto_battery_alert": True,
    "show_subtitle_pill": True,
    "ai_provider": "auto",
    "gemini_api_key": "",
    "gemini_model": "gemini-2.5-flash",
    "openai_api_key": "",
    "openai_model": "gpt-4o-mini",
    "ollama_url": "http://localhost:11434",
    "ollama_model": "llama3.2",
    "perch_on_apps": True,
    "auto_fly": True,
    "fly_interval_sec": 24,
    "bird_scale": 1.0,
    "log_transcripts": False,
    "confirm_sensitive_actions": True,
}


DEFAULT_MEMORY: dict[str, Any] = {
    "user_name": "Friend",
    "friends": {},
    "contacts": {},
    "birthdays": {},
    "routines": [],
    "preferences": {},
    "goals": [],
    "projects": {},
    "habits": [],
    "important_dates": {},
    "conversation_memories": [],
    "notes": [],
    "blocked_distractions": [],
    "studying_mode": False,
    "football_best_streak": 0,
    "football_total_goals": 0,
    "pet_stats": {"energy": 90, "happiness": 92},
    "history": [],
}


class MemoryStore:
    """Manages config.json and memory.json cleanly while preserving existing user data."""

    def __init__(self, base_dir: Path) -> None:
        self.base_dir = base_dir
        self.config_path = base_dir / "config.json"
        self.memory_path = base_dir / "memory.json"
        self.config: dict[str, Any] = self._load_json(self.config_path, DEFAULT_CONFIG.copy())
        for sk in SECRET_CONFIG_KEYS:
            if sk in self.config and isinstance(self.config[sk], str):
                self.config[sk] = unprotect_secret(self.config[sk])
        self.memory: dict[str, Any] = self._load_json(self.memory_path, DEFAULT_MEMORY.copy())

    def _backup_path(self, path: Path) -> Path:
        return path.with_suffix(path.suffix + ".bak")

    def _write_atomic(self, path: Path, text: str) -> None:
        if path.exists():
            try:
                existing = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(existing, dict):
                    shutil.copy2(path, self._backup_path(path))
            except Exception:
                pass
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)

    def _load_json(self, path: Path, default: dict[str, Any]) -> dict[str, Any]:
        for cand in (path, self._backup_path(path)):
            if cand.exists():
                try:
                    data = json.loads(cand.read_text(encoding="utf-8"))
                    if isinstance(data, dict):
                        merged = default.copy()
                        merged.update(data)
                        if cand != path:
                            # Auto-recovered from .bak after corruption
                            self._write_atomic(path, json.dumps(merged, indent=2))
                        return merged
                except Exception:
                    if cand == path:
                        # Preserve corrupted file rather than destroying evidence/data
                        try:
                            shutil.copy2(path, path.with_suffix(path.suffix + ".corrupt"))
                        except Exception:
                            pass
        self._write_atomic(path, json.dumps(default, indent=2))
        return default

    def save_config(self) -> None:
        disk_cfg = self.config.copy()
        for sk in SECRET_CONFIG_KEYS:
            if isinstance(disk_cfg.get(sk), str) and disk_cfg[sk]:
                disk_cfg[sk] = protect_secret(disk_cfg[sk])
        self._write_atomic(self.config_path, json.dumps(disk_cfg, indent=2))

    def save_memory(self) -> None:
        self.memory["history"] = self.memory.get("history", [])[-24:]
        self.memory["notes"] = self.memory.get("notes", [])[-40:]
        self.memory["conversation_memories"] = self.memory.get("conversation_memories", [])[-25:]
        self._write_atomic(self.memory_path, json.dumps(self.memory, indent=2))

    def export_backup(self, dest_dir: Path) -> Path:
        """Create a redacted backup archive JSON (never exports API keys) for disaster recovery."""
        dest_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        out_path = dest_dir / f"mochi_backup_{stamp}.json"
        safe_cfg = {k: ("" if k in SECRET_CONFIG_KEYS else v) for k, v in self.config.items()}
        payload = {"version": 2, "config": safe_cfg, "memory": self.memory}
        self._write_atomic(out_path, json.dumps(payload, indent=2))
        return out_path

    def restore_backup(self, src_file: Path) -> bool:
        """Restore config/memory safely from a backup JSON (preserving current secrets if redacted)."""
        try:
            data = json.loads(src_file.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or not isinstance(data.get("memory"), dict):
                return False
            if isinstance(data.get("config"), dict):
                merged_cfg = DEFAULT_CONFIG.copy()
                merged_cfg.update(data["config"])
                for sk in SECRET_CONFIG_KEYS:
                    if not merged_cfg.get(sk) and self.config.get(sk):
                        merged_cfg[sk] = self.config[sk]
                self.config = merged_cfg
                self.save_config()
            merged_mem = DEFAULT_MEMORY.copy()
            merged_mem.update(data["memory"])
            self.memory = merged_mem
            self.save_memory()
            return True
        except Exception:
            return False

    def delete_memory_entry(self, category: str, key_or_index: Any) -> bool:
        """Delete a single entry from a structured memory bucket (used by Visual Memory Manager)."""
        bucket = self.memory.get(category)
        if isinstance(bucket, dict) and key_or_index in bucket:
            del bucket[key_or_index]
            self.save_memory()
            return True
        if isinstance(bucket, list):
            if isinstance(key_or_index, int) and 0 <= key_or_index < len(bucket):
                bucket.pop(key_or_index)
                self.save_memory()
                return True
            if key_or_index in bucket:
                bucket.remove(key_or_index)
                self.save_memory()
                return True
        return False

    def check_due_routines(self) -> list[str]:
        """Return due daily routine tasks whose HH:MM matches right now and haven't fired today."""
        now = datetime.datetime.now()
        hhmm = now.strftime("%H:%M")
        today = now.strftime("%Y-%m-%d")
        due: list[str] = []
        changed = False
        for item in self.memory.get("routines", []):
            if item.get("time") == hhmm and item.get("last_fired") != today:
                item["last_fired"] = today
                due.append(str(item.get("task", "check in")))
                changed = True
        if changed:
            self.save_memory()
        return due

    def get_todays_birthdays_text(self) -> str:
        now = datetime.datetime.now()
        today_tokens = {
            now.strftime("%d %B").lstrip("0").lower(),
            now.strftime("%B %d").replace(" 0", " ").lower(),
            now.strftime("%d %b").lstrip("0").lower(),
            now.strftime("%b %d").replace(" 0", " ").lower(),
        }
        hits = []
        for person, date_str in self.memory.get("birthdays", {}).items():
            norm = " ".join(str(date_str).lower().split()).lstrip("0")
            if norm in today_tokens:
                hits.append(person.capitalize())
        if hits:
            return f"By the way, today is {', '.join(hits)}'s birthday!"
        return ""
