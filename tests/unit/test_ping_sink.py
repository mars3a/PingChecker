from pingchecker.application.ping_sink import PingSink
from pingchecker.application.scheduler import Scheduler
from pingchecker.backends.fake import FakeBackend, by_sequence
from pingchecker.core.enums import PingOutcome
from pingchecker.core.models import PingResult, ProbeParams, RunConfig
from pingchecker.core.validation import parse_host
from pingchecker.storage.detail_codec import decode


def test_add_blob_reset():
    s = PingSink()
    assert s.blob(0) is None
    s.add(0, PingResult(0, PingOutcome.REPLY, rtt_ms=12.5))
    s.add(0, PingResult(1, PingOutcome.TIMEOUT))
    back = decode(s.blob(0))
    assert [p.outcome for p in back] == [PingOutcome.REPLY, PingOutcome.TIMEOUT]
    assert back[0].rtt_ms == 12.5 and back[1].seq == 1
    assert s.count(0) == 2
    s.reset(0)
    assert s.blob(0) is None


def test_scheduler_fills_sink_and_recheck_resets():
    sink = PingSink()
    fake = FakeBackend(by_sequence([1.0, None]))
    cfg = RunConfig((parse_host("1.1.1.1"), parse_host("2.2.2.2")),
                    ProbeParams(count=4, interval_ms=10))
    run = Scheduler(fake).start(cfg, sink=sink)
    assert run.wait(10)
    assert sink.count(0) == 4 and sink.count(1) == 4
    outcomes = [p.outcome for p in decode(sink.blob(0))]
    assert outcomes == [PingOutcome.REPLY, PingOutcome.TIMEOUT] * 2

    assert run.recheck(0) is True
    assert run.wait(10)
    assert sink.count(0) == 4          # старые данные сброшены, не удвоились
    assert sink.count(1) == 4