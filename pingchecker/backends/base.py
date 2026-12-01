"""Контракт сетевого backend. Реализации: linux_icmp, windows_icmp, tcp, fake."""

from __future__ import annotations

from abc import ABC, abstractmethod

from ..core.cancellation import CancellationToken
from ..core.enums import IPFamily
from ..core.models import PingResult, ProbeParams, ResolvedTarget


class ProbeBackend(ABC):
    """
    Контракт (обязателен для всех реализаций, проверяется общими тестами):

    1. probe() выполняет ОДИН запрос и возвращает PingResult.
       Сетевые сбои отдельного запроса (таймаут, unreachable, TTL expired,
       ошибка сокета) не исключения, а PingResult (TIMEOUT / ERROR).
    2. Ответы, не являющиеся Echo Reply, -> ERROR с соответствующим
       ErrorKind; в статистике это потеря.
    3. Отмена: probe() обязан вернуться не позже чем через ~200 мс после
       cancel.cancel() (ожидание короткими квантами / событие, а не
       блокировка на весь timeout) и вернуть outcome=CANCELLED.
    4. BackendUnavailableError — только для глобальной невозможности работы
       (нет прав на ICMP, нет ICMPv6 и т.п.); бросается из check_available().
    5. Потокобезопасность: probe() вызывается из разных потоков для РАЗНЫХ
       target. Одновременных вызовов для одного target не будет
       (гарантия scheduler).
    6. Backend ничего не знает о GUI, БД и статистике.
    """

    @abstractmethod
    def check_available(self, family: IPFamily) -> None:
        """Проверка возможности работы до старта запуска."""

    @abstractmethod
    def probe(
        self,
        target: ResolvedTarget,
        params: ProbeParams,
        seq: int,
        cancel: CancellationToken,
    ) -> PingResult:
        ...

    def close(self) -> None:
        """Освобождение ресурсов (сокеты, дескрипторы)."""