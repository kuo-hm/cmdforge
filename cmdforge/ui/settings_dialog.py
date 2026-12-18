"""Preferences dialog for CmdForge."""

from __future__ import annotations

from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk

from cmdforge.models import AppConfig
from cmdforge.shims import is_bin_dir_in_path, resolve_bin_dir
from cmdforge.terminals import TERMINAL_DEFINITIONS, detect_installed_terminals


class SettingsDialog(Adw.PreferencesDialog):
    """Preferences dialog for terminal backend, shell, and global PATH sync."""

    def __init__(
        self,
        config: AppConfig,
        on_save_settings: Callable[[], None],
        on_resync_shims: Callable[[], tuple[list[str], list[str]]],
    ) -> None:
        super().__init__()
        self.set_title("Settings")
        self._config = config
        self._on_save_settings = on_save_settings
        self._on_resync_shims = on_resync_shims

        page = Adw.PreferencesPage()
        page.set_title("General")
        page.set_icon_name("emblem-system-symbolic")

        # Execution group
        exec_group = Adw.PreferencesGroup()
        exec_group.set_title("Execution")
        exec_group.set_description("Choose the default terminal emulator and shell.")

        installed = detect_installed_terminals()
        self._terminal_ids = list(installed)
        if (
            config.settings.default_terminal
            and config.settings.default_terminal not in self._terminal_ids
        ):
            self._terminal_ids.append(config.settings.default_terminal)
        if not self._terminal_ids:
            self._terminal_ids = list(TERMINAL_DEFINITIONS.keys())

        display_names = [
            TERMINAL_DEFINITIONS.get(tid, (tid.title(), None))[0]
            for tid in self._terminal_ids
        ]
        model = Gtk.StringList.new(display_names)

        self._term_row = Adw.ComboRow()
        self._term_row.set_title("Default Terminal")
        self._term_row.set_subtitle("Used when a command opens new terminal windows")
        self._term_row.set_model(model)
        if config.settings.default_terminal in self._terminal_ids:
            self._term_row.set_selected(
                self._terminal_ids.index(config.settings.default_terminal)
            )
        self._term_row.connect("notify::selected", self._on_terminal_changed)
        exec_group.add(self._term_row)

        self._shell_row = Adw.EntryRow()
        self._shell_row.set_title("Default Shell")
        self._shell_row.set_text(config.settings.default_shell)
        self._shell_row.connect("changed", self._on_shell_changed)
        exec_group.add(self._shell_row)

        page.add(exec_group)

        # Global PATH group
        path_group = Adw.PreferencesGroup()
        path_group.set_title("Global Commands")
        path_group.set_description(
            "CmdForge creates lightweight executable shims so commands run from any terminal."
        )

        resolved_bin = str(resolve_bin_dir(config.settings.bin_dir))
        in_path = is_bin_dir_in_path(config.settings.bin_dir)
        status_text = (
            f"{resolved_bin} (In $PATH)"
            if in_path
            else f"{resolved_bin} (Not in $PATH — add to your shell profile)"
        )

        bin_row = Adw.ActionRow()
        bin_row.set_title("Global Bin Directory")
        bin_row.set_subtitle(status_text)

        self._resync_btn = Gtk.Button(label="Resync Shims")
        self._resync_btn.set_valign(Gtk.Align.CENTER)
        self._resync_btn.connect("clicked", self._on_resync_clicked)
        bin_row.add_suffix(self._resync_btn)
        path_group.add(bin_row)

        page.add(path_group)
        self.add(page)

    def _on_terminal_changed(self, _row: Adw.ComboRow, _pspec) -> None:
        idx = self._term_row.get_selected()
        if 0 <= idx < len(self._terminal_ids):
            self._config.settings.default_terminal = self._terminal_ids[idx]
            self._on_save_settings()

    def _on_shell_changed(self, _row: Adw.EntryRow) -> None:
        val = self._shell_row.get_text().strip()
        if val:
            self._config.settings.default_shell = val
            self._on_save_settings()

    def _on_resync_clicked(self, _button: Gtk.Button) -> None:
        synced, removed = self._on_resync_shims()
        self.add_toast(
            Adw.Toast.new(
                f"Synced {len(synced)} shim(s), removed {len(removed)} stale shim(s)."
            )
        )
