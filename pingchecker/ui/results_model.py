"""
Модель таблицы результатов.

Заголовки берутся из i18n и перерисовываются при смене языка.
SORT_ROLE отдаёт числовые значения, чтобы сортировка по RTT и статусу
не была строковой.
"""

from __future__ import annotations

from typing import Optional, Sequence

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PySide6.QtGui import QBrush, QColor

from ..core.enums import ProbeStatus
from ..core.limits import HIGH_RTT_DEFAULT_MS
from ..core.models import HostSnapshot
from .i18n import signals as i18n_signals, tr

(COL_HOST, COL_RESOLVED, COL_STATUS, COL_SENT, COL_RECEIVED, COL_LOSS,
 COL_MIN, COL_AVG, COL_MAX, COL_JITTER, COL_LAST, COL_GRAPH) = range(12)

COLUMN_KEYS = ("col.host", "col.resolved", "col.status", "col.sent",
               "col.received", "col.loss", "col.min", "col.avg", "col.max",
               "col.jitter", "col.last", "col.graph")

_NUMERIC = frozenset({COL_SENT, COL_RECEIVED, COL_LOSS, COL_MIN, COL_AVG,
                      COL_MAX, COL_JITTER, COL_LAST})
_HIGH_RTT_COLUMNS = frozenset({COL_AVG, COL_LAST})

GRAPH_ROLE = Qt.ItemDataRole.UserRole.value + 1
SORT_ROLE = Qt.ItemDataRole.UserRole.value + 2
_DASH = "—"
_NO_RTT_SORT = 1e9

_STATUS_COLORS = {
    ProbeStatus.OK: QColor(0, 150, 60),
    ProbeStatus.PARTIAL: QColor(200, 120, 0),
    ProbeStatus.UNAVAILABLE: QColor(200, 40, 40),
    ProbeStatus.DNS_ERROR: QColor(200, 40, 40),
    ProbeStatus.NETWORK_ERROR: QColor(200, 40, 40),
    ProbeStatus.CANCELLED: QColor(200, 120, 0),
    ProbeStatus.INVALID: QColor(128, 128, 128),
    ProbeStatus.DUPLICATE: QColor(128, 128, 128),
    ProbeStatus.PENDING: QColor(128, 128, 128),
    ProbeStatus.RUNNING: QColor(30, 110, 200),
}

_STATUS_RANK = {
    ProbeStatus.PENDING: 0,
    ProbeStatus.RUNNING: 1,
    ProbeStatus.OK: 2,
    ProbeStatus.PARTIAL: 3,
    ProbeStatus.UNAVAILABLE: 4,
    ProbeStatus.DNS_ERROR: 5,
    ProbeStatus.NETWORK_ERROR: 6,
    ProbeStatus.CANCELLED: 7,
    ProbeStatus.INVALID: 8,
    ProbeStatus.DUPLICATE: 9,
}
_HIGH_RTT_BG = QColor(255, 170, 0, 90)


def _rtt(v: Optional[float]) -> str:
    return _DASH if v is None else f"{v:.1f}"


def _rtt_sort(v: Optional[float]):
    return _NO_RTT_SORT if v is None else float(v)


