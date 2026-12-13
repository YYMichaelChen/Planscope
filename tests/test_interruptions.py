"""Exercise interruption boundaries through the installed CLI contract."""

import subprocess
from pathlib import Path

import pytest

from conftest import SKILL_DIR, run_plan


def cli(cwd, *args, code=0):
    result = run_plan(*args, cwd=cwd)
    assert result.returncode == code, (result.stdout, result.stderr)
    return result.stdout if code != 2 else result.stderr


def prepare(cwd, name='v2.0', local=False):
    cli(cwd, 'init', *(['--local'] if local else []))
    cli(cwd, 'open', *(['--task'] if not name.startswith('v') else []), name)
    root = cwd / '.planning'
    index = root / 'INDEX.md'
    index.write_text(index.read_text(encoding='utf-8').replace(
        '[only constraints immediately relevant to active work]', 'Keep synthetic data'), encoding='utf-8')
    active = root / 'releases' / name
    plan = active / 'PLAN.md'
    plan.write_text(plan.read_text(encoding='utf-8').replace('T-001', 'T-042').replace(
        '[single concrete action]', 'check saved progress').replace(
        '## Blockers\n\nNone.', '## Blockers\n\nWaiting on review'), encoding='utf-8')
    (active / 'KNOWLEDGE.md').write_bytes(b'## F-001\r\nprivate-original\r\n')
    (active / 'LOG.md').write_bytes(b'original log\r\n')
    return active


def snapshot(path):
    return {p.relative_to(path): p.read_bytes() for p in path.rglob('*') if p.is_file()}


@pytest.mark.parametrize('local', [True, False])
@pytest.mark.parametrize('name', ['v2.0', 'feature-one'])
def test_hotfix_return(tmp_path, name, local):
    active = prepare(tmp_path, name, local)
    root = active.parents[1]
    before = snapshot(active)
    cli(tmp_path, 'suspend')  # stale projection: PLAN wins on resume
    assert not active.exists() and snapshot(root / 'suspended' / name) == before
    assert name in cli(tmp_path, 'status', '--suspended')
    assert 'No matches' in cli(tmp_path, 'query', 'private-original', '--scope', 'all')
    idle = cli(tmp_path, 'brief')
    assert 'Keep synthetic data' in idle and 'Waiting on review' not in idle
    assert 'status --suspended' in idle and name not in idle
    active.parent.rmdir()  # checkout of a tree without tracked active work
    assert '0 failure' in cli(tmp_path, 'doctor')
    cli(tmp_path, 'open', *(['--task'] if name == 'feature-one' else []), name, code=2)
    cli(tmp_path, 'open', '--task', 'hotfix-login')
    cli(tmp_path, 'resume', name, code=2)
    task = root / 'releases' / 'hotfix-login'
    (task / 'KNOWLEDGE.md').write_bytes(b'## F-002\nhotfix-only\n')
    plan = task / 'PLAN.md'
    plan.write_text(plan.read_text(encoding='utf-8').replace('in_progress', 'complete')
                    .replace('- [ ]', '- [x]'), encoding='utf-8')
    cli(tmp_path, 'close', 'hotfix-login')
    cli(tmp_path, 'resume', name)
    assert snapshot(active) == before
    out = cli(tmp_path, 'brief', '--git')
    assert 'Current: PH1 / T-042' in out and 'check saved progress' in out
    assert 'Waiting on review' in out and 'Keep synthetic data' in out and 'WARN' not in out
    assert 'No matches' in cli(tmp_path, 'query', 'hotfix-only', '--scope', 'all')
    assert (root / 'INDEX.md').read_text(encoding='utf-8').count('[external]') == (2 if local else 0)
    assert '0 warning' in cli(tmp_path, 'doctor')


