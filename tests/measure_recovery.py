"""Run with a skill directory argument, in a fresh process per version.

CLI-only replay: time the command in process, not a host or a model. Test
labels and fixture sources are fixed independently of candidate output.
"""

import contextlib
import io
import os
import re
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ARCHIVED = ROOT / '.planning/archive/v1.2.0'
SIZES = (1, 10, 30, 100)


def exercise(cli, project):
    def command(*args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(args)
        assert code == 0, args
        return out.getvalue()

    os.chdir(project)
    command('init', '--local')
    command('open', '--task', 'replay')
    root = project / '.planning'
    active = root / 'releases/replay'
    index = root / 'INDEX.md'
    index.write_text(index.read_text(encoding='utf-8').replace(
        '[only constraints immediately relevant to active work]', 'Use synthetic roots only'), encoding='utf-8')
    plan = active / 'PLAN.md'
    local = plan.read_text(encoding='utf-8').replace('[task]', 'Check candidate').replace(
        '[single concrete action]', 'Review evidence\nagainst the signed build').replace(
        '## Blockers\n\nNone.', '## Blockers\n\n- Review pending\n- Missing receipt')
    sample = (ARCHIVED / 'PLAN.md').read_text(encoding='utf-8')
    history = sample.replace('## Status\n\ncomplete', '## Status\n\nin_progress').replace(
        '### P4 Verification, Plugin Sync & Dogfood Closeout\n\nStatus:\ncomplete',
        '### P4 Verification, Plugin Sync & Dogfood Closeout\n\nStatus:\nin_progress').replace(
        '- [x] T-011', '- [ ] T-011')
    labels = ('Current: PH1 / T-001', 'Review evidence', 'against the signed build',
              'Review pending', 'Missing receipt', 'Use synthetic roots only')
    cases = {
        'fresh': (history, ('Current: P4 / T-011', 'Dogfood', 'run mechanical', 'Blockers: None.', 'Use synthetic roots only')),
        'compacted': (local, labels),
        'retry': (local.replace('## Recent Errors\n\nNone.', '## Recent Errors\n\n- lock\n- timeout\n- retry stopped'),
                  (*labels, 'lock', 'timeout', 'retry stopped')),
        'close': (sample, ('status: complete', 'Current: P4 / T-011', 'run mechanical', 'Blockers: None.')),
    }
    times, passed = [], 0
    for size in SIZES:
        for i in range(size):
            folder = root / 'archive' / str(i)
            if not folder.exists():
                folder.mkdir()
                (folder / 'PLAN.md').write_text('archive-only', encoding='utf-8')
        correct = chars = 0
        for name, (text, expected) in cases.items():
            plan.write_text(text, encoding='utf-8')
            command('sync')
            start = time.perf_counter()
            out = command('brief')
            times.append(1000 * (time.perf_counter() - start))
            assert len(out) <= 4000 and len(out.splitlines()) <= 65 and 'archive-only' not in out
            if all(item in out for item in expected) and 'WARN:' not in out:
                correct += 1
            chars += len(out)
        print(f'archives={size}: {correct}/{len(cases)} complete packets; {chars} output chars')
        passed += correct
    print(f'brief: {passed}/{len(times)}, median {statistics.median(times):.2f} ms, max {max(times):.2f} ms')

    # Six misleading ID prefixes force a genuine exact match below rank five.
    knowledge = ''.join(f'## F-010{i}\ncommon\n' for i in range(6))
    knowledge += '## F-010: Result\nTitle:\nExact title\ncommon\n'
    knowledge += '## F-011\n' + 'x' * 1600 + ' late-body-marker common\n'
    (active / 'KNOWLEDGE.md').write_text(knowledge, encoding='utf-8')
    queries = [('F-010', 'F-010: Result'), ('Exact title', 'F-010: Result'),
               ('late-body-marker', 'late-body-marker'), ('common', 'F-0100')]
    hits = sum(label in command('query', term).partition('\n')[2] for term, label in queries)
    ids, offset = [], 0
    while True:
        output = command('query', 'common', '--offset', str(offset))
        assert len(output) <= 6000
        ids.extend(re.findall(r'^## (F-\d+)', output, re.M))
        more = re.search(r'--offset (\d+)', output)
        if not more:
            break
        assert int(more[1]) > offset
        offset = int(more[1])
    expected = set(re.findall(r'^## (F-\d+)', knowledge, re.M))
    print(f'visible top-five hits: {hits}/{len(queries)}; pagination: {len(expected - set(ids))} missing, {len(ids) - len(set(ids))} duplicate')


if __name__ == '__main__':
    sys.path.insert(0, str(Path(sys.argv[1]).resolve() / 'scripts'))
    import plan
    print(plan.__version__)
    with tempfile.TemporaryDirectory(dir=ROOT) as directory, contextlib.chdir(directory):
        exercise(plan, Path(directory))
