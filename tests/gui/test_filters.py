from PySide6.QtCore import Qt

from pingchecker.core.enums import HostKind, IPFamily, ProbeStatus
from pingchecker.core.models import Host, HostSnapshot, ResolvedTarget
from pingchecker.core.statistics import RTTStats
from pingchecker.ui.proxy import ResultsFilterProxy
from pingchecker.ui.results_model import COL_AVG, ResultsModel


def snap(host, status=ProbeStatus.OK, avg=None):
    h = Host(host, HostKind.IPV4, host)
    st = RTTStats(4, 4, 1.0, 5.0, avg, avg, 0.5) if avg is not None \
        else RTTStats(4, 0, None, None, None, None, None)
    return HostSnapshot(h, status, ResolvedTarget(host, IPFamily.IPV4),
                        st, (), 4, None)


def build(snaps):
    m = ResultsModel()
    p = ResultsFilterProxy()
    p.setSourceModel(m)
    m.set_snapshots(snaps)
    return m, p


def visible(p):
    return [p.index(r, 0).data() for r in range(p.rowCount())]


def test_search_by_host_and_ip(qapp):
    m, p = build([snap("ya.ru"), snap("10.0.0.1"), snap("google.com")])
    p.set_search("ya")
    assert visible(p) == ["ya.ru"]
    p.set_search("10.0")
    assert visible(p) == ["10.0.0.1"]
    p.set_search("")
    assert len(visible(p)) == 3


def test_filter_by_status(qapp):
    m, p = build([snap("a"), snap("b", ProbeStatus.UNAVAILABLE),
                  snap("c", ProbeStatus.PARTIAL)])
    p.set_statuses({ProbeStatus.UNAVAILABLE})
    assert visible(p) == ["b"]
    p.set_statuses(None)
    assert len(visible(p)) == 3


def test_sort_by_avg_is_numeric_and_empties_last(qapp):
    m, p = build([snap("a", avg=100.0), snap("b", avg=9.0),
                  snap("c", ProbeStatus.UNAVAILABLE)])
    p.sort(COL_AVG, Qt.SortOrder.AscendingOrder)
    assert visible(p) == ["b", "a", "c"]     # 9 < 100 < пусто
    p.sort(COL_AVG, Qt.SortOrder.DescendingOrder)
    assert visible(p) == ["c", "a", "b"]


def test_source_rows_mapping(qapp):
    m, p = build([snap("a"), snap("b"), snap("c")])
    p.set_search("c")
    assert p.source_rows([0]) == [2]