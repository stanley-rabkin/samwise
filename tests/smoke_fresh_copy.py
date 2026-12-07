"""Fresh-folder smoke test: copy this repo to a temp folder, fill in the example configs, and run the scripts there.

  python -I tests/smoke_fresh_copy.py [--keep]      exit 0 = pass

What it does NOT do: no model calls, no network, no Telegram, no scheduled task registration, and it never writes to
your real vault or to ~/.claude (memory paths point at the temp folder through config/assistant.json "memory_dir").
On Windows it also parses every .ps1 file, generates the job settings from a temp jobs.config.ps1, feeds the
generated hook a blocked and an allowed tool call, and runs Run-Dream.ps1 -DryRun (gather only, no model).
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PY = sys.executable
fails = []


def ok(cond, msg):
    print(('PASS ' if cond else 'FAIL ') + msg)
    if not cond:
        fails.append(msg)


def tracked_files():
    try:
        out = subprocess.run(['git', '-C', str(REPO), 'ls-files', '-co', '--exclude-standard'], capture_output=True,
                             text=True, check=True).stdout
        return [l for l in out.splitlines() if l.strip()]
    except (OSError, subprocess.CalledProcessError):
        return [str(p.relative_to(REPO)).replace('\\', '/') for p in REPO.rglob('*')
                if p.is_file() and '.git' not in p.parts and '__pycache__' not in p.parts]


def run(args, cwd, env=None, stdin=None):
    return subprocess.run(args, cwd=cwd, env=env, input=stdin, capture_output=True, text=True, encoding='utf-8')


def main():
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass
    keep = '--keep' in sys.argv
    tmp = Path(tempfile.mkdtemp(prefix='kit-smoke-'))
    vault = tmp / 'vault'
    for rel in tracked_files():
        src = REPO / rel
        if src.is_file():
            dst = vault / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
    ok((vault / 'CLAUDE.md').exists() and (vault / 'scripts' / 'ledger.py').exists(), 'repo copied to a fresh folder')
    mem = tmp / 'memory'
    mem.mkdir()
    cfg = json.loads((vault / 'config' / 'assistant.example.json').read_text(encoding='utf-8'))
    cfg.update(owner_name='Robin', assistant_name='Helper', memory_dir=str(mem))
    cfg['telegram'].update(owner_user_id='111111111', names={'111111111': 'Robin'})
    (vault / 'config' / 'assistant.json').write_text(json.dumps(cfg, indent=1), encoding='utf-8')
    shutil.copy(vault / 'config' / 'draft-rules.example.json', vault / 'config' / 'draft-rules.json')
    env = dict(os.environ)
    for k in ('ASSISTANT_JOB_RUN', 'MEMORY_WRITE_ROOT', 'DREAM_DIR', 'DREAM_PROJECT'):
        env.pop(k, None)
    S = lambda name: str(vault / 'scripts' / name)  # noqa: E731

    # Ledger: add, update, close, parallel writers, status, hot summary
    r = run([PY, '-I', S('ledger.py'), 'add', 'Call the landlord about the lease | waiting on: Robin | since 2030-01-02 | next: 1/5'], vault, env)
    ok(r.returncode == 0, 'ledger add (%s)' % (r.stderr.strip() or r.stdout.strip())[:150])
    r = run([PY, '-I', S('ledger.py'), 'update', '--match', 'Call the landlord about the lease', '--field', 'next', '--value', '1/6'], vault, env)
    ok(r.returncode == 0, 'ledger update (%s)' % (r.stderr.strip() or r.stdout.strip())[:150])
    procs = [subprocess.Popen([PY, '-I', S('ledger.py'), 'add', 'Parallel item %02d | waiting on: Helper | since 2030-01-02' % i],
                              cwd=vault, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE) for i in range(20)]
    codes = [p.wait() for p in procs]
    for p in procs:
        p.stdout.close(); p.stderr.close()
    run([PY, '-I', S('ledger.py'), 'compact'], vault, env)
    led = (vault / 'Ledger.md').read_text(encoding='utf-8')
    ok(all(c == 0 for c in codes) and all('Parallel item %02d' % i in led for i in range(20)),
       '20 parallel ledger writers: every line landed')
    r = run([PY, '-I', S('ledger.py'), 'close', '--match', 'Call the landlord about the lease', '--note', 'signed'], vault, env)
    led = (vault / 'Ledger.md').read_text(encoding='utf-8')
    ok(r.returncode == 0 and '[x]' in led and 'signed' in led, 'ledger close marks the line done')
    r = run([PY, '-I', S('ledger.py'), 'close', '--match', 'no such line anywhere'], vault, env)
    st = run([PY, '-I', S('ledger.py'), 'status'], vault, env)
    ok('NOT APPLIED' in (r.stdout + r.stderr) or 'conflict' in st.stdout.lower(), 'a close that matches nothing is reported, not dropped')
    r = run([PY, '-I', S('make_hot.py')], vault, env)
    hot = vault / 'logs' / 'hot.md'
    ok(r.returncode == 0 and hot.exists() and 'Parallel item' in hot.read_text(encoding='utf-8'),
       'make_hot.py builds logs/hot.md (%s)' % r.stderr.strip()[:150])

    # Run log
    r = run([PY, '-I', S('run_log.py'), 'add', '--job', 'agent:worker', '--model', 'sonnet', '--status', 'ok', '--note', 'smoke'], vault, env)
    r2 = run([PY, '-I', S('run_log.py'), 'report', '--days', '7'], vault, env)
    ok(r.returncode == 0 and r2.returncode == 0 and 'agent:worker' in r2.stdout, 'run_log add and report')

    # Draft checker CLI with the example rules
    form = tmp / 'form.json'
    form.write_text(json.dumps({'kind': 'reply', 'to': ['lee@example.com'], 'subject': 'Re: Thursday',
                                'body': 'Perfect. See you Thursday!!\n\nBest,'}), encoding='utf-8')
    r = run([PY, '-I', S('draft_check.py'), str(form)], vault, env)
    res = json.loads(r.stdout) if r.stdout.strip().startswith('{') else {}
    ok(r.returncode == 1 and any('exclamation' in e for e in res.get('errors', [])), 'draft_check CLI flags a bad draft (exit 1)')

    # Guards
    ok(run([PY, '-I', S('send_guard.py'), '--selftest'], vault, env).returncode == 0, 'send_guard selftest')
    ok(run([PY, '-I', S('job_guard.py'), '--selftest'], vault, env).returncode == 0, 'job_guard selftest (paths from the fresh folder)')
    hook_in = json.dumps({'tool_name': 'Write', 'tool_input': {'file_path': str(vault / 'CLAUDE.md')}, 'cwd': str(vault)})
    r = run([PY, '-I', S('job_guard.py')], vault, env, hook_in)
    ok(r.returncode == 2 and (vault / 'logs' / 'job-guard.jsonl').exists(), 'job_guard hook blocks a CLAUDE.md write and logs it')

    # Memory writer through config "memory_dir" (no env override)
    r = run([PY, '-I', S('memory_write.py'), 'add', 'prefers-pdf', '--description', 'documents as PDF', '--type', 'user',
             '--body', 'Send documents as PDF unless asked otherwise.', '--author', 'bot', '--source', 'chat:1'], vault, env)
    ok(r.returncode == 0 and (mem / 'prefers-pdf.md').exists() and (mem / 'MEMORY.md').exists(),
       'memory_write add lands in the configured memory folder (%s)' % r.stderr.strip()[:150])
    r = run([PY, '-I', S('memory_write.py'), 'rule', 'rules:vault', '--section', '## Rules', '--append-text', '- Smoke rule.',
             '--author', 'bot', '--source', 'chat:2'], vault, env)
    ok(r.returncode == 0 and '- Smoke rule.' in (vault / 'CLAUDE.md').read_text(encoding='utf-8'), 'memory_write rule edits the vault CLAUDE.md')
    r = run([PY, '-I', S('memory_write.py'), 'history', 'rules:vault'], vault, env)
    ok(r.returncode == 0 and 'rule' in r.stdout, 'the rule change is versioned')

    # Dream gather against an empty transcript folder, then the weekly audit
    env_d = dict(env, DREAM_PROJECT=str(tmp / 'no-transcripts'))
    r = run([PY, '-I', S('dream.py'), 'gather', '--hours', '24', '--work-dir', str(tmp / 'dreamwork')], vault, env_d)
    ok(r.returncode == 0 and json.loads(r.stdout).get('worth_running') is False, 'dream gather with nothing to review says so')
    r = run([PY, '-I', S('dream.py'), 'list'], vault, env)
    ok(r.returncode == 0 and 'no pending' in r.stdout, 'dream list with no proposals')
    env_a = dict(env, MEMORY_AUDIT_PROJECTS=str(tmp / 'no-transcripts'))
    r = run([PY, '-I', S('memory_audit.py'), 'report', '--summary-out', str(tmp / 'audit.txt')], vault, env_a)
    ok(r.returncode == 0 and list((vault / 'logs' / 'audits').glob('memory-*.md')), 'memory_audit report runs on a fresh vault')

    # bot_tail on a fake transcript, including a message that arrived mid-task
    sys.path.insert(0, str(vault / 'scripts'))
    import bot_tail
    fake = tmp / 'bot.jsonl'
    wrap = ('<channel source="plugin:telegram:telegram" chat_id="111111111" message_id="%s" user="111111111" '
            'ts="2030-01-02T10:0%s:00.000Z">%s</channel>')
    fake.write_text('\n'.join(json.dumps(x) for x in [
        {'type': 'user', 'origin': {'kind': 'channel'}, 'message': {'content': wrap % ('1', '0', 'first message')}},
        {'type': 'attachment', 'attachment': {'type': 'queued_command', 'prompt': wrap % ('2', '1', 'sent while busy'),
                                              'origin': {'kind': 'channel'}}},
        {'type': 'assistant', 'timestamp': '2030-01-02T10:02:00Z', 'message': {'content': [
            {'type': 'tool_use', 'name': 'mcp__plugin_telegram_telegram__reply', 'input': {'chat_id': '111111111', 'text': 'ok'}}]}},
    ]) + '\n', encoding='utf-8')
    evs = list(bot_tail.events(fake))
    ok([e[2] for e in evs] == ['first message', 'sent while busy', 'ok'], 'bot_tail includes messages that arrived mid-task')

    # Windows only: PowerShell parse check, generated job settings, and a dry run of the dream job
    if os.name == 'nt':
        ps1 = sorted((vault / 'jobs' / 'windows').glob('*.ps1'))
        files = ', '.join("'%s'" % str(p).replace("'", "''") for p in ps1)
        script = ("$bad = 0; foreach ($f in @(" + files + ")) { $e = $null; "
                  "[void][System.Management.Automation.Language.Parser]::ParseFile($f, [ref]$null, [ref]$e); "
                  "if ($e) { $bad++; Write-Output ('PARSE ' + $f + ': ' + ($e | Select-Object -First 1)) } }; exit $bad")
        r = run(['powershell', '-NoProfile', '-NonInteractive', '-Command', script], vault, env)
        ok(r.returncode == 0, 'all %d .ps1 files parse (%s)' % (len(ps1), r.stdout.strip()[:200]))
        jobs = vault / 'jobs' / 'windows'
        (jobs / 'jobs.config.ps1').write_text(
            (jobs / 'jobs.config.example.ps1').read_text(encoding='utf-8')
            .replace("'C:\\path\\to\\your\\vault'", "'%s'" % str(vault).replace("'", "''"))
            .replace("$PythonExe = 'python'", "$PythonExe = '%s'" % PY.replace("'", "''")), encoding='utf-8')
        r = run(['powershell', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-Command',
                 ". '%s'; Update-JobSettings; Get-Content '%s' -Raw" % (jobs / 'Common.ps1', jobs / 'job-settings.json')], jobs, env)
        try:
            js = json.loads(r.stdout)
            cmd = js['hooks']['PreToolUse'][0]['hooks'][0]['command']
            ok(js['env']['ASSISTANT_JOB_RUN'] == '1' and 'job_guard.py' in cmd and '--protect' in cmd,
               'Common.ps1 generates job-settings.json with the guard hook and the job flag')
            blocked = run(cmd, jobs, env, json.dumps({'tool_name': 'Edit', 'tool_input': {'file_path': str(jobs / 'Common.ps1')}}))
            allowed = run(cmd, jobs, env, json.dumps({'tool_name': 'Write', 'tool_input': {'file_path': str(tmp / 'scratch.txt')}}))
            ok(blocked.returncode == 2 and allowed.returncode == 0,
               'the generated hook command blocks an edit to Common.ps1 and allows a scratch write (%s/%s)'
               % (blocked.returncode, allowed.returncode))
        except (ValueError, KeyError, IndexError) as e:
            ok(False, 'job settings generation (%s: %s)' % (e, (r.stderr or r.stdout).strip()[:300]))
        env_r = dict(env, DREAM_PROJECT=str(tmp / 'no-transcripts'), TEMP=str(tmp / 'temp'), TMP=str(tmp / 'temp'))
        (tmp / 'temp').mkdir()
        r = run(['powershell', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File',
                 str(jobs / 'Run-Dream.ps1'), '-DryRun'], jobs, env_r)
        log = (jobs / 'watchers.log').read_text(encoding='utf-8-sig') if (jobs / 'watchers.log').exists() else ''
        ok(r.returncode == 0 and 'nothing to review' in log, 'Run-Dream.ps1 -DryRun runs end to end without a model (%s)'
           % (r.stderr.strip() or log.strip())[-200:])

    print('\n%s (%d failure%s)' % ('OK' if not fails else 'FAILED', len(fails), '' if len(fails) == 1 else 's'))
    if fails or keep:
        print('Temp folder kept: %s' % tmp)
    else:
        shutil.rmtree(tmp, ignore_errors=True)
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
