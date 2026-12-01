"""Диалог настроек: параметры проверки, язык, тема."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
    QFormLayout, QHBoxLayout, QLabel, QSpinBox, QVBoxLayout, QWidget,
)

from ..application.config_service import AppConfig
from ..core.limits import (
    COUNT_RANGE, INTERVAL_MS_RANGE, PACKET_SIZE_RANGE, PORT_RANGE,
    TIMEOUT_MS_RANGE, TTL_RANGE, WORKERS_RANGE,
)
from .i18n import available_languages, tr
from .theme import MODES


def _spin(rng: tuple[int, int], suffix: str = "") -> QSpinBox:
    s = QSpinBox()
    s.setRange(*rng)
    if suffix:
        s.setSuffix(suffix)
    return s


class SettingsDialog(QDialog):
    def __init__(self, cfg: AppConfig, parent=None) -> None:
        super().__init__(parent)
        self._build()
        self._load_from(cfg)
        self._sync()

    # ------------------------------------------------------------------
    def _build(self) -> None:
        self.language = QComboBox()
        for lang in available_languages():
            self.language.addItem(tr(f"language.{lang}"), lang)

        self.theme = QComboBox()
        for mode in MODES:
            self.theme.addItem(tr(f"theme.{mode}"), mode)

        self.protocol = QComboBox()
        self.protocol.addItem("ICMP", "icmp")
        self.protocol.addItem("TCP", "tcp")

        self.family = QComboBox()
        self.family.addItem(tr("family.auto"), "auto")
        self.family.addItem("IPv4", "ipv4")
        self.family.addItem("IPv6", "ipv6")

        self.workers = _spin(WORKERS_RANGE)
        self.count = _spin(COUNT_RANGE)
        self.interval = _spin(INTERVAL_MS_RANGE, tr("unit.ms"))
        self.timeout = _spin(TIMEOUT_MS_RANGE, tr("unit.ms"))
        self.size = _spin(PACKET_SIZE_RANGE, tr("unit.bytes"))

        self.ttl_on = QCheckBox(tr("settings.ttl_set"))
        self.ttl = _spin(TTL_RANGE)
        ttl_box = QWidget()
        ttl_l = QHBoxLayout(ttl_box)
        ttl_l.setContentsMargins(0, 0, 0, 0)
        ttl_l.addWidget(self.ttl_on)
        ttl_l.addWidget(self.ttl)
        ttl_l.addStretch(1)

        self.df = QCheckBox(tr("settings.df"))
        self.tcp_port = _spin(PORT_RANGE)
        self.fallback = QCheckBox(tr("settings.fallback"))

        self.high_rtt = QDoubleSpinBox()
        self.high_rtt.setRange(1.0, 60000.0)
        self.high_rtt.setSuffix(tr("unit.ms"))

        self.dns_timeout = QDoubleSpinBox()
        self.dns_timeout.setRange(0.5, 60.0)
        self.dns_timeout.setSuffix(tr("unit.sec"))

        self.dedup = QCheckBox(tr("settings.dedup"))

        self.load_warning = QLabel()
        self.load_warning.setStyleSheet("color: #c87800;")
        self.load_warning.setWordWrap(True)

        form = QFormLayout()
        form.addRow(tr("settings.language"), self.language)
        form.addRow(tr("settings.theme"), self.theme)
        form.addRow(tr("settings.protocol"), self.protocol)
        form.addRow(tr("settings.family"), self.family)
        form.addRow(tr("settings.workers"), self.workers)
        form.addRow(tr("settings.count"), self.count)
        form.addRow(tr("settings.interval"), self.interval)
        form.addRow(tr("settings.timeout"), self.timeout)
        form.addRow(tr("settings.size"), self.size)
        form.addRow(tr("settings.ttl"), ttl_box)
        form.addRow("", self.df)
        form.addRow(tr("settings.tcp_port"), self.tcp_port)
        form.addRow("", self.fallback)
        form.addRow(tr("settings.high_rtt"), self.high_rtt)
        form.addRow(tr("settings.dns_timeout"), self.dns_timeout)
        form.addRow("", self.dedup)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
            | QDialogButtonBox.StandardButton.RestoreDefaults)
        buttons.button(
            QDialogButtonBox.StandardButton.RestoreDefaults
        ).setText(tr("settings.btn.reset"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        buttons.button(
            QDialogButtonBox.StandardButton.RestoreDefaults
        ).clicked.connect(self._reset)

        self._form = form
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.load_warning)
        layout.addWidget(buttons)

        for w in (self.protocol, self.fallback, self.ttl_on):
            sig = w.currentIndexChanged if isinstance(w, QComboBox) else w.toggled
            sig.connect(self._sync)
        self.interval.valueChanged.connect(self._sync)
        self.workers.valueChanged.connect(self._sync)
        self.setWindowTitle(tr("settings.title"))
        self.setMinimumWidth(420)

    # ------------------------------------------------------------------
    def _load_from(self, cfg: AppConfig) -> None:
        self.language.setCurrentIndex(max(0, self.language.findData(cfg.language)))
        self.theme.setCurrentIndex(max(0, self.theme.findData(cfg.theme)))
        self.protocol.setCurrentIndex(
            max(0, self.protocol.findData(cfg.protocol)))
        self.family.setCurrentIndex(max(0, self.family.findData(cfg.ip_family)))
        self.workers.setValue(cfg.max_workers)
        self.count.setValue(cfg.icmp_count)
        self.interval.setValue(cfg.icmp_interval_ms)
        self.timeout.setValue(cfg.icmp_timeout_ms)
        self.size.setValue(cfg.icmp_packet_size)
        self.ttl_on.setChecked(cfg.icmp_ttl is not None)
        self.ttl.setValue(cfg.icmp_ttl or 64)
        self.df.setChecked(cfg.icmp_dont_fragment)
        self.tcp_port.setValue(cfg.tcp_port or 80)
        self.fallback.setChecked(cfg.tcp_fallback)
        self.high_rtt.setValue(cfg.high_rtt_ms)
        self.dns_timeout.setValue(cfg.dns_timeout_s)
        self.dedup.setChecked(cfg.dedup_enabled)

    def _reset(self) -> None:
        self._load_from(AppConfig())
        self._sync()

    # ------------------------------------------------------------------
    def _sync(self, *_args) -> None:
        tcp = self.protocol.currentData() == "tcp"
        self.size.setEnabled(not tcp)
        self.ttl_on.setEnabled(not tcp)
        self.ttl.setEnabled(not tcp and self.ttl_on.isChecked())
        self.df.setEnabled(not tcp)
        self.fallback.setEnabled(not tcp)
        self.tcp_port.setEnabled(tcp or self.fallback.isChecked())

        rate = (self.workers.value() * (1000 // self.interval.value())
                if self.interval.value() < 100 else 0)
        self.load_warning.setText(
            tr("settings.load_warning", rate=rate) if rate > 500 else "")

    def apply_to(self, cfg: AppConfig) -> None:
        tcp = self.protocol.currentData() == "tcp"
        cfg.language = self.language.currentData()
        cfg.theme = self.theme.currentData()
        cfg.protocol = self.protocol.currentData()
        cfg.ip_family = self.family.currentData()
        cfg.max_workers = self.workers.value()
        cfg.icmp_count = self.count.value()
        cfg.icmp_interval_ms = self.interval.value()
        cfg.icmp_timeout_ms = self.timeout.value()
        cfg.icmp_packet_size = self.size.value()
        cfg.icmp_ttl = (self.ttl.value()
                        if self.ttl_on.isChecked() and not tcp else None)
        cfg.icmp_dont_fragment = self.df.isChecked() and not tcp
        cfg.tcp_port = self.tcp_port.value()
        cfg.tcp_fallback = self.fallback.isChecked() and not tcp
        cfg.high_rtt_ms = self.high_rtt.value()
        cfg.dns_timeout_s = self.dns_timeout.value()
        cfg.dedup_enabled = self.dedup.isChecked()