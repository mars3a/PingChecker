"""Кооперативная отмена. Потокобезопасна."""

from __future__ import annotations

import logging
import threading
from typing import Callable, Optional

from .errors import OperationCancelled

_log = logging.getLogger(__name__)


class CancellationToken:
    """
    Один токен на запуск.

    * cancel() идемпотентен; callbacks вызываются ровно один раз
      (решение принимается под локом, поэтому гонки между потоками нет).
    * Исключение в callback логируется и не прерывает остальные.
    * register_callback() после отмены вызывает callback сразу.
    * Callbacks выполняются в потоке, вызвавшем cancel(), поэтому они
      должны быть короткими и не блокирующими.

    Про DNS: getaddrinfo() прервать нельзя. Resolver (этап 2) запускает его
    в отдельном daemon-потоке и ждёт через wait()/Event, не блокируя Stop.
    """

    def __init__(self) -> None:
        self._event = threading.Event()
        self._lock = threading.Lock()
        self._callbacks: list[Callable[[], None]] = []

    @property
    def is_cancelled(self) -> bool:
        return self._event.is_set()

    def cancel(self) -> bool:
        """True, если этот вызов выполнил отмену; False, если уже отменён."""
        with self._lock:
            if self._event.is_set():
                return False
            self._event.set()
            callbacks, self._callbacks = self._callbacks, []
        for cb in callbacks:
            self._run(cb)
        return True

    def register_callback(self, callback: Callable[[], None]) -> None:
        with self._lock:
            if not self._event.is_set():
                self._callbacks.append(callback)
                return
        self._run(callback)

    def wait(self, timeout: Optional[float] = None) -> bool:
        """True — токен отменён; False — истёк timeout."""
        return self._event.wait(timeout)

    def raise_if_cancelled(self) -> None:
        if self._event.is_set():
            raise OperationCancelled()

    @staticmethod
    def _run(cb: Callable[[], None]) -> None:
        try:
            cb()
        except Exception:
            _log.exception("cancellation callback failed")

    def __repr__(self) -> str:
        return f"CancellationToken({'cancelled' if self.is_cancelled else 'active'})"