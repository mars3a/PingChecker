# test_host_result.py
from pingchecker.core.enums import ErrorKind, PingOutcome, ProbeStatus
from pingchecker.core.models import HostResult, PingResult
from pingchecker.core.validation import parse_host


def reply(i, rtt): return PingResult(i, PingOutcome.REPLY, rtt_ms=rtt)
def lost(i): return PingResult(i, PingOutcome.TIMEOUT)


def make(planned=4): return HostResult(parse_host("example.com"), planned)


def test_ok_partial_unavailable():
    for rtts, expected in [([1, 2, 3, 4], ProbeStatus.OK),
                           ([1, None, 3, 4], ProbeStatus.PARTIAL),
                           ([None] * 4, ProbeStatus.UNAVAILABLE)]:
        r = make()
        for i, x in enumerate(rtts):
            r.record(lost(i) if x is None else reply(i, float(x)))
        assert r.finalize(cancelled=False) is expected


def test_cancel_midway_keeps_stats():
    r = make()
    r.record(reply(0, 10.0)); r.record(reply(1, 20.0))
    assert r.finalize(cancelled=True) is ProbeStatus.CANCELLED
    s = r.snapshot()
    assert s.stats.sent == 2 and s.stats.rtt_avg_ms == 15.0


def test_never_started_is_cancelled_without_loss():
    r = make()
    assert r.finalize(cancelled=True) is ProbeStatus.CANCELLED
    assert r.snapshot().loss_pct is None


def test_late_results_ignored_after_terminal():
    r = make(2)
    r.record(reply(0, 1.0)); r.finalize(cancelled=True)
    assert r.record(reply(1, 2.0)) is False
    assert r.snapshot().stats.sent == 1


def test_cannot_exceed_planned_and_cancelled_ping_not_counted():
    r = make(1)
    assert r.record(PingResult(0, PingOutcome.CANCELLED)) is False
    assert r.record(reply(0, 1.0)) is True
    assert r.record(reply(1, 2.0)) is False


def test_error_reply_counts_as_loss():
    r = make(1)
    r.record(PingResult(0, PingOutcome.ERROR, error_kind=ErrorKind.TTL_EXPIRED))
    assert r.finalize(cancelled=False) is ProbeStatus.UNAVAILABLE


def test_history_capped_at_50_with_gaps():
    r = make(200)
    for i in range(120):
        r.record(lost(i) if i % 10 == 0 else reply(i, 1.0))
    h = r.snapshot().recent_rtts
    assert len(h) == 50 and None in h


def test_fail_is_final():
    r = make()
    assert r.fail(ProbeStatus.DNS_ERROR, "nxdomain")
    assert r.record(reply(0, 1.0)) is False
    assert r.finalize(cancelled=True) is ProbeStatus.DNS_ERROR