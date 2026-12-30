"""Black-box tests for progress commands (PLAN/LOG updates, sync, human closeout)."""

from conftest import init_project, run_plan


def _open_scope(tmp_path, scope="v0.1"):
    planning = init_project(tmp_path)
    result = run_plan("open", scope, cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    return planning / "releases" / scope


def test_done_checks_task_keeps_ids_and_closeout_human(tmp_path):
    scope = _open_scope(tmp_path)
    result = run_plan("done", "T-001", cwd=tmp_path)
    assert result.returncode == 0, result.stderr

    plan_text = (scope / "PLAN.md").read_text(encoding="utf-8")
    assert "- [x] T-001 [task]" in plan_text
    assert "- [ ] T-002 [task]" in plan_text
    assert "### PH1 [title]" in plan_text and "### PH2 [title]" in plan_text
    assert "Task:\nT-002" in plan_text
    # Closeout and release Status stay for the human.
    assert plan_text.count("- [x]") == 1
    status_body = plan_text.split("## Status\n\n", 1)[1].split("\n\n", 1)[0]
    assert status_body == "in_progress"

    index = (scope.parents[1] / "INDEX.md").read_text(encoding="utf-8")
    assert "T-002" in index


def test_done_last_task_completes_phase_without_renumbering(tmp_path):
    scope = _open_scope(tmp_path)
    for task_id in ("T-001", "T-002"):
        result = run_plan("done", task_id, cwd=tmp_path)
        assert result.returncode == 0, result.stderr
    plan = (scope / "PLAN.md").read_text(encoding="utf-8")
    ph1 = plan.split("### PH1", 1)[1].split("### PH2", 1)[0]
    assert "Status:\ncomplete" in ph1
    assert "T-003" in plan


def test_start_block_next_update_plan_and_sync_index(tmp_path):
    scope = _open_scope(tmp_path)
    result = run_plan("start", "T-003", cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    plan = (scope / "PLAN.md").read_text(encoding="utf-8")
    assert "PH2" in plan and "T-003" in plan

    result = run_plan("block", "T-003", "--reason", "waiting on API key", cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    index = (scope.parents[1] / "INDEX.md").read_text(encoding="utf-8")
    assert "waiting on API key" in index

    result = run_plan("next", "T-003 inspect credentials", cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    index = (scope.parents[1] / "INDEX.md").read_text(encoding="utf-8")
    assert "T-003 inspect credentials" in index


def test_checkpoint_records_log_and_plan(tmp_path):
    scope = _open_scope(tmp_path)
    result = run_plan(
        "checkpoint",
        "--next", "T-001 continue wiring",
        "--done", "wired parser",
        "--pending", "edge-case tests",
        cwd=tmp_path,
    )
    assert result.returncode == 0, result.stderr

    plan = (scope / "PLAN.md").read_text(encoding="utf-8")
    log = (scope / "LOG.md").read_text(encoding="utf-8")
    for text in (plan, log):
        assert "wired parser" in text
        assert "edge-case tests" in text
        assert "T-001 continue wiring" in text
    assert "- [ ] Acceptance criteria verified" in plan

    index = (scope.parents[1] / "INDEX.md").read_text(encoding="utf-8")
    assert "T-001 continue wiring" in index


def test_invalid_inputs_fail(tmp_path):
    _open_scope(tmp_path)
    assert run_plan("done", "T-999", cwd=tmp_path).returncode != 0
    assert run_plan("block", "T-001", "--reason", "  ", cwd=tmp_path).returncode != 0
