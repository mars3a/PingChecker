import socket
import threading
import time

from pingchecker.application import dns_resolver as d
from pingchecker.application.dns_resolver import DnsResolver
from pingchecker.core.cancellation import CancellationToken
from pingchecker.core.enums import IPFamily
from pingchecker.core.validation import parse_host

V4 = (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0))
V6 = (socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("2606:2800::1", 0, 0, 0))


def resolver(fn, timeout=1.0, inflight=32):
    return DnsResolver(timeout_s=timeout, getaddrinfo=fn, max_inflight=inflight)


def test_literals_do_not_hit_dns():
    def boom(*a): raise AssertionError("DNS must not be called")
    r = resolver(boom)
    tok = CancellationToken()
    assert r.resolve(parse_host("1.2.3.4"), IPFamily.AUTO, tok).target.ip == "1.2.3.4"
    out = r.resolve(parse_host("fe80::1%eth0"), IPFamily.AUTO, tok)
    assert out.target.zone_id == "eth0"


def test_family_mismatch():
    r = resolver(lambda *a: [])
    out = r.resolve(parse_host("1.2.3.4"), IPFamily.IPV6, CancellationToken())
    assert out.error == d.ERR_FAMILY_MISMATCH


def test_auto_prefers_ipv4():
    r = resolver(lambda *a: [V6, V4])
    assert r.resolve(parse_host("a.com"), IPFamily.AUTO, CancellationToken()).target.ip == "93.184.216.34"


def test_ipv6_selected_and_missing_family():
    r = resolver(lambda *a: [V4])
    tok = CancellationToken()
    assert r.resolve(parse_host("a.com"), IPFamily.IPV6, tok).error == d.ERR_NO_ADDRESS
    r2 = resolver(lambda *a: [V4, V6])
    assert r2.resolve(parse_host("a.com"), IPFamily.IPV6, tok).target.family is IPFamily.IPV6


def test_not_found():
    def fail(*a): raise socket.gaierror(11001, "nope")
    out = resolver(fail).resolve(parse_host("a.com"), IPFamily.AUTO, CancellationToken())
    assert out.error == d.ERR_NOT_FOUND


def test_timeout_does_not_block_long():
    gate = threading.Event()
    r = resolver(lambda *a: gate.wait(10), timeout=0.3)
    t0 = time.monotonic()
    out = r.resolve(parse_host("a.com"), IPFamily.AUTO, CancellationToken())
    assert out.error == d.ERR_TIMEOUT and time.monotonic() - t0 < 1.0
    gate.set()


def test_cancel_interrupts_lookup():
    gate, tok = threading.Event(), CancellationToken()
    r = resolver(lambda *a: gate.wait(10), timeout=5.0)
    threading.Timer(0.1, tok.cancel).start()
    t0 = time.monotonic()
    assert r.resolve(parse_host("a.com"), IPFamily.AUTO, tok).error == d.ERR_CANCELLED
    assert time.monotonic() - t0 < 0.5
    gate.set()


def test_busy_when_too_many_hung_lookups():
    gate = threading.Event()
    r = resolver(lambda *a: gate.wait(10), timeout=0.1, inflight=2)
    tok = CancellationToken()
    for _ in range(2):
        assert r.resolve(parse_host("a.com"), IPFamily.AUTO, tok).error == d.ERR_TIMEOUT
    assert r.resolve(parse_host("a.com"), IPFamily.AUTO, tok).error == d.ERR_BUSY
    gate.set()