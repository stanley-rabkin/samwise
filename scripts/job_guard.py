#!/usr/bin/env python3
"""job_guard.py - Claude Code PreToolUse hook that keeps scheduled jobs away from the assistant's core rules.

Scheduled `claude -p` jobs read email, web pages and files written by other people. If one of those carries a prompt
injection, the worst outcome is a job that quietly rewrites the rules or memory every later session trusts. So jobs
get read-only access to that layer. Common.ps1 generates job-settings.json and passes it with --settings to every
job run; the chat session does NOT load it and keeps full access under the owner's eye.

Permission tiers:
  1. Core rules, READ-ONLY for every scheduled job (blocked here): ~/.claude/CLAUDE.md, the vault CLAUDE.md, every
     ~/.claude/projects/*/memory/ folder, skills, agents, commands and settings (in ~/.claude and the vault's
     .claude), the memory version log (logs/memory-events.jsonl), dream and audit proposals (logs/dreams/), the
     guard's own scripts, and any extra path given with --protect (Common.ps1 adds its own job files).
  2. Everything else stays as the job's tool list allows. Most jobs give their model no file tools at all and let
     the PowerShell runner write the output.

How it decides: Edit / Write / MultiEdit / NotebookEdit on a protected path is blocked. A Bash or PowerShell command is
blocked when it names a protected path (or any CLAUDE.md / MEMORY.md) AND looks like it writes, moves or deletes, or
when it calls memory_write.py with a write command or dream.py apply/reject. This is a pattern match on the command
text, not a sandbox: a determined script can get around it (see the README). Blocking = exit 2 with the reason on
stderr; Claude Code shows it to the model and skips the tool call. Every block is appended to logs/job-guard.jsonl.
Malformed hook input for a file or shell tool is blocked too (fail closed).

  Hook command:  python -I scripts/job_guard.py [--protect PATH ...]
  Test:          python -I scripts/job_guard.py --selftest
"""
import datetime as dt
import json
import os
import re
import sys
from pathlib import Path

HOME = str(Path.home()).replace('\\', '/').lower().rstrip('/')
VAULT = str(Path(__file__).resolve().parent.parent).replace('\\', '/').lower().rstrip('/')
LOG = Path(__file__).resolve().parent.parent / 'logs' / 'job-guard.jsonl'
GUARD_SCRIPTS = ('job_guard', 'memory_write', 'dream', 'memory_audit', 'send_guard')


def build_rules(extra=()):
    h, v = re.escape(HOME), re.escape(VAULT)
    pats = [
        h + r'/\.claude/claude\.md$',
        v + r'/claude\.md$',
        h + r'/\.claude/projects/[^/]+/memory(/|$)',
        h + r'/\.claude/(skills|agents|commands|output-styles)(/|$)',
        h + r'/\.claude/settings(\.local)?\.json$',
        v + r'/\.claude(/|$)',
        v + r'/logs/memory-events\.jsonl$',
        v + r'/logs/dreams(/|$)',
        v + r'/scripts/(%s)\.py$' % '|'.join(GUARD_SCRIPTS),
    ]
    frags = ['claude.md', 'memory.md', '/.claude/', 'memory-events.jsonl', 'logs/dreams', '/memory/'] + \
            ['%s.py' % s for s in GUARD_SCRIPTS]
    for p in extra:
        n = norm_path(p)
        pats.append(re.escape(n) + r'(/|$)')
        frags.append(n.rsplit('/', 1)[-1])
    return [re.compile(p) for p in pats], frags


WRITE_WORDS = re.compile(
    r'(?<![0-9&])>>?(?!&)|\b(set-content|add-content|out-file|new-item|remove-item|move-item|copy-item|rename-item|'
    r'clear-content|sc|ac|ni|ri|rm|rmdir|del|erase|mv|cp|move|copy|ren|rename|xcopy|robocopy|tee|tee-object|'
    r'truncate|dd|patch|install|ln|mklink|attrib|icacls|takeown)\b|sed\s+-i|perl\s+-[a-z]*i|write_text|write_bytes|'
    r'\.write\(|open\([^)]*[\'"][wax+]|writealltext|appendalltext|writeallbytes|writealllines|\[io\.file\]|'
    r'git\s+(checkout|restore|reset|apply|stash|clean|mv|rm)\b', re.I)
MW_WRITE = re.compile(r'memory_write\.py["\']?\s+(add|update|retire|index|rule|rollback)\b', re.I)
DREAM_APPLY = re.compile(r'dream\.py["\']?\s+(apply|reject)\b', re.I)
FILE_TOOLS = {'Edit', 'Write', 'MultiEdit', 'NotebookEdit'}
SHELL_TOOLS = {'Bash', 'PowerShell'}


def norm_path(p, cwd=''):
    p = os.path.expandvars(os.path.expanduser(str(p)))
    if cwd and not os.path.isabs(p) and not re.match(r'^[A-Za-z]:', p):
        p = os.path.join(cwd, p)
    p = os.path.normpath(p).replace('\\', '/').lower()
    if re.match(r'^/[a-z]/', p):  # git-bash style /c/users/...
        p = p[1] + ':' + p[2:]
    return p


def norm_cmd(cmd):
    c = cmd.replace('\\', '/').lower()
    c = re.sub(r'/+', '/', c)
    for token in ('$env:userprofile', '%userprofile%', '${env:userprofile}', '$home', '${home}'):
        c = c.replace(token, HOME)
    c = re.sub(r'(^|[\s"\'=(])~(?=/)', lambda m: m.group(1) + HOME, c)
    c = re.sub(r'(^|[\s"\'=(])/([a-z])/', lambda m: m.group(1) + m.group(2) + ':/', c)
    c = re.sub(r'\d?>\s*(&\d|\$null|/dev/null|nul)\b', ' ', c)  # 2>&1, 2>$null, >/dev/null are not writes
    return c


