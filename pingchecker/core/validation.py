"""Разбор и валидация адресов; сборка параметров без исключений (для форм GUI)."""

from __future__ import annotations

import ipaddress
import re
from typing import Optional

from .enums import HostKind
from .errors import Issue, ValidationError
from .limits import LARGE_LIST_WARNING
from .models import Host, ProbeParams

_MAX_LEN = 255
_ZONE_RE = re.compile(r"^[A-Za-z0-9_.\-]{1,64}$")
_LABEL_RE = re.compile(r"^[a-z0-9_]([a-z0-9_-]{0,61}[a-z0-9_])?$")
_NUMERIC_RE = re.compile(r"^[0-9.]+$")
_BROADCAST = ipaddress.IPv4Address("255.255.255.255")


def _invalid(raw: str, code: str) -> Host:
    return Host(raw=raw, kind=HostKind.INVALID, error=code)


def parse_host(raw: str) -> Host:
    """
    Никогда не бросает исключений на «плохих» данных: возвращает Host с
    kind=INVALID и кодом ошибки (статус INVALID в таблице).

    Коды: empty, too_long, bad_chars, bad_brackets, bad_ipv4, bad_ipv6,
          bad_zone, forbidden_address, bad_fqdn.

    Принимается: IPv4, IPv6 (в т.ч. [::1] и с zone id), FQDN/IDN, имя без точек.
    Отклоняются: 0.0.0.0, ::, multicast, 255.255.255.255 (нагрузка и
    бессмысленность проверки), числовые «хосты» вроде 1.2.3 или 12345.
    """
    if not isinstance(raw, str):
        raise TypeError("raw must be str")

    text = raw.strip().strip("\ufeff").strip()
    if not text:
        return _invalid(raw, "empty")
    if len(text) > _MAX_LEN:
        return _invalid(raw, "too_long")
    if any(c.isspace() or ord(c) < 0x20 or ord(c) == 0x7F for c in text):
        return _invalid(raw, "bad_chars")

    bracketed = False
    if text.startswith("[") and text.endswith("]"):
        text, bracketed = text[1:-1], True
    elif "[" in text or "]" in text:
        return _invalid(raw, "bad_brackets")

    addr, has_zone, zone = text.partition("%")

    # ---- IPv6 -------------------------------------------------------
    if ":" in addr:
        try:
            ip6 = ipaddress.IPv6Address(addr)
        except ValueError:
            return _invalid(raw, "bad_ipv6")
        if has_zone and not _ZONE_RE.match(zone):
            return _invalid(raw, "bad_zone")
        if ip6.is_unspecified or ip6.is_multicast:
            return _invalid(raw, "forbidden_address")
        return Host(raw, HostKind.IPV6, ip6.compressed, zone if has_zone else None)

    if bracketed:                       # [скобки] допустимы только для IPv6
        return _invalid(raw, "bad_ipv6")
    if has_zone:                        # zone id только у IPv6
        return _invalid(raw, "bad_zone")

    # ---- IPv4 (всё, что состоит только из цифр и точек) -------------
    if _NUMERIC_RE.match(addr):
        try:
            ip4 = ipaddress.IPv4Address(addr)
        except ValueError:
            return _invalid(raw, "bad_ipv4")
        if ip4.is_unspecified or ip4.is_multicast or ip4 == _BROADCAST:
            return _invalid(raw, "forbidden_address")
        return Host(raw, HostKind.IPV4, str(ip4))

    # ---- FQDN / IDN -------------------------------------------------
    name = addr[:-1] if addr.endswith(".") else addr
    if not name:
        return _invalid(raw, "bad_fqdn")
    try:
        ascii_name = name.lower().encode("idna").decode("ascii")
    except UnicodeError:
        return _invalid(raw, "bad_fqdn")
    if len(ascii_name) > 253:
        return _invalid(raw, "bad_fqdn")
    labels = ascii_name.split(".")
    if not all(_LABEL_RE.match(label) for label in labels) or labels[-1].isdigit():
        return _invalid(raw, "bad_fqdn")
    return Host(raw, HostKind.FQDN, ascii_name)


def build_params(**kwargs) -> tuple[Optional[ProbeParams], tuple[Issue, ...]]:
    """Для форм GUI/CLI: (params, ()) либо (None, все найденные проблемы)."""
    try:
        return ProbeParams(**kwargs), ()
    except ValidationError as e:
        return None, e.issues
    except TypeError as e:
        return None, (Issue("params", "bad_arguments", str(e)),)


def list_size_warning(count: int) -> bool:
    """True, если нужно показать предупреждение (запуск НЕ запрещается)."""
    return count > LARGE_LIST_WARNING