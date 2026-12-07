import os
import sqlite3
import time

import pytest

from pingchecker.core.enums import (
    HostKind, IPFamily, PingOutcome, ProbeProtocol, ProbeStatus,
)
from pingchecker.core.models import (
    Host, HostSnapshot, PingResult, ProbeParams, ResolvedTarget,
)
from pingchecker.core.statistics import RTTStats
from pingchecker.storage.database import Database
from pingchecker.storage.detail_codec import decode, encode
from pingchecker.storage.repositories import (
    RunRepository, StoredRunConfigError, _process_start_time,
)


# ---------------------------------------------------------------------------
# Codec
# ---------------------------------------------------------------------------

def make_pings():
    return [
        PingResult(0, PingOutcome.REPLY, rtt_ms=12.5),
        PingResult(1, PingOutcome.TIMEOUT),
        PingResult(2, PingOutcome.REPLY, rtt_ms=0.0),
        PingResult(3, PingOutcome.CANCELLED),
    ]


def test_codec_roundtrip():
    back = decode(encode(make_pings()))
    assert len(back) == 4
    assert back[0].outcome is PingOutcome.REPLY
    assert abs(back[0].rtt_ms - 12.5) < 0.001
    assert back[1].outcome is PingOutcome.TIMEOUT
    assert back[1].rtt_ms is None
    assert back[2].rtt_ms == 0.0
    assert back[3].outcome is PingOutcome.CANCELLED
    
def test_codec_preserves_error_kind():
    from pingchecker.core.enums import ErrorKind
    pings = [
        PingResult(0, PingOutcome.ERROR, error_kind=ErrorKind.TIMEOUT
                   if hasattr(ErrorKind, "TIMEOUT") else ErrorKind.CONNECTION_REFUSED),
        PingResult(1, PingOutcome.ERROR, error_kind=ErrorKind.UNREACHABLE),
        PingResult(2, PingOutcome.ERROR, error_kind=ErrorKind.TTL_EXPIRED),
    ]
    back = decode(encode(pings))
    assert [p.error_kind for p in back] == [p.error_kind for p in pings]


def test_codec_empty_and_garbage():
    assert encode([]) == b"PCv\x01"
    assert decode(b"PCv\x01") == []
    assert decode(b"") == []
    assert decode(b"XXXX") == []
    assert decode(b"PCv\x63") == []          # неизвестная версия


def test_codec_large():
    pings = [PingResult(i % 65535, PingOutcome.REPLY, rtt_ms=float(i % 1000))
             for i in range(1000)]
    back = decode(encode(pings))
    assert len(back) == 1000
    assert all(r.outcome is PingOutcome.REPLY for r in back)


def test_codec_truncated_tail_is_ignored():
    blob = encode(make_pings())
    assert len(decode(blob[:-3])) == 3       # последняя запись обрезана


# ---------------------------------------------------------------------------
# DB + репозиторий
# ---------------------------------------------------------------------------

def snap(host_raw, status):
    h = Host(host_raw, HostKind.IPV4, host_raw)
    r = ResolvedTarget(host_raw, IPFamily.IPV4)
    st = RTTStats(4, 4, 1.0, 5.0, 3.0, 2.0, 0.5)
    return HostSnapshot(h, status, r, st, (), 4, None)


@pytest.fixture
def repo(tmp_path):
    db = Database(tmp_path / "test.db")
    assert not db.unavailable
    return RunRepository(db)


def test_create_and_save(repo):
    rec = repo.create_run(ProbeParams())
    assert rec is not None
    rec.save_results([snap("1.1.1.1", ProbeStatus.OK),
                      snap("2.2.2.2", ProbeStatus.UNAVAILABLE)])
    runs = repo.list_runs()
    assert len(runs) == 1
    results = repo.get_run_results(runs[0]["id"])
    assert [r["status"] for r in results] == ["OK", "UNAVAILABLE"]


