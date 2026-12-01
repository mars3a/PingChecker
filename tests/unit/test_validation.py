# test_validation.py
import pytest
from pingchecker.core.enums import HostKind, ProbeProtocol
from pingchecker.core.errors import ValidationError
from pingchecker.core.models import ProbeParams
from pingchecker.core.validation import build_params, parse_host


@pytest.mark.parametrize("raw,kind,value,zone", [
    ("192.168.1.1", HostKind.IPV4, "192.168.1.1", None),
    ("  8.8.8.8 ", HostKind.IPV4, "8.8.8.8", None),
    ("2001:DB8:0:0::1", HostKind.IPV6, "2001:db8::1", None),
    ("[::1]", HostKind.IPV6, "::1", None),
    ("fe80::1%eth0", HostKind.IPV6, "fe80::1", "eth0"),
    ("Example.COM.", HostKind.FQDN, "example.com", None),
    ("пример.рф", HostKind.FQDN, "xn--e1afmkfd.xn--p1ai", None),
    ("router", HostKind.FQDN, "router", None),
])
def test_valid(raw, kind, value, zone):
    h = parse_host(raw)
    assert (h.kind, h.value, h.zone_id) == (kind, value, zone)


@pytest.mark.parametrize("raw", [
    "", "   ", "256.1.1.1", "1.2.3", "12345", "1.2.3.4.5", "a b", "-bad.com",
    "a..b", "0.0.0.0", "::", "224.0.0.1", "255.255.255.255", "host%eth0",
    "example.123", "[1.2.3.4]", "fe80::1%", "x" * 300, "ho\x00st",
])
def test_invalid(raw):
    h = parse_host(raw)
    assert h.kind is HostKind.INVALID and h.error


def test_defaults_valid():
    p = ProbeParams()
    assert p.max_workers == 10 and p.count == 4


@pytest.mark.parametrize("kwargs,field", [
    ({"max_workers": 21}, "max_workers"),
    ({"max_workers": 0}, "max_workers"),
    ({"count": 1001}, "count"),
    ({"interval_ms": 9}, "interval_ms"),
    ({"timeout_ms": 60_001}, "timeout_ms"),
    ({"packet_size": 65_501}, "packet_size"),
    ({"ttl": 0}, "ttl"),
    ({"count": True}, "count"),
    ({"protocol": ProbeProtocol.TCP}, "tcp_port"),
    ({"protocol": ProbeProtocol.TCP, "tcp_port": 80, "ttl": 5}, "ttl"),
    ({"tcp_fallback": True}, "tcp_port"),
])
def test_invalid_params(kwargs, field):
    with pytest.raises(ValidationError) as e:
        ProbeParams(**kwargs)
    assert field in {i.field for i in e.value.issues}


def test_build_params_reports_all_issues():
    p, issues = build_params(count=0, max_workers=99)
    assert p is None and {i.field for i in issues} == {"count", "max_workers"}