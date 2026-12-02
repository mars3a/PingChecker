"""
CLI PingChecker.

Использует ту же бизнес-логику, что и GUI: importer, scheduler, exporters,
storage.

Коды завершения:
  0   успех
  1   есть недоступные узлы (только с --fail-on-unreachable)
  2   ошибка аргументов или входного файла
  3   backend недоступен (нет прав)
  130 прервано Ctrl+C
"""

from __future__ import annotations

import argparse
import signal
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from ..application.config_service import ConfigService
from ..application.dns_resolver import DnsResolver
from ..application.importer import ImportFileError, import_file, parse_text
from ..application.ping_sink import PingSink
from ..application.scheduler import Run, Scheduler
from ..backends.tcp import TcpBackend
from ..backends.windows_icmp import WindowsIcmpBackend
from ..core.enums import IPFamily, ProbeProtocol, ProbeStatus
from ..core.errors import BackendUnavailableError, ValidationError
from ..core.models import ProbeParams, RunConfig
from ..core.validation import build_params
from ..exporters import (
    csv_exporter, detail_exporter, json_exporter, xlsx_exporter,
)
from ..storage.database import Database, default_data_dir
from ..storage.detail_codec import decode
from ..storage.repositories import RunRecord, RunRepository

# Статусы, считающиеся «недоступными» для --fail-on-unreachable
_FAIL_STATUSES = frozenset({
    ProbeStatus.UNAVAILABLE,
    ProbeStatus.DNS_ERROR,
    ProbeStatus.NETWORK_ERROR,
})

_REFRESH_S = 0.2    # интервал обновления живой строки прогресса


# ---------------------------------------------------------------------------
# Цвет и вывод
# ---------------------------------------------------------------------------

def _enable_color() -> bool:
    """True, если stdout: терминал с поддержкой ANSI."""
    if not sys.stdout.isatty():
        return False
    if sys.platform != "win32":
        return True
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        h = k32.GetStdHandle(-11)                 # STD_OUTPUT_HANDLE
        mode = ctypes.c_uint32()
        if not k32.GetConsoleMode(h, ctypes.byref(mode)):
            return False
        # ENABLE_VIRTUAL_TERMINAL_PROCESSING
        return bool(k32.SetConsoleMode(h, mode.value | 0x0004))
    except Exception:
        return False


_STATUS_COLOR = {
    ProbeStatus.OK:            "\033[32m",
    ProbeStatus.PARTIAL:       "\033[33m",
    ProbeStatus.UNAVAILABLE:   "\033[31m",
    ProbeStatus.CANCELLED:     "\033[33m",
    ProbeStatus.DNS_ERROR:     "\033[31m",
    ProbeStatus.NETWORK_ERROR: "\033[31m",
    ProbeStatus.INVALID:       "\033[90m",
}
_RESET = "\033[0m"
_BOLD = "\033[1m"


def _colorize(status: ProbeStatus, text: str, color: bool) -> str:
    if not color:
        return text
    c = _STATUS_COLOR.get(status, "")
    return f"{c}{text}{_RESET}" if c else text


def _fmt_rtt(v) -> str:
    return f"{v:.1f}" if v is not None else "—"


def _fmt_pct(v) -> str:
    return f"{v:.1f}%" if v is not None else "—"


# ---------------------------------------------------------------------------
# Аргументы
# ---------------------------------------------------------------------------

