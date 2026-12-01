"""
ICMP backend для Windows: iphlpapi (IcmpSendEcho2 / Icmp6SendEcho2) через ctypes.

Ключевые решения:
  * Запрос асинхронный (Event). Ожидание идёт квантами по 50 мс, поэтому
    Stop обрабатывается за <= ~50 мс, а не за весь timeout.
  * На каждый probe создаётся свой ICMP-handle, event и буферы.
  * Если probe прерван до завершения запроса, ОС всё ещё может писать в
    буфер ответа. Поэтому буферы и handle НЕ освобождаются сразу: их
    удерживает «reaper»-поток до сигнала события (гарантированно не позже
    timeout), и только потом ресурсы закрываются. Это защита от
    use-after-free.
  * RTT — целые миллисекунды (ограничение Windows ICMP API).
"""

from __future__ import annotations

import ctypes
import socket
import sys
import threading
import time
from ctypes import (
    Structure, byref, c_int, c_ubyte, c_uint16, c_uint32, c_void_p, c_wchar_p,
    cast, create_string_buffer, sizeof, POINTER,
)
from typing import Optional

from ..core.cancellation import CancellationToken
from ..core.enums import ErrorKind, IPFamily, PingOutcome, ProbeProtocol
from ..core.errors import BackendUnavailableError
from ..core.models import PingResult, ProbeParams, ResolvedTarget
from .base import ProbeBackend

_QUANTUM_MS = 50
_GRACE_MS = 1000           # запас сверх timeout на доставку сигнала события
_DEFAULT_TTL = 128
_IP_FLAG_DF = 0x02
_ERROR_IO_PENDING = 997
_WAIT_OBJECT_0 = 0
_WAIT_TIMEOUT = 258
_INVALID_HANDLE = c_void_p(-1).value

# IP_STATUS
_IP_SUCCESS = 0
_IP_PACKET_TOO_BIG = 11009
_IP_REQ_TIMED_OUT = 11010
_IP_TTL_EXPIRED = (11013, 11014)
_IP_UNREACHABLE = (11002, 11003, 11004, 11005, 11018)
# Win32
_ERROR_ACCESS_DENIED = 5
_ERROR_NET_UNREACHABLE = 1231
_ERROR_HOST_UNREACHABLE = 1232


class _IPOptionInfo(Structure):
    _fields_ = [("Ttl", c_ubyte), ("Tos", c_ubyte), ("Flags", c_ubyte),
                ("OptionsSize", c_ubyte), ("OptionsData", c_void_p)]


class _IcmpEchoReply(Structure):
    _fields_ = [("Address", c_uint32), ("Status", c_uint32),
                ("RoundTripTime", c_uint32), ("DataSize", c_uint16),
                ("Reserved", c_uint16), ("Data", c_void_p),
                ("Options", _IPOptionInfo)]


class _IPv6AddressEx(Structure):
    _pack_ = 1
    _fields_ = [("Port", c_uint16), ("FlowInfo", c_uint32),
                ("Words", c_uint16 * 8), ("ScopeId", c_uint32)]


class _Icmpv6EchoReply(Structure):
    _fields_ = [("Address", _IPv6AddressEx), ("Status", c_uint32),
                ("RoundTripTime", c_uint32)]


class _SockAddrIn6(Structure):
    _fields_ = [("family", c_uint16), ("port", c_uint16),
                ("flowinfo", c_uint32), ("addr", c_ubyte * 16),
                ("scope_id", c_uint32)]


class _Api:
    """Ленивая загрузка DLL и объявление сигнатур."""

    def __init__(self) -> None:
        ip = ctypes.WinDLL("iphlpapi", use_last_error=True)
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)

        ip.IcmpCreateFile.restype = c_void_p
        ip.IcmpCreateFile.argtypes = []
        ip.Icmp6CreateFile.restype = c_void_p
        ip.Icmp6CreateFile.argtypes = []
        ip.IcmpCloseHandle.restype = c_int
        ip.IcmpCloseHandle.argtypes = [c_void_p]

        ip.IcmpSendEcho2.restype = c_uint32
        ip.IcmpSendEcho2.argtypes = [
            c_void_p, c_void_p, c_void_p, c_void_p, c_uint32,
            c_void_p, c_uint16, c_void_p, c_void_p, c_uint32, c_uint32]
        ip.Icmp6SendEcho2.restype = c_uint32
        ip.Icmp6SendEcho2.argtypes = [
            c_void_p, c_void_p, c_void_p, c_void_p, c_void_p, c_void_p,
            c_void_p, c_uint16, c_void_p, c_void_p, c_uint32, c_uint32]
        ip.IcmpParseReplies.restype = c_uint32
        ip.IcmpParseReplies.argtypes = [c_void_p, c_uint32]
        ip.Icmp6ParseReplies.restype = c_uint32
        ip.Icmp6ParseReplies.argtypes = [c_void_p, c_uint32]

        k32.CreateEventW.restype = c_void_p
        k32.CreateEventW.argtypes = [c_void_p, c_int, c_int, c_wchar_p]
        k32.WaitForSingleObject.restype = c_uint32
        k32.WaitForSingleObject.argtypes = [c_void_p, c_uint32]
        k32.CloseHandle.restype = c_int
        k32.CloseHandle.argtypes = [c_void_p]

        self.ip, self.k32 = ip, k32


