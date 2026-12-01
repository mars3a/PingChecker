# PingChecker — руководство пользователя

## Русский

Это руководство описывает возможности текущей версии PingChecker, а не планы проекта. PingChecker принимает списки IP-адресов и имён узлов, выполняет проверки ICMP Echo или TCP-подключения, показывает статистику и сохраняет результаты. ICMP backend реализован только для Windows; TCP backend подходит для Windows, Linux и macOS.

## 1. Требования и установка

- Python 3.11 или новее.
- Для графического интерфейса нужен PySide6.
- Для экспорта файлов XLSX нужен openpyxl.
- CLI использует стандартную библиотеку Python; XLSX в CLI не экспортируется.

Рекомендуемая установка GUI со всеми возможностями экспорта из корня репозитория:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[gui]"
```

Для разработки и запуска тестов:

```powershell
python -m pip install -e ".[dev,gui]"
python -m pytest
```

Установка CLI без GUI и XLSX:

```powershell
python -m pip install -e .
```

В Linux/macOS вместо команд создания и активации Windows-окружения используйте:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e ".[gui]"
```

Установка через `pip` добавляет пакет в Python-окружение в режиме editable. Отдельных установщиков и готовых исполняемых релизов в проекте нет.

## 2. Запуск приложения

Из корня репозитория:

```sh
# Запустить GUI (если установлена группа gui)
python -m pingchecker.app.main

# Принудительно выбрать GUI
python -m pingchecker.app.main --gui

# CLI: TCP-проверка порта 443
python -m pingchecker.app.main --probe tcp --tcp-port 443 example.com

# CLI: ICMP-проверка (Windows)
python -m pingchecker.app.main --probe icmp 1.1.1.1 8.8.8.8

# Справка CLI
python -m pingchecker.app.main --help
```

Без аргументов запускается GUI. Если переданы CLI-аргументы, запускается CLI. Параметр `--gui` выбирает GUI, когда он передан один; при наличии других аргументов он удаляется и остальные параметры передаются CLI.

## 3. Адреса и импорт

### Поддерживаемые записи

Один узел задаётся на строку. Поддерживаются:

- IPv4, например `192.0.2.10`;
- IPv6, например `2001:db8::10`;
- IPv6 в квадратных скобках, например `[2001:db8::10]`;
- IPv6 с zone ID, например `fe80::1%12`;
- DNS-имя, включая имя без точек и IDN, например `router`, `example.com` или `пример.рф`.

Имена нормализуются для DNS (нижний регистр; IDN преобразуется в ASCII/IDNA), но исходная запись остаётся видимой в результатах. Дубликаты по умолчанию удаляются по нормализованному адресу: например, `Example.COM.` и `example.com` считаются одним именем. Параметр дедупликации находится в настройках.

Пустые строки и строки, начинающиеся с `#`, игнорируются. Невалидные адреса не теряются: они остаются в таблице со статусом `INVALID`. Не принимаются, среди прочего, CIDR/подсети, диапазоны адресов, числовые сокращённые IPv4 вроде `1.2.3`, IPv4 `0.0.0.0` и `255.255.255.255`, а также unspecified и multicast адреса.

### Добавление адресов в GUI

1. Введите или вставьте список в большое текстовое поле — по одному узлу на строку.
2. Используйте **Вставить**, чтобы добавить текст из буфера обмена.
3. Нажмите **Импорт…**, чтобы прочитать TXT- или CSV-файл. Импорт добавляется к уже введённому списку, а не заменяет его.
4. Нажмите **Очистить**, чтобы очистить редактор и текущую таблицу результатов. Кнопка доступна, когда проверка не выполняется.
5. Для списка больше 1000 узлов GUI спрашивает подтверждение перед запуском. Импорт и проверка не запрещают такие списки.

CSV-разделитель определяется автоматически как запятая или точка с запятой. Если первая строка содержит заголовок `host`, `hostname`, `address`, `ip`, `ip_address`, `fqdn`, `адрес`, `узел` или `хост`, используется соответствующий столбец; иначе читается первый. Пустые ячейки пропускаются.

Файл размером более 10 MiB отклоняется. Кодировки определяются в таком порядке: UTF-16 по BOM, UTF-8/UTF-8 BOM, иначе CP1251. Для необычного файла проверьте кодировку и сохраните его как UTF-8.

