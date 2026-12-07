"""
Операции с историей: запись, чтение, очистка.

Принципы:
- Каждая публичная функция: одна короткая транзакция.
- Восстановление прерванных запусков при старте.
- Защита от чужого активного запуска: проверяем PID + process_started.
- Автоочистка при превышении лимитов.
"""

from __future__ import annotations

import json
import logging
import math
import os
import sys
import threading
import time
from typing import Optional

from ..core.enums import IPFamily, ProbeProtocol
from ..core.errors import ValidationError
from ..core.limits import DNS_TIMEOUT_S
from ..core.models import HostSnapshot, ProbeParams, RunConfig
from ..core.validation import parse_host
from .database import Database, _HEARTBEAT_DEAD_S, _HEARTBEAT_INTERVAL_S
from .detail_codec import encode as encode_detail

_log = logging.getLogger(__name__)

_MAX_RUNS = 50


class StoredRunConfigError(ValueError):
    """A history entry has no valid saved configuration for replay."""


# ---------------------------------------------------------------------------
# Время старта процесса
# ---------------------------------------------------------------------------

def _start_time_of(pid: int) -> Optional[float]:
    """
    Время старта процесса.

    Возвращает None, если процесса нет или он уже завершён.
    Бросает PermissionError, если процесс есть, но данные прочитать нельзя.
    """
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenProcess.restype = ctypes.c_void_p
        k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k32.GetProcessTimes.restype = wintypes.BOOL
        k32.GetProcessTimes.argtypes = (
            [ctypes.c_void_p] + [ctypes.POINTER(wintypes.FILETIME)] * 4
        )
        k32.GetExitCodeProcess.restype = wintypes.BOOL
        k32.GetExitCodeProcess.argtypes = [ctypes.c_void_p,
                                            ctypes.POINTER(wintypes.DWORD)]
        k32.CloseHandle.restype = wintypes.BOOL
        k32.CloseHandle.argtypes = [ctypes.c_void_p]

        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        ERROR_ACCESS_DENIED = 5
        STILL_ACTIVE = 259

        h = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not h:
            if ctypes.get_last_error() == ERROR_ACCESS_DENIED:
                raise PermissionError(pid)
            return None
        try:
            code = wintypes.DWORD()
            if not k32.GetExitCodeProcess(h, ctypes.byref(code)):
                raise OSError("GetExitCodeProcess failed")
            if code.value != STILL_ACTIVE:
                return None

            created = wintypes.FILETIME()
            exited = wintypes.FILETIME()
            kernel = wintypes.FILETIME()
            user = wintypes.FILETIME()
            if not k32.GetProcessTimes(
                h, ctypes.byref(created), ctypes.byref(exited),
                ctypes.byref(kernel), ctypes.byref(user),
            ):
                raise OSError("GetProcessTimes failed")
            ft = (created.dwHighDateTime << 32) | created.dwLowDateTime
            return (ft - 116444736000000000) / 10_000_000.0
        finally:
            k32.CloseHandle(h)

    # Linux
    try:
        with open(f"/proc/{pid}/stat") as f:
            data = f.read()
    except FileNotFoundError:
        return None
    rest = data.rsplit(")", 1)[1].split()
    if rest[0] == "Z":
        return None
    return float(rest[19]) / os.sysconf("SC_CLK_TCK")


def _process_start_time() -> float:
    """Время старта текущего процесса."""
    try:
        t = _start_time_of(os.getpid())
        if t is not None:
            return t
    except Exception:
        pass
    return time.time()


def _pid_matches(pid: int, process_started: float) -> bool:
    """True, если процесс жив И это тот же самый процесс (PID не переиспользован)."""
    if pid == os.getpid():
        return True
    try:
        t = _start_time_of(pid)
    except PermissionError:
        return True
    except Exception:
        return True
    if t is None:
        return False
    return abs(t - process_started) < 2.0


def _params_to_json(p: ProbeParams) -> str:
    d = {
        "count": p.count, "interval_ms": p.interval_ms,
        "timeout_ms": p.timeout_ms, "packet_size": p.packet_size,
        "ttl": p.ttl, "dont_fragment": p.dont_fragment,
        "protocol": p.protocol.value, "tcp_port": p.tcp_port,
        "tcp_fallback": p.tcp_fallback, "ip_family": p.ip_family.value,
        "max_workers": p.max_workers,
    }
    return json.dumps(d)


