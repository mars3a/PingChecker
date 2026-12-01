"""Модели данных ядра."""

from __future__ import annotations

import threading
from collections import deque
from dataclasses import dataclass
from typing import Optional

from .enums import (
    ErrorKind, HostKind, IPFamily, PingOutcome, ProbeProtocol, ProbeStatus,
)
from .errors import Issue, ValidationError
from .limits import (
    COUNT_RANGE, DEFAULT_WORKERS, HISTORY_POINTS, INTERVAL_MS_RANGE,
    PACKET_SIZE_RANGE, PORT_RANGE, TIMEOUT_MS_RANGE, TTL_RANGE, WORKERS_RANGE,
)
from .statistics import RTTAccumulator, RTTStats, validate_rtt


# --------------------------------------------------------------------------
# Адреса
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class Host:
    """
    Адрес из списка. Создаётся через validation.parse_host().

    value — нормализованная форма: IP в каноническом виде либо FQDN в
    нижнем регистре в ASCII (IDNA). Для INVALID value пуст, error — код.
    """

    raw: str
    kind: HostKind
    value: str = ""
    zone_id: Optional[str] = None
    error: Optional[str] = None

    @property
    def is_valid(self) -> bool:
        return self.kind is not HostKind.INVALID

    @property
    def key(self) -> tuple:
        """Ключ дедупликации."""
        return (self.kind, self.value, self.zone_id)


@dataclass(frozen=True)
class ResolvedTarget:
    """Конкретный IP, который будет проверяться."""

    ip: str
    family: IPFamily            # только IPV4 или IPV6
    zone_id: Optional[str] = None

    def __post_init__(self) -> None:
        if self.family not in (IPFamily.IPV4, IPFamily.IPV6):
            raise ValueError("ResolvedTarget.family must be IPV4 or IPV6")
        if self.zone_id is not None and self.family is not IPFamily.IPV6:
            raise ValueError("zone_id is valid only for IPv6")


# --------------------------------------------------------------------------
# Параметры проверки
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class ProbeParams:
    """
    Параметры запуска (ТЗ §4.3). Невалидный объект создать невозможно:
    __post_init__ выбрасывает ValidationError со ВСЕМИ найденными проблемами.

    Семантика interval/timeout (реализует scheduler): следующий запрос к
    адресу стартует не раньше interval после старта предыдущего И не раньше
    его завершения.
    """

    count: int = 4
    interval_ms: int = 1000
    timeout_ms: int = 1000
    packet_size: int = 32
    ttl: Optional[int] = None
    dont_fragment: bool = False
    protocol: ProbeProtocol = ProbeProtocol.ICMP
    tcp_port: Optional[int] = None
    tcp_fallback: bool = False
    ip_family: IPFamily = IPFamily.AUTO
    max_workers: int = DEFAULT_WORKERS

    def __post_init__(self) -> None:
        issues = self.find_issues()
        if issues:
            raise ValidationError(issues)

    def find_issues(self) -> list[Issue]:
        issues: list[Issue] = []

        def check_int(name: str, rng: tuple[int, int], optional: bool = False) -> None:
            value = getattr(self, name)
            if value is None and optional:
                return
            if isinstance(value, bool) or not isinstance(value, int):
                issues.append(Issue(name, "not_integer"))
            elif not rng[0] <= value <= rng[1]:
                issues.append(Issue(name, "out_of_range", f"{rng[0]}..{rng[1]}"))

        check_int("count", COUNT_RANGE)
        check_int("interval_ms", INTERVAL_MS_RANGE)
        check_int("timeout_ms", TIMEOUT_MS_RANGE)
        check_int("packet_size", PACKET_SIZE_RANGE)
        check_int("ttl", TTL_RANGE, optional=True)
        check_int("tcp_port", PORT_RANGE, optional=True)
        check_int("max_workers", WORKERS_RANGE)

        for name in ("dont_fragment", "tcp_fallback"):
            if not isinstance(getattr(self, name), bool):
                issues.append(Issue(name, "not_boolean"))
        if not isinstance(self.protocol, ProbeProtocol):
            issues.append(Issue("protocol", "bad_enum"))
        if not isinstance(self.ip_family, IPFamily):
            issues.append(Issue("ip_family", "bad_enum"))

        if self.protocol is ProbeProtocol.TCP:
            if self.tcp_port is None:
                issues.append(Issue("tcp_port", "required_for_tcp"))
            if self.ttl is not None:
                issues.append(Issue("ttl", "not_applicable_to_tcp"))
            if self.dont_fragment is True:
                issues.append(Issue("dont_fragment", "not_applicable_to_tcp"))
            if self.tcp_fallback is True:
                issues.append(Issue("tcp_fallback", "not_applicable_to_tcp"))
        elif self.tcp_fallback is True and self.tcp_port is None:
            issues.append(Issue("tcp_port", "required_for_fallback"))

        return issues