def test_refuse_invalid_or_overlapping_state(tmp_path):
    active = prepare(tmp_path)
    root = active.parents[1]
    index = root / 'INDEX.md'
    original = index.read_bytes()
    index.write_bytes(original.replace(b'releases/v2.0/PLAN.md', b'suspended/v2.0/PLAN.md'))
    cli(tmp_path, 'suspend', code=2)
    assert 'Active Plan' in cli(tmp_path, 'doctor', code=1)
    index.write_bytes(original)
    other = active.parent / 'second'
    other.mkdir()
    cli(tmp_path, 'suspend', code=2)
    other.rmdir()
    paused = root / 'suspended' / active.name
    paused.mkdir(parents=True)
    before = snapshot(root)
    cli(tmp_path, 'suspend', code=2)
    assert 'both' in cli(tmp_path, 'doctor', code=1) and snapshot(root) == before
    paused.rmdir()
    cli(tmp_path, 'suspend')
    cli(tmp_path, 'resume', '../v2.0', code=2)
    cli(tmp_path, 'resume', 'missing', code=2)
    plan = paused / 'PLAN.md'
    plan.write_bytes(b'\xff')
    assert 'v2.0' in cli(tmp_path, 'status', '--suspended')  # no decoding
    assert 'Scope: none' in cli(tmp_path, 'brief')
    cli(tmp_path, 'resume', active.name, code=2)
    plan.unlink()
    assert 'PLAN.md' in cli(tmp_path, 'doctor', code=1)
    cli(tmp_path, 'resume', active.name, code=2)
    assert not active.exists()


def test_concrete_next_action_required(tmp_path):
    cli(tmp_path, 'init')
    cli(tmp_path, 'open', '--task', 'unfinished')
    assert 'Next Action' in cli(tmp_path, 'suspend', code=2)
    assert not (tmp_path / '.planning/suspended').exists()


@pytest.mark.parametrize('resume', [False, True])
@pytest.mark.parametrize('failure', ['write', 'move', 'replace', 'rollback'])
def test_move_failures(tmp_path, monkeypatch, resume, failure):
    active = prepare(tmp_path)
    root = active.parents[1]
    if resume:
        cli(tmp_path, 'suspend')
    before = snapshot(root)
    monkeypatch.syspath_prepend(str(SKILL_DIR / 'scripts'))
    monkeypatch.chdir(tmp_path)
    import plan
    from spwf import core
    rename = Path.rename

    def fail(*args, **kwargs):
        raise OSError('injected failure')

    def fail_rollback(path, dest):
        if path.parent.name == ('releases' if resume else 'suspended'):
            fail()
        return rename(path, dest)

    if failure == 'write':
        monkeypatch.setattr(core, 'write_text', fail)
    elif failure == 'move':
        monkeypatch.setattr(Path, 'rename', fail)
    else:
        monkeypatch.setattr(Path, 'replace', fail)
        if failure == 'rollback':
            monkeypatch.setattr(Path, 'rename', fail_rollback)
    with pytest.raises((OSError, core.PlanError)) as error:
        args = plan.build_parser().parse_args(['resume', active.name] if resume else ['suspend'])
        args.func(args)
    if failure == 'rollback':
        assert 'move it back' in str(error.value) and 'doctor' in str(error.value)
        assert (root / 'INDEX.md').read_bytes() == before[Path('INDEX.md')]
        target = active if resume else root / 'suspended' / active.name
        assert (target / 'KNOWLEDGE.md').read_bytes() == b'## F-001\r\nprivate-original\r\n'
    else:
        assert snapshot(root) == before


def test_nested_git_worktree_isolation(tmp_path):
    def git(*args):
        subprocess.run(['git', *args], cwd=tmp_path, check=True, capture_output=True)

    git('init')
    git('-c', 'user.name=Test', '-c', 'user.email=test@example.org', 'commit', '--allow-empty', '-m', 'base')
    other = tmp_path / 'nested'
    git('worktree', 'add', '--detach', str(other))
    active = prepare(tmp_path)
    before = snapshot(active.parents[1])
    cli(other, 'brief', code=2)
    cli(other, 'suspend', code=2)
    prepare(other, 'parallel', local=True)
    cli(other, 'suspend')
    assert 'parallel' in cli(other, 'status', '--suspended')
    assert 'parallel' not in cli(tmp_path, 'status', '--suspended')
    assert snapshot(active.parents[1]) == before
