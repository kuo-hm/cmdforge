"""Main application window for CmdForge."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk

from cmdforge.models import (
    AppConfig,
    CommandSpec,
    FlagRule,
    TerminalPane,
    validate_command_name,
)
from cmdforge.runner import run_command_spec
from cmdforge.shims import (
    check_name_conflict,
    remove_shim,
    resolve_bin_dir,
    sync_shims,
    write_shim,
)
from cmdforge.storage import load_config, save_config
from cmdforge.ui.flag_card import FlagCard
from cmdforge.ui.settings_dialog import SettingsDialog
from cmdforge.ui.terminal_card import TerminalCard


class CommandRow(Gtk.ListBoxRow):
    """Sidebar row representing a configured command."""

    def __init__(self, spec: CommandSpec) -> None:
        super().__init__()
        self.command_name = spec.name

        outer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        outer.set_margin_top(8)
        outer.set_margin_bottom(8)
        outer.set_margin_start(10)
        outer.set_margin_end(10)

        text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        text_box.set_hexpand(True)

        name_lbl = Gtk.Label(label=spec.name, xalign=0)
        name_lbl.add_css_class("monospace")
        name_lbl.add_css_class("heading")
        text_box.append(name_lbl)

        desc = spec.description.strip() or "No description"
        desc_lbl = Gtk.Label(label=desc, xalign=0)
        desc_lbl.add_css_class("dim-label")
        desc_lbl.add_css_class("caption")
        desc_lbl.set_ellipsize(3)  # PANGO_ELLIPSIZE_END
        text_box.append(desc_lbl)

        outer.append(text_box)

        count = len(spec.terminals)
        badge = Gtk.Label(label=f"{count} term" if count == 1 else f"{count} terms")
        badge.add_css_class("cmd-badge")
        badge.set_valign(Gtk.Align.CENTER)
        outer.append(badge)

        self.set_child(outer)


class MainWindow(Adw.ApplicationWindow):
    """Main CmdForge window with searchable sidebar and multi-terminal editor."""

    def __init__(self, app: Adw.Application) -> None:
        super().__init__(application=app, title="CmdForge")
        self.set_default_size(980, 680)

        self._config: AppConfig = load_config()
        self._editing_name: str | None = None
        self._is_new: bool = False
        self._dirty: bool = False
        self._suppress_dirty: bool = False
        self._terminal_cards: list[TerminalCard] = []
        self._flag_cards: list[FlagCard] = []

        self._toast_overlay = Adw.ToastOverlay()
        self.set_content(self._toast_overlay)

        self._split_view = Adw.NavigationSplitView()
        self._split_view.set_min_sidebar_width(250)
        self._split_view.set_max_sidebar_width(340)
        self._toast_overlay.set_child(self._split_view)

        self._build_sidebar()
        self._build_content()
        self._refresh_sidebar()

        if self._config.commands:
            first_name = sorted(self._config.commands)[0]
            self._load_command(first_name)
        else:
            self._content_stack.set_visible_child_name("empty")

    def _build_sidebar(self) -> None:
        toolbar_view = Adw.ToolbarView()

        header = Adw.HeaderBar()
        new_btn = Gtk.Button.new_from_icon_name("list-add-symbolic")
        new_btn.set_tooltip_text("New Command (Ctrl+N)")
        new_btn.connect("clicked", lambda _b: self.new_command())
        header.pack_start(new_btn)

        settings_btn = Gtk.Button.new_from_icon_name("emblem-system-symbolic")
        settings_btn.set_tooltip_text("Settings")
        settings_btn.connect("clicked", self._on_settings_clicked)
        header.pack_end(settings_btn)

        toolbar_view.add_top_bar(header)

        sidebar_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        sidebar_box.set_margin_top(6)
        sidebar_box.set_margin_bottom(6)
        sidebar_box.set_margin_start(8)
        sidebar_box.set_margin_end(8)

        self._search_entry = Gtk.SearchEntry()
        self._search_entry.set_placeholder_text("Filter commands…")
        self._search_entry.connect("search-changed", lambda _e: self._refresh_sidebar())
        sidebar_box.append(self._search_entry)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_vexpand(True)
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        self._list_box = Gtk.ListBox()
        self._list_box.add_css_class("navigation-sidebar")
        self._list_box.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self._list_box.connect("row-selected", self._on_row_selected)
        scrolled.set_child(self._list_box)
        sidebar_box.append(scrolled)

        toolbar_view.set_content(sidebar_box)
        nav_page = Adw.NavigationPage.new(toolbar_view, "Commands")
        self._split_view.set_sidebar(nav_page)

    def _build_content(self) -> None:
        self._content_stack = Gtk.Stack()
        self._content_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)

        # Empty state
        empty_page = Adw.StatusPage()
        empty_page.set_icon_name("utilities-terminal-symbolic")
        empty_page.set_title("Create Your First Global Command")
        empty_page.set_description(
            "Define commands like 'bkam' with working directories, shell steps, and multiple terminal windows."
        )
        cta_btn = Gtk.Button(label="New Command")
        cta_btn.add_css_class("suggested-action")
        cta_btn.add_css_class("pill")
        cta_btn.set_halign(Gtk.Align.CENTER)
        cta_btn.connect("clicked", lambda _b: self.new_command())
        empty_page.set_child(cta_btn)
        self._content_stack.add_named(empty_page, "empty")

        # Editor page
        editor_toolbar = Adw.ToolbarView()
        editor_header = Adw.HeaderBar()

        self._delete_btn = Gtk.Button.new_from_icon_name("user-trash-symbolic")
        self._delete_btn.add_css_class("destructive-action")
        self._delete_btn.set_tooltip_text("Delete Command")
        self._delete_btn.connect("clicked", self._on_delete_clicked)
        editor_header.pack_start(self._delete_btn)

        self._save_btn = Gtk.Button(label="Save")
        self._save_btn.add_css_class("suggested-action")
        self._save_btn.set_tooltip_text("Save & Register Global Command (Ctrl+S)")
        self._save_btn.connect("clicked", lambda _b: self.save_current_command())
        editor_header.pack_end(self._save_btn)

        self._run_btn = Gtk.Button(label="Run")
        self._run_btn.set_tooltip_text("Run Command Now")
        self._run_btn.connect("clicked", self._on_run_clicked)
        editor_header.pack_end(self._run_btn)

        editor_toolbar.add_top_bar(editor_header)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_vexpand(True)
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        clamp = Adw.Clamp()
        clamp.set_maximum_size(760)
        clamp.set_margin_top(16)
        clamp.set_margin_bottom(24)
        clamp.set_margin_start(16)
        clamp.set_margin_end(16)

        form_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)

        # Command metadata group
        meta_group = Adw.PreferencesGroup()
        meta_group.set_title("Command Details")

        self._name_row = Adw.EntryRow()
        self._name_row.set_title("Global Command Name (e.g. bkam)")
        self._name_row.connect("changed", self._on_name_changed)
        meta_group.add(self._name_row)

        self._desc_row = Adw.EntryRow()
        self._desc_row.set_title("Description (optional)")
        self._desc_row.connect("changed", lambda _r: self._mark_dirty())
        meta_group.add(self._desc_row)

        form_box.append(meta_group)

        self._validation_label = Gtk.Label(xalign=0)
        self._validation_label.set_wrap(True)
        self._validation_label.set_visible(False)
        form_box.append(self._validation_label)

        # Terminals section header
        term_header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        term_title = Gtk.Label(label="Terminals", xalign=0)
        term_title.add_css_class("title-4")
        term_title.set_hexpand(True)
        term_header.append(term_title)

        add_term_btn = Gtk.Button(label="+ Add Terminal")
        add_term_btn.connect("clicked", self._on_add_terminal_clicked)
        term_header.append(add_term_btn)
        form_box.append(term_header)

        self._terminals_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        form_box.append(self._terminals_box)

        # Parameters & Flags section
        flag_header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        flag_header.set_margin_top(6)
        flag_title = Gtk.Label(label="Parameters & Flags", xalign=0)
        flag_title.add_css_class("title-4")
        flag_title.set_hexpand(True)
        flag_header.append(flag_title)

        add_flag_btn = Gtk.Button(label="+ Add Flag")
        add_flag_btn.connect("clicked", self._on_add_flag_clicked)
        flag_header.append(add_flag_btn)

        add_flag_term_btn = Gtk.Button(label="+ Add Flag Terminal")
        add_flag_term_btn.set_tooltip_text(
            "Add a flag that opens another terminal window or tab"
        )
        add_flag_term_btn.connect("clicked", self._on_add_flag_terminal_clicked)
        flag_header.append(add_flag_term_btn)
        form_box.append(flag_header)

        flag_hint = Gtk.Label(
            label="Define flags like -u to append arguments, run extra commands, or open an extra terminal. Unmatched args pass through as $1, $@, or {{args}}.",
            xalign=0,
        )
        flag_hint.add_css_class("dim-label")
        flag_hint.add_css_class("caption")
        flag_hint.set_wrap(True)
        form_box.append(flag_hint)

        self._flags_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        form_box.append(self._flags_box)

        clamp.set_child(form_box)
        scrolled.set_child(clamp)
        editor_toolbar.set_content(scrolled)

        self._content_stack.add_named(editor_toolbar, "editor")

        nav_page = Adw.NavigationPage.new(self._content_stack, "Editor")
        self._split_view.set_content(nav_page)

    def _refresh_sidebar(self, select_name: str | None = None) -> None:
        while True:
            row = self._list_box.get_row_at_index(0)
            if row is None:
                break
            self._list_box.remove(row)

        query = self._search_entry.get_text().strip().lower()
        selected_row = None

        for name in sorted(self._config.commands):
            spec = self._config.commands[name]
            if query and query not in name.lower() and query not in spec.description.lower():
                continue
            row = CommandRow(spec)
            self._list_box.append(row)
            if name == select_name:
                selected_row = row

        if selected_row is not None:
            self._list_box.select_row(selected_row)

    def _on_row_selected(self, _listbox: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
        if isinstance(row, CommandRow):
            if row.command_name != self._editing_name or self._is_new:
                self._load_command(row.command_name)

    def new_command(self) -> None:
        """Open a blank command in the editor."""
        self._list_box.unselect_all()
        self._editing_name = None
        self._is_new = True
        self._suppress_dirty = True
        self._name_row.set_text("")
        self._desc_row.set_text("")
        self._set_terminal_cards(
            [
                TerminalPane(
                    title="Terminal 1",
                    working_dir="",
                    commands="",
                    keep_open=True,
                    run_in_current=True,
                )
            ]
        )
        self._set_flag_cards([])
        self._suppress_dirty = False
        self._dirty = True
        self._delete_btn.set_sensitive(False)
        self._content_stack.set_visible_child_name("editor")
        self._validate_name_live()
        self._name_row.grab_focus()

    def _load_command(self, name: str) -> None:
        spec = self._config.commands.get(name)
        if spec is None:
            return
        self._editing_name = name
        self._is_new = False
        self._suppress_dirty = True
        self._name_row.set_text(spec.name)
        self._desc_row.set_text(spec.description)
        panes = spec.terminals or [
            TerminalPane(title="Terminal 1", keep_open=True, run_in_current=True)
        ]
        self._set_terminal_cards(panes)
        self._set_flag_cards(spec.flags)
        self._suppress_dirty = False
        self._dirty = False
        self._delete_btn.set_sensitive(True)
        self._content_stack.set_visible_child_name("editor")
        self._validate_name_live()

    def _set_terminal_cards(self, panes: list[TerminalPane]) -> None:
        while True:
            child = self._terminals_box.get_first_child()
            if child is None:
                break
            self._terminals_box.remove(child)
        self._terminal_cards.clear()

        total = len(panes)
        for idx, pane in enumerate(panes):
            card = self._create_card(pane, idx, total)
            self._terminal_cards.append(card)
            self._terminals_box.append(card)
        self._sync_flag_terminal_counts()

    def _set_flag_cards(self, rules: list[FlagRule]) -> None:
        while True:
            child = self._flags_box.get_first_child()
            if child is None:
                break
            self._flags_box.remove(child)
        self._flag_cards.clear()

        for rule in rules:
            card = self._create_flag_card(rule)
            self._flag_cards.append(card)
            self._flags_box.append(card)

    def _create_flag_card(self, rule: FlagRule) -> FlagCard:
        return FlagCard(
            rule=rule,
            terminal_count=len(self._terminal_cards),
            get_parent_window=lambda: self,
            on_remove=self._remove_flag_card,
            on_changed=self._mark_dirty,
        )

    def _sync_flag_terminal_counts(self) -> None:
        count = len(self._terminal_cards)
        for card in self._flag_cards:
            card.set_terminal_count(count)

    def _on_add_flag_clicked(self, _button: Gtk.Button) -> None:
        card = self._create_flag_card(FlagRule())
        self._flag_cards.append(card)
        self._flags_box.append(card)
        self._mark_dirty()

    def _on_add_flag_terminal_clicked(self, _button: Gtk.Button) -> None:
        card = self._create_flag_card(
            FlagRule(action="extra_terminal", keep_open=True, run_in_current=False)
        )
        self._flag_cards.append(card)
        self._flags_box.append(card)
        self._mark_dirty()

    def _remove_flag_card(self, card: FlagCard) -> None:
        self._flag_cards.remove(card)
        self._flags_box.remove(card)
        self._mark_dirty()

    def _create_card(
        self, pane: TerminalPane, index: int, total: int
    ) -> TerminalCard:
        return TerminalCard(
            pane=pane,
            index=index,
            total=total,
            get_parent_window=lambda: self,
            on_move_up=self._move_card_up,
            on_move_down=self._move_card_down,
            on_remove=self._remove_card,
            on_changed=self._mark_dirty,
        )

    def _reindex_cards(self) -> None:
        total = len(self._terminal_cards)
        for idx, card in enumerate(self._terminal_cards):
            card.set_index(idx, total)

    def _on_add_terminal_clicked(self, _button: Gtk.Button) -> None:
        # When adding a 2nd terminal, switch the 1st from current-terminal to new window
        # so multi-terminal commands open separate Kitty windows out of the box.
        if len(self._terminal_cards) == 1 and self._terminal_cards[0].get_run_in_current():
            self._terminal_cards[0].set_run_in_current(False)

        idx = len(self._terminal_cards)
        pane = TerminalPane(
            title=f"Terminal {idx + 1}",
            working_dir="",
            commands="",
            keep_open=True,
            run_in_current=False,
        )
        card = self._create_card(pane, idx, idx + 1)
        self._terminal_cards.append(card)
        self._terminals_box.append(card)
        self._reindex_cards()
        self._sync_flag_terminal_counts()
        self._mark_dirty()

    def _move_card_up(self, card: TerminalCard) -> None:
        idx = self._terminal_cards.index(card)
        if idx <= 0:
            return
        panes = [c.to_pane() for c in self._terminal_cards]
        panes[idx - 1], panes[idx] = panes[idx], panes[idx - 1]
        self._set_terminal_cards(panes)
        self._mark_dirty()

    def _move_card_down(self, card: TerminalCard) -> None:
        idx = self._terminal_cards.index(card)
        if idx >= len(self._terminal_cards) - 1:
            return
        panes = [c.to_pane() for c in self._terminal_cards]
        panes[idx + 1], panes[idx] = panes[idx], panes[idx + 1]
        self._set_terminal_cards(panes)
        self._mark_dirty()

    def _remove_card(self, card: TerminalCard) -> None:
        if len(self._terminal_cards) <= 1:
            return
        self._terminal_cards.remove(card)
        self._terminals_box.remove(card)
        self._reindex_cards()
        self._sync_flag_terminal_counts()
        self._mark_dirty()

    def _mark_dirty(self) -> None:
        if not self._suppress_dirty:
            self._dirty = True

    def _on_name_changed(self, _row: Adw.EntryRow) -> None:
        self._mark_dirty()
        self._validate_name_live()

    def _validate_name_live(self) -> bool:
        name = self._name_row.get_text().strip()
        self._validation_label.remove_css_class("error-text")
        self._validation_label.remove_css_class("warning-text")

        if not name:
            self._validation_label.set_visible(False)
            self._save_btn.set_sensitive(False)
            return False

        ok, err = validate_command_name(name)
        if not ok:
            self._validation_label.set_text(err)
            self._validation_label.add_css_class("error-text")
            self._validation_label.set_visible(True)
            self._save_btn.set_sensitive(False)
            return False

        if name != self._editing_name and name in self._config.commands:
            self._validation_label.set_text(f"Command '{name}' already exists.")
            self._validation_label.add_css_class("error-text")
            self._validation_label.set_visible(True)
            self._save_btn.set_sensitive(False)
            return False

        blocking, warning = check_name_conflict(
            name, self._config.settings.bin_dir, old_name=self._editing_name
        )
        if blocking:
            self._validation_label.set_text(blocking)
            self._validation_label.add_css_class("error-text")
            self._validation_label.set_visible(True)
            self._save_btn.set_sensitive(False)
            return False

        if warning:
            self._validation_label.set_text(f"Note: {warning}")
            self._validation_label.add_css_class("warning-text")
            self._validation_label.set_visible(True)
        else:
            self._validation_label.set_visible(False)

        self._save_btn.set_sensitive(True)
        return True

    def save_current_command(self) -> bool:
        """Validate, persist to config.json, and update global shim."""
        if self._content_stack.get_visible_child_name() != "editor":
            return False
        if not self._validate_name_live():
            self._show_toast("Fix command name errors before saving.")
            return False

        name = self._name_row.get_text().strip()
        desc = self._desc_row.get_text().strip()
        panes = [card.to_pane() for card in self._terminal_cards]
        flags = [
            card.to_flag_rule()
            for card in self._flag_cards
            if card.to_flag_rule().flag.strip()
        ]

        if self._editing_name and self._editing_name != name:
            self._config.commands.pop(self._editing_name, None)
            remove_shim(self._editing_name, self._config.settings.bin_dir)

        self._config.commands[name] = CommandSpec(
            name=name,
            description=desc,
            terminals=panes,
            flags=flags,
        )

        save_config(self._config)
        shim_path = write_shim(name, self._config.settings.bin_dir)

        self._editing_name = name
        self._is_new = False
        self._dirty = False
        self._delete_btn.set_sensitive(True)
        self._refresh_sidebar(select_name=name)
        self._show_toast(f"Saved '{name}' → {shim_path}")
        return True

    def _on_run_clicked(self, _button: Gtk.Button) -> None:
        if self._dirty or self._is_new:
            if not self.save_current_command():
                return
        if not self._editing_name:
            return
        try:
            run_command_spec(self._config, self._editing_name, from_gui=True)
            self._show_toast(f"Launched '{self._editing_name}'")
        except Exception as exc:
            self._show_toast(f"Failed to run '{self._editing_name}': {exc}")

    def _on_delete_clicked(self, _button: Gtk.Button) -> None:
        if not self._editing_name:
            return
        dialog = Adw.AlertDialog()
        dialog.set_heading(f"Delete '{self._editing_name}'?")
        dialog.set_body(
            f"This removes '{self._editing_name}' and its global shim from "
            f"{resolve_bin_dir(self._config.settings.bin_dir)}."
        )
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("delete", "Delete")
        dialog.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")
        dialog.connect("response", self._on_delete_confirmed)
        dialog.present(self)

    def _on_delete_confirmed(self, _dialog: Adw.AlertDialog, response: str) -> None:
        if response != "delete" or not self._editing_name:
            return
        name = self._editing_name
        self._config.commands.pop(name, None)
        remove_shim(name, self._config.settings.bin_dir)
        save_config(self._config)

        self._editing_name = None
        self._is_new = False
        self._dirty = False
        self._refresh_sidebar()

        if self._config.commands:
            self._load_command(sorted(self._config.commands)[0])
        else:
            self._content_stack.set_visible_child_name("empty")
        self._show_toast(f"Deleted '{name}'")

    def _on_settings_clicked(self, _button: Gtk.Button) -> None:
        dialog = SettingsDialog(
            config=self._config,
            on_save_settings=lambda: save_config(self._config),
            on_resync_shims=lambda: sync_shims(self._config),
        )
        dialog.present(self)

    def _show_toast(self, message: str) -> None:
        self._toast_overlay.add_toast(Adw.Toast.new(message))
