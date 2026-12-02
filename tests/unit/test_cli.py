import json
import os
import sys
import threading

import pytest

from pingchecker.app.cli import main
from pingchecker.backends.fake import FakeBackend, always_reply, always_timeout


@pytest.fixture(autouse=True)
def _isolated_data(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))


def run_cli(*args, monkeypatch, capsys, backend=None):
    """Запускает main() с подменённым backend через monkey-patch."""
    if backend is None:
        backend = FakeBackend(always_reply(1.0))
    import pingchecker.app.cli as cli_mod
    monkeypatch.setattr(cli_mod, "_make_backend",
                        lambda _args: (backend, None))
    code = main(list(args))
    out, err = capsys.readouterr()
    return code, out, err


def test_basic_addresses(monkeypatch, capsys):
    code, out, _ = run_cli("1.1.1.1", "8.8.8.8",
                            "--count", "1", "--interval", "10",
                            monkeypatch=monkeypatch, capsys=capsys)
    assert code == 0
    assert "1.1.1.1" in out and "8.8.8.8" in out
    assert "OK" in out


def test_all_timeout_no_fail_flag(monkeypatch, capsys):
    code, _, _ = run_cli("1.1.1.1", "--count", "1", "--interval", "10",
                         monkeypatch=monkeypatch, capsys=capsys,
                         backend=FakeBackend(always_timeout()))
    assert code == 0


def test_fail_on_unreachable(monkeypatch, capsys):
    code, _, _ = run_cli("1.1.1.1", "--count", "1", "--interval", "10",
                         "--fail-on-unreachable",
                         monkeypatch=monkeypatch, capsys=capsys,
                         backend=FakeBackend(always_timeout()))
    assert code == 1


def test_csv_export(tmp_path, monkeypatch, capsys):
    out_file = tmp_path / "out.csv"
    code, _, _ = run_cli("1.1.1.1", "--count", "1", "--interval", "10",
                         "--output", str(out_file),
                         monkeypatch=monkeypatch, capsys=capsys)
    assert code == 0
    assert out_file.exists()
    content = out_file.read_bytes()
    assert content.startswith(b"\xef\xbb\xbf")
    assert b"1.1.1.1" in content


def test_json_export(tmp_path, monkeypatch, capsys):
    out_file = tmp_path / "result.json"
    code, _, _ = run_cli("1.1.1.1", "--count", "1", "--interval", "10",
                         "--output", str(out_file),
                         monkeypatch=monkeypatch, capsys=capsys)
    assert code == 0
    doc = json.loads(out_file.read_bytes())
    assert doc["total"] == 1
    assert doc["results"][0]["host"] == "1.1.1.1"


def test_xlsx_summary_export(tmp_path, monkeypatch, capsys):
    openpyxl = pytest.importorskip("openpyxl")
    import io

    out_file = tmp_path / "result.xlsx"
    code, _, _ = run_cli("1.1.1.1", "--count", "1", "--interval", "10",
                         "--output", str(out_file),
                         monkeypatch=monkeypatch, capsys=capsys)
    assert code == 0
    ws = openpyxl.load_workbook(io.BytesIO(out_file.read_bytes()))["Summary"]
    assert ws["A3"].value == "1.1.1.1"


def test_detailed_csv_export_without_history(tmp_path, monkeypatch, capsys):
    from pingchecker.core.enums import PingOutcome
    from pingchecker.core.models import PingResult

    out_file = tmp_path / "details.csv"
    backend = FakeBackend(lambda _target, _params, seq: PingResult(
        seq, PingOutcome.REPLY, rtt_ms=1.5))
    code, _, _ = run_cli("1.1.1.1", "--count", "2", "--interval", "10",
                         "--no-history", "--details", "--output",
                         str(out_file), monkeypatch=monkeypatch, capsys=capsys,
                         backend=backend)
    assert code == 0
    text = out_file.read_bytes().decode("utf-8-sig")
    assert "Seq,Outcome,RTT ms,Error" in text
    assert text.count("REPLY") == 2
    assert not (tmp_path / "appdata" / "PingChecker" / "history.db").exists()


