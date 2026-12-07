"""Tests for scripts/memory_write.py. Runs in a temp folder (MEMORY_WRITE_ROOT), never the real memory.

  python -I tests/test_memory_write.py          exit 0 = pass

Main case: two writer processes append 40 lines each to the same memory at the same time, while a third process
appends to the file directly WITHOUT the lock (like a model's own Write tool or an editor would). Every locked write
must land, the event log must form an unbroken hash chain, and the outside edits must be captured as "external"
events instead of vanishing from the history.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / 'scripts' / 'memory_write.py'
PY = sys.executable
N = 40


def run(args, env, check=True):
    p = subprocess.run([PY, '-I', str(SCRIPT)] + args, env=env, capture_output=True, text=True, encoding='utf-8')
    if check and p.returncode != 0:
        raise AssertionError('memory_write %s failed (%d): %s' % (args[:2], p.returncode, p.stderr))
    return p


def worker(tag, n):
    sys.path.insert(0, str(SCRIPT.parent))
    import memory_write as mw
    for i in range(n):
        mw.op_update('shared-note', 'test-%s' % tag, 'test:%s#%d' % (tag, i), append='line %s-%02d' % (tag, i))
    print(json.dumps({'tag': tag, 'retries': mw.STATS['retries']}))


def outside_writer(root, n):
    p = Path(root) / 'memory' / 'shared-note.md'
    for i in range(n):
        with open(p, 'ab') as f:
            f.write(('outside-%02d\n' % i).encode())
        time.sleep(0.02)


def main():
    root = tempfile.mkdtemp(prefix='mw-test-')
    env = dict(os.environ, MEMORY_WRITE_ROOT=root)
    env.pop('ASSISTANT_JOB_RUN', None)
    (Path(root) / 'memory').mkdir()
    (Path(root) / 'memory' / 'MEMORY.md').write_text('- [Old](old-one.md) - old\n', encoding='utf-8')
    (Path(root) / 'vault-CLAUDE.md').write_text('# X\n\n## Rules\n- rule one\n\n## Other\n- x\n', encoding='utf-8')
    fails = []

    def ok(cond, msg):
        print(('PASS ' if cond else 'FAIL ') + msg)
        if not cond:
            fails.append(msg)

    run(['add', 'shared-note', '--description', 'test: shared', '--type', 'feedback', '--body', 'start',
         '--title', 'Shared', '--hook', 'test note', '--author', 'test', '--source', 'test:setup'], env)
    procs = [subprocess.Popen([PY, '-I', __file__, '--worker', t, str(N)], env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True) for t in ('A', 'B')]
    ow = subprocess.Popen([PY, '-I', __file__, '--outside', root, '15'], env=env)
    comm = [p.communicate() for p in procs]
    for c in comm:
        if c[1].strip():
            print('WORKER STDERR:', c[1].strip()[-1500:])
    ow.wait()
    ok(all(p.returncode == 0 for p in procs), 'both locked writers finished without error')
    retries = sum(json.loads(c[0].strip().splitlines()[-1])['retries'] for c in comm if c[0].strip())
    text = (Path(root) / 'memory' / 'shared-note.md').read_text(encoding='utf-8')
    missing = ['%s-%02d' % (t, i) for t in 'AB' for i in range(N) if 'line %s-%02d' % (t, i) not in text]
    ok(not missing, 'all %d locked appends landed (missing: %s)' % (2 * N, missing[:5]))
    print('INFO compare-and-retry retries: %d; outside lines still in file: %d of 15'
          % (retries, sum(1 for i in range(15) if 'outside-%02d' % i in text)))
    if retries == 0:
        print('INFO the two writers never collided on this run; the retry path was not exercised')

    evs = [json.loads(l) for l in open(Path(root) / 'memory-events.jsonl', encoding='utf-8')]
    mine = [e for e in evs if e['target'] == 'shared-note']
    ok(sum(1 for e in mine if e['op'] == 'update') == 2 * N, 'one update event per locked write (%d)' % (2 * N))
    ok(all(mine[i]['before_sha'] == mine[i - 1]['after_sha'] for i in range(1, len(mine))),
       'event log is an unbroken hash chain (every before = previous after)')
    ok(sum(1 for e in mine if e['op'] == 'external') > 0, 'outside edits were captured as external events')
    run(['sync'], env)
    last = [json.loads(l) for l in open(Path(root) / 'memory-events.jsonl', encoding='utf-8')]
    last = [e for e in last if e['target'] == 'shared-note'][-1]
    ok(last['after_sha'] == hashlib.sha256((Path(root) / 'memory' / 'shared-note.md').read_bytes()).hexdigest(),
       'after sync, the newest event matches the file on disk')

    fm = text.split('---')[1]
    ok(all(k in fm for k in ('created:', 'modified:', 'source:', 'author:')), 'frontmatter has created/modified/source/author')
    ok('[Shared](shared-note.md) - test note' in (Path(root) / 'memory' / 'MEMORY.md').read_text(encoding='utf-8'),
       'MEMORY.md pointer added')

    h = run(['history', 'shared-note'], env).stdout.strip().splitlines()
    ok(len(h) >= len(mine), 'history lists every version (%d)' % len(h))
    run(['rollback', 'shared-note', '--to', '1', '--author', 'test', '--source', 'test:rollback'], env)
    t2 = (Path(root) / 'memory' / 'shared-note.md').read_text(encoding='utf-8')
    ok('line A-00' not in t2 and t2.rstrip().endswith('start'), 'rollback to v1 restored the original body')
    ok('rollback' in run(['history', 'shared-note'], env).stdout.strip().splitlines()[-1],
       'the rollback is itself a version (undoable)')

    run(['retire', 'shared-note', '--reason', 'test', '--author', 'test', '--source', 'test:retire'], env)
    ok((Path(root) / 'memory' / 'shared-note.md').exists(), 'retire keeps the file')
    ok('shared-note.md' not in (Path(root) / 'memory' / 'MEMORY.md').read_text(encoding='utf-8'), 'retire removes the MEMORY.md pointer')

    run(['rule', 'rules:vault', '--section', '## Rules', '--append-text', '- rule two', '--author', 'test', '--source', 'test:rule'], env)
    ok('- rule one\n- rule two\n\n## Other' in (Path(root) / 'vault-CLAUDE.md').read_text(encoding='utf-8'),
       'rule append lands at the end of the section')
    p = run(['rule', 'rules:vault', '--find', 'nope', '--replace', 'x', '--author', 't', '--source', 't'], env, check=False)
    ok(p.returncode == 2, 'a --find that does not match is refused (exit 2)')

    p = run(['add', 'leaky', '--description', 'x', '--type', 'reference', '--body', 'token: sk-ant-' + 'a' * 30,
             '--author', 't', '--source', 't'], env, check=False)
    ok(p.returncode == 3 and not (Path(root) / 'memory' / 'leaky.md').exists(), 'secret-looking content is refused (exit 3)')
    jenv = dict(env, ASSISTANT_JOB_RUN='1')
    p = run(['update', 'shared-note', '--append', 'x', '--author', 'job', '--source', 'job:test'], jenv, check=False)
    ok(p.returncode == 3, 'writes refuse inside a scheduled job run (exit 3)')
    ok(run(['sync'], jenv, check=False).returncode == 0, 'sync (log only) still works inside a job run')

    print('\n%s (%d failure%s)%s' % ('OK' if not fails else 'FAILED', len(fails), '' if len(fails) == 1 else 's',
                                     '. Temp folder kept: %s' % root if fails else ''))
    if not fails:
        shutil.rmtree(root, ignore_errors=True)
    return 1 if fails else 0


if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == '--worker':
        worker(sys.argv[2], int(sys.argv[3]))
    elif len(sys.argv) > 1 and sys.argv[1] == '--outside':
        outside_writer(sys.argv[2], int(sys.argv[3]))
    else:
        sys.exit(main())
