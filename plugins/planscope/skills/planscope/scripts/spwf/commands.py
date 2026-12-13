"""Subcommand implementations for the planscope CLI.

Commands perform mechanical operations only. Semantic work —
summarizing phases, merging findings, promoting project knowledge —
is left to the agent, per the design doc (sections 33-34).

v1.1.0 lifecycle rules enforced here:

- exactly zero or one active scope (T-103)
- coherent activation / clearing (T-101, T-102)
- strict phase status model; positive completion check (T-104)
- mechanical close is the final commit of a scope (T-105)
- collision-safe LOG rotation (T-106)
- PLAN is the work source; INDEX is its routing projection (T-201)

v1.1.2 governance boundary rules:

- normal release close requires a complete PLAN closeout checklist
- doctor validates the closeout schema structurally (never semantically)

v1.2.0 context ergonomics & lightweight scope:

- `brief [--git]` emits a bounded single-shot recovery packet
- `query <term>` retrieves matching KNOWLEDGE / PROJECT sections
- `init --local` omits PROJECT.md and ROADMAP.md for AGENTS.md repos
- `open --task <slug>` and `close <slug> [--discard]` support lightweight
  non-versioned multi-session work under the same single-active-scope invariant
"""

from __future__ import annotations

import re
import shutil
import subprocess
from datetime import date
from pathlib import Path

from . import core, scopes
from .budget import OutputBudget, clip
from .core import (
    ALLOWED_FILENAMES,
    BUDGETS,
    CLOSEOUT_ITEMS,
    LOG_KEEP_LINES,
    LOG_ROTATE_DIR,
    PHASE_STATUSES,
    PLANNING_DIR,
    RELEASE_STATUSES,
    TASK_CLOSEOUT_ITEMS,
    PlanError,
)

# Placeholders in templates/INDEX.md and the values used when a scope
# is activated (T-101) or cleared (T-102).
INDEX_TEMPLATE_PLACEHOLDERS = (
    "[version or none]",
    "[release path]",
    "[task ID and short description]",
    "[phase ID and title]",
    "[single concrete next action]",
    "[release]/PLAN.md",
    "[release]/KNOWLEDGE.md",
    "[release]/LOG.md",
)

BRIEF_MAX_LINES = 65
BRIEF_MAX_CHARS = 4000
QUERY_MAX_CHARS = 6000


def cmd_init(args) -> int:
    target = Path(args.path).resolve()
    planning = target / PLANNING_DIR
    if planning.exists():
        raise PlanError(f"{planning} already exists.")

    local_mode = bool(getattr(args, "local", False))
    planning.mkdir(parents=True)
    (planning / "releases").mkdir()
    (planning / "archive").mkdir()

    if local_mode:
        _render_index(
            planning,
            {
                "[version or none]": "none",
                "[release path]": "[none]",
                "[task ID and short description]": "None.",
                "[phase ID and title]": "None.",
                "[single concrete next action]": (
                    "Open a task (`plan.py open --task <slug>`) "
                    "or release (`plan.py open vX.Y`)."
                ),
                "[release]/PLAN.md": "[none]",
                "[release]/KNOWLEDGE.md": "[none]",
                "[release]/LOG.md": "[none]",
            },
            force_local=True,
        )
        print(f"Initialized local-mode {planning}")
        try:
            ignored = subprocess.run(
                ["git", "check-ignore", "-q", ".planning/"], cwd=target,
                capture_output=True, timeout=5,
            )
        except (OSError, subprocess.TimeoutExpired):
            pass  # Git is optional.
        else:
            if ignored.returncode == 1:
                print("WARN: .planning/ is not ignored. Consider .git/info/exclude.")
        print("Created: INDEX.md (local mode), releases/, archive/")
        print("Next: `plan.py open --task <slug>` or `plan.py open vX.Y`.")
        return 0

    for name in ("INDEX.md", "PROJECT.md", "ROADMAP.md"):
        core.write_text(planning / name, core.render_template(name))

    print(f"Initialized {planning}")
    print("Created: INDEX.md, PROJECT.md, ROADMAP.md, releases/, archive/")
    print("Next: fill in PROJECT.md and ROADMAP.md, then `plan.py open vX.Y`.")
    return 0


