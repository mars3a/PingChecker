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