"""
Планировщик проверок.

Гарантия лимита: адреса обрабатывают рабочие потоки, число которых по
построению <= min(max_workers, 20). Поток берёт адрес из очереди и ведёт его
от DNS до последнего запроса, поэтому одновременно активных адресов не
больше числа потоков, независимо от длины списка и внутренних компонентов.
Потоки создаются по мере необходимости и завершаются, когда очередь пуста.

Семантика interval/timeout: следующий запрос стартует не раньше
interval после старта предыдущего И не раньше его завершения.

Stop: токен отмены. Backend и DNS реагируют за <= ~50 мс, ожидание между
запросами прерывается через token.wait(), адреса в очереди получают CANCELLED.

PingSink (необязательный): получает каждый учтённый запрос для сохранения
подробных результатов.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from dataclasses import replace
from typing import TYPE_CHECKING, Callable, Optional

from ..backends.base import ProbeBackend
from ..core.cancellation import CancellationToken
from ..core.enums import ErrorKind, PingOutcome, ProbeProtocol, ProbeStatus
from ..core.errors import BackendUnavailableError
from ..core.limits import MAX_WORKERS
from ..core.models import HostResult, HostSnapshot, ProbeParams, RunConfig
from .dns_resolver import (
    ERR_CANCELLED, ERR_FAMILY_MISMATCH, ERR_INVALID_HOST, DnsResolver,
)

if TYPE_CHECKING:
    from .ping_sink import PingSink

_log = logging.getLogger(__name__)
_LOCK_QUANTUM_S = 0.05

# on_update вызывается из РАБОЧИХ потоков: GUI обязан ограничивать частоту
# перерисовки сам (таймер 5-10 Гц) и не трогать виджеты из callback.
UpdateCallback = Callable[[int, HostResult], None]
FinishedCallback = Callable[["Run"], None]


class Run:
    """Один запуск. Создаётся через Scheduler.start()."""

    def __init__(self, config: RunConfig, backend: ProbeBackend,
                 params: ProbeParams, resolver: DnsResolver, limit: int,
                 used_fallback: bool,
                 on_update: Optional[UpdateCallback],
                 on_finished: Optional[FinishedCallback],
                 sink: Optional["PingSink"] = None) -> None:
        self._backend = backend
        self._params = params
        self._resolver = resolver
        self._limit = limit
        self.used_fallback = used_fallback
        self._on_update = on_update
        self._on_finished = on_finished
        self._sink = sink

        self._lock = threading.Lock()
        self._token = CancellationToken()
        self._results = [HostResult(h, params.count) for h in config.hosts]
        self._queue: deque = deque()
        self._alive = 0
        self._active = 0
        self._peak = 0
        self._done = 0
        self._finished = threading.Event()
        self._finished.set()
        self._key_locks: dict = {}

    # ------------------------------------------------------------ публичное
    @property
    def total(self) -> int:
        return len(self._results)

    @property
    def peak_active(self) -> int:
        """Максимум одновременно активных адресов (для тестов и диагностики)."""
        with self._lock:
            return self._peak

    @property
    def is_finished(self) -> bool:
        return self._finished.is_set()

    def results(self) -> tuple[HostResult, ...]:
        with self._lock:
            return tuple(self._results)

    def snapshots(self) -> list[HostSnapshot]:
        return [r.snapshot() for r in self.results()]

    def progress(self) -> tuple[int, int]:
        with self._lock:
            return self._done, len(self._results)

    def stop(self) -> None:
        with self._lock:
            token = self._token
        token.cancel()

    def wait(self, timeout: Optional[float] = None) -> bool:
        return self._finished.wait(timeout)

    def recheck(self, index: int) -> bool:
        """
        Повторная проверка адреса. Занимает слот из общего лимита.
        False: индекс неверный, адрес невалиден, ещё проверяется/в очереди,
        либо запуск сейчас останавливается.
        """
        with self._lock:
            if not 0 <= index < len(self._results):
                return False
            old = self._results[index]
            if not old.host.is_valid:
                return False
            if not old.snapshot().status.is_terminal:
                return False
            if self._token.is_cancelled:
                if self._alive > 0 or self._queue:
                    return False                  # Stop ещё обрабатывается
                self._token = CancellationToken()  # запуск завершён: новый токен
            new = HostResult(old.host, self._params.count)
            self._results[index] = new
            self._done -= 1
            if self._sink is not None:
                self._sink.reset(index)
            self._enqueue(index, new, self._token)
        return True

    # ------------------------------------------------------------ внутреннее
    def _start(self) -> None:
        invalid: list[int] = []
        with self._lock:
            for i, r in enumerate(self._results):
                if r.host.is_valid:
                    self._enqueue(i, r, self._token)
                else:
                    r.fail(ProbeStatus.INVALID, r.host.error)
                    self._done += 1
                    invalid.append(i)
            nothing_queued = not self._queue
        for i in invalid:
            self._notify(i, self._results[i])
        if nothing_queued:
            self._fire_finished()

    def _enqueue(self, idx: int, result: HostResult,
                 token: CancellationToken) -> None:
        """Вызывать под self._lock."""
        self._queue.append((idx, result, token))
        self._finished.clear()
        if self._alive < self._limit:
            self._alive += 1
            threading.Thread(target=self._worker, name="pc-worker",
                             daemon=True).start()

    def _worker(self) -> None:
        while True:
            with self._lock:
                if not self._queue:
                    self._alive -= 1
                    last = self._alive == 0
                    if last:
                        self._finished.set()
                    break
                idx, result, token = self._queue.popleft()
                self._active += 1
                self._peak = max(self._peak, self._active)
            try:
                self._execute(idx, result, token)
            finally:
                with self._lock:
                    self._active -= 1
                    self._done += 1
        if last:
            self._fire_finished()

    def _execute(self, idx: int, result: HostResult,
                 token: CancellationToken) -> None:
        # Одинаковые адреса в списке (дедупликация выключена) не должны
        # проверяться одновременно: ждём освобождения, реагируя на Stop.
        with self._lock:
            key_lock = self._key_locks.setdefault(result.host.key, threading.Lock())
        acquired = False
        try:
            while not acquired:
                if token.is_cancelled:
                    return
                acquired = key_lock.acquire(timeout=_LOCK_QUANTUM_S)
            self._probe_host(idx, result, token)
        except Exception as e:  # noqa: BLE001 — поток не должен умирать
            _log.exception("host check crashed: %s", result.host.raw)
            result.fail(ProbeStatus.NETWORK_ERROR, f"internal:{e!r}")
        finally:
            if acquired:
                key_lock.release()
            result.finalize(cancelled=token.is_cancelled)
            self._notify(idx, result)

    def _probe_host(self, idx: int, result: HostResult,
                    token: CancellationToken) -> None:
        params, host = self._params, result.host
        result.mark_running()
        self._notify(idx, result)

        out = self._resolver.resolve(host, params.ip_family, token)
        if not out.ok:
            if out.error == ERR_CANCELLED:
                return
            status = (ProbeStatus.INVALID
                      if out.error in (ERR_FAMILY_MISMATCH, ERR_INVALID_HOST)
                      else ProbeStatus.DNS_ERROR)
            result.fail(status, out.error)
            return
        target = out.target
        result.set_resolved(target)
        self._notify(idx, result)

        interval_s = params.interval_ms / 1000.0
        for seq in range(params.count):
            if token.is_cancelled:
                return
            started = time.monotonic()
            try:
                ping = self._backend.probe(target, params, seq, token)
            except Exception as e:  # noqa: BLE001
                _log.exception("backend raised for %s", host.raw)
                result.fail(ProbeStatus.NETWORK_ERROR, f"backend:{e!r}")
                return
            if ping.outcome is PingOutcome.CANCELLED:
                return
            if result.record(ping) and self._sink is not None:
                self._sink.add(idx, ping)
            self._notify(idx, result)
            if seq < params.count - 1:
                delay = started + interval_s - time.monotonic()
                if delay > 0 and token.wait(delay):
                    return

    def _notify(self, idx: int, result: HostResult) -> None:
        if self._on_update is None:
            return
        try:
            self._on_update(idx, result)
        except Exception:  # noqa: BLE001
            _log.exception("on_update callback failed")

    def _fire_finished(self) -> None:
        if self._on_finished is None:
            return
        try:
            self._on_finished(self)
        except Exception:  # noqa: BLE001
            _log.exception("on_finished callback failed")


class Scheduler:
    def __init__(self, backend: ProbeBackend,
                 resolver: Optional[DnsResolver] = None,
                 fallback_backend: Optional[ProbeBackend] = None) -> None:
        self._backend = backend
        self._resolver = resolver or DnsResolver()
        self._fallback = fallback_backend

    def start(self, config: RunConfig,
              on_update: Optional[UpdateCallback] = None,
              on_finished: Optional[FinishedCallback] = None,
              sink: Optional["PingSink"] = None) -> Run:
        """
        Проверяет доступность backend и запускает проверку в фоне.
        BackendUnavailableError: ICMP недоступен и fallback не разрешён.
        """
        params = config.params
        backend, effective, used_fallback = self._backend, params, False
        try:
            backend.check_available(params.ip_family)
        except BackendUnavailableError as e:
            # Fallback только при отсутствии прав, но не при обычном таймауте.
            if (params.protocol is ProbeProtocol.ICMP and params.tcp_fallback
                    and e.kind is ErrorKind.NO_PERMISSION
                    and self._fallback is not None):
                backend, used_fallback = self._fallback, True
                effective = replace(
                    params, protocol=ProbeProtocol.TCP, ttl=None,
                    dont_fragment=False, tcp_fallback=False)
            else:
                raise

        limit = min(params.max_workers, MAX_WORKERS)   # жёсткий потолок
        run = Run(config, backend, effective, self._resolver, limit,
                  used_fallback, on_update, on_finished, sink)
        run._start()
        return run