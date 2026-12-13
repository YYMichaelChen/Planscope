"""Core helpers for the planscope CLI.

All filesystem access goes through pathlib with explicit UTF-8
encoding so behaviour is identical on Windows and Unix.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

PLANNING_DIR = ".planning"

# Whitelist of legal planning filenames (design doc section 30).
ALLOWED_FILENAMES = {
    "INDEX.md",
    "PROJECT.md",
    "ROADMAP.md",
    "PLAN.md",
    "KNOWLEDGE.md",
    "LOG.md",
    "SUMMARY.md",
}

# Files that live at the top level of .planning/.
TOP_LEVEL_FILES = {"INDEX.md", "PROJECT.md", "ROADMAP.md"}

# Files allowed inside a single release/task scope directory.
RELEASE_FILES = {"PLAN.md", "KNOWLEDGE.md", "LOG.md", "SUMMARY.md"}

# Document budgets: filename -> (soft limit, hard review) in lines.
BUDGETS = {
    "INDEX.md": (80, 120),
    "PROJECT.md": (250, 400),
    "ROADMAP.md": (150, 250),
    "PLAN.md": (200, 300),
    "KNOWLEDGE.md": (200, 300),
    "LOG.md": (120, 180),
    "SUMMARY.md": (100, 150),
}

# Canonical phase states (v1.1.0 T-104). Anything else — including a
# missing Status — is invalid and must never pass the close gate.
PHASE_STATUSES = {"pending", "in_progress", "complete"}

# Canonical release/task-level PLAN Status values.
RELEASE_STATUSES = {"in_progress", "complete"}

# Canonical PLAN closeout checklist for SemVer releases (v1.1.2).
CLOSEOUT_ITEMS = (
    "Acceptance criteria verified",
    "Durable findings classified",
    "Durable project rules promoted to authoritative repository sources where applicable",
    "Release evidence written to its durable destination where applicable",
    "Superseded planning copies removed or compressed",
    "PROJECT.md contains no avoidable duplicate of an authoritative project rule",
    "ROADMAP.md updated",
    "SUMMARY.md created",
)

# Lightweight closeout checklist for task-scoped work (v1.2.0 T-005).
TASK_CLOSEOUT_ITEMS = (
    "Acceptance criteria verified",
    "Durable findings promoted or none needed",
    "Working state ready to clear",
)

VERSION_RE = re.compile(r"^v\d+\.\d+(?:\.\d+)?$")
TASK_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,40}$")

# Context Map markers indicating that PROJECT.md / ROADMAP.md are owned
# outside .planning/ (e.g. AGENTS.md + tracked docs/ in local mode).
LOCAL_MODE_MARKERS = {"[external]", "[none]"}

# Lines rotated out of LOG.md are kept here; archive/ is excluded from
# the illegal-filename check.
LOG_ROTATE_DIR = "archive/logs"

# LOG rotation keeps the Current State section plus at most this many
# trailing lines of Recent Activity.
LOG_KEEP_LINES = 60


class PlanError(Exception):
    """User-facing CLI error."""


def find_planning_root(start: Path) -> Optional[Path]:
    """Walk upward from *start* looking for a .planning directory.

    Stops at the git worktree root (a directory containing .git) after
    checking it: planning context must not leak across project boundaries.
    """
    current = start.resolve()
    for candidate in (current, *current.parents):
        planning = candidate / PLANNING_DIR
        if planning.is_dir():
            return planning
        if (candidate / ".git").exists():
            return None
    return None


def require_planning_root(start: Path) -> Path:
    root = find_planning_root(start)
    if root is None:
        raise PlanError(
            f"No {PLANNING_DIR}/ directory found from {start} upward. "
            "Run `plan.py init` first."
        )
    return root


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def count_lines(path: Path) -> int:
    return len(read_text(path).splitlines())


def section_body(text: str, heading: str) -> Optional[str]:
    """Return the body of a `## heading` section, or None.

    Matching is case-sensitive and ignores the heading level relative
    to deeper subsections: the body ends at the next heading of the
    same or higher level.
    """
    lines = text.splitlines()
    start = None
    level = 0
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("#"):
            hashes = len(stripped) - len(stripped.lstrip("#"))
            title = stripped[hashes:].strip()
            if start is None:
                if title == heading:
                    start = i + 1
                    level = hashes
            elif hashes <= level:
                return "\n".join(lines[start:i]).strip()
    if start is None:
        return None
    return "\n".join(lines[start:]).strip()


def first_value(body: str) -> str:
    """First non-empty, non-bracket-placeholder line of a section body."""
    for line in body.splitlines():
        s = line.strip()
        if s and not (s.startswith("[") and s.endswith("]")):
            return s
    return ""


def _working_value(text: str, heading: str) -> str:
    """Keep wrapped actions and all blocker bullets in a single projected line."""
    body = section_body(text, heading) or ''
    return ' '.join(line.strip() for line in body.splitlines() if first_value(line))


def _parse_context_map_refs(text: str) -> tuple[str, str]:
    """Extract Project: and Roadmap: targets from INDEX Context Map."""
    cmap = section_body(text, "Context Map") or ""
    lines = [l.strip() for l in cmap.splitlines() if l.strip()]
    project_ref = ""
    roadmap_ref = ""
    for i, line in enumerate(lines):
        if line == "Project:" and i + 1 < len(lines):
            project_ref = lines[i + 1]
        elif line == "Roadmap:" and i + 1 < len(lines):
            roadmap_ref = lines[i + 1]
    return project_ref, roadmap_ref


def _parse_constraints(text: str) -> list:
    """Extract non-placeholder bullet lines from Critical Constraints."""
    body = section_body(text, "Critical Constraints") or ""
    items = []
    for line in body.splitlines():
        s = line.strip()
        if not s:
            continue
        if s.startswith("- [") and s.endswith("]"):
            continue
        if s.startswith("[") and s.endswith("]"):
            continue
        items.append(s)
    return items


@dataclass
class IndexInfo:
    active_release: str
    release_path: str
    current_focus: str
    current_phase: str
    next_action: str
    blockers: str
    project_ref: str = ""
    roadmap_ref: str = ""
    constraints: list = field(default_factory=list)


def is_local_mode(index: Optional[IndexInfo]) -> bool:
    """True when INDEX marks Project and Roadmap as externally governed."""
    if index is None:
        return False
    return (
        index.project_ref in LOCAL_MODE_MARKERS
        and index.roadmap_ref in LOCAL_MODE_MARKERS
    )


def parse_index(index_path: Path) -> IndexInfo:
    text = read_text(index_path)

    active_body = section_body(text, "Active Release") or ""
    active_lines = [l.strip() for l in active_body.splitlines() if l.strip()]
    active_release = ""
    release_path = ""
    for i, line in enumerate(active_lines):
        if line.startswith("[") and line.endswith("]"):
            continue  # unfilled template placeholder
        if line == "Path:" and i + 1 < len(active_lines):
            candidate = active_lines[i + 1].rstrip("/")
            if not (candidate.startswith("[") and candidate.endswith("]")):
                release_path = candidate
            continue
        if not active_release and line != "Path:" and line != release_path:
            active_release = line

    def value_of(heading: str) -> str:
        body = section_body(text, heading)
        return first_value(body) if body is not None else ""

    project_ref, roadmap_ref = _parse_context_map_refs(text)

    return IndexInfo(
        active_release=active_release,
        release_path=release_path,
        current_focus=value_of("Current Focus"),
        current_phase=value_of("Current Phase"),
        next_action=_working_value(text, "Next Action"),
        blockers=_working_value(text, "Current Blockers"),
        project_ref=project_ref,
        roadmap_ref=roadmap_ref,
        constraints=_parse_constraints(text),
    )


@dataclass
class PhaseInfo:
    heading: str
    status: str  # raw status value; "" when the phase has no Status line


@dataclass
class CloseoutItem:
    text: str
    checked: bool


@dataclass
class PlanInfo:
    status: str
    current_phase: str
    current_task: str
    next_action: str
    blockers: str
    phases: list  # list[PhaseInfo], in document order
    # list[CloseoutItem] when a `## Closeout` section exists, else None
    # (legacy pre-v1.1.2 plan).
    closeout: Optional[list] = None
    objective: str = ""
    recent_errors: list = field(default_factory=list)
    phase_bodies: dict = field(default_factory=dict)

    def unchecked_closeout_for(self, required_items: tuple = CLOSEOUT_ITEMS) -> list:
        """Closeout items that block a normal close for *required_items*."""
        if self.closeout is None:
            return list(required_items)
        unchecked = [c.text for c in self.closeout if not c.checked]
        present = {c.text for c in self.closeout}
        unchecked += [item for item in required_items if item not in present]
        return unchecked

    @property
    def unchecked_closeout(self) -> list:
        """Closeout items blocking a normal SemVer release close."""
        return self.unchecked_closeout_for(CLOSEOUT_ITEMS)

    @property
    def open_phases(self) -> list:
        """Phase headings whose status is pending or in_progress."""
        return [p.heading for p in self.phases if p.status in ("pending", "in_progress")]

    @property
    def not_complete_phases(self) -> list:
        """Phase headings whose status is not exactly 'complete'."""
        return [p.heading for p in self.phases if p.status != "complete"]

    @property
    def invalid_phases(self) -> list:
        """Phases with a missing or non-canonical status value."""
        return [p for p in self.phases if p.status not in PHASE_STATUSES]


def _phase_status(body: str) -> str:
    """Extract the Status value of a phase section body ('' if absent)."""
    match = re.search(r"^Status:\s*\n?(\S+)?", body)
    if not match:
        return ""
    status = (match.group(1) or "").strip()
    if not status:
        following = body[match.end():].strip().splitlines()
        status = following[0].strip() if following else ""
    return status


def _parse_recent_errors(text: str) -> list:
    """Extract non-empty error entries from optional `## Recent Errors`."""
    body = section_body(text, "Recent Errors")
    if not body:
        return []
    entries = []
    for line in body.splitlines():
        s = line.strip()
        if not s or s.lower() in ("none", "none."):
            continue
        if s.startswith("[") and s.endswith("]"):
            continue
        entries.append(s)
    return entries


def parse_plan(plan_path: Path) -> PlanInfo:
    text = read_text(plan_path)

    def value_of(heading: str) -> str:
        body = section_body(text, heading)
        return first_value(body) if body is not None else ""

    objective_body = section_body(text, "Objective") or ""
    obj_lines = [
        l.strip()
        for l in objective_body.splitlines()
        if l.strip() and not (l.strip().startswith("[") and l.strip().endswith("]"))
    ]
    objective = " ".join(obj_lines)

    current_body = section_body(text, "Current") or ""
    current_lines = [l.strip() for l in current_body.splitlines() if l.strip()]
    phase = task = ""
    for i, line in enumerate(current_lines):
        if line == "Phase:" and i + 1 < len(current_lines):
            phase = current_lines[i + 1]
        elif line == "Task:" and i + 1 < len(current_lines):
            task = current_lines[i + 1]

    phases = []
    phase_bodies = {}
    for match in re.finditer(r"^###\s+(\S+.*)$", text, re.MULTILINE):
        heading = match.group(1).strip()
        body = section_body(text, heading) or ""
        phases.append(PhaseInfo(heading=heading, status=_phase_status(body)))
        phase_bodies[heading] = body

    closeout_body = section_body(text, "Closeout")
    closeout = None
    if closeout_body is not None:
        closeout = []
        for line in closeout_body.splitlines():
            match = re.match(r"^-\s*\[([ xX])\]\s*(.+?)\s*$", line.strip())
            if match:
                closeout.append(
                    CloseoutItem(text=match.group(2), checked=match.group(1) != " ")
                )

    return PlanInfo(
        status=value_of("Status"),
        current_phase=phase,
        current_task=task,
        next_action=_working_value(text, "Next Action"),
        blockers=_working_value(text, "Blockers"),
        phases=phases,
        closeout=closeout,
        objective=objective,
        recent_errors=_parse_recent_errors(text),
        phase_bodies=phase_bodies,
    )


def query_markdown_sections(text: str, term: str, heading_prefix: str = "## ") -> list:
    """Return matching sections split by *heading_prefix* (case-insensitive)."""
    needle = term.lower()
    lines = text.splitlines()
    blocks = []
    current_header = None
    current_lines: list[str] = []

    for line in lines:
        if line.startswith(heading_prefix):
            if current_header is not None:
                blocks.append((current_header, "\n".join(current_lines).strip()))
            current_header = line
            current_lines = [line]
        elif current_header is not None:
            if heading_prefix == "### " and line.startswith("## "):
                blocks.append((current_header, "\n".join(current_lines).strip()))
                current_header = None
            else:
                current_lines.append(line)

    if current_header is not None:
        blocks.append((current_header, "\n".join(current_lines).strip()))

    return [body for _, body in blocks if needle in body.lower()]


def budget_state(filename: str, lines: int) -> str:
    soft, hard = BUDGETS.get(filename, (0, 0))
    if not soft:
        return "OK"
    if lines > hard:
        return "MUST COMPACT"
    if lines > soft:
        return "COMPACT RECOMMENDED"
    return "OK"


def illegal_planning_files(planning_root: Path) -> list:
    """Files that violate the planning filename whitelist.

    Checked at the top level of .planning/ and inside each release/task
    directory. archive/ content is exempt (historical material).
    """
    illegal = []
    for child in sorted(planning_root.iterdir()):
        if child.is_dir():
            if child.name not in ("releases", "suspended", "archive"):
                illegal.append(child.relative_to(planning_root).as_posix() + "/")
        elif child.name not in ALLOWED_FILENAMES:
            illegal.append(child.relative_to(planning_root).as_posix())
    for group in ("releases",):
        group_dir = planning_root / group
        if not group_dir.is_dir():
            continue
        for release in sorted(group_dir.iterdir()):
            if not release.is_dir():
                illegal.append(release.relative_to(planning_root).as_posix())
                continue
            for child in sorted(release.iterdir()):
                if child.is_file() and child.name not in RELEASE_FILES:
                    illegal.append(child.relative_to(planning_root).as_posix())
                elif child.is_dir():
                    illegal.append(child.relative_to(planning_root).as_posix() + "/")
    return illegal


def templates_dir() -> Path:
    # core.py -> spwf/ -> scripts/ -> planscope/ -> templates/
    return Path(__file__).resolve().parents[2] / "templates"


def render_template(name: str, version: str = "") -> str:
    text = read_text(templates_dir() / name)
    if version:
        text = text.replace("[version]", version)
    return text


def render_task_plan(slug: str) -> str:
    """Render a lightweight task-scoped PLAN.md (v1.2.0 T-005)."""
    closeout = "\n".join(f"- [ ] {item}" for item in TASK_CLOSEOUT_ITEMS)
    return (
        f"# Task {slug}\n\n"
        "## Objective\n\n"
        "[one clear task objective]\n\n"
        "## Acceptance Criteria\n\n"
        "- [verifiable criterion]\n\n"
        "## Status\n\n"
        "in_progress\n\n"
        "## Current\n\n"
        "Phase:\n"
        "PH1\n\n"
        "Task:\n"
        "T-001\n\n"
        "## Phases\n\n"
        "### PH1 [title]\n\n"
        "Status:\n"
        "in_progress\n\n"
        "Tasks:\n\n"
        "- [ ] T-001 [task]\n\n"
        "## Recent Errors\n\n"
        "None.\n\n"
        "## Blockers\n\n"
        "None.\n\n"
        "## Next Action\n\n"
        "T-001 [single concrete action]\n\n"
        "## Closeout\n\n"
        f"{closeout}\n"
    )


def is_release_version(name: str) -> bool:
    return bool(VERSION_RE.match(name))


def validate_version(version: str) -> str:
    if not VERSION_RE.match(version):
        raise PlanError(
            f"Invalid version {version!r}. Expected format: vX.Y or vX.Y.Z "
            "(e.g. v0.8, v1.1.0)."
        )
    return version


def validate_task_slug(slug: str) -> str:
    if slug == "none" or is_release_version(slug) or not TASK_SLUG_RE.match(slug):
        raise PlanError(
            f"Invalid task slug {slug!r}. Expected lowercase kebab-case "
            "(2-41 chars, e.g. tauri-cutover, fix-ipc) and not a version string."
        )
    return slug


def validate_scope_name(name: str) -> tuple[str, bool]:
    """Validate *name* as either a SemVer release or a task slug.

    Returns ``(name, is_task)``.
    """
    if is_release_version(name):
        return name, False
    if name != "none" and TASK_SLUG_RE.match(name):
        return name, True
    raise PlanError(
        f"Invalid scope {name!r}. Expected a version (vX.Y / vX.Y.Z) "
        "or a lowercase task slug (e.g. tauri-cutover)."
    )
