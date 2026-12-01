"""Перечисления. Импортировать только отсюда."""

from enum import Enum


class ProbeStatus(str, Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    OK = "OK"                        # получены все ответы
    PARTIAL = "PARTIAL"              # 0 < потери < 100 %, проверка завершена
    UNAVAILABLE = "UNAVAILABLE"      # ни одного ответа, проверка завершена
    DNS_ERROR = "DNS_ERROR"
    NETWORK_ERROR = "NETWORK_ERROR"
    INVALID = "INVALID"
    DUPLICATE = "DUPLICATE"
    CANCELLED = "CANCELLED"          # проверка прервана до завершения

    @property
    def is_terminal(self) -> bool:
        return self not in _NON_TERMINAL


_NON_TERMINAL = frozenset({ProbeStatus.PENDING, ProbeStatus.RUNNING})


class ProbeProtocol(str, Enum):
    ICMP = "ICMP"
    TCP = "TCP"


class IPFamily(str, Enum):
    AUTO = "auto"
    IPV4 = "ipv4"
    IPV6 = "ipv6"


class HostKind(str, Enum):
    IPV4 = "ipv4"
    IPV6 = "ipv6"
    FQDN = "fqdn"
    INVALID = "invalid"


class PingOutcome(str, Enum):
    REPLY = "reply"          # получен корректный ответ, есть RTT
    TIMEOUT = "timeout"      # ответа нет
    ERROR = "error"          # ответ-ошибка или сбой отправки (см. ErrorKind)
    CANCELLED = "cancelled"  # запрос прерван Stop; в статистику НЕ входит


class ErrorKind(str, Enum):
    NO_PERMISSION = "no_permission"
    UNREACHABLE = "unreachable"
    TTL_EXPIRED = "ttl_expired"
    FRAGMENTATION_NEEDED = "fragmentation_needed"
    CONNECTION_REFUSED = "connection_refused"   # TCP RST
    SOCKET_ERROR = "socket_error"
    INTERNAL = "internal"


class ExportFormat(str, Enum):
    CSV = "csv"
    JSON = "json"
    XLSX = "xlsx"


class Theme(str, Enum):
    LIGHT = "light"
    DARK = "dark"
    SYSTEM = "system"


class AppLanguage(str, Enum):
    RU = "ru"
    EN = "en"