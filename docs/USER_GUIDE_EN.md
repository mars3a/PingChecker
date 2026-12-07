# PingChecker - User Guide

**Language:** [Russian](USER_GUIDE_RU.md) · [English README](../README_EN.md)

This guide describes the current PingChecker implementation, not planned features. PingChecker accepts lists of IP addresses and host names, runs ICMP Echo or TCP connection checks, displays statistics, and stores results. The ICMP backend is implemented only for Windows; the TCP backend works on Windows, Linux, and macOS.

## 1. Requirements and installation

- Python 3.11 or newer.
- PySide6 is required for the graphical interface.
- openpyxl is required for XLSX export.
- The CLI uses the standard library for CSV/JSON; openpyxl is required for XLSX export.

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

Installing with `pip` adds the package to the Python environment in editable mode.

### Windows builds

Install PyInstaller with the GUI dependencies to build a portable folder containing the GUI and CLI:

```powershell
python -m pip install -e ".[gui,windows-build]"
.\scripts\build_windows.ps1 -SkipInstaller
```

The script creates `dist\portable\PingChecker`: `PingChecker.exe` launches the GUI and `pingchecker-cli.exe` launches the CLI. The portable GUI stores data in a `data` subdirectory beside the application. To create an installer, install Inno Setup 6 and run `.\scripts\build_windows.ps1` without `-SkipInstaller`; the installer is written to `dist\installer`. The installed application stores data in the standard `%APPDATA%\PingChecker` location.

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

Blank lines and lines beginning with `#` or `--` after optional whitespace are ignored as comments. This applies to manual entry, pasted text, and TXT/CSV imports. Invalid addresses are retained in the table with the `INVALID` status. Unsupported entries include CIDR/subnets, address ranges, shortened numeric IPv4 forms such as `1.2.3`, IPv4 `0.0.0.0` and `255.255.255.255`, and unspecified or multicast addresses.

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

### Result columns and how values are obtained

| Column | Meaning and source |
|---|---|
| **Host** | The original address string from the editor/file. DNS lookup uses the normalized name, while the table preserves the spelling entered by the user. |
| **Resolved IP** | The concrete IPv4/IPv6 address selected for probing. For a literal IP, it is that address; for a name, it is the DNS result filtered by the selected family. In Auto mode, the first IPv4 candidate is selected when available, otherwise the first IPv6 candidate. The field is blank if resolution fails. |
| **Status** | The host check state, from `PENDING`/`RUNNING` to a final status below. It depends on DNS resolution, successful replies, completion of all planned probes, and cancellation. |
| **Sent** | Number of recorded probe outcomes: a successful reply, timeout, or backend error. It is not simply the planned count. A `CANCELLED` outcome is not counted, so after stopping this may be less than `count`; DNS failures leave it at zero. |
| **Received** | Number of probes that produced a successful reply (`REPLY`). For TCP, this means a successful connection to the selected port, not an application-protocol response. Timeouts and errors, including TCP connection refusal, are not included. |
| **Loss** | Share of recorded probes without a successful reply: `(Sent - Received) / Sent × 100%`. Timeouts and `ERROR` outcomes count as losses. When `Sent = 0`, the percentage is undefined: the GUI shows `—`, CSV leaves the cell empty, and JSON writes `null`. |
| **Min RTT** | Minimum RTT among successful replies. |
| **Avg RTT** | Mean successful RTT: the sum of successful reply times divided by `Received`. |
| **Max RTT** | Maximum RTT among successful replies. |
| **Jitter** | Mean absolute change between consecutive successful RTT values: sum `abs(current RTT - previous successful RTT)` divided by the number of such pairs. Lost probes are skipped, so successful replies on either side of a loss are compared. With one successful reply, jitter is `0`; with no successful replies, it is undefined. This is not the smoothed RFC 3550 metric. |
| **Last RTT** | RTT of the most recent successful reply, not necessarily the most recent attempt. If the last attempt timed out or failed, this remains the earlier successful RTT. |
| **Graph** | The latest up to 50 recorded probes in execution order. Successful RTTs are connected by a line; timeouts and errors are red ticks that break the line. A cancelled probe is not added. The vertical scale adjusts automatically to the maximum RTT in the displayed window, with a 1 ms minimum. |

