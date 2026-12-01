"""Исключения и структура сообщений об ошибках валидации.

Тексты для пользователя в ядре не хранятся: ядро отдаёт стабильные коды,
локализует их UI (RU/EN).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from .enums import ErrorKind


@dataclass(frozen=True)
class Issue:
    field: str
    code: str
    detail: str = ""


class PingCheckerError(Exception):
    pass


class ValidationError(PingCheckerError, ValueError):
    def __init__(self, issues: Iterable[Issue]) -> None:
        self.issues: tuple[Issue, ...] = tuple(issues)
        text = "; ".join(
            f"{i.field}:{i.code}" + (f" ({i.detail})" if i.detail else "")
            for i in self.issues
        )
        super().__init__(text)


class BackendUnavailableError(PingCheckerError):
    """Глобальная невозможность проверки (например, нет прав на ICMP)."""

    def __init__(self, kind: ErrorKind, message: str = "") -> None:
        self.kind = kind
        super().__init__(message or kind.value)


class OperationCancelled(PingCheckerError):
    pass