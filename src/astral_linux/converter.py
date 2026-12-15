"""Конвертер подписок 3x-ui в Clash/Mihomo YAML.

Порт SubscriptionConverter.kt: base64-список vless/trojan/hysteria2/tuic/ss/vmess
превращается в YAML с RU-правилами (российские IP идут напрямую, остальное — в туннель).
"""

from __future__ import annotations

import base64
import binascii
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any

import yaml

SUB_USER_AGENT = "clash.meta/1.19.0"
MAX_SUBSCRIPTION_BYTES = 4 * 1024 * 1024
DEFAULT_MIXED_PORT = 7890
DEFAULT_CONTROLLER = "127.0.0.1:9090"


@dataclass
class ConvertResult:
    yaml: str
    proxies: int
    types: list[str] = field(default_factory=list)


class SubscriptionError(Exception):
    pass


# --------------------------------------------------------------------------- #
# Загрузка
# --------------------------------------------------------------------------- #


def http_get(url: str) -> str:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": SUB_USER_AGENT, "Accept": "*/*"},
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            code = getattr(response, "status", 200)
            if not 200 <= code <= 299:
                raise SubscriptionError(f"HTTP {code}")
            raw = response.read(MAX_SUBSCRIPTION_BYTES + 1)
    except urllib.error.HTTPError as exc:
        raise SubscriptionError(f"HTTP {exc.code}") from exc
    except urllib.error.URLError as exc:
        raise SubscriptionError(f"Нет связи с подпиской: {exc.reason}") from exc
    except OSError as exc:
        raise SubscriptionError(f"Нет связи с подпиской: {exc}") from exc
    if len(raw) > MAX_SUBSCRIPTION_BYTES:
        raise SubscriptionError("Слишком большая подписка")
    return raw.decode("utf-8", errors="replace")


def fetch_and_convert(url: str) -> ConvertResult:
    return convert_text(http_get(url).strip())


def convert_text(text: str) -> ConvertResult:
    text = (text or "").strip()
    if not text:
        raise SubscriptionError("Пустая подписка")

    if is_clash_config(text):
        data = _parse_yaml(text)
        if data is not None:
            proxies = _proxies_from_config(data)
            return ConvertResult(text, len(proxies), _proxy_types(proxies))
        count = len(re.findall(r"(?m)^\s*-\s*name:", text))
        return ConvertResult(text, count, [])

    decoded = decode_if_base64(text)
    links = [line.strip() for line in decoded.splitlines() if "://" in line]
    if not links:
        raise SubscriptionError("В подписке нет ссылок")

    proxies: list[dict[str, Any]] = []
    for index, link in enumerate(links):
        proxy = parse_link(link, index)
        if proxy is not None:
            proxies.append(proxy)
    if not proxies:
        raise SubscriptionError("Не удалось разобрать ни одну ссылку")

    yaml_text = build_yaml(proxies)
    types = list(dict.fromkeys(str(p.get("type", "")).lower() for p in proxies if p.get("type")))
    return ConvertResult(yaml_text, len(proxies), types)


def is_clash_config(text: str) -> bool:
    return "proxies:" in text and ("proxy-groups:" in text or "rules:" in text)


def decode_if_base64(text: str) -> str:
    if "://" in text:
        return text
    compact = re.sub(r"\s+", "", text)
    for decoder in (_b64decode, _b64url_decode):
        try:
            decoded = decoder(compact).decode("utf-8", errors="replace")
        except (binascii.Error, ValueError, UnicodeDecodeError):
            continue
        if "://" in decoded:
            return decoded
    return text


def _b64decode(value: str) -> bytes:
    value = value.replace("-", "+").replace("_", "/")
    padding = (-len(value)) % 4
    return base64.b64decode(value + "=" * padding, validate=False)


def _b64url_decode(value: str) -> bytes:
    padding = (-len(value)) % 4
    return base64.urlsafe_b64decode(value + "=" * padding)


def _parse_yaml(text: str) -> dict[str, Any] | None:
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError:
        return None
    return data if isinstance(data, dict) else None


def _proxies_from_config(data: dict[str, Any]) -> list[dict[str, Any]]:
    proxies = data.get("proxies")
    return [p for p in proxies if isinstance(p, dict)] if isinstance(proxies, list) else []


def _proxy_types(proxies: list[dict[str, Any]]) -> list[str]:
    group_types = {"select", "url-test", "fallback", "direct", "load-balance", "relay"}
    return list(
        dict.fromkeys(
            str(proxy.get("type", "")).lower()
            for proxy in proxies
            if str(proxy.get("type", "")).lower() not in group_types
        )
    )


# --------------------------------------------------------------------------- #
# Одна ссылка -> прокси
# --------------------------------------------------------------------------- #


def parse_link(link: str, index: int) -> dict[str, Any] | None:
    if link.lower().startswith("vmess://"):
        return parse_vmess(link, index)
    try:
        parts = urllib.parse.urlsplit(link)
    except ValueError:
        return None
    scheme = (parts.scheme or "").lower()
    host = parts.hostname
    if not scheme or not host:
        return None
    try:
        port = parts.port
    except ValueError:
        port = None
    if not port or port <= 0:
        port = default_port(scheme)
    if port <= 0:
        return None

    name = urllib.parse.unquote(parts.fragment or "").strip() or f"{scheme}-{index}"
    params = parse_query(parts.query)
    userinfo = urllib.parse.unquote(parts.username or "")
    if parts.password is not None:
        # для tuic: uuid:password; для остальных это редкий случай, но
        # сохраняем как есть, чтобы не потерять данные
        userinfo = userinfo + ":" + urllib.parse.unquote(parts.password)

    if scheme == "vless":
        return parse_vless(parts, userinfo, host, port, name, params)
    if scheme == "trojan":
        return parse_trojan(userinfo, host, port, name, params)
    if scheme in ("hysteria2", "hy2"):
        return parse_hysteria2(userinfo, host, port, name, params)
    if scheme == "tuic":
        return parse_tuic(userinfo, host, port, name, params)
    if scheme == "ss":
        return parse_shadowsocks(userinfo, host, port, name)
    return None


def parse_vless(
    parts: urllib.parse.SplitResult,
    uuid: str,
    host: str,
    port: int,
    name: str,
    params: dict[str, str],
) -> dict[str, Any] | None:
    if not uuid:
        return None
    security = params.get("security", "none") or "none"
    network = params.get("type", "tcp") or "tcp"
    sni = params.get("sni", "") or host
    result: dict[str, Any] = {
        "name": name,
        "type": "vless",
        "server": host,
        "port": port,
        "uuid": uuid,
        "network": network,
        "udp": True,
        "tls": security in ("tls", "reality"),
        "servername": sni,
    }
    if params.get("fp"):
        result["client-fingerprint"] = params["fp"]
    if params.get("alpn"):
        result["alpn"] = [x for x in params["alpn"].split(",") if x]
    if params.get("flow"):
        result["flow"] = params["flow"]
    if security == "reality":
        result["reality-opts"] = {
            "public-key": params.get("pbk", ""),
            "short-id": params.get("sid", ""),
        }
    if network == "ws":
        result["ws-opts"] = {
            "path": params.get("path") or "/",
            "headers": {"Host": params.get("host") or sni},
        }
    elif network == "grpc":
        result["grpc-opts"] = {"grpc-service-name": params.get("serviceName", "")}
    if params.get("allowInsecure") == "1" or params.get("insecure") == "1":
        result["skip-cert-verify"] = True
    return result


def parse_trojan(
    password: str, host: str, port: int, name: str, params: dict[str, str]
) -> dict[str, Any] | None:
    if not password:
        return None
    sni = params.get("sni", "") or host
    result: dict[str, Any] = {
        "name": name,
        "type": "trojan",
        "server": host,
        "port": port,
        "password": password,
        "sni": sni,
        "udp": True,
    }
    if params.get("alpn"):
        result["alpn"] = [x for x in params["alpn"].split(",") if x]
    if params.get("fp"):
        result["client-fingerprint"] = params["fp"]
    if params.get("type") == "ws":
        result["network"] = "ws"
        result["ws-opts"] = {
            "path": params.get("path") or "/",
            "headers": {"Host": params.get("host") or sni},
        }
    if params.get("allowInsecure") == "1" or params.get("insecure") == "1":
        result["skip-cert-verify"] = True
    return result


def parse_hysteria2(
    password: str, host: str, port: int, name: str, params: dict[str, str]
) -> dict[str, Any] | None:
    if not password:
        return None
    sni = params.get("sni", "") or host
    alpn = [x for x in (params.get("alpn") or "").split(",") if x] or ["h3"]
    result: dict[str, Any] = {
        "name": name,
        "type": "hysteria2",
        "server": host,
        "port": port,
        "password": password,
        "sni": sni,
        "alpn": alpn,
    }
    if params.get("obfs"):
        result["obfs"] = params["obfs"]
        result["obfs-password"] = params.get("obfs-password", "")
    if params.get("insecure") == "1" or params.get("allowInsecure") == "1":
        result["skip-cert-verify"] = True
    return result


def parse_tuic(
    userinfo: str, host: str, port: int, name: str, params: dict[str, str]
) -> dict[str, Any] | None:
    if not userinfo:
        return None
    if ":" in userinfo:
        uuid, password = userinfo.split(":", 1)
    else:
        uuid, password = userinfo, ""
    sni = params.get("sni", "") or host
    alpn = [x for x in (params.get("alpn") or "").split(",") if x] or ["h3"]
    result: dict[str, Any] = {
        "name": name,
        "type": "tuic",
        "server": host,
        "port": port,
        "uuid": uuid,
        "password": password,
        "sni": sni,
        "alpn": alpn,
        "congestion-controller": params.get("congestion_control") or "bbr",
        "udp-relay-mode": params.get("udp_relay_mode") or "native",
    }
    if params.get("allow_insecure") == "1" or params.get("insecure") == "1":
        result["skip-cert-verify"] = True
    return result


def parse_shadowsocks(
    userinfo: str, host: str, port: int, name: str
) -> dict[str, Any] | None:
    if not userinfo:
        return None
    if ":" in userinfo:
        method, password = userinfo.split(":", 1)
    else:
        try:
            decoded = _b64url_decode(userinfo).decode("utf-8", errors="strict")
        except (binascii.Error, ValueError, UnicodeDecodeError):
            return None
        if ":" not in decoded:
            return None
        method, password = decoded.split(":", 1)
    if not method:
        return None
    return {
        "name": name,
        "type": "ss",
        "server": host,
        "port": port,
        "cipher": method,
        "password": password,
        "udp": True,
    }


def parse_vmess(link: str, index: int) -> dict[str, Any] | None:
    payload = link.split("://", 1)[1]
    try:
        text = _b64decode(payload).decode("utf-8", errors="strict")
        data = json.loads(text)
    except (binascii.Error, ValueError, UnicodeDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    host = str(data.get("add", "") or "")
    try:
        port = int(data.get("port", 443))
    except (TypeError, ValueError):
        port = 443
    uuid = str(data.get("id", "") or "")
    if not host or not uuid or port <= 0:
        return None

    name = str(data.get("ps", "") or "") or f"vmess-{index}"
    network = str(data.get("net", "tcp") or "tcp")
    tls = str(data.get("tls", "")).lower() == "tls"
    try:
        alter_id = int(data.get("aid", 0) or 0)
    except (TypeError, ValueError):
        alter_id = 0
    result: dict[str, Any] = {
        "name": name,
        "type": "vmess",
        "server": host,
        "port": port,
        "uuid": uuid,
        "alterId": alter_id,
        "cipher": str(data.get("scy", "auto") or "auto"),
        "network": network,
        "tls": tls,
        "udp": True,
    }
    sni = str(data.get("sni", "") or "") or str(data.get("host", "") or "") or host
    result["servername"] = sni
    alpn = str(data.get("alpn", "") or "")
    if alpn:
        result["alpn"] = [x for x in alpn.split(",") if x]
    fp = str(data.get("fp", "") or "")
    if fp:
        result["client-fingerprint"] = fp
    if network == "ws":
        result["ws-opts"] = {
            "path": str(data.get("path", "/") or "/"),
            "headers": {"Host": str(data.get("host", "") or sni)},
        }
    if network == "grpc":
        result["grpc-opts"] = {"grpc-service-name": str(data.get("path", "") or "")}
    return result


# --------------------------------------------------------------------------- #
# Сборка YAML
# --------------------------------------------------------------------------- #


def build_yaml(proxies: list[dict[str, Any]]) -> str:
    names: list[str] = []
    normalized: list[dict[str, Any]] = []
    for index, proxy in enumerate(proxies):
        base_name = str(proxy.get("name") or "").strip() or f"proxy-{index}"
        name = base_name
        suffix = 2
        while name in names:
            name = f"{base_name} #{suffix}"
            suffix += 1
        names.append(name)
        entry = dict(proxy)
        entry["name"] = name
        normalized.append(entry)

    config: dict[str, Any] = {
        "mixed-port": DEFAULT_MIXED_PORT,
        "allow-lan": False,
        "mode": "rule",
        "log-level": "info",
        "external-controller": DEFAULT_CONTROLLER,
        "dns": {
            "enable": True,
            "enhanced-mode": "fake-ip",
            "fake-ip-range": "198.18.0.1/16",
            "nameserver": ["77.88.8.8", "1.1.1.1"],
            "fallback": ["https://1.1.1.1/dns-query"],
        },
        "proxies": normalized,
        "proxy-groups": [
            {
                "name": "AUTO",
                "type": "url-test",
                "url": "http://www.gstatic.com/generate_204",
                "interval": 300,
                "tolerance": 50,
                "proxies": list(names),
            },
            {
                "name": "ASTRAL",
                "type": "select",
                "proxies": ["AUTO", *names, "DIRECT"],
            },
        ],
        "rules": [
            "IP-CIDR,10.0.0.0/8,DIRECT,no-resolve",
            "IP-CIDR,172.16.0.0/12,DIRECT,no-resolve",
            "IP-CIDR,192.168.0.0/16,DIRECT,no-resolve",
            "IP-CIDR,127.0.0.0/8,DIRECT,no-resolve",
            "IP-CIDR,100.64.0.0/10,DIRECT,no-resolve",
            "GEOIP,RU,DIRECT",
            "MATCH,ASTRAL",
        ],
    }
    body = yaml.safe_dump(
        config, allow_unicode=True, sort_keys=False, default_flow_style=False
    )
    return "# Астрал: подписка сконвертирована автоматически\n" + body


def parse_query(raw: str | None) -> dict[str, str]:
    if not raw:
        return {}
    result: dict[str, str] = {}
    for part in raw.split("&"):
        if not part:
            continue
        if "=" in part:
            key, value = part.split("=", 1)
            result[urllib.parse.unquote(key)] = urllib.parse.unquote(value)
        else:
            result[urllib.parse.unquote(part)] = ""
    return result


def default_port(scheme: str) -> int:
    if scheme in ("vless", "trojan", "tuic", "hysteria2", "hy2"):
        return 443
    if scheme == "ss":
        return 8388
    return -1