## 4. Протоколы и параметры проверки

### ICMP Echo

ICMP проверяет получение Echo Reply. В текущем проекте этот backend реализован через Windows API и доступен только на Windows. Успешная отправка может зависеть от системных сетевых разрешений и политики машины.

### TCP connect

TCP проверяет, устанавливается ли TCP-соединение с указанным портом. Этот тест полезен для проверки доступности конкретной службы, но не равен ICMP ping. Например, отказ подключения (connection refused) означает, что удалённый узел ответил, но порт закрыт; для статистики это не успешный ответ и оно учитывается как ошибка/потеря.

TCP работает на Windows, Linux и macOS. Нужен порт от 1 до 65535.

### Настройки и значения по умолчанию

Откройте **Настройки…** до запуска проверки. После подтверждения кнопкой OK настройки сохраняются; **Сбросить** возвращает значения по умолчанию, **Отмена** отменяет изменения.

| Параметр | По умолчанию | Допустимые значения / описание |
|---|---:|---|
| Язык | Русский | Русский или английский; применяется без перезапуска |
| Тема | Системная | Светлая, тёмная или системная |
| Протокол | ICMP | ICMP или TCP |
| Семейство IP | Авто | Авто, IPv4 или IPv6; для имени в режиме «Авто» выбирается первый доступный адрес, IPv4 предпочитается IPv6 |
| Одновременных адресов | 10 | 1–20 |
| Запросов на адрес | 4 | 1–1000 |
| Интервал | 1000 мс | 10–60000 мс; следующий запрос начинается не ранее этого интервала после предыдущего старта и не ранее завершения предыдущего запроса |
| Таймаут | 1000 мс | 10–60000 мс на один запрос |
| Размер ICMP-пакета | 32 байта | 0–65500; не применяется к TCP |
| TTL | Не задан | Если включён, 1–255; используется только ICMP |
| Don't Fragment | Выключен | Только ICMP |
| TCP-порт | GUI показывает 80, если порт ещё не задан; CLI/конфигурация по умолчанию — не задан | 1–65535; обязателен для TCP и для TCP fallback |
| TCP при отсутствии прав на ICMP | Выключен | Только ICMP; требуется указать TCP-порт. Подмена на TCP происходит только при ошибке отсутствия прав, а не при обычном таймауте |
| Порог высокого RTT | 200 мс | 1–60000 мс; применяется к визуальному выделению повышенного RTT |
| DNS-таймаут | 5 с | 0,5–60 с в диалоге настроек |
| Удалять дубликаты при импорте | Включено | Сравнение по нормализованному адресу |

Настройки истории в GUI не редактируются в диалоге. По умолчанию хранится до 50 запусков и до 1024 MiB используемого объёма базы; старые записи удаляются автоматически при превышении ограничений. При необходимости эти два ограничения можно задать ключами `max_history_runs` (1–500) и `max_db_size_mb` (100–102400) в `config.json`.

Если выбран TCP, поля размера пакета, TTL, Don't Fragment и TCP fallback не применяются. Если включён fallback, TCP-порт обязателен.

## 5. Чтение результатов в GUI

Проверка запускается кнопкой **Старт**, останавливается кнопкой **Стоп**. Статус и прогресс обновляются во время выполнения. Правый клик по строке открывает действия:

- **Повторить проверку** — повторно проверить выбранные адреса в текущем запуске;
- **Копировать строки** или **Копировать строки с заголовками** — поместить выбранные данные в буфер обмена.

Таблица содержит исходный узел, разрешённый IP, статус, число отправленных и полученных запросов, потери, Min/Avg/Max RTT, jitter, последний RTT и график последних ответов. Поиск работает по узлу и разрешённому IP. Фильтры позволяют показать все результаты, проблемные узлы или отдельный статус.

Статусы:

| Статус | Значение |
|---|---|
| `OK` | Получены ответы на все запланированные запросы |
| `PARTIAL` | Проверка завершена, получена часть ответов |
| `UNAVAILABLE` | Ни один запрос не получил успешного ответа |
| `DNS_ERROR` | Имя не разрешилось, не найден адрес выбранного семейства, превышен DNS-таймаут или resolver занят |
| `NETWORK_ERROR` | Проверка завершилась сетевой ошибкой до выполнения всех запросов |
| `INVALID` | Адрес не прошёл валидацию |
| `CANCELLED` | Проверка остановлена до завершения; уже собранная статистика сохраняется |
| `PENDING` / `RUNNING` | Проверка ожидает запуска / выполняется |

