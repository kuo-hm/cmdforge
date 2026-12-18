"""Adw.Application entrypoint for CmdForge."""

from __future__ import annotations

from pathlib import Path
import sys

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, Gtk

from cmdforge.ui.window import MainWindow

APP_CSS = b"""
.terminal-card {
    padding: 14px;
}
.terminal-editor {
    font-size: 13px;
}
.cmd-badge {
    font-size: 11px;
    padding: 2px 8px;
    border-radius: 999px;
    background-color: alpha(currentColor, 0.12);
}
.error-text {
    color: @error_color;
    font-size: 12px;
}
.warning-text {
    color: @warning_color;
    font-size: 12px;
}
"""


class CmdForgeApp(Adw.Application):
    """Main Libadwaita application."""

    def __init__(self) -> None:
        super().__init__(
            application_id="dev.cmdforge.App",
            flags=Gio.ApplicationFlags.FLAGS_NONE,
        )
        self._window: MainWindow | None = None

    def do_startup(self) -> None:
        Adw.Application.do_startup(self)

        Gtk.Window.set_default_icon_name("dev.cmdforge.App")

        provider = Gtk.CssProvider()
        provider.load_from_data(APP_CSS)
        display = Gdk.Display.get_default()
        if display is not None:
            Gtk.StyleContext.add_provider_for_display(
                display,
                provider,
                Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
            )
            assets_dir = Path(__file__).resolve().parent.parent.parent / "assets"
            if assets_dir.is_dir():
                icon_theme = Gtk.IconTheme.get_for_display(display)
                icon_theme.add_search_path(str(assets_dir))

        new_action = Gio.SimpleAction.new("new", None)
        new_action.connect("activate", self._on_new)
        self.add_action(new_action)
        self.set_accels_for_action("app.new", ["<Primary>n"])

        save_action = Gio.SimpleAction.new("save", None)
        save_action.connect("activate", self._on_save)
        self.add_action(save_action)
        self.set_accels_for_action("app.save", ["<Primary>s"])

        quit_action = Gio.SimpleAction.new("quit", None)
        quit_action.connect("activate", lambda _a, _p: self.quit())
        self.add_action(quit_action)
        self.set_accels_for_action("app.quit", ["<Primary>q"])

    def do_activate(self) -> None:
        if self._window is None:
            self._window = MainWindow(self)
        self._window.present()

    def _on_new(self, _action: Gio.SimpleAction, _param) -> None:
        if self._window is not None:
            self._window.new_command()

    def _on_save(self, _action: Gio.SimpleAction, _param) -> None:
        if self._window is not None:
            self._window.save_current_command()


def launch_gui() -> int:
    """Run the CmdForge GTK4/Libadwaita GUI."""
    app = CmdForgeApp()
    return app.run(sys.argv[:1])
