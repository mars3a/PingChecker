import sys
import threading
import time

import pytest

from pingchecker.core.cancellation import CancellationToken
from pingchecker.core.enums import IPFamily, PingOutcome
from pingchecker.core.errors import BackendUnavailableError
from pingchecker.core.models import ProbeParams, ResolvedTarget

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows only")

LO4 = ResolvedTarget("127.0.0.1", IPFamily.IPV4)
LO6 = ResolvedTarget("::1", IPFamily.IPV6)
BLACKHOLE = ResolvedTarget("192.0.2.1", IPFamily.IPV4)   # TEST-NET-1


@pytest.fixture(scope="module")
def backend():
    from pingchecker.backends.windows_icmp import WindowsIcmpBackend
    b = WindowsIcmpBackend()
    b.check_available(IPFamily.IPV4)
    return b


def test_loopback_v4(backend):
    r = backend.probe(LO4, ProbeParams(), 0, CancellationToken())
    assert r.outcome is PingOutcome.REPLY and r.rtt_ms >= 0


def test_loopback_v6(backend):
    try:
        backend.check_available(IPFamily.IPV6)
    except BackendUnavailableError:
        pytest.skip("IPv6 unavailable")
    r = backend.probe(LO6, ProbeParams(), 0, CancellationToken())
    assert r.outcome is PingOutcome.REPLY


@pytest.mark.parametrize("size", [0, 1, 32, 1472, 8000])
def test_payload_sizes(backend, size):
    r = backend.probe(LO4, ProbeParams(packet_size=size), 0, CancellationToken())
    assert r.outcome is PingOutcome.REPLY


def test_timeout_or_unreachable_is_not_reply(backend):
    t0 = time.monotonic()
    r = backend.probe(BLACKHOLE, ProbeParams(timeout_ms=300), 0, CancellationToken())
    assert r.outcome in (PingOutcome.TIMEOUT, PingOutcome.ERROR)
    assert time.monotonic() - t0 < 2.0


def test_cancel_is_fast(backend):
    tok = CancellationToken()
    threading.Timer(0.2, tok.cancel).start()
    t0 = time.monotonic()
    r = backend.probe(BLACKHOLE, ProbeParams(timeout_ms=10_000), 0, tok)
    elapsed = time.monotonic() - t0
    if r.outcome is PingOutcome.ERROR and elapsed < 0.2:
        pytest.skip("network rejected 192.0.2.1 immediately")
    assert r.outcome is PingOutcome.CANCELLED
    assert elapsed < 0.6


def test_precancelled_sends_nothing(backend):
    tok = CancellationToken(); tok.cancel()
    assert backend.probe(LO4, ProbeParams(), 0, tok).outcome is PingOutcome.CANCELLED


def test_parallel_probes(backend):
    results = []
    def go(i): results.append(backend.probe(LO4, ProbeParams(), i, CancellationToken()))
    ts = [threading.Thread(target=go, args=(i,)) for i in range(20)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert len(results) == 20 and all(r.outcome is PingOutcome.REPLY for r in results)