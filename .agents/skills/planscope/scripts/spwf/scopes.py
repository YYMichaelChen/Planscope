"""Validation and reversible moves for single-writer planning roots."""

from __future__ import annotations

import re
from pathlib import Path
from tempfile import NamedTemporaryFile

from . import core
from .core import PlanError


REQUIRED_SECTIONS = ("Objective", "Acceptance Criteria", "Status", "Current",
                     "Phases", "Blockers", "Next Action")
CONTEXT_LINKS = (('Active Plan', 'PLAN'), ('Active Knowledge', 'KNOWLEDGE'), ('Recent Log', 'LOG'))


def linked(path: Path) -> bool:
    return path.is_symlink() or (hasattr(path, 'is_junction') and path.is_junction())


def directories(group: Path) -> list[Path]:
    if linked(group) or (group.exists() and not group.is_dir()):
        raise PlanError(f"Expected a local directory: {group}")
    if not group.exists():  # Git does not preserve empty directories.
        return []
    entries = sorted(group.iterdir())
    for path in entries:
        if linked(path) or not path.is_dir():
            raise PlanError(f"Unexpected scope entry: {path}")
        core.validate_scope_name(path.name)
    return entries


def check_pointers(text: str, active: str) -> None:
    """Check both the routing key and the three derived Context Map links."""
    path = f'releases/{active}' if active else '[none]'
    body = core.section_body(text, 'Active Release') or ''
    lines = [s.strip() for s in body.splitlines() if s.strip()]
    initial = not active and lines == ['[version or none]', 'Path:', '[release path]']
    if not initial and lines != [active or 'none', 'Path:', path]:
        raise PlanError('INDEX.md active pointers disagree with releases/. Run: plan.py doctor')
    context = core.section_body(text, 'Context Map') or ''
    for label, file in CONTEXT_LINKS:
        expected = f'[release]/{file}.md' if initial else f'{path}/{file}.md' if active else '[none]'
        refs = re.findall(rf'^{label}:\s*(\S+)', context, re.MULTILINE)
        if refs != [expected]:
            raise PlanError(f'INDEX.md {label} must point to {expected}. Run: plan.py doctor')


def current(planning: Path) -> str:
    entries = directories(planning / 'releases')
    if len(entries) > 1:
        raise PlanError('Multiple active scopes. Run: plan.py doctor')
    name = entries[0].name if entries else ''
    index = planning / 'INDEX.md'
    if not index.is_file() or linked(index):
        raise PlanError('Expected a local INDEX.md. Run: plan.py doctor')
    check_pointers(core.read_text(index), name)
    return name


def resumable(scope: Path) -> core.PlanInfo:
    if linked(scope) or not scope.is_dir():
        raise PlanError(f'Missing or invalid scope: {scope}')
    for file in ('PLAN.md', 'KNOWLEDGE.md', 'LOG.md'):
        path = scope / file
        if linked(path) or not path.is_file():
            raise PlanError(f'Missing or invalid {scope.name}/{file}')
    for entry in scope.iterdir():
        if entry.name not in core.RELEASE_FILES or linked(entry) or not entry.is_file():
            raise PlanError(f'Unexpected scope file: {entry}')
    path = scope / 'PLAN.md'
    text = core.read_text(path)
    missing = [s for s in REQUIRED_SECTIONS if core.section_body(text, s) is None]
    if missing:
        raise PlanError(f"{path} missing sections: {', '.join(missing)}")
    plan = core.parse_plan(path)
    phase_id = plan.current_phase.split()[:1]
    active = [p for p in plan.phases if p.status == 'in_progress']
    if (plan.status != 'in_progress' or plan.invalid_phases or len(active) != 1
            or active[0].heading.split()[:1] != phase_id or not plan.current_task):
        raise PlanError(f'Invalid current phase, task or status in {path}')
    task = plan.current_task.split()[0]
    if not re.search(r'^-\s+(?:\[ \]\s+)?' + re.escape(task) + r'(?=\s|$)',
                     plan.phase_bodies[active[0].heading], re.MULTILINE):
        raise PlanError(f'Current task {task} is not open in {path}')
    action = plan.next_action.removeprefix(task).strip()
    if action.lower() in ('', 'none', 'none.', '(none recorded)', 'tbd') or re.fullmatch(r'\[.*\]', action):
        raise PlanError(f'Set a concrete Next Action in {path} first.')
    return plan


def move(source: Path, target: Path, index_text: str) -> None:
    """Stage INDEX next to its destination, then rename the directory and publish.

    A same-filesystem rename never falls back to a partial copy. Until the
    final replace succeeds INDEX still describes the original directory.
    """
    index = source.parents[1] / 'INDEX.md'
    target.parent.mkdir(exist_ok=True)
    if linked(target) or target.exists():
        raise PlanError(f'Target already exists: {target}')
    with NamedTemporaryFile(dir=index.parent, delete=False) as tmp:
        staged = Path(tmp.name)
    try:
        core.write_text(staged, index_text)
        staged.chmod(index.stat().st_mode)
        source.rename(target)
        try:
            staged.replace(index)
        except OSError as error:
            try:
                if source.exists() or linked(source):
                    raise FileExistsError(source)
                target.rename(source)
            except OSError as rollback:
                raise PlanError(
                    f'INDEX update failed ({error}); rollback failed ({rollback}). '
                    f'Keep INDEX.md unchanged. Back up {target}, move it back to '
                    f'{source} without overwriting anything, then run plan.py doctor.'
                ) from rollback
            raise PlanError(f'INDEX update failed; move rolled back: {error}') from error
    finally:
        staged.unlink(missing_ok=True)
