"""
Компактный бинарный кодек подробных результатов по пакетам.

Формат (little-endian):
  Заголовок: 4 байта  b"PCv" + версия формата (uint8, сейчас 1)
  Записи по 8 байт:
    seq      uint16   номер запроса (по модулю 65536)
    code     uint8    младшие 4 бита: 0=REPLY 1=TIMEOUT 2=ERROR 3=CANCELLED
                      старшие 4 бита: вид ошибки (см. _ERROR_ENCODE), 0=нет
    rtt_us   uint32   RTT в микросекундах, 0xFFFFFFFF = нет RTT
    flags    uint8    резерв (0)

Вид ошибки добавлен без смены версии: старые блоки (flags=0, code<16)
читаются как ERROR с видом INTERNAL.
"""

from __future__ import annotations

import struct
from typing import Iterable, Optional, Sequence

from ..core.enums import ErrorKind, PingOutcome
from ..core.models import PingResult

FORMAT_VERSION = 1
_MAGIC = b"PCv" + bytes([FORMAT_VERSION])
_REC = struct.Struct("<HBIB")     # seq(2) + code(1) + rtt_us(4) + flags(1) = 8 байт
assert _REC.size == 8

_OUTCOME_ENCODE = {
    PingOutcome.REPLY: 0,
    PingOutcome.TIMEOUT: 1,
    PingOutcome.ERROR: 2,
    PingOutcome.CANCELLED: 3,
}
_OUTCOME_DECODE = {v: k for k, v in _OUTCOME_ENCODE.items()}

_ERROR_ENCODE = {
    None: 0,
    ErrorKind.NO_PERMISSION: 1,
    ErrorKind.UNREACHABLE: 2,
    ErrorKind.TTL_EXPIRED: 3,
    ErrorKind.FRAGMENTATION_NEEDED: 4,
    ErrorKind.CONNECTION_REFUSED: 5,
    ErrorKind.SOCKET_ERROR: 6,
    ErrorKind.INTERNAL: 7,
}
_ERROR_DECODE = {v: k for k, v in _ERROR_ENCODE.items() if k is not None}

_NO_RTT = 0xFFFF_FFFF


def pack_code(outcome: PingOutcome, error_kind: Optional[ErrorKind]) -> int:
    """Младшие 4 бита — исход, старшие 4 — вид ошибки."""
    o = _OUTCOME_ENCODE.get(outcome, 2) & 0x0F
    e = (_ERROR_ENCODE.get(error_kind, 7)
         if outcome is PingOutcome.ERROR else 0) & 0x0F
    return o | (e << 4)


def unpack_code(code: int) -> tuple[PingOutcome, Optional[ErrorKind]]:
    outcome = _OUTCOME_DECODE.get(code & 0x0F, PingOutcome.ERROR)
    kind = _ERROR_DECODE.get((code >> 4) & 0x0F) if outcome is PingOutcome.ERROR else None
    return outcome, kind


def rtt_to_us(rtt_ms: Optional[float]) -> int:
    if rtt_ms is None:
        return _NO_RTT
    return min(int(round(rtt_ms * 1000)), _NO_RTT - 1)


def encode_arrays(codes: Iterable[int], rtts_us: Iterable[int]) -> bytes:
    """Кодирует параллельные последовательности; seq = позиция."""
    parts = [_MAGIC]
    for seq, (code, rtt) in enumerate(zip(codes, rtts_us)):
        parts.append(_REC.pack(seq & 0xFFFF, code & 0xFF, rtt, 0))
    return b"".join(parts)


def encode(results: Sequence[PingResult]) -> bytes:
    parts = [_MAGIC]
    for r in results:
        parts.append(_REC.pack(r.seq & 0xFFFF,
                               pack_code(r.outcome, r.error_kind),
                               rtt_to_us(r.rtt_ms), 0))
    return b"".join(parts)


def decode(data: bytes) -> list[PingResult]:
    """Неизвестная версия или повреждённые данные: пустой список / пропуск записи."""
    if not data or len(data) < len(_MAGIC) or data[:len(_MAGIC)] != _MAGIC:
        return []
    out: list[PingResult] = []
    off = len(_MAGIC)
    while off + _REC.size <= len(data):
        seq, code, rtt_us, _flags = _REC.unpack_from(data, off)
        off += _REC.size
        outcome, kind = unpack_code(code)
        rtt_ms = None if rtt_us == _NO_RTT else rtt_us / 1000.0
        try:
            if outcome is PingOutcome.REPLY:
                if rtt_ms is None:
                    out.append(PingResult(seq, PingOutcome.ERROR,
                                          error_kind=ErrorKind.INTERNAL))
                else:
                    out.append(PingResult(seq, outcome, rtt_ms=rtt_ms))
            elif outcome is PingOutcome.ERROR:
                out.append(PingResult(seq, outcome,
                                      error_kind=kind or ErrorKind.INTERNAL))
            else:
                out.append(PingResult(seq, outcome))
        except ValueError:
            continue
    return out