@dataclass(frozen=True)
class RunConfig:
    hosts: tuple[Host, ...]
    params: ProbeParams

    def __post_init__(self) -> None:
        hosts = tuple(self.hosts)
        if not hosts:
            raise ValidationError([Issue("hosts", "empty")])
        if not all(isinstance(h, Host) for h in hosts):
            raise TypeError("hosts must contain Host objects")
        object.__setattr__(self, "hosts", hosts)


# --------------------------------------------------------------------------
# Результат одного запроса
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class PingResult:
    seq: int
    outcome: PingOutcome
    rtt_ms: Optional[float] = None
    error_kind: Optional[ErrorKind] = None
    detail: Optional[str] = None

    def __post_init__(self) -> None:
        if isinstance(self.seq, bool) or not isinstance(self.seq, int) or self.seq < 0:
            raise ValueError("seq must be an int >= 0")
        if self.outcome is PingOutcome.REPLY:
            if self.rtt_ms is None:
                raise ValueError("REPLY requires rtt_ms")
            validate_rtt(self.rtt_ms)
        elif self.rtt_ms is not None:
            raise ValueError("rtt_ms is allowed only for REPLY")
        if self.outcome is PingOutcome.ERROR and self.error_kind is None:
            raise ValueError("ERROR requires error_kind")


# --------------------------------------------------------------------------
# Накопленный результат по адресу
# --------------------------------------------------------------------------

_FAIL_STATUSES = frozenset({
    ProbeStatus.DNS_ERROR, ProbeStatus.NETWORK_ERROR,
    ProbeStatus.INVALID, ProbeStatus.DUPLICATE,
})


def derive_status(sent: int, received: int) -> ProbeStatus:
    """Итоговый статус ЗАВЕРШЁННОЙ проверки (sent >= 1)."""
    if sent < 1:
        raise ValueError("derive_status requires sent >= 1")
    if received == sent:
        return ProbeStatus.OK
    if received == 0:
        return ProbeStatus.UNAVAILABLE
    return ProbeStatus.PARTIAL


@dataclass(frozen=True)
class HostSnapshot:
    """
    Неизменяемая согласованная копия состояния для GUI/экспорта.

    error — причина сбоя (DNS_ERROR и т. п.) либо последний вид ошибки
    пакета (unreachable, ttl_expired, connection_refused…). Используется
    в подсказке таблицы, в том числе для PARTIAL/UNAVAILABLE.
    """

    host: Host
    status: ProbeStatus
    resolved: Optional[ResolvedTarget]
    stats: RTTStats
    recent_rtts: tuple[Optional[float], ...]   # None — потеря; для графика
    planned: int
    error: Optional[str]

    @property
    def loss_pct(self) -> Optional[float]:
        return self.stats.loss_pct


