from PySide6.QtCore import Qt

from pingchecker.core.enums import HostKind, IPFamily, ProbeStatus
from pingchecker.core.models import Host, HostSnapshot, ResolvedTarget
from pingchecker.core.statistics import RTTStats
from pingchecker.ui.results_model import (
    COL_AVG, COL_GRAPH, COL_HOST, COL_LOSS, COL_MIN, COL_RESOLVED,
    COL_STATUS, GRAPH_ROLE, ResultsModel,
)


def snap(host="1.1.1.1", status=ProbeStatus.OK, avg=3.0, last=2.0,
         rtts=(1.0, None, 2.0)):
    h = Host(host, HostKind.IPV4, host)
    st = RTTStats(4, 4, 1.0, 5.0, avg, last, 0.5)
    return HostSnapshot(h, status, ResolvedTarget(host, IPFamily.IPV4),
                        st, tuple(rtts), 4, None)


def no_reply():
    h = Host("2.2.2.2", HostKind.IPV4, "2.2.2.2")
    return HostSnapshot(h, ProbeStatus.UNAVAILABLE, None,
                        RTTStats(4, 0, None, None, None, None, None), (), 4, None)


def test_display_values(qapp):
    m = ResultsModel()
    m.set_snapshots([snap(), no_reply()])
    assert m.rowCount() == 2 and m.columnCount() == 12
    assert m.index(0, COL_HOST).data() == "1.1.1.1"
    assert m.index(0, COL_RESOLVED).data() == "1.1.1.1"
    assert m.index(0, COL_STATUS).data() == "OK"
    assert m.index(0, COL_AVG).data() == "3.0"
    assert m.index(0, COL_LOSS).data() == "0.0%"
    assert m.index(1, COL_AVG).data() == "—"
    assert m.index(1, COL_MIN).data() == "—"
    assert m.index(1, COL_LOSS).data() == "100.0%"
    assert m.index(1, COL_RESOLVED).data() == ""
    assert m.index(0, COL_GRAPH).data(GRAPH_ROLE) == (1.0, None, 2.0)


def test_only_changed_rows_are_signalled(qapp):
    m = ResultsModel()
    events = []
    m.dataChanged.connect(lambda a, b: events.append((a.row(), b.row())))
    a, b = snap("1.1.1.1"), snap("2.2.2.2")
    m.set_snapshots([a, b])                # смена размера: reset, не dataChanged
    assert events == []
    m.set_snapshots([a, b])                # без изменений
    assert events == []
    m.set_snapshots([a, snap("2.2.2.2", avg=9.0)])
    assert events == [(1, 1)]


def test_high_rtt_highlight(qapp):
    m = ResultsModel()
    m.set_threshold(100.0)
    m.set_snapshots([snap(avg=150.0, last=10.0)])
    bg = Qt.ItemDataRole.BackgroundRole
    assert m.index(0, COL_AVG).data(bg) is not None
    assert m.index(0, COL_MIN).data(bg) is None
    m.set_threshold(200.0)
    assert m.index(0, COL_AVG).data(bg) is None