def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="pingchecker",
        description="Пакетная проверка доступности узлов по ICMP или TCP.",
        formatter_class=argparse.RawTextHelpFormatter,
    )

    io_g = p.add_argument_group("Ввод / вывод")
    io_g.add_argument("--input", "-i", metavar="FILE",
                      help="Файл со списком адресов (TXT или CSV).")
    io_g.add_argument("addresses", nargs="*", metavar="ADDRESS",
                      help="Адреса прямо в командной строке.")
    io_g.add_argument("--output", "-o", metavar="FILE",
                      help="Файл результатов (расширение определяет формат).")
    io_g.add_argument("--format", choices=["csv", "json", "xlsx"], default="csv",
                      metavar="csv|json|xlsx",
                      help="Формат вывода (по умолчанию: csv).")
    io_g.add_argument("--details", action="store_true",
                      help="Экспортировать отдельные запросы (CSV или XLSX).")
    io_g.add_argument("--csv-delimiter", choices=[",", ";"], default=",",
                      metavar=",|;", help="Разделитель CSV (по умолчанию: ,).")
    io_g.add_argument("--no-dedup", action="store_true",
                      help="Не удалять дубликаты.")

    probe_g = p.add_argument_group("Параметры проверки")
    probe_g.add_argument("--probe", choices=["icmp", "tcp"], default="icmp",
                         metavar="icmp|tcp", help="Протокол (по умолчанию: icmp).")
    probe_g.add_argument("--count", "-c", type=int, default=4,
                         metavar="N", help="Количество запросов (1–1000, по умолчанию 4).")
    probe_g.add_argument("--interval", type=int, default=1000,
                         metavar="MS", help="Интервал между запросами, мс (10–60000).")
    probe_g.add_argument("--timeout", type=int, default=1000,
                         metavar="MS", help="Таймаут одного запроса, мс (10–60000).")
    probe_g.add_argument("--workers", type=int, default=10,
                         metavar="N", help="Одновременных адресов (1–20, по умолчанию 10).")
    probe_g.add_argument("--size", type=int, default=32,
                         metavar="B", help="Размер ICMP-пакета, байт (0–65500).")
    probe_g.add_argument("--ttl", type=int, default=None,
                         metavar="N", help="TTL (1–255; не задан по умолчанию).")
    probe_g.add_argument("--dont-fragment", action="store_true",
                         help="Флаг Don't Fragment (только ICMP).")
    probe_g.add_argument("--tcp-port", type=int, default=None,
                         metavar="PORT", help="TCP-порт (обязателен при --probe tcp).")
    probe_g.add_argument("--tcp-fallback", action="store_true",
                         help="Fallback на TCP при отсутствии прав на ICMP.")
    probe_g.add_argument("-4", dest="ip_family", action="store_const",
                         const=IPFamily.IPV4, help="Только IPv4.")
    probe_g.add_argument("-6", dest="ip_family", action="store_const",
                         const=IPFamily.IPV6, help="Только IPv6.")

    hist_g = p.add_argument_group("История и данные")
    hist_g.add_argument("--no-history", action="store_true",
                        help="Не записывать запуск в историю.")
    hist_g.add_argument("--portable", action="store_true",
                        help="Хранить данные рядом с программой.")
    hist_g.add_argument("--data-dir", metavar="DIR",
                        help="Каталог данных (приоритетнее --portable).")

    p.add_argument("--fail-on-unreachable", action="store_true",
                   help="Код завершения 1, если есть недоступные узлы.")
    return p


def _parse_params(args: argparse.Namespace) -> ProbeParams:
    proto = ProbeProtocol.TCP if args.probe == "tcp" else ProbeProtocol.ICMP
    family = getattr(args, "ip_family", None) or IPFamily.AUTO
    kw: dict = dict(
        protocol=proto,
        count=args.count,
        interval_ms=args.interval,
        timeout_ms=args.timeout,
        max_workers=args.workers,
        ip_family=family,
        tcp_fallback=args.tcp_fallback,
    )
    if proto is ProbeProtocol.ICMP:
        kw.update(packet_size=args.size, dont_fragment=args.dont_fragment)
        if args.ttl is not None:
            kw["ttl"] = args.ttl
    if args.tcp_port is not None:
        kw["tcp_port"] = args.tcp_port
    params, issues = build_params(**kw)
    if params is None:
        lines = "\n".join(
            f"  {i.field}: {i.code}" + (f" ({i.detail})" if i.detail else "")
            for i in issues
        )
        _die(f"Неверные параметры:\n{lines}", code=2)
    return params  # type: ignore[return-value]


# ---------------------------------------------------------------------------
# Загрузка адресов
# ---------------------------------------------------------------------------

def _load_hosts(args: argparse.Namespace):
    dedup = not args.no_dedup
    if args.input:
        try:
            result = import_file(args.input, dedup=dedup)
        except ImportFileError as e:
            _die(f"Ошибка чтения файла: {e}", code=2)
        if result.warn_large:
            _warn(f"Список содержит {len(result.hosts)} адресов (>1000).")
        return result.hosts
    if args.addresses:
        result = parse_text("\n".join(args.addresses), dedup=dedup)
        return result.hosts
    _die("Укажите адреса: --input FILE или аргументами.", code=2)


# ---------------------------------------------------------------------------
# История
# ---------------------------------------------------------------------------

def _portable_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def _data_dir(args: argparse.Namespace) -> Path:
    if args.data_dir:
        return Path(args.data_dir)
    if args.portable:
        return default_data_dir(_portable_root())
    return default_data_dir()


