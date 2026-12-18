"""Command execution and multi-terminal dispatching."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys

from cmdforge.models import AppConfig, TerminalPane
from cmdforge.params import format_command_help, resolve_command_execution
from cmdforge.terminals import (
    build_kitty_tab_argv,
    build_konsole_tab_argv,
    build_launch_argv,
    build_tmux_tab_argv,
    launch_kitty_tabbed_session,
    resolve_terminal,
)

CLI_SCRIPT_PATH = Path(__file__).resolve().parent.parent / "cmdforge_cli.py"
KNOWN_SHELLS = {"zsh", "bash", "fish", "sh", "dash", "ksh", "tcsh", "csh"}


def _close_parent_shell() -> bool:
    """Send SIGHUP to the parent interactive shell so the old terminal closes."""
    if not sys.stdin.isatty():
        return False
    ppid = os.getppid()
    if ppid <= 1:
        return False
    try:
        comm = Path(f"/proc/{ppid}/comm").read_text(encoding="utf-8").strip()
    except OSError:
        return False
    if comm not in KNOWN_SHELLS:
        return False
    try:
        os.kill(ppid, signal.SIGHUP)
        return True
    except OSError:
        return False


def resolve_working_dir(working_dir: str) -> tuple[str, str | None]:
    """Expand working_dir and verify it exists, falling back to $HOME with a warning."""
    raw = working_dir.strip()
    if not raw:
        return os.getcwd(), None
    expanded = os.path.expanduser(os.path.expandvars(raw))
    if os.path.isdir(expanded):
        return expanded, None
    fallback = os.path.expanduser("~")
    return fallback, f"[CmdForge] Warning: directory '{expanded}' not found; using '{fallback}'."


def build_self_argv() -> list[str]:
    """Return argv prefix to invoke cmdforge."""
    installed = Path("~/.local/bin/cmdforge").expanduser()
    if installed.is_file() and os.access(installed, os.X_OK):
        return [str(installed)]
    return [sys.executable, str(CLI_SCRIPT_PATH)]


def run_command_spec(
    config: AppConfig,
    name: str,
    extra_args: list[str] | None = None,
    from_gui: bool = False,
) -> int:
    """Run a configured command across its terminal panes."""
    spec = config.commands.get(name)
    if spec is None:
        print(f"[CmdForge] Error: command '{name}' not found.", file=sys.stderr)
        return 1

    effective_panes, _remaining, show_help = resolve_command_execution(spec, extra_args)
    if show_help and not from_gui:
        print(format_command_help(spec), end="")
        return 0

    if not effective_panes:
        print(f"[CmdForge] Command '{name}' has no terminals configured.", file=sys.stderr)
        return 1

    new_window_indices: list[int] = []
    current_indices: list[int] = []
    for idx, pane in enumerate(effective_panes):
        if from_gui or not pane.run_in_current:
            new_window_indices.append(idx)
        else:
            current_indices.append(idx)

    if new_window_indices:
        terminal = resolve_terminal(config.settings.default_terminal)
        self_argv = build_self_argv()
        for idx in new_window_indices:
            pane = effective_panes[idx]
            cwd, _ = resolve_working_dir(pane.working_dir)
            exec_argv = [*self_argv, "_exec-pane", name, str(idx)]
            if extra_args:
                exec_argv.extend(["--", *extra_args])
            launch_argv = build_launch_argv(
                terminal, pane.title or name, cwd, exec_argv
            )
            subprocess.Popen(
                launch_argv,
                start_new_session=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )

    if len(current_indices) == 1:
        return exec_pane(
            config,
            name,
            current_indices[0],
            extra_args=extra_args,
            in_current_terminal=True,
        )
    if len(current_indices) >= 2:
        return _run_panes_in_tabs(
            config, name, effective_panes, current_indices, extra_args
        )
    return 0


def _build_pane_exec_argv(
    self_argv: list[str], name: str, idx: int, extra_args: list[str] | None
) -> list[str]:
    exec_argv = [*self_argv, "_exec-pane", name, str(idx)]
    if extra_args:
        exec_argv.extend(["--", *extra_args])
    return exec_argv


def _run_panes_in_tabs(
    config: AppConfig,
    name: str,
    effective_panes: list[TerminalPane],
    current_indices: list[int],
    extra_args: list[str] | None,
) -> int:
    """Run 2+ current-terminal panes as tabs."""
    self_argv = build_self_argv()
    tab_specs: list[tuple[str, str, list[str]]] = []
    for idx in current_indices:
        pane = effective_panes[idx]
        cwd, _ = resolve_working_dir(pane.working_dir)
        exec_argv = _build_pane_exec_argv(self_argv, name, idx, extra_args)
        tab_specs.append((pane.title or name, cwd, exec_argv))

    # Case A: Inside Kitty
    if os.environ.get("KITTY_WINDOW_ID"):
        remote_ok = True
        for title, cwd, exec_argv in tab_specs[1:]:
            proc = subprocess.run(
                build_kitty_tab_argv(title, cwd, exec_argv),
                capture_output=True,
                text=True,
            )
            if proc.returncode != 0:
                remote_ok = False
                break

        if remote_ok:
            return exec_pane(
                config,
                name,
                current_indices[0],
                extra_args=extra_args,
                in_current_terminal=True,
            )

        launch_kitty_tabbed_session(tab_specs)
        _close_parent_shell()
        return 0

    # Case B: Inside tmux
    if os.environ.get("TMUX"):
        for title, cwd, exec_argv in tab_specs[1:]:
            subprocess.run(build_tmux_tab_argv(title, cwd, exec_argv))
        return exec_pane(
            config,
            name,
            current_indices[0],
            extra_args=extra_args,
            in_current_terminal=True,
        )

    # Case C: Inside Konsole
    if os.environ.get("KONSOLE_DBUS_SERVICE") or os.environ.get("KONSOLE_VERSION"):
        for _title, cwd, exec_argv in tab_specs[1:]:
            subprocess.Popen(
                build_konsole_tab_argv(cwd, exec_argv),
                start_new_session=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        return exec_pane(
            config,
            name,
            current_indices[0],
            extra_args=extra_args,
            in_current_terminal=True,
        )

    # Case D: Other terminals (e.g., Ghostty, Foot)
    if shutil.which("kitty"):
        launch_kitty_tabbed_session(tab_specs)
        _close_parent_shell()
        return 0

    terminal = resolve_terminal(config.settings.default_terminal)
    for title, cwd, exec_argv in tab_specs[1:]:
        launch_argv = build_launch_argv(terminal, title, cwd, exec_argv)
        subprocess.Popen(
            launch_argv,
            start_new_session=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    return exec_pane(
        config,
        name,
        current_indices[0],
        extra_args=extra_args,
        in_current_terminal=True,
    )


def exec_pane(
    config: AppConfig,
    name: str,
    pane_index: int,
    extra_args: list[str] | None = None,
    in_current_terminal: bool = False,
) -> int:
    """Execute a single terminal pane's commands and optionally keep the shell open."""
    spec = config.commands.get(name)
    if spec is None:
        print(f"[CmdForge] Error: command '{name}' not found.", file=sys.stderr)
        return 1

    effective_panes, remaining_args, _show_help = resolve_command_execution(
        spec, extra_args
    )
    if pane_index < 0 or pane_index >= len(effective_panes):
        print(
            f"[CmdForge] Error: terminal index {pane_index} out of range for '{name}'.",
            file=sys.stderr,
        )
        return 1

    pane = effective_panes[pane_index]
    cwd, warning = resolve_working_dir(pane.working_dir)
    if warning:
        print(warning, file=sys.stderr)
    os.chdir(cwd)

    shell = config.settings.default_shell or os.environ.get("SHELL", "/usr/bin/zsh")
    script = pane.commands.strip()
    exit_code = 0

    if script:
        cmd = [shell, "-i", "-c", pane.commands, "cmdforge", *remaining_args]
        try:
            completed = subprocess.run(cmd)
            exit_code = completed.returncode
        except KeyboardInterrupt:
            exit_code = 130

    if pane.keep_open and not in_current_terminal:
        label = pane.title or name
        print(
            f"\n[CmdForge] '{label}' finished (exit code {exit_code}). Interactive shell ready.\n",
            flush=True,
        )
        os.execvp(shell, [shell, "-i"])

    return exit_code
