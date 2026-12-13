"""Exercise each project discovery path, not the host's model or trigger."""

import subprocess
import sys

import pytest

from conftest import REPO_ROOT


@pytest.mark.parametrize('surface', ['.claude', '.agents', '.omp'])
def test_fresh_local_install_interruption_and_close(tmp_path, surface):
    def run(script, *args):
        result = subprocess.run([sys.executable, str(script), *args], cwd=tmp_path,
                                capture_output=True, encoding='utf-8', errors='replace')
        assert result.returncode == 0, result.stderr
        return result.stdout

    run(REPO_ROOT / 'install.py', '--project', str(tmp_path))
    installed = tmp_path / surface / 'skills/planscope/scripts/plan.py'
    run(installed, 'init', '--local')
    run(installed, 'open', '--task', 'installed-task')
    plan = tmp_path / '.planning/releases/installed-task/PLAN.md'
    text = plan.read_text(encoding='utf-8').replace('[single concrete action]', 'verify mirror')
    plan.write_text(text, encoding='utf-8')
    run(installed, 'sync')
    run(installed, 'suspend')
    run(installed, 'resume', 'installed-task')
    assert 'verify mirror' in run(installed, 'brief')
    plan.write_text(text.replace('in_progress', 'complete').replace('- [ ]', '- [x]'), encoding='utf-8')
    run(installed, 'close', 'installed-task')
    assert 'Scope: none (mode: local)' in run(installed, 'brief')
    assert (tmp_path / '.planning/archive/installed-task/PLAN.md').is_file()
