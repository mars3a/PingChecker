"""
Строки интерфейса RU/EN.

Ключ -> (русский, английский). tr() возвращает строку для текущего языка;
неизвестный ключ возвращается как есть (заметно в тестах и в UI).

Смена языка: set_language("en") испускает signals.language_changed —
виджеты перерисовывают подписи без перезапуска.
"""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal

_LANGUAGES = ("ru", "en")
_INDEX = {"ru": 0, "en": 1}
_lang = "ru"


class _Signals(QObject):
    language_changed = Signal(str)


signals = _Signals()

_STRINGS: dict[str, tuple[str, str]] = {
    # --- главное окно
    "app.title": ("PingChecker", "PingChecker"),
    "editor.placeholder": (
        "Один адрес на строку: IPv4, IPv6, домен. Строки с # или -- игнорируются.",
        "One address per line: IPv4, IPv6, domain. Lines starting with # or -- are ignored."),
    "btn.import": ("Импорт…", "Import…"),
    "btn.paste": ("Вставить", "Paste"),
    "btn.clear": ("Очистить", "Clear"),
    "btn.history": ("История…", "History…"),
    "btn.settings": ("Настройки…", "Settings…"),
    "btn.export": ("Экспорт", "Export"),
    "btn.start": ("Старт", "Start"),
    "btn.stop": ("Стоп", "Stop"),

    # --- меню экспорта
    "export.summary_csv": ("Сводка CSV…", "Summary CSV…"),
    "export.summary_json": ("Сводка JSON…", "Summary JSON…"),
    "export.summary_xlsx": ("Сводка XLSX…", "Summary XLSX…"),
    "export.details_csv": ("Подробный отчёт CSV…", "Detailed report CSV…"),
    "export.details_xlsx": ("Подробный отчёт XLSX…", "Detailed report XLSX…"),

    # --- фильтры и поиск
    "filter.label": ("Фильтр:", "Filter:"),
    "search.label": ("Поиск:", "Search:"),
    "search.placeholder": ("Поиск по адресу или IP", "Search by host or IP"),
    "filter.all": ("Все статусы", "All statuses"),
    "filter.problem": ("Проблемные", "With problems"),
    "filter.ok": ("OK", "OK"),
    "filter.partial": ("PARTIAL", "PARTIAL"),
    "filter.unavailable": ("UNAVAILABLE", "UNAVAILABLE"),
    "filter.dns_error": ("DNS_ERROR", "DNS_ERROR"),
    "filter.network_error": ("NETWORK_ERROR", "NETWORK_ERROR"),
    "filter.cancelled": ("CANCELLED", "CANCELLED"),
    "filter.invalid": ("INVALID", "INVALID"),
    "count.of": ("{shown} из {total}", "{shown} of {total}"),
    "row.recheck": ("Повторить проверку", "Recheck"),
    "row.copy": ("Копировать строки", "Copy rows"),
    "row.copy_headers": ("Копировать строки с заголовками",
                         "Copy rows with headers"),

    # --- строка состояния
    "status.ready": ("Готово к работе", "Ready"),
    "status.history_unavailable": (
        "История недоступна: работаем без неё.",
        "History unavailable: running without it."),
    "status.imported": (
        "Импортировано: {count}, дубликатов удалено: {dup}, "
        "невалидных: {invalid}, кодировка: {enc}",
        "Imported: {count}, duplicates removed: {dup}, "
        "invalid: {invalid}, encoding: {enc}"),
    "status.started": (
        "Запущено: {count}; дубликатов удалено: {dup}, невалидных: {invalid}{note}",
        "Started: {count}; duplicates removed: {dup}, invalid: {invalid}{note}"),
    "status.tcp_note": (" (ICMP недоступен, используется TCP)",
                        " (ICMP unavailable, using TCP)"),
    "status.running": ("Проверка: {done}/{total}{suffix}",
                       "Running: {done}/{total}{suffix}"),
    "status.stopping": (" (остановка…)", " (stopping…)"),
    "status.done": ("Завершено: {done}/{total}", "Finished: {done}/{total}"),
    "status.recheck": ("Повторная проверка: запущено {started} из {total}",
                       "Recheck: started {started} of {total}"),
    "status.exported": ("Результаты сохранены: {path}", "Results saved: {path}"),

    # --- диалоги
    "dlg.no_addresses.title": ("Нет адресов", "No addresses"),
    "dlg.no_addresses.body": ("Введите или импортируйте адреса.",
                              "Enter or import addresses."),
    "dlg.large.title": ("Большой список", "Large list"),
    "dlg.large.body": (
        "В списке {count} адресов (больше 1000). Продолжить?",
        "The list has {count} addresses (more than 1000). Continue?"),
    "dlg.backend.title": ("Backend недоступен", "Backend unavailable"),
    "dlg.import.title": ("Ошибка импорта", "Import error"),
    "dlg.export.title": ("Экспорт", "Export"),
    "dlg.export.write_failed": ("Не удалось записать файл:\n{error}",
                                "Could not write file:\n{error}"),
    "dlg.export.no_details": (
        "Подробные данные недоступны (история отключена или запуск не начинался).",
        "Detailed data unavailable (history disabled or run not started)."),
    "dlg.export.no_packets": ("Нет подробных данных по пакетам.",
                              "No per-packet details."),
    "dlg.export.summary": ("Экспорт итогов", "Export totals"),
    "dlg.export.details": ("Экспорт по пакетам", "Export per-packet"),
    "dlg.history.title": ("История", "History"),
    "dlg.history.unavailable": ("История недоступна: база данных не открыта.",
                                "History unavailable: database is not open."),
    "dlg.settings.save_failed": ("Не удалось сохранить файл настроек.",
                                 "Could not save settings file."),

    # --- история
    "history.title": ("История проверок", "Check history"),
    "history.btn.refresh": ("Обновить", "Refresh"),
    "history.btn.summary": ("Экспорт итогов…", "Export totals…"),
    "history.btn.details": ("Экспорт по пакетам…", "Export per-packet…"),
    "history.btn.clear_all": ("Очистить всю историю", "Clear all history"),
    "history.btn.close": ("Закрыть", "Close"),
    "history.repeat.action": ("Проверить ещё раз", "Run again"),
    "history.repeat.busy": (
        "Дождитесь завершения текущей проверки перед повторным запуском.",
        "Wait for the current check to finish before starting another run."),
    "history.repeat.invalid_config": (
        "Не удалось повторить запуск: сохранённая конфигурация недоступна "
        "или повреждена ({error}).",
        "Could not repeat the run: its saved configuration is missing or "
        "invalid ({error})."),
    "history.delete.action": ("Удалить запись", "Delete entry"),
    "history.delete.title": ("Очистка истории", "Clear history"),
    "history.delete.body": (
        "Вся история проверок будет удалена без возможности восстановления. "
        "Продолжить?",
        "All check history will be deleted permanently. Continue?"),
    "common.ok": ("ОК", "OK"),
    "common.cancel": ("Отмена", "Cancel"),
    "history.col.id": ("#", "#"),
    "history.col.started": ("Начало (UTC)", "Started (UTC)"),
    "history.col.duration": ("Длительность", "Duration"),
    "history.col.hosts": ("Адресов", "Hosts"),
    "history.col.state": ("Состояние", "State"),
    "history.state.interrupted": ("прерван", "interrupted"),
    "history.state.active": ("активен", "active"),
    "history.state.finished": ("завершён", "finished"),
    "history.duration": ("{value} с", "{value} s"),
    "history.recheck_save_failed": (
        "Не удалось сохранить повторную проверку для узлов: {count}.",
        "Could not save rechecked results for {count} host(s)."),

    # --- настройки
    "settings.title": ("Настройки", "Settings"),
    "settings.language": ("Язык", "Language"),
    "settings.theme": ("Тема", "Theme"),
    "settings.protocol": ("Протокол", "Protocol"),
    "settings.family": ("Семейство IP", "IP family"),
    "settings.workers": ("Одновременных адресов", "Concurrent hosts"),
    "settings.count": ("Запросов на адрес", "Probes per host"),
    "settings.interval": ("Интервал", "Interval"),
    "settings.timeout": ("Таймаут", "Timeout"),
    "settings.size": ("Размер пакета", "Packet size"),
    "settings.ttl": ("TTL", "TTL"),
    "settings.ttl_set": ("задать", "set"),
    "settings.df": ("Don't Fragment", "Don't Fragment"),
    "settings.tcp_port": ("TCP-порт", "TCP port"),
    "settings.fallback": ("TCP при отсутствии прав на ICMP",
                          "TCP when ICMP lacks permissions"),
    "settings.high_rtt": ("Порог высокого RTT", "High RTT threshold"),
    "settings.dns_timeout": ("DNS-таймаут", "DNS timeout"),
    "settings.dedup": ("Удалять дубликаты при импорте",
                       "Remove duplicates on import"),
    "settings.btn.reset": ("Сбросить", "Reset"),
    "settings.load_warning": (
        "Внимание: высокая нагрузка на сеть (до ~{rate} пакетов/с).",
        "Warning: high network load (up to ~{rate} packets/s)."),
    "family.auto": ("Авто", "Auto"),
    "language.ru": ("Русский", "Russian"),
    "language.en": ("Английский", "English"),
    "theme.light": ("Светлая", "Light"),
    "theme.dark": ("Тёмная", "Dark"),
    "theme.system": ("Системная", "System"),
    "unit.ms": (" мс", " ms"),
    "unit.bytes": (" байт", " bytes"),
    "unit.sec": (" с", " s"),

    # --- колонки таблицы результатов
    "col.host": ("Host", "Host"),
    "col.resolved": ("Resolved IP", "Resolved IP"),
    "col.status": ("Status", "Status"),
    "col.sent": ("Sent", "Sent"),
    "col.received": ("Received", "Received"),
    "col.loss": ("Loss", "Loss"),
    "col.min": ("Min", "Min"),
    "col.avg": ("Avg", "Avg"),
    "col.max": ("Max", "Max"),
    "col.jitter": ("Jitter", "Jitter"),
    "col.last": ("Last RTT", "Last RTT"),
    "col.graph": ("Graph", "Graph"),
}


def language() -> str:
    return _lang


def available_languages() -> tuple[str, ...]:
    return _LANGUAGES


def set_language(lang: str) -> bool:
    """True, если язык изменился (и был испущен сигнал)."""
    global _lang
    if lang not in _INDEX or lang == _lang:
        return False
    _lang = lang
    signals.language_changed.emit(lang)
    return True


def tr(key: str, **kwargs) -> str:
    entry = _STRINGS.get(key)
    if entry is None:
        return key
    text = entry[_INDEX[_lang]]
    if kwargs:
        try:
            return text.format(**kwargs)
        except (KeyError, IndexError):
            return text
    return text