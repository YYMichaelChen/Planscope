"""Strict doctor extension: scope consistency, placeholders, and readiness gates.

`run(args)` executes the standard `doctor` checks first and then applies
additional checks only to an active scope. Idle projects and freshly rendered
standard templates intentionally pass without placeholder noise.
"""

from __future__ import annotations

import re
from pathlib import Path

from . import commands, core


_TASK_LINE_RE = re.compile(r"^-\s*\[([ xX])\]\s+(\S+)", re.MULTILINE)

# Values written by `open` / `sync` when no concrete selection exists yet.
_IDLE_FIELD_VALUES = {"", "None.", "Not selected.", "Not started.", "(none recorded)"}

# Unfilled INDEX template placeholders that must not survive in an active scope.
_ACTIVE_INDEX_PLACEHOLDERS = {
    "Current Focus": "[task ID and short description]",
    "Current Phase": "[phase ID and title]",
    "Next Action": "[single concrete next action]",
}


def _tasks(text: str) -> dict[str, bool]:
    """Return {task_id: checked} for checkbox tasks under `## Phases`."""
    phases = core.section_body(text, "Phases") or ""
    return {
        m.group(2): m.group(1).lower() == "x"
        for m in _TASK_LINE_RE.finditer(phases)
    }


def run(args) -> int:
    """Run standard doctor plus strict active-scope checks; return 0 or 1."""
    doctor_rc = commands.cmd_doctor(args)

    planning = core.find_planning_root(Path.cwd())
    if planning is None:
        return doctor_rc

    releases_dir = planning / "releases"
    release_dirs = (
        sorted(d for d in releases_dir.iterdir() if d.is_dir())
        if releases_dir.is_dir()
        else []
    )
    # Idle scopes and ambiguous layouts are already reported by doctor.
    if len(release_dirs) != 1:
        return doctor_rc

    scope_dir = release_dirs[0]
    plan_path = scope_dir / "PLAN.md"
    index_path = planning / "INDEX.md"
    if not plan_path.is_file() or not index_path.is_file():
        return doctor_rc

    failures = 0

    def fail(msg: str) -> None:
        nonlocal failures
        failures += 1
        print(f"FAIL    strict: {msg}")

    text = core.read_text(plan_path)
    plan = core.parse_plan(plan_path)
    index = core.parse_index(index_path)
    tasks = _tasks(text)

    # 1. Unfilled template placeholders that survive in active working fields.
    raw_plan = text.splitlines()
    if raw_plan and raw_plan[0].strip() == "# Release [version]":
        fail("PLAN.md still has unreplaced '# Release [version]' title")
    index_text = core.read_text(index_path)
    for field, placeholder in _ACTIVE_INDEX_PLACEHOLDERS.items():
        body = (core.section_body(index_text, field) or "").strip()
        if placeholder in body:
            fail(f"INDEX {field} still contains template placeholder {placeholder}")

    for label, value in (("Current Task", plan.current_task), ("Current Phase", plan.current_phase)):
        if value.startswith("[") and value.endswith("]"):
            fail(f"PLAN {label} is an unfilled placeholder {value}")

    # 2. Current task / phase validity (only while scope is still open).
    if plan.status != "complete":
        if plan.current_task:
            task_id = plan.current_task.split()[0]
            if task_id not in tasks:
                fail(f"current task {task_id!r} is not defined in PLAN Phases tasks")
            elif tasks[task_id]:
                fail(f"current task {task_id!r} is already marked complete [x]")
        if index.current_focus and index.current_focus not in _IDLE_FIELD_VALUES:
            token = index.current_focus.split()[0]
            if token.startswith("T-") and token not in tasks:
                fail(f"INDEX Current Focus references unknown task {token!r}")

    # 3. Unresolved blockers.
    if plan.blockers and plan.blockers.strip() not in ("None.", "None"):
        fail(f"PLAN has unresolved blockers: {plan.blockers}")

    # 4. Premature completion (closeout unchecked items are checked by doctor).
    if plan.status == "complete":
        if not plan.phases:
            fail("PLAN Status is 'complete' but PLAN has no phases")
        open_phases = plan.not_complete_phases
        if open_phases:
            fail(
                "PLAN Status is 'complete' but phases are not complete: "
                + ", ".join(open_phases)
            )
        unchecked = [tid for tid, done in tasks.items() if not done]
        if unchecked:
            fail(
                "PLAN Status is 'complete' but tasks are unchecked: "
                + ", ".join(unchecked)
            )

    if failures == 0:
        print("OK      strict scope consistency checks passed")
    else:
        print(f"\nstrict: {failures} additional failure(s)")
    return 1 if (doctor_rc or failures) else 0
