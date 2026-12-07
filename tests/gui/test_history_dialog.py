import time

import pytest

from pingchecker.core.enums import HostKind, IPFamily, PingOutcome, ProbeStatus
from pingchecker.core.models import (
    Host, HostSnapshot, PingResult, ProbeParams, ResolvedTarget,
)
from pingchecker.core.statistics import RTTStats
from pingchecker.storage.database import Database
from pingchecker.storage.detail_codec import encode
from pingchecker.storage.repositories import RunRepository
from pingchecker.ui.history_dialog import HistoryDialog, snapshots_from_rows


def make_snapshot(host="1.1.1.1", status=ProbeStatus.OK):
    h = Host(host, HostKind.IPV4, host)
    return HostSnapshot(h, status, ResolvedTarget(host, IPFamily.IPV4),
                        RTTStats(2, 1, 1.0, 1.0, 1.0, 1.0, 0.0),
                        (1.0, None), 2, None)


@pytest.fixture
def repo(tmp_path):
    db = Database(tmp_path / "hist.db")
    assert not db.unavailable
    return RunRepository(db)


def fill(repo, interrupted=False):
    rec = repo.create_run(ProbeParams(count=2, interval_ms=10))
    assert rec is not None
    pings = [PingResult(0, PingOutcome.REPLY, rtt_ms=1.0),
             PingResult(1, PingOutcome.TIMEOUT)]
    rec.save_results([make_snapshot()], blobs={0: encode(pings)})
    if interrupted:
        rec.mark_interrupted()
    return rec


def test_snapshots_from_rows_roundtrip(repo):
    fill(repo)
    run = repo.list_runs()[0]
    rows = repo.get_run_results(run["id"])
    snaps = snapshots_from_rows(rows)
    assert len(snaps) == 1
    s = snaps[0]
    assert s.host.raw == "1.1.1.1"
    assert s.status is ProbeStatus.OK
    assert s.resolved.ip == "1.1.1.1"
    assert s.stats.sent == 2 and s.stats.received == 1
    assert s.recent_rtts == (1.0, None)


def test_dialog_lists_runs_and_results(qapp, repo):
    fill(repo)
    fill(repo)
    dlg = HistoryDialog(repo)
    assert dlg.runs_count() == 2
    assert len(dlg.run_ids()) == 2
    assert dlg.results_model().rowCount() == 1
    assert dlg.snapshots()[0].status is ProbeStatus.OK


def test_repeat_run_action_passes_selected_run_id(qapp, repo):
    rec = fill(repo)
    repeated = []
    dlg = HistoryDialog(
        repo, on_repeat=lambda run_id: repeated.append(run_id) or True)

    assert dlg.repeat_run(0) is True
    assert repeated == [rec.run_id]
    dlg.accept()


def test_interrupted_run_state(qapp, repo):
    fill(repo, interrupted=True)
    dlg = HistoryDialog(repo)
    model = dlg._runs_model
    from PySide6.QtCore import Qt
    state = model.index(0, 4).data(Qt.ItemDataRole.DisplayRole)
    assert state == "прерван"


def test_empty_history(qapp, tmp_path):
    db = Database(tmp_path / "empty.db")
    dlg = HistoryDialog(RunRepository(db))
    assert dlg.runs_count() == 0
    assert dlg.results_model().rowCount() == 0
    
def test_delete_single_run(qapp, repo):
    fill(repo)
    fill(repo)
    dlg = HistoryDialog(repo)
    assert dlg.runs_count() == 2
    assert dlg.delete_run(0) is True
    assert dlg.runs_count() == 1
    assert len(repo.list_runs()) == 1


def test_clear_all_history_accepted(qapp, repo, monkeypatch):
    fill(repo)
    fill(repo)
    dlg = HistoryDialog(repo)
    monkeypatch.setattr(dlg, "_confirm_clear", lambda: True)
    assert dlg.clear_all_history() == 2
    assert dlg.runs_count() == 0
    assert repo.list_runs() == []


def test_clear_all_history_cancelled(qapp, repo, monkeypatch):
    fill(repo)
    dlg = HistoryDialog(repo)
    monkeypatch.setattr(dlg, "_confirm_clear", lambda: False)
    assert dlg.clear_all_history() == 0
    assert dlg.runs_count() == 1


def test_clear_all_disabled_when_empty(qapp, tmp_path):
    db = Database(tmp_path / "empty2.db")
    dlg = HistoryDialog(RunRepository(db))
    assert dlg._btn_clear_all.isEnabled() is False