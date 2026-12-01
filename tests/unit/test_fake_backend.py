import threading
import time

from pingchecker.backends.fake import (
    FakeBackend, always_error, always_reply, always_timeout, by_sequence,
)
from pingchecker.core.cancellation import CancellationToken
from pingchecker.core.enums import ErrorKind, IPFamily, PingOutcome
from pingchecker.core.errors import BackendUnavailableError
from pingchecker.core.models import ProbeParams, ResolvedTarget

P = ProbeParams()
T1 = ResolvedTarget("10.0.0.1", IPFamily.IPV4)
T2 = ResolvedTarget("10.0.0.2", IPFamily.IPV4)


def test_reply_timeout_error():
    tok = CancellationToken()
    assert FakeBackend(always_reply(5.0)).probe(T1, P, 0, tok).rtt_ms == 5.0
    assert FakeBackend(always_timeout()).probe(T1, P, 0, tok).outcome is PingOutcome.TIMEOUT
    r = FakeBackend(always_error(ErrorKind.TTL_EXPIRED)).probe(T1, P, 0, tok)
    assert r.error_kind is ErrorKind.TTL_EXPIRED


def test_by_sequence_cycles():
    b, tok = FakeBackend(by_sequence([1.0, None])), CancellationToken()
    assert [b.probe(T1, P, i, tok).outcome for i in range(4)] == [
        PingOutcome.REPLY, PingOutcome.TIMEOUT, PingOutcome.REPLY, PingOutcome.TIMEOUT]


def test_cancel_interrupts_latency():
    b, tok = FakeBackend(latency_s=5.0), CancellationToken()
    threading.Timer(0.1, tok.cancel).start()
    t0 = time.monotonic()
    assert b.probe(T1, P, 0, tok).outcome is PingOutcome.CANCELLED
    assert time.monotonic() - t0 < 0.5


def test_tracks_max_active_and_violations():
    b, tok = FakeBackend(latency_s=0.2), CancellationToken()
    ts = [threading.Thread(target=b.probe, args=(T, P, 0, tok)) for T in (T1, T2, T1)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert b.max_active == 3
    assert b.violations == [("10.0.0.1", None)]


def test_unavailable():
    import pytest
    from pingchecker.core.enums import ErrorKind as EK
    b = FakeBackend(unavailable=BackendUnavailableError(EK.NO_PERMISSION))
    with pytest.raises(BackendUnavailableError):
        b.check_available(IPFamily.IPV4)