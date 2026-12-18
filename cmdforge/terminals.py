"""Terminal emulator detection and launch command builders."""

from __future__ import annotations

import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
from typing import Callable

TerminalBuilder = Callable[[str, str, list[str]], list[str]]

TERMINAL_DEFINITIONS: dict[str, tuple[str, TerminalBuilder]] = {
    "kitty": (
        "Kitty",
        lambda title, cwd, exec_argv: [
            "kitty",
            "--detach",
            "--title",
            title,
            "--directory",
            cwd,
            *exec_argv,
        ],
    ),
    "ghostty": (
        "Ghostty",
        lambda title, cwd, exec_argv: [
            "ghostty",
            f"--title={title}",
            f"--working-directory={cwd}",
            "-e",
            *exec_argv,
        ],
    ),
    "konsole": (
        "Konsole",
        lambda _title, cwd, exec_argv: [
            "konsole",
            "--workdir",
            cwd,
            "-e",
            *exec_argv,
        ],
    ),
    "foot": (
        "Foot",
        lambda title, cwd, exec_argv: [
            "foot",
            "--title",
            title,
            "--working-directory",
            cwd,
            *exec_argv,
        ],
    ),
    "alacritty": (
        "Alacritty",
        lambda title, cwd, exec_argv: [
            "alacritty",
            "--title",
            title,
            "--working-directory",
            cwd,
            "-e",
            *exec_argv,
        ],
    ),
}


def detect_installed_terminals() -> list[str]:
    """Return supported terminal IDs that are installed in PATH."""
    return [term for term in TERMINAL_DEFINITIONS if shutil.which(term)]


def resolve_terminal(preferred: str) -> str:
    """Return the preferred terminal if installed, otherwise the first available one."""
    if preferred in TERMINAL_DEFINITIONS and shutil.which(preferred):
        return preferred
    installed = detect_installed_terminals()
    if installed:
        return installed[0]
    raise RuntimeError(
        "No supported terminal emulator found (tried kitty, ghostty, konsole, foot, alacritty)."
    )


def _safe_cwd(working_dir: str) -> str:
    cwd = working_dir.strip() if working_dir else ""
    if not cwd or not os.path.isdir(cwd):
        return os.path.expanduser("~")
    return cwd


def build_launch_argv(
    terminal: str, title: str, working_dir: str, exec_argv: list[str]
) -> list[str]:
    """Build the argv list to spawn a detached terminal window running exec_argv."""
    if terminal not in TERMINAL_DEFINITIONS:
        raise ValueError(f"Unsupported terminal emulator: {terminal}")
    cwd = _safe_cwd(working_dir)
    _, builder = TERMINAL_DEFINITIONS[terminal]
    return builder(title or "CmdForge", cwd, exec_argv)


def build_kitty_tab_argv(
    title: str, working_dir: str, exec_argv: list[str]
) -> list[str]:
    """Build argv to open a new tab in the current Kitty window via remote control."""
    cmd = "kitten" if shutil.which("kitten") else "kitty"
    return [
        cmd,
        "@",
        "launch",
        "--type=tab",
        "--tab-title",
        title or "CmdForge",
        "--cwd",
        _safe_cwd(working_dir),
        *exec_argv,
    ]


def build_tmux_tab_argv(
    title: str, working_dir: str, exec_argv: list[str]
) -> list[str]:
    """Build argv to open a new tmux window (tab) in the current session."""
    return [
        "tmux",
        "new-window",
        "-n",
        title or "CmdForge",
        "-c",
        _safe_cwd(working_dir),
        *exec_argv,
    ]


def build_konsole_tab_argv(
    working_dir: str, exec_argv: list[str]
) -> list[str]:
    """Build argv to open a new tab in Konsole."""
    return [
        "konsole",
        "--new-tab",
        "--workdir",
        _safe_cwd(working_dir),
        "-e",
        *exec_argv,
    ]


def format_kitty_session(tabs: list[tuple[str, str, list[str]]]) -> str:
    """Build a Kitty --session file describing multiple tabs in one window."""
    blocks: list[str] = []
    for title, working_dir, exec_argv in tabs:
        safe_title = (title or "CmdForge").replace("\n", " ")
        cwd = _safe_cwd(working_dir)
        blocks.append(
            f"new_tab {safe_title}\n"
            f"cd {cwd}\n"
            f"launch {shlex.join(exec_argv)}"
        )
    return "\n\n".join(blocks) + "\n"


def launch_kitty_tabbed_session(
    tabs: list[tuple[str, str, list[str]]],
) -> Path:
    """Write a Kitty session file and launch a detached tabbed Kitty window."""
    cache_dir = (
        Path(os.environ.get("XDG_CACHE_HOME", "~/.cache")).expanduser() / "cmdforge"
    )
    cache_dir.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix="cmdforge-session-", suffix=".conf", dir=str(cache_dir)
    )
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(format_kitty_session(tabs))

    session_path = Path(tmp_name)
    subprocess.Popen(
        ["kitty", "--detach", "--session", str(session_path)],
        start_new_session=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return session_path
