"""RU-маршруты: порт AstralRules.kt (пользовательские исключения из туннеля).

Поддерживается:
  *.ru            -> DOMAIN-SUFFIX,ru,DIRECT
  *netcraze.net   -> DOMAIN-SUFFIX,netcraze.net,DIRECT
  *ozon*          -> DOMAIN-KEYWORD,ozon,DIRECT
  192.168.*.*     -> IP-CIDR,192.168.0.0/16,DIRECT,no-resolve
  10.0.0.0/8      -> IP-CIDR,10.0.0.0/8,DIRECT,no-resolve
"""

from __future__ import annotations

import ipaddress
import re

DEFAULT_PATTERNS = (
    "*.ru, 192.168.*.*, *netcraze.net, *netcraze.io, *ozon*, "
    "*keenetic.pro, *.local, *yandex*"
)


def build(patterns: str) -> list[str]:
    """Превращает строку шаблонов в список правил mihomo (без MATCH)."""
    result: list[str] = []
    seen: set[str] = set()
    for raw in re.split(r"[,;\n]", patterns or ""):
        rule = _parse(raw.strip())
        if rule and rule not in seen:
            seen.add(rule)
            result.append(rule)
    return result


def _parse(raw: str) -> str | None:
    value = raw.strip().lower()
    if not value:
        return None
    if value.startswith("http://") or value.startswith("https://"):
        return None

    if "/" in value and _looks_ip(value.split("/", 1)[0]):
        cidr = _normalize_cidr(value)
        if cidr:
            return f"IP-CIDR,{cidr},DIRECT,no-resolve"
        return None

    if _looks_ip(value):
        if "*" in value:
            cidr = _wildcard_cidr(value)
            return f"IP-CIDR,{cidr},DIRECT,no-resolve" if cidr else None
        return f"IP-CIDR,{value}/32,DIRECT,no-resolve"

    domain = value.lstrip(".")
    if not domain or domain == "*":
        return None

    leading = domain.startswith("*")
    trailing = domain.endswith("*")
    clean = domain.strip("*").strip(".")
    if not clean:
        return None

    if leading and trailing:
        return f"DOMAIN-KEYWORD,{clean},DIRECT"
    if leading or trailing:
        # *foo -> суффикс (как в Kotlin: leading -> DOMAIN-SUFFIX,
        # trailing -> DOMAIN-KEYWORD)
        return (
            f"DOMAIN-SUFFIX,{clean},DIRECT"
            if leading
            else f"DOMAIN-KEYWORD,{clean},DIRECT"
        )
    return f"DOMAIN-SUFFIX,{clean},DIRECT"


def _looks_ip(value: str) -> bool:
    return bool(value) and all(ch.isdigit() or ch in ".*" for ch in value)


def _wildcard_cidr(value: str) -> str | None:
    """Только хвостовые маски: 192.168.*.* -> 192.168.0.0/16."""
    parts = value.split(".")
    if len(parts) != 4:
        return None
    first_wildcard = -1
    octets = [0, 0, 0, 0]
    for index, part in enumerate(parts):
        if part == "*":
            if first_wildcard < 0:
                first_wildcard = index
            octets[index] = 0
        else:
            if first_wildcard >= 0:
                return None
            if not part.isdigit():
                return None
            number = int(part)
            if number > 255:
                return None
            octets[index] = number
    if first_wildcard < 0:
        return value + "/32"
    prefix = first_wildcard * 8
    return "{}/{}".format(".".join(str(o) for o in octets), prefix)


def _normalize_cidr(value: str) -> str | None:
    try:
        network = ipaddress.ip_network(value, strict=False)
    except ValueError:
        return None
    return str(network)
