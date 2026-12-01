"""Поддельный backend для тестов: без сети, с контролем параллельности."""

from __future__ import annotations

import threading
from collections import Counter
from typing import Callable, Optional, Sequence

from ..core.cancellation import CancellationToken
from ..core.enums import ErrorKind, IPFamily, PingOutcome
from ..core.errors import BackendUnavailableError
from ..core.models import PingResult, ProbeParams, ResolvedTarget
from .base import ProbeBackend

Script = Callable[[ResolvedTarget, ProbeParams, int], PingResult]


def always_reply(rtt_ms: float = 1.0) -> Script:
    return lambda t, p, seq: PingResult(seq, PingOutcome.REPLY, rtt_ms=rtt_ms)


def always_timeout() -> Script:
    return lambda t, p, seq: PingResult(seq, PingOutcome.TIMEOUT)


def by_sequence(values: Sequence[Optional[float]]) -> Script:
    """values[seq % len]: число — RTT, None — таймаут."""
    def script(t: ResolvedTarget, p: ProbeParams, seq: int) -> PingResult:
        v = values[seq % len(values)]
        if v is None:
            return PingResult(seq, PingOutcome.TIMEOUT)
        return PingResult(seq, PingOutcome.REPLY, rtt_ms=v)
    return script


def always_error(kind: ErrorKind) -> Script:
    return lambda t, p, seq: PingResult(seq, PingOutcome.ERROR, error_kind=kind)


class FakeBackend(ProbeBackend):
    """
    Фиксирует:
      * max_active      — максимум одновременных probe() (проверка лимита 10/20);
      * violations      — случаи одновременных probe() к одному target
                          (нарушение контракта scheduler);
      * calls           — список (ip, seq) в порядке вызова.
    """

    def __init__(self, script: Optional[Script] = None, latency_s: float = 0.0,
                 unavailable: Optional[BackendUnavailableError] = None) -> None:
        self._script = script or always_reply()
        self._latency_s = latency_s
        self._unavailable = unavailable
        self._lock = threading.Lock()
        self._active = 0
        self._max_active = 0
        self._active_keys: Counter = Counter()
        self._violations: list[tuple] = []
        self._calls: list[tuple[str, int]] = []

    @property
    def max_active(self) -> int:
        with self._lock:
            return self._max_active

    @property
    def violations(self) -> list[tuple]:
        with self._lock:
            return list(self._violations)

    @property
    def calls(self) -> list[tuple[str, int]]:
        with self._lock:
            return list(self._calls)

    def check_available(self, family: IPFamily) -> None:
        if self._unavailable is not None:
            raise self._unavailable

    def probe(self, target: ResolvedTarget, params: ProbeParams, seq: int,
              cancel: CancellationToken) -> PingResult:
        if cancel.is_cancelled:
            return PingResult(seq, PingOutcome.CANCELLED)
        key = (target.ip, target.zone_id)
        with self._lock:
            self._active += 1
            self._max_active = max(self._max_active, self._active)
            if self._active_keys[key] > 0:
                self._violations.append(key)
            self._active_keys[key] += 1
            self._calls.append((target.ip, seq))
        try:
            if cancel.wait(self._latency_s):
                return PingResult(seq, PingOutcome.CANCELLED)
            return self._script(target, params, seq)
        finally:
            with self._lock:
                self._active -= 1
                self._active_keys[key] -= 1