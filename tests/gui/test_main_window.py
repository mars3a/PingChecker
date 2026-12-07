import time

from pingchecker.backends.fake import FakeBackend, always_reply
from pingchecker.core.enums import ProbeStatus
from pingchecker.storage.database import Database
from pingchecker.storage.repositories import RunRepository
from pingchecker.ui.main_window import MainWindow


def make_window(tmp_path, backend):
    return MainWindow(data_dir=tmp_path,
                      backend_factory=lambda params: (backend, None))


def wait_finalized(qapp, win, timeout=10.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        qapp.processEvents()
        if win.is_idle and win.is_finalized:
            return True
        time.sleep(0.05)
    return False


def statuses(win):
    return [win.model.snapshot_at(i).status for i in range(win.model.rowCount())]


def test_main_window_loads_application_icon(qapp, tmp_path):
    win = make_window(tmp_path, FakeBackend())
    assert not win.windowIcon().isNull()
    win.close()


def test_full_run_updates_table_and_history(qapp, tmp_path):
    win = make_window(tmp_path, FakeBackend(always_reply(2.0)))
    win.config.icmp_count = 2
    win.config.icmp_interval_ms = 10
    win.set_address_text("1.1.1.1\n2.2.2.2\nbad host")
    assert win.start_run()
    assert wait_finalized(qapp, win)
    assert statuses(win) == [ProbeStatus.OK, ProbeStatus.OK, ProbeStatus.INVALID]
    win.close()

    repo = RunRepository(Database(tmp_path / "history.db"))
    runs = repo.list_runs()
    assert len(runs) == 1 and runs[0]["finished_at"] is not None
    assert len(repo.get_run_results(runs[0]["id"])) == 3


def test_recheck_updates_host_history_in_place(qapp, tmp_path):
    from pingchecker.core.enums import PingOutcome
    from pingchecker.core.models import PingResult
    from pingchecker.storage.detail_codec import decode

    calls = {}

    def script(target, _params, seq):
        count = calls.get(target.ip, 0)
        calls[target.ip] = count + 1
        if target.ip == "1.1.1.1" and count == 0:
            return PingResult(seq, PingOutcome.TIMEOUT)
        return PingResult(seq, PingOutcome.REPLY, rtt_ms=2.5)

    backend = FakeBackend(script)
    win = make_window(tmp_path, backend)
    win.config.icmp_count = 1
    win.config.icmp_interval_ms = 10
    win.set_address_text("1.1.1.1\n2.2.2.2")
    assert win.start_run() and wait_finalized(qapp, win)

    repo = RunRepository(Database(tmp_path / "history.db"))
    run_before = repo.list_runs()[0]
    rows_before = repo.get_run_results(run_before["id"])
    assert rows_before[0]["status"] == "UNAVAILABLE"
    assert rows_before[1]["status"] == "OK"

    assert win.recheck_rows([0]) == 1
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline and (
            not win._run.is_finished or win._pending_rechecks):
        qapp.processEvents()
        time.sleep(0.01)
    qapp.processEvents()

    run_after = repo.list_runs()[0]
    rows_after = repo.get_run_results(run_before["id"])
    assert run_after["id"] == run_before["id"]
    assert run_after["started_at"] == run_before["started_at"]
    assert run_after["host_count"] == 2
    assert rows_after[0]["status"] == "OK"
    assert rows_after[0]["received"] == 1
    details = decode(bytes(rows_after[0]["detail_blob"]))
    assert details[0].outcome is PingOutcome.REPLY
    assert rows_after[1] == rows_before[1]
    win.close()


def test_stop_cancels_and_saves(qapp, tmp_path):
    win = make_window(tmp_path, FakeBackend(always_reply(2.0), latency_s=0.05))
    win.config.icmp_count = 1000
    win.config.icmp_interval_ms = 10
    win.set_address_text("1.1.1.1\n2.2.2.2")
    assert win.start_run()
    t0 = time.monotonic()
    while time.monotonic() - t0 < 0.4:
        qapp.processEvents()
        time.sleep(0.02)
    win.stop_run()
    assert wait_finalized(qapp, win, timeout=5.0)
    assert statuses(win) == [ProbeStatus.CANCELLED, ProbeStatus.CANCELLED]
    assert win.model.snapshot_at(0).stats.sent > 0     # статистика сохранена
    win.close()

    repo = RunRepository(Database(tmp_path / "history.db"))
    assert len(repo.list_runs()) == 1


def test_start_without_addresses_is_rejected(qapp, tmp_path, monkeypatch):
    win = make_window(tmp_path, FakeBackend())
    warned = []
    monkeypatch.setattr(win, "_warn", lambda t, m: warned.append(t))
    assert win.start_run() is False and warned
    win.close()
    

def test_dash_comment_lines_are_not_checked(qapp, tmp_path):
    win = make_window(tmp_path, FakeBackend())
    win.config.icmp_count = 1
    win.config.icmp_interval_ms = 10
    win.set_address_text("  -- maintenance note\n1.1.1.1\n\t-- ignored too")

    assert win.start_run() and wait_finalized(qapp, win)
    assert win.model.rowCount() == 1
    assert win.model.snapshot_at(0).host.raw == "1.1.1.1"
    win.close()


def test_repeat_legacy_history_shows_configuration_error(qapp, tmp_path,
                                                         monkeypatch):
    win = make_window(tmp_path, FakeBackend())
    win.config.icmp_count = 1
    win.config.icmp_interval_ms = 10
    win.set_address_text("1.1.1.1")
    assert win.start_run() and wait_finalized(qapp, win)

    repo = RunRepository(Database(tmp_path / "history.db"))
    run_id = repo.list_runs()[0]["id"]
    repo._db.execute("UPDATE runs SET config_json=NULL WHERE id=?", (run_id,))
    repo._db.commit()
    warnings = []
    monkeypatch.setattr(win, "_warn", lambda title, message:
                        warnings.append((title, message)))

    assert win.repeat_history_run(run_id) is False
    assert warnings and "сохранённая конфигурация" in warnings[0][1]
    assert len(repo.list_runs()) == 1
    win.close()


def test_copy_with_headers(qapp, tmp_path):
    from PySide6.QtWidgets import QApplication
    win = make_window(tmp_path, FakeBackend(always_reply(1.0)))
    win.config.icmp_count = 1
    win.config.icmp_interval_ms = 10
    win.set_address_text("1.1.1.1")
    assert win.start_run() and wait_finalized(qapp, win)
    win.copy_rows([0], with_header=True)
    text = QApplication.clipboard().text()
    lines = text.splitlines()
    assert lines[0].startswith("Host\tResolved IP\tStatus")
    assert lines[1].startswith("1.1.1.1")
    win.close()
    
def test_language_and_theme_switch(qapp, tmp_path):
    from PySide6.QtCore import Qt
    from pingchecker.ui import i18n, theme

    win = make_window(tmp_path, FakeBackend())
    i18n.set_language("ru")
    win._retranslate()
    assert win._btn_start.text() == "Старт"
    assert win.model.headerData(0, Qt.Orientation.Horizontal) == "Host"

    i18n.set_language("en")          # сигнал -> retranslate
    assert win._btn_start.text() == "Start"
    assert win._btn_stop.text() == "Stop"

    win.config.theme = "dark"
    theme.apply_theme(qapp, win.config.theme)
    from PySide6.QtGui import QPalette
    assert qapp.palette().color(QPalette.ColorRole.Window).lightness() < 128

    win.close()
    i18n.set_language("ru")