class _ProbeError(Exception):
    def __init__(self, kind: ErrorKind, detail: str = "") -> None:
        super().__init__(detail)
        self.kind, self.detail = kind, detail


def _kind_from_win32(code: int) -> ErrorKind:
    if code == _ERROR_ACCESS_DENIED:
        return ErrorKind.NO_PERMISSION
    if code in (_ERROR_NET_UNREACHABLE, _ERROR_HOST_UNREACHABLE):
        return ErrorKind.UNREACHABLE
    return ErrorKind.SOCKET_ERROR


class _Pending:
    """Всё, что должно жить, пока ОС может писать в буфер ответа."""

    def __init__(self, api: _Api, v6: bool) -> None:
        self.api = api
        self.v6 = v6
        self.handle: Optional[int] = None
        self.event: Optional[int] = None
        self.keepalive: list = []       # буферы, структуры, sockaddr
        self.reply_buf = None
        self.reply_size = 0

    def release(self) -> None:
        if self.event:
            self.api.k32.CloseHandle(self.event)
            self.event = None
        if self.handle:
            self.api.ip.IcmpCloseHandle(self.handle)
            self.handle = None
        self.keepalive.clear()
        self.reply_buf = None


_LEAKED: list[_Pending] = []   # если событие так и не сработало — не освобождаем


def _reap(p: _Pending, wait_ms: int) -> None:
    if p.event and p.api.k32.WaitForSingleObject(p.event, wait_ms) == _WAIT_OBJECT_0:
        p.release()
    else:
        _LEAKED.append(p)       # лучше утечка, чем запись ОС в освобождённую память


def _zone_to_scope(zone: Optional[str]) -> int:
    if not zone:
        return 0
    if zone.isdigit():
        return int(zone)
    try:
        return socket.if_nametoindex(zone)
    except OSError as e:
        raise _ProbeError(ErrorKind.SOCKET_ERROR, f"bad_zone:{zone}") from e