def _open_history(args: argparse.Namespace):
    """(db, repo) или None, если история отключена/недоступна."""
    if args.no_history:
        return None
    try:
        data_dir = _data_dir(args)
        cfg = ConfigService(data_dir / "config.json").config
        db = Database(data_dir / "history.db")
        if db.unavailable:
            _warn(f"История недоступна (каталог {data_dir}), работаем без неё.")
            return None
        repo = RunRepository(db, max_runs=cfg.max_history_runs,
                             max_db_mb=float(cfg.max_db_size_mb))
        repo.recover_interrupted()
        return db, repo
    except Exception as e:  # noqa: BLE001
        _warn(f"История недоступна: {e}")
        return None


# ---------------------------------------------------------------------------
# Таблица результатов
# ---------------------------------------------------------------------------

def _print_progress(run: Run, _color: bool) -> None:
    done, total = run.progress()
    pct = done * 100 // total if total else 0
    sys.stderr.write(f"\r  Проверено: {done}/{total} ({pct}%)  ")
    sys.stderr.flush()


def _print_table(run: Run, color: bool) -> None:
    snaps = run.snapshots()
    if not snaps:
        return

    headers = ["Host", "Resolved IP", "Status",
               "Sent", "Recv", "Loss", "Min", "Avg", "Max", "Jitter", "Last"]

    rows: list[list[str]] = []
    for s in snaps:
        st = s.stats
        rows.append([
            s.host.raw,
            s.resolved.ip if s.resolved else "",
            s.status.value,
            str(st.sent),
            str(st.received),
            _fmt_pct(s.loss_pct),
            _fmt_rtt(st.rtt_min_ms),
            _fmt_rtt(st.rtt_avg_ms),
            _fmt_rtt(st.rtt_max_ms),
            _fmt_rtt(st.jitter_ms),
            _fmt_rtt(st.rtt_last_ms),
        ])

    widths = [
        max(len(headers[i]), *(len(r[i]) for r in rows))
        for i in range(len(headers))
    ]
    sep = "  "
    total_w = sum(widths) + len(sep) * (len(widths) - 1)

    def line(cells: list[str], status: Optional[ProbeStatus] = None) -> str:
        parts = []
        for i, c in enumerate(cells):
            padded = c.ljust(widths[i])
            # Цвет добавляем ПОСЛЕ ljust, чтобы escape-коды не влияли на ширину
            if i == 2 and status is not None:
                padded = _colorize(status, padded, color)
            parts.append(padded)
        return sep.join(parts)

    head = line(headers)
    sys.stdout.write("\n")
    sys.stdout.write((_BOLD + head + _RESET if color else head) + "\n")
    sys.stdout.write("-" * total_w + "\n")
    for s, r in zip(snaps, rows):
        sys.stdout.write(line(r, s.status) + "\n")
    sys.stdout.flush()


def _print_summary_line(run: Run) -> None:
    snaps = run.snapshots()
    total = len(snaps)
    ok = sum(1 for s in snaps if s.status is ProbeStatus.OK)
    partial = sum(1 for s in snaps if s.status is ProbeStatus.PARTIAL)
    unavail = sum(1 for s in snaps if s.status in _FAIL_STATUSES)
    cancelled = sum(1 for s in snaps if s.status is ProbeStatus.CANCELLED)
    sys.stdout.write(
        f"\nИтого: {total}  OK: {ok}  Частично: {partial}"
        f"  Недоступно: {unavail}  Отменено: {cancelled}\n"
    )


# ---------------------------------------------------------------------------
# Экспорт
# ---------------------------------------------------------------------------

def _detect_format(output: Optional[str], fmt: str) -> str:
    if output:
        ext = Path(output).suffix.lower()
        if ext == ".json":
            return "json"
        if ext == ".csv":
            return "csv"
        if ext == ".xlsx":
            return "xlsx"
    return fmt


