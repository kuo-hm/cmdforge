"""Global executable shim management in ~/.local/bin."""

from __future__ import annotations

import os
from pathlib import Path
import shlex
import shutil
import sys

from cmdforge.models import AppConfig, validate_command_name

SHIM_MARKER = "# Managed by CmdForge"
CLI_PATH = Path(__file__).resolve().parent.parent / "cmdforge_cli.py"


def resolve_bin_dir(bin_dir: str) -> Path:
    """Expand user home and environment variables in bin_dir."""
    return Path(os.path.expandvars(bin_dir)).expanduser()


def is_bin_dir_in_path(bin_dir: str) -> bool:
    """Return True if the resolved bin_dir is present in PATH."""
    target = resolve_bin_dir(bin_dir).resolve()
    raw_path = os.environ.get("PATH", "")
    for entry in raw_path.split(os.pathsep):
        if not entry:
            continue
        try:
            if Path(os.path.expandvars(entry)).expanduser().resolve() == target:
                return True
        except OSError:
            continue
    return False


def is_managed_shim(path: Path) -> bool:
    """Return True if path is a regular file containing the CmdForge shim marker."""
    if not path.is_file():
        return False
    try:
        with path.open("rb") as handle:
            head = handle.read(512).decode("utf-8", errors="ignore")
        return SHIM_MARKER in head
    except OSError:
        return False


def check_name_conflict(
    name: str, bin_dir: str, old_name: str | None = None
) -> tuple[str | None, str | None]:
    """Check whether a command name conflicts with existing files or PATH binaries.

    Returns (blocking_error, warning).
    """
    del old_name  # Reserved for future context-aware checks
    resolved_dir = resolve_bin_dir(bin_dir)
    target = resolved_dir / name

    if target.exists() and not is_managed_shim(target):
        return (
            f"'{target}' already exists and is not managed by CmdForge.",
            None,
        )

    found = shutil.which(name)
    if found:
        try:
            found_resolved = Path(found).resolve()
            target_resolved = target.resolve()
        except OSError:
            found_resolved = Path(found)
            target_resolved = target
        if found_resolved != target_resolved:
            return None, f"Shadows existing command at {found}."

    return None, None


def get_cmdforge_exec_cmd() -> str:
    """Return the shell-ready command prefix to invoke cmdforge."""
    installed = Path("~/.local/bin/cmdforge").expanduser()
    if installed.is_file() and os.access(installed, os.X_OK):
        return shlex.quote(str(installed))
    return f"{shlex.quote(sys.executable)} {shlex.quote(str(CLI_PATH))}"


def write_shim(
    name: str, bin_dir: str, cmdforge_exec: str | None = None
) -> Path:
    """Create or update an executable shim for a CmdForge command."""
    ok, err = validate_command_name(name)
    if not ok:
        raise ValueError(err)

    blocking, _ = check_name_conflict(name, bin_dir)
    if blocking:
        raise FileExistsError(blocking)

    resolved_dir = resolve_bin_dir(bin_dir)
    resolved_dir.mkdir(parents=True, exist_ok=True)
    target = resolved_dir / name

    exec_cmd = cmdforge_exec if cmdforge_exec is not None else get_cmdforge_exec_cmd()
    content = (
        "#!/bin/sh\n"
        f"{SHIM_MARKER}\n"
        f'exec {exec_cmd} run {shlex.quote(name)} "$@"\n'
    )
    target.write_text(content, encoding="utf-8")
    os.chmod(target, 0o755)
    return target


def remove_shim(name: str, bin_dir: str) -> bool:
    """Remove a CmdForge-managed shim if present. Never removes unmanaged files."""
    target = resolve_bin_dir(bin_dir) / name
    if is_managed_shim(target):
        target.unlink()
        return True
    return False


def sync_shims(
    config: AppConfig, cmdforge_exec: str | None = None
) -> tuple[list[str], list[str]]:
    """Ensure all configured commands have shims and remove stale managed shims."""
    bin_dir = config.settings.bin_dir
    resolved_dir = resolve_bin_dir(bin_dir)
    resolved_dir.mkdir(parents=True, exist_ok=True)

    synced: list[str] = []
    removed: list[str] = []

    for name in sorted(config.commands):
        blocking, _ = check_name_conflict(name, bin_dir)
        if blocking:
            continue
        write_shim(name, bin_dir, cmdforge_exec=cmdforge_exec)
        synced.append(name)

    for entry in resolved_dir.iterdir():
        if entry.name not in config.commands and is_managed_shim(entry):
            entry.unlink()
            removed.append(entry.name)

    return synced, sorted(removed)