Потери рассчитываются как `(отправлено − получено) / отправлено × 100%`. RTT — время успешного ответа. Jitter в PingChecker — среднее абсолютное изменение между соседними успешными RTT; потерянные запросы при таком расчёте пропускаются. Это не сглаженная метрика RFC 3550. Для Windows ICMP RTT имеет целочисленную миллисекундную точность системного API; TCP RTT измеряется локальным таймером с дробной точностью.

## 6. История запусков

Нажмите **История…**, чтобы открыть сохранённые запуски. Выберите запуск в верхней таблице, чтобы увидеть его результаты в нижней. Можно обновить список, экспортировать сводку или подробности отдельных запросов, удалить запуск через контекстное меню или очистить всю историю (с подтверждением).

История хранит агрегированные данные по узлу и, если подробности доступны, записи отдельных запросов. При старте приложения незавершённые запуски могут быть отмечены как прерванные. Если каталог данных недоступен для записи, проверка продолжает работать без истории; подробный экспорт при этом недоступен.

Пути по умолчанию:

- Windows: `%APPDATA%\PingChecker` (обычно `%APPDATA%` указывает на `AppData\Roaming`);
- другие платформы: `~/.local/share/PingChecker`.

В каталоге находятся `config.json` и `history.db` (SQLite). Настройки конфигурации по умолчанию не записываются при первом старте: `config.json` появляется после явного сохранения настроек. Помимо перечисленных в окне настроек полей, конфигурация содержит `max_history_runs` (по умолчанию 50, диапазон 1–500), `max_db_size_mb` (1024, диапазон 100–102400) и `default_export_format` (`csv`). Последнее поле сохраняется и проверяется конфигурацией, но в текущем GUI формат экспорта выбирается через меню, поэтому это поле не меняет формат по умолчанию в меню. Файл базы и её служебные SQLite-файлы не следует удалять при работающем приложении.

## 7. Экспорт

### Экспорт из текущего запуска

Кнопка **Экспорт** доступна после начала запуска и предлагает:

| Тип | CSV | JSON | XLSX |
|---|:---:|:---:|:---:|
| Сводка по узлам | Да | Да | Да |
| Данные каждого запроса | Да | — | Да |

CSV содержит общие результаты и заголовки на английском, записывается как UTF-8 с BOM и использует выбранный разделитель. JSON содержит время экспорта UTC, общий счётчик и массив `results`. XLSX сохраняет числа как числа и может визуально выделять RTT выше настроенного порога.

Подробный отчёт содержит отдельную строку на каждый запрос: узел, разрешённый IP, номер, исход (`REPLY`, `TIMEOUT`, `ERROR` и т. п.), RTT и тип ошибки. В текущем запуске подробные данные доступны, только если история включена и хранилище доступно. В окне истории подробности доступны, если они были сохранены.

Для XLSX установите GUI-extra: `python -m pip install -e ".[gui]"`. CLI умеет экспортировать только сводный CSV или JSON через `--output`; пакетный XLSX и CLI-экспорт по отдельным запросам не реализованы.

## 8. Командная строка (CLI)

Запускайте CLI через `python -m pingchecker.app.main` или напрямую через `python -m pingchecker.app.cli`. Адреса указываются позиционно или загружаются через `--input`; если заданы оба способа, используется файл.

### Примеры

```sh
# ICMP: четыре запроса на адрес с параметрами по умолчанию (Windows)
python -m pingchecker.app.main 1.1.1.1 8.8.8.8

# TCP на 443, два запроса, один одновременный адрес
python -m pingchecker.app.main --probe tcp --tcp-port 443 \
  --count 2 --workers 1 example.com

# Импорт TXT/CSV и JSON-сводка
python -m pingchecker.app.main --input hosts.csv \
  --format json --output results.json

# ICMP с TCP fallback при отказе в правах; порт обязателен
python -m pingchecker.app.main --tcp-fallback --tcp-port 443 1.1.1.1

# Не сохранять историю; вернуть 1 при недоступных узлах
python -m pingchecker.app.main --no-history --fail-on-unreachable 1.1.1.1
```

