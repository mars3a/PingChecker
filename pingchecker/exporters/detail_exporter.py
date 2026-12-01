"""
Подробный отчёт по пакетам: CSV (UTF-8 BOM) или XLSX (с разбиением на листы).

Записи подаются как (host, resolved_ip, [PingResult, ...]).
Исход и вид ошибки пишутся именами перечислений (REPLY, TIMEOUT,
CONNECTION_REFUSED) — так отчёт читается человеком.
"""

from __future__ import annotations

import csv
import io
from datetime import datetime, timezone
from typing import Iterable, Optional, Sequence

from ..core.models import PingResult

DETAIL_HEADER = ["Host", "Resolved IP", "Seq", "Outcome", "RTT ms", "Error"]
_MAX_XLSX_ROWS = 1_048_575       # без строки заголовка


def _row(host: str, ip: Optional[str], p: PingResult) -> list:
    return [
        host,
        ip,
        p.seq,
        p.outcome.name,
        p.rtt_ms,
        p.error_kind.name if p.error_kind else None,
    ]


def export_csv(
    entries: Iterable[tuple[str, Optional[str], Sequence[PingResult]]],
    *,
    delimiter: str = ",",
    timestamp_utc: Optional[datetime] = None,
) -> bytes:
    ts = (timestamp_utc or datetime.now(timezone.utc)).isoformat(timespec="seconds")
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=delimiter, lineterminator="\r\n")
    w.writerow([f"# PingChecker details {ts} (UTC)"])
    w.writerow(DETAIL_HEADER)
    for host, ip, pings in entries:
        for p in pings:
            w.writerow(_row(host, ip, p))
    return "\ufeff".encode() + buf.getvalue().encode("utf-8")


def export_xlsx(
    entries: Iterable[tuple[str, Optional[str], Sequence[PingResult]]],
    *,
    timestamp_utc: Optional[datetime] = None,
) -> bytes:
    try:
        import openpyxl
    except ImportError as e:                       # noqa: TRY003
        raise RuntimeError(
            "Для XLSX нужен openpyxl: pip install openpyxl") from e
    from openpyxl.styles import Font

    ts = (timestamp_utc or datetime.now(timezone.utc)).isoformat(timespec="seconds")
    wb = openpyxl.Workbook()
    wb.remove(wb.active)

    sheet_no, used = 1, 0
    ws = None

    def new_sheet() -> None:
        nonlocal ws, sheet_no, used
        ws = wb.create_sheet(f"Packets {sheet_no}")
        ws.append([f"PingChecker details {ts} (UTC)"])
        ws.append(DETAIL_HEADER)
        for cell in ws[2]:
            cell.font = Font(bold=True)
        ws.freeze_panes = "A3"
        sheet_no += 1
        used = 0

    new_sheet()
    for host, ip, pings in entries:
        for p in pings:
            if used >= _MAX_XLSX_ROWS:
                new_sheet()
            ws.append(_row(host, ip, p))
            used += 1

    if not wb.sheetnames:
        new_sheet()
    for name in wb.sheetnames:
        ws_ = wb[name]
        ws_.column_dimensions["A"].width = 26
        ws_.column_dimensions["B"].width = 22
        ws_.column_dimensions["D"].width = 18
        ws_.column_dimensions["E"].width = 10

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()