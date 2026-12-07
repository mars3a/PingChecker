"""
Загрузка и сохранение настроек из JSON.

Невалидные поля заменяются значениями по умолчанию с предупреждением.
Файл не создаётся при первом запуске: используются умолчания, файл
создаётся только при явном сохранении.
"""

from __future__ import annotations

import json
import logging
import math
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Optional

from ..core.enums import IPFamily, ProbeProtocol
from ..core.limits import (
    COUNT_RANGE, DEFAULT_WORKERS, INTERVAL_MS_RANGE, PACKET_SIZE_RANGE,
    PORT_RANGE, TIMEOUT_MS_RANGE, TTL_RANGE, WORKERS_RANGE,
)
from ..core.models import ProbeParams
from ..core.validation import build_params

_log = logging.getLogger(__name__)


@dataclass
class AppConfig:
    language: str = "ru"
    theme: str = "system"
    max_workers: int = DEFAULT_WORKERS
    high_rtt_ms: float = 200.0
    dedup_enabled: bool = True
    max_history_runs: int = 50
    max_db_size_mb: int = 1024
    default_export_format: str = "csv"
    csv_delimiter: str = ","
    protocol: str = "icmp"            # icmp | tcp
    icmp_count: int = 4
    icmp_interval_ms: int = 1000
    icmp_timeout_ms: int = 1000
    icmp_packet_size: int = 32
    icmp_ttl: Optional[int] = None
    icmp_dont_fragment: bool = False
    tcp_port: Optional[int] = None
    tcp_fallback: bool = False
    ip_family: str = "auto"
    dns_timeout_s: float = 5.0

    def to_probe_params(self) -> ProbeParams:
        proto = ProbeProtocol.TCP if self.protocol == "tcp" else ProbeProtocol.ICMP
        kw: dict = dict(
            protocol=proto,
            count=self.icmp_count,
            interval_ms=self.icmp_interval_ms,
            timeout_ms=self.icmp_timeout_ms,
            max_workers=self.max_workers,
            ip_family=IPFamily(self.ip_family),
        )
        if proto is ProbeProtocol.TCP:
            if self.tcp_port is not None:
                kw["tcp_port"] = self.tcp_port
        else:
            kw.update(packet_size=self.icmp_packet_size,
                      dont_fragment=self.icmp_dont_fragment,
                      tcp_fallback=self.tcp_fallback)
            if self.icmp_ttl is not None:
                kw["ttl"] = self.icmp_ttl
            if self.tcp_port is not None:
                kw["tcp_port"] = self.tcp_port
        params, issues = build_params(**kw)
        if params is None:
            _log.warning("config probe params invalid (%s), using defaults", issues)
            return ProbeParams()
        return params


class ConfigService:
    def __init__(self, config_path: Path) -> None:
        self._path = config_path
        self._config = AppConfig()
        if config_path.exists():
            self._load()

    @property
    def config(self) -> AppConfig:
        return self._config

    # ------------------------------------------------------------------
    def _load(self) -> None:
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except Exception as e:
            _log.warning("cannot read config %s: %s", self._path, e)
            return
        if not isinstance(raw, dict):
            return
        cfg = AppConfig()
        for key, value in raw.items():
            if not hasattr(cfg, key):
                continue
            try:
                expected = type(getattr(cfg, key))
                if value is None:
                    setattr(cfg, key, None)
                elif expected is bool:
                    setattr(cfg, key, bool(value))
                elif expected is int:
                    setattr(cfg, key, int(value))
                elif expected is float:
                    setattr(cfg, key, float(value))
                else:
                    setattr(cfg, key, value)
            except Exception as e:
                _log.warning("config field %s invalid: %s, using default", key, e)
        self._config = self._validate(cfg)

    @staticmethod
    def _validate(cfg: AppConfig) -> AppConfig:
        """Заменяет вышедшие за диапазон значения умолчаниями."""
        d = AppConfig()

        def clamp_int(attr, lo, hi):
            v = getattr(cfg, attr)
            if v is None or isinstance(v, bool) or not isinstance(v, int) \
                    or not lo <= v <= hi:
                _log.warning("config %s=%r out of range, reset to default",
                             attr, v)
                setattr(cfg, attr, getattr(d, attr))

        def clamp_optional(attr, lo, hi):
            v = getattr(cfg, attr)
            if v is None:
                return
            if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
                _log.warning("config %s=%r out of range, reset", attr, v)
                setattr(cfg, attr, None)

        clamp_int("max_workers", *WORKERS_RANGE)
        clamp_int("icmp_count", *COUNT_RANGE)
        clamp_int("icmp_interval_ms", *INTERVAL_MS_RANGE)
        clamp_int("icmp_timeout_ms", *TIMEOUT_MS_RANGE)
        clamp_int("icmp_packet_size", *PACKET_SIZE_RANGE)
        clamp_int("max_history_runs", 1, 500)
        clamp_int("max_db_size_mb", 100, 102400)
        clamp_optional("icmp_ttl", *TTL_RANGE)
        clamp_optional("tcp_port", *PORT_RANGE)

        if cfg.csv_delimiter not in (",", ";"):
            cfg.csv_delimiter = ","
        if cfg.ip_family not in ("auto", "ipv4", "ipv6"):
            cfg.ip_family = "auto"
        if cfg.protocol not in ("icmp", "tcp"):
            cfg.protocol = "icmp"
        if cfg.language not in ("ru", "en"):
            cfg.language = "ru"
        if cfg.theme not in ("light", "dark", "system"):
            cfg.theme = "system"
        if (isinstance(cfg.dns_timeout_s, bool)
                or not isinstance(cfg.dns_timeout_s, (int, float))
                or not math.isfinite(cfg.dns_timeout_s)
                or cfg.dns_timeout_s <= 0):
            cfg.dns_timeout_s = 5.0
        if not isinstance(cfg.high_rtt_ms, (int, float)) or cfg.high_rtt_ms <= 0:
            cfg.high_rtt_ms = 200.0
        return cfg

    # ------------------------------------------------------------------
    def save(self) -> bool:
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            self._path.write_text(
                json.dumps(asdict(self._config), indent=2, ensure_ascii=False),
                encoding="utf-8")
            return True
        except Exception as e:
            _log.error("cannot save config: %s", e)
            return False