### Все параметры

| Параметр | Значение / умолчание | Назначение |
|---|---|---|
| `ADDRESS [ADDRESS ...]` | — | Адреса непосредственно в командной строке |
| `--input FILE`, `-i FILE` | — | Входной файл TXT или CSV |
| `--output FILE`, `-o FILE` | — | Экспорт итоговой сводки; `.json` или `.csv` в имени файла определяет формат, иначе используется `--format` |
| `--format csv\|json` | `csv` | Формат экспорта |
| `--csv-delimiter ,\|;` | `,` | Разделитель сводного CSV |
| `--no-dedup` | Выключен | Сохранить дубликаты во входном списке |
| `--probe icmp\|tcp` | `icmp` | Протокол проверки |
| `--count N`, `-c N` | `4` | Запросов на узел; 1–1000 |
| `--interval MS` | `1000` | Интервал между запросами, мс; 10–60000 |
| `--timeout MS` | `1000` | Таймаут одного запроса, мс; 10–60000 |
| `--workers N` | `10` | Одновременно проверяемых узлов; 1–20 |
| `--size B` | `32` | Размер ICMP-пакета, байт; 0–65500 |
| `--ttl N` | Не задан | TTL ICMP; 1–255 |
| `--dont-fragment` | Выключен | Флаг Don't Fragment, только ICMP |
| `--tcp-port PORT` | Не задан | TCP-порт; обязателен при `--probe tcp` и `--tcp-fallback` |
| `--tcp-fallback` | Выключен | При отсутствии прав на ICMP переключиться на TCP с `--tcp-port`; не активируется при обычных таймаутах |
| `-4` | Авто | Ограничить разрешение/проверки IPv4 |
| `-6` | Авто | Ограничить разрешение/проверки IPv6 |
| `--no-history` | Выключен | Не записывать запуск в базу истории |
| `--portable` | Выключен | Использовать подкаталог `data` рядом с корнем приложения |
| `--data-dir DIR` | Системный каталог | Указать каталог данных; имеет приоритет над `--portable` |
| `--fail-on-unreachable` | Выключен | Вернуть код 1 при статусе `UNAVAILABLE`, `DNS_ERROR` или `NETWORK_ERROR` |
| `--help`, `-h` | — | Показать справку argparse |

`--size`, `--ttl` и `--dont-fragment` относятся только к ICMP. Для TCP укажите `--probe tcp` и `--tcp-port PORT`. Не передавайте `--tcp-fallback` вместе с `--probe tcp`: это несовместимая настройка и проверка аргументов завершится кодом 2. ICMP fallback доступен только на Windows и срабатывает лишь при отказе в системных правах.

CLI печатает строку прогресса в stderr и таблицу со сводными данными в stdout. Цвет статуса включается только в поддерживающем ANSI терминале. CSV и JSON в CLI экспортируются как сводка; XLSX доступен только из GUI.

### Коды завершения

| Код | Значение |
|---:|---|
| `0` | Проверка завершена; это не означает, что каждый узел ответил |
| `1` | Есть `UNAVAILABLE`, `DNS_ERROR` или `NETWORK_ERROR` и задан `--fail-on-unreachable` |
| `2` | Ошибка аргументов, входного файла или параметров |
| `3` | Backend недоступен, например ICMP для текущей ОС не реализован или системный API недоступен |
| `130` | Проверка прервана через Ctrl+C |

Без `--fail-on-unreachable` недоступные адреса сами по себе не меняют код `0`. Некорректный адрес выводится со статусом `INVALID`; он не входит в перечень статусов, вызывающих код `1`.

## 9. Файлы настроек и данные

GUI сохраняет настройки в `config.json` внутри каталога данных. Среди параметров конфигурации: язык, тема, протокол, семейство IP, параметры запросов, дедупликация, DNS timeout, порог высокого RTT, формат/разделитель CSV и ограничения истории. Невалидные значения при чтении заменяются значениями по умолчанию.

Для CLI системный каталог данных используется, если не передан `--data-dir` или `--portable`. `--data-dir` задаёт каталог напрямую и имеет приоритет. `--portable` задаёт `<корень приложения>/data` (для собранного приложения корнем считался бы каталог исполняемого файла; готовой сборки в проекте сейчас нет). `--no-history` отключает создание/запись истории независимо от расположения каталога.

