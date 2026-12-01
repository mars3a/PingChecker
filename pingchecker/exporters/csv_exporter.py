"""
CSV-экспорт результатов.

Защита от formula injection: значения, начинающиеся с = + - @ TAB CR,
предваряются одинарной кавычкой (стандарт OWASP).
Кириллица: UTF-8 с BOM (Excel открывает без настроек).
"""

from __future__ import annotations

import csv
import io
from datetime import datetime, timezone
from typing import Sequence

from ..core.models import HostSnapshot


_INJECT = frozenset("=+-@\t\r")


def _safe(value: str) -> str:
    if value and value[0] in _INJECT:
        return "'" + value
    return value


def _fmt_rtt(v) -> str:
    if v is None:
        return ""
    return f"{v:.1f}"


def _fmt_pct(v) -> str:
    if v is None:
        return ""
    return f"{v:.1f}"


def _row(s: HostSnapshot) -> list[str]:
    st = s.stats
    return [
        _safe(s.host.raw),
        _safe(s.resolved.ip if s.resolved else ""),
        s.status.value,
        str(st.sent),
        str(st.received),
        _fmt_pct(s.loss_pct),
        _fmt_rtt(st.rtt_min_ms),
        _fmt_rtt(st.rtt_avg_ms),
        _fmt_rtt(st.rtt_max_ms),
        _fmt_rtt(st.jitter_ms),
        _fmt_rtt(st.rtt_last_ms),
    ]


SUMMARY_HEADER = [
    "Host", "Resolved IP", "Status",
    "Sent", "Received", "Loss %",
    "Min ms", "Avg ms", "Max ms", "Jitter ms", "Last ms",
]


def export_summary(
    snapshots: Sequence[HostSnapshot],
    *,
    delimiter: str = ",",
    timestamp_utc: datetime | None = None,
) -> bytes:
    """Итоговая статистика. Возвращает байты UTF-8 с BOM."""
    ts = timestamp_utc or datetime.now(timezone.utc)
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=delimiter, lineterminator="\r\n",
                   quoting=csv.QUOTE_MINIMAL)
    w.writerow([f"# PingChecker export {ts.isoformat(timespec='seconds')}"])
    w.writerow(SUMMARY_HEADER)
    for s in snapshots:
        w.writerow(_row(s))
    return "\ufeff".encode() + buf.getvalue().encode("utf-8")