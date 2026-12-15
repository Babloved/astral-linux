"""Хранилище профилей: подписки, файлы, VK-туннель."""

from __future__ import annotations

import json
import shutil
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import yaml

from . import converter, util

VK_PROFILE_ID = "vk-tunnel"
VK_PROFILE_NAME = "VK-туннель"


@dataclass
class Profile:
    id: str
    name: str
    kind: str  # "subscription" | "file" | "vk"
    source: str  # URL подписки, путь к исходному файлу или ссылка на звонок
    path: str  # путь к YAML-профилю
    updated_at: float = 0.0
    proxy_types: list[str] = field(default_factory=list)
    proxies_count: int = 0

    @property
    def file(self) -> Path:
        return Path(self.path)

    @property
    def kind_title(self) -> str:
        return {"subscription": "подписка", "file": "файл", "vk": "VK-туннель"}.get(
            self.kind, self.kind
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Profile":
        return cls(
            id=str(data.get("id", "")),
            name=str(data.get("name", "")),
            kind=str(data.get("kind", "file")),
            source=str(data.get("source", "")),
            path=str(data.get("path", "")),
            updated_at=float(data.get("updated_at", 0) or 0),
            proxy_types=list(data.get("proxy_types", []) or []),
            proxies_count=int(data.get("proxies_count", 0) or 0),
        )


def yaml_info(text: str) -> tuple[int, list[str], list[str]]:
    """(число прокси, типы, имена прокси) из Clash YAML."""
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError:
        return 0, [], []
    if not isinstance(data, dict):
        return 0, [], []
    raw = data.get("proxies")
    proxies = [p for p in raw if isinstance(p, dict)] if isinstance(raw, list) else []
    group_types = {"select", "url-test", "fallback", "direct", "load-balance", "relay"}
    types: list[str] = []
    names: list[str] = []
    for proxy in proxies:
        proxy_type = str(proxy.get("type", "")).lower()
        if proxy_type and proxy_type not in group_types and proxy_type not in types:
            types.append(proxy_type)
        name = str(proxy.get("name", "")).strip()
        if name:
            names.append(name)
    return len(proxies), types, names


class ProfileStore:
    def __init__(self, directory: Path | None = None) -> None:
        self.dir = directory or util.profiles_dir()
        self.dir.mkdir(parents=True, exist_ok=True)
        self.index_path = self.dir / "profiles.json"
        self.profiles: list[Profile] = []
        self.load()

    # -- чтение/запись ------------------------------------------------------
    def load(self) -> None:
        try:
            raw = json.loads(self.index_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raw = []
        profiles: list[Profile] = []
        if isinstance(raw, list):
            for item in raw:
                if isinstance(item, dict):
                    profile = Profile.from_dict(item)
                    if profile.id:
                        profiles.append(profile)
        self.profiles = profiles
        self._fix_missing()

    def _fix_missing(self) -> None:
        """Профиль без файла на диске удаляем из индекса (кроме VK)."""
        changed = False
        kept: list[Profile] = []
        for profile in self.profiles:
            if profile.kind != "vk" and not Path(profile.path).exists():
                changed = True
                continue
            kept.append(profile)
        self.profiles = kept
        if changed:
            self.save()

    def save(self) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = self.index_path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps([p.to_dict() for p in self.profiles], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        tmp.replace(self.index_path)

    # -- доступ -------------------------------------------------------------
    def all(self) -> list[Profile]:
        return list(self.profiles)

    def get(self, profile_id: str) -> Profile | None:
        for profile in self.profiles:
            if profile.id == profile_id:
                return profile
        return None

    def by_name(self, name: str) -> Profile | None:
        for profile in self.profiles:
            if profile.name == name:
                return profile
        return None

    def require(self, profile_id: str) -> Profile:
        profile = self.get(profile_id)
        if profile is None:
            raise KeyError(f"Профиль {profile_id} не найден")
        return profile

    def _new_path(self) -> Path:
        return self.dir / f"{uuid.uuid4().hex[:12]}.yaml"

    def _store_profile(self, name: str, kind: str, source: str, text: str) -> Profile:
        path = self._new_path()
        path.write_text(text, encoding="utf-8")
        try:
            path.chmod(0o600)
        except OSError:
            pass
        count, types, _ = yaml_info(text)
        profile = Profile(
            id=uuid.uuid4().hex[:12],
            name=name.strip() or "Профиль",
            kind=kind,
            source=source,
            path=str(path),
            updated_at=time.time(),
            proxy_types=types,
            proxies_count=count,
        )
        self.profiles.append(profile)
        self.save()
        return profile

    # -- добавление ---------------------------------------------------------
    def add_subscription(self, name: str, url: str) -> Profile:
        result = converter.fetch_and_convert(url)
        profile = self._store_profile(name or "Подписка", "subscription", url.strip(), result.yaml)
        if not profile.name:
            profile.name = "Подписка"
        return profile

    def add_file(self, source_path: str | Path, name: str = "") -> Profile:
        path = Path(source_path).expanduser()
        text = path.read_text(encoding="utf-8", errors="replace")
        return self.add_text(text, name or path.stem, source=str(path))

    def add_text(self, text: str, name: str, source: str = "") -> Profile:
        text = text.strip() + "\n"
        if converter.is_clash_config(text):
            return self._store_profile(name, "file", source, text)
        result = converter.convert_text(text)
        return self._store_profile(name, "file", source, result.yaml)

    def update(self, profile_id: str) -> Profile:
        profile = self.require(profile_id)
        if profile.kind == "subscription":
            result = converter.fetch_and_convert(profile.source)
            text = result.yaml
        elif profile.kind == "vk":
            raise ValueError("VK-профиль обновляется при подключении")
        else:
            if not profile.source or not Path(profile.source).exists():
                raise ValueError("Исходный файл профиля не найден")
            text = Path(profile.source).read_text(encoding="utf-8", errors="replace")
            if not converter.is_clash_config(text):
                text = converter.convert_text(text).yaml
        return self._replace_yaml(profile, text)

    def replace_yaml(self, profile_id: str, text: str) -> Profile:
        profile = self.require(profile_id)
        return self._replace_yaml(profile, text)

    def _replace_yaml(self, profile: Profile, text: str) -> Profile:
        profile.file.write_text(text, encoding="utf-8")
        profile.updated_at = time.time()
        count, types, _ = yaml_info(text)
        profile.proxies_count = count
        profile.proxy_types = types
        self.save()
        return profile

    def delete(self, profile_id: str) -> None:
        profile = self.get(profile_id)
        if profile is None:
            return
        try:
            profile.file.unlink(missing_ok=True)
        except OSError:
            pass
        self.profiles = [p for p in self.profiles if p.id != profile_id]
        self.save()

    # -- VK -----------------------------------------------------------------
    def ensure_vk_profile(self) -> Profile:
        profile = self.get(VK_PROFILE_ID)
        if profile is not None:
            return profile
        profile = self.get(VK_PROFILE_ID)
        if profile is None:
            for candidate in self.profiles:
                if candidate.kind == "vk":
                    profile = candidate
                    break
        if profile is None:
            path = self._new_path()
            path.write_text("# VK-туннель: профиль создаётся при подключении\n", encoding="utf-8")
            profile = Profile(
                id=VK_PROFILE_ID,
                name=VK_PROFILE_NAME,
                kind="vk",
                source="",
                path=str(path),
                updated_at=time.time(),
            )
            self.profiles.append(profile)
            self.save()
        return profile
