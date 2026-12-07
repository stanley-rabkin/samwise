"""Run every offline check in this repo: compile every Python file, the script selftests, the unit tests, and the
fresh-folder smoke test. No model calls, no network, nothing registered, nothing written outside temp folders.

  python -I tests/run_all.py        exit 0 = everything passed
"""
import py_compile
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PY = sys.executable


def main():
    results = []
    bad = []
    for f in sorted(REPO.rglob('*.py')):
        if '.git' in f.parts or '__pycache__' in f.parts:
            continue
        try:
            py_compile.compile(str(f), doraise=True, cfile=None)
        except py_compile.PyCompileError as e:
            bad.append('%s: %s' % (f.relative_to(REPO), e.msg))
    results.append(('py_compile (every .py file)', not bad, '; '.join(bad)))
    steps = [
        ('send_guard selftest', [PY, '-I', 'scripts/send_guard.py', '--selftest']),
        ('job_guard selftest', [PY, '-I', 'scripts/job_guard.py', '--selftest']),
        ('test_draft_check', [PY, '-I', 'tests/test_draft_check.py']),
        ('test_memory_write', [PY, '-I', 'tests/test_memory_write.py']),
        ('test_dream', [PY, '-I', 'tests/test_dream.py']),
        ('test_memory_audit', [PY, '-I', 'tests/test_memory_audit.py']),
        ('smoke_fresh_copy', [PY, '-I', 'tests/smoke_fresh_copy.py']),
    ]
    for name, cmd in steps:
        p = subprocess.run(cmd, cwd=REPO, capture_output=True, text=True, encoding='utf-8', errors='replace')
        tail = '\n'.join(l for l in (p.stdout + p.stderr).splitlines() if l.startswith(('FAIL', 'Traceback', 'Error')))
        results.append((name, p.returncode == 0, tail))
    for name, passed, detail in results:
        print('%s %s%s' % ('PASS' if passed else 'FAIL', name, ('\n    ' + detail.replace('\n', '\n    ')) if detail and not passed else ''))
    failed = sum(1 for _, p, _ in results if not p)
    print('\n%d of %d checks passed' % (len(results) - failed, len(results)))
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