## 10. Устранение неполадок и известные ограничения

- **«ICMP backend для этой ОС ещё не реализован»**: выберите TCP (`--probe tcp` и порт) или запустите приложение в Windows. Это ограничение текущей реализации, а не установка отсутствующего пакета.
- **ICMP сообщает об отсутствии прав**: проверьте политику Windows/сети. В GUI или CLI можно включить TCP fallback и указать порт; fallback срабатывает только при отсутствии прав на ICMP, не при таймауте.
- **TCP показывает ошибку на узле, который отвечает на ICMP**: возможно, указанный TCP-порт закрыт или соединение блокируется. TCP проверяет конкретный порт.
- **Имя отображается как `DNS_ERROR`**: проверьте DNS, выбранное семейство IP и таймаут DNS; для диагностики попробуйте IPv4/IPv6 либо IP-адрес напрямую.
- **Не удаётся выполнить XLSX-экспорт**: установите зависимости через `python -m pip install -e ".[gui]"` в активном окружении.
- **История недоступна**: проверьте права на запись и наличие свободного места в каталоге данных. Проверка может продолжиться без сохранения истории.
- **CSV открылся с неверными столбцами**: импортёр автоматически определяет запятую или точку с запятой; проверьте разделитель и заголовок/первую колонку исходного файла.
- **Большой список**: число адресов свыше 1000 вызывает предупреждение, но ограничение не является жёстким; учитывайте нагрузку сети и выбранные timeout/interval/workers.

Готовые инсталляторы, macOS/Linux ICMP backend и CLI-экспорт XLSX в текущем коде отсутствуют.

---

## English

This guide describes the current PingChecker implementation, not planned features. PingChecker accepts lists of IP addresses and host names, runs ICMP Echo or TCP connection checks, displays statistics, and stores results. The ICMP backend is implemented only for Windows; the TCP backend works on Windows, Linux, and macOS.

## 1. Requirements and installation

- Python 3.11 or newer.
- PySide6 is required for the graphical interface.
- openpyxl is required for XLSX export.
- The CLI uses the Python standard library; it does not export XLSX.

Recommended GUI installation with all export features, from the repository root:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[gui]"
```

For development and tests:

```powershell
python -m pip install -e ".[dev,gui]"
python -m pytest
```

CLI-only installation without the GUI or XLSX:

```powershell
python -m pip install -e .
```

On Linux/macOS, use these commands instead of the Windows environment creation and activation commands:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e ".[gui]"
```

Installing with `pip` adds the package to the Python environment in editable mode. The project does not provide separate installers or ready-to-run release binaries.

## 2. Launching the application

From the repository root:

```sh
# Launch the GUI (requires the gui extra)
python -m pingchecker.app.main

# Explicitly select the GUI
python -m pingchecker.app.main --gui

# CLI: TCP check of port 443
python -m pingchecker.app.main --probe tcp --tcp-port 443 example.com

# CLI: ICMP check (Windows)
python -m pingchecker.app.main --probe icmp 1.1.1.1 8.8.8.8

# CLI help
python -m pingchecker.app.main --help
```

Starting without arguments opens the GUI. Supplying CLI arguments runs the CLI. `--gui` selects the GUI when supplied alone; when other arguments are present, it is removed and the remaining arguments are passed to the CLI.

## 3. Addresses and imports

### Supported entries

Enter one host per line. Supported entries include:

- IPv4, for example `192.0.2.10`;
- IPv6, for example `2001:db8::10`;
- bracketed IPv6, for example `[2001:db8::10]`;
- IPv6 with a zone ID, for example `fe80::1%12`;
- DNS names, including single-label names and IDNs, for example `router`, `example.com`, or `пример.рф`.

Names are normalized for DNS (lowercase; IDNs are converted to ASCII/IDNA), while the original entry remains visible in results. Duplicates are removed by normalized address by default: for example, `Example.COM.` and `example.com` are treated as the same name. Deduplication is configurable in Settings.

Blank lines and lines beginning with `#` are ignored. Invalid addresses are retained in the table with the `INVALID` status. Unsupported entries include CIDR/subnets, address ranges, shortened numeric IPv4 forms such as `1.2.3`, IPv4 `0.0.0.0` and `255.255.255.255`, and unspecified or multicast addresses.

