"""Точка входа: без аргументов (или с --gui) запускается GUI, иначе CLI."""

from __future__ import annotations

import sys


def main() -> None:
    args = sys.argv[1:]
    if not args or args == ["--gui"]:
        from ..ui.main_window import run_gui
        sys.exit(run_gui())
    from .cli import main as cli_main
    sys.exit(cli_main([a for a in args if a != "--gui"]))


if __name__ == "__main__":
    main()