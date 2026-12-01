import socket
import time

import pytest

from pingchecker.application.dns_resolver import DnsResolver
from pingchecker.application.scheduler import Scheduler
from pingchecker.backends.fake import FakeBackend, always_reply, by_sequence
from pingchecker.core.enums import ErrorKind, ProbeProtocol, ProbeStatus
from pingchecker.core.errors import BackendUnavailableError
from pingchecker.core.models import ProbeParams, RunConfig
from pingchecker.core.validation import parse_host

pytestmark = pytest.mark.timeout(60)


def hosts(n):
    return tuple(parse_host(f"10.0.{i // 250}.{i % 250 + 1}") for i in range(n))


def cfg(n, **kw):
    kw.setdefault("count", 1)
    kw.setdefault("interval_ms", 10)
    return RunConfig(hosts(n), ProbeParams(**kw))


def statuses(run):
    return [s.status for s in run.snapshots()]


@pytest.mark.parametrize("limit", [1, 10, 20])
def test_limit_never_exceeded_and_reached(limit):
    fake = FakeBackend(latency_s=0.1)
    run = Scheduler(fake).start(cfg(100, max_workers=limit))
    assert run.wait(30)
    assert run.peak_active == limit
    assert fake.max_active == limit
    assert set(statuses(run)) == {ProbeStatus.OK}
    assert run.progress() == (100, 100)


def test_1000_hosts_limit_20():
    fake = FakeBackend(latency_s=0.001)
    run = Scheduler(fake).start(cfg(1000, max_workers=20))
    assert run.wait(60)
    assert run.peak_active <= 20 and fake.max_active <= 20
    assert set(statuses(run)) == {ProbeStatus.OK}


def test_limit_above_20_rejected_by_params():
    with pytest.raises(Exception):
        ProbeParams(max_workers=21)


def test_stop_cancels_everything_fast_and_keeps_stats():
    fake = FakeBackend(latency_s=0.05)
    run = Scheduler(fake).start(cfg(50, count=1000, max_workers=5))
    time.sleep(0.5)
    t0 = time.monotonic()
    run.stop()
    assert run.wait(2.0)
    assert time.monotonic() - t0 < 2.0
    snaps = run.snapshots()
    assert all(s.status is ProbeStatus.CANCELLED for s in snaps)
    assert sum(1 for s in snaps if s.stats.sent > 0) == 5     # активные сохранили данные
    assert all(s.stats.sent < 1000 for s in snaps)


def test_interval_between_starts():
    run = Scheduler(FakeBackend()).start(cfg(1, count=3, interval_ms=200))
    t0 = time.monotonic()
    assert run.wait(5)
    assert time.monotonic() - t0 >= 0.39


def test_timeout_longer_than_interval_no_overlap():
    fake = FakeBackend(latency_s=0.3)
    run = Scheduler(fake).start(cfg(1, count=3, interval_ms=100))
    t0 = time.monotonic()
    assert run.wait(10)
    assert time.monotonic() - t0 >= 0.85          # 3 x 0.3 последовательно
    assert fake.max_active == 1


def test_duplicates_not_probed_concurrently():
    fake = FakeBackend(latency_s=0.05)
    h = parse_host("1.1.1.1")
    run = Scheduler(fake).start(RunConfig((h, h, h), ProbeParams(count=2, interval_ms=10)))
    assert run.wait(10)
    assert fake.violations == []
    assert len(fake.calls) == 6


def test_invalid_and_dns_errors():
    def fail(*a): raise socket.gaierror(11001, "nope")
    sched = Scheduler(FakeBackend(), DnsResolver(timeout_s=1, getaddrinfo=fail))
    hs = (parse_host("bad host"), parse_host("nope.example"), parse_host("1.1.1.1"))
    run = sched.start(RunConfig(hs, ProbeParams(count=1, interval_ms=10)))
    assert run.wait(10)
    assert statuses(run) == [ProbeStatus.INVALID, ProbeStatus.DNS_ERROR, ProbeStatus.OK]


def test_family_mismatch_is_invalid():
    from pingchecker.core.enums import IPFamily
    run = Scheduler(FakeBackend()).start(cfg(1, ip_family=IPFamily.IPV6))
    assert run.wait(10)
    assert statuses(run) == [ProbeStatus.INVALID]


def test_partial_status_from_losses():
    fake = FakeBackend(by_sequence([1.0, None]))
    run = Scheduler(fake).start(cfg(1, count=4))
    assert run.wait(10)
    s = run.snapshots()[0]
    assert s.status is ProbeStatus.PARTIAL and s.loss_pct == 50.0


def test_recheck_rules():
    run = Scheduler(FakeBackend(latency_s=0.2)).start(cfg(1))
    assert run.recheck(0) is False                # ещё проверяется
    assert run.wait(5)
    old = run.results()[0]
    assert run.recheck(0) is True
    assert run.wait(5)
    assert run.results()[0] is not old
    assert run.snapshots()[0].status is ProbeStatus.OK
    assert run.progress() == (1, 1)
    assert run.recheck(99) is False


def test_recheck_after_stop_uses_fresh_token():
    run = Scheduler(FakeBackend(latency_s=5)).start(cfg(1))
    time.sleep(0.1)
    run.stop()
    assert run.wait(2)
    assert run.snapshots()[0].status is ProbeStatus.CANCELLED
    run2_ok = run.recheck(0)
    assert run2_ok is True
    run.stop()
    assert run.wait(2)


def test_callbacks():
    calls, done = [], []
    run = Scheduler(FakeBackend()).start(
        cfg(5), on_update=lambda i, r: calls.append(i),
        on_finished=lambda r: done.append(1))
    assert run.wait(5)
    time.sleep(0.1)
    assert set(calls) == {0, 1, 2, 3, 4} and done == [1]


def test_unavailable_backend_raises_without_fallback():
    fake = FakeBackend(unavailable=BackendUnavailableError(ErrorKind.NO_PERMISSION))
    with pytest.raises(BackendUnavailableError):
        Scheduler(fake).start(cfg(1))


def test_tcp_fallback_only_on_no_permission():
    denied = FakeBackend(unavailable=BackendUnavailableError(ErrorKind.NO_PERMISSION))
    tcp = FakeBackend()
    run = Scheduler(denied, fallback_backend=tcp).start(
        cfg(1, tcp_fallback=True, tcp_port=80))
    assert run.wait(5) and run.used_fallback and len(tcp.calls) == 1

    other = FakeBackend(unavailable=BackendUnavailableError(ErrorKind.INTERNAL))
    with pytest.raises(BackendUnavailableError):
        Scheduler(other, fallback_backend=FakeBackend()).start(
            cfg(1, tcp_fallback=True, tcp_port=80))


def test_empty_valid_list_finishes_immediately():
    run = Scheduler(FakeBackend()).start(
        RunConfig((parse_host("bad host"),), ProbeParams()))
    assert run.wait(1)