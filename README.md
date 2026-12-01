# PingChecker

## Русский

PingChecker — приложение для пакетной проверки доступности IPv4-, IPv6-адресов и DNS-имён. Оно показывает статус узла, потери, задержку и график последних ответов, сохраняет историю запусков и экспортирует результаты.

### Возможности

- **ICMP Echo** через системный Windows API: IPv4 и IPv6. ICMP backend для Linux и macOS пока не реализован.
- **TCP connect** к заданному порту: работает на Windows, Linux и macOS. Это проверка подключения к порту, а не ICMP ping; закрытый порт может дать ошибку даже на доступном узле.
- Графический интерфейс на PySide6 (русский/английский, светлая/тёмная/системная тема) и пакетный CLI.
- Ввод адресов вручную, вставка из буфера обмена, импорт TXT/CSV; фильтрация и поиск результатов.
- История запусков с подробностями отдельных запросов; сводный экспорт CSV/JSON/XLSX и подробный CSV/XLSX.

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
```

Без аргументов запускается GUI. Если переданы CLI-аргументы, запускается CLI; для полного списка параметров выполните `python -m pingchecker.app.main --help`. CLI и GUI описаны подробнее в [руководстве пользователя](docs/USER_GUIDE.md).

### Технологии и разработка

Приложение использует стандартную библиотеку Python; PySide6 и openpyxl — дополнительные зависимости GUI/XLSX. Тесты запускаются из корня репозитория:

```powershell
python -m pip install -e ".[dev,gui]"
python -m pytest
```

### Ограничения

- ICMP реализован только для Windows. На Linux/macOS используйте TCP либо CLI для TCP.
- TCP проверяет соединение с конкретным портом, а не общую доступность узла.
- Готовых установщиков и собранных релизных бинарных файлов в проекте нет; запуск выполняется из Python-окружения.
- Списки более 1000 адресов вызывают предупреждение, но не запрещены.

---

## English

PingChecker is an application for batch checking the availability of IPv4/IPv6 addresses and DNS names. It displays host status, packet loss, latency, and a graph of recent replies; keeps a run history; and exports results.

### Features

- **ICMP Echo** through the Windows system API: IPv4 and IPv6. An ICMP backend for Linux and macOS has not been implemented.
- **TCP connect** to a specified port: works on Windows, Linux, and macOS. This checks a connection to a port, not ICMP ping; a closed port can fail even when the host is reachable.
- PySide6 GUI (Russian/English, light/dark/system themes) and batch CLI.
- Manual address entry, clipboard paste, TXT/CSV import, and result filtering and search.
- Run history with per-probe details; summary exports to CSV/JSON/XLSX and detailed exports to CSV/XLSX.

### Requirements and installation

- Python 3.11 or newer.
- PySide6 for the GUI. openpyxl is required for XLSX export. Both are installed by the `gui` optional dependency group.

Create an environment and install the GUI version:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[gui]"
```

For CLI-only installation (without the GUI or XLSX), use `python -m pip install -e .`.

### Run

```powershell
# GUI
python -m pingchecker.app.main

# Force GUI startup
python -m pingchecker.app.main --gui

# CLI: ICMP (Windows only)
python -m pingchecker.app.main --probe icmp 1.1.1.1 8.8.8.8

# CLI: TCP check of the HTTPS port
python -m pingchecker.app.main --probe tcp --tcp-port 443 example.com
```

Starting without arguments opens the GUI. When CLI arguments are provided, the CLI runs; use `python -m pingchecker.app.main --help` for all options. See the [user guide](docs/USER_GUIDE.md) for more detail about both interfaces.

### Technology and development

The application uses the Python standard library; PySide6 and openpyxl are optional GUI/XLSX dependencies. Run tests from the repository root:

```powershell
python -m pip install -e ".[dev,gui]"
python -m pytest
```

### Limitations

- ICMP is implemented only for Windows. On Linux/macOS, use TCP (including through the CLI).
- TCP tests a connection to a specific port, not general host reachability.
- The project does not provide packaged installers or built release binaries; run it from a Python environment.
- Lists with more than 1000 addresses produce a warning but are not rejected.
