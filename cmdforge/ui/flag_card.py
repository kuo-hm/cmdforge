"""Reusable FlagCard widget for configuring a parameter/flag rule."""

from __future__ import annotations

from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import GLib, Gtk

from cmdforge.models import FLAG_ACTIONS, FlagRule

ACTION_KEYS = list(FLAG_ACTIONS.keys())
ACTION_LABELS = list(FLAG_ACTIONS.values())


class FlagCard(Gtk.Box):
    """Card widget for editing a single CLI flag pass-through rule."""

    def __init__(
        self,
        rule: FlagRule,
        terminal_count: int,
        get_parent_window: Callable[[], Gtk.Window],
        on_remove: Callable[[FlagCard], None],
        on_changed: Callable[[], None],
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.add_css_class("card")
        self.add_css_class("terminal-card")
        self.set_margin_top(4)
        self.set_margin_bottom(4)

        self._get_parent_window = get_parent_window
        self._on_changed = on_changed
        self._target_terminal = rule.target_terminal
        self._was_extra = rule.action == "extra_terminal"

        # Header row
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        header_lbl = Gtk.Label(label="Flag Rule", xalign=0)
        header_lbl.add_css_class("heading")
        header_lbl.set_hexpand(True)
        header.append(header_lbl)

        remove_btn = Gtk.Button.new_from_icon_name("user-trash-symbolic")
        remove_btn.add_css_class("flat")
        remove_btn.add_css_class("destructive-action")
        remove_btn.set_tooltip_text("Remove flag rule")
        remove_btn.connect("clicked", lambda _b: on_remove(self))
        header.append(remove_btn)
        self.append(header)

        # Form grid
        grid = Gtk.Grid(column_spacing=10, row_spacing=8)

        flag_lbl = Gtk.Label(label="Flag(s)", xalign=0)
        flag_lbl.add_css_class("dim-label")
        grid.attach(flag_lbl, 0, 0, 1, 1)

        self._flag_entry = Gtk.Entry()
        self._flag_entry.set_hexpand(True)
        self._flag_entry.add_css_class("monospace")
        self._flag_entry.set_placeholder_text("-u, --update")
        self._flag_entry.set_text(rule.flag)
        self._flag_entry.connect("changed", lambda _w: self._on_changed())
        grid.attach(self._flag_entry, 1, 0, 2, 1)

        desc_lbl = Gtk.Label(label="Description", xalign=0)
        desc_lbl.add_css_class("dim-label")
        grid.attach(desc_lbl, 0, 1, 1, 1)

        self._desc_entry = Gtk.Entry()
        self._desc_entry.set_hexpand(True)
        self._desc_entry.set_placeholder_text("Optional help text / extra terminal title")
        self._desc_entry.set_text(rule.description)
        self._desc_entry.connect("changed", lambda _w: self._on_changed())
        grid.attach(self._desc_entry, 1, 1, 2, 1)

        action_lbl = Gtk.Label(label="Action", xalign=0)
        action_lbl.add_css_class("dim-label")
        grid.attach(action_lbl, 0, 2, 1, 1)

        self._action_dropdown = Gtk.DropDown.new_from_strings(ACTION_LABELS)
        self._action_dropdown.set_hexpand(True)
        if rule.action in ACTION_KEYS:
            self._action_dropdown.set_selected(ACTION_KEYS.index(rule.action))
        self._action_dropdown.connect("notify::selected", self._on_action_changed)
        grid.attach(self._action_dropdown, 1, 2, 2, 1)

        # Target terminal row (hidden for extra_terminal)
        self._target_lbl = Gtk.Label(label="Target", xalign=0)
        self._target_lbl.add_css_class("dim-label")
        grid.attach(self._target_lbl, 0, 3, 1, 1)

        self._target_dropdown = Gtk.DropDown.new_from_strings(["All terminals"])
        self._target_dropdown.set_hexpand(True)
        self._target_dropdown.connect("notify::selected", self._on_target_changed)
        grid.attach(self._target_dropdown, 1, 3, 2, 1)

        # Working dir row (only shown for extra_terminal)
        self._dir_lbl = Gtk.Label(label="Working Dir", xalign=0)
        self._dir_lbl.add_css_class("dim-label")
        grid.attach(self._dir_lbl, 0, 4, 1, 1)

        self._dir_entry = Gtk.Entry()
        self._dir_entry.set_hexpand(True)
        self._dir_entry.add_css_class("monospace")
        self._dir_entry.set_placeholder_text("Working directory for extra terminal")
        self._dir_entry.set_text(rule.working_dir)
        self._dir_entry.connect("changed", lambda _w: self._on_changed())
        grid.attach(self._dir_entry, 1, 4, 1, 1)

        self._browse_btn = Gtk.Button(label="Browse…")
        self._browse_btn.connect("clicked", self._on_browse_clicked)
        grid.attach(self._browse_btn, 2, 4, 1, 1)

        # Value / Command row (single-line for non-extra_terminal)
        self._val_lbl = Gtk.Label(label="Value / Cmd", xalign=0)
        self._val_lbl.add_css_class("dim-label")
        grid.attach(self._val_lbl, 0, 5, 1, 1)

        self._value_entry = Gtk.Entry()
        self._value_entry.set_hexpand(True)
        self._value_entry.add_css_class("monospace")
        self._value_entry.set_text(rule.value)
        self._value_entry.connect("changed", lambda _w: self._on_changed())
        grid.attach(self._value_entry, 1, 5, 2, 1)

        self.append(grid)

        # Multi-line command editor (shown for extra_terminal)
        self._cmd_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        cmd_lbl = Gtk.Label(label="Commands (runs in the extra terminal)", xalign=0)
        cmd_lbl.add_css_class("dim-label")
        self._cmd_box.append(cmd_lbl)

        cmd_scrolled = Gtk.ScrolledWindow()
        cmd_scrolled.set_min_content_height(90)
        cmd_scrolled.set_propagate_natural_height(True)
        cmd_scrolled.set_has_frame(True)

        self._cmd_view = Gtk.TextView()
        self._cmd_view.set_monospace(True)
        self._cmd_view.add_css_class("terminal-editor")
        self._cmd_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self._cmd_view.set_top_margin(8)
        self._cmd_view.set_bottom_margin(8)
        self._cmd_view.set_left_margin(10)
        self._cmd_view.set_right_margin(10)
        self._cmd_buffer = self._cmd_view.get_buffer()
        self._cmd_buffer.set_text(rule.value)
        self._cmd_buffer.connect("changed", lambda _b: self._on_changed())
        cmd_scrolled.set_child(self._cmd_view)
        self._cmd_box.append(cmd_scrolled)
        self.append(self._cmd_box)

        # Extra terminal options row
        self._extra_opts_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=20)
        cur_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        cur_tooltip = (
            "Open as a tab in the current terminal when 2+ terminals run in current terminal"
        )
        cur_lbl = Gtk.Label(label="Run in current terminal")
        cur_lbl.set_tooltip_text(cur_tooltip)
        self._run_current_switch = Gtk.Switch()
        self._run_current_switch.set_valign(Gtk.Align.CENTER)
        self._run_current_switch.set_tooltip_text(cur_tooltip)
        self._run_current_switch.set_active(rule.run_in_current)
        self._run_current_switch.connect(
            "notify::active", lambda _s, _p: self._on_changed()
        )
        cur_box.append(cur_lbl)
        cur_box.append(self._run_current_switch)
        self._extra_opts_box.append(cur_box)

        keep_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        keep_lbl = Gtk.Label(label="Keep terminal open after exit")
        self._keep_open_switch = Gtk.Switch()
        self._keep_open_switch.set_valign(Gtk.Align.CENTER)
        self._keep_open_switch.set_active(rule.keep_open)
        self._keep_open_switch.connect(
            "notify::active", lambda _s, _p: self._on_changed()
        )
        keep_box.append(keep_lbl)
        keep_box.append(self._keep_open_switch)
        self._extra_opts_box.append(keep_box)
        self.append(self._extra_opts_box)

        # Takes value switch row
        takes_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        takes_lbl = Gtk.Label(label="Takes a value")
        self._takes_value_switch = Gtk.Switch()
        self._takes_value_switch.set_valign(Gtk.Align.CENTER)
        self._takes_value_switch.set_active(rule.takes_value)
        self._takes_value_switch.connect(
            "notify::active", lambda _s, _p: self._on_changed()
        )
        hint_lbl = Gtk.Label(label="(e.g. -p 4000 → use {value})")
        hint_lbl.add_css_class("dim-label")
        hint_lbl.add_css_class("caption")

        takes_box.append(takes_lbl)
        takes_box.append(self._takes_value_switch)
        takes_box.append(hint_lbl)
        self.append(takes_box)

        self.set_terminal_count(terminal_count)
        self._sync_action_visibility()

    def _selected_action(self) -> str:
        idx = self._action_dropdown.get_selected()
        if 0 <= idx < len(ACTION_KEYS):
            return ACTION_KEYS[idx]
        return "append_args"

    def _on_action_changed(self, _dropdown: Gtk.DropDown, _pspec) -> None:
        self._sync_action_visibility()
        self._on_changed()

    def _on_target_changed(self, _dropdown: Gtk.DropDown, _pspec) -> None:
        idx = self._target_dropdown.get_selected()
        self._target_terminal = -1 if idx == 0 else idx - 1
        self._on_changed()

    def _sync_action_visibility(self) -> None:
        action = self._selected_action()
        is_extra = action == "extra_terminal"

        if is_extra != self._was_extra:
            if is_extra:
                self._cmd_buffer.set_text(self._value_entry.get_text())
            else:
                start, end = self._cmd_buffer.get_bounds()
                self._value_entry.set_text(self._cmd_buffer.get_text(start, end, True))
            self._was_extra = is_extra

        self._target_lbl.set_visible(not is_extra)
        self._target_dropdown.set_visible(not is_extra)

        self._dir_lbl.set_visible(is_extra)
        self._dir_entry.set_visible(is_extra)
        self._browse_btn.set_visible(is_extra)

        self._val_lbl.set_visible(not is_extra)
        self._value_entry.set_visible(not is_extra)
        self._cmd_box.set_visible(is_extra)
        self._extra_opts_box.set_visible(is_extra)

        if action == "append_args":
            self._value_entry.set_placeholder_text("e.g. --update or --port={value}")
        else:
            self._value_entry.set_placeholder_text("e.g. git pull && yarn install")

    def set_terminal_count(self, count: int) -> None:
        """Update target terminal dropdown choices when terminal count changes."""
        items = ["All terminals"] + [f"Terminal {i + 1}" for i in range(max(1, count))]
        self._target_dropdown.set_model(Gtk.StringList.new(items))
        desired = 0 if self._target_terminal < 0 else self._target_terminal + 1
        if desired >= len(items):
            desired = 0
            self._target_terminal = -1
        self._target_dropdown.set_selected(desired)

    def to_flag_rule(self) -> FlagRule:
        action = self._selected_action()
        if action == "extra_terminal":
            start, end = self._cmd_buffer.get_bounds()
            value = self._cmd_buffer.get_text(start, end, True).strip()
        else:
            value = self._value_entry.get_text().strip()
        return FlagRule(
            flag=self._flag_entry.get_text().strip(),
            description=self._desc_entry.get_text().strip(),
            action=action,
            value=value,
            working_dir=self._dir_entry.get_text().strip(),
            target_terminal=self._target_terminal,
            takes_value=self._takes_value_switch.get_active(),
            run_in_current=self._run_current_switch.get_active(),
            keep_open=self._keep_open_switch.get_active(),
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