def _export(run: Run, args: argparse.Namespace,
            sink: Optional[PingSink] = None) -> None:
    if not args.output:
        return
    fmt = _detect_format(args.output, args.format)
    snaps = run.snapshots()
    ts = datetime.now(timezone.utc)
    try:
        if args.details:
            entries = []
            if sink is not None:
                for i, snapshot in enumerate(snaps):
                    blob = sink.blob(i)
                    pings = decode(bytes(blob)) if blob else []
                    if pings:
                        entries.append((snapshot.host.raw,
                                        snapshot.resolved.ip
                                        if snapshot.resolved else None,
                                        pings))
            if fmt == "xlsx":
                data = detail_exporter.export_xlsx(entries, timestamp_utc=ts)
            else:
                data = detail_exporter.export_csv(
                    entries, delimiter=args.csv_delimiter, timestamp_utc=ts)
        elif fmt == "json":
            data = json_exporter.export_summary(snaps, timestamp_utc=ts)
        elif fmt == "xlsx":
            data = xlsx_exporter.export_summary(snaps, timestamp_utc=ts)
        else:
            data = csv_exporter.export_summary(
                snaps, delimiter=args.csv_delimiter, timestamp_utc=ts)
    except RuntimeError as e:
        _die(f"Не удалось выполнить экспорт: {e}", code=2)
    try:
        Path(args.output).write_bytes(data)
        sys.stdout.write(f"Результаты сохранены: {args.output}\n")
    except OSError as e:
        _warn(f"Не удалось записать файл: {e}")


# ---------------------------------------------------------------------------
# Утилиты
# ---------------------------------------------------------------------------

def _die(msg: str, code: int = 2) -> None:
    sys.stderr.write(f"Ошибка: {msg}\n")
    sys.exit(code)


def _warn(msg: str) -> None:
    sys.stderr.write(f"Внимание: {msg}\n")


def _make_backend(args: argparse.Namespace):
    if args.probe == "tcp":
        return TcpBackend(), None
    try:
        b = WindowsIcmpBackend()
        fallback = TcpBackend() if args.tcp_fallback else None
        return b, fallback
    except Exception as e:
        _die(f"Не удалось инициализировать ICMP-backend: {e}", code=3)


def _noun_addresses(n: int) -> str:
    if n % 10 == 1 and n % 100 != 11:
        return "адрес"
    if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
        return "адреса"
    return "адресов"


# ---------------------------------------------------------------------------
# Точка входа
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.details and not args.output:
        parser.error("--details requires --output")
    if args.details and _detect_format(args.output, args.format) == "json":
        parser.error("--details supports CSV or XLSX, not JSON")

    # UTF-8 и VT-обработка ДО любого вывода
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    color = _enable_color()

    hosts = _load_hosts(args)
    params = _parse_params(args)

    if not hosts:
        _die("Список адресов пуст.", code=2)

    backend, fallback = _make_backend(args)
    resolver = DnsResolver()
    scheduler = Scheduler(backend, resolver, fallback_backend=fallback)

    try:
        config = RunConfig(hosts, params)
    except (ValidationError, TypeError) as e:
        _die(str(e), code=2)

    history = _open_history(args)
    sink = PingSink() if history or args.details else None

    run: Optional[Run] = None
    record: Optional[RunRecord] = None
    interrupted = False

    def on_sigint(_sig, _frame):
        nonlocal interrupted
        interrupted = True
        sys.stderr.write("\nОстановка...\n")
        if run is not None:
            run.stop()

    old_handler = signal.signal(signal.SIGINT, on_sigint)

    try:
        run = scheduler.start(config, sink=sink)
    except BackendUnavailableError as e:
        signal.signal(signal.SIGINT, old_handler)
        if history:
            history[0].close()
        _die(f"Backend недоступен: {e}", code=3)

    if history:
        record = history[1].create_run(params)
        if record is not None:
            record.start_heartbeat()

    n = len(hosts)
    sys.stderr.write(
        f"Запуск: {n} {_noun_addresses(n)}, "
        f"параллельность {params.max_workers}, "
        f"протокол {params.protocol.value}\n"
    )

    try:
        while not run.is_finished:
            _print_progress(run, color)
            time.sleep(_REFRESH_S)
    except BaseException:
        run.stop()
        if record is not None:
            record.stop_heartbeat()
            record.mark_interrupted()
        raise
    sys.stderr.write("\r" + " " * 40 + "\r")   # стереть строку прогресса

    signal.signal(signal.SIGINT, old_handler)

    snaps = run.snapshots()

    if record is not None:
        record.stop_heartbeat()
        record.save_results(snaps, blobs=sink.blobs() if sink else None)
        history[1].enforce_limits()
        sys.stderr.write(f"История: запуск #{record.run_id} сохранён.\n")
    if history:
        history[0].close()

    _print_table(run, color)
    _print_summary_line(run)
    _export(run, args, sink)

    if interrupted:
        return 130
    if args.fail_on_unreachable:
        if any(s.status in _FAIL_STATUSES for s in snaps):
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())