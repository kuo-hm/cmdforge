# CmdForge

A native Linux **GTK4 / Libadwaita** desktop app and global CLI runner for creating custom terminal commands and multi-terminal workflows.

## Features

- **Global Commands**: Define commands (e.g. `bkam`) in the GUI and run them from any terminal via lightweight executable shims in `~/.local/bin`.
- **Multi-Terminal & Tab Workflows**: Launch multiple separate terminal windows (Kitty, Ghostty, Konsole, Foot, Alacritty) or run 2+ current-terminal panes as tabs (Kitty, tmux, Konsole).
- **Working Directories & Keep-Open Shells**: Set per-terminal working directories and multi-line shell commands, with an option to stay in an interactive shell after exit.
- **Parameter & Flag Pass-Through**: Define custom flags (like `-u`, `--port=4000`) to append arguments, run commands before/after, or open extra terminals/tabs, while passing unmatched arguments through as `$1`, `$@`, `{{flags}}`, and `{{args}}`.
- **Desktop Integration**: Includes a scalable SVG icon and `.desktop` launcher entry.

## Requirements

- Linux (Wayland or X11)
- Python 3
- PyGObject with **GTK 4** and **Libadwaita** (`python3-gobject`, `gtk4`, `libadwaita`)
- A supported terminal emulator (`kitty`, `ghostty`, `konsole`, `foot`, `alacritty`, or `tmux`)

## Installation

```bash
git clone https://github.com/kuo-hm/cmdforge.git
cd cmdforge
./install.sh
```

This installs `~/.local/bin/cmdforge`, the application icon, and `~/.local/share/applications/cmdforge.desktop`.

## Usage

```bash
cmdforge                  # Open the CmdForge desktop app
cmdforge list             # List configured commands
cmdforge sync             # Resync global shims in ~/.local/bin
cmdforge run <name> ...   # Run a command directly (or just type <name>)
```

## Running Tests

```bash
python3 -m unittest discover -s tests -v
```
