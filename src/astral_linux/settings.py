"""Настройки приложения (JSON в ~/.config/astral-linux/settings.json)."""

from __future__ import annotations

import json
import secrets
from pathlib import Path
from typing import Any

from . import util

DEFAULTS: dict[str, Any] = {
    "mixed_port": util.DEFAULT_MIXED_PORT,
    "controller_port": util.DEFAULT_CONTROLLER_PORT,
    "mode": "rule",
    "log_level": "info",
    "exclude_patterns": util.DEFAULT_EXCLUDE_PATTERNS,
    "geoip_enabled": True,
    "allow_lan": False,  # намеренно только 127.0.0.1
    "controller_secret": "",
    "active_profile": "",
    "vk_cookies": "",
    "vk_device_id": "",
    "vk_manual_link": "",
    "vk_use_manual_link": False,
    "minimize_to_tray": True,
    "auto_connect": False,
    "autostart": False,
}


class Settings:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or util.settings_path()
        self.data: dict[str, Any] = dict(DEFAULTS)
        self.load()

    def load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raw = {}
        if isinstance(raw, dict):
            self.data.update(raw)
        if not self.data.get("controller_secret"):
            self.data["controller_secret"] = secrets.token_urlsafe(18)
            self.save()

    def save(self) -> None:
        util.config_dir().mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
        try:
            tmp.chmod(0o600)
        except OSError:
            pass
        tmp.replace(self.path)

    def get(self, key: str, default: Any = None) -> Any:
        return self.data.get(key, DEFAULTS.get(key, default))

    def set(self, key: str, value: Any) -> None:
        self.data[key] = value


def clamp_port(value: Any, default: int) -> int:
    try:
        port = int(value)
    except (TypeError, ValueError):
        return default
    return port if 1 <= port <= 65535 else default
