import csv
import io
import json
from datetime import datetime, timezone

from pingchecker.core.enums import HostKind, IPFamily, ProbeStatus
from pingchecker.core.models import Host, HostSnapshot, ResolvedTarget
from pingchecker.core.statistics import RTTStats
from pingchecker.exporters import csv_exporter, json_exporter

TS = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
EMPTY_STATS = RTTStats(4, 0, None, None, None, None, None)
FULL_STATS = RTTStats(4, 4, 1.0, 5.0, 3.0, 2.0, 0.5)


def snap(host, status, stats, resolved_ip=None):
    h = Host(raw=host, kind=HostKind.IPV4, value=host)
    r = ResolvedTarget(resolved_ip or host, IPFamily.IPV4) if resolved_ip else None
    return HostSnapshot(h, status, r, stats, (), 4, None)


S_OK = snap("1.1.1.1", ProbeStatus.OK, FULL_STATS, "1.1.1.1")
S_FAIL = snap("2.2.2.2", ProbeStatus.UNAVAILABLE, EMPTY_STATS)
S_INJ = snap("=1.1.1.1", ProbeStatus.OK, FULL_STATS)   # formula injection


def test_csv_summary_basic():
    data = csv_exporter.export_summary([S_OK, S_FAIL], timestamp_utc=TS)
    assert data.startswith(b"\xef\xbb\xbf")                 # UTF-8 BOM
    text = data.decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(text)))
    header_row = next(r for r in rows if r and r[0] == "Host")
    assert header_row == csv_exporter.SUMMARY_HEADER
    data_rows = [r for r in rows if r and r[0] not in ("Host", "") and not r[0].startswith("#")]
    assert len(data_rows) == 2
    ok_row = data_rows[0]
    assert ok_row[2] == "OK"
    assert ok_row[5] == "0.0"               # loss %
    assert ok_row[7] == "3.0"               # avg


def test_csv_formula_injection():
    data = csv_exporter.export_summary([S_INJ], timestamp_utc=TS)
    text = data.decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(text)))
    cells = [c for r in rows if not (r and r[0].startswith("#")) for c in r]
    # ни одна ячейка не должна начинаться с опасного символа
    assert not any(c and c[0] in "=+-@\t\r" for c in cells)
    assert "'=1.1.1.1" in cells


def test_csv_semicolon_delimiter():
    data = csv_exporter.export_summary([S_OK], delimiter=";", timestamp_utc=TS)
    text = data.decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(text), delimiter=";"))
    header_row = next(r for r in rows if r and r[0] == "Host")
    assert len(header_row) == len(csv_exporter.SUMMARY_HEADER)


def test_csv_empty_rtt_shown_as_blank():
    data = csv_exporter.export_summary([S_FAIL], timestamp_utc=TS)
    text = data.decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(text)))
    fail_row = next(r for r in rows if r and r[0] == "2.2.2.2")
    # Min/Avg/Max/Jitter/Last — все пусты
    assert all(cell == "" for cell in fail_row[6:11])


def test_json_summary_structure():
    data = json_exporter.export_summary([S_OK, S_FAIL], timestamp_utc=TS)
    doc = json.loads(data.decode("utf-8"))
    assert doc["total"] == 2
    assert doc["exported_at"] == "2026-01-01T12:00:00+00:00"
    r = doc["results"][0]
    assert r["status"] == "OK"
    assert r["rtt_avg_ms"] == 3.0


def test_json_no_ascii_escape():
    h = Host("пример.рф", HostKind.FQDN, "xn--e1afmkfd.xn--p1ai")
    s = HostSnapshot(h, ProbeStatus.DNS_ERROR, None, EMPTY_STATS, (), 4,
                     "dns_not_found")
    data = json_exporter.export_summary([s], timestamp_utc=TS)
    text = data.decode("utf-8")
    assert "пример.рф" in text          # кириллица без escape
    assert r"\u" not in text


def test_json_null_rtt_when_no_replies():
    data = json_exporter.export_summary([S_FAIL], timestamp_utc=TS)
    r = json.loads(data)["results"][0]
    assert r["rtt_min_ms"] is None
    assert r["loss_pct"] == 100.0