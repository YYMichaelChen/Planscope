"""Bounded, read-only JSON inspection for brief, tasks and archive."""

from __future__ import annotations

import json
import re
from pathlib import Path

from . import commands, core, scopes
from .budget import clip
from .core import PlanError

BRIEF_JSON_MAX_CHARS = 6000
TASKS_JSON_MAX_CHARS = 12000
ARCHIVE_LIST_MAX = 50
ARCHIVE_SHOW_MAX_CHARS = 6000
ARCHIVE_SEARCH_MAX_RESULTS = 5
ARCHIVE_EXCERPT_CHARS = 500

_TASK_RE = re.compile(r"^-\s+\[([ xX])\]\s+(\S+)?\s*(.*)$")


def _emit(payload: dict) -> int:
    print(json.dumps(payload, ensure_ascii=False))
    return 0


def _active_plan(planning: Path, index):
    """Return (active_name, plan_info) or (None, None) when no scope is active."""
    rel = commands._active_path(index)
    if not rel:
        return None, None
    plan_path = planning / rel / "PLAN.md"
    if not plan_path.is_file():
        raise PlanError("Active PLAN.md missing. Run: plan.py doctor")
    return index.active_release, core.parse_plan(plan_path)


def _brief_payload(planning: Path, include_git: bool) -> dict:
    index_path = planning / "INDEX.md"
    if not index_path.is_file():
        raise PlanError("Missing INDEX.md. Run: plan.py doctor")
    index = core.parse_index(index_path)
    mode = "local" if core.is_local_mode(index) else "full"
    name, plan = _active_plan(planning, index)

    warnings = []
    payload = {
        "scope": name if name else None,
        "mode": mode,
        "next_action": clip(index.next_action or "(none recorded)", 500),
        "constraints": [clip(c, 150) for c in index.constraints[:5]],
    }

    if plan is not None and name:
        kind = "release" if core.is_release_version(name) else "task"
        heading, body = commands._select_active_phase(plan)
        tasks = [line.strip() for line in body.splitlines() if line.strip().startswith("- ")]
        current = (plan.current_task or "?").split()[0]
        pattern = re.compile(r"^-\s+(?:\[[ xX]\]\s+)?" + re.escape(current) + r"\b")
        selected = next((t for t in tasks if pattern.match(t)), None)
        pending = [t for t in tasks if not re.match(r"^-\s+\[[xX]\]", t)]
        upcoming = [t for t in pending if t != selected]

        if commands._drift(index, plan):
            warnings.append("INDEX is stale. Run: plan.py sync")
        if plan.status != "complete":
            if not plan.next_action:
                warnings.append("Set Next Action in PLAN.md.")
            if not selected:
                warnings.append("Current task not found in active phase. Review PLAN.md.")
            if not plan.current_phase or not (
                heading == plan.current_phase or heading.startswith(plan.current_phase + " ")
            ):
                warnings.append("Current phase not found. Review PLAN.md.")
            elif any(p.heading == heading and p.status == "complete" for p in plan.phases):
                warnings.append("Current phase already complete. Update PLAN.md.")
            if sum(p.status == "in_progress" for p in plan.phases) > 1:
                warnings.append("Multiple phases in progress. Review PLAN.md.")

        payload.update({
            "kind": kind,
            "status": clip(plan.status or "?", 40),
            "objective": clip(plan.objective, 240),
            "current_phase": clip(plan.current_phase or "?", 100),
            "current_task": clip(plan.current_task or "?", 180),
            "next_action": clip(plan.next_action or "(none recorded)", 500),
            "blockers": clip(plan.blockers or "None.", 500),
            "active_phase": clip(heading, 120),
            "upcoming_tasks": [clip(t, 180) for t in upcoming[:5]],
            "tasks_done": len(tasks) - len(pending),
            "tasks_total": len(tasks),
            "completed_phases": [p.heading.split()[0] for p in plan.phases if p.status == "complete"][:20],
            "recent_errors": [clip(e, 160) for e in plan.recent_errors[-3:]],
            "warnings": warnings,
        })
    else:
        paused = planning / "suspended"
        payload["paused_available"] = bool(
            paused.is_dir() and not scopes.linked(paused) and any(paused.iterdir())
        )

    if include_git:
        payload["git"] = [clip(line, 160) for line in commands._git_brief_lines(planning.parent)]

    if len(json.dumps(payload, ensure_ascii=False)) > BRIEF_JSON_MAX_CHARS:
        for key in ("recent_errors", "upcoming_tasks", "constraints", "git"):
            payload.pop(key, None)
            if len(json.dumps(payload, ensure_ascii=False)) <= BRIEF_JSON_MAX_CHARS:
                break
        payload["next_action"] = clip(payload.get("next_action", ""), 200)
    return payload