class HostResult:
    """
    Изменяемый потокобезопасный результат по одному адресу.

    Пишет рабочий поток, читает GUI через snapshot(). Все операции атомарны.

    Жизненный цикл статуса:
      PENDING -> RUNNING -> {OK | PARTIAL | UNAVAILABLE | CANCELLED
                             | DNS_ERROR | NETWORK_ERROR | INVALID | DUPLICATE}
    Терминальный статус не меняется: поздние результаты (например, пришедшие
    после Stop) игнорируются, а накопленная статистика сохраняется.
    """

    def __init__(self, host: Host, planned: int,
                 history_points: int = HISTORY_POINTS) -> None:
        if isinstance(planned, bool) or not isinstance(planned, int) or planned < 1:
            raise ValueError("planned must be an int >= 1")
        self._host = host
        self._planned = planned
        self._lock = threading.Lock()
        self._acc = RTTAccumulator()
        self._recent: deque[Optional[float]] = deque(maxlen=history_points)
        self._status = ProbeStatus.PENDING
        self._resolved: Optional[ResolvedTarget] = None
        self._error: Optional[str] = None
        self._last_error: Optional[str] = None

    @property
    def host(self) -> Host:
        return self._host

    @property
    def planned(self) -> int:
        return self._planned

    def set_resolved(self, target: ResolvedTarget) -> None:
        with self._lock:
            if not self._status.is_terminal:
                self._resolved = target

    def mark_running(self) -> None:
        """
        PENDING -> RUNNING на время DNS-разрешения (до первого запроса).
        Из любого другого статуса (RUNNING или терминального) — no-op.
        """
        with self._lock:
            if self._status is ProbeStatus.PENDING:
                self._status = ProbeStatus.RUNNING

    def record(self, ping: PingResult) -> bool:
        """
        Учитывает результат запроса. False — результат проигнорирован
        (терминальный статус, CANCELLED-запрос или уже получено planned).

        Для ответов-ошибок запоминается вид ошибки: он попадает в
        snapshot().error и виден в подсказке даже при статусе UNAVAILABLE.
        """
        if ping.outcome is PingOutcome.CANCELLED:
            return False
        with self._lock:
            if self._status.is_terminal or self._acc.sent >= self._planned:
                return False
            rtt = ping.rtt_ms if ping.outcome is PingOutcome.REPLY else None
            self._acc.add(rtt)
            self._recent.append(rtt)
            self._status = ProbeStatus.RUNNING
            if ping.outcome is PingOutcome.ERROR and ping.error_kind is not None:
                self._last_error = ping.error_kind.value
            return True

    def fail(self, status: ProbeStatus, error: Optional[str] = None) -> bool:
        """DNS_ERROR / NETWORK_ERROR / INVALID / DUPLICATE. Накопленные данные сохраняются."""
        if status not in _FAIL_STATUSES:
            raise ValueError(f"{status} is not a failure status")
        with self._lock:
            if self._status.is_terminal:
                return False
            self._status = status
            self._error = error
            return True

    def finalize(self, *, cancelled: bool) -> ProbeStatus:
        """
        Выставляет итоговый статус. Идемпотентна.

        * выполнено все planned запросов -> OK/PARTIAL/UNAVAILABLE по потерям;
        * не выполнено и cancelled       -> CANCELLED (статистика сохраняется);
        * не выполнено и не cancelled    -> NETWORK_ERROR (аварийное завершение).
        """
        with self._lock:
            if self._status.is_terminal:
                return self._status
            sent, received = self._acc.sent, self._acc.received
            if sent >= self._planned:
                self._status = derive_status(sent, received)
            elif cancelled:
                self._status = ProbeStatus.CANCELLED
            else:
                self._status = ProbeStatus.NETWORK_ERROR
                self._error = "ended_before_completion"
            return self._status

    def snapshot(self) -> HostSnapshot:
        with self._lock:
            return HostSnapshot(
                host=self._host,
                status=self._status,
                resolved=self._resolved,
                stats=self._acc.stats(),
                recent_rtts=tuple(self._recent),
                planned=self._planned,
                error=self._error or self._last_error,
            )