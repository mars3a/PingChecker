# PingChecker - Русский

**Язык:** [English](README_EN.md) · **Полная инструкция:** [Читать](docs/USER_GUIDE_RU.md)

**О приложении:** [Описание PingChecker / About](ABOUT.md) · **Лицензия:** [MIT](LICENSE)

PingChecker — приложение для пакетной проверки доступности IPv4-, IPv6-адресов и DNS-имён. Оно показывает статус узла, потери, задержку и график последних ответов, сохраняет историю запусков и экспортирует результаты.

### Возможности

- **ICMP Echo** через системный Windows API: IPv4 и IPv6. ICMP backend для Linux и macOS пока не реализован.
- **TCP connect** к заданному порту: работает на Windows, Linux и macOS. Это проверка подключения к порту, а не ICMP ping; закрытый порт может дать ошибку даже на доступном узле.
- Графический интерфейс на PySide6 (русский/английский, светлая/тёмная/системная тема) и пакетный CLI.
- Ввод адресов вручную, вставка из буфера обмена, импорт TXT/CSV; фильтрация и поиск результатов.
- Строки, начинающиеся с `#` или `--` (после пробелов), игнорируются как комментарии.
- История запусков с подробностями отдельных запросов; повторная проверка узла обновляет текущую запись, а команда **Проверить ещё раз** в контекстном меню истории запускает все её адреса с сохранёнными параметрами в новую запись.
- Сводный экспорт CSV/JSON/XLSX и подробный CSV/XLSX в GUI и CLI.

### Требования и установка

- Python 3.11 или новее.
- Для GUI: PySide6. Для XLSX-экспорта: openpyxl. Оба пакета устанавливаются дополнительной группой `gui`.

Создайте окружение и установите GUI-версию:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[gui]"
```

Для установки только CLI (без GUI и XLSX) используйте `python -m pip install -e .`.

### Windows-сборка

Создать переносимую папку с GUI и CLI можно на Windows с установленными Python 3.11+, PySide6, openpyxl и PyInstaller:

```powershell
python -m pip install -e ".[gui,windows-build]"
.\scripts\build_windows.ps1 -SkipInstaller
```

Для создания установщика дополнительно установите Inno Setup 6 и запустите скрипт без `-SkipInstaller`. Переносимая сборка появится в `dist\portable\PingChecker`, установщик — в `dist\installer`.

### Запуск

```powershell
# GUI
python -m pingchecker.app.main

# Принудительный запуск GUI
python -m pingchecker.app.main --gui

# CLI: ICMP (только Windows)
python -m pingchecker.app.main --probe icmp 1.1.1.1 8.8.8.8

# CLI: TCP-проверка HTTPS-порта
python -m pingchecker.app.main --probe tcp --tcp-port 443 example.com

# CLI: подробные результаты в XLSX
python -m pingchecker.app.main 1.1.1.1 --details --output details.xlsx
```

Без аргументов запускается GUI. Если переданы CLI-аргументы, запускается CLI; для полного списка параметров выполните `python -m pingchecker.app.main --help`.

### Технологии и разработка

Приложение использует стандартную библиотеку Python; PySide6 и openpyxl — дополнительные зависимости GUI/XLSX. Тесты запускаются из корня репозитория:

```powershell
python -m pip install -e ".[dev,gui]"
python -m pytest
```

### Ограничения

- ICMP реализован только для Windows. На Linux/macOS используйте TCP либо CLI для TCP.
- TCP проверяет соединение с конкретным портом, а не общую доступность узла.
- Сборка установщика требует установленного Inno Setup 6; Linux ICMP не реализован.
- Списки более 1000 адресов вызывают предупреждение, но не запрещены.
