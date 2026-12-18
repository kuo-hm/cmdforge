#!/usr/bin/env python3
"""CmdForge CLI and GUI launcher."""

from __future__ import annotations

import os
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from cmdforge import __version__
from cmdforge.runner import exec_pane, run_command_spec
from cmdforge.shims import sync_shims
from cmdforge.storage import load_config


def _print_help() -> None:
    print(
        f"CmdForge {__version__} — Global command & multi-terminal manager\n\n"
        "Usage:\n"
        "  cmdforge                  Open the CmdForge desktop app\n"
        "  cmdforge run <name> ...   Run a configured command (passing extra args)\n"
        "  cmdforge list             List all configured commands\n"
        "  cmdforge sync             Resync global shims in bin_dir\n"
        "  cmdforge --help           Show this help message\n"
    )


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)

    if not args:
        from cmdforge.ui.app import launch_gui

        return launch_gui()

    cmd = args[0]

    if cmd in ("-h", "--help", "help"):
        _print_help()
        return 0

    if cmd in ("-v", "--version"):
        print(f"cmdforge {__version__}")
        return 0

    if cmd == "run":
        if len(args) < 2:
            print("Usage: cmdforge run <name> [args...]", file=sys.stderr)
            return 2
        name = args[1]
        extra = args[2:]
        if extra and extra[0] == "--":
            extra = extra[1:]
        config = load_config()
        return run_command_spec(config, name, extra_args=extra)

    if cmd == "_exec-pane":
        if len(args) < 3:
            print("Usage: cmdforge _exec-pane <name> <index> [-- args...]", file=sys.stderr)
            return 2
        name = args[1]
        try:
            pane_index = int(args[2])
        except ValueError:
            print(f"Invalid pane index: {args[2]}", file=sys.stderr)
            return 2
        extra = args[3:]
        if extra and extra[0] == "--":
            extra = extra[1:]
        config = load_config()
        return exec_pane(config, name, pane_index, extra_args=extra)

    if cmd == "list":
        config = load_config()
        if not config.commands:
            print("No commands configured yet. Run 'cmdforge' to add one.")
            return 0
        for name in sorted(config.commands):
            spec = config.commands[name]
            count = len(spec.terminals)
            term_word = "terminal" if count == 1 else "terminals"
            desc = f" — {spec.description}" if spec.description else ""
            print(f"{name} ({count} {term_word}){desc}")
        return 0

    if cmd == "sync":
        config = load_config()
        synced, removed = sync_shims(config)
        print(
            f"Synced {len(synced)} shim(s), removed {len(removed)} stale shim(s) in "
            f"{os.path.expanduser(config.settings.bin_dir)}."
        )
        return 0

    print(f"Unknown subcommand: {cmd}", file=sys.stderr)
    _print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
