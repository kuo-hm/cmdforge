"""Automated unit and integration tests for CmdForge."""

from __future__ import annotations

import os
from pathlib import Path
import signal
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from cmdforge.models import (
    AppConfig,
    AppSettings,
    CommandSpec,
    FlagRule,
    TerminalPane,
    validate_command_name,
)
from cmdforge.params import format_command_help, resolve_command_execution
from cmdforge.runner import _close_parent_shell, exec_pane, run_command_spec
from cmdforge.shims import (
    SHIM_MARKER,
    check_name_conflict,
    is_managed_shim,
    remove_shim,
    sync_shims,
    write_shim,
)
from cmdforge.storage import load_config, save_config
from cmdforge.terminals import (
    build_kitty_tab_argv,
    build_konsole_tab_argv,
    build_launch_argv,
    build_tmux_tab_argv,
    format_kitty_session,
)


class TestModelsAndStorage(unittest.TestCase):
    def test_validate_command_name(self) -> None:
        self.assertEqual(validate_command_name("bkam"), (True, ""))
        self.assertEqual(validate_command_name("my-app_1.2"), (True, ""))

        self.assertFalse(validate_command_name("")[0])
        self.assertFalse(validate_command_name("  bkam")[0])
        self.assertFalse(validate_command_name("cmdforge")[0])
        self.assertFalse(validate_command_name("-bad")[0])
        self.assertFalse(validate_command_name("bad name")[0])

    def test_config_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_dir = Path(tmp) / "cfg"
            cfg = AppConfig(
                settings=AppSettings(
                    default_terminal="kitty",
                    default_shell="/bin/sh",
                    bin_dir=str(Path(tmp) / "bin"),
                ),
                commands={
                    "bkam": CommandSpec(
                        name="bkam",
                        description="Run backend and frontend",
                        terminals=[
                            TerminalPane(
                                title="Backend",
                                working_dir="/etc",
                                commands="echo backend",
                                keep_open=True,
                                run_in_current=False,
                            ),
                            TerminalPane(
                                title="Frontend",
                                working_dir="/tmp",
                                commands="yarn dev",
                                keep_open=True,
                                run_in_current=False,
                            ),
                        ],
                    )
                },
            )
            save_config(cfg, config_dir=cfg_dir)
            loaded = load_config(config_dir=cfg_dir)
            self.assertEqual(loaded.settings.default_terminal, "kitty")
            self.assertIn("bkam", loaded.commands)
            self.assertEqual(len(loaded.commands["bkam"].terminals), 2)
            self.assertEqual(loaded.commands["bkam"].terminals[1].commands, "yarn dev")


