"""Create permanent Desktop, Start Menu, and Windows Startup shortcuts for Mochi Bird."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys


BASE_DIR = Path(__file__).resolve().parent
APP_PATH = BASE_DIR / "app.py"
ICON_PATH = BASE_DIR / "assets" / "sprites" / "bird.ico"


def get_pythonw() -> Path:
    pw = Path(sys.executable).with_name("pythonw.exe")
    return pw if pw.exists() else Path(sys.executable)


def create_shortcut(lnk_path: Path, target: Path, args: str, workdir: Path, icon: Path, desc: str) -> None:
    if not lnk_path.parent.exists():
        lnk_path.parent.mkdir(parents=True, exist_ok=True)
    ps = (
        f'$ws = New-Object -ComObject WScript.Shell; '
        f'$sc = $ws.CreateShortcut("{lnk_path}"); '
        f'$sc.TargetPath = "{target}"; '
        f'$sc.Arguments = "{args}"; '
        f'$sc.WorkingDirectory = "{workdir}"; '
        f'$sc.IconLocation = "{icon}"; '
        f'$sc.Description = "{desc}"; '
        f'$sc.Save()'
    )
    subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
        creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        check=True,
    )


def main() -> None:
    pythonw = get_pythonw()
    desktop_dir = Path.home() / "Desktop"
    appdata = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    programs_dir = appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs"
    startup_dir = programs_dir / "Startup"

    # Remove old Sky Blue Bird shortcuts if present
    for old_lnk in [
        desktop_dir / "Sky Blue Bird.lnk",
        programs_dir / "Sky Blue Bird.lnk",
        startup_dir / "SkyBlueBirdCompanion.lnk",
    ]:
        if old_lnk.exists():
            old_lnk.unlink()

    args = f'`"{APP_PATH}`"'
    desc = "Mochi Bird - Live Voice Desktop Companion (Ctrl+M)"

    for dest in [
        desktop_dir / "Mochi Bird.lnk",
        programs_dir / "Mochi Bird.lnk",
        startup_dir / "Mochi Bird.lnk",
    ]:
        create_shortcut(dest, pythonw, args, BASE_DIR, ICON_PATH, desc)
        print(f"Saved shortcut: {dest}")

    bat_path = BASE_DIR / "Start_Mochi.bat"
    bat_path.write_text(f'@echo off\r\nstart "" "{pythonw}" "{APP_PATH}"\r\n', encoding="utf-8")
    print(f"Saved launcher: {bat_path}")


if __name__ == "__main__":
    main()
