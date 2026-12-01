"""
XLSX-экспорт. Числа пишутся числами, поэтому Excel не превращает их в даты.
"""

from __future__ import annotations

import io
from datetime import datetime, timezone
from typing import Optional, Sequence

from ..core.models import HostSnapshot


def _openpyxl():
    try:
        import openpyxl
    except ImportError as e:                       # noqa: TRY003
        raise RuntimeError(
            "Для XLSX нужен openpyxl: pip install openpyxl") from e
    return openpyxl


SUMMARY_HEADER = ["Host", "Resolved IP", "Status", "Sent", "Received",
                  "Loss %", "Min ms", "Avg ms", "Max ms", "Jitter ms",
                  "Last ms", "Error"]


def _autowidth(ws, widths: Sequence[int]) -> None:
    from openpyxl.utils import get_column_letter
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w


def export_summary(
    snapshots: Sequence[HostSnapshot],
    *,
    timestamp_utc: Optional[datetime] = None,
    high_rtt_ms: Optional[float] = None,
) -> bytes:
    openpyxl = _openpyxl()
    from openpyxl.styles import Alignment, Font, PatternFill

    ts = (timestamp_utc or datetime.now(timezone.utc)).isoformat(timespec="seconds")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Summary"

    ws.append([f"PingChecker export {ts} (UTC)"])
    ws["A1"].font = Font(bold=True)
    ws.append(SUMMARY_HEADER)
    for cell in ws[2]:
        cell.font = Font(bold=True)
        cell.alignment = Alignment(horizontal="center")

    warn = PatternFill("solid", start_color="FFFFAA")
    rtt_cols = (7, 8, 9, 10, 11)          # Min..Last

    for s in snapshots:
        st = s.stats
        ws.append([
            s.host.raw,
            s.resolved.ip if s.resolved else None,
            s.status.value,
            st.sent,
            st.received,
            None if s.loss_pct is None else round(s.loss_pct, 2),
            st.rtt_min_ms, st.rtt_avg_ms, st.rtt_max_ms,
            st.jitter_ms, st.rtt_last_ms,
            s.error,
        ])
        row = ws.max_row
        if ws.cell(row, 6).value is not None:
            ws.cell(row, 6).number_format = '0.00"%"'
        for col in rtt_cols:
            c = ws.cell(row, col)
            c.number_format = "0.0"
            v = c.value
            if high_rtt_ms is not None and isinstance(v, (int, float)) \
                    and v > high_rtt_ms:
                c.fill = warn

    ws.freeze_panes = "A3"
    _autowidth(ws, [26, 22, 14, 7, 9, 9, 8, 8, 8, 9, 9, 26])
    ws.auto_filter.ref = f"A2:L{max(ws.max_row, 2)}"

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()