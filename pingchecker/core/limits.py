"""Единственное место, где заданы числовые ограничения из ТЗ."""

COUNT_RANGE = (1, 1000)
INTERVAL_MS_RANGE = (10, 60_000)
TIMEOUT_MS_RANGE = (10, 60_000)
PACKET_SIZE_RANGE = (0, 65_500)
TTL_RANGE = (1, 255)
PORT_RANGE = (1, 65_535)
WORKERS_RANGE = (1, 20)

DEFAULT_WORKERS = 10
MAX_WORKERS = WORKERS_RANGE[1]

HISTORY_POINTS = 50            # точек мини-графика на узел
LARGE_LIST_WARNING = 1000      # порог предупреждения (не запрет)
DNS_TIMEOUT_S = 5.0
HIGH_RTT_DEFAULT_MS = 200.0