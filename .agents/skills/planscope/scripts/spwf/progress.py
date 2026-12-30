"""Mechanical progress updates for PLAN.md, LOG.md and INDEX.md.

Keeps task and phase IDs stable, never checks Closeout items and never marks
the scope Status complete: closeout remains a human decision.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

from . import commands, core, scopes
from .core import PlanError

_ACTIONS = ("start", "done", "block", "next", "checkpoint")


def _set_section(text: str, heading: str, body: str) -> str:
    pattern = re.compile(
        r"(## " + re.escape(heading) + r"\n)(.*?)(?=\n## |\Z)", re.DOTALL
    )
    if not pattern.search(text):
        text = text.rstrip() + f"\n\n## {heading}\n\n{body.rstrip()}\n"
        return text
    return pattern.sub(lambda m: m.group(1) + "\n" + body.rstrip() + "\n", text, count=1)


def _phases_span(text: str) -> tuple[int, int]:
    match = re.search(r"^## Phases\s*$", text, re.MULTILINE)
    if not match:
        raise PlanError("PLAN.md has no '## Phases' section.")
    end = re.search(r"^## ", text[match.end():], re.MULTILINE)
    stop = match.end() + end.start() if end else len(text)
    return match.end(), stop


def _phase_blocks(text: str) -> list[tuple[str, int, int]]:
    start, stop = _phases_span(text)
    chunk = text[start:stop]
    matches = list(re.finditer(r"^###\s+(\S+.*)$", chunk, re.MULTILINE))
    blocks = []
    for i, m in enumerate(matches):
        b_end = matches[i + 1].start() if i + 1 < len(matches) else len(chunk)
        blocks.append((m.group(1).strip(), start + m.start(), start + b_end))
    return blocks


def _set_phase_status(text: str, heading: str, status: str) -> str:
    for name, begin, end in _phase_blocks(text):
        if name == heading:
            block = text[begin:end]
            new_block, count = re.subn(
                r"(Status:\s*\n?)\S+",
                lambda m: m.group(1) + status,
                block,
                count=1,
            )
            if not count:
                raise PlanError(f"Phase {heading!r} has no Status line in PLAN.md.")
            return text[:begin] + new_block + text[end:]
    raise PlanError(f"Phase {heading!r} not found in PLAN.md.")


def _task_id(raw: str | None) -> str:
    token = (raw or "").strip().split()[0] if (raw or "").strip() else ""
    if not token:
        raise PlanError("This progress action requires a task ID (e.g. T-002).")
    return token


def _task_pattern(task_id: str) -> re.Pattern:
    return re.compile(
        r"^(-\s*)\[([ xX])\](\s+)" + re.escape(task_id) + r"(?=\s|$)(.*)$",
        re.MULTILINE,
    )


def _find_task(text: str, task_id: str) -> tuple[str, bool, str]:
    start, stop = _phases_span(text)
    for heading, begin, end in _phase_blocks(text):
        match = _task_pattern(task_id).search(text, begin, end)
        if match and match.start() < stop:
            checked = match.group(2).lower() == "x"
            label = (task_id + match.group(4)).strip()
            return heading, checked, label
    raise PlanError(f"Task {task_id} not found in PLAN.md.")


def _set_task_checked(text: str, task_id: str, checked: bool) -> str:
    start, stop = _phases_span(text)
    box = "x" if checked else " "
    new_text, count = _task_pattern(task_id).subn(
        lambda m: f"{m.group(1)}[{box}]{m.group(3)}{task_id}{m.group(4)}",
        text[start:stop],
        count=1,
    )
    if not count:
        raise PlanError(f"Task {task_id} not found in PLAN.md.")
    return text[:start] + new_text + text[stop:]


def _open_tasks(text: str) -> list[tuple[str, str]]:
    result = []
    for heading, begin, end in _phase_blocks(text):
        for match in re.finditer(r"^-\s*\[ \]\s+(\S+)(.*)$", text[begin:end], re.MULTILINE):
            result.append((heading, match.group(1)))
    return result


def _set_current(text: str, phase_heading: str, task_id: str) -> str:
    phase_id = phase_heading.split()[0] if phase_heading else ""
    current = f"Phase:\n{phase_id}\n\nTask:\n{task_id}"
    return _set_section(text, "Current", current)


def _load_active(planning: Path) -> tuple[Path, str, core.PlanInfo]:
    name = scopes.current(planning)
    if not name:
        raise PlanError("No active scope. Open one with `plan.py open` first.")
    plan_path = planning / "releases" / name / "PLAN.md"
    return plan_path, name, core.parse_plan(plan_path)


def _write_plan(plan_path: Path, text: str) -> None:
    core.write_text(plan_path, text)
    core.parse_plan(plan_path)


def _start(text: str, task_id: str) -> str:
    heading, checked, _ = _find_task(text, task_id)
    if checked:
        raise PlanError(f"Task {task_id} is already complete.")
    text = _set_task_checked(text, task_id, False)
    # Keep at most one in_progress phase; preserve IDs and headings.
    for name, _, _ in _phase_blocks(text):
        if name != heading and _status_of(text, name) == "in_progress":
            text = _set_phase_status(text, name, "pending")
    text = _set_phase_status(text, heading, "in_progress")
    text = _set_current(text, heading, task_id)
    text = _set_section(text, "Blockers", "None.")
    return text


def _status_of(text: str, heading: str) -> str:
    for name, begin, end in _phase_blocks(text):
        if name == heading:
            match = re.search(r"Status:\s*\n?(\S+)", text[begin:end])
            return match.group(1) if match else ""
    return ""


def _done(text: str, task_id: str) -> str:
    heading, _, _ = _find_task(text, task_id)
    text = _set_task_checked(text, task_id, True)
    begin = end = 0
    for name, b, e in _phase_blocks(text):
        if name == heading:
            begin, end = b, e
            break
    block = text[begin:end]
    if not re.search(r"^-\s*\[ \]", block, re.MULTILINE):
        text = _set_phase_status(text, heading, "complete")
    open_tasks = _open_tasks(text)
    if open_tasks:
        next_phase, next_task = open_tasks[0]
        if next_phase != heading and _status_of(text, next_phase) == "pending":
            text = _set_phase_status(text, next_phase, "in_progress")
        text = _set_current(text, next_phase, next_task)
    return text


def _record_checkpoint(scope_dir: Path, text: str, next_action: str, done_note: str, pending_note: str) -> str:
    body_lines = [
        f"Done: {done_note or '(none recorded)'}",
        "",
        f"Pending: {pending_note or '(none recorded)'}",
        "",
        f"Next: {next_action or '(none recorded)'}",
    ]
    text = _set_section(text, "Checkpoint", "\n".join(body_lines))
    core.write_text(scope_dir / "PLAN.md", text)
    parsed = core.parse_plan(scope_dir / "PLAN.md")

    log_path = scope_dir / "LOG.md"
    log_text = core.read_text(log_path) if log_path.is_file() else "# Work Log\n\n## Current State\n\n## Recent Activity\n"
    state = (
        f"Phase:\n{parsed.current_phase or 'None.'}\n\n"
        f"Task:\n{parsed.current_task or 'None.'}\n\n"
        f"Next:\n{parsed.next_action or next_action or '(none recorded)'}\n\n"
        f"Blockers:\n{parsed.blockers or 'None.'}"
    )
    log_text = _set_section(log_text, "Current State", state)
    entry = (
        f"### {date.today().isoformat()} (checkpoint)\n\n"
        f"Completed:\n\n{done_note or '(none recorded)'}\n\n"
        f"Pending:\n\n{pending_note or '(none recorded)'}\n\n"
        f"Next:\n\n{parsed.next_action or next_action or '(none recorded)'}\n\n"
        "Result:\n\ncheckpoint\n"
    )
    activity = core.section_body(log_text, "Recent Activity") or ""
    log_text = _set_section(log_text, "Recent Activity", activity.rstrip() + "\n\n" + entry)
    core.write_text(log_path, log_text)
    return text


def run(args) -> int:
    action = getattr(args, "action", "")
    if action not in _ACTIONS:
        raise PlanError(f"Unknown progress action {action!r}. Expected one of {_ACTIONS}.")
    planning = core.require_planning_root(Path.cwd())
    plan_path, scope_name, _ = _load_active(planning)
    scope_dir = plan_path.parent
    text = core.read_text(plan_path)

    if action == "start":
        task_id = _task_id(getattr(args, "task", None))
        text = _start(text, task_id)
        core.write_text(plan_path, text)
    elif action == "done":
        task_id = _task_id(getattr(args, "task", None))
        text = _done(text, task_id)
        core.write_text(plan_path, text)
    elif action == "block":
        reason = (getattr(args, "reason", None) or "").strip()
        if not reason:
            raise PlanError("block requires a non-empty reason.")
        task = (getattr(args, "task", None) or "").strip()
        if task:
            _find_task(text, _task_id(task))
        text = _set_section(text, "Blockers", reason)
        core.write_text(plan_path, text)
    elif action == "next":
        next_action = (getattr(args, "next", None) or "").strip()
        if not next_action:
            raise PlanError("next requires a non-empty next action.")
        text = _set_section(text, "Next Action", next_action)
        core.write_text(plan_path, text)
    else:  # checkpoint
        next_action = (getattr(args, "next", None) or "").strip()
        if next_action:
            text = _set_section(text, "Next Action", next_action)
        _record_checkpoint(
            scope_dir,
            text,
            next_action,
            (getattr(args, "done", None) or "").strip(),
            (getattr(args, "pending", None) or "").strip(),
        )

    commands.cmd_sync(args)
    print(f"Recorded progress ({action}) for {scope_name}; closeout left to human review.")
    return 0


cmd_progress = run