### Adding addresses in the GUI

1. Type or paste a list in the large text area, with one host per line.
2. Use **Paste** to append text from the clipboard.
3. Select **Import…** to read a TXT or CSV file. Imported rows are appended to the existing list, not substituted for it.
4. Select **Clear** to clear the editor and current results table. This button is available when no check is running.
5. For lists larger than 1000 hosts, the GUI asks for confirmation before starting. Import and checking do not reject such lists.

The CSV delimiter is detected automatically as a comma or semicolon. If the first row contains a header named `host`, `hostname`, `address`, `ip`, `ip_address`, `fqdn`, `адрес`, `узел`, or `хост`, that column is used; otherwise the first column is read. Empty cells are skipped.

Files larger than 10 MiB are rejected. Encoding detection checks UTF-16 BOM, then UTF-8/UTF-8 BOM, and otherwise falls back to CP1251. If an unusual file is misread, check its encoding and save it as UTF-8.

## 4. Protocols and check parameters

### ICMP Echo

ICMP checks for an Echo Reply. In the current project, this backend uses the Windows API and is available only on Windows. Successful sending may depend on the machine's system network permissions and policy.

### TCP connect

TCP checks whether a TCP connection can be established to the specified port. This is useful for checking a particular service, but is not equivalent to ICMP ping. For example, a connection refusal means the remote host responded but the port is closed; it is not a successful probe reply and is counted as an error/loss.

TCP works on Windows, Linux, and macOS. Specify a port from 1 through 65535.

### Settings and defaults

Open **Settings…** before starting a check. Confirm with OK to save settings; **Reset** restores defaults, while **Cancel** discards changes.

| Setting | Default | Allowed values / description |
|---|---:|---|
| Language | Russian | Russian or English; applies without restarting |
| Theme | System | Light, dark, or system |
| Protocol | ICMP | ICMP or TCP |
| IP family | Auto | Auto, IPv4, or IPv6; for a name in Auto mode the first available address is selected, with IPv4 preferred over IPv6 |
| Concurrent hosts | 10 | 1–20 |
| Probes per host | 4 | 1–1000 |
| Interval | 1000 ms | 10–60000 ms; the next probe starts no earlier than this interval after the previous start and no earlier than the previous probe's completion |
| Timeout | 1000 ms | 10–60000 ms per probe |
| ICMP packet size | 32 bytes | 0–65500; not used by TCP |
| TTL | Not set | If enabled, 1–255; ICMP only |
| Don't Fragment | Off | ICMP only |
| TCP port | GUI displays 80 when no port has been set; CLI/configuration default is unset | 1–65535; required for TCP and TCP fallback |
| TCP when ICMP lacks permissions | Off | ICMP only; requires a TCP port. Switches to TCP only for a permission error, not for an ordinary timeout |
| High RTT threshold | 200 ms | 1–60000 ms; used for visual highlighting of high RTT |
| DNS timeout | 5 s | 0.5–60 s in the settings dialog |
| Remove duplicates on import | On | Compares normalized addresses |

History limits are not editable in the GUI dialog. By default, up to 50 runs and up to 1024 MiB of used database space are retained; older entries are deleted automatically when the limits are exceeded. If needed, set these limits with `max_history_runs` (1–500) and `max_db_size_mb` (100–102400) in `config.json`.

When TCP is selected, packet size, TTL, Don't Fragment, and TCP fallback do not apply. If fallback is enabled, a TCP port is required.

## 5. Reading GUI results

Start a check with **Start** and stop it with **Stop**. Status and progress update while it runs. Right-click a row for actions:

- **Recheck** — check the selected hosts again in the current run;
- **Copy rows** or **Copy rows with headers** — copy selected data to the clipboard.

The table includes the original host, resolved IP, status, probes sent and received, loss, Min/Avg/Max RTT, jitter, last RTT, and a graph of recent replies. Search matches the host and resolved IP. Filters show all results, problem results, or a specific status.

Statuses:

| Status | Meaning |
|---|---|
| `OK` | Replies were received for all planned probes |
| `PARTIAL` | The check completed and some replies were received |
| `UNAVAILABLE` | No probe received a successful reply |
| `DNS_ERROR` | The name did not resolve, no address of the selected family was found, the DNS timeout elapsed, or the resolver was busy |
| `NETWORK_ERROR` | The check ended with a network error before all probes were completed |
| `INVALID` | The address failed validation |
| `CANCELLED` | The check was stopped before completion; statistics already collected are retained |
| `PENDING` / `RUNNING` | The check is waiting to start / is running |

