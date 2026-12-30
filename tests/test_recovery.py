"""Consumer-visible recovery boundaries across small and long-lived projects."""

import re
import subprocess

import pytest

from conftest import init_project, run_plan


@pytest.fixture
def scope(tmp_path):
    root = init_project(tmp_path)
    assert run_plan('open', '--task', 'recover', cwd=tmp_path).returncode == 0
    return root / 'releases' / 'recover'


@pytest.mark.parametrize('size,archives', [(5, 1), (25, 20), (100, 100)])
def test_recovery_scale(tmp_path, scope, size, archives):
    root = scope.parent.parent
    for i in range(archives):
        historical = root / 'archive' / str(i)
        historical.mkdir()
        (historical / 'KNOWLEDGE.md').write_text('## Historical only\nsecret')
    path = scope / 'PLAN.md'
    text = path.read_text(encoding='utf-8')
    tasks = [f'- [x] T-{i:03} finished' for i in range(1, size)]
    tasks.append(f'- [ ] T-{size:03} 正在处理' + '长' * 4000)
    tasks.extend(f'- [ ] T-{size+i:03} ' + 'a' * 300 for i in range(1, 10))
    text = text.replace('T-001', f'T-{size:03}').replace(f'- [ ] T-{size:03} [task]', '\n'.join(tasks))
    text = text.replace('[single concrete action]', '验证结果' + 'b' * 5000)
    text = text.replace('[one clear task objective]', 'Goal\n' * 1000)
    text = text.replace('## Blockers\n\nNone.', '## Blockers\n\nDependency ' + 'c' * 4000)
    text = text.replace('## Recent Errors\n\nNone.', '## Recent Errors\n\n' + '\n'.join(f'- error {i} ' + 'd' * 500 for i in range(5)))
    path.write_text(text, encoding='utf-8')
    result = run_plan('brief', '--git', cwd=tmp_path)
    out = result.stdout
    assert result.returncode == 0, result.stderr
    assert len(out) <= 4000 and len(out.splitlines()) <= 65
    assert f'T-{size:03} 正在处理' in out and '验证结果' in out
    assert 'Dependency' in out and 'finished' not in out
    assert 'error 4' in out and 'error 0' not in out
    assert 'planscope sync' in out
    assert run_plan('sync', cwd=tmp_path).returncode == 0
    assert 'WARN:' not in run_plan('brief', cwd=tmp_path).stdout
    assert 'No matches' in run_plan('query', 'Historical', '--scope', 'all', cwd=tmp_path).stdout
    print(f'{size} tasks / {archives} archives: {len(out)} chars, {len(out.splitlines())} lines')


def test_query_order_and_continuation(tmp_path, scope):
    path = scope / 'KNOWLEDGE.md'
    path.write_text('## F-002\nmentions F-001\n## F-003\nTitle:\nF-001 details\n## F-001\nexact\n', encoding='utf-8')
    out = run_plan('query', 'f-001', '--limit', '2', cwd=tmp_path).stdout
    assert out.index('exact') < out.index('details') and 'mentions' not in out
    assert '--offset 2' in out
    assert 'mentions' in run_plan('query', 'f-001', '--offset', '2', cwd=tmp_path).stdout
    for flag, value in [('--limit', '0'), ('--offset', '-1')]:
        assert run_plan('query', 'f', flag, value, cwd=tmp_path).returncode == 2
    path.write_text(''.join(f'## F-{i:03}\nmatch ' + '文' * 3000 + '\n' for i in range(12)), encoding='utf-8')
    ids = []
    while len(ids) < 12:
        out = run_plan('query', 'match', '--offset', str(len(ids)), cwd=tmp_path).stdout
        hits = re.findall(r'^## F-(\d+)', out, re.M)
        assert 0 < len(hits) <= 5 and len(out) <= 6000 and '...' in out
        ids.extend(map(int, hits))
        if len(ids) < 12:
            assert f'--offset {len(ids)}' in out
    assert ids == list(range(12))


def test_visible_late_match_and_punctuated_id(tmp_path, scope):
    path = scope / 'KNOWLEDGE.md'
    path.write_text('## F-0100\nother\n## F-010: Detail\n' + '文' * 2000 + 'late marker', encoding='utf-8')
    assert 'F-010: Detail' in run_plan('query', 'f-010', '--limit', '1', cwd=tmp_path).stdout
    out = run_plan('query', 'LATE MARKER', cwd=tmp_path).stdout
    assert '## F-010: Detail' in out and 'late marker' in out and '...' in out


def test_wrapped_action_and_blocker_drift(tmp_path, scope):
    path = scope / 'PLAN.md'
    text = path.read_text(encoding='utf-8').replace('[single concrete action]', 'check\nthe receipt')
    text = text.replace('## Blockers\n\nNone.', '## Blockers\n\n- build\n- review')
    path.write_text(text, encoding='utf-8')
    assert run_plan('sync', cwd=tmp_path).returncode == 0
    out = run_plan('brief', cwd=tmp_path).stdout
    assert 'check the receipt' in out and '- build - review' in out and 'WARN' not in out
    path.write_text(text.replace('- review', '- approval'), encoding='utf-8')
    assert 'INDEX is stale' in run_plan('brief', cwd=tmp_path).stdout


def test_read_only_health(tmp_path, scope):
    path = scope / 'PLAN.md'
    path.write_text(path.read_text().replace('T-001 [task]', 'T-002 mismatch').replace('T-001 [single concrete action]', ''), encoding='utf-8')
    def snapshot():
        return {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in tmp_path.rglob('*.md')}
    before = snapshot()
    out = run_plan('brief', cwd=tmp_path).stdout
    assert 'Current task not found' in out and 'Set Next Action' in out
    for args in [('status',), ('doctor',), ('query', 'test')]:
        assert run_plan(*args, cwd=tmp_path).returncode == 0
    assert snapshot() == before


@pytest.mark.parametrize('ignored', [False, True])
def test_local_git_advice(tmp_path, ignored):
    subprocess.run(['git', 'init'], cwd=tmp_path, capture_output=True, check=True)
    rules = '.planning/\n' if ignored else '!.planning/\n'
    path = tmp_path / '.gitignore'
    path.write_text(rules)
    out = run_plan('init', '--local', cwd=tmp_path).stdout
    assert ('not ignored' in out) == (not ignored)
    assert path.read_text() == rules
