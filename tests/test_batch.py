"""Edge tests for spwf.batch.run (open --from-stdin)."""

import argparse
import io
import json
import sys
from pathlib import Path

import pytest

from conftest import SKILL_DIR, init_project

sys.path.insert(0, str(SKILL_DIR / "scripts"))

from spwf import batch, core, scopes  # noqa: E402
from spwf.core import PlanError  # noqa: E402


def _run(monkeypatch, cwd, payload, *, task=None, version=None, raw=None):
    monkeypatch.chdir(cwd)
    stdin = raw if raw is not None else json.dumps(payload)
    monkeypatch.setattr(sys, "stdin", io.StringIO(stdin))
    args = argparse.Namespace(task=task, version=version)
    return batch.run(args)


def test_batch_open_task_populates_plan(monkeypatch, tmp_path):
    init_project(tmp_path)
    payload = {
        "objective": "Ship batch open",
        "criteria": ["Works offline", "Passes doctor"],
        "phases": [
            {"title": "Foundation", "tasks": ["Add parser", "Add renderer"]},
            {"title": "Verify", "tasks": ["Run checks"]},
        ],
    }
    assert _run(monkeypatch, tmp_path, payload, task="batch-open") == 0

    planning = tmp_path / ".planning"
    plan_path = planning / "releases" / "batch-open" / "PLAN.md"
    plan = core.parse_plan(plan_path)
    assert plan.objective == "Ship batch open"
    assert plan.current_phase == "PH1"
    assert plan.current_task == "T-001"
    assert plan.next_action == "T-001 Add parser"
    assert [p.status for p in plan.phases] == ["in_progress", "pending"]
    assert "- [ ] T-002 Add renderer" in plan.phase_bodies["PH1 Foundation"]
    scopes.resumable(planning / "releases" / "batch-open")


def test_batch_open_release_default_criteria(monkeypatch, tmp_path):
    init_project(tmp_path)
    payload = {"objective": "Release 2", "phases": [{"title": "Only", "tasks": ["Do it"]}]}
    assert _run(monkeypatch, tmp_path, payload, version="v2.0") == 0
    text = core.read_text(tmp_path / ".planning" / "releases" / "v2.0" / "PLAN.md")
    assert "- [verifiable criterion]" not in text
    assert all(item in text for item in core.CLOSEOUT_ITEMS)


@pytest.mark.parametrize("raw", [
    "{not json",
    "[]",
    '{"phases": [{"title": "A", "tasks": ["x"]}]}',
    '{"objective": "  ", "phases": [{"title": "A", "tasks": ["x"]}]}',
    '{"objective": "Ok", "phases": []}',
    '{"objective": "Ok", "phases": ["just a string"]}',
    '{"objective": "Ok", "phases": [{"title": "A", "tasks": []}]}',
    '{"objective": "Ok", "phases": [{"title": "A", "tasks": [3]}]}',
    '{"objective": "Ok", "criteria": "nope", "phases": [{"title": "A", "tasks": ["x"]}]}',
])
def test_malformed_input_writes_nothing(monkeypatch, tmp_path, raw):
    planning = init_project(tmp_path)
    before_index = (planning / "INDEX.md").read_text(encoding="utf-8")
    with pytest.raises(PlanError):
        _run(monkeypatch, tmp_path, None, task="clean-task", raw=raw)
    assert not (planning / "releases" / "clean-task").exists()
    assert (planning / "INDEX.md").read_text(encoding="utf-8") == before_index


def test_active_scope_conflict_preserves_existing(monkeypatch, tmp_path):
    planning = init_project(tmp_path)
    _run(monkeypatch, tmp_path, {
        "objective": "First", "phases": [{"title": "A", "tasks": ["First task"]}]
    }, task="first-task")
    plan_path = planning / "releases" / "first-task" / "PLAN.md"
    before = plan_path.read_text(encoding="utf-8")
    with pytest.raises(PlanError):
        _run(monkeypatch, tmp_path, {
            "objective": "Second", "phases": [{"title": "B", "tasks": ["Other"]}]
        }, task="second-task")
    assert plan_path.read_text(encoding="utf-8") == before
    assert not (planning / "releases" / "second-task").exists()