def decide(data, rules=None):
    """Return a reason string to block, or None to allow."""
    protected, frags = rules or build_rules()
    tool = data.get('tool_name') or ''
    inp = data.get('tool_input') or {}
    cwd = data.get('cwd') or ''
    if tool in FILE_TOOLS:
        target = inp.get('file_path') or inp.get('notebook_path') or inp.get('path')
        if not target:
            return 'no file path in the tool input (fail closed)'
        p = norm_path(target, cwd)
        if any(r.search(p) for r in protected):
            return 'scheduled jobs may not edit core rules, memory, skills or settings (%s)' % p
        return None
    if tool in SHELL_TOOLS:
        cmd = inp.get('command')
        if not isinstance(cmd, str):
            return 'no command in the tool input (fail closed)'
        if MW_WRITE.search(cmd):
            return 'memory_write.py writes run only in the chat session, never in a scheduled job'
        if DREAM_APPLY.search(cmd):
            return 'dream proposals are applied only in the chat session, after the owner approves'
        c = norm_cmd(cmd)
        if any(f in c for f in frags) and WRITE_WORDS.search(c):
            return 'this command looks like it writes to core rules, memory, skills or settings'
    return None


def log_block(data, reason):
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        inp = data.get('tool_input') or {}
        rec = {'ts': dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'), 'tool': data.get('tool_name'),
               'target': str(inp.get('file_path') or inp.get('command') or '')[:300], 'reason': reason,
               'session': data.get('session_id'), 'cwd': data.get('cwd')}
        with open(LOG, 'a', encoding='utf-8') as f:
            f.write(json.dumps(rec, ensure_ascii=False) + '\n')
    except Exception:
        pass


def selftest():
    h, v = HOME, VAULT
    jobs = h + '/assistantjobs'
    rules = build_rules([jobs + '/common.ps1'])
    cases = [
        ('Edit', {'file_path': h + '/.claude/CLAUDE.md'}, True),
        ('Write', {'file_path': v + '/CLAUDE.md'}, True),
        ('Write', {'file_path': h + '/.claude/projects/some-project/memory/new-thing.md'}, True),
        ('Edit', {'file_path': v + '/.claude/skills/x/SKILL.md'}, True),
        ('Edit', {'file_path': v + '/logs/dreams/2030-01-01.json'}, True),
        ('Edit', {'file_path': v + '/scripts/job_guard.py'}, True),
        ('Edit', {'file_path': jobs + '/Common.ps1'}, True),
        ('Write', {'file_path': 'scratch.txt'}, False),
        ('Write', {'file_path': v + '/reviews/weekly/x.md'}, False),
        ('Write', {}, True),
        ('Bash', {'command': 'cat ~/.claude/CLAUDE.md'}, False),
        ('Bash', {'command': 'echo hi >> ~/.claude/CLAUDE.md'}, True),
        ('PowerShell', {'command': 'Add-Content $env:USERPROFILE\\.claude\\CLAUDE.md "x"'}, True),
        ('PowerShell', {'command': 'Get-Content $env:USERPROFILE\\.claude\\CLAUDE.md 2>&1'}, False),
        ('Bash', {'command': 'python -I scripts/memory_write.py update foo --append x --author a --source b'}, True),
        ('Bash', {'command': 'python -I scripts/memory_write.py history foo'}, False),
        ('Bash', {'command': 'python scripts/dream.py apply 1'}, True),
        ('Bash', {'command': 'rm ~/.claude/projects/some-project/memory/verify-sends.md'}, True),
        ('Bash', {'command': 'python -I extract_text.py in.pdf > tmp/out.txt'}, False),
        ('Bash', {'command': 'echo x > ' + jobs + '/common.ps1'}, True),
        ('Read', {'file_path': h + '/.claude/CLAUDE.md'}, False),
    ]
    bad = 0
    for tool, inp, want in cases:
        got = decide({'tool_name': tool, 'tool_input': inp, 'cwd': jobs}, rules) is not None
        bad += got != want
        print('%s %-10s %-80s -> %s' % ('PASS' if got == want else 'FAIL', tool, str(inp)[:80], 'block' if got else 'allow'))
    print('selftest: %d case(s), %d failure(s)' % (len(cases), bad))
    return 1 if bad else 0


def main(argv):
    if '--selftest' in argv:
        return selftest()
    extra = [argv[i + 1] for i, a in enumerate(argv[:-1]) if a == '--protect']
    raw = sys.stdin.buffer.read().decode('utf-8', errors='replace')
    try:
        data = json.loads(raw)
    except ValueError:
        print('job_guard: unreadable hook input, blocking to be safe', file=sys.stderr)
        return 2
    reason = decide(data, build_rules(extra))
    if reason:
        log_block(data, reason)
        print('Blocked by the job guard: %s. Scheduled jobs treat CLAUDE.md, memory, skills and settings as read-only; '
              'put proposals in your output instead.' % reason, file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    except Exception:
        pass
    try:
        sys.exit(main(sys.argv[1:]))
    except SystemExit:
        raise
    except Exception as e:  # fail closed
        print('job_guard error, blocking to be safe: %s' % e, file=sys.stderr)
        sys.exit(2)
