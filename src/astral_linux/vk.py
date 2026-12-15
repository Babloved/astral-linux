"""VK: cookies из браузера, web_token, запрос ссылки на звонок у бота.

Порт VkApiTransport.kt / AstralApi.kt / VkLoginActivity.kt.
"""

from __future__ import annotations

import json
import re
import shutil
import sqlite3
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable

from . import util

UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
LINK_RE = re.compile(r"https://vk\.ru/call/join/[A-Za-z0-9_-]+")
JOIN_PREFIX = "https://vk.ru/call/join/"


class VkError(Exception):
    pass


# --------------------------------------------------------------------------- #
# HTTP
# --------------------------------------------------------------------------- #


def _post_form(url: str, data: dict[str, str] | None = None, cookies: str = "") -> str:
    body = urllib.parse.urlencode(data or {}).encode("utf-8")
    headers = {
        "Content-Type": "application/x-www-form-urlencoded",
        "User-Agent": UA,
        "Origin": "https://vk.ru",
        "Referer": "https://vk.ru/",
        "Accept": "application/json",
    }
    if cookies.strip():
        headers["Cookie"] = cookies.strip()
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:200]
        raise VkError(f"VK HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise VkError(f"Нет связи с VK: {exc.reason}") from exc
    except OSError as exc:
        raise VkError(f"Нет связи с VK: {exc}") from exc


def _json(text: str) -> dict:
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise VkError("VK вернул не JSON") from exc
    return data if isinstance(data, dict) else {}


def _api_error(data: dict) -> str:
    error = data.get("error")
    if isinstance(error, dict):
        message = str(error.get("error_msg") or error.get("error_code") or "")
        return message
    return str(error or "")


# --------------------------------------------------------------------------- #
# Web token / API
# --------------------------------------------------------------------------- #


def web_token(cookies: str) -> str:
    if not cookies.strip():
        return ""
    data = _json(
        _post_form(
            "https://login.vk.ru/?act=web_token",
            {"version": "1", "app_id": util.VK_APP_ID},
            cookies,
        )
    )
    token = str((data.get("data") or {}).get("access_token") or "")
    return token


def check_cookies(cookies: str) -> tuple[bool, str]:
    """Проверяет cookies через web_token. Возвращает (ok, сообщение)."""
    try:
        token = web_token(cookies)
    except VkError as exc:
        return False, str(exc)
    if not token:
        error = _post_form("https://login.vk.ru/?act=web_token", {"version": "1", "app_id": util.VK_APP_ID}, cookies)
        return False, "VK не принял cookies (нужен вход в аккаунт): " + error[:160]
    return True, ""


def api(token: str, method: str, params: dict[str, str] | None = None) -> dict:
    payload = {"v": util.VK_API_VERSION, "access_token": token}
    if params:
        payload.update(params)
    data = _json(_post_form("https://api.vk.com/method/" + method, payload))
    error = _api_error(data)
    if error:
        raise VkError(f"VK API {method}: {error}")
    return data


def join_lazar(token: str) -> bool:
    """Подписывает аккаунт на сообщество lazar (как Android-приложение)."""
    try:
        data = api(token, "groups.join", {"group_id": util.VK_LAZAR_GROUP})
        return data.get("response") == 1
    except VkError:
        return False


def last_message_id(token: str) -> int:
    try:
        data = api(
            token,
            "messages.getHistory",
            {"peer_id": util.VK_BOT_PEER_ID, "count": "1"},
        )
    except VkError:
        return 0
    items = (data.get("response") or {}).get("items") or []
    if not items or not isinstance(items[0], dict):
        return 0
    item = items[0]
    return int(item.get("conversation_message_id") or item.get("id") or 0)


def send_connect(token: str, device_id: str) -> bool:
    try:
        api(
            token,
            "messages.send",
            {
                "peer_id": util.VK_BOT_PEER_ID,
                "message": f"/connect {device_id}".strip(),
                "random_id": str(int(time.time() * 1000)),
            },
        )
        return True
    except VkError:
        return False


def find_link(token: str, device_id: str, min_id: int) -> str | None:
    try:
        data = api(
            token,
            "messages.getHistory",
            {"peer_id": util.VK_BOT_PEER_ID, "count": "20"},
        )
    except VkError:
        return None
    items = (data.get("response") or {}).get("items") or []
    fallback: str | None = None
    for item in items:
        if not isinstance(item, dict):
            continue
        message_id = int(item.get("conversation_message_id") or item.get("id") or 0)
        if min_id > 0 and message_id <= min_id:
            continue
        text = str(item.get("text") or "")
        from_bot = int(item.get("from_id") or 0) == util.VK_BOT_PEER_INT
        if device_id and device_id in text:
            match = LINK_RE.search(text.split(device_id, 1)[1] if device_id in text else text)
            if match:
                return match.group(0)
        if not from_bot:
            continue
        match = LINK_RE.search(text)
        if match and fallback is None:
            fallback = match.group(0)
        for attachment in item.get("attachments") or []:
            if not isinstance(attachment, dict):
                continue
            link = (
                ((attachment.get("link") or {}).get("button") or {}).get("action") or {}
            ).get("url") or (attachment.get("link") or {}).get("url") or ""
            if isinstance(link, str) and link.startswith(JOIN_PREFIX):
                if fallback is None:
                    fallback = link
    return fallback


def request_link(
    cookies: str,
    device_id: str,
    on_stage: Callable[[str], None] | None = None,
    attempts: int = 180,
    interval: float = 0.5,
) -> tuple[str, str]:
    """Просит бота поднять звонок через /connect и ждёт ссылку.

    Возвращает (ссылка, токен). Бросает VkError, если бот не ответил.
    """
    stage = on_stage or (lambda _s: None)
    stage("token")
    token = web_token(cookies)
    if not token:
        raise VkError("VK не выдал web_token — cookies недействительны, войдите в VK заново")
    join_lazar(token)
    stage("send")
    baseline = last_message_id(token)
    if not send_connect(token, device_id):
        raise VkError("Не удалось отправить /connect боту")
    stage("wait")
    for _ in range(attempts):
        time.sleep(interval)
        link = find_link(token, device_id, baseline)
        if link:
            stage("link")
            return link, token
    raise VkError("Бот не прислал ссылку за отведённое время")


def resolve_link(
    cookies: str,
    device_id: str,
    manual_link: str = "",
    use_manual: bool = False,
    on_stage: Callable[[str], None] | None = None,
) -> str:
    """Ссылка на звонок: вручную или через бота."""
    if use_manual and manual_link.strip():
        return manual_link.strip()
    link, _token = request_link(cookies, device_id, on_stage)
    return link


# --------------------------------------------------------------------------- #
# Cookies: ручной ввод и импорт из Firefox
# --------------------------------------------------------------------------- #


def normalize_cookies(text: str) -> str:
    """Принимает header-string ('a=b; c=d'), JSON-список/словарь Cookie-Editor."""
    raw = (text or "").strip()
    if not raw:
        return ""
    if raw.lower().startswith("cookie:"):
        raw = raw.split(":", 1)[1].strip()
    if raw.startswith("[") or raw.startswith("{"):
        try:
            data = json.loads(raw)
        except ValueError:
            data = None
        items: list[tuple[str, str]] = []
        if isinstance(data, list):
            for entry in data:
                if isinstance(entry, dict) and entry.get("name") is not None:
                    items.append((str(entry.get("name")), str(entry.get("value", ""))))
        elif isinstance(data, dict):
            if isinstance(data.get("cookies"), list):
                for entry in data["cookies"]:
                    if isinstance(entry, dict) and entry.get("name") is not None:
                        items.append((str(entry.get("name")), str(entry.get("value", ""))))
            else:
                items = [(str(k), str(v)) for k, v in data.items() if isinstance(v, (str, int, float))]
        if items:
            return _join_cookies(items)
    parts: list[tuple[str, str]] = []
    for chunk in raw.replace("\n", ";").split(";"):
        chunk = chunk.strip()
        if "=" not in chunk:
            continue
        name, value = chunk.split("=", 1)
        name = name.strip()
        if name:
            parts.append((name, value.strip()))
    return _join_cookies(parts)


def _join_cookies(items: list[tuple[str, str]]) -> str:
    seen: dict[str, str] = {}
    for name, value in items:
        if name not in seen:
            seen[name] = value
    return "; ".join(f"{name}={value}" for name, value in seen.items())


def _firefox_profile_dirs() -> list[Path]:
    home = Path.home()
    roots = [
        home / ".mozilla" / "firefox",
        home / "snap" / "firefox" / "common" / ".mozilla" / "firefox",
        home / ".var" / "app" / "org.mozilla.firefox" / ".mozilla" / "firefox",
        home / ".mozilla" / "firefox" / "Profiles",
    ]
    found: list[Path] = []
    for root in roots:
        if not root.is_dir():
            continue
        try:
            for db in root.glob("*/cookies.sqlite"):
                found.append(db)
        except OSError:
            continue
        if root.name == "Profiles":
            try:
                for db in root.glob("*/*/cookies.sqlite"):
                    found.append(db)
            except OSError:
                continue
    return found


def import_firefox_cookies() -> str:
    """Собирает cookies VK из последнего профиля Firefox (с учётом -wal)."""
    databases = _firefox_profile_dirs()
    if not databases:
        raise VkError("Firefox не найден (нет cookies.sqlite). Войдите в VK и повторите.")
    databases.sort(key=lambda p: p.stat().st_mtime if p.exists() else 0, reverse=True)

    last_error = ""
    for db in databases:
        tmp_dir = tempfile.mkdtemp(prefix="astral-ff-")
        try:
            copy = Path(tmp_dir) / "cookies.sqlite"
            shutil.copyfile(db, copy)
            for suffix in ("-wal", "-shm"):
                sidecar = Path(str(db) + suffix)
                if sidecar.exists():
                    try:
                        shutil.copyfile(sidecar, Path(str(copy) + suffix))
                    except OSError:
                        pass
            connection = sqlite3.connect(str(copy))
            try:
                rows = connection.execute(
                    "select name, value, host, path, expiry, isSecure, isHttpOnly "
                    "from moz_cookies "
                    "where host like '%vk.ru%' or host like '%vk.com%' "
                    "or host like '%vk.me%' or host like '%userapi.com%'"
                ).fetchall()
            finally:
                connection.close()
        except (OSError, sqlite3.Error) as exc:
            last_error = str(exc)
            continue
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

        now = int(time.time())
        items: list[tuple[str, str]] = []
        for name, value, _host, _path, expiry, _secure, _http in rows:
            if expiry and int(expiry) > 0 and int(expiry) < now:
                continue
            if name and value is not None:
                items.append((str(name), str(value)))
        header = _join_cookies(items)
        if "remixsid=" in header or "remixuacck=" in header:
            return header
        if header:
            last_error = "В Firefox нет входа в VK (нет remixsid)"
    raise VkError(last_error or "В Firefox не найдены cookies VK — войдите на vk.ru и повторите")