def _config_to_json(params: ProbeParams, dns_timeout_s: float) -> str:
    return json.dumps({
        "version": 1,
        "params": json.loads(_params_to_json(params)),
        "dns_timeout_s": dns_timeout_s,
    }, allow_nan=False)


# ---------------------------------------------------------------------------
# Запись запуска
# ---------------------------------------------------------------------------

class RunRecord:
    """Один активный или завершённый запуск в БД."""

    def __init__(self, db: Database, run_id: int) -> None:
        self._db = db
        self.run_id = run_id
        self._hb_thread: Optional[threading.Thread] = None
        self._stop_hb = threading.Event()

    def start_heartbeat(self) -> None:
        self._stop_hb.clear()
        t = threading.Thread(target=self._heartbeat_loop,
                             name="pc-heartbeat", daemon=True)
        t.start()
        self._hb_thread = t

    def stop_heartbeat(self) -> None:
        self._stop_hb.set()

    def _heartbeat_loop(self) -> None:
        while not self._stop_hb.wait(_HEARTBEAT_INTERVAL_S):
            try:
                if not self._db.unavailable:
                    self._db.execute(
                        "UPDATE runs SET heartbeat=? WHERE id=?",
                        (time.time(), self.run_id))
                    self._db.commit()
            except Exception as e:
                _log.debug("heartbeat failed: %s", e)

    def save_results(self, snapshots: list[HostSnapshot],
                     all_pings: Optional[dict[int, list]] = None,
                     blobs: Optional[dict[int, bytes]] = None) -> None:
        """
        Подробные данные по пакетам, два варианта (blobs приоритетнее):
          blobs     {индекс адреса -> готовый бинарный блок} (из PingSink)
          all_pings {индекс адреса -> [PingResult, ...]}
        Если оба None, detail_blob не записывается.
        """
        db = self._db
        if db.unavailable:
            return
        rows = []
        for i, s in enumerate(snapshots):
            blob = None
            if blobs and i in blobs:
                blob = blobs[i]
            elif all_pings and i in all_pings:
                try:
                    blob = encode_detail(all_pings[i])
                except Exception:
                    blob = None
            rows.append((
                self.run_id, s.host.raw,
                s.resolved.ip if s.resolved else None,
                s.status.value, s.stats.sent, s.stats.received,
                s.stats.rtt_min_ms, s.stats.rtt_avg_ms,
                s.stats.rtt_max_ms, s.stats.jitter_ms,
                s.stats.rtt_last_ms, s.error, blob,
            ))
        try:
            db.executemany(
                """INSERT INTO host_results
                   (run_id,host_raw,resolved_ip,status,sent,received,
                    rtt_min_ms,rtt_avg_ms,rtt_max_ms,jitter_ms,rtt_last_ms,
                    error,detail_blob)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                rows)
            db.execute(
                "UPDATE runs SET finished_at=?, host_count=? WHERE id=?",
                (time.time(), len(snapshots), self.run_id))
            db.commit()
        except Exception as e:
            _log.error("save_results failed: %s", e)

    def update_host_result(self, index: int, snapshot: HostSnapshot,
                           detail_blob: Optional[bytes]) -> bool:
        """Replace one host's result without changing the enclosing run."""
        db = self._db
        if db.unavailable:
            return False
        st = snapshot.stats
        try:
            cur = db.execute(
                """UPDATE host_results SET
                       host_raw=?, resolved_ip=?, status=?, sent=?, received=?,
                       rtt_min_ms=?, rtt_avg_ms=?, rtt_max_ms=?, jitter_ms=?,
                       rtt_last_ms=?, error=?, detail_blob=?
                   WHERE id=(
                       SELECT id FROM host_results
                       WHERE run_id=? ORDER BY id LIMIT 1 OFFSET ?
                   )""",
                (snapshot.host.raw,
                 snapshot.resolved.ip if snapshot.resolved else None,
                 snapshot.status.value, st.sent, st.received,
                 st.rtt_min_ms, st.rtt_avg_ms, st.rtt_max_ms,
                 st.jitter_ms, st.rtt_last_ms, snapshot.error,
                 detail_blob, self.run_id, index))
            if cur.rowcount != 1:
                _log.error("update_host_result: no host result at index %d "
                           "for run %d", index, self.run_id)
                return False
            db.commit()
            return True
        except Exception as e:
            _log.error("update_host_result failed for run %d: %s",
                       self.run_id, e)
            return False

    def mark_interrupted(self) -> None:
        try:
            self._db.execute(
                "UPDATE runs SET interrupted=1, finished_at=? WHERE id=?",
                (time.time(), self.run_id))
            self._db.commit()
        except Exception as e:
            _log.error("mark_interrupted: %s", e)


# ---------------------------------------------------------------------------
# Репозиторий
# ---------------------------------------------------------------------------

class RunRepository:
    def __init__(self, db: Database,
                 max_runs: int = _MAX_RUNS,
                 max_db_mb: float = 1024.0) -> None:
        self._db = db
        self._max_runs = max_runs
        self._max_db_mb = max_db_mb

    def create_run(self, params: ProbeParams,
                   dns_timeout_s: float = DNS_TIMEOUT_S) -> Optional[RunRecord]:
        db = self._db
        if db.unavailable:
            return None
        if (isinstance(dns_timeout_s, bool)
                or not isinstance(dns_timeout_s, (int, float))
                or not math.isfinite(dns_timeout_s)
                or dns_timeout_s <= 0):
            raise ValueError("dns_timeout_s must be greater than zero")
        now = time.time()
        try:
            cur = db.execute(
                """INSERT INTO runs
                   (started_at, params_json, config_json, pid,
                    process_started, heartbeat, interrupted)
                   VALUES (?,?,?,?,?,?,0)""",
                (now, _params_to_json(params),
                 _config_to_json(params, float(dns_timeout_s)),
                 os.getpid(), _process_start_time(), now))
            db.commit()
            return RunRecord(db, cur.lastrowid)
        except Exception as e:
            _log.error("create_run: %s", e)
            return None

    def recover_interrupted(self) -> int:
        """
        Помечает прерванными запуски, чей процесс не существует (или PID
        переиспользован) либо чей heartbeat устарел. Возвращает число записей.
        """
        db = self._db
        if db.unavailable:
            return 0
        try:
            rows = db.execute(
                "SELECT id, pid, process_started, heartbeat "
                "FROM runs WHERE finished_at IS NULL AND interrupted=0"
            ).fetchall()
        except Exception:
            return 0
        fixed = 0
        now = time.time()
        for row in rows:
            dead_by_heartbeat = (now - row["heartbeat"]) > _HEARTBEAT_DEAD_S
            dead_by_pid = not _pid_matches(row["pid"], row["process_started"])
            if dead_by_heartbeat or dead_by_pid:
                try:
                    db.execute(
                        "UPDATE runs SET interrupted=1, finished_at=? WHERE id=?",
                        (now, row["id"]))
                    fixed += 1
                except Exception as e:
                    _log.error("recover run %d: %s", row["id"], e)
        if fixed:
            db.commit()
        return fixed

    def list_runs(self, limit: int = _MAX_RUNS) -> list[dict]:
        db = self._db
        if db.unavailable:
            return []
        try:
            rows = db.execute(
                "SELECT id, started_at, finished_at, host_count, "
                "params_json, interrupted "
                "FROM runs ORDER BY started_at DESC, id DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]
        except Exception as e:
            _log.error("list_runs: %s", e)
            return []

    def get_run_config(self, run_id: int) -> tuple[RunConfig, float]:
        """Restore the exact saved run configuration and original host rows."""
        db = self._db
        if db.unavailable:
            raise StoredRunConfigError("history database is unavailable")
        try:
            row = db.execute(
                "SELECT config_json FROM runs WHERE id=?", (run_id,)
            ).fetchone()
            if row is None:
                raise StoredRunConfigError("history entry was not found")
            raw_config = row["config_json"]
            if not raw_config:
                raise StoredRunConfigError(
                    "saved configuration is unavailable for this legacy run")
            config = json.loads(raw_config)
            if (not isinstance(config, dict)
                    or type(config.get("version")) is not int
                    or config["version"] != 1):
                raise StoredRunConfigError(
                    "saved configuration has an unsupported format")
            params_data = config.get("params")
            required = {
                "count", "interval_ms", "timeout_ms", "packet_size", "ttl",
                "dont_fragment", "protocol", "tcp_port", "tcp_fallback",
                "ip_family", "max_workers",
            }
            if (not isinstance(params_data, dict)
                    or set(params_data) != required):
                raise StoredRunConfigError(
                    "saved probe parameters are missing or invalid")
            dns_timeout_s = config.get("dns_timeout_s")
            if (isinstance(dns_timeout_s, bool)
                    or not isinstance(dns_timeout_s, (int, float))
                    or not math.isfinite(dns_timeout_s)
                    or dns_timeout_s <= 0):
                raise StoredRunConfigError(
                    "saved DNS timeout is missing or invalid")
            try:
                params = ProbeParams(
                    **{
                        **params_data,
                        "protocol": ProbeProtocol(params_data["protocol"]),
                        "ip_family": IPFamily(params_data["ip_family"]),
                    }
                )
            except (TypeError, ValueError, ValidationError) as e:
                raise StoredRunConfigError(
                    f"saved probe parameters are invalid: {e}") from e

            rows = db.execute(
                "SELECT host_raw FROM host_results WHERE run_id=? ORDER BY id",
                (run_id,),
            ).fetchall()
            if not rows:
                raise StoredRunConfigError(
                    "the history entry contains no saved hosts")
            hosts = tuple(parse_host(host_row["host_raw"]) for host_row in rows)
            return RunConfig(hosts, params), float(dns_timeout_s)
        except StoredRunConfigError:
            raise
        except (json.JSONDecodeError, KeyError, TypeError, ValueError) as e:
            raise StoredRunConfigError(
                f"saved configuration is invalid: {e}") from e
        except Exception as e:
            _log.exception("get_run_config %d failed", run_id)
            raise StoredRunConfigError(
                f"could not read saved configuration: {e}") from e

    def get_run_results(self, run_id: int) -> list[dict]:
        db = self._db
        if db.unavailable:
            return []
        try:
            rows = db.execute(
                "SELECT * FROM host_results WHERE run_id=? ORDER BY id",
                (run_id,)).fetchall()
            return [dict(r) for r in rows]
        except Exception as e:
            _log.error("get_run_results %d: %s", run_id, e)
            return []
    
    def delete_run(self, run_id: int) -> bool:
        """Удаляет один запуск вместе с результатами (ON DELETE CASCADE)."""
        db = self._db
        if db.unavailable:
            return False
        try:
            cur = db.execute("DELETE FROM runs WHERE id=?", (int(run_id),))
            db.commit()
            return cur.rowcount > 0
        except Exception as e:
            _log.error("delete_run %s: %s", run_id, e)
            return False

    def clear_all(self) -> int:
        """Удаляет всю историю. Возвращает число удалённых запусков."""
        db = self._db
        if db.unavailable:
            return 0
        try:
            total = db.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
            db.execute("DELETE FROM runs")
            db.commit()
            return int(total)
        except Exception as e:
            _log.error("clear_all: %s", e)
            return 0
            
    def enforce_limits(self) -> None:
        """Удаляет старые запуски при превышении лимитов (число или размер)."""
        if self._db.unavailable:
            return
        try:
            self._enforce_count()
            self._enforce_size()
        except Exception as e:
            _log.error("enforce_limits: %s", e)

    def _enforce_count(self) -> None:
        db = self._db
        rows = db.execute(
            "SELECT id FROM runs ORDER BY started_at DESC, id DESC"
        ).fetchall()
        ids = [r["id"] for r in rows]
        if len(ids) > self._max_runs:
            to_delete = ids[self._max_runs:]
            db.executemany("DELETE FROM runs WHERE id=?",
                           [(i,) for i in to_delete])
            db.commit()
            _log.info("deleted %d old runs (count limit)", len(to_delete))

    def _enforce_size(self) -> None:
        db = self._db
        if db.used_mb() <= self._max_db_mb:
            return
        while db.used_mb() > self._max_db_mb * 0.9:
            row = db.execute(
                "SELECT id FROM runs ORDER BY started_at ASC, id ASC LIMIT 1"
            ).fetchone()
            if not row:
                break
            db.execute("DELETE FROM runs WHERE id=?", (row["id"],))
            db.commit()
            _log.info("deleted run %d (size limit)", row["id"])