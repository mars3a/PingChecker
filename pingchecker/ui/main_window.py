"""
Главное окно PingChecker.

Поток данных: рабочие потоки планировщика GUI не трогают. Таймер в
GUI-потоке читает run.snapshots() и обновляет модель.
Смена языка и темы применяется без перезапуска.
"""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QComboBox, QFileDialog, QHBoxLayout,
    QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox, QPlainTextEdit,
    QProgressBar, QPushButton, QSplitter, QTableView, QVBoxLayout, QWidget,
)

from ..application.config_service import AppConfig, ConfigService
from ..application.dns_resolver import DnsResolver
from ..application.importer import ImportFileError, import_file, parse_text
from ..application.ping_sink import PingSink
from ..application.scheduler import Run, Scheduler
from ..backends.base import ProbeBackend
from ..backends.tcp import TcpBackend
from ..backends.windows_icmp import WindowsIcmpBackend
from ..core.enums import ErrorKind, ProbeProtocol, ProbeStatus
from ..core.errors import BackendUnavailableError
from ..core.models import HostSnapshot, ProbeParams, RunConfig
from ..exporters import csv_exporter, detail_exporter, json_exporter, xlsx_exporter
from ..storage.database import Database, default_data_dir
from ..storage.detail_codec import decode
from ..storage.repositories import (
    RunRecord, RunRepository, StoredRunConfigError,
)
from . import theme
from .delegates import SparklineDelegate
from .history_dialog import HistoryDialog
from .i18n import signals as i18n_signals, set_language, tr
from .proxy import ResultsFilterProxy
from .results_model import (
    COL_AVG, COL_GRAPH, COL_HOST, COL_JITTER, COL_LAST, COL_LOSS, COL_MAX,
    COL_MIN, COL_RECEIVED, COL_RESOLVED, COL_SENT, COL_STATUS, ResultsModel,
)
from .settings_dialog import SettingsDialog

_TICK_MS = 150
_MARGIN = 8


def _app_icon_path() -> Path:
    bundle_root = getattr(sys, "_MEIPASS", None)
    app_root = (Path(bundle_root) if bundle_root
                else Path(__file__).resolve().parents[2])
    return app_root / "assets" / "pingchecker.svg"


_COLUMN_WIDTHS = {
    COL_HOST: 200, COL_RESOLVED: 130, COL_STATUS: 115, COL_SENT: 55,
    COL_RECEIVED: 75, COL_LOSS: 65, COL_MIN: 60, COL_AVG: 60, COL_MAX: 60,
    COL_JITTER: 60, COL_LAST: 75, COL_GRAPH: 170,
}

_FILTERS: tuple[tuple[str, Optional[frozenset]], ...] = (
    ("filter.all", None),
    ("filter.problem", frozenset({ProbeStatus.PARTIAL,
                                  ProbeStatus.UNAVAILABLE,
                                  ProbeStatus.DNS_ERROR,
                                  ProbeStatus.NETWORK_ERROR,
                                  ProbeStatus.CANCELLED,
                                  ProbeStatus.INVALID})),
    ("filter.ok", frozenset({ProbeStatus.OK})),
    ("filter.partial", frozenset({ProbeStatus.PARTIAL})),
    ("filter.unavailable", frozenset({ProbeStatus.UNAVAILABLE})),
    ("filter.dns_error", frozenset({ProbeStatus.DNS_ERROR})),
    ("filter.network_error", frozenset({ProbeStatus.NETWORK_ERROR})),
    ("filter.cancelled", frozenset({ProbeStatus.CANCELLED})),
    ("filter.invalid", frozenset({ProbeStatus.INVALID})),
)

BackendFactory = Callable[[ProbeParams],
                          tuple[ProbeBackend, Optional[ProbeBackend]]]


def default_backend_factory(params: ProbeParams):
    if params.protocol is ProbeProtocol.TCP:
        return TcpBackend(), None
    if sys.platform != "win32":
        raise BackendUnavailableError(
            ErrorKind.INTERNAL, "ICMP-backend для этой ОС ещё не реализован")
    return WindowsIcmpBackend(), (TcpBackend() if params.tcp_fallback else None)


