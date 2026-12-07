# PingChecker - English

**Language:** [Russian](README_RU.md) · **Full user guide:** [Read the guide](docs/USER_GUIDE_EN.md)

**About:** [About PingChecker](ABOUT.md) · **License:** [MIT](LICENSE)

PingChecker is an application for batch checking the availability of IPv4/IPv6 addresses and DNS names. It displays host status, packet loss, latency, and a graph of recent replies; keeps a run history; and exports results.

### Features

- **ICMP Echo** through the Windows system API: IPv4 and IPv6. An ICMP backend for Linux and macOS has not been implemented.
- **TCP connect** to a specified port: works on Windows, Linux, and macOS. This checks a connection to a port, not ICMP ping; a closed port can fail even when the host is reachable.
- PySide6 GUI (Russian/English, light/dark/system themes) and batch CLI.
- Manual address entry, clipboard paste, TXT/CSV import, and result filtering and search.
- Lines beginning with `#` or `--` (after optional whitespace) are ignored as comments.
- Run history with per-probe details; host rechecks update the current record, while **Run again** in a history entry's context menu starts all its hosts with the saved parameters in a new record.
- Summary exports to CSV/JSON/XLSX and detailed CSV/XLSX exports in both the GUI and CLI.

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

### Windows builds

Build the portable GUI and CLI folder on Windows with Python 3.11+, PySide6, openpyxl, and PyInstaller:

```powershell
python -m pip install -e ".[gui,windows-build]"
.\scripts\build_windows.ps1 -SkipInstaller
```

To also create the installer, install Inno Setup 6 and run the script without `-SkipInstaller`. The portable build is written to `dist\portable\PingChecker`; the installer is written to `dist\installer`.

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

# CLI: detailed results in XLSX
python -m pingchecker.app.main 1.1.1.1 --details --output details.xlsx
```

Starting without arguments opens the GUI. When CLI arguments are provided, the CLI runs; use `python -m pingchecker.app.main --help` for all options.

### Technology and development

The application uses the Python standard library; PySide6 and openpyxl are optional GUI/XLSX dependencies. Run tests from the repository root:

```powershell
python -m pip install -e ".[dev,gui]"
python -m pytest
```

### Limitations

- ICMP is implemented only for Windows. On Linux/macOS, use TCP (including through the CLI).
- TCP tests a connection to a specific port, not general host reachability.
- Building the installer requires Inno Setup 6; Linux ICMP is not implemented.
- Lists with more than 1000 addresses produce a warning but are not rejected.