def _tasks_payload(planning: Path) -> dict:
    index = core.parse_index(planning / "INDEX.md")
    name, plan = _active_plan(planning, index)
    result = {
        "scope": name if name else None,
        "current_phase": clip(plan.current_phase, 100) if plan else "",
        "current_task": clip(plan.current_task, 180) if plan else "",
        "total": 0,
        "truncated": False,
        "tasks": [],
    }
    if plan is None:
        return result

    all_tasks = []
    for phase in plan.phases:
        body = plan.phase_bodies.get(phase.heading, "")
        for line in body.splitlines():
            match = _TASK_RE.match(line.strip())
            if not match:
                continue
            checked, task_id, desc = match.groups()
            all_tasks.append({
                "id": clip(task_id or "", 40),
                "text": clip(" ".join(desc.split()), 200),
                "done": checked.lower() == "x",
                "phase": clip(phase.heading.split()[0], 40),
            })

    result["total"] = len(all_tasks)
    kept = []
    for item in all_tasks[:100]:
        kept.append(item)
        candidate = dict(result, tasks=kept, truncated=len(kept) < len(all_tasks))
        if len(json.dumps(candidate, ensure_ascii=False)) > TASKS_JSON_MAX_CHARS:
            kept.pop()
            break
    result["tasks"] = kept
    result["truncated"] = len(kept) < len(all_tasks)
    return result


def _archive_dirs(planning: Path) -> list[Path]:
    root = planning / "archive"
    if scopes.linked(root) or (root.exists() and not root.is_dir()):
        raise PlanError(f"Invalid archive directory: {root}")
    if not root.exists():
        return []
    result = []
    for entry in sorted(root.iterdir()):
        if scopes.linked(entry) or not entry.is_dir():
            continue
        try:
            core.validate_scope_name(entry.name)
        except PlanError:
            continue
        result.append(entry)
    return result


def _archive_list(planning: Path) -> dict:
    dirs = _archive_dirs(planning)
    items = []
    for path in dirs[:ARCHIVE_LIST_MAX]:
        names = sorted(
            p.name for p in path.iterdir()
            if not scopes.linked(p) and p.is_file() and p.name in core.RELEASE_FILES
        )
        summary_path = path / "SUMMARY.md"
        objective = ""
        if summary_path.is_file() and not scopes.linked(summary_path):
            objective = clip(core.first_value(core.section_body(core.read_text(summary_path), "Objective") or ""), 160)
        items.append({"name": path.name, "files": names, "objective": objective})
    return {"total": len(dirs), "truncated": len(dirs) > ARCHIVE_LIST_MAX, "archives": items}


def _archive_scope(planning: Path, term: str | None) -> Path:
    name, _ = core.validate_scope_name((term or "").strip())
    for path in _archive_dirs(planning):
        if path.name == name:
            return path
    raise PlanError(f"Archived scope not found: {name}")


def _archive_show(planning: Path, term: str | None) -> dict:
    scope = _archive_scope(planning, term)
    summary_path = scope / "SUMMARY.md"
    plan_path = scope / "PLAN.md"
    summary = ""
    if summary_path.is_file() and not scopes.linked(summary_path):
        summary = clip(core.read_text(summary_path), 4000)
    status = ""
    objective = ""
    if plan_path.is_file() and not scopes.linked(plan_path):
        plan = core.parse_plan(plan_path)
        status = clip(plan.status or "", 40)
        objective = clip(plan.objective, 240)
    if not summary and not objective:
        raise PlanError(f"Archive has no readable SUMMARY.md or PLAN.md: {scope.name}")
    payload = {
        "name": scope.name,
        "status": status,
        "objective": objective,
        "summary": summary,
        "truncated": len(summary) >= 4000,
    }
    while len(json.dumps(payload, ensure_ascii=False)) > ARCHIVE_SHOW_MAX_CHARS and payload["summary"]:
        payload["summary"] = clip(payload["summary"], max(200, len(payload["summary"]) - 500))
        payload["truncated"] = True
    return payload


def _section_excerpt(text: str, term: str) -> str | None:
    needle = term.lower()
    for section in core.query_markdown_sections(text, term):
        return clip(section, ARCHIVE_EXCERPT_CHARS)
    for line in text.splitlines():
        if needle in line.lower():
            return clip(line.strip(), ARCHIVE_EXCERPT_CHARS)
    return None


def _archive_search(planning: Path, term: str | None) -> dict:
    query = (term or "").strip()
    if not query:
        raise PlanError("Archive search requires a non-empty term.")
    results = []
    for scope in _archive_dirs(planning):
        for filename in ("SUMMARY.md", "PLAN.md"):
            path = scope / filename
            if not path.is_file() or scopes.linked(path):
                continue
            excerpt = _section_excerpt(core.read_text(path), query)
            if excerpt is not None:
                results.append({"name": scope.name, "file": filename, "excerpt": excerpt})
                break
        if len(results) >= ARCHIVE_SEARCH_MAX_RESULTS:
            break
    return {"term": clip(query, 100), "results": results}


def run(args) -> int:
    """Run a read-only inspection action from an argparse Namespace."""
    action = getattr(args, "action", "")
    planning = core.require_planning_root(Path.cwd())
    if action == "brief":
        return _emit(_brief_payload(planning, bool(getattr(args, "git", False))))
    if action == "tasks":
        return _emit(_tasks_payload(planning))
    if action == "archive":
        operation = getattr(args, "operation", "")
        term = getattr(args, "term", None)
        if operation == "list":
            return _emit(_archive_list(planning))
        if operation == "show":
            return _emit(_archive_show(planning, term))
        if operation == "search":
            return _emit(_archive_search(planning, term))
        raise PlanError(f"Unknown archive operation: {operation or '(none)'}")
    raise PlanError(f"Unknown inspect action: {action or '(none)'}")
