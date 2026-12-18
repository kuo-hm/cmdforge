"""Reusable TerminalCard widget for configuring a single terminal pane."""

from __future__ import annotations

from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import GLib, Gtk

from cmdforge.models import TerminalPane


class TerminalCard(Gtk.Box):
    """Card widget for editing one terminal window/execution pane."""

    def __init__(
        self,
        pane: TerminalPane,
        index: int,
        total: int,
        get_parent_window: Callable[[], Gtk.Window],
        on_move_up: Callable[[TerminalCard], None],
        on_move_down: Callable[[TerminalCard], None],
        on_remove: Callable[[TerminalCard], None],
        on_changed: Callable[[], None],
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.add_css_class("card")
        self.add_css_class("terminal-card")
        self.set_margin_top(4)
        self.set_margin_bottom(4)

        self._get_parent_window = get_parent_window
        self._on_changed = on_changed

        # Header row
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._header_label = Gtk.Label(xalign=0)
        self._header_label.add_css_class("heading")
        self._header_label.set_hexpand(True)
        header.append(self._header_label)

        self._up_btn = Gtk.Button.new_from_icon_name("go-up-symbolic")
        self._up_btn.add_css_class("flat")
        self._up_btn.set_tooltip_text("Move terminal up")
        self._up_btn.connect("clicked", lambda _btn: on_move_up(self))
        header.append(self._up_btn)

        self._down_btn = Gtk.Button.new_from_icon_name("go-down-symbolic")
        self._down_btn.add_css_class("flat")
        self._down_btn.set_tooltip_text("Move terminal down")
        self._down_btn.connect("clicked", lambda _btn: on_move_down(self))
        header.append(self._down_btn)

        self._remove_btn = Gtk.Button.new_from_icon_name("user-trash-symbolic")
        self._remove_btn.add_css_class("flat")
        self._remove_btn.add_css_class("destructive-action")
        self._remove_btn.set_tooltip_text("Remove terminal")
        self._remove_btn.connect("clicked", lambda _btn: on_remove(self))
        header.append(self._remove_btn)

        self.append(header)

        # Title + Working directory grid
        grid = Gtk.Grid(column_spacing=10, row_spacing=8)

        title_lbl = Gtk.Label(label="Title", xalign=0)
        title_lbl.add_css_class("dim-label")
        grid.attach(title_lbl, 0, 0, 1, 1)

        self._title_entry = Gtk.Entry()
        self._title_entry.set_hexpand(True)
        self._title_entry.set_placeholder_text("e.g. Backend, Frontend, Logs")
        self._title_entry.set_text(pane.title)
        self._title_entry.connect("changed", lambda _w: self._on_changed())
        grid.attach(self._title_entry, 1, 0, 2, 1)

        dir_lbl = Gtk.Label(label="Working Dir", xalign=0)
        dir_lbl.add_css_class("dim-label")
        grid.attach(dir_lbl, 0, 1, 1, 1)

        self._dir_entry = Gtk.Entry()
        self._dir_entry.set_hexpand(True)
        self._dir_entry.set_placeholder_text("/etc/... or ~/projects/my-app (optional)")
        self._dir_entry.set_text(pane.working_dir)
        self._dir_entry.add_css_class("monospace")
        self._dir_entry.connect("changed", lambda _w: self._on_changed())
        grid.attach(self._dir_entry, 1, 1, 1, 1)

        browse_btn = Gtk.Button(label="Browse…")
        browse_btn.connect("clicked", self._on_browse_clicked)
        grid.attach(browse_btn, 2, 1, 1, 1)

        self.append(grid)

        # Commands multi-line editor
        cmd_lbl = Gtk.Label(label="Commands (one per line, or shell script)", xalign=0)
        cmd_lbl.add_css_class("dim-label")
        self.append(cmd_lbl)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_min_content_height(100)
        scrolled.set_propagate_natural_height(True)
        scrolled.set_has_frame(True)

        self._text_view = Gtk.TextView()
        self._text_view.set_monospace(True)
        self._text_view.add_css_class("terminal-editor")
        self._text_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self._text_view.set_top_margin(8)
        self._text_view.set_bottom_margin(8)
        self._text_view.set_left_margin(10)
        self._text_view.set_right_margin(10)
        self._buffer = self._text_view.get_buffer()
        self._buffer.set_text(pane.commands)
        self._buffer.connect("changed", lambda _b: self._on_changed())

        scrolled.set_child(self._text_view)
        self.append(scrolled)

        # Options row
        options_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=20)
        options_box.set_margin_top(2)

        cur_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        cur_tooltip = (
            "Run in current terminal (when enabled on 2+ terminals, opens them as tabs)"
        )
        cur_lbl = Gtk.Label(label="Run in current terminal")
        cur_lbl.set_tooltip_text(cur_tooltip)
        self._run_current_switch = Gtk.Switch()
        self._run_current_switch.set_valign(Gtk.Align.CENTER)
        self._run_current_switch.set_tooltip_text(cur_tooltip)
        self._run_current_switch.set_active(pane.run_in_current)
        self._run_current_switch.connect("notify::active", lambda _s, _p: self._on_changed())
        cur_box.append(cur_lbl)
        cur_box.append(self._run_current_switch)
        options_box.append(cur_box)

        keep_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        keep_lbl = Gtk.Label(label="Keep terminal open after exit")
        self._keep_open_switch = Gtk.Switch()
        self._keep_open_switch.set_valign(Gtk.Align.CENTER)
        self._keep_open_switch.set_active(pane.keep_open)
        self._keep_open_switch.connect("notify::active", lambda _s, _p: self._on_changed())
        keep_box.append(keep_lbl)
        keep_box.append(self._keep_open_switch)
        options_box.append(keep_box)

        self.append(options_box)
        self.set_index(index, total)

    def set_index(self, index: int, total: int) -> None:
        """Update header label and button sensitivity for position in list."""
        self._header_label.set_text(f"Terminal {index + 1}")
        self._up_btn.set_sensitive(index > 0)
        self._down_btn.set_sensitive(index < total - 1)
        self._remove_btn.set_sensitive(total > 1)

    def set_run_in_current(self, active: bool) -> None:
        self._run_current_switch.set_active(active)

    def get_run_in_current(self) -> bool:
        return self._run_current_switch.get_active()

    def to_pane(self) -> TerminalPane:
        start, end = self._buffer.get_bounds()
        commands = self._buffer.get_text(start, end, True)
        return TerminalPane(
            title=self._title_entry.get_text().strip() or "Terminal",
            working_dir=self._dir_entry.get_text().strip(),
            commands=commands,
            keep_open=self._keep_open_switch.get_active(),
            run_in_current=self._run_current_switch.get_active(),
        )

    def _on_browse_clicked(self, _button: Gtk.Button) -> None:
        dialog = Gtk.FileDialog()
        dialog.set_title("Select Working Directory")
        dialog.select_folder(self._get_parent_window(), None, self._on_folder_selected)

    def _on_folder_selected(self, dialog: Gtk.FileDialog, result) -> None:
        try:
            folder = dialog.select_folder_finish(result)
        except GLib.Error:
            return
        if folder is not None:
            path = folder.get_path()
            if path:
                self._dir_entry.set_text(path)
