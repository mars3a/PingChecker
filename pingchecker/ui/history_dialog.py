"""
Просмотр истории проверок: список запусков и результаты выбранного запуска.

Кнопки: обновить, очистить всю историю, экспорт итогов, экспорт по пакетам.
ПКМ по запуску — удаление одной записи (без подтверждения).
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional, Sequence

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QFileDialog, QHBoxLayout, QMenu, QMessageBox,
    QPushButton, QSplitter, QTableView, QVBoxLayout,
)

from ..core.enums import IPFamily, PingOutcome, ProbeStatus
from ..core.limits import HISTORY_POINTS
from ..core.models import HostSnapshot, ResolvedTarget
from ..core.statistics import RTTStats
from ..core.validation import parse_host
from ..exporters import csv_exporter, detail_exporter, json_exporter, xlsx_exporter
from ..storage.detail_codec import decode
from ..storage.repositories import RunRepository
from .delegates import SparklineDelegate
from .i18n import signals as i18n_signals, tr
from .results_model import COL_GRAPH, ResultsModel


def _fmt_dt(ts: Optional[float]) -> str:
    if ts is None:
        return "—"
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _fmt_duration(run: dict) -> str:
    if run.get("finished_at") is None:
        return "—"
    return tr("history.duration",
              value=f"{run['finished_at'] - run['started_at']:.1f}")


def _fmt_state(run: dict) -> str:
    if run.get("interrupted"):
        return tr("history.state.interrupted")
    if run.get("finished_at") is None:
        return tr("history.state.active")
    return tr("history.state.finished")


class RunsModel(QAbstractTableModel):
    HEADER_KEYS = ("history.col.id", "history.col.started",
                   "history.col.duration", "history.col.hosts",
                   "history.col.state")

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._runs: list[dict] = []
        i18n_signals.language_changed.connect(self._on_language_changed)

    def set_runs(self, runs: Sequence[dict]) -> None:
        self.beginResetModel()
        self._runs = list(runs)
        self.endResetModel()

    def run_at(self, row: int) -> Optional[dict]:
        return self._runs[row] if 0 <= row < len(self._runs) else None

    def _on_language_changed(self, _lang: str) -> None:
        try:
            self.headerDataChanged.emit(Qt.Orientation.Horizontal, 0,
                                        len(self.HEADER_KEYS) - 1)
            if self._runs:
                self.dataChanged.emit(
                    self.index(0, 0), self.index(len(self._runs) - 1,
                                                 len(self.HEADER_KEYS) - 1))
        except RuntimeError:
            pass

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._runs)

    def columnCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.HEADER_KEYS)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal:
            return tr(self.HEADER_KEYS[section])
        return section + 1

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if role != Qt.ItemDataRole.DisplayRole or not index.isValid():
            return None
        run = self._runs[index.row()]
        col = index.column()
        if col == 0:
            return run["id"]
        if col == 1:
            return _fmt_dt(run["started_at"])
        if col == 2:
            return _fmt_duration(run)
        if col == 3:
            return run["host_count"]
        return _fmt_state(run)


def snapshots_from_rows(rows: Sequence[dict]) -> list[HostSnapshot]:
    """Строки host_results -> HostSnapshot (с мини-графиком из detail_blob)."""
    out: list[HostSnapshot] = []
    for r in rows:
        host = parse_host(r.get("host_raw") or "")
        resolved = None
        ip = r.get("resolved_ip")
        if ip:
            try:
                family = IPFamily.IPV6 if ":" in ip else IPFamily.IPV4
                resolved = ResolvedTarget(ip, family)
            except ValueError:
                resolved = None

        stats = RTTStats(
            sent=int(r.get("sent") or 0),
            received=int(r.get("received") or 0),
            rtt_min_ms=r.get("rtt_min_ms"),
            rtt_max_ms=r.get("rtt_max_ms"),
            rtt_avg_ms=r.get("rtt_avg_ms"),
            rtt_last_ms=r.get("rtt_last_ms"),
            jitter_ms=r.get("jitter_ms"),
        )

        try:
            status = ProbeStatus(r.get("status") or "")
        except ValueError:
            status = ProbeStatus.NETWORK_ERROR

        recent: tuple = ()
        blob = r.get("detail_blob")
        if blob:
            pings = decode(bytes(blob))
            values = [p.rtt_ms if p.outcome is PingOutcome.REPLY else None
                      for p in pings]
            recent = tuple(values[-HISTORY_POINTS:])

        out.append(HostSnapshot(
            host=host,
            status=status,
            resolved=resolved,
            stats=stats,
            recent_rtts=recent,
            planned=max(stats.sent, 1),
            error=r.get("error"),
        ))
    return out


class HistoryDialog(QDialog):
    def __init__(self, repo: RunRepository, parent=None, *,
                 high_rtt_ms: float = 200.0,
                 csv_delimiter: str = ",",
                 on_repeat: Optional[Callable[[int], bool]] = None) -> None:
        super().__init__(parent)
        self._repo = repo
        self._delimiter = csv_delimiter
        self._on_repeat = on_repeat
        self._rows: list[dict] = []
        self._snapshots: list[HostSnapshot] = []

        self._runs_model = RunsModel(self)
        self._runs_view = QTableView()
        self._runs_view.setModel(self._runs_model)
        self._runs_view.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows)
        self._runs_view.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection)
        self._runs_view.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers)
        self._runs_view.verticalHeader().setVisible(False)
        self._runs_view.setMaximumHeight(220)
        for col, width in enumerate((50, 190, 120, 80, 120)):
            self._runs_view.setColumnWidth(col, width)
        self._runs_view.selectionModel().selectionChanged.connect(
            self._on_selection)
        self._runs_view.setContextMenuPolicy(
            Qt.ContextMenuPolicy.CustomContextMenu)
        self._runs_view.customContextMenuRequested.connect(self._on_runs_menu)

        self._results_model = ResultsModel(self)
        self._results_model.set_threshold(high_rtt_ms)
        self._results_view = QTableView()
        self._results_view.setModel(self._results_model)
        self._results_view.setItemDelegateForColumn(
            COL_GRAPH, SparklineDelegate(self._results_view))
        self._results_view.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows)
        self._results_view.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers)
        self._results_view.setAlternatingRowColors(True)
        self._results_view.verticalHeader().setDefaultSectionSize(24)
        self._results_view.setColumnWidth(0, 220)
        self._results_view.setColumnWidth(COL_GRAPH, 170)

        self._btn_refresh = QPushButton()
        self._btn_refresh.clicked.connect(self.reload)

        self._btn_clear_all = QPushButton()
        self._btn_clear_all.clicked.connect(self.clear_all_history)

        self._btn_summary = QPushButton()
        menu_summary = QMenu(self._btn_summary)
        menu_summary.addAction("CSV…", lambda: self.export_summary("csv"))
        menu_summary.addAction("JSON…", lambda: self.export_summary("json"))
        menu_summary.addAction("XLSX…", lambda: self.export_summary("xlsx"))
        self._btn_summary.setMenu(menu_summary)

        self._btn_details = QPushButton()
        menu_details = QMenu(self._btn_details)
        menu_details.addAction("CSV…", lambda: self.export_details("csv"))
        menu_details.addAction("XLSX…", lambda: self.export_details("xlsx"))
        self._btn_details.setMenu(menu_details)

        self._btn_close = QPushButton()
        self._btn_close.clicked.connect(self.accept)

        buttons = QHBoxLayout()
        buttons.addWidget(self._btn_refresh)
        buttons.addWidget(self._btn_clear_all)
        buttons.addStretch(1)
        buttons.addWidget(self._btn_summary)
        buttons.addWidget(self._btn_details)
        buttons.addWidget(self._btn_close)

        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.addWidget(self._runs_view)
        splitter.addWidget(self._results_view)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 3)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)
        layout.addWidget(splitter, 1)
        layout.addLayout(buttons)

        self.resize(1050, 660)
        self._retranslate()
        i18n_signals.language_changed.connect(self._on_language)
        self.reload()

    # ------------------------------------------------------------------
    def _retranslate(self) -> None:
        self.setWindowTitle(tr("history.title"))
        self._btn_refresh.setText(tr("history.btn.refresh"))
        self._btn_clear_all.setText(tr("history.btn.clear_all"))
        self._btn_summary.setText(tr("history.btn.summary"))
        self._btn_details.setText(tr("history.btn.details"))
        self._btn_close.setText(tr("history.btn.close"))

    def _on_language(self, _lang: str) -> None:
        self._retranslate()

    def done(self, result: int) -> None:      # noqa: A003 (Qt API)
        try:
            i18n_signals.language_changed.disconnect(self._on_language)
        except (RuntimeError, TypeError):
            pass
        super().done(result)

    # ------------------------------------------------------------------
    def reload(self) -> None:
        runs = self._repo.list_runs(50)
        self._runs_model.set_runs(runs)
        if runs:
            self._runs_view.selectRow(0)
        else:
            self._results_model.set_snapshots([])
            self._rows, self._snapshots = [], []
        self._update_buttons()

    def _on_selection(self, *_args) -> None:
        rows = self._runs_view.selectionModel().selectedRows()
        if not rows:
            return
        run = self._runs_model.run_at(rows[0].row())
        if run is None:
            return
        self._rows = self._repo.get_run_results(run["id"])
        self._snapshots = snapshots_from_rows(self._rows)
        self._results_model.set_snapshots(self._snapshots)
        self._update_buttons()

    def _update_buttons(self) -> None:
        has_data = bool(self._snapshots)
        self._btn_summary.setEnabled(has_data)
        self._btn_details.setEnabled(
            has_data and any(r.get("detail_blob") for r in self._rows))
        self._btn_clear_all.setEnabled(self._runs_model.rowCount() > 0)

    # ------------------------------------------------------------------
    # Удаление
    # ------------------------------------------------------------------
    def _on_runs_menu(self, pos) -> None:
        index = self._runs_view.indexAt(pos)
        if not index.isValid():
            return
        self._runs_view.selectRow(index.row())
        menu = QMenu(self)
        act_repeat = None
        if self._on_repeat is not None:
            act_repeat = menu.addAction(tr("history.repeat.action"))
            menu.addSeparator()
        act_delete = menu.addAction(tr("history.delete.action"))
        chosen = menu.exec(self._runs_view.viewport().mapToGlobal(pos))
        if chosen is act_repeat:
            if self.repeat_run(index.row()):
                self.accept()
        elif chosen is act_delete:
            self.delete_run(index.row())

    def repeat_run(self, row: int) -> bool:
        """Start a new run from the selected saved history configuration."""
        run = self._runs_model.run_at(row)
        return bool(run is not None and self._on_repeat
                    and self._on_repeat(int(run["id"])))

    def delete_run(self, row: int) -> bool:
        """Удаляет запуск из истории без подтверждения. True при успехе."""
        run = self._runs_model.run_at(row)
        if run is None:
            return False
        if not self._repo.delete_run(int(run["id"])):
            return False
        self.reload()
        return True

    def _confirm_clear(self) -> bool:
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(tr("history.delete.title"))
        box.setText(tr("history.delete.body"))
        btn_ok = box.addButton(tr("common.ok"),
                               QMessageBox.ButtonRole.AcceptRole)
        btn_cancel = box.addButton(tr("common.cancel"),
                                   QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(btn_cancel)
        box.exec()
        return box.clickedButton() is btn_ok

    def clear_all_history(self) -> int:
        """Удаляет всю историю после подтверждения. Возвращает число записей."""
        if self._runs_model.rowCount() == 0:
            return 0
        if not self._confirm_clear():
            return 0
        deleted = self._repo.clear_all()
        self.reload()
        return deleted

    # ------------------------------------------------------------------
    def snapshots(self) -> list[HostSnapshot]:
        return list(self._snapshots)

    def results_model(self) -> ResultsModel:
        return self._results_model

    def runs_count(self) -> int:
        return self._runs_model.rowCount()

    def run_ids(self) -> list[int]:
        return [self._runs_model.run_at(i)["id"]
                for i in range(self._runs_model.rowCount())]

    def select_row(self, row: int) -> None:
        self._runs_view.selectRow(row)

    # ------------------------------------------------------------------
    def _write(self, path: str, data: bytes) -> None:
        try:
            Path(path).write_bytes(data)
        except OSError as e:
            QMessageBox.warning(self, tr("dlg.export.title"),
                                tr("dlg.export.write_failed", error=e))

    def export_summary(self, fmt: str) -> None:
        if not self._snapshots:
            return
        default = f"history-summary.{fmt}"
        filt = {"csv": "CSV (*.csv)", "json": "JSON (*.json)",
                "xlsx": "XLSX (*.xlsx)"}[fmt]
        path, _ = QFileDialog.getSaveFileName(
            self, tr("dlg.export.summary"), default, filt)
        if not path:
            return
        ts = datetime.now(timezone.utc)
        try:
            if fmt == "json":
                data = json_exporter.export_summary(self._snapshots,
                                                    timestamp_utc=ts)
            elif fmt == "xlsx":
                data = xlsx_exporter.export_summary(self._snapshots,
                                                    timestamp_utc=ts)
            else:
                data = csv_exporter.export_summary(
                    self._snapshots, delimiter=self._delimiter, timestamp_utc=ts)
        except RuntimeError as e:
            QMessageBox.warning(self, tr("dlg.export.title"), str(e))
            return
        self._write(path, data)

    def export_details(self, fmt: str) -> None:
        entries = []
        for r in self._rows:
            blob = r.get("detail_blob")
            if not blob:
                continue
            pings = decode(bytes(blob))
            if pings:
                entries.append((r.get("host_raw") or "",
                                r.get("resolved_ip"), pings))
        if not entries:
            return
        default = f"history-details.{fmt}"
        filt = {"csv": "CSV (*.csv)", "xlsx": "XLSX (*.xlsx)"}[fmt]
        path, _ = QFileDialog.getSaveFileName(
            self, tr("dlg.export.details"), default, filt)
        if not path:
            return
        ts = datetime.now(timezone.utc)
        try:
            if fmt == "xlsx":
                data = detail_exporter.export_xlsx(entries, timestamp_utc=ts)
            else:
                data = detail_exporter.export_csv(
                    entries, delimiter=self._delimiter, timestamp_utc=ts)
        except RuntimeError as e:
            QMessageBox.warning(self, tr("dlg.export.title"), str(e))
            return
        self._write(path, data)