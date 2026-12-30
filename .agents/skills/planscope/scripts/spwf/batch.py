"""Batch scope initialization from a JSON specification on stdin."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from . import commands, core, scopes
from .core import PlanError


DEFAULT_CRITERIA = ["All planned phase tasks are completed and verified."]


def _clean_text(value, field: str) -> str:
    if not isinstance(value, str):
        raise PlanError(f"{field} must be a string.")
    cleaned = " ".join(value.split())
    if not cleaned:
        raise PlanError(f"{field} must not be empty.")
    return cleaned


def parse_spec(raw: str) -> tuple[str, list[str], list[tuple[str, list[str]]]]:
    """Validate raw stdin JSON and return (objective, criteria, phases)."""
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise PlanError(f"Invalid JSON on stdin: {exc.msg}.") from exc

    if not isinstance(data, dict):
        raise PlanError("Batch input must be a JSON object.")

    objective = _clean_text(data.get("objective"), "objective")

    raw_criteria = data.get("criteria")
    if raw_criteria is None:
        criteria = list(DEFAULT_CRITERIA)
    else:
        if not isinstance(raw_criteria, list) or not raw_criteria:
            raise PlanError("criteria must be a non-empty array of strings when provided.")
        criteria = [_clean_text(c, "criteria item") for c in raw_criteria]

    raw_phases = data.get("phases")
    if not isinstance(raw_phases, list) or not raw_phases:
        raise PlanError("phases must be a non-empty array of {title, tasks} objects.")

    phases: list[tuple[str, list[str]]] = []
    for index, item in enumerate(raw_phases, start=1):
        if not isinstance(item, dict):
            raise PlanError(f"phases[{index}] must be an object with title and tasks.")
        title = _clean_text(item.get("title"), f"phases[{index}].title")
        raw_tasks = item.get("tasks")
        if not isinstance(raw_tasks, list) or not raw_tasks:
            raise PlanError(f"phases[{index}].tasks must be a non-empty array of strings.")
        tasks = [_clean_text(t, f"phases[{index}].tasks item") for t in raw_tasks]
        phases.append((title, tasks))

    return objective, criteria, phases


def _render_plan(template_text: str, is_task: bool,
                 objective: str, criteria: list[str],
                 phases: list[tuple[str, list[str]]]) -> str:
    text = template_text.splitlines()[0] + "\n\n"

    phase_blocks = []
    task_number = 1
    first_task_id = ""
    first_task_text = ""
    for phase_index, (title, tasks) in enumerate(phases, start=1):
        phase_id = f"PH{phase_index}"
        status = "in_progress" if phase_index == 1 else "pending"
        task_lines = []
        for task_text in tasks:
            task_id = f"T-{task_number:03d}"
            if not first_task_id:
                first_task_id = task_id
                first_task_text = task_text
            task_lines.append(f"- [ ] {task_id} {task_text}")
            task_number += 1
        phase_blocks.append(
            f"### {phase_id} {title}\n\n"
            f"Status:\n{status}\n\n"
            "Tasks:\n\n" + "\n".join(task_lines)
        )

    criteria_text = "\n".join(f"- {item}" for item in criteria)
    body = (
        "## Objective\n\n"
        f"{objective}\n\n"
        "## Acceptance Criteria\n\n"
        f"{criteria_text}\n\n"
        "## Status\n\n"
        "in_progress\n\n"
        "## Current\n\n"
        f"Phase:\nPH1\n\n"
        f"Task:\n{first_task_id}\n\n"
        "## Phases\n\n"
        + "\n\n".join(phase_blocks)
        + "\n\n## Recent Errors\n\nNone.\n\n"
        "## Blockers\n\nNone.\n\n"
        "## Next Action\n\n"
        f"{first_task_id} {first_task_text}\n\n"
    )

    closeout_body = core.section_body(template_text, "Closeout")
    closeout_items = (
        core.TASK_CLOSEOUT_ITEMS if is_task else core.CLOSEOUT_ITEMS
    )
    if closeout_body is not None and closeout_body.strip():
        closeout_section = closeout_body.strip()
    else:
        closeout_section = "\n".join(f"- [ ] {item}" for item in closeout_items)
    return body + f"## Closeout\n\n{closeout_section}\n"


def run(args) -> int:
    """Open a scope using existing `open` semantics, then populate PLAN.md.

    Expects the same argparse Namespace as `open` (version / task); reads the
    JSON specification from stdin. All input validation happens before any
    filesystem mutation so malformed input leaves no partial scope behind.
    """
    objective, criteria, phases = parse_spec(sys.stdin.read())
    commands.cmd_open(args)

    planning = core.require_planning_root(Path.cwd())
    scope_name = scopes.current(planning)
    is_task = not core.is_release_version(scope_name)
    plan_path = planning / "releases" / scope_name / "PLAN.md"
    rendered = _render_plan(
        core.read_text(plan_path), is_task, objective, criteria, phases
    )
    core.write_text(plan_path, rendered)
    core.write_text(
        planning / "INDEX.md",
        commands._transition_index(planning, scope_name, core.parse_plan(plan_path)),
    )
    print(f"Populated PLAN.md with {len(phases)} phases.")
    return 0
