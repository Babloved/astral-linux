"""Автозапуск Астрала при входе в систему (XDG autostart)."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

from . import APP_ID, APP_NAME, util


def autostart_dir() -> Path:
    """Каталог автозапуска: ~/.config/autostart (или $ASTRAL_AUTOSTART_DIR)."""
    override = os.environ.get("ASTRAL_AUTOSTART_DIR")
    if override:
        return Path(override).expanduser()
    xdg = os.environ.get("XDG_CONFIG_HOME")
    return (Path(xdg).expanduser() if xdg else Path.home() / ".config") / "autostart"


def autostart_path() -> Path:
    return autostart_dir() / f"{APP_ID}.desktop"


def _exec_quote(arg: str) -> str:
    if any(ch in arg for ch in ' \t\n"\'\\'):
        return '"' + arg.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return arg


def launch_command() -> list[str]:
    """Команда запуска приложения для .desktop (AppImage или установленный astral)."""
    appimage = os.environ.get("APPIMAGE", "").strip()
    if appimage and Path(appimage).exists():
        return [appimage, "--minimized"]
    launcher = shutil.which("astral")
    if launcher:
        return [launcher, "--minimized"]
    candidate = util.bin_dir() / "astral"
    if candidate.exists():
        return [str(candidate), "--minimized"]
    return [sys.executable, "-m", "astral_linux", "--minimized"]


def desktop_entry() -> str:
    command = " ".join(_exec_quote(part) for part in launch_command())
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Version=1.0\n"
        f"Name={APP_NAME}\n"
        "Comment=Автозапуск Астрала с автоподключением\n"
        f"Exec={command}\n"
        "Icon=astral-linux\n"
        "Terminal=false\n"
        "NoDisplay=true\n"
        "X-GNOME-Autostart-enabled=true\n"
    )


def is_enabled() -> bool:
    return autostart_path().is_file()


def enable() -> Path:
    path = autostart_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(desktop_entry(), encoding="utf-8")
    try:
        path.chmod(0o644)
    except OSError:
        pass
    return path


def disable() -> None:
    try:
        autostart_path().unlink()
    except FileNotFoundError:
        pass


def sync(enabled: bool) -> None:
    """Включает или выключает автозапуск в соответствии с настройкой."""
    if enabled:
        enable()
    else:
        disable()