Loss is calculated as `(sent − received) / sent × 100%`. RTT is the time to a successful reply. PingChecker's jitter is the average absolute change between consecutive successful RTT values; lost probes are skipped in this calculation. This is not the smoothed RFC 3550 metric. Windows ICMP RTT has integer-millisecond precision because of the system API; TCP RTT is measured with a local timer at fractional precision.

## 6. Run history

Select **History…** to open saved runs. Select a run in the upper table to see its results below. You can refresh the list, export a summary or per-probe details, delete a run from its context menu, or clear all history (with confirmation).

History stores per-host aggregates and, when available, individual probe records. On application startup, unfinished runs may be marked as interrupted. If the data directory is not writable, checks continue without history; detailed export is unavailable in that case.

Default paths:

- Windows: `%APPDATA%\PingChecker` (usually `%APPDATA%` points to `AppData\Roaming`);
- other platforms: `~/.local/share/PingChecker`.

The directory contains `config.json` and `history.db` (SQLite). Default settings are not written on first launch: `config.json` is created after explicitly saving settings. Do not remove the database or its SQLite support files while the application is running.

## 7. Export

### Export from the current run

The **Export** button becomes available after a run starts and offers:

| Type | CSV | JSON | XLSX |
|---|:---:|:---:|:---:|
| Per-host summary | Yes | Yes | Yes |
| Per-probe details | Yes | — | Yes |

CSV contains summary results and English headers, is written as UTF-8 with BOM, and uses the selected delimiter. JSON contains the UTC export time, a total count, and a `results` array. XLSX stores numeric values as numbers and can visually highlight RTT values above the configured threshold.

The detailed report contains one row per probe: host, resolved IP, sequence number, outcome (`REPLY`, `TIMEOUT`, `ERROR`, etc.), RTT, and error type. Detailed data for the current run is available only when history is enabled and its storage is available. In the history window, details are available when they were saved.

Install the GUI extra for XLSX: `python -m pip install -e ".[gui]"`. The CLI exports summary CSV or JSON using `--output`; batch XLSX and per-probe CLI exports are not implemented.

## 8. Command-line interface (CLI)

Run the CLI with `python -m pingchecker.app.main` or directly with `python -m pingchecker.app.cli`. Supply hosts as positional arguments or load them with `--input`; if both are provided, the file is used.

### Examples

```sh
# ICMP: four probes per host with defaults (Windows)
python -m pingchecker.app.main 1.1.1.1 8.8.8.8

# TCP on port 443, two probes, one concurrent host
python -m pingchecker.app.main --probe tcp --tcp-port 443 \
  --count 2 --workers 1 example.com

# Import TXT/CSV and write a JSON summary
python -m pingchecker.app.main --input hosts.csv \
  --format json --output results.json

# ICMP with TCP fallback on permission failure; a port is required
python -m pingchecker.app.main --tcp-fallback --tcp-port 443 1.1.1.1

# Do not save history; return 1 for unreachable hosts
python -m pingchecker.app.main --no-history --fail-on-unreachable 1.1.1.1
```

### All options

