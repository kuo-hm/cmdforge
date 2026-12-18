"""Parameter and flag pass-through resolution for CmdForge."""

from __future__ import annotations

import shlex

from cmdforge.models import FLAG_ACTIONS, CommandSpec, FlagRule, TerminalPane


def format_command_help(spec: CommandSpec) -> str:
    """Return formatted help output for a CommandSpec and its flags."""
    lines = [f"Usage: {spec.name} [flags] [args...]"]
    if spec.description.strip():
        lines.append(f"\n{spec.description.strip()}")

    if spec.flags:
        lines.append("\nFlags:")
        for rule in spec.flags:
            label = rule.flag.strip() or "(unnamed)"
            if rule.takes_value:
                label = f"{label} <value>"
            desc = rule.description.strip()
            if not desc:
                action_label = FLAG_ACTIONS.get(rule.action, rule.action)
                desc = f"{action_label}: {rule.value}".strip()
            lines.append(f"  {label:<24} {desc}")

    lines.append("\nUnmatched arguments are passed through as $1, $@, and {{args}}.")
    return "\n".join(lines) + "\n"


def _append_to_last_line(script: str, addition: str) -> str:
    """Append addition to the last non-empty line of script."""
    if not script.strip():
        return addition
    lines = script.splitlines()
    for idx in range(len(lines) - 1, -1, -1):
        if lines[idx].strip():
            lines[idx] = f"{lines[idx]} {addition}"
            return "\n".join(lines)
    return addition


def resolve_command_execution(
    spec: CommandSpec, raw_args: list[str] | None = None
) -> tuple[list[TerminalPane], list[str], bool]:
    """Resolve CLI arguments against FlagRules and produce effective panes.

    Returns (effective_panes, remaining_args, show_help).
    """
    args = list(raw_args or [])
    lookup: dict[str, list[FlagRule]] = {}
    for rule in spec.flags:
        for tok in rule.match_tokens():
            lookup.setdefault(tok, []).append(rule)

    if spec.flags and "-h" not in lookup and "--help" not in lookup:
        for tok in args:
            if tok == "--":
                break
            if tok in ("-h", "--help"):
                return [], [], True

    remaining_args: list[str] = []
    matched_rules: list[tuple[FlagRule, str]] = []

    i = 0
    while i < len(args):
        tok = args[i]
        if tok == "--":
            remaining_args.extend(args[i + 1 :])
            break

        rules = lookup.get(tok)
        eq_value: str | None = None
        if not rules and "=" in tok:
            prefix, val = tok.split("=", 1)
            candidates = lookup.get(prefix, [])
            if any(c.takes_value for c in candidates):
                rules = candidates
                eq_value = val

        if rules:
            needs_value = any(r.takes_value for r in rules)
            consumed_val = ""
            if needs_value:
                if eq_value is not None:
                    consumed_val = eq_value
                elif i + 1 < len(args):
                    i += 1
                    consumed_val = args[i]
            for rule in rules:
                rendered = (
                    rule.value.replace("{value}", consumed_val)
                    if rule.takes_value
                    else rule.value
                )
                matched_rules.append((rule, rendered))
        else:
            remaining_args.append(tok)

        i += 1

    effective_panes = [TerminalPane(**pane.to_dict()) for pane in spec.terminals]
    append_args_map: dict[int, list[str]] = {idx: [] for idx in range(len(effective_panes))}
    prepends_map: dict[int, list[str]] = {idx: [] for idx in range(len(effective_panes))}
    appends_map: dict[int, list[str]] = {idx: [] for idx in range(len(effective_panes))}
    extra_panes: list[TerminalPane] = []

    for rule, rendered in matched_rules:
        if rule.action == "extra_terminal":
            extra_panes.append(
                TerminalPane(
                    title=rule.description.strip() or rule.flag.strip() or "Extra",
                    working_dir=rule.working_dir,
                    commands=rendered,
                    keep_open=rule.keep_open,
                    run_in_current=rule.run_in_current,
                )
            )
            continue

        if rule.target_terminal < 0:
            targets = list(range(len(effective_panes)))
        elif 0 <= rule.target_terminal < len(effective_panes):
            targets = [rule.target_terminal]
        else:
            targets = []

        for idx in targets:
            if rule.action == "append_args":
                append_args_map[idx].append(rendered)
            elif rule.action == "prepend_cmd":
                prepends_map[idx].append(rendered)
            elif rule.action == "append_cmd":
                appends_map[idx].append(rendered)

    for idx, pane in enumerate(effective_panes):
        joined_flags = " ".join(x for x in append_args_map[idx] if x)
        if "{{flags}}" in pane.commands:
            pane.commands = pane.commands.replace("{{flags}}", joined_flags)
        elif joined_flags:
            pane.commands = _append_to_last_line(pane.commands, joined_flags)

        if prepends_map[idx]:
            prefix_block = "\n".join(prepends_map[idx])
            pane.commands = (
                f"{prefix_block}\n{pane.commands}" if pane.commands else prefix_block
            )

        if appends_map[idx]:
            suffix_block = "\n".join(appends_map[idx])
            pane.commands = (
                f"{pane.commands}\n{suffix_block}" if pane.commands else suffix_block
            )

    effective_panes.extend(extra_panes)

    args_str = shlex.join(remaining_args) if remaining_args else ""
    for pane in effective_panes:
        if "{{args}}" in pane.commands:
            pane.commands = pane.commands.replace("{{args}}", args_str)

    return effective_panes, remaining_args, False