def test_saved_run_config_restores_params_dns_timeout_and_original_hosts(repo):
    params = ProbeParams(
        count=3, interval_ms=250, timeout_ms=1500, packet_size=64,
        protocol=ProbeProtocol.ICMP, ip_family=IPFamily.IPV4, max_workers=3,
    )
    rec = repo.create_run(params, dns_timeout_s=2.5)
    assert rec is not None
    rec.save_results([
        snap("  Example.COM. ", ProbeStatus.OK),
        snap("1.1.1.1", ProbeStatus.OK),
    ])

    config, dns_timeout_s = repo.get_run_config(rec.run_id)

    assert config.params == params
    assert dns_timeout_s == 2.5
    assert [host.raw for host in config.hosts] == [
        "  Example.COM. ", "1.1.1.1",
    ]
    assert config.hosts[0].value == "example.com"


def test_v1_database_migration_adds_config_column(tmp_path):
    path = tmp_path / "legacy.db"
    conn = sqlite3.connect(path)
    conn.execute(
        """CREATE TABLE runs (
               id INTEGER PRIMARY KEY, started_at REAL, finished_at REAL,
               host_count INTEGER, params_json TEXT, pid INTEGER,
               process_started REAL, heartbeat REAL, interrupted INTEGER
           )"""
    )
    conn.execute("PRAGMA user_version=1")
    conn.commit()
    conn.close()

    db = Database(path)
    columns = {row["name"] for row in
               db.execute("PRAGMA table_info(runs)").fetchall()}
    assert "config_json" in columns


def test_saved_run_without_config_is_rejected(repo):
    rec = repo.create_run(ProbeParams())
    assert rec is not None
    rec.save_results([snap("1.1.1.1", ProbeStatus.OK)])
    repo._db.execute("UPDATE runs SET config_json=NULL WHERE id=?",
                     (rec.run_id,))
    repo._db.commit()

    with pytest.raises(StoredRunConfigError, match="legacy run"):
        repo.get_run_config(rec.run_id)


def test_corrupt_saved_run_config_is_rejected(repo):
    rec = repo.create_run(ProbeParams())
    assert rec is not None
    rec.save_results([snap("1.1.1.1", ProbeStatus.OK)])
    repo._db.execute("UPDATE runs SET config_json=? WHERE id=?",
                     ('{"version":1,"params":{},"dns_timeout_s":5}', rec.run_id))
    repo._db.commit()

    with pytest.raises(StoredRunConfigError, match="parameters"):
        repo.get_run_config(rec.run_id)


def test_detail_blob_saved_and_readable(repo):
    rec = repo.create_run(ProbeParams())
    rec.save_results([snap("1.1.1.1", ProbeStatus.OK)],
                     all_pings={0: make_pings()})
    blob = repo.get_run_results(rec.run_id)[0]["detail_blob"]
    assert blob is not None
    assert len(decode(bytes(blob))) == 4


def test_update_host_result_preserves_run_and_other_hosts(repo):
    rec = repo.create_run(ProbeParams())
    rec.save_results([
        snap("1.1.1.1", ProbeStatus.UNAVAILABLE),
        snap("2.2.2.2", ProbeStatus.OK),
    ], all_pings={0: make_pings(), 1: make_pings()})
    original_run = repo.list_runs()[0]
    original_other = repo.get_run_results(rec.run_id)[1]
    refreshed = snap("1.1.1.1", ProbeStatus.OK)
    blob = encode([PingResult(0, PingOutcome.REPLY, rtt_ms=2.5)])

    assert rec.update_host_result(0, refreshed, blob) is True

    run = repo.list_runs()[0]
    rows = repo.get_run_results(rec.run_id)
    assert run["id"] == original_run["id"]
    assert run["started_at"] == original_run["started_at"]
    assert run["finished_at"] == original_run["finished_at"]
    assert run["host_count"] == original_run["host_count"] == 2
    assert rows[0]["status"] == "OK"
    assert rows[0]["received"] == 4
    assert decode(bytes(rows[0]["detail_blob"])) == [
        PingResult(0, PingOutcome.REPLY, rtt_ms=2.5)]
    assert rows[1] == original_other


def test_update_host_result_rejects_missing_index(repo):
    rec = repo.create_run(ProbeParams())
    rec.save_results([snap("1.1.1.1", ProbeStatus.OK)])

    assert rec.update_host_result(
        1, snap("2.2.2.2", ProbeStatus.OK), None) is False
    assert len(repo.get_run_results(rec.run_id)) == 1


