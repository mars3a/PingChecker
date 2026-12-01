import socket
import threading
import time

import pytest

from pingchecker.backends.tcp import TcpBackend
from pingchecker.core.cancellation import CancellationToken
from pingchecker.core.enums import ErrorKind, IPFamily, PingOutcome, ProbeProtocol
from pingchecker.core.models import ProbeParams, ResolvedTarget

LO4 = ResolvedTarget("127.0.0.1", IPFamily.IPV4)


def tcp(port, timeout=2000):
    return ProbeParams(protocol=ProbeProtocol.TCP, tcp_port=port, timeout_ms=timeout)


@pytest.fixture
def listener():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); s.listen(16)
    yield s
    s.close()


def test_open_port_replies(listener):
    r = TcpBackend().probe(LO4, tcp(listener.getsockname()[1]), 0, CancellationToken())
    assert r.outcome is PingOutcome.REPLY and r.rtt_ms >= 0


def test_closed_port_is_refused():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    # Windows повторяет SYN, поэтому отказ может прийти через ~2 с
    r = TcpBackend().probe(LO4, tcp(port, 5000), 0, CancellationToken())
    assert r.outcome is PingOutcome.ERROR
    assert r.error_kind is ErrorKind.CONNECTION_REFUSED


def test_ipv6_loopback():
    try:
        s = socket.socket(socket.AF_INET6); s.bind(("::1", 0)); s.listen(1)
    except OSError:
        pytest.skip("IPv6 loopback unavailable")
    try:
        t = ResolvedTarget("::1", IPFamily.IPV6)
        r = TcpBackend().probe(t, tcp(s.getsockname()[1]), 0, CancellationToken())
        assert r.outcome is PingOutcome.REPLY
    finally:
        s.close()


def test_cancel_is_fast():
    tok = CancellationToken()
    threading.Timer(0.2, tok.cancel).start()
    t0 = time.monotonic()
    r = TcpBackend().probe(ResolvedTarget("192.0.2.1", IPFamily.IPV4),
                           tcp(80, 10_000), 0, tok)
    elapsed = time.monotonic() - t0
    if r.outcome is PingOutcome.ERROR and elapsed < 0.2:
        pytest.skip("network rejected 192.0.2.1 immediately")
    assert r.outcome is PingOutcome.CANCELLED and elapsed < 0.6


def test_precancelled():
    tok = CancellationToken(); tok.cancel()
    assert TcpBackend().probe(LO4, tcp(80), 0, tok).outcome is PingOutcome.CANCELLED


def test_wrong_protocol_is_error():
    r = TcpBackend().probe(LO4, ProbeParams(), 0, CancellationToken())
    assert r.outcome is PingOutcome.ERROR and r.error_kind is ErrorKind.INTERNAL