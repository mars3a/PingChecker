"""
Статистика RTT. Не зависит от других модулей ядра (кроме стандартной библиотеки).

Определения (ТЗ их не задавало, зафиксированы здесь):
  * received  — только PingOutcome.REPLY. Ответы-ошибки (TTL expired,
                unreachable и т.п.) считаются потерями.
  * loss      = (sent - received) / sent * 100; при sent == 0 -> None.
  * avg       = сумма RTT / received.
  * jitter    = среднее |RTT[i] - RTT[i-1]| по соседним УСПЕШНЫМ ответам
                (потерянные пакеты пропускаются). Это не RFC 3550
                (там экспоненциальное сглаживание 1/16).
                Один ответ -> 0.0; нет ответов -> None.
  * last      = RTT последнего успешного ответа.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional, Sequence


def validate_rtt(value: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"RTT must be a number, got {type(value).__name__}")
    rtt = float(value)
    if not math.isfinite(rtt) or rtt < 0.0:
        raise ValueError(f"RTT must be finite and >= 0, got {value!r}")
    return rtt


@dataclass(frozen=True)
class RTTStats:
    sent: int
    received: int
    rtt_min_ms: Optional[float]
    rtt_max_ms: Optional[float]
    rtt_avg_ms: Optional[float]
    rtt_last_ms: Optional[float]
    jitter_ms: Optional[float]

    @property
    def loss_pct(self) -> Optional[float]:
        if self.sent == 0:
            return None
        return 100.0 * (self.sent - self.received) / self.sent


class RTTAccumulator:
    """
    Инкрементальный расчёт за O(1) на измерение.

    НЕ потокобезопасен: синхронизацию обеспечивает владелец (HostResult).
    Результат побитно совпадает с compute_stats на тех же данных
    (те же операции в том же порядке).
    """

    __slots__ = (
        "sent", "received", "_sum", "_min", "_max", "_last",
        "_prev", "_diff_sum", "_diff_n",
    )

    def __init__(self) -> None:
        self.sent = 0
        self.received = 0
        self._sum = 0.0
        self._min: Optional[float] = None
        self._max: Optional[float] = None
        self._last: Optional[float] = None
        self._prev: Optional[float] = None
        self._diff_sum = 0.0
        self._diff_n = 0

    def add(self, rtt_ms: Optional[float]) -> None:
        """None — потерянный пакет."""
        if rtt_ms is None:
            self.sent += 1
            return

        rtt = validate_rtt(rtt_ms)   # до изменения состояния
        self.sent += 1
        self.received += 1
        self._sum += rtt
        self._min = rtt if self._min is None else min(self._min, rtt)
        self._max = rtt if self._max is None else max(self._max, rtt)
        self._last = rtt
        if self._prev is not None:
            self._diff_sum += abs(rtt - self._prev)
            self._diff_n += 1
        self._prev = rtt

    def stats(self) -> RTTStats:
        if self.received == 0:
            return RTTStats(self.sent, 0, None, None, None, None, None)
        jitter = 0.0 if self._diff_n == 0 else self._diff_sum / self._diff_n
        return RTTStats(
            sent=self.sent,
            received=self.received,
            rtt_min_ms=self._min,
            rtt_max_ms=self._max,
            rtt_avg_ms=self._sum / self.received,
            rtt_last_ms=self._last,
            jitter_ms=jitter,
        )


def compute_stats(rtts: Sequence[Optional[float]]) -> RTTStats:
    """
    Статистика по полному списку измерений. sent == len(rtts).
    None — потерянный пакет.
    """
    acc = RTTAccumulator()
    for r in rtts:
        acc.add(r)
    return acc.stats()