def cmd_status(args) -> int:
    planning = core.require_planning_root(Path.cwd())
    if args.suspended:
        paused = scopes.directories(planning / 'suspended')
        print('Suspended scopes:' if paused else 'No suspended scopes.')
        for entry in paused:
            print(f'  {entry.name}')
        return 0
    index_path = planning / "INDEX.md"

    if index_path.is_file():
        index = core.parse_index(index_path)
        _active_path(index)
        active = index.active_release or "none"
        if active != "none" and not core.is_release_version(active):
            print(f"Active task: {active}")
        else:
            print(f"Active release: {active}")
        if core.is_local_mode(index):
            print("Mode: local")
    else:
        index = None
        print("Active release: unknown (INDEX.md missing)")

    plan = None
    if index and index.release_path:
        plan_path = planning / index.release_path / "PLAN.md"
        if plan_path.is_file():
            plan = core.parse_plan(plan_path)
            print(f"Current phase: {plan.current_phase or '?'}")
            print(f"Current task: {plan.current_task or '?'}")
    print()

    files = sorted(planning.glob("*.md"))
    if index and index.release_path:
        files += sorted((planning / index.release_path).glob("*.md"))
    for path in files:
        lines = core.count_lines(path)
        state = core.budget_state(path.name, lines)
        label = path.name if path.parent == planning else f"{index.release_path}/{path.name}"
        print(f"{label:<12} {lines:>5} lines   {state}")
    print()

    # PLAN is the canonical work source; INDEX is only a routing
    # projection. Prefer PLAN values whenever an active PLAN exists (T-201).
    next_action = (plan.next_action if plan else "") or (index.next_action if index else "")
    print(f"Next:\n{next_action or '(none recorded)'}")
    blockers = (plan.blockers if plan else "") or (index.blockers if index else "")
    if blockers and blockers != "None.":
        print(f"\nBlockers:\n{blockers}")
    return 0