All RTT statistics use successful replies only. If there are no successful replies, Min/Avg/Max/Jitter/Last are undefined: the GUI shows `—`, CSV cells are empty, and JSON RTT/jitter values are `null`. Display rounding varies by output: the GUI shows RTT and loss to one decimal place; CSV uses one decimal place; JSON rounds `loss_pct` to 2 and `rtt_avg_ms`/`jitter_ms` to 3 decimal places.

Statuses:

| Status | Meaning |
|---|---|
| `OK` | All planned probes completed, and each produced a successful reply (`Received = Sent`). |
| `PARTIAL` | All planned probes completed, but the number of successful replies was greater than zero and less than `Sent`. |
| `UNAVAILABLE` | All planned probes completed without a successful reply (`Received = 0`). Backend errors and timeouts are unsuccessful outcomes. |
| `DNS_ERROR` | The DNS name did not resolve, DNS lookup failed/timed out, or no address was found for the selected family. Probes are usually not sent, so `Sent = 0`. |
| `NETWORK_ERROR` | The check ended unexpectedly before all planned probes completed; counters and RTT values already collected are retained. |
| `INVALID` | The address string failed validation or does not match the explicitly selected IP family. No probes are sent. |
| `CANCELLED` | The check was stopped before all planned probes completed; recorded results remain in the statistics. A cancelled in-flight probe does not increase `Sent`. |
| `PENDING` / `RUNNING` | The check is waiting to start / is running |
| `DUPLICATE` | This status exists in the enum but is not assigned by the current scheduler. Duplicates are removed before probing by default; when deduplication is disabled, identical lines remain separate results and are checked sequentially. |

The counter-based final status is assigned after all planned probes finish: `Received = Sent` gives `OK`, zero replies gives `UNAVAILABLE`, and any other result gives `PARTIAL`. If a run stops early, it becomes `CANCELLED` (or `NETWORK_ERROR` if it ended unexpectedly). `DNS_ERROR`/`INVALID` are set before probes are sent. If all planned results have already arrived, a later cancellation does not change the derived final status. An individual probe error (`ERROR`, such as `connection_refused` or `ttl_expired`) increments `Sent` but not `Received` and is retained as the row's error tooltip.

Windows ICMP RTT has integer-millisecond precision because of the system API; TCP RTT is measured with a local timer at fractional precision.

## 6. Run history

Select **History…** to open saved runs. Select a run in the upper table to see its results below. Rechecking a host updates its result and probe details in the existing run record; it does not create another history entry. To start a separate full run for every host in a saved entry, right-click it and select **Run again**. The original host strings and saved parameters are restored, and the result is stored as a new entry without replacing the old results or using the application's current settings. Entries with corrupt or unavailable legacy configuration are rejected with an error. The context menu can also delete a run; you can refresh the list, export a summary or per-probe details, or clear all history (with confirmation).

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

The CLI `--output` option exports summaries as CSV, JSON, or XLSX; install the `gui` extra for XLSX (`python -m pip install -e ".[gui]"`). Add `--details` with `--output` to export per-probe rows as CSV or XLSX. Details are collected in memory, so this works even when history is disabled. A `.csv`, `.json`, or `.xlsx` filename extension selects the format; otherwise `--format` is used. JSON is not supported with `--details`.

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

# Export per-probe rows as CSV or XLSX
python -m pingchecker.app.main 1.1.1.1 --count 4 --details --output probes.xlsx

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
| `--output FILE`, `-o FILE` | — | Export; `.csv`, `.json`, or `.xlsx` in the filename selects the format, otherwise `--format` is used |
| `--format csv\|json\|xlsx` | `csv` | Export format |
| `--details` | Off | Export individual probes instead of the summary; requires `--output`, supports CSV/XLSX |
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

The CLI prints a progress line to stderr and a summary table to stdout. Status colors are enabled only in an ANSI-capable terminal. By default, the CLI exports a summary; `--details` switches to per-probe rows. XLSX summary export requires `openpyxl`.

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

Building the installer requires Inno Setup 6. An ICMP backend for Linux/macOS is not implemented.
