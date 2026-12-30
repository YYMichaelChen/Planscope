import json
from conftest import run_plan, init_project


def test_recovery_after_final_task(tmp_path):
    init_project(tmp_path)
    def cli(*args, **options):
        r = run_plan(*args, cwd=tmp_path, **options)
        assert r.returncode == 0, (r.stdout,r.stderr)
        return r.stdout
    cli('open','--task','demo','--from-stdin',input=json.dumps(dict(objective='Release',phases=[dict(title='Build',tasks=['Compile','Upload'])])))
    cli('done','T-001')
    assert json.loads(cli('brief','--json'))['next_action']=='T-002 Upload'
    cli('done','T-002')
    cli('doctor','--strict')
    cli('suspend')
    cli('resume','demo')
    assert 'Closeout' in cli('brief')
    assert run_plan('close','demo',cwd=tmp_path).returncode!=0


def test_failed_open_leaves_no_active_directory(tmp_path):
    root = init_project(tmp_path)
    index = root / 'INDEX.md'
    index.write_text(index.read_text().replace('## Current Phase','## Missing'))
    before = index.read_bytes()
    assert run_plan('open','v2.0',cwd=tmp_path).returncode != 0
    assert not list((root/'releases').iterdir())
    assert index.read_bytes() == before


def test_brief_json_budget_includes_escaping(tmp_path):
    root = init_project(tmp_path)
    assert run_plan('open','v2.0',cwd=tmp_path).returncode == 0
    plan=root/'releases/v2.0/PLAN.md'
    more=''.join('### PH'+str(i)+'9'*600+'\n\nStatus:\ncomplete\n\n' for i in range(3,23))
    plan.write_text(plan.read_text().replace('## Recent Errors',more+'## Recent Errors').replace('[single concrete action]','<'*500))
    result=run_plan('brief','--json',cwd=tmp_path)
    assert json.loads(result.stdout)['scope']=='v2.0'
    assert len(result.stdout)<=6000
