"""Tests for spwf.strict.run (doctor --strict extension)."""

import sys
from argparse import Namespace
from pathlib import Path

SKILL_SCRIPTS = (
    Path(__file__).resolve().parent.parent
    / ".agents" / "skills" / "planscope" / "scripts"
)
sys.path.insert(0, str(SKILL_SCRIPTS))

from spwf import strict  # noqa: E402

from conftest import init_project, run_plan  # noqa: E402


def _strict(cwd, monkeypatch):
    monkeypatch.chdir(cwd)
    return strict.run(Namespace())


def test_strict_idle_init_ignores_template_placeholders(tmp_path, monkeypatch):
    init_project(tmp_path)
    assert _strict(tmp_path, monkeypatch) == 0


def test_strict_standard_open_template_passes(tmp_path, monkeypatch):
    init_project(tmp_path)
    assert run_plan("open", "v0.1", cwd=tmp_path).returncode == 0
    assert _strict(tmp_path, monkeypatch) == 0


def test_strict_flags_invalid_current_task(tmp_path, monkeypatch):
    planning = init_project(tmp_path)
    assert run_plan("open", "v0.1", cwd=tmp_path).returncode == 0
    plan = planning / "releases" / "v0.1" / "PLAN.md"
    plan.write_text(
        plan.read_text(encoding="utf-8").replace("Task:\nT-001", "Task:\nT-999"),
        encoding="utf-8",
    )
    assert _strict(tmp_path, monkeypatch) == 1


def test_strict_flags_completed_current_task(tmp_path, monkeypatch):
    planning = init_project(tmp_path)
    assert run_plan("open", "v0.1", cwd=tmp_path).returncode == 0
    plan = planning / "releases" / "v0.1" / "PLAN.md"
    plan.write_text(
        plan.read_text(encoding="utf-8").replace("- [ ] T-001", "- [x] T-001"),
        encoding="utf-8",
    )
    assert _strict(tmp_path, monkeypatch) == 1


def test_strict_flags_blockers(tmp_path, monkeypatch):
    planning = init_project(tmp_path)
    assert run_plan("open", "v0.1", cwd=tmp_path).returncode == 0
    plan = planning / "releases" / "v0.1" / "PLAN.md"
    plan.write_text(
        plan.read_text(encoding="utf-8").replace("## Blockers\n\nNone.", "## Blockers\n\nWaiting on API key"),
        encoding="utf-8",
    )
    assert _strict(tmp_path, monkeypatch) == 1


def test_strict_flags_premature_completion(tmp_path, monkeypatch):
    planning = init_project(tmp_path)
    assert run_plan("open", "v0.1", cwd=tmp_path).returncode == 0
    plan = planning / "releases" / "v0.1" / "PLAN.md"
    text = plan.read_text(encoding="utf-8").replace("## Status\n\nin_progress", "## Status\n\ncomplete")
    for item in (
        "Acceptance criteria verified", "Durable findings classified",
        "Durable project rules promoted to authoritative repository sources where applicable",
        "Release evidence written to its durable destination where applicable",
        "Superseded planning copies removed or compressed",
        "PROJECT.md contains no avoidable duplicate of an authoritative project rule",
        "ROADMAP.md updated", "SUMMARY.md created",
    ):
        text = text.replace(f"- [ ] {item}", f"- [x] {item}")
    plan.write_text(text, encoding="utf-8")
    assert _strict(tmp_path, monkeypatch) == 1


def test_strict_flags_active_index_placeholder(tmp_path, monkeypatch):
    planning = init_project(tmp_path)
    assert run_plan("open", "v0.1", cwd=tmp_path).returncode == 0
    index = planning / "INDEX.md"
    index.write_text(
        index.read_text(encoding="utf-8").replace("## Current Focus\n\nNot selected.", "## Current Focus\n\n[task ID and short description]"),
        encoding="utf-8",
    )
    assert _strict(tmp_path, monkeypatch) == 1
