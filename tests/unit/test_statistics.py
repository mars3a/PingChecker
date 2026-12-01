# test_statistics.py
import random
import pytest
from pingchecker.core.statistics import RTTAccumulator, compute_stats


def test_basic():
    s = compute_stats([10.0, 20.0, None, 30.0])
    assert (s.sent, s.received) == (4, 3)
    assert (s.rtt_min_ms, s.rtt_max_ms, s.rtt_avg_ms, s.rtt_last_ms) == (10.0, 30.0, 20.0, 30.0)
    assert s.jitter_ms == 10.0
    assert s.loss_pct == 25.0


def test_no_replies():
    s = compute_stats([None, None])
    assert s.loss_pct == 100.0
    assert s.rtt_min_ms is s.rtt_avg_ms is s.jitter_ms is None


def test_nothing_sent():
    s = compute_stats([])
    assert s.sent == 0 and s.loss_pct is None


def test_single_reply_jitter_zero():
    assert compute_stats([5.0]).jitter_ms == 0.0


def test_accumulator_matches_reference():
    rnd = random.Random(1)
    data = [None if rnd.random() < 0.3 else rnd.uniform(0, 300) for _ in range(500)]
    ok = [x for x in data if x is not None]
    diffs = [abs(b - a) for a, b in zip(ok, ok[1:])]
    s = compute_stats(data)
    assert s.sent == 500 and s.received == len(ok)
    assert s.rtt_avg_ms == pytest.approx(sum(ok) / len(ok))
    assert s.jitter_ms == pytest.approx(sum(diffs) / len(diffs))


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), -1.0, "5", True])
def test_bad_rtt_rejected_and_state_unchanged(bad):
    acc = RTTAccumulator()
    acc.add(1.0)
    with pytest.raises((TypeError, ValueError)):
        acc.add(bad)
    assert acc.sent == 1 and acc.received == 1