class WindowsIcmpBackend(ProbeBackend):
    def __init__(self) -> None:
        if sys.platform != "win32":
            raise BackendUnavailableError(
                ErrorKind.INTERNAL, "WindowsIcmpBackend works only on Windows")
        self._api = _Api()

    # ------------------------------------------------------------------
    def check_available(self, family: IPFamily) -> None:
        api = self._api
        for v6 in ((True,) if family is IPFamily.IPV6 else (False,)):
            h = (api.ip.Icmp6CreateFile() if v6 else api.ip.IcmpCreateFile())
            if h in (None, 0, _INVALID_HANDLE):
                code = ctypes.get_last_error()
                raise BackendUnavailableError(
                    _kind_from_win32(code), f"IcmpCreateFile failed: {code}")
            api.ip.IcmpCloseHandle(h)

    # ------------------------------------------------------------------
    def probe(self, target: ResolvedTarget, params: ProbeParams, seq: int,
              cancel: CancellationToken) -> PingResult:
        if cancel.is_cancelled:
            return PingResult(seq, PingOutcome.CANCELLED)
        if params.protocol is not ProbeProtocol.ICMP:
            return PingResult(seq, PingOutcome.ERROR,
                              error_kind=ErrorKind.INTERNAL, detail="not_icmp")

        v6 = target.family is IPFamily.IPV6
        p = _Pending(self._api, v6)
        try:
            self._start(p, target, params)
        except _ProbeError as e:
            p.release()
            return PingResult(seq, PingOutcome.ERROR,
                              error_kind=e.kind, detail=e.detail)
        except Exception as e:  # noqa: BLE001
            p.release()
            return PingResult(seq, PingOutcome.ERROR,
                              error_kind=ErrorKind.INTERNAL, detail=repr(e))

        # --- ожидание завершения квантами ---------------------------------
        k32 = self._api.k32
        wait_ms = params.timeout_ms + _GRACE_MS
        deadline = time.monotonic() + wait_ms / 1000.0
        while True:
            if cancel.is_cancelled:
                self._orphan(p, params.timeout_ms)
                return PingResult(seq, PingOutcome.CANCELLED)
            remaining_ms = int((deadline - time.monotonic()) * 1000)
            if remaining_ms <= 0:
                self._orphan(p, params.timeout_ms)
                return PingResult(seq, PingOutcome.TIMEOUT, detail="no_completion")
            r = k32.WaitForSingleObject(p.event, min(_QUANTUM_MS, remaining_ms))
            if r == _WAIT_OBJECT_0:
                break
            if r != _WAIT_TIMEOUT:
                self._orphan(p, params.timeout_ms)
                return PingResult(seq, PingOutcome.ERROR,
                                  error_kind=ErrorKind.INTERNAL, detail=f"wait:{r}")

        try:
            return self._collect(p, seq, params)
        finally:
            p.release()

    # ------------------------------------------------------------------
    def _orphan(self, p: _Pending, timeout_ms: int) -> None:
        threading.Thread(target=_reap, args=(p, timeout_ms + 2 * _GRACE_MS),
                         name="icmp-reaper", daemon=True).start()

    def _start(self, p: _Pending, target: ResolvedTarget,
               params: ProbeParams) -> None:
        api, v6 = self._api, p.v6

        h = api.ip.Icmp6CreateFile() if v6 else api.ip.IcmpCreateFile()
        if h in (None, 0, _INVALID_HANDLE):
            code = ctypes.get_last_error()
            raise _ProbeError(_kind_from_win32(code), f"IcmpCreateFile:{code}")
        p.handle = h

        ev = api.k32.CreateEventW(None, 1, 0, None)   # manual-reset
        if not ev:
            raise _ProbeError(ErrorKind.INTERNAL,
                              f"CreateEvent:{ctypes.get_last_error()}")
        p.event = ev

        size = params.packet_size
        payload = create_string_buffer(
            bytes((0x61 + i % 23) for i in range(size)), size) if size else None
        opts = _IPOptionInfo(
            Ttl=params.ttl if params.ttl is not None else _DEFAULT_TTL,
            Tos=0, Flags=_IP_FLAG_DF if params.dont_fragment else 0,
            OptionsSize=0, OptionsData=None)

        reply_type = _Icmpv6EchoReply if v6 else _IcmpEchoReply
        p.reply_size = sizeof(reply_type) + size + 8 + 64
        p.reply_buf = create_string_buffer(p.reply_size)
        p.keepalive.extend([payload, opts])
        payload_ptr = payload if payload is not None else None
        timeout = params.timeout_ms

        if v6:
            dst = _SockAddrIn6()
            dst.family = socket.AF_INET6
            dst.addr[:] = list(socket.inet_pton(socket.AF_INET6, target.ip))
            dst.scope_id = _zone_to_scope(target.zone_id)
            src = _SockAddrIn6()
            src.family = socket.AF_INET6
            p.keepalive.extend([dst, src])
            ret = api.ip.Icmp6SendEcho2(
                p.handle, p.event, None, None, byref(src), byref(dst),
                payload_ptr, size, byref(opts), p.reply_buf, p.reply_size,
                timeout)
        else:
            dest = int.from_bytes(socket.inet_aton(target.ip), "little")
            ret = api.ip.IcmpSendEcho2(
                p.handle, p.event, None, None, dest,
                payload_ptr, size, byref(opts), p.reply_buf, p.reply_size,
                timeout)

        if ret == 0:
            code = ctypes.get_last_error()
            if code != _ERROR_IO_PENDING:
                raise _ProbeError(_kind_from_win32(code), f"SendEcho2:{code}")
        # ret != 0 — запрос завершился сразу, событие уже сигнализировано

    def _collect(self, p: _Pending, seq: int, params: ProbeParams) -> PingResult:
        api = self._api
        parse = api.ip.Icmp6ParseReplies if p.v6 else api.ip.IcmpParseReplies
        count = parse(p.reply_buf, p.reply_size)

        if count == 0:
            status = ctypes.get_last_error()    # IP_STATUS
            return self._from_status(seq, status, None, params)

        reply_type = _Icmpv6EchoReply if p.v6 else _IcmpEchoReply
        reply = cast(p.reply_buf, POINTER(reply_type)).contents
        return self._from_status(seq, reply.Status, reply.RoundTripTime, params)

    @staticmethod
    def _from_status(seq: int, status: int, rtt: Optional[int],
                     params: ProbeParams) -> PingResult:
        if status == _IP_SUCCESS and rtt is not None:
            return PingResult(seq, PingOutcome.REPLY, rtt_ms=float(rtt))
        if status == _IP_REQ_TIMED_OUT:
            return PingResult(seq, PingOutcome.TIMEOUT)
        if status in _IP_TTL_EXPIRED:
            kind = ErrorKind.TTL_EXPIRED
        elif status == _IP_PACKET_TOO_BIG:
            kind = ErrorKind.FRAGMENTATION_NEEDED
        elif status in _IP_UNREACHABLE:
            kind = ErrorKind.UNREACHABLE
        else:
            kind = ErrorKind.SOCKET_ERROR
        return PingResult(seq, PingOutcome.ERROR, error_kind=kind,
                          detail=f"ip_status:{status}")