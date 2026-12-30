"""Edge tests for batch open (`open --from-stdin`)."""

import json

import pytest

from conftest import init_project, run_plan


def _run(cwd, payload, *, task=None, version=None, raw=None):
    stdin = raw if raw is not None else json.dumps(payload)
    args = ["open"]
    if task is not None:
        args += ["--task", task]
    else:
        args.append(version)
    args.append("--from-stdin")
    return run_plan(*args, cwd=cwd, input=stdin)


def test_batch_open_task_populates_plan(tmp_path):
    init_project(tmp_path)
    payload = {
        "objective": "Ship batch open",
        "criteria": ["Works offline", "Passes doctor"],
        "phases": [
            {"title": "Foundation", "tasks": ["Add parser", "Add renderer"]},
            {"title": "Verify", "tasks": ["Run checks"]},
        ],
    }
    result = _run(tmp_path, payload, task="batch-open")
    assert result.returncode == 0, result.stderr

    scope = tmp_path / ".planning" / "releases" / "batch-open"
    plan = (scope / "PLAN.md").read_text(encoding="utf-8")
    assert "Ship batch open" in plan
    assert "- Works offline" in plan
    assert "- Passes doctor" in plan
    assert "Phase:\nPH1" in plan
    assert "Task:\nT-001" in plan
    assert "T-001 Add parser" in plan
    assert "### PH1 Foundation" in plan
    assert "Status:\nin_progress" in plan
    assert "- [ ] T-001 Add parser" in plan
    assert "- [ ] T-002 Add renderer" in plan
    assert "### PH2 Verify" in plan
    assert "- [ ] T-003 Run checks" in plan
    assert (scope / "LOG.md").is_file()
    assert (scope / "KNOWLEDGE.md").is_file()


def test_batch_open_release_default_criteria(tmp_path):
    init_project(tmp_path)
    payload = {"objective": "Release 2", "phases": [{"title": "Only", "tasks": ["Do it"]}]}
    result = _run(tmp_path, payload, version="v2.0")
    assert result.returncode == 0, result.stderr
    text = (tmp_path / ".planning" / "releases" / "v2.0" / "PLAN.md").read_text(encoding="utf-8")
    assert "- [verifiable criterion]" not in text
    assert "## Closeout" in text
    assert "- [ ] Acceptance criteria verified" in text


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
def test_malformed_input_writes_nothing(tmp_path, raw):
    planning = init_project(tmp_path)
    before_index = (planning / "INDEX.md").read_text(encoding="utf-8")
    result = _run(tmp_path, None, task="clean-task", raw=raw)
    assert result.returncode != 0
    assert not (planning / "releases" / "clean-task").exists()
    assert (planning / "INDEX.md").read_text(encoding="utf-8") == before_index


def test_active_scope_conflict_preserves_existing(tmp_path):
    planning = init_project(tmp_path)
    first = _run(tmp_path, {
        "objective": "First", "phases": [{"title": "A", "tasks": ["First task"]}]
    }, task="first-task")
    assert first.returncode == 0, first.stderr
    plan_path = planning / "releases" / "first-task" / "PLAN.md"
    before = plan_path.read_text(encoding="utf-8")
    second = _run(tmp_path, {
        "objective": "Second", "phases": [{"title": "B", "tasks": ["Other"]}]
    }, task="second-task")
    assert second.returncode != 0
    assert plan_path.read_text(encoding="utf-8") == before
    assert not (planning / "releases" / "second-task").exists()
