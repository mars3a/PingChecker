"""
Просмотр истории PingChecker из консоли.

    python scripts/show_run.py                      # последний запуск
    python scripts/show_run.py --run 3 --pings      # запуск #3 с пакетами
    python scripts/show_run.py --host ya.ru         # только совпадающие адреса
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from pingchecker.storage.database import Database, default_data_dir
from pingchecker.storage.detail_codec import decode
from pingchecker.storage.repositories import RunRepository


def _dt(ts) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Просмотр истории PingChecker")
    ap.add_argument("--db", type=Path, default=None,
                    help="путь к history.db (по умолчанию каталог данных)")
    ap.add_argument("--run", type=int, default=None,
                    help="id запуска (по умолчанию последний)")
    ap.add_argument("--host", default=None, help="фильтр по части адреса")
    ap.add_argument("--pings", action="store_true",
                    help="показать результаты по каждому пакету")
    a = ap.parse_args(argv)

    db = Database(a.db or (default_data_dir() / "history.db"))
    if db.unavailable:
        print("База недоступна:", db.path)
        return 2
    repo = RunRepository(db)
    runs = repo.list_runs(50)
    if not runs:
        print("История пуста")
        return 1

    run = next((r for r in runs if r["id"] == a.run), None) if a.run else runs[0]
    if run is None:
        print(f"Запуск #{a.run} не найден")
        return 2

    print(f"Запуск #{run['id']}  {_dt(run['started_at'])} UTC  "
          f"адресов: {run['host_count']}  "
          f"прерван: {'да' if run['interrupted'] else 'нет'}")
    if run["finished_at"]:
        print(f"Длительность: {run['finished_at'] - run['started_at']:.1f} с")
    print("Параметры:", json.dumps(json.loads(run["params_json"]),
                                   ensure_ascii=False))
    print()

    rows = repo.get_run_results(run["id"])
    if a.host:
        needle = a.host.lower()
        rows = [r for r in rows if needle in r["host_raw"].lower()
                or needle in (r["resolved_ip"] or "").lower()]
    if not rows:
        print("Нет строк по фильтру")
        return 1

    head = (f"{'Host':<28} {'Resolved':<24} {'Status':<14} "
            f"{'S':>4} {'R':>4} {'Loss':>7} {'Min':>7} {'Avg':>7} {'Last':>7}")
    print(head)
    print("-" * len(head))
    for r in rows:
        loss = ("—" if not r["sent"]
                else f"{100 * (r['sent'] - r['received']) / r['sent']:.1f}%")
        def f(v):
            return "—" if v is None else f"{v:.1f}"
        print(f"{r['host_raw'][:28]:<28} {(r['resolved_ip'] or '')[:24]:<24} "
              f"{r['status']:<14} {r['sent']:>4} {r['received']:>4} {loss:>7} "
              f"{f(r['rtt_min_ms']):>7} {f(r['rtt_avg_ms']):>7} "
              f"{f(r['rtt_last_ms']):>7}")
        if r["error"]:
            print(f"{'':<28} error: {r['error']}")

    if a.pings:
        print()
        for r in rows:
            blob = r["detail_blob"]
            if not blob:
                continue
            pings = decode(bytes(blob))
            if not pings:
                continue
            print(f"Пакеты: {r['host_raw']}")
            for p in pings:
                rtt = "—" if p.rtt_ms is None else f"{p.rtt_ms:.1f} мс"
                err = f"  ({p.error_kind.value})" if p.error_kind else ""
                print(f"  #{p.seq:<3} {p.outcome.value:<10} {rtt}{err}")
            print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())