"""
Компактный накопитель подробных результатов по пакетам.

Один запрос — 5 байт в памяти (code: 1 + rtt_us: 4).
1000 адресов x 1000 запросов ≈ 5 МБ.
"""

from __future__ import annotations

import threading
from array import array
from typing import Optional

from ..core.models import PingResult
from ..storage.detail_codec import encode_arrays, pack_code, rtt_to_us


class PingSink:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._data: dict[int, tuple[array, array]] = {}

    def add(self, idx: int, ping: PingResult) -> None:
        code = pack_code(ping.outcome, ping.error_kind)
        rtt = rtt_to_us(ping.rtt_ms)
        with self._lock:
            pair = self._data.get(idx)
            if pair is None:
                pair = (array("B"), array("I"))
                self._data[idx] = pair
            pair[0].append(code)
            pair[1].append(rtt)

    def reset(self, idx: int) -> None:
        with self._lock:
            self._data.pop(idx, None)

    def count(self, idx: int) -> int:
        with self._lock:
            pair = self._data.get(idx)
            return len(pair[0]) if pair else 0

    def blob(self, idx: int) -> Optional[bytes]:
        with self._lock:
            pair = self._data.get(idx)
            if pair is None:
                return None
            return encode_arrays(pair[0], pair[1])

    def blobs(self) -> dict[int, bytes]:
        with self._lock:
            return {i: encode_arrays(o, r) for i, (o, r) in self._data.items()}