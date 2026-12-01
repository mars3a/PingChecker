"""Фильтрация и сортировка таблицы результатов."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QSortFilterProxyModel

from ..core.enums import ProbeStatus
from .results_model import SORT_ROLE, ResultsModel


class ResultsFilterProxy(QSortFilterProxyModel):
    """
    Фильтр по статусу и подстроке адреса/IP, сортировка по SORT_ROLE.

    setDynamicSortFilter(True): новые данные пересортировываются и
    перефильтровываются на каждом обновлении.
    """

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setSortRole(SORT_ROLE)
        self.setDynamicSortFilter(True)
        self.setSortLocaleAware(False)
        self._statuses: Optional[frozenset[ProbeStatus]] = None
        self._needle = ""

    def set_statuses(self, statuses) -> None:
        self._statuses = None if statuses is None else frozenset(statuses)
        self._invalidate()

    def set_search(self, text: str) -> None:
        self._needle = (text or "").strip().lower()
        self._invalidate()

    @property
    def needle(self) -> str:
        return self._needle

    def _invalidate(self) -> None:
        """invalidateRowsFilter() с Qt 6.10; для старых версий — invalidateFilter()."""
        fn = getattr(self, "invalidateRowsFilter", None)
        if fn is not None:
            fn()
        else:                                    # pragma: no cover
            self.invalidateFilter()

    def filterAcceptsRow(self, row: int, parent) -> bool:
        model: ResultsModel = self.sourceModel()
        if model is None:
            return True
        snap = model.snapshot_at(row)
        if snap is None:
            return False
        if self._needle:
            ip = snap.resolved.ip.lower() if snap.resolved else ""
            if self._needle not in snap.host.raw.lower() and self._needle not in ip:
                return False
        if self._statuses is not None and snap.status not in self._statuses:
            return False
        return True

    def source_rows(self, proxy_rows) -> list[int]:
        """Перевод строк прокси в строки модели."""
        out = []
        for r in proxy_rows:
            idx = self.index(r, 0)
            if idx.isValid():
                out.append(self.mapToSource(idx).row())
        return out