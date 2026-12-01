"""
TCP-проверка: неблокирующий connect с ожиданием квантами по 50 мс.

RTT = время до завершения трёхстороннего рукопожатия (perf_counter, float, мс).
Решение: «Connection refused» (RST) считается ОШИБКОЙ, то есть потерей,
как и остальные ответы-ошибки. Узел при этом физически жив, но порт закрыт,
поэтому в detail пишется ErrorKind.CONNECTION_REFUSED, и UI может показать его отдельно.
"""

from __future__ import annotations

import errno
import select
import socket
import struct
import time
from typing import Optional

from ..core.cancellation import CancellationToken
from ..core.enums import ErrorKind, IPFamily, PingOutcome, ProbeProtocol
from ..core.models import PingResult, ProbeParams, ResolvedTarget
from .base import ProbeBackend

_QUANTUM_S = 0.05


def _codes(*names: str, extra: tuple = ()) -> frozenset:
    s = {getattr(errno, n) for n in names if hasattr(errno, n)}
    s.update(extra)
    return frozenset(s)


# extra — коды Winsock (на Windows errno их тоже содержит, на Linux не мешают)
_REFUSED = _codes("ECONNREFUSED", extra=(10061,))
_UNREACH = _codes("ENETUNREACH", "EHOSTUNREACH", "ENETDOWN", "EHOSTDOWN",
                  extra=(10050, 10051, 10064, 10065))
_TIMEDOUT = _codes("ETIMEDOUT", extra=(10060,))
_DENIED = _codes("EACCES", "EPERM", extra=(10013,))
_IN_PROGRESS = _codes("EINPROGRESS", "EWOULDBLOCK", "EAGAIN", "EALREADY",
                      extra=(10035,))


def _scope(zone: Optional[str]) -> int:
    if not zone:
        return 0
    if zone.isdigit():
        return int(zone)
    return socket.if_nametoindex(zone)      # OSError, если интерфейса нет


class TcpBackend(ProbeBackend):
    def check_available(self, family: IPFamily) -> None:
        return None     # TCP connect не требует привилегий

    def probe(self, target: ResolvedTarget, params: ProbeParams, seq: int,
              cancel: CancellationToken) -> PingResult:
        if cancel.is_cancelled:
            return PingResult(seq, PingOutcome.CANCELLED)
        if params.protocol is not ProbeProtocol.TCP or params.tcp_port is None:
            return PingResult(seq, PingOutcome.ERROR,
                              error_kind=ErrorKind.INTERNAL, detail="not_tcp")

        v6 = target.family is IPFamily.IPV6
        try:
            addr = ((target.ip, params.tcp_port, 0, _scope(target.zone_id))
                    if v6 else (target.ip, params.tcp_port))
            sock = socket.socket(socket.AF_INET6 if v6 else socket.AF_INET,
                                 socket.SOCK_STREAM)
        except (OSError, ValueError) as e:
            return PingResult(seq, PingOutcome.ERROR,
                              error_kind=ErrorKind.SOCKET_ERROR, detail=str(e))

        try:
            sock.setblocking(False)
            start = time.perf_counter()
            deadline = start + params.timeout_ms / 1000.0
            code = sock.connect_ex(addr)
            if code == 0:
                return self._reply(seq, start, sock)
            if code not in _IN_PROGRESS:
                return self._from_errno(seq, code)

            while True:
                if cancel.is_cancelled:
                    return PingResult(seq, PingOutcome.CANCELLED)
                remaining = deadline - time.perf_counter()
                if remaining <= 0:
                    return PingResult(seq, PingOutcome.TIMEOUT)
                _, writable, failed = select.select(
                    [], [sock], [sock], min(_QUANTUM_S, remaining))
                if writable or failed:
                    code = sock.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR)
                    if code == 0 and writable:
                        return self._reply(seq, start, sock)
                    return self._from_errno(seq, code)
        except OSError as e:
            return PingResult(seq, PingOutcome.ERROR,
                              error_kind=ErrorKind.SOCKET_ERROR, detail=str(e))
        finally:
            sock.close()

    @staticmethod
    def _reply(seq: int, start: float, sock: socket.socket) -> PingResult:
        rtt = max(0.0, (time.perf_counter() - start) * 1000.0)
        try:   # RST вместо FIN: не копим TIME_WAIT при больших списках
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER,
                            struct.pack("ii", 1, 0))
        except OSError:
            pass
        return PingResult(seq, PingOutcome.REPLY, rtt_ms=rtt)

    @staticmethod
    def _from_errno(seq: int, code: int) -> PingResult:
        if code in _TIMEDOUT:
            return PingResult(seq, PingOutcome.TIMEOUT, detail=f"errno:{code}")
        if code in _REFUSED:
            kind = ErrorKind.CONNECTION_REFUSED
        elif code in _UNREACH:
            kind = ErrorKind.UNREACHABLE
        elif code in _DENIED:
            kind = ErrorKind.NO_PERMISSION
        else:
            kind = ErrorKind.SOCKET_ERROR
        return PingResult(seq, PingOutcome.ERROR, error_kind=kind,
                          detail=f"errno:{code}")