def test_detailed_xlsx_export(tmp_path, monkeypatch, capsys):
    openpyxl = pytest.importorskip("openpyxl")
    import io

    out_file = tmp_path / "details.xlsx"
    code, _, _ = run_cli("1.1.1.1", "--count", "1", "--interval", "10",
                         "--details", "--output", str(out_file),
                         monkeypatch=monkeypatch, capsys=capsys)
    assert code == 0
    ws = openpyxl.load_workbook(io.BytesIO(out_file.read_bytes()))["Packets 1"]
    assert ws["A3"].value == "1.1.1.1"
    assert ws["D3"].value == "REPLY"


@pytest.mark.parametrize("args", [
    ("1.1.1.1", "--details"),
    ("1.1.1.1", "--details", "--output", "results.json"),
])
def test_invalid_details_export_options_exit_2(args, monkeypatch, capsys):
    with pytest.raises(SystemExit) as exc:
        run_cli(*args, monkeypatch=monkeypatch, capsys=capsys)
    assert exc.value.code == 2


def test_input_file(tmp_path, monkeypatch, capsys):
    f = tmp_path / "hosts.txt"
    f.write_text("1.1.1.1\n8.8.8.8\n")
    code, out, _ = run_cli("--input", str(f),
                            "--count", "1", "--interval", "10",
                            monkeypatch=monkeypatch, capsys=capsys)
    assert code == 0 and "1.1.1.1" in out


def test_missing_file(monkeypatch, capsys):
    with pytest.raises(SystemExit) as e:
        run_cli("--input", "no_such_file.txt",
                monkeypatch=monkeypatch, capsys=capsys)
    assert e.value.code == 2


def test_invalid_params_exit_2(monkeypatch, capsys):
    with pytest.raises(SystemExit) as e:
        run_cli("1.1.1.1", "--workers", "99",
                monkeypatch=monkeypatch, capsys=capsys)
    assert e.value.code == 2


def test_invalid_address_shown_in_table(monkeypatch, capsys):
    code, out, _ = run_cli("not-valid-!!!", "--count", "1", "--interval", "10",
                            monkeypatch=monkeypatch, capsys=capsys)
    assert code == 0
    assert "INVALID" in out


def test_no_addresses_exit_2(monkeypatch, capsys):
    with pytest.raises(SystemExit) as e:
        run_cli(monkeypatch=monkeypatch, capsys=capsys)
    assert e.value.code == 2


def test_history_written_with_details(tmp_path, monkeypatch, capsys):
    from pingchecker.storage.database import Database
    from pingchecker.storage.detail_codec import decode
    from pingchecker.storage.repositories import RunRepository

    data = tmp_path / "data"
    code, _, _ = run_cli("1.1.1.1", "--count", "3", "--interval", "10",
                         "--data-dir", str(data),
                         monkeypatch=monkeypatch, capsys=capsys)
    assert code == 0
    repo = RunRepository(Database(data / "history.db"))
    runs = repo.list_runs()
    assert len(runs) == 1 and runs[0]["interrupted"] == 0
    assert runs[0]["finished_at"] is not None
    res = repo.get_run_results(runs[0]["id"])
    assert res[0]["host_raw"] == "1.1.1.1" and res[0]["status"] == "OK"
    pings = decode(bytes(res[0]["detail_blob"]))
    assert len(pings) == 3
    assert all(p.rtt_ms == 1.0 for p in pings)


def test_no_history_flag(tmp_path, monkeypatch, capsys):
    data = tmp_path / "data"
    code, _, _ = run_cli("1.1.1.1", "--count", "1", "--interval", "10",
                         "--no-history", "--data-dir", str(data),
                         monkeypatch=monkeypatch, capsys=capsys)
    assert code == 0
    assert not (data / "history.db").exists()


def test_history_unavailable_does_not_break_run(tmp_path, monkeypatch, capsys):
    blocker = tmp_path / "blocker"
    blocker.write_text("file, not dir")
    code, out, err = run_cli("1.1.1.1", "--count", "1", "--interval", "10",
                             "--data-dir", str(blocker / "sub"),
                             monkeypatch=monkeypatch, capsys=capsys)
    assert code == 0 and "OK" in out
    assert "История недоступна" in err