def test_enforce_count_limit(repo):
    for _ in range(55):
        rec = repo.create_run(ProbeParams())
        rec.save_results([snap("1.1.1.1", ProbeStatus.OK)])
    repo.enforce_limits()
    assert len(repo.list_runs()) == 50


def test_enforce_size_limit_does_not_delete_everything(tmp_path):
    """Регрессия: размер файла не уменьшается после DELETE, цикл не должен
    удалять все запуски."""
    db = Database(tmp_path / "size.db")
    repo = RunRepository(db, max_db_mb=0.5)
    blob = os.urandom(100_000)
    for _ in range(20):
        rec = repo.create_run(ProbeParams())
        rec.save_results([snap("1.1.1.1", ProbeStatus.OK)],
                         all_pings=None)
        db.execute("UPDATE host_results SET detail_blob=? WHERE run_id=?",
                   (blob, rec.run_id))
        db.commit()
    repo.enforce_limits()
    left = repo.list_runs()
    assert 0 < len(left) < 20
    assert db.used_mb() <= 0.5


def test_recover_interrupted(tmp_path):
    db = Database(tmp_path / "rec.db")
    repo = RunRepository(db)
    db.execute(
        "INSERT INTO runs (started_at,params_json,pid,process_started,"
        "heartbeat,interrupted) VALUES (?,?,?,?,?,0)",
        (time.time(), "{}", 999999, 0.0, time.time() - 60))
    db.commit()
    assert repo.recover_interrupted() == 1
    assert repo.list_runs()[0]["interrupted"] == 1


def test_recover_does_not_touch_own_process(tmp_path):
    db = Database(tmp_path / "own.db")
    repo = RunRepository(db)
    db.execute(
        "INSERT INTO runs (started_at,params_json,pid,process_started,"
        "heartbeat,interrupted) VALUES (?,?,?,?,?,0)",
        (time.time(), "{}", os.getpid(), _process_start_time(), time.time()))
    db.commit()
    assert repo.recover_interrupted() == 0


def test_recover_live_foreign_process_not_marked(tmp_path):
    """Регрессия: живой чужой процесс (его реальное время старта) не должен
    считаться прерванным, даже при устаревшем heartbeat PID-проверка
    сама по себе не должна ошибаться."""
    import subprocess
    import sys
    from pingchecker.storage.repositories import _pid_matches, _start_time_of

    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        started = _start_time_of(p.pid)
        assert started is not None
        assert _pid_matches(p.pid, started) is True
        assert _pid_matches(p.pid, started + 3600) is False   # PID «переиспользован»
    finally:
        p.kill()
        p.wait()
    time.sleep(0.2)
    assert _pid_matches(p.pid, started) is False               # процесса больше нет


def test_unavailable_db_is_silent(tmp_path):
    blocker = tmp_path / "blocker"
    blocker.write_text("i am a file")            # «каталог» на самом деле файл
    db = Database(blocker / "sub" / "test.db")
    assert db.unavailable
    repo = RunRepository(db)
    assert repo.create_run(ProbeParams()) is None
    assert repo.list_runs() == []
    assert repo.recover_interrupted() == 0
    
def test_delete_run_and_cascade(repo):
    rec1 = repo.create_run(ProbeParams())
    rec1.save_results([snap("1.1.1.1", ProbeStatus.OK)])
    rec2 = repo.create_run(ProbeParams())
    rec2.save_results([snap("2.2.2.2", ProbeStatus.OK)])

    assert repo.delete_run(rec1.run_id) is True
    assert len(repo.list_runs()) == 1
    assert repo.get_run_results(rec1.run_id) == []       # каскад сработал
    assert repo.delete_run(rec1.run_id) is False         # уже удалён


def test_clear_all(repo):
    for _ in range(3):
        rec = repo.create_run(ProbeParams())
        rec.save_results([snap("1.1.1.1", ProbeStatus.OK)])
    assert repo.clear_all() == 3
    assert repo.list_runs() == []
    assert repo.clear_all() == 0