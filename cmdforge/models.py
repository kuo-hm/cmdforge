"""Data models and validation for CmdForge."""

from __future__ import annotations

from dataclasses import dataclass, field
import os
import re
from typing import Any

COMMAND_NAME_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]*$")
RESERVED_NAMES = {"cmdforge"}

FLAG_ACTIONS: dict[str, str] = {
    "append_args": "Append to command",
    "prepend_cmd": "Run command before",
    "append_cmd": "Run command after",
    "extra_terminal": "Open extra terminal",
}


def validate_command_name(name: str) -> tuple[bool, str]:
    """Validate a global command name.

    Returns (True, "") when valid, or (False, reason) when invalid.
    """
    stripped = name.strip()
    if not stripped:
        return False, "Command name cannot be empty."
    if stripped != name:
        return False, "Command name cannot have leading or trailing whitespace."
    if stripped in RESERVED_NAMES:
        return False, f"'{stripped}' is reserved by CmdForge."
    if not COMMAND_NAME_RE.match(stripped):
        return (
            False,
            "Use only letters, numbers, '.', '_', or '-' (must start with a letter or number).",
        )
    return True, ""


@dataclass
class TerminalPane:
    """Represents a single terminal window/execution unit within a command."""

    title: str = "Terminal 1"
    working_dir: str = ""
    commands: str = ""
    keep_open: bool = True
    run_in_current: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "working_dir": self.working_dir,
            "commands": self.commands,
            "keep_open": self.keep_open,
            "run_in_current": self.run_in_current,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TerminalPane:
        return cls(
            title=str(data.get("title", "Terminal 1")),
            working_dir=str(data.get("working_dir", "")),
            commands=str(data.get("commands", "")),
            keep_open=bool(data.get("keep_open", True)),
            run_in_current=bool(data.get("run_in_current", False)),
        )


@dataclass
class FlagRule:
    """Defines a CLI flag/parameter rule for a CommandSpec."""

    flag: str = ""
    description: str = ""
    action: str = "append_args"
    value: str = ""
    working_dir: str = ""
    target_terminal: int = -1
    takes_value: bool = False
    run_in_current: bool = False
    keep_open: bool = True

    def match_tokens(self) -> list[str]:
        """Return individual flag tokens (splitting on commas or whitespace)."""
        return [tok for tok in re.split(r"[,\s]+", self.flag.strip()) if tok]

    def to_dict(self) -> dict[str, Any]:
        return {
            "flag": self.flag,
            "description": self.description,
            "action": self.action,
            "value": self.value,
            "working_dir": self.working_dir,
            "target_terminal": self.target_terminal,
            "takes_value": self.takes_value,
            "run_in_current": self.run_in_current,
            "keep_open": self.keep_open,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> FlagRule:
        action = str(data.get("action", "append_args"))
        if action not in FLAG_ACTIONS:
            action = "append_args"
        try:
            target = int(data.get("target_terminal", -1))
        except (TypeError, ValueError):
            target = -1
        return cls(
            flag=str(data.get("flag", "")),
            description=str(data.get("description", "")),
            action=action,
            value=str(data.get("value", "")),
            working_dir=str(data.get("working_dir", "")),
            target_terminal=target,
            takes_value=bool(data.get("takes_value", False)),
            run_in_current=bool(data.get("run_in_current", False)),
            keep_open=bool(data.get("keep_open", True)),
        )


@dataclass
class CommandSpec:
    """A named global command and its terminal panes."""

    name: str
    description: str = ""
    terminals: list[TerminalPane] = field(default_factory=list)
    flags: list[FlagRule] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "terminals": [pane.to_dict() for pane in self.terminals],
            "flags": [rule.to_dict() for rule in self.flags],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any], fallback_name: str = "") -> CommandSpec:
        raw_terminals = data.get("terminals", [])
        terminals = [
            TerminalPane.from_dict(item)
            for item in raw_terminals
            if isinstance(item, dict)
        ]
        raw_flags = data.get("flags", [])
        flags = [
            FlagRule.from_dict(item)
            for item in raw_flags
            if isinstance(item, dict)
        ]
        return cls(
            name=str(data.get("name", fallback_name)),
            description=str(data.get("description", "")),
            terminals=terminals,
            flags=flags,
        )


@dataclass
class AppSettings:
    """Global CmdForge settings."""

    default_terminal: str = "kitty"
    default_shell: str = field(
        default_factory=lambda: os.environ.get("SHELL", "/usr/bin/zsh")
    )
    bin_dir: str = "~/.local/bin"

    def to_dict(self) -> dict[str, Any]:
        return {
            "default_terminal": self.default_terminal,
            "default_shell": self.default_shell,
            "bin_dir": self.bin_dir,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AppSettings:
        default_shell = os.environ.get("SHELL", "/usr/bin/zsh")
        return cls(
            default_terminal=str(data.get("default_terminal", "kitty")),
            default_shell=str(data.get("default_shell", default_shell)) or default_shell,
            bin_dir=str(data.get("bin_dir", "~/.local/bin")) or "~/.local/bin",
        )


@dataclass
class AppConfig:
    """Top-level configuration persisted to config.json."""

    version: int = 1
    settings: AppSettings = field(default_factory=AppSettings)
    commands: dict[str, CommandSpec] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "settings": self.settings.to_dict(),
            "commands": {
                name: spec.to_dict() for name, spec in sorted(self.commands.items())
            },
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AppConfig:
        raw_settings = data.get("settings")
        settings = (
            AppSettings.from_dict(raw_settings)
            if isinstance(raw_settings, dict)
            else AppSettings()
        )
        raw_commands = data.get("commands")
        commands: dict[str, CommandSpec] = {}
        if isinstance(raw_commands, dict):
            for name, raw_spec in raw_commands.items():
                if isinstance(raw_spec, dict):
                    spec = CommandSpec.from_dict(raw_spec, fallback_name=str(name))
                    commands[spec.name] = spec
        return cls(
            version=int(data.get("version", 1)),
            settings=settings,
            commands=commands,
        )