| Option | Value / default | Purpose |
|---|---|---|
| `ADDRESS [ADDRESS ...]` | — | Hosts supplied directly on the command line |
| `--input FILE`, `-i FILE` | — | TXT or CSV input file |
| `--output FILE`, `-o FILE` | — | Export summary; `.json` or `.csv` in the filename selects the format, otherwise `--format` is used |
| `--format csv\|json` | `csv` | Export format |
| `--csv-delimiter ,\|;` | `,` | Summary CSV delimiter |
| `--no-dedup` | Off | Keep duplicate entries in the input list |
| `--probe icmp\|tcp` | `icmp` | Probe protocol |
| `--count N`, `-c N` | `4` | Probes per host; 1–1000 |
| `--interval MS` | `1000` | Interval between probes, ms; 10–60000 |
| `--timeout MS` | `1000` | Timeout per probe, ms; 10–60000 |
| `--workers N` | `10` | Concurrent hosts; 1–20 |
| `--size B` | `32` | ICMP packet size, bytes; 0–65500 |
| `--ttl N` | Not set | ICMP TTL; 1–255 |
| `--dont-fragment` | Off | Don't Fragment flag, ICMP only |
| `--tcp-port PORT` | Not set | TCP port; required with `--probe tcp` and `--tcp-fallback` |
| `--tcp-fallback` | Off | Use TCP with `--tcp-port` when ICMP permissions are denied; not used for ordinary timeouts |
| `-4` | Auto | Restrict resolution/checks to IPv4 |
| `-6` | Auto | Restrict resolution/checks to IPv6 |
| `--no-history` | Off | Do not write the run to the history database |
| `--portable` | Off | Use a `data` subdirectory next to the application root |
| `--data-dir DIR` | System data directory | Set the data directory; takes precedence over `--portable` |
| `--fail-on-unreachable` | Off | Return exit code 1 for `UNAVAILABLE`, `DNS_ERROR`, or `NETWORK_ERROR` |
| `--help`, `-h` | — | Show argparse help |

`--size`, `--ttl`, and `--dont-fragment` apply only to ICMP. For TCP, specify `--probe tcp` and `--tcp-port PORT`. Do not pass `--tcp-fallback` with `--probe tcp`: this combination is invalid and argument validation exits with code 2. ICMP fallback is available only on Windows and only when system permissions are denied.

The CLI prints a progress line to stderr and a summary table to stdout. Status colors are enabled only in an ANSI-capable terminal. CLI CSV/JSON exports are summaries; XLSX is available only in the GUI.

### Exit codes

| Code | Meaning |
|---:|---|
| `0` | The check completed; this does not mean every host replied |
| `1` | A result has `UNAVAILABLE`, `DNS_ERROR`, or `NETWORK_ERROR`, and `--fail-on-unreachable` was set |
| `2` | Invalid arguments, input file, or probe parameters |
| `3` | Backend unavailable, for example ICMP is not implemented for the current OS or the system API is unavailable |
| `130` | The check was interrupted with Ctrl+C |

Without `--fail-on-unreachable`, unreachable hosts alone do not change exit code `0`. Invalid addresses are shown with `INVALID`; this status is not among those that trigger exit code `1`.

## 9. Settings and data files

The GUI saves settings in `config.json` inside the data directory. Configuration fields include language, theme, protocol, IP family, probe parameters, deduplication, DNS timeout, high RTT threshold, CSV format/delimiter, and history limits. Invalid values are replaced with defaults when loaded. In addition to the GUI fields, configuration contains `max_history_runs` (default 50, range 1–500), `max_db_size_mb` (1024, range 100–102400), and `default_export_format` (`csv`). The last field is stored and validated, but the current GUI selects export formats from its menu, so this field does not change the menu's default format.

The CLI uses the system data directory unless `--data-dir` or `--portable` is supplied. `--data-dir` sets the directory directly and takes precedence. `--portable` uses `<application root>/data` (for a packaged application, the root would be the executable's directory; the project currently has no packaged build). `--no-history` disables history creation/writes regardless of the data directory.

## 10. Troubleshooting and known limitations

- **“ICMP backend for this OS has not been implemented”**: select TCP (`--probe tcp` and a port) or run the application on Windows. This is a current implementation limitation, not a missing package.
- **ICMP reports a permission error**: check Windows/network policy. Enable TCP fallback and specify a port in the GUI or CLI; fallback occurs only when ICMP permission is denied, not on timeout.
- **TCP reports an error for a host that answers ICMP**: the selected TCP port may be closed or the connection may be blocked. TCP checks a specific port.
- **A name is shown as `DNS_ERROR`**: check DNS, the selected IP family, and DNS timeout; try IPv4/IPv6 or the IP address directly.
- **XLSX export fails**: install dependencies with `python -m pip install -e ".[gui]"` in the active environment.
- **History is unavailable**: check write permissions and free space in the data directory. Checks can continue without history.
- **CSV columns are parsed incorrectly**: the importer detects comma or semicolon; check the delimiter and the source file's header/first column.
- **Large list**: more than 1000 hosts triggers a warning but is not a hard limit; account for network load and the selected timeout/interval/workers.

Packaged installers, an ICMP backend for macOS/Linux, and CLI XLSX export are not present in the current code.
