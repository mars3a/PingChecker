import io
from datetime import datetime, timezone

import pytest

openpyxl = pytest.importorskip("openpyxl")

from pingchecker.core.enums import HostKind, IPFamily, PingOutcome, ProbeStatus
from pingchecker.core.models import Host, HostSnapshot, PingResult, ResolvedTarget
from pingchecker.core.statistics import RTTStats
from pingchecker.exporters import detail_exporter, xlsx_exporter

TS = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)


def snap(host, status, stats, ip=None):
    h = Host(host, HostKind.IPV4, host)
    return HostSnapshot(h, status,
                        ResolvedTarget(ip or host, IPFamily.IPV4) if ip or True else None,
                        stats, (), 4, None)


def load(data):
    return openpyxl.load_workbook(io.BytesIO(data))


def test_summary_numbers_are_numbers():
    s = snap("1.1.1.1", ProbeStatus.OK,
             RTTStats(4, 4, 1.1, 3.3, 2.2, 3.3, 0.4))
    wb = load(xlsx_exporter.export_summary([s], timestamp_utc=TS))
    ws = wb["Summary"]
    assert ws["A2"].value == "Host"
    row = [c.value for c in ws[3]]
    assert row[0] == "1.1.1.1" and row[2] == "OK"
    assert row[3] == 4 and row[4] == 4
    assert row[5] == 0.0
    assert row[6] == 1.1 and isinstance(row[6], float)   # не дата, не строка


def test_summary_empty_rtt_is_blank():
    s = snap("2.2.2.2", ProbeStatus.UNAVAILABLE,
             RTTStats(4, 0, None, None, None, None, None))
    wb = load(xlsx_exporter.export_summary([s], timestamp_utc=TS))
    row = [c.value for c in wb["Summary"][3]]
    assert row[6] is None and row[10] is None


def test_summary_high_rtt_highlight():
    s = snap("1.1.1.1", ProbeStatus.OK,
             RTTStats(4, 4, 1.0, 5.0, 300.0, 5.0, 0.5))
    wb = load(xlsx_exporter.export_summary([s], timestamp_utc=TS,
                                           high_rtt_ms=100.0))
    assert wb["Summary"].cell(3, 8).fill.start_color.rgb == "00FFFFAA"


def test_details_csv_and_xlsx():
    pings = [PingResult(0, PingOutcome.REPLY, rtt_ms=1.0),
             PingResult(1, PingOutcome.TIMEOUT)]
    entries = [("1.1.1.1", "1.1.1.1", pings), ("bad host", None, [])]
    csv_bytes = detail_exporter.export_csv(entries, timestamp_utc=TS)
    assert csv_bytes.startswith(b"\xef\xbb\xbf")
    text = csv_bytes.decode("utf-8-sig")
    assert text.count("TIMEOUT") == 1 and text.count("REPLY") == 1

    wb = load(detail_exporter.export_xlsx(entries, timestamp_utc=TS))
    ws = wb["Packets 1"]
    values = [[c.value for c in r] for r in ws.iter_rows(min_row=3)]
    assert values[0][2] == 0 and values[0][3] == "REPLY" and values[0][4] == 1.0
    assert values[1][3] == "TIMEOUT" and values[1][4] is None