class ResultsModel(QAbstractTableModel):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._snaps: list[HostSnapshot] = []
        self._threshold = HIGH_RTT_DEFAULT_MS
        i18n_signals.language_changed.connect(self._on_language_changed)

    # ------------------------------------------------------------ данные
    def set_snapshots(self, snaps: Sequence[HostSnapshot]) -> None:
        new = list(snaps)
        if len(new) != len(self._snaps):
            self.beginResetModel()
            self._snaps = new
            self.endResetModel()
            return
        old, self._snaps = self._snaps, new
        last_col = len(COLUMN_KEYS) - 1
        for i, (a, b) in enumerate(zip(old, new)):
            if a != b:
                self.dataChanged.emit(self.index(i, 0), self.index(i, last_col))

    def snapshot_at(self, row: int) -> Optional[HostSnapshot]:
        return self._snaps[row] if 0 <= row < len(self._snaps) else None

    def set_threshold(self, ms: float) -> None:
        self._threshold = float(ms)
        if self._snaps:
            self.dataChanged.emit(self.index(0, COL_AVG),
                                  self.index(len(self._snaps) - 1, COL_LAST))

    def _on_language_changed(self, _lang: str) -> None:
        try:
            self.headerDataChanged.emit(Qt.Orientation.Horizontal, 0,
                                        len(COLUMN_KEYS) - 1)
        except RuntimeError:
            pass          # объект Qt уже удалён

    # ------------------------------------------------------------ Qt API
    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._snaps)

    def columnCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(COLUMN_KEYS)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal:
            if 0 <= section < len(COLUMN_KEYS):
                return tr(COLUMN_KEYS[section])
            return None
        return section + 1

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self._snaps):
            return None
        s = self._snaps[index.row()]
        col = index.column()

        if role == Qt.ItemDataRole.DisplayRole:
            return self._text(s, col)
        if role == SORT_ROLE:
            return self._sort_value(s, col)
        if role == Qt.ItemDataRole.TextAlignmentRole and col in _NUMERIC:
            return (Qt.AlignmentFlag.AlignRight
                    | Qt.AlignmentFlag.AlignVCenter).value
        if role == Qt.ItemDataRole.ForegroundRole and col == COL_STATUS:
            color = _STATUS_COLORS.get(s.status)
            return QBrush(color) if color else None
        if role == Qt.ItemDataRole.BackgroundRole and col in _HIGH_RTT_COLUMNS:
            v = s.stats.rtt_avg_ms if col == COL_AVG else s.stats.rtt_last_ms
            if v is not None and v > self._threshold:
                return QBrush(_HIGH_RTT_BG)
            return None
        if role == Qt.ItemDataRole.ToolTipRole and col in (COL_HOST, COL_STATUS):
            return s.error
        if role == GRAPH_ROLE and col == COL_GRAPH:
            return s.recent_rtts
        return None

    @staticmethod
    def _text(s: HostSnapshot, col: int) -> str:
        st = s.stats
        if col == COL_HOST:
            return s.host.raw
        if col == COL_RESOLVED:
            return s.resolved.ip if s.resolved else ""
        if col == COL_STATUS:
            return s.status.value
        if col == COL_SENT:
            return str(st.sent)
        if col == COL_RECEIVED:
            return str(st.received)
        if col == COL_LOSS:
            return _DASH if s.loss_pct is None else f"{s.loss_pct:.1f}%"
        if col == COL_MIN:
            return _rtt(st.rtt_min_ms)
        if col == COL_AVG:
            return _rtt(st.rtt_avg_ms)
        if col == COL_MAX:
            return _rtt(st.rtt_max_ms)
        if col == COL_JITTER:
            return _rtt(st.jitter_ms)
        if col == COL_LAST:
            return _rtt(st.rtt_last_ms)
        return ""

    @staticmethod
    def _sort_value(s: HostSnapshot, col: int):
        st = s.stats
        if col == COL_HOST:
            return s.host.value
        if col == COL_RESOLVED:
            return s.resolved.ip if s.resolved else ""
        if col == COL_STATUS:
            return _STATUS_RANK.get(s.status, 99)
        if col == COL_SENT:
            return st.sent
        if col == COL_RECEIVED:
            return st.received
        if col == COL_LOSS:
            return 100.0 if s.loss_pct is None else float(s.loss_pct)
        if col == COL_MIN:
            return _rtt_sort(st.rtt_min_ms)
        if col == COL_AVG:
            return _rtt_sort(st.rtt_avg_ms)
        if col == COL_MAX:
            return _rtt_sort(st.rtt_max_ms)
        if col == COL_JITTER:
            return _rtt_sort(st.jitter_ms)
        if col == COL_LAST:
            return _rtt_sort(st.rtt_last_ms)
        return 0