class TestShims(unittest.TestCase):
    def test_shim_lifecycle_and_safety(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bin_dir = Path(tmp) / "bin"
            bin_dir.mkdir()

            shim_path = write_shim("bkam", str(bin_dir), cmdforge_exec="/usr/bin/cmdforge")
            self.assertTrue(shim_path.exists())
            self.assertTrue(bool(shim_path.stat().st_mode & stat.S_IXUSR))
            self.assertTrue(is_managed_shim(shim_path))
            self.assertIn(SHIM_MARKER, shim_path.read_text(encoding="utf-8"))

            # Unmanaged binary must never be overwritten or removed
            unmanaged = bin_dir / "custombin"
            unmanaged.write_text("#!/bin/sh\necho keep me\n", encoding="utf-8")
            self.assertFalse(is_managed_shim(unmanaged))
            blocking, _ = check_name_conflict("custombin", str(bin_dir))
            self.assertIsNotNone(blocking)
            with self.assertRaises(FileExistsError):
                write_shim("custombin", str(bin_dir))
            self.assertFalse(remove_shim("custombin", str(bin_dir)))
            self.assertTrue(unmanaged.exists())

            # Stale managed shim cleanup via sync_shims
            stale = write_shim("oldcmd", str(bin_dir), cmdforge_exec="/usr/bin/cmdforge")
            self.assertTrue(stale.exists())
            cfg = AppConfig(
                settings=AppSettings(bin_dir=str(bin_dir)),
                commands={"bkam": CommandSpec(name="bkam", terminals=[TerminalPane()])},
            )
            synced, removed = sync_shims(cfg, cmdforge_exec="/usr/bin/cmdforge")
            self.assertEqual(synced, ["bkam"])
            self.assertEqual(removed, ["oldcmd"])
            self.assertFalse(stale.exists())
            self.assertTrue(unmanaged.exists())


class TestTerminalsAndRunner(unittest.TestCase):
    def test_terminal_launch_argv(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            exec_argv = ["cmdforge", "_exec-pane", "bkam", "0"]
            self.assertEqual(
                build_launch_argv("kitty", "API", tmp, exec_argv),
                ["kitty", "--detach", "--title", "API", "--directory", tmp, *exec_argv],
            )
            self.assertEqual(
                build_launch_argv("ghostty", "API", tmp, exec_argv),
                ["ghostty", "--title=API", f"--working-directory={tmp}", "-e", *exec_argv],
            )
            self.assertEqual(
                build_launch_argv("konsole", "API", tmp, exec_argv),
                ["konsole", "--workdir", tmp, "-e", *exec_argv],
            )
            self.assertEqual(
                build_launch_argv("foot", "API", tmp, exec_argv),
                ["foot", "--title", "API", "--working-directory", tmp, *exec_argv],
            )
            self.assertEqual(
                build_launch_argv("alacritty", "API", tmp, exec_argv),
                ["alacritty", "--title", "API", "--working-directory", tmp, "-e", *exec_argv],
            )

    def test_exec_pane_working_dir_and_args(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workdir = Path(tmp) / "project"
            workdir.mkdir()
            out_file = Path(tmp) / "output.txt"

            cfg = AppConfig(
                settings=AppSettings(default_shell="/bin/sh"),
                commands={
                    "bkam": CommandSpec(
                        name="bkam",
                        terminals=[
                            TerminalPane(
                                title="Worker",
                                working_dir=str(workdir),
                                commands=f'pwd > "{out_file}"\necho "arg:$1" >> "{out_file}"',
                                keep_open=False,
                                run_in_current=True,
                            )
                        ],
                    )
                },
            )
            rc = exec_pane(
                cfg,
                "bkam",
                0,
                extra_args=["--port=4000"],
                in_current_terminal=True,
            )
            self.assertEqual(rc, 0)
            lines = out_file.read_text(encoding="utf-8").splitlines()
            self.assertEqual(lines[0], str(workdir))
            self.assertEqual(lines[1], "arg:--port=4000")

    def test_cli_run_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_dir = Path(tmp) / "cfg"
            workdir = Path(tmp) / "app"
            workdir.mkdir()
            marker = Path(tmp) / "ran.txt"

            cfg = AppConfig(
                settings=AppSettings(default_shell="/bin/sh"),
                commands={
                    "hello": CommandSpec(
                        name="hello",
                        terminals=[
                            TerminalPane(
                                title="Main",
                                working_dir=str(workdir),
                                commands=f'echo "ok:$1" > "{marker}"',
                                keep_open=False,
                                run_in_current=True,
                            )
                        ],
                    )
                },
            )
            save_config(cfg, config_dir=cfg_dir)

            env = dict(os.environ)
            env["CMDFORGE_CONFIG_DIR"] = str(cfg_dir)
            proc = subprocess.run(
                [sys.executable, str(PROJECT_ROOT / "cmdforge_cli.py"), "run", "hello", "--flag"],
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            self.assertEqual(marker.read_text(encoding="utf-8").strip(), "ok:--flag")


class TestFlagPassThrough(unittest.TestCase):
    def test_flag_rule_roundtrip_and_backwards_compat(self) -> None:
        spec = CommandSpec.from_dict({"name": "legacy", "terminals": []})
        self.assertEqual(spec.flags, [])

        rule = FlagRule(
            flag="-u, --update",
            description="Pull updates first",
            action="prepend_cmd",
            value="git pull",
            target_terminal=0,
            takes_value=False,
        )
        spec2 = CommandSpec(name="bkam", terminals=[TerminalPane()], flags=[rule])
        reloaded = CommandSpec.from_dict(spec2.to_dict())
        self.assertEqual(len(reloaded.flags), 1)
        self.assertEqual(reloaded.flags[0].flag, "-u, --update")
        self.assertEqual(reloaded.flags[0].action, "prepend_cmd")

    def test_append_args_and_flags_placeholder(self) -> None:
        spec = CommandSpec(
            name="bkam",
            terminals=[
                TerminalPane(commands="yarn dev"),
                TerminalPane(commands="yarn worker {{flags}} --watch"),
            ],
            flags=[
                FlagRule(flag="-u", action="append_args", value="--update"),
                FlagRule(
                    flag="-p, --port",
                    action="append_args",
                    value="--port={value}",
                    takes_value=True,
                ),
            ],
        )
        panes, remaining, show_help = resolve_command_execution(
            spec, ["-u", "-p", "4000", "extra"]
        )
        self.assertFalse(show_help)
        self.assertEqual(remaining, ["extra"])
        self.assertEqual(panes[0].commands, "yarn dev --update --port=4000")
        self.assertEqual(panes[1].commands, "yarn worker --update --port=4000 --watch")

        # Also test --port=5000 syntax and no flags clearing {{flags}}
        panes2, _, _ = resolve_command_execution(spec, ["--port=5000"])
        self.assertEqual(panes2[0].commands, "yarn dev --port=5000")
        self.assertEqual(panes2[1].commands, "yarn worker --port=5000 --watch")

    def test_prepend_append_and_extra_terminal(self) -> None:
        spec = CommandSpec(
            name="bkam",
            terminals=[
                TerminalPane(title="API", commands="yarn dev"),
                TerminalPane(title="Web", commands="yarn web {{args}}"),
            ],
            flags=[
                FlagRule(
                    flag="-u",
                    action="prepend_cmd",
                    value="yarn install",
                    target_terminal=0,
                ),
                FlagRule(
                    flag="-a",
                    action="append_cmd",
                    value="echo done",
                    target_terminal=-1,
                ),
                FlagRule(
                    flag="--logs",
                    description="Logs",
                    action="extra_terminal",
                    working_dir="/tmp",
                    value="tail -f app.log",
                ),
            ],
        )
        panes, remaining, _ = resolve_command_execution(
            spec, ["-u", "--logs", "-a", "--", "-u", "user-arg"]
        )
        self.assertEqual(remaining, ["-u", "user-arg"])
        self.assertEqual(len(panes), 3)
        self.assertEqual(panes[0].commands, "yarn install\nyarn dev\necho done")
        self.assertEqual(panes[1].commands, "yarn web -u user-arg\necho done")
        self.assertEqual(panes[2].title, "Logs")
        self.assertEqual(panes[2].working_dir, "/tmp")
        self.assertEqual(panes[2].commands, "tail -f app.log")

    def test_multiple_rules_same_flag_and_extra_terminal_tab_mode(self) -> None:
        rule1 = FlagRule(
            flag="-u",
            description="Worker",
            action="extra_terminal",
            working_dir="/tmp",
            value="cd /tmp\nyarn worker",
            run_in_current=True,
            keep_open=False,
        )
        rule2 = FlagRule(
            flag="-u",
            description="Logs",
            action="extra_terminal",
            working_dir="/var/log",
            value="tail -f syslog",
            run_in_current=False,
            keep_open=True,
        )
        spec = CommandSpec(
            name="bkam",
            terminals=[TerminalPane(title="Main", commands="yarn dev", run_in_current=True)],
            flags=[rule1, rule2],
        )
        reloaded = CommandSpec.from_dict(spec.to_dict())
        self.assertTrue(reloaded.flags[0].run_in_current)
        self.assertFalse(reloaded.flags[0].keep_open)

        panes, remaining, _ = resolve_command_execution(reloaded, ["-u"])
        self.assertEqual(remaining, [])
        self.assertEqual(len(panes), 3)
        self.assertEqual(panes[1].title, "Worker")
        self.assertEqual(panes[1].commands, "cd /tmp\nyarn worker")
        self.assertTrue(panes[1].run_in_current)
        self.assertFalse(panes[1].keep_open)
        self.assertEqual(panes[2].title, "Logs")
        self.assertFalse(panes[2].run_in_current)
        self.assertTrue(panes[2].keep_open)

        cfg = AppConfig(commands={"bkam": reloaded})
        with mock.patch("cmdforge.runner.subprocess.Popen") as mock_popen, mock.patch(
            "cmdforge.runner._run_panes_in_tabs", return_value=0
        ) as mock_tabs:
            rc = run_command_spec(cfg, "bkam", extra_args=["-u"])
            self.assertEqual(rc, 0)
            mock_popen.assert_called_once()  # Pane 2 (Logs) opens as new window
            mock_tabs.assert_called_once()  # Pane 0 (Main) + Pane 1 (Worker) run in tabs
            self.assertEqual(mock_tabs.call_args[0][3], [0, 1])

    def test_help_flag(self) -> None:
        spec = CommandSpec(
            name="bkam",
            description="Start dev stack",
            terminals=[TerminalPane(commands="yarn dev")],
            flags=[FlagRule(flag="-u", description="Update deps", action="prepend_cmd", value="yarn")],
        )
        panes, remaining, show_help = resolve_command_execution(spec, ["--help"])
        self.assertTrue(show_help)
        self.assertEqual(panes, [])
        self.assertEqual(remaining, [])
        help_text = format_command_help(spec)
        self.assertIn("Usage: bkam", help_text)
        self.assertIn("-u", help_text)
        self.assertIn("Update deps", help_text)

    def test_cli_run_with_flag_and_passthrough_arg(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_dir = Path(tmp) / "cfg"
            workdir = Path(tmp) / "app"
            workdir.mkdir()
            marker = Path(tmp) / "ran.txt"

            cfg = AppConfig(
                settings=AppSettings(default_shell="/bin/sh"),
                commands={
                    "bkam": CommandSpec(
                        name="bkam",
                        terminals=[
                            TerminalPane(
                                title="Main",
                                working_dir=str(workdir),
                                commands=f'echo "arg:$1" > "{marker}"',
                                keep_open=False,
                                run_in_current=True,
                            )
                        ],
                        flags=[
                            FlagRule(
                                flag="-u",
                                action="append_cmd",
                                value=f'echo "updated" >> "{marker}"',
                                target_terminal=0,
                            )
                        ],
                    )
                },
            )
            save_config(cfg, config_dir=cfg_dir)

            env = dict(os.environ)
            env["CMDFORGE_CONFIG_DIR"] = str(cfg_dir)
            proc = subprocess.run(
                [sys.executable, str(PROJECT_ROOT / "cmdforge_cli.py"), "run", "bkam", "-u", "hello"],
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            self.assertEqual(
                marker.read_text(encoding="utf-8").splitlines(),
                ["arg:hello", "updated"],
            )


class TestMultiTabExecution(unittest.TestCase):
    def test_tab_argv_builders_and_session(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            exec_argv = ["cmdforge", "_exec-pane", "bkam", "0"]
            kitty_tab = build_kitty_tab_argv("API", tmp, exec_argv)
            self.assertEqual(kitty_tab[1:6], ["@", "launch", "--type=tab", "--tab-title", "API"])
            self.assertEqual(kitty_tab[6:8], ["--cwd", tmp])

            tmux_tab = build_tmux_tab_argv("API", tmp, exec_argv)
            self.assertEqual(tmux_tab, ["tmux", "new-window", "-n", "API", "-c", tmp, *exec_argv])

            konsole_tab = build_konsole_tab_argv(tmp, exec_argv)
            self.assertEqual(konsole_tab, ["konsole", "--new-tab", "--workdir", tmp, "-e", *exec_argv])

            session_txt = format_kitty_session(
                [("API", tmp, exec_argv), ("Web", tmp, ["cmdforge", "_exec-pane", "bkam", "1"])]
            )
            self.assertIn("new_tab API", session_txt)
            self.assertIn("new_tab Web", session_txt)
            self.assertIn(f"cd {tmp}", session_txt)

    def test_kitty_tabs_with_remote_control(self) -> None:
        cfg = AppConfig(
            commands={
                "bkam": CommandSpec(
                    name="bkam",
                    terminals=[
                        TerminalPane(title="API", commands="echo 1", run_in_current=True),
                        TerminalPane(title="Web", commands="echo 2", run_in_current=True),
                    ],
                )
            }
        )
        with mock.patch.dict(os.environ, {"KITTY_WINDOW_ID": "1"}, clear=False):
            with mock.patch("cmdforge.runner.subprocess.run") as mock_run, mock.patch(
                "cmdforge.runner.exec_pane", return_value=0
            ) as mock_exec:
                mock_run.return_value = subprocess.CompletedProcess([], 0)
                rc = run_command_spec(cfg, "bkam")
                self.assertEqual(rc, 0)
                self.assertEqual(mock_run.call_count, 1)
                launched = mock_run.call_args[0][0]
                self.assertIn("--type=tab", launched)
                self.assertIn("Web", launched)
                mock_exec.assert_called_once()
                self.assertEqual(mock_exec.call_args[0][2], 0)

    def test_kitty_tabs_fallback_session_without_remote_control(self) -> None:
        cfg = AppConfig(
            commands={
                "bkam": CommandSpec(
                    name="bkam",
                    terminals=[
                        TerminalPane(title="API", commands="echo 1", run_in_current=True),
                        TerminalPane(title="Web", commands="echo 2", run_in_current=True),
                    ],
                )
            }
        )
        with mock.patch.dict(os.environ, {"KITTY_WINDOW_ID": "1"}, clear=False):
            with mock.patch("cmdforge.runner.subprocess.run") as mock_run, mock.patch(
                "cmdforge.runner.launch_kitty_tabbed_session"
            ) as mock_session, mock.patch(
                "cmdforge.runner._close_parent_shell", return_value=True
            ) as mock_close:
                mock_run.return_value = subprocess.CompletedProcess([], 1)
                rc = run_command_spec(cfg, "bkam")
                self.assertEqual(rc, 0)
                mock_session.assert_called_once()
                tabs = mock_session.call_args[0][0]
                self.assertEqual([t[0] for t in tabs], ["API", "Web"])
                mock_close.assert_called_once()

    def test_close_parent_shell_safety(self) -> None:
        with mock.patch("cmdforge.runner.sys.stdin.isatty", return_value=False), mock.patch(
            "cmdforge.runner.os.kill"
        ) as mock_kill:
            self.assertFalse(_close_parent_shell())
            mock_kill.assert_not_called()

        with mock.patch("cmdforge.runner.sys.stdin.isatty", return_value=True), mock.patch(
            "cmdforge.runner.os.getppid", return_value=4242
        ), mock.patch(
            "cmdforge.runner.Path.read_text", return_value="python3\n"
        ), mock.patch("cmdforge.runner.os.kill") as mock_kill:
            self.assertFalse(_close_parent_shell())
            mock_kill.assert_not_called()

        with mock.patch("cmdforge.runner.sys.stdin.isatty", return_value=True), mock.patch(
            "cmdforge.runner.os.getppid", return_value=4242
        ), mock.patch(
            "cmdforge.runner.Path.read_text", return_value="zsh\n"
        ), mock.patch("cmdforge.runner.os.kill") as mock_kill:
            self.assertTrue(_close_parent_shell())
            mock_kill.assert_called_once_with(4242, signal.SIGHUP)

    def test_tmux_tabs(self) -> None:
        cfg = AppConfig(
            commands={
                "bkam": CommandSpec(
                    name="bkam",
                    terminals=[
                        TerminalPane(title="API", commands="echo 1", run_in_current=True),
                        TerminalPane(title="Web", commands="echo 2", run_in_current=True),
                    ],
                )
            }
        )
        env = {"TMUX": "/tmp/tmux-1000/default,123,0"}
        with mock.patch.dict(os.environ, env, clear=False):
            os.environ.pop("KITTY_WINDOW_ID", None)
            with mock.patch("cmdforge.runner.subprocess.run") as mock_run, mock.patch(
                "cmdforge.runner.exec_pane", return_value=0
            ) as mock_exec:
                rc = run_command_spec(cfg, "bkam")
                self.assertEqual(rc, 0)
                mock_run.assert_called_once()
                self.assertEqual(mock_run.call_args[0][0][:3], ["tmux", "new-window", "-n"])
                mock_exec.assert_called_once()
                self.assertEqual(mock_exec.call_args[0][2], 0)


class TestUiImports(unittest.TestCase):
    def test_ui_modules_import(self) -> None:
        import cmdforge.ui.app  # noqa: F401
        import cmdforge.ui.flag_card  # noqa: F401
        import cmdforge.ui.settings_dialog  # noqa: F401
        import cmdforge.ui.terminal_card  # noqa: F401
        import cmdforge.ui.window  # noqa: F401


if __name__ == "__main__":
    unittest.main()
