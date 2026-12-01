"""
DNS-разрешение с таймаутом и отменой.

getaddrinfo() прервать нельзя, поэтому он выполняется в daemon-потоке, а
вызывающий ждёт короткими квантами и сразу реагирует на Stop/таймаут.
Брошенные (зависшие) потоки ограничены семафором: если их накопилось
слишком много, новые запросы получают resolver_busy, а не плодят потоки.
"""

from __future__ import annotations

import ipaddress
import socket
import threading
import time
from dataclasses import dataclass
from typing import Callable, Optional

from ..core.cancellation import CancellationToken
from ..core.enums import HostKind, IPFamily
from ..core.limits import DNS_TIMEOUT_S
from ..core.models import Host, ResolvedTarget

# Коды ошибок (локализуются в UI)
ERR_CANCELLED = "cancelled"
ERR_TIMEOUT = "dns_timeout"
ERR_NOT_FOUND = "dns_not_found"
ERR_NO_ADDRESS = "no_address_of_family"
ERR_FAMILY_MISMATCH = "family_mismatch"
ERR_BUSY = "resolver_busy"
ERR_INVALID_HOST = "invalid_host"

_QUANTUM_S = 0.05


@dataclass(frozen=True)
class ResolveOutcome:
    target: Optional[ResolvedTarget] = None
    error: Optional[str] = None
    detail: str = ""

    @property
    def ok(self) -> bool:
        return self.target is not None


class DnsResolver:
    def __init__(
        self,
        timeout_s: float = DNS_TIMEOUT_S,
        getaddrinfo: Callable = socket.getaddrinfo,
        max_inflight: int = 32,
    ) -> None:
        if timeout_s <= 0:
            raise ValueError("timeout_s must be > 0")
        self._timeout_s = timeout_s
        self._getaddrinfo = getaddrinfo
        self._sem = threading.BoundedSemaphore(max_inflight)

    def resolve(self, host: Host, family: IPFamily,
                cancel: CancellationToken) -> ResolveOutcome:
        """Никогда не бросает исключений на сетевых сбоях."""
        if host.kind is HostKind.INVALID:
            return ResolveOutcome(error=ERR_INVALID_HOST, detail=host.error or "")
        if cancel.is_cancelled:
            return ResolveOutcome(error=ERR_CANCELLED)

        if host.kind is HostKind.IPV4:
            if family is IPFamily.IPV6:
                return ResolveOutcome(error=ERR_FAMILY_MISMATCH)
            return ResolveOutcome(target=ResolvedTarget(host.value, IPFamily.IPV4))
        if host.kind is HostKind.IPV6:
            if family is IPFamily.IPV4:
                return ResolveOutcome(error=ERR_FAMILY_MISMATCH)
            return ResolveOutcome(
                target=ResolvedTarget(host.value, IPFamily.IPV6, host.zone_id))

        return self._lookup(host.value, family, cancel)

    # ------------------------------------------------------------------
    def _lookup(self, name: str, family: IPFamily,
                cancel: CancellationToken) -> ResolveOutcome:
        af = {IPFamily.AUTO: socket.AF_UNSPEC,
              IPFamily.IPV4: socket.AF_INET,
              IPFamily.IPV6: socket.AF_INET6}[family]

        if not self._sem.acquire(blocking=False):
            return ResolveOutcome(error=ERR_BUSY)

        box: dict = {}
        done = threading.Event()

        def run() -> None:
            try:
                box["infos"] = self._getaddrinfo(name, None, af, socket.SOCK_STREAM)
            except BaseException as e:  # noqa: BLE001 — поток не должен падать
                box["exc"] = e
            finally:
                self._sem.release()
                done.set()

        try:
            threading.Thread(target=run, name="dns-lookup", daemon=True).start()
        except RuntimeError:
            self._sem.release()
            return ResolveOutcome(error=ERR_BUSY, detail="thread_start_failed")

        deadline = time.monotonic() + self._timeout_s
        while not done.wait(_QUANTUM_S):
            if cancel.is_cancelled:
                return ResolveOutcome(error=ERR_CANCELLED)
            if time.monotonic() >= deadline:
                return ResolveOutcome(error=ERR_TIMEOUT)
        if cancel.is_cancelled:
            return ResolveOutcome(error=ERR_CANCELLED)

        if "exc" in box:
            exc = box["exc"]
            if isinstance(exc, (socket.gaierror, UnicodeError, OSError)):
                return ResolveOutcome(error=ERR_NOT_FOUND, detail=str(exc))
            return ResolveOutcome(error=ERR_NOT_FOUND, detail=repr(exc))

        return self._pick(box["infos"], family)

    @staticmethod
    def _pick(infos, family: IPFamily) -> ResolveOutcome:
        v4: list[ResolvedTarget] = []
        v6: list[ResolvedTarget] = []
        for fam, _t, _p, _c, sockaddr in infos:
            try:
                if fam == socket.AF_INET:
                    v4.append(ResolvedTarget(
                        str(ipaddress.IPv4Address(sockaddr[0])), IPFamily.IPV4))
                elif fam == socket.AF_INET6:
                    addr = sockaddr[0].partition("%")[0]
                    scope = sockaddr[3] if len(sockaddr) > 3 else 0
                    v6.append(ResolvedTarget(
                        ipaddress.IPv6Address(addr).compressed, IPFamily.IPV6,
                        str(scope) if scope else None))
            except ValueError:
                continue

        # AUTO: IPv4 предпочтительнее (в IPv4-only сетях AAAA-запись
        # дала бы ложный UNAVAILABLE).
        candidates = {IPFamily.IPV4: v4, IPFamily.IPV6: v6,
                      IPFamily.AUTO: v4 + v6}[family]
        if not candidates:
            return ResolveOutcome(error=ERR_NO_ADDRESS)
        return ResolveOutcome(target=candidates[0])