class MainWindow(QMainWindow):
    def __init__(self, data_dir: Optional[Path] = None,
                 backend_factory: Optional[BackendFactory] = None) -> None:
        super().__init__()
        self.setWindowIcon(QIcon(str(_app_icon_path())))
        self._backend_factory = backend_factory or default_backend_factory
        self._data_dir = data_dir or default_data_dir()
        self._cfg_service = ConfigService(self._data_dir / "config.json")

        cfg = self._cfg_service.config
        set_language(cfg.language)
        theme.apply_theme(QApplication.instance(), cfg.theme)

        self._db = Database(self._data_dir / "history.db")
        self._repo: Optional[RunRepository] = None
        if not self._db.unavailable:
            self._repo = RunRepository(
                self._db, max_runs=cfg.max_history_runs,
                max_db_mb=float(cfg.max_db_size_mb))
            self._repo.recover_interrupted()

        self._run: Optional[Run] = None
        self._sink: Optional[PingSink] = None
        self._record: Optional[RunRecord] = None
        self._pending_rechecks: set[int] = set()
        self._finalized = True
        self._stopping = False
        self._export_actions: dict[str, object] = {}

        self._build_ui()
        self._model.set_threshold(cfg.high_rtt_ms)
        self._retranslate()
        self._status.setText(
            tr("status.ready") if self._repo is not None
            else tr("status.history_unavailable"))

        i18n_signals.language_changed.connect(self._on_language_changed)

        self._timer = QTimer(self)
        self._timer.setInterval(_TICK_MS)
        self._timer.timeout.connect(self._tick)
        self._timer.start()
        self._update_buttons()

    # ------------------------------------------------------------ свойства
    @property
    def config(self) -> AppConfig:
        return self._cfg_service.config

    @property
    def model(self) -> ResultsModel:
        return self._model

    @property
    def proxy(self) -> ResultsFilterProxy:
        return self._proxy

    @property
    def is_idle(self) -> bool:
        return self._run is None or self._run.is_finished

    @property
    def is_finalized(self) -> bool:
        return self._finalized

    def set_address_text(self, text: str) -> None:
        self._editor.setPlainText(text)

    # ------------------------------------------------------------ интерфейс
    def _build_ui(self) -> None:
        self._editor = QPlainTextEdit()

        self._btn_import = QPushButton()
        self._btn_paste = QPushButton()
        self._btn_clear = QPushButton()
        self._btn_history = QPushButton()
        self._btn_settings = QPushButton()
        self._btn_export = QPushButton()
        self._btn_start = QPushButton()
        self._btn_stop = QPushButton()

        self._btn_import.clicked.connect(self.import_dialog)
        self._btn_paste.clicked.connect(self.paste_clipboard)
        self._btn_clear.clicked.connect(self.clear_all)
        self._btn_history.clicked.connect(self.open_history)
        self._btn_settings.clicked.connect(self.open_settings)
        self._btn_start.clicked.connect(self.start_run)
        self._btn_stop.clicked.connect(self.stop_run)

        export_menu = QMenu(self)
        self._export_actions = {
            "summary_csv": export_menu.addAction(
                "", lambda: self.export_summary("csv")),
            "summary_json": export_menu.addAction(
                "", lambda: self.export_summary("json")),
            "summary_xlsx": export_menu.addAction(
                "", lambda: self.export_summary("xlsx")),
        }
        export_menu.addSeparator()
        self._export_actions["details_csv"] = export_menu.addAction(
            "", lambda: self.export_details("csv"))
        self._export_actions["details_xlsx"] = export_menu.addAction(
            "", lambda: self.export_details("xlsx"))
        self._btn_export.setMenu(export_menu)

        buttons = QHBoxLayout()
        buttons.setSpacing(6)
        for b in (self._btn_import, self._btn_paste, self._btn_clear):
            buttons.addWidget(b)
        buttons.addStretch(1)
        for b in (self._btn_history, self._btn_settings, self._btn_export,
                  self._btn_start, self._btn_stop):
            buttons.addWidget(b)

        top = QWidget()
        top_l = QVBoxLayout(top)
        top_l.setContentsMargins(_MARGIN, _MARGIN, _MARGIN, _MARGIN // 2)
        top_l.setSpacing(6)
        top_l.addWidget(self._editor)
        top_l.addLayout(buttons)

        self._model = ResultsModel(self)
        self._proxy = ResultsFilterProxy(self)
        self._proxy.setSourceModel(self._model)

        self._filter_label = QLabel()
        self._search_label = QLabel()
        self._filter = QComboBox()
        for key, _statuses in _FILTERS:
            self._filter.addItem(tr(key))
        self._filter.currentIndexChanged.connect(self._apply_filter)

        self._search = QLineEdit()
        self._search.setClearButtonEnabled(True)
        self._search.textChanged.connect(self._proxy.set_search)

        self._count = QLabel()
        filter_row = QHBoxLayout()
        filter_row.setSpacing(6)
        filter_row.addWidget(self._filter_label)
        filter_row.addWidget(self._filter)
        filter_row.addSpacing(12)
        filter_row.addWidget(self._search_label)
        filter_row.addWidget(self._search, 1)
        filter_row.addWidget(self._count)

        self._table = QTableView()
        self._table.setModel(self._proxy)
        self._table.setItemDelegateForColumn(COL_GRAPH,
                                             SparklineDelegate(self._table))
        self._table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(
            QAbstractItemView.SelectionMode.ExtendedSelection)
        self._table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setAlternatingRowColors(True)
        self._table.verticalHeader().setDefaultSectionSize(24)
        self._table.setSortingEnabled(True)
        self._table.sortByColumn(-1, Qt.SortOrder.AscendingOrder)
        for col, w in _COLUMN_WIDTHS.items():
            self._table.setColumnWidth(col, w)
        self._table.setContextMenuPolicy(
            Qt.ContextMenuPolicy.CustomContextMenu)
        self._table.customContextMenuRequested.connect(self._on_context_menu)

        bottom = QWidget()
        bottom_l = QVBoxLayout(bottom)
        bottom_l.setContentsMargins(_MARGIN, _MARGIN // 2, _MARGIN, _MARGIN)
        bottom_l.setSpacing(6)
        bottom_l.addLayout(filter_row)
        bottom_l.addWidget(self._table)

        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.setHandleWidth(6)
        splitter.addWidget(top)
        splitter.addWidget(bottom)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 3)
        self.setCentralWidget(splitter)

        self._status = QLabel()
        self._progress = QProgressBar()
        self._progress.setMaximumWidth(220)
        self._progress.setTextVisible(True)
        self.statusBar().addWidget(self._status, 1)
        self.statusBar().addPermanentWidget(self._progress)
        self.statusBar().setContentsMargins(_MARGIN, 0, _MARGIN, 0)

    # ------------------------------------------------------------ язык
    def _retranslate(self) -> None:
        self.setWindowTitle(tr("app.title"))
        self._editor.setPlaceholderText(tr("editor.placeholder"))
        self._btn_import.setText(tr("btn.import"))
        self._btn_paste.setText(tr("btn.paste"))
        self._btn_clear.setText(tr("btn.clear"))
        self._btn_history.setText(tr("btn.history"))
        self._btn_settings.setText(tr("btn.settings"))
        self._btn_export.setText(tr("btn.export"))
        self._btn_start.setText(tr("btn.start"))
        self._btn_stop.setText(tr("btn.stop"))

        for key, action in self._export_actions.items():
            action.setText(tr(f"export.{key}"))

        self._filter_label.setText(tr("filter.label"))
        self._search_label.setText(tr("search.label"))
        self._search.setPlaceholderText(tr("search.placeholder"))

        current = self._filter.currentIndex()
        self._filter.blockSignals(True)
        self._filter.clear()
        for key, _statuses in _FILTERS:
            self._filter.addItem(tr(key))
        self._filter.setCurrentIndex(max(current, 0))
        self._filter.blockSignals(False)

        self._update_counter()

    def _on_language_changed(self, _lang: str) -> None:
        self._retranslate()

    # ------------------------------------------------------------ утилиты
    def _warn(self, title: str, text: str) -> None:
        QMessageBox.warning(self, title, text)

    def _confirm(self, title: str, text: str) -> bool:
        return (QMessageBox.question(self, title, text)
                == QMessageBox.StandardButton.Yes)

    def _append_text(self, text: str) -> None:
        if not text:
            return
        if self._editor.toPlainText().strip():
            self._editor.appendPlainText(text)
        else:
            self._editor.setPlainText(text)

    def _apply_filter(self, _index: int = 0) -> None:
        self._proxy.set_statuses(_FILTERS[self._filter.currentIndex()][1])
        self._update_counter()

    def _update_counter(self) -> None:
        total = self._model.rowCount()
        shown = self._proxy.rowCount()
        self._count.setText(
            tr("count.of", shown=shown, total=total) if shown != total
            else str(total))

    # ------------------------------------------------------------ ввод
    def import_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, tr("btn.import"), "", "TXT/CSV (*.txt *.csv);;*.* (*)")
        if not path:
            return
        try:
            res = import_file(path, dedup=self.config.dedup_enabled)
        except ImportFileError as e:
            self._warn(tr("dlg.import.title"), str(e))
            return
        self._append_text("\n".join(h.raw for h in res.hosts))
        self._status.setText(tr("status.imported", count=len(res.hosts),
                                dup=res.duplicates, invalid=res.invalid,
                                enc=res.encoding))

    def paste_clipboard(self) -> None:
        self._append_text(QApplication.clipboard().text())

    def clear_all(self) -> None:
        if not self.is_idle:
            return
        self._finalize_run()
        self._run = None
        self._sink = None
        self._editor.clear()
        self._model.set_snapshots([])
        self._progress.setValue(0)
        self._status.setText(tr("status.ready"))
        self._update_counter()
        self._update_buttons()

    def open_history(self) -> None:
        if self._repo is None:
            self._warn(tr("dlg.history.title"), tr("dlg.history.unavailable"))
            return
        dlg = HistoryDialog(self._repo, self,
                            high_rtt_ms=self.config.high_rtt_ms,
                            csv_delimiter=self.config.csv_delimiter,
                            on_repeat=self.repeat_history_run)
        dlg.exec()

    def open_settings(self) -> None:
        dlg = SettingsDialog(self.config, self)
        if not dlg.exec():
            return
        dlg.apply_to(self.config)
        if not self._cfg_service.save():
            self._warn(tr("settings.title"), tr("dlg.settings.save_failed"))
        set_language(self.config.language)
        theme.apply_theme(QApplication.instance(), self.config.theme)
        self._model.set_threshold(self.config.high_rtt_ms)

    # ------------------------------------------------------------ запуск
    def start_run(self) -> bool:
        if not self.is_idle:
            return False
        cfg = self.config
        imp = parse_text(self._editor.toPlainText(), dedup=cfg.dedup_enabled)
        if not imp.hosts:
            self._warn(tr("dlg.no_addresses.title"), tr("dlg.no_addresses.body"))
            return False
        if imp.warn_large and not self._confirm(
                tr("dlg.large.title"),
                tr("dlg.large.body", count=len(imp.hosts))):
            return False

        return self._start_config(
            RunConfig(imp.hosts, cfg.to_probe_params()),
            cfg.dns_timeout_s, duplicates=imp.duplicates, invalid=imp.invalid)

    def repeat_history_run(self, run_id: int) -> bool:
        if not self.is_idle:
            self._warn(tr("history.title"), tr("history.repeat.busy"))
            return False
        if self._repo is None:
            self._warn(tr("dlg.history.title"), tr("dlg.history.unavailable"))
            return False
        try:
            config, dns_timeout_s = self._repo.get_run_config(run_id)
        except StoredRunConfigError as e:
            self._warn(tr("history.title"),
                       tr("history.repeat.invalid_config", error=e))
            return False
        return self._start_config(config, dns_timeout_s)

    def _start_config(self, config: RunConfig, dns_timeout_s: float,
                      *, duplicates: int = 0, invalid: Optional[int] = None) -> bool:
        if not self.is_idle:
            return False
        params = config.params
        invalid_count = (sum(not host.is_valid for host in config.hosts)
                         if invalid is None else invalid)
        try:
            backend, fallback = self._backend_factory(params)
        except Exception as e:  # noqa: BLE001
            self._warn(tr("dlg.backend.title"), str(e))
            return False

        self._finalize_run()
        sink = PingSink() if self._repo else None
        scheduler = Scheduler(backend, DnsResolver(timeout_s=dns_timeout_s),
                              fallback_backend=fallback)
        try:
            run = scheduler.start(config, sink=sink)
        except BackendUnavailableError as e:
            self._warn(tr("dlg.backend.title"), str(e))
            return False

        self._run, self._sink = run, sink
        self._pending_rechecks.clear()
        self._finalized, self._stopping = False, False
        self._record = (self._repo.create_run(params, dns_timeout_s)
                        if self._repo else None)
        if self._record is not None:
            self._record.start_heartbeat()

        self._model.set_snapshots(run.snapshots())
        self._update_counter()
        note = tr("status.tcp_note") if run.used_fallback else ""
        self._status.setText(tr("status.started", count=len(config.hosts),
                                dup=duplicates, invalid=invalid_count,
                                note=note))
        self._update_buttons()
        return True

    def stop_run(self) -> None:
        run = self._run
        if run is None or run.is_finished:
            return
        self._stopping = True
        run.stop()
        self._update_buttons()

    # ------------------------------------------------------------ таймер
    def _tick(self) -> None:
        run = self._run
        if run is None:
            return
        finished = run.is_finished
        self._model.set_snapshots(run.snapshots())
        self._update_counter()
        done, total = run.progress()
        self._progress.setMaximum(max(total, 1))
        self._progress.setValue(done)

        if finished:
            self._stopping = False
            if not self._finalized:
                self._finalize_run(run.snapshots())
            self._save_rechecked_results(run.snapshots())
            self._status.setText(tr("status.done", done=done, total=total))
        else:
            suffix = tr("status.stopping") if self._stopping else ""
            self._status.setText(tr("status.running", done=done, total=total,
                                    suffix=suffix))
        self._update_buttons()

    def _finalize_run(self, snaps=None) -> None:
        """Сохраняет итог в историю. Идемпотентна. Вызывать из GUI-потока."""
        if self._run is None or self._finalized:
            return
        self._finalized = True
        rec = self._record
        if rec is None:
            return
        rec.stop_heartbeat()
        rec.save_results(snaps if snaps is not None else self._run.snapshots(),
                         blobs=self._sink.blobs() if self._sink else None)
        if self._repo is not None:
            self._repo.enforce_limits()

    def _save_rechecked_results(self, snapshots: list[HostSnapshot]) -> None:
        if not self._pending_rechecks:
            return
        rec = self._record
        if rec is None:
            self._pending_rechecks.clear()
            return
        failed = []
        for index in sorted(self._pending_rechecks):
            blob = self._sink.blob(index) if self._sink else None
            if not rec.update_host_result(index, snapshots[index], blob):
                failed.append(index)
        self._pending_rechecks.clear()
        if failed:
            self._warn(tr("history.title"),
                       tr("history.recheck_save_failed", count=len(failed)))

    def _update_buttons(self) -> None:
        active = not self.is_idle
        self._btn_start.setEnabled(not active)
        self._btn_stop.setEnabled(active and not self._stopping)
        self._btn_clear.setEnabled(not active)
        self._btn_settings.setEnabled(not active)
        self._btn_export.setEnabled(self._run is not None)

    # ------------------------------------------------------------ меню строки
    def _selected_source_rows(self) -> list[int]:
        sel = self._table.selectionModel()
        if sel is None:
            return []
        proxy_rows = sorted({i.row() for i in sel.selectedRows()})
        return self._proxy.source_rows(proxy_rows)

    def _on_context_menu(self, pos) -> None:
        rows = self._selected_source_rows()
        if not rows:
            return
        menu = QMenu(self)
        act_re = menu.addAction(tr("row.recheck"))
        act_re.setEnabled(self._run is not None)
        menu.addSeparator()
        act_copy = menu.addAction(tr("row.copy"))
        act_copy_h = menu.addAction(tr("row.copy_headers"))
        chosen = menu.exec(self._table.viewport().mapToGlobal(pos))
        if chosen is act_re:
            self.recheck_rows(rows)
        elif chosen is act_copy:
            self.copy_rows(rows)
        elif chosen is act_copy_h:
            self.copy_rows(rows, with_header=True)

    def recheck_rows(self, rows: list[int]) -> int:
        run = self._run
        if run is None:
            return 0
        started_rows = [r for r in rows if run.recheck(r)]
        started = len(started_rows)
        if self._finalized:
            self._pending_rechecks.update(started_rows)
        self._status.setText(tr("status.recheck", started=started,
                                total=len(rows)))
        self._update_buttons()
        return started

    def copy_rows(self, rows: list[int], with_header: bool = False) -> None:
        lines: list[str] = []
        if with_header:
            headers = [self._model.headerData(c, Qt.Orientation.Horizontal)
                       for c in range(self._model.columnCount())]
            lines.append("\t".join(str(h) for h in headers))
        for r in rows:
            cells = (self._model.index(r, c).data() or ""
                     for c in range(self._model.columnCount()))
            lines.append("\t".join(str(c) for c in cells))
        QApplication.clipboard().setText("\n".join(lines))

    # ------------------------------------------------------------ экспорт
    def _write_file(self, path: str, data: bytes) -> None:
        try:
            Path(path).write_bytes(data)
        except OSError as e:
            self._warn(tr("dlg.export.title"),
                       tr("dlg.export.write_failed", error=e))
            return
        self._status.setText(tr("status.exported", path=path))

    def export_summary(self, fmt: str) -> None:
        run = self._run
        if run is None:
            return
        default = {"csv": "pingchecker.csv", "json": "pingchecker.json",
                   "xlsx": "pingchecker.xlsx"}[fmt]
        filt = {"csv": "CSV (*.csv)", "json": "JSON (*.json)",
                "xlsx": "XLSX (*.xlsx)"}[fmt]
        path, _ = QFileDialog.getSaveFileName(
            self, tr("dlg.export.summary"), default, filt)
        if not path:
            return
        snaps = run.snapshots()
        ts = datetime.now(timezone.utc)
        try:
            if fmt == "json":
                data = json_exporter.export_summary(snaps, timestamp_utc=ts)
            elif fmt == "xlsx":
                data = xlsx_exporter.export_summary(
                    snaps, timestamp_utc=ts,
                    high_rtt_ms=self.config.high_rtt_ms)
            else:
                data = csv_exporter.export_summary(
                    snaps, delimiter=self.config.csv_delimiter,
                    timestamp_utc=ts)
        except RuntimeError as e:
            self._warn(tr("dlg.export.title"), str(e))
            return
        self._write_file(path, data)

    def export_details(self, fmt: str) -> None:
        run = self._run
        if run is None or self._sink is None:
            self._warn(tr("dlg.export.title"), tr("dlg.export.no_details"))
            return
        default = f"pingchecker-details.{fmt}"
        filt = {"csv": "CSV (*.csv)", "xlsx": "XLSX (*.xlsx)"}[fmt]
        path, _ = QFileDialog.getSaveFileName(
            self, tr("dlg.export.details"), default, filt)
        if not path:
            return
        entries = []
        for i, s in enumerate(run.snapshots()):
            blob = self._sink.blob(i)
            pings = decode(bytes(blob)) if blob else []
            if pings:
                entries.append((s.host.raw,
                                s.resolved.ip if s.resolved else None, pings))
        if not entries:
            self._warn(tr("dlg.export.title"), tr("dlg.export.no_packets"))
            return
        ts = datetime.now(timezone.utc)
        try:
            if fmt == "xlsx":
                data = detail_exporter.export_xlsx(entries, timestamp_utc=ts)
            else:
                data = detail_exporter.export_csv(
                    entries, delimiter=self.config.csv_delimiter,
                    timestamp_utc=ts)
        except RuntimeError as e:
            self._warn(tr("dlg.export.title"), str(e))
            return
        self._write_file(path, data)

    # ------------------------------------------------------------ закрытие
    def closeEvent(self, event) -> None:  # noqa: N802 (Qt API)
        run = self._run
        if run is not None and not run.is_finished:
            run.stop()
            run.wait(2.0)
            if (not run.is_finished and not self._finalized
                    and self._record is not None):
                rec, self._record = self._record, None
                rec.stop_heartbeat()
                rec.mark_interrupted()
                self._finalized = True
        self._timer.stop()
        self._finalize_run()
        try:
            i18n_signals.language_changed.disconnect(self._on_language_changed)
        except (RuntimeError, TypeError):
            pass
        self._db.close()
        event.accept()


def run_gui(data_dir: Optional[Path] = None) -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("PingChecker")
    app.setWindowIcon(QIcon(str(_app_icon_path())))
    win = MainWindow(data_dir=data_dir)
    win.resize(1150, 760)
    win.show()
    return app.exec()