def _git_brief_lines(repo_root: Path) -> list:
    """Return compact git status + recent commits, or [] if unavailable."""
    out = []
    try:
        st = subprocess.run(
            ["git", "status", "-sb"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
        )
        if st.returncode != 0:
            return []
        status_lines = [l for l in st.stdout.splitlines() if l.strip()]
        if status_lines:
            out.append("Git:")
            for line in status_lines[:5]:
                out.append(f"  {line}")
            if len(status_lines) > 5:
                out.append(f"  ... (+{len(status_lines) - 5} more)")
        lg = subprocess.run(
            ["git", "log", "-n", "3", "--oneline"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
        )
        if lg.returncode == 0:
            for line in [l for l in lg.stdout.splitlines() if l.strip()]:
                out.append(f"  commit: {line}")
    except (OSError, subprocess.SubprocessError):
        return []
    return out


def _select_active_phase(plan: core.PlanInfo) -> tuple[str, str]:
    """Select the single active phase (heading, body) for `brief`."""
    if not plan.phases:
        return "", ""
    target = (plan.current_phase or "").strip()
    if target:
        for p in plan.phases:
            if p.heading == target or p.heading.startswith(target + " "):
                return p.heading, plan.phase_bodies.get(p.heading, "")
    for status in ("in_progress", "pending"):
        for p in plan.phases:
            if p.status == status:
                return p.heading, plan.phase_bodies.get(p.heading, "")
    last = plan.phases[-1]
    return last.heading, plan.phase_bodies.get(last.heading, "")


def _drift(index, plan):
    fields = (
        ("Current Phase", plan.current_phase, index.current_phase),
        ("Current Focus", plan.current_task, index.current_focus),
        ("Next Action", plan.next_action, index.next_action),
        ("Current Blockers", plan.blockers, index.blockers),
    )
    return [name for name, expected, actual in fields if expected and expected != actual]


def _active_path(index):
    name = index.active_release or "none"
    if name == "none" and not index.release_path:
        return None
    core.validate_scope_name(name)
    if index.release_path != f"releases/{name}":
        raise PlanError("Invalid active path in INDEX.md. Run: plan.py doctor")
    return index.release_path


def _work_lines(index, plan):
    heading, body = _select_active_phase(plan)
    tasks = [line.strip() for line in body.splitlines() if line.strip().startswith("- ")]
    current = (plan.current_task or "?").split()[0]
    pattern = re.compile(r"^-\s+(?:\[[ xX]\]\s+)?" + re.escape(current) + r"\b")
    selected = next((t for t in tasks if pattern.match(t)), None)
    yield f"Current: {clip(plan.current_phase or '?', 100)} / {clip(plan.current_task or '?', 180)}"
    if selected:
        yield "  " + clip(selected, 180)
    yield "Next Action: " + clip(plan.next_action or "(none recorded)", 500)
    yield "Blockers: " + clip(plan.blockers or "None.", 500)
    if _drift(index, plan):
        yield "WARN: INDEX is stale. Run: plan.py sync"
    if plan.status != "complete":
        if not plan.next_action:
            yield "WARN: Set Next Action in PLAN.md."
        if not selected:
            yield "WARN: Current task not found in active phase. Review PLAN.md."
        if not plan.current_phase or not (heading == plan.current_phase or heading.startswith(plan.current_phase + " ")):
            yield "WARN: Current phase not found. Review PLAN.md."
        elif any(p.heading == heading and p.status == "complete" for p in plan.phases):
            yield "WARN: Current phase already complete. Update PLAN.md."
        if sum(p.status == "in_progress" for p in plan.phases) > 1:
            yield "WARN: Multiple phases in progress. Review PLAN.md."
    if plan.objective:
        yield "Objective: " + clip(plan.objective, 240)
    yield from _constraints(index)
    if plan.recent_errors:
        yield "Recent Errors:"
        for error in plan.recent_errors[-3:]:
            yield "  " + clip(error, 160)
        if len(plan.recent_errors) > 3:
            yield "  ... older errors omitted"
    if heading:
        yield "Active phase: " + clip(heading, 120)
        pending = [t for t in tasks if not re.match(r"^-\s+\[[xX]\]", t)]
        upcoming = [t for t in pending if t != selected]
        for task in upcoming[:5]:
            yield "  " + clip(task, 180)
        if len(upcoming) > 5:
            yield f"  ... (+{len(upcoming) - 5} more tasks; see PLAN.md)"
        yield f"Progress: {len(tasks) - len(pending)}/{len(tasks)} tasks complete"
    completed = [p.heading.split()[0] for p in plan.phases if p.status == "complete"]
    if completed:
        yield "Completed phases: " + clip(", ".join(completed), 100)


def _constraints(index):
    if index.constraints:
        yield "Constraints:"
        for item in index.constraints[:5]:
            yield "  " + clip(item, 150)
        if len(index.constraints) > 5:
            yield "  ... more constraints in INDEX.md"


def cmd_brief(args) -> int:
    planning = core.require_planning_root(Path.cwd())
    path = planning / "INDEX.md"
    if not path.is_file():
        raise PlanError("Missing INDEX.md. Run: plan.py doctor")
    index = core.parse_index(path)
    mode = "local" if core.is_local_mode(index) else "full"
    active = _active_path(index)

    def lines():
        if active:
            plan_path = planning / active / "PLAN.md"
            if not plan_path.is_file():
                raise PlanError("Active PLAN.md missing. Run: plan.py doctor")
            plan = core.parse_plan(plan_path)
            name = index.active_release
            kind = "release" if core.is_release_version(name) else "task"
            yield f"Scope: {kind} {clip(name, 100)} (mode: {mode}, status: {clip(plan.status or '?', 40)})"
            yield from _work_lines(index, plan)
        else:
            yield f"Scope: none (mode: {mode})"
            yield "Next Action: " + clip(index.next_action or "(none recorded)", 500)
            paused = planning / 'suspended'
            if paused.is_dir() and not scopes.linked(paused) and any(paused.iterdir()):
                yield 'Paused work available. Run: plan.py status --suspended'
            yield from _constraints(index)
        if args.git:
            for line in _git_brief_lines(planning.parent):
                yield clip(line, 160)

    marker = "... brief truncated; inspect source for details."
    budget = OutputBudget(BRIEF_MAX_CHARS - len(marker) - 1, BRIEF_MAX_LINES - 1)
    for line in lines():
        if not budget.add(line):
            print(budget.render())
            print(marker)
            return 0
    print(budget.render())
    return 0


def _rank(block, term):
    heading = block.split("\n", 1)[0].lstrip("# ").lower()
    if heading.startswith(term) and (len(heading) == len(term) or heading[len(term)] in ' \t:：.,;)'):
        return 0
    title = re.search(r"^Title:\s*(.+)$", block, re.MULTILINE | re.IGNORECASE)
    if term in heading or (title and term in title[1].lower()):
        return 1
    return 2


def _excerpt(block, needle):
    """Keep the heading and the first match when it falls beyond the prefix."""
    prefix = clip(block, 1200)
    if len(block) <= 1200 or needle in prefix.lower():
        return prefix
    heading = clip(block.partition('\n')[0], 150)
    match = re.search(re.escape(needle), block, re.IGNORECASE)
    if not match:
        return prefix
    start = max(len(heading), match.start() - 100)
    lead = heading + '\n... '
    return lead + clip(block[start:], 1200 - len(lead))


def cmd_query(args) -> int:
    """v1.2.0 T-002: targeted section retrieval without full-file reads."""
    planning = core.require_planning_root(Path.cwd())
    term = (args.term or "").strip()
    if not term:
        raise PlanError("Query term cannot be empty.")

    if args.limit < 1 or args.offset < 0:
        raise PlanError("--limit must be positive and --offset non-negative")
    scope = getattr(args, "scope", "active")
    index_path = planning / "INDEX.md"
    index = core.parse_index(index_path) if index_path.is_file() else None

    matches: list[tuple[str, str]] = []

    if scope in ("active", "all"):
        if index and _active_path(index):
            knowledge_path = planning / index.release_path / "KNOWLEDGE.md"
            if knowledge_path.is_file():
                rel = f"{index.release_path}/KNOWLEDGE.md"
                for block in core.query_markdown_sections(
                    core.read_text(knowledge_path), term, "## "
                ):
                    matches.append((rel, block))
        elif scope == "active":
            print("No active scope to query.")
            return 0

    if scope in ("project", "all"):
        project_path = planning / "PROJECT.md"
        if project_path.is_file():
            text = core.read_text(project_path)
            for block in core.query_markdown_sections(text, term, "### "):
                matches.append(("PROJECT.md", block))
            # Also allow matching top-level PROJECT sections other than Long-Term Decisions
            for heading in ("Authority Map", "Cross-Release Constraints", "Stable Context"):
                body = core.section_body(text, heading)
                if body and term.lower() in f"{heading}\n{body}".lower():
                    matches.append(("PROJECT.md", f"## {heading}\n\n{body}"))
        elif scope == "project":
            print("PROJECT.md not present (local mode or not initialized).")
            return 0

    label = clip(repr(term), 120)
    if not matches:
        print(f"No matches for {label} in scope={scope}.")
        return 0

    needle = term.lower()
    matches.sort(key=lambda pair: _rank(pair[1], needle))
    # Reserve space for header and continuation even when the last hit won't fit.
    budget = OutputBudget(QUERY_MAX_CHARS - 320)
    end = args.offset
    for source, block in matches[end:end + args.limit]:
        if not budget.add(f"--- {source} ---\n{_excerpt(block, needle)}"):
            break
        end += 1
    count = len(matches)
    if end == args.offset:
        print(f"Found {count} match(es); no results at this offset.")
        return 0
    print(f"Found {count} match(es) for {label} in scope={scope}. Showing {args.offset + 1}-{end}:")
    print(budget.render())
    if end < count:
        print(f"{count - end} more matches. Repeat query with --offset {end}")
    return 0


def _render_index(
    planning: Path, replacements: dict, *, force_local: bool = False
) -> None:
    """Rewrite INDEX.md from the template, preserving Critical Constraints
    and local-mode Context Map markers.
    """
    index_path = planning / "INDEX.md"
    existing_index = core.parse_index(index_path) if index_path.is_file() else None
    keep_local = force_local or core.is_local_mode(existing_index)

    text = core.render_template("INDEX.md")
    for old, new in replacements.items():
        text = text.replace(old, new)

    if keep_local:
        text = text.replace("Project:\nPROJECT.md", "Project:\n[external]")
        text = text.replace("Roadmap:\nROADMAP.md", "Roadmap:\n[external]")

    constraints = None
    if index_path.is_file():
        constraints = core.section_body(core.read_text(index_path), "Critical Constraints")
    if constraints:
        text = text.replace(
            "- [only constraints immediately relevant to active work]", constraints
        )
    core.write_text(index_path, text)


def activate_release(planning: Path, version: str) -> None:
    """T-101: coherent release activation."""
    release_dir = planning / "releases" / version
    release_dir.mkdir(parents=True)
    for name in ("PLAN.md", "KNOWLEDGE.md", "LOG.md"):
        core.write_text(release_dir / name, core.render_template(name, version))

    _render_index(planning, {
        "[version or none]": version,
        "[release path]": f"releases/{version}",
        "[task ID and short description]": "Not selected.",
        "[phase ID and title]": "Not started.",
        "[single concrete next action]": "Define the release objective and first phase.",
        "[release]/PLAN.md": f"releases/{version}/PLAN.md",
        "[release]/KNOWLEDGE.md": f"releases/{version}/KNOWLEDGE.md",
        "[release]/LOG.md": f"releases/{version}/LOG.md",
    })


def activate_task(planning: Path, slug: str) -> None:
    """v1.2.0 T-005: coherent task-scope activation."""
    task_dir = planning / "releases" / slug
    task_dir.mkdir(parents=True)
    core.write_text(task_dir / "PLAN.md", core.render_task_plan(slug))
    for name in ("KNOWLEDGE.md", "LOG.md"):
        core.write_text(task_dir / name, core.render_template(name, slug))

    _render_index(planning, {
        "[version or none]": slug,
        "[release path]": f"releases/{slug}",
        "[task ID and short description]": "Not selected.",
        "[phase ID and title]": "Not started.",
        "[single concrete next action]": "Define the task objective and first phase.",
        "[release]/PLAN.md": f"releases/{slug}/PLAN.md",
        "[release]/KNOWLEDGE.md": f"releases/{slug}/KNOWLEDGE.md",
        "[release]/LOG.md": f"releases/{slug}/LOG.md",
    })


def clear_active_release(planning: Path) -> None:
    """T-102: coherent active-context clearing."""
    _render_index(planning, {
        "[version or none]": "none",
        "[release path]": "[none]",
        "[task ID and short description]": "None.",
        "[phase ID and title]": "None.",
        "[single concrete next action]": "Open the next release or select new work.",
        "[release]/PLAN.md": "[none]",
        "[release]/KNOWLEDGE.md": "[none]",
        "[release]/LOG.md": "[none]",
    })


def cmd_open(args) -> int:
    task_slug = getattr(args, "task", None)
    version_arg = getattr(args, "version", None)
    if task_slug and version_arg:
        raise PlanError("Provide either a release version or `--task <slug>`, not both.")
    if not task_slug and not version_arg:
        raise PlanError("Provide a release version (e.g. v0.8) or `--task <slug>`.")

    is_task = bool(task_slug)
    scope_name = (
        core.validate_task_slug(task_slug)
        if is_task
        else core.validate_version(version_arg)
    )
    planning = core.require_planning_root(Path.cwd())
    releases_dir = planning / "releases"

    existing = scopes.current(planning)
    if existing:
        raise PlanError(
            f"Active release {existing} already exists. "
            f"Close it before opening {scope_name}, or use plan.py suspend."
        )
    if any(d.name == scope_name for d in scopes.directories(planning / 'suspended')):
        raise PlanError(f'{scope_name} is suspended. Use plan.py resume {scope_name}.')

    if is_task:
        activate_task(planning, scope_name)
        print(f"Opened task {scope_name} at {releases_dir / scope_name}")
        print("INDEX.md active working set synchronized.")
        print("Next: fill in the task PLAN.md objective, criteria and phases.")
        return 0

    activate_release(planning, scope_name)
    print(f"Opened release {scope_name} at {releases_dir / scope_name}")
    print("INDEX.md active working set synchronized.")
    print("Next: fill in the PLAN.md objective, acceptance criteria and phases.")
    return 0


def _replace_index_section(text: str, heading: str, new_body: str) -> str:
    """Replace the body of a `## heading` section in INDEX text."""
    body_re = re.compile(
        r"(## " + re.escape(heading) + r"\n)(.*?)(?=\n## |\Z)", re.DOTALL
    )
    replacement = lambda m: m.group(1) + "\n" + new_body.rstrip() + "\n"
    if not body_re.search(text):
        raise PlanError(f"INDEX.md has no '## {heading}' section.")
    return body_re.sub(replacement, text, count=1)


def cmd_sync(args) -> int:
    """T-201: project PLAN state into INDEX, mechanically."""
    planning = core.require_planning_root(Path.cwd())
    index_path = planning / "INDEX.md"
    index = core.parse_index(index_path) if index_path.is_file() else None
    if not index or not index.active_release or index.active_release == "none":
        raise PlanError("No active release. Open one with `plan.py open vX.Y` first.")

    plan_path = planning / _active_path(index) / "PLAN.md"
    if not plan_path.is_file():
        raise PlanError(f"Active PLAN.md missing at {plan_path}.")
    plan = core.parse_plan(plan_path)
    core.write_text(index_path, _project_plan(core.read_text(index_path), plan))

    print(f"Synchronized INDEX.md from {index.release_path}/PLAN.md.")
    print(f"  Phase: {plan.current_phase or '?'}   Task: {plan.current_task or '?'}")
    return 0


def _project_plan(text, plan):
    text = _replace_index_section(
        text, "Current Focus", plan.current_task or "Not selected."
    )
    text = _replace_index_section(
        text, "Current Phase", plan.current_phase or "Not started."
    )
    text = _replace_index_section(
        text, "Next Action", plan.next_action or "(none recorded)"
    )
    text = _replace_index_section(
        text, "Current Blockers", plan.blockers or "None."
    )
    return text


def _transition_index(planning, name='', plan=None):
    text = core.read_text(planning / 'INDEX.md')
    path = f'releases/{name}' if name else '[none]'
    text = _replace_index_section(text, 'Active Release', f"{name or 'none'}\n\nPath:\n\n{path}")
    for label, file in scopes.CONTEXT_LINKS:
        ref = f'{path}/{file}.md' if name else '[none]'
        text = re.sub(rf'^{label}:\s*\S+', f'{label}:\n{ref}', text, count=1, flags=re.MULTILINE)
    if plan:
        text = _project_plan(text, plan)
    else:
        for field in ('Current Focus', 'Current Phase', 'Current Blockers'):
            text = _replace_index_section(text, field, 'None.')
        text = _replace_index_section(text, 'Next Action', 'Resume a suspended scope or open new work.')
    scopes.check_pointers(text, name)
    return text


def cmd_suspend(args) -> int:
    planning = core.require_planning_root(Path.cwd())
    name = scopes.current(planning)
    if not name:
        raise PlanError('No active scope to suspend.')
    source = planning / 'releases' / name
    scopes.resumable(source)
    scopes.directories(planning / 'suspended')
    scopes.move(source, planning / 'suspended' / name, _transition_index(planning))
    print(f'Suspended {name}. Resume with: plan.py resume {name}')
    return 0


def cmd_resume(args) -> int:
    name, _ = core.validate_scope_name(args.scope)
    planning = core.require_planning_root(Path.cwd())
    if scopes.current(planning):
        raise PlanError('Close or suspend the active scope before resuming another.')
    source = planning / 'suspended' / name
    if source not in scopes.directories(source.parent):
        raise PlanError(f'No suspended scope {name}. Run: plan.py status --suspended')
    plan = scopes.resumable(source)
    scopes.move(source, planning / 'releases' / name, _transition_index(planning, name, plan))
    print(f'Resumed {name}. Run: plan.py brief --git')
    return 0


def _working_documents(planning):
    yield from sorted(planning.glob('*.md'))
    yield from sorted(planning.glob('releases/*/*.md'))


def cmd_compact(args) -> int:
    planning = core.require_planning_root(Path.cwd())
    problems = 0

    print("== Budget check ==")
    for path in _working_documents(planning):
        lines = core.count_lines(path)
        state = core.budget_state(path.name, lines)
        if state != "OK":
            problems += 1
            rel = path.relative_to(planning).as_posix()
            soft, hard = BUDGETS[path.name]
            print(f"  {rel}: {lines} lines ({state}; soft {soft}, hard {hard})")
    if problems == 0:
        print("  All planning files within budget.")

    print("== Illegal planning files ==")
    illegal = core.illegal_planning_files(planning)
    if illegal:
        for name in illegal:
            print(f"  ILLEGAL: {name} (allowed: {sorted(ALLOWED_FILENAMES)})")
    else:
        print("  None.")

    print("== INDEX pointers ==")
    index_path = planning / "INDEX.md"
    if not index_path.is_file():
        print("  ERROR: INDEX.md missing.")
        problems += 1
    else:
        index = core.parse_index(index_path)
        if index.release_path and not (planning / index.release_path).is_dir():
            problems += 1
            print(f"  ERROR: active release path missing: {index.release_path}")
        elif not index.next_action:
            print("  WARNING: INDEX Next Action is empty.")
        else:
            print("  OK.")

    print("== LOG rotation ==")
    rotated = _rotate_oversized_logs(planning)
    if rotated:
        for entry in rotated:
            print(f"  Rotated: {entry}")
    else:
        print("  No LOG.md over hard limit.")

    print()
    print("Semantic compaction (summarizing phases, merging findings,")
    print("promoting knowledge) is agent work — see SKILL.md 'Compaction'.")
    return 0


def _rotate_oversized_logs(planning: Path) -> list:
    """T-106: rotate oversized LOGs into collision-safe archive names.

    Archives are named {release}-LOG-{YYYYMMDD}-{NNN}.md; the counter
    increments until the name is free, so repeated rotations on the same
    day never overwrite an existing archive.
    """
    rotated = []
    for log in sorted(planning.glob("releases/*/LOG.md")):
        lines = core.read_text(log).splitlines()
        _, hard = BUDGETS["LOG.md"]
        if len(lines) <= hard:
            continue
        stamp = date.today().strftime("%Y%m%d")
        dest_dir = planning / LOG_ROTATE_DIR
        dest_dir.mkdir(parents=True, exist_ok=True)
        n = 1
        dest = dest_dir / f"{log.parent.name}-LOG-{stamp}-{n:03d}.md"
        while dest.exists():
            n += 1
            dest = dest_dir / f"{log.parent.name}-LOG-{stamp}-{n:03d}.md"
        shutil.copyfile(log, dest)

        current_state = core.section_body(core.read_text(log), "Current State") or ""
        tail = lines[-LOG_KEEP_LINES:]
        new_text = (
            "# Work Log\n\n## Current State\n\n"
            + current_state
            + "\n\n## Recent Activity\n\n"
            + f"(Older entries rotated to {LOG_ROTATE_DIR}/{dest.name} on {stamp}.)\n\n"
            + "\n".join(tail)
            + "\n"
        )
        core.write_text(log, new_text)
        rotated.append(f"{log.relative_to(planning).as_posix()} -> {dest.relative_to(planning).as_posix()}")
    return rotated


def cmd_close(args) -> int:
    """T-105 / v1.2.0 T-005: mechanical close is the FINAL commit of a scope."""
    scope_name, is_task = core.validate_scope_name(args.version)
    discard = bool(getattr(args, "discard", False))
    if discard and not is_task:
        raise PlanError(
            "--discard is only supported for task scopes; releases must be archived."
        )

    planning = core.require_planning_root(Path.cwd())
    release_dir = planning / "releases" / scope_name
    archive_dir = planning / "archive" / scope_name

    if not release_dir.is_dir():
        kind_label = "task" if is_task else "release"
        raise PlanError(f"No active {kind_label} {scope_name} at {release_dir}.")
    if not discard and archive_dir.exists():
        raise PlanError(f"Archive target {archive_dir} already exists.")

    plan = None
    plan_path = release_dir / "PLAN.md"
    if not plan_path.is_file():
        if not args.force:
            raise PlanError(
                f"PLAN.md missing for {scope_name}. "
                "A scope cannot be closed without its canonical plan."
            )
    else:
        plan = core.parse_plan(plan_path)
        if not args.force:
            if not plan.phases:
                raise PlanError(
                    "PLAN.md contains no phases. "
                    "Define and complete at least one phase "
                    "before closing, or re-run with --force."
                )
            blocked = plan.not_complete_phases
            if blocked:
                kind_cap = "Task" if is_task else "Release"
                raise PlanError(
                    f"{kind_cap} {scope_name} has phases that are not complete: "
                    f"{', '.join(blocked)}. Finish them or re-run with --force."
                )
            if plan.status != "complete":
                raise PlanError(
                    f"PLAN ## Status is {plan.status!r}; set it to 'complete' "
                    "after semantic close, or re-run with --force."
                )

    if not is_task:
        summary = release_dir / "SUMMARY.md"
        if not summary.is_file() and not args.force:
            raise PlanError(
                f"SUMMARY.md missing for {scope_name}. Generate the release summary "
                "first (see SKILL.md 'Release Closing'), or re-run with --force."
            )

    required_closeout = TASK_CLOSEOUT_ITEMS if is_task else CLOSEOUT_ITEMS
    if plan is not None and not args.force:
        if plan.closeout is None:
            raise PlanError(
                f"PLAN.md for {scope_name} has no '## Closeout' checklist. "
                "Add the closeout checklist and complete it, or re-run with --force."
            )
        unchecked = plan.unchecked_closeout_for(required_closeout)
        if unchecked:
            raise PlanError(
                "PLAN closeout is incomplete:\n- " + "\n".join(unchecked)
            )

    if discard:
        shutil.rmtree(release_dir)
    else:
        archive_dir.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(release_dir), str(archive_dir))

    index_path = planning / "INDEX.md"
    if index_path.is_file():
        index = core.parse_index(index_path)
        if index.active_release == scope_name or index.release_path == f"releases/{scope_name}":
            clear_active_release(planning)

    if is_task:
        if discard:
            print(f"Closed task {scope_name} (discarded).")
        else:
            print(f"Closed task {scope_name}.")
            print("Task moved to archive.")
        print("Active task cleared.")
    else:
        print(f"Closed {scope_name}.")
        print("Release moved to archive.")
        print("Active release cleared.")
    return 0


def cmd_doctor(args) -> int:
    start = Path.cwd()
    failures = 0
    warnings = 0

    def fail(msg):
        nonlocal failures
        failures += 1
        print(f"FAIL    {msg}")

    def warn(msg):
        nonlocal warnings
        warnings += 1
        print(f"WARN    {msg}")

    def ok(msg):
        print(f"OK      {msg}")

    planning = core.find_planning_root(start)
    if planning is None:
        fail(f"{PLANNING_DIR}/ not found from {start} upward")
        print(f"\ndoctor: 1 failure, 0 warnings")
        return 1
    ok(f"{PLANNING_DIR}/ exists at {planning}")

    index_path = planning / "INDEX.md"
    if index_path.is_file():
        ok("INDEX.md exists")
        index = core.parse_index(index_path)
    else:
        fail("INDEX.md missing")
        index = None

    local_mode = core.is_local_mode(index)
    if local_mode:
        ok("local mode (PROJECT.md / ROADMAP.md managed externally)")
    else:
        for name in ("PROJECT.md", "ROADMAP.md"):
            if (planning / name).is_file():
                ok(f"{name} exists")
            else:
                fail(f"{name} missing")

    for name in ("releases", "archive"):
        directory = planning / name
        if directory.is_dir():
            ok(f"{name}/ exists")
        elif directory.exists():
            fail(f"{name}/ is not a directory")
        # A clean Git checkout omits empty directories. Missing active
        # targets are still diagnosed by the INDEX checks below.

    releases_dir = planning / "releases"
    release_dirs = (
        [d for d in sorted(releases_dir.iterdir()) if d.is_dir()]
        if releases_dir.is_dir()
        else []
    )
    # T-103: more than one active scope is a hard failure.
    if len(release_dirs) > 1:
        fail(f"multiple active release directories: {', '.join(d.name for d in release_dirs)}")
    elif len(release_dirs) == 1:
        ok(f"single active release directory: {release_dirs[0].name}")

    try:
        paused = scopes.directories(planning / 'suspended')
    except PlanError as exc:
        fail(str(exc))
        paused = []
    for entry in paused:
        if (releases_dir / entry.name).exists():
            fail(f'{entry.name} exists in both releases/ and suspended/')
        try:
            scopes.resumable(entry)
        except (PlanError, UnicodeError, OSError) as exc:
            fail(f'suspended/{entry.name}: {exc}')
    if index is not None:
        try:
            scopes.check_pointers(core.read_text(index_path), release_dirs[0].name if release_dirs else '')
        except PlanError as exc:
            fail(str(exc))

    plan = None
    if release_dirs:
        active = release_dirs[0]
        is_task = not core.is_release_version(active.name)
        for name in ("PLAN.md", "KNOWLEDGE.md", "LOG.md"):
            if (active / name).is_file():
                ok(f"active release has {name}")
            else:
                fail(f"active release missing {active.name}/{name}")

        plan_path = active / "PLAN.md"
        if plan_path.is_file():
            text = core.read_text(plan_path)
            missing = [s for s in scopes.REQUIRED_SECTIONS if core.section_body(text, s) is None]
            if missing:
                fail(f"PLAN.md missing sections: {', '.join(missing)}")
            else:
                ok("PLAN.md section schema valid")

            plan = core.parse_plan(plan_path)
            if plan.status not in RELEASE_STATUSES:
                fail(f"PLAN release Status is invalid: {plan.status!r}")
            else:
                ok(f"PLAN release Status valid: {plan.status}")
            for phase in plan.invalid_phases:
                fail(
                    f"phase {phase.heading!r} has invalid status "
                    f"{phase.status!r} (allowed: {sorted(PHASE_STATUSES)})"
                )
            if plan.phases and not plan.invalid_phases:
                ok(f"all {len(plan.phases)} phase statuses valid")

            required_closeout = TASK_CLOSEOUT_ITEMS if is_task else CLOSEOUT_ITEMS
            if plan.closeout is None:
                warn(
                    "PLAN.md has no '## Closeout' section (pre-v1.1.2 plan); "
                    "add the checklist before close"
                )
            else:
                present = {c.text for c in plan.closeout}
                missing_items = [
                    item for item in required_closeout if item not in present
                ]
                if missing_items:
                    fail(
                        "PLAN.md Closeout missing required items: "
                        + ", ".join(missing_items)
                    )
                unchecked = [c.text for c in plan.closeout if not c.checked]
                if unchecked and plan.status == "complete":
                    fail(
                        "PLAN Status is 'complete' but closeout items are "
                        "unchecked: " + ", ".join(unchecked)
                    )
                elif not unchecked and not missing_items:
                    ok("PLAN closeout checklist complete")

    if index is not None:
        if release_dirs:
            actual = release_dirs[0].name
            if not index.active_release or index.active_release == "none":
                warn(
                    f"INDEX active release is none but releases/{actual} exists; "
                    "resolve manually"
                )
            elif index.active_release != actual:
                fail(
                    f"INDEX active release {index.active_release} != "
                    f"actual release directory {actual}"
                )
            elif index.release_path != f"releases/{actual}":
                fail(f"INDEX release path {index.release_path!r} != releases/{actual}")
            else:
                ok("INDEX active release matches actual directory")
        elif index.active_release and index.active_release != "none":
            fail(f"active release path invalid: {index.release_path or '(empty)'}")

        if not index.next_action:
            warn("INDEX Next Action is empty")
        else:
            ok("INDEX Next Action present")

        if plan is not None and index.active_release and index.active_release != "none":
            drifted = _drift(index, plan)
            if drifted:
                warn(
                    f"INDEX {', '.join(drifted)} is stale. Run: plan sync"
                )
            else:
                ok("INDEX matches PLAN current state")

    illegal = core.illegal_planning_files(planning)
    if illegal:
        for name in illegal:
            fail(f"illegal planning file: {name}")
    else:
        ok("no illegal planning filenames")

    for path in _working_documents(planning):
        if path.name not in BUDGETS:
            continue
        lines = core.count_lines(path)
        state = core.budget_state(path.name, lines)
        rel = path.relative_to(planning).as_posix()
        if state == "MUST COMPACT":
            fail(f"{rel}: {lines} lines exceeds hard budget {BUDGETS[path.name][1]}")
        elif state == "COMPACT RECOMMENDED":
            warn(f"{rel}: {lines} lines exceeds soft budget {BUDGETS[path.name][0]}")

    print(f"\ndoctor: {failures} failure(s), {warnings} warning(s)")
    return 1 if failures else 0
