"""GUI entry point used by the Windows portable and installer builds."""

from __future__ import annotations

import sys
from pathlib import Path

from pingchecker.storage.database import default_data_dir
from pingchecker.ui.main_window import run_gui


def main() -> None:
    data_dir = None
    if getattr(sys, "frozen", False):
        app_root = Path(sys.executable).resolve().parent
        if (app_root / ".portable").is_file():
            data_dir = default_data_dir(app_root)
    raise SystemExit(run_gui(data_dir=data_dir))


if __name__ == "__main__":
    main()
