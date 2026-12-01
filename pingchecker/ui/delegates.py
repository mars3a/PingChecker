"""Делегат мини-графика последних измерений RTT."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPalette, QPen, QPolygonF
from PySide6.QtWidgets import QStyle, QStyledItemDelegate

from ..core.limits import HISTORY_POINTS
from .results_model import GRAPH_ROLE

_LOST_COLOR = QColor(220, 50, 50)


class SparklineDelegate(QStyledItemDelegate):
    """Линия RTT; потери: красные засечки внизу. Шкала по максимуму окна."""

    def sizeHint(self, option, index) -> QSize:
        base = super().sizeHint(option, index)
        return QSize(max(base.width(), 120), base.height())

    def paint(self, painter: QPainter, option, index) -> None:
        super().paint(painter, option, index)      # фон, выделение
        rtts = index.data(GRAPH_ROLE)
        if not rtts:
            return
        r = option.rect.adjusted(3, 3, -3, -3)
        if r.width() < 4 or r.height() < 4:
            return

        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        role = (QPalette.ColorRole.HighlightedText if selected
                else QPalette.ColorRole.Text)
        color = option.palette.color(role)

        values = [v for v in rtts if v is not None]
        top = max(max(values, default=0.0), 1.0)
        step = r.width() / max(HISTORY_POINTS - 1, 1)

        def point(i: int, v: float) -> QPointF:
            return QPointF(r.left() + i * step, r.bottom() - (v / top) * r.height())

        painter.save()
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            line_pen = QPen(color)
            line_pen.setWidthF(1.2)
            dot_pen = QPen(color)
            dot_pen.setWidthF(3.0)
            lost_pen = QPen(_LOST_COLOR)
            lost_pen.setWidthF(1.5)

            run: list[QPointF] = []

            def flush() -> None:
                if len(run) == 1:
                    painter.setPen(dot_pen)
                    painter.drawPoint(run[0])
                elif len(run) > 1:
                    painter.setPen(line_pen)
                    painter.drawPolyline(QPolygonF(run))
                run.clear()

            for i, v in enumerate(rtts):
                if v is None:
                    flush()
                    painter.setPen(lost_pen)
                    x = r.left() + i * step
                    painter.drawLine(QPointF(x, r.bottom() - 4), QPointF(x, r.bottom()))
                else:
                    run.append(point(i, v))
            flush()
        finally:
            painter.restore()