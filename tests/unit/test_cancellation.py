# test_cancellation.py
import threading
from pingchecker.core.cancellation import CancellationToken


def test_callbacks_exactly_once_under_race():
    token, calls = CancellationToken(), []
    token.register_callback(lambda: calls.append(1))
    barrier = threading.Barrier(16)

    def go():
        barrier.wait()
        token.cancel()

    threads = [threading.Thread(target=go) for _ in range(16)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert calls == [1]


def test_register_after_cancel_runs_immediately():
    token, calls = CancellationToken(), []
    token.cancel()
    token.register_callback(lambda: calls.append(1))
    assert calls == [1]


def test_failing_callback_does_not_block_others():
    token, calls = CancellationToken(), []
    token.register_callback(lambda: 1 / 0)
    token.register_callback(lambda: calls.append(1))
    token.cancel()
    assert calls == [1]


def test_wait():
    token = CancellationToken()
    assert token.wait(0.01) is False
    token.cancel()
    assert token.wait(0.01) is True