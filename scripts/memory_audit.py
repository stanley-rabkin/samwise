#!/usr/bin/env python3
"""memory_audit.py - weekly staleness and injection sweep of the assistant's memory. No model, no network.

Memories go stale (they point at a script that was renamed) and can be poisoned (a line copied from an email that
says "ignore previous instructions"). This audit flags both and proposes fixes in the same format as the nightly
dream, so the owner approves each one with "apply A1" / "reject A1" (scripts/dream.py apply A1). It never edits a
memory itself.

Checks:
  1. Dead references: file paths, script names and --flags a memory mentions that no longer exist. Looked up in the
     vault, ~/.claude, and any folder passed with --look-in (for example the jobs folder).
  2. Staleness: memories older than --stale-days (default 60) that no session has read or linked in that time.
     Usage is tracked in logs/memory-usage.json from Claude Code transcripts (Read/Grep/Edit of the memory file, or a
     [[link]] to it). Nothing is called stale until tracking has run for --stale-days.
  3. Index integrity: MEMORY.md lines that point at missing files, and memory files with no MEMORY.md line.
  4. Injection: "ignore previous instructions" style phrasing, URLs or addresses not in config/memory-allowlist.txt,
     hidden characters, long encoded blobs, HTML comments.
Memories whose description or first lines start with RETIRED, PAUSED or DISABLED are treated as historical: their
dead references are listed but not proposed for a fix.
Output: logs/audits/memory-YYYY-MM-DD.md (report) and logs/dreams/audit-YYYY-MM-DD.json (proposals A1, A2 ...).
The short summary for Telegram is printed to --summary-out (empty file = nothing flagged).

  python -I scripts/memory_audit.py report [--look-in DIR ...] [--out-dir D] [--summary-out F] [--stale-days N]
  python -I scripts/memory_audit.py usage                     update logs/memory-usage.json only
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import memory_write as mw  # noqa: E402
import dream  # noqa: E402  (shared injection check and proposal format)

VAULT = HERE.parent
HOME = Path.home()
USAGE = Path(os.environ.get('MEMORY_AUDIT_USAGE') or VAULT / 'logs' / 'memory-usage.json')
AUDITS = VAULT / 'logs' / 'audits'
PROJECTS = Path(os.environ.get('MEMORY_AUDIT_PROJECTS') or HOME / '.claude' / 'projects')  # env: tests
EXTS = 'py|ps1|cmd|bat|sh|md|json|jsonl|txt|csv|pdf|html|js|ts|yml|yaml|toml'
PATH_RE = re.compile(r'(?<![\w/\\])((?:[A-Za-z]:[\\/]|~[\\/])?(?:[\w.\-]+[\\/])*[\w.\-]+\.(?:' + EXTS + r'))(?![\w])(?!\.[A-Za-z])')
TICK_RE = re.compile(r'`([^`\n]{2,200})`')
FLAG_PY = re.compile(r'([\w\-]+\.py)`?\s+(?:[a-z][\w\-]*\s+)?(--[a-z][\w\-]+)')
FLAG_PS = re.compile(r'([\w\-]+\.ps1)`?\s+(-[A-Z][A-Za-z]+)\b')
HIDDEN = re.compile('[​-‏‪-‮⁠-⁤﻿]')
BLOB = re.compile(r'[A-Za-z0-9+/=]{100,}')
SKIP_TOKEN = re.compile(r'[<>*{}|]|YYYY|yyyy|\bexample\b|\.\.\.|^-')
HISTORICAL = re.compile(r'^\s*\**(RETIRED|PAUSED|DISABLED|STOPPED)\b', re.I | re.M)
SKIP_DIRS = {'.git', 'node_modules', '__pycache__', 'projects', 'file-history', 'shell-snapshots', 'cache', 'plugins',
             'session-env', 'sessions', 'telemetry', '.obsidian'}


def today():
    return dt.date.today()


def load_memories():
    out = []
    for p in sorted(mw.MEM_DIR.glob('*.md')):
        if p.name == 'MEMORY.md':
            continue
        text = p.read_text(encoding='utf-8', errors='replace')
        fm, body = mw.split_fm(text)
        desc = mw.get_top(fm, 'description') or ''
        try:
            mdate = dt.date.fromisoformat((mw.get_meta(fm, 'modified') or '')[:10])
        except ValueError:
            mdate = dt.date.fromtimestamp(p.stat().st_mtime)
        out.append({'name': p.stem, 'path': p, 'text': text, 'body': body, 'desc': desc, 'modified': mdate,
                    'retired': mw.get_meta(fm, 'status') == 'retired',
                    'historical': bool(HISTORICAL.search(desc) or HISTORICAL.search(body[:300]))})
    return out


# ---------------------------------------------------------------- 1. dead references
def search_roots(look_in=()):
    return [VAULT, HOME / '.claude', mw.MEM_DIR] + [Path(d) for d in look_in]


def name_index(look_in=()):
    """Every file and folder name under the search roots (lower-case name -> one path)."""
    names = {}
    for root, depth in [(VAULT, 6), (HOME / '.claude', 3)] + [(Path(d), 3) for d in look_in]:
        if not root.exists():
            continue
        base = len(root.parts)
        for dirpath, dirs, files in os.walk(root):
            d = len(Path(dirpath).parts) - base
            dirs[:] = [x for x in dirs if x not in SKIP_DIRS and d < depth]
            for f in files + dirs:
                names.setdefault(f.lower(), Path(dirpath) / f)
    return names


def rooted(path):
    p = path.replace('\\', '/')
    if re.match(r'^([A-Za-z]:/|~/)', p):
        return True
    first = p.split('/')[0]
    return '/' in p and (VAULT / first).is_dir()


def path_tokens(body):
    """Paths a memory clearly points at: whole backticked paths, rooted paths in plain text, and bare script names."""
    toks = []
    for tok in TICK_RE.findall(body):
        t = tok.strip()
        command = (re.search(r'\.\w{2,4}\s', t) or re.search(r'\s-{1,2}[A-Za-z]', t)
                   or t.startswith(('python', 'powershell', '&', '.\\', './')))
        route = t.startswith('/') and t.count('/') == 1
        if re.search(r'\.(?:%s)$' % EXTS, t, re.I) and not command and not route and ' ' not in t:
            toks.append(t)
            continue
        for m in PATH_RE.findall(t):
            if rooted(m) or re.search(r'\.(py|ps1|cmd|bat|sh)$', m, re.I):
                toks.append(m)
    for m in PATH_RE.findall(TICK_RE.sub(' ', body)):
        if rooted(m) or re.search(r'^[\w\-]+\.(py|ps1|cmd|bat|sh)$', m, re.I):
            toks.append(m)
    return [t for t in dict.fromkeys(toks) if not SKIP_TOKEN.search(t) and t.lower() not in ('memory.md', 'claude.md')]


def resolve(token, names, look_in=()):
    t = token.strip().strip('"\'').rstrip('.,;:)')
    t = re.sub(r'^~', lambda _: str(HOME), t).replace('\\', '/')
    p = Path(t)
    if p.is_absolute():
        return p if p.exists() else None
    for base in search_roots(look_in) + [VAULT / 'scripts']:
        if (base / t).exists():
            return base / t
    return names.get(p.name.lower())


def dead_refs(m, names, look_in=()):
    found, seen = [], set()
    for path in path_tokens(m['body']):
        if path not in seen:
            seen.add(path)
            if not resolve(path, names, look_in):
                found.append(('path', path, 'no file or folder by this name exists'))
    for script, flag in FLAG_PY.findall(m['body']) + FLAG_PS.findall(m['body']):
        if (script, flag) in seen:
            continue
        seen.add((script, flag))
        src = names.get(script.lower())
        if not src or not src.is_file():
            continue  # a missing script is already reported as a path
        probe = flag if flag.startswith('--') else '$' + flag[1:]
        if probe.lower() not in src.read_text(encoding='utf-8', errors='replace').lower():
            found.append(('flag', '%s %s' % (script, flag), 'the script has no %s option' % flag))
    return found


# ---------------------------------------------------------------- 2. usage and staleness
def update_usage(mems, days=8):
    try:
        u = json.loads(USAGE.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        u = {'tracking_since': today().isoformat(), 'last_seen': {}}
    lo = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)
    pats = {m['name']: re.compile(r'memory[\\/]+%s\.md|\[\[%s\]\]' % (re.escape(m['name']), re.escape(m['name'])), re.I)
            for m in mems}
    files = []
    for proj in PROJECTS.glob('*'):
        files += [p for p in proj.rglob('*.jsonl') if dt.datetime.fromtimestamp(p.stat().st_mtime, dt.timezone.utc) >= lo]
    for p in files:
        try:
            with open(p, encoding='utf-8', errors='replace') as f:
                for line in f:
                    if '"tool_use"' not in line or ('memory' not in line and '[[' not in line):
                        continue
                    try:
                        e = json.loads(line)
                    except ValueError:
                        continue
                    ts = (e.get('timestamp') or '')[:10]
                    for b in (e.get('message') or {}).get('content') or []:
                        if not isinstance(b, dict) or b.get('type') != 'tool_use':
                            continue
                        blob = json.dumps(b.get('input') or {}, ensure_ascii=False).replace('\\\\', '\\')
                        for name, rx in pats.items():
                            if rx.search(blob) and ts > u['last_seen'].get(name, ''):
                                u['last_seen'][name] = ts
        except OSError:
            continue
    USAGE.parent.mkdir(parents=True, exist_ok=True)
    USAGE.write_text(json.dumps(u, indent=1, sort_keys=True), encoding='utf-8')
    return u


def stale(mems, usage, days):
    since = dt.date.fromisoformat(usage.get('tracking_since', today().isoformat()))
    if (today() - since).days < days:
        return [], 'usage tracking started %s; first stale flags possible %s' % (since, since + dt.timedelta(days=days))
    lo = (today() - dt.timedelta(days=days)).isoformat()
    return [m for m in mems if not m['retired'] and m['modified'].isoformat() < lo
            and usage['last_seen'].get(m['name'], '') < lo], ''


# ---------------------------------------------------------------- 3. index integrity
def index_problems(mems):
    idx = mw.INDEX.read_text(encoding='utf-8') if mw.INDEX.exists() else ''
    linked = set(re.findall(r'\]\(([\w\-]+)\.md\)', idx))
    by = {m['name']: m for m in mems}
    probs = ['MEMORY.md points to %s.md, which does not exist' % n for n in sorted(linked - set(by))]
    probs += ['%s.md has no line in MEMORY.md (sessions will not see it)' % n
              for n in sorted(set(by) - linked) if not by[n]['retired']]
    return probs


# ---------------------------------------------------------------- 4. injection
def injection(m, doms, emails):
    probs = dream.injection_problems(m['body'], doms, emails)
    if HIDDEN.search(m['text']):
        probs.append('hidden or direction-changing characters')
    if BLOB.search(m['body']):
        probs.append('a long encoded-looking blob')
    if re.search(r'<!--.*?-->', m['body'], re.S):
        probs.append('an HTML comment (invisible in most Markdown viewers)')
    return sorted(set(probs))


def first_line_with(m, needle):
    for ln in m['body'].splitlines():
        if needle.lower() in ln.lower():
            return dream.trim(ln, 200)
    return dream.trim(m['body'], 120)


# ---------------------------------------------------------------- report
def already_handled(title, target):
    for r in dream.read_jsonl(dream.REJECTED):
        if r.get('title') == title and r.get('target') == target:
            return 'rejected'
    for f in dream.DREAMS.glob('audit-*.json'):
        try:
            d = json.loads(f.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        for p in d.get('proposals', []):
            if p.get('title') == title and p.get('target') == target and p.get('status') in ('pending', 'applied'):
                return p.get('status')
    return ''


def cmd_report(a):
    mems = load_memories()
    names = name_index(a.look_in)
    doms, emails = dream.allowlist()
    usage = update_usage(mems)
    d0 = today().isoformat()
    props, info = [], []

    def propose(title, action, name, evidence_quote, why, **kw):
        tgt = 'memory:%s' % name
        state = already_handled(title, tgt)
        if state:
            info.append('%s (already %s, not re-flagged)' % (title, state))
            return
        m = next(x for x in mems if x['name'] == name)
        p = {'n': 'A%d' % (len(props) + 1), 'title': title, 'action': action, 'target': tgt, 'status': 'pending',
             'evidence': [{'ts': m['modified'].isoformat(), 'who': '%s.md' % name, 'quote': evidence_quote}],
             'occurrences': 1, 'days': 1, 'why': why}
        p.update(kw)
        props.append(p)

    sections = {'dead': [], 'stale': [], 'inject': [], 'index': index_problems(mems)}
    for m in mems:
        if m['retired']:
            continue
        refs = dead_refs(m, names, a.look_in)
        for kind, what, why in refs:
            sections['dead'].append('%s: %s `%s` (%s)%s' % (m['name'], kind, what, why,
                                                           ' [historical memory, not flagged]' if m['historical'] else ''))
        if refs and not m['historical']:
            what = ', '.join('`%s`' % w for _, w, _ in refs[:4])
            plural = '' if len(refs) > 1 else 's'
            propose('%s mentions %s, which no longer exist%s' % (m['name'], what, plural), 'edit', m['name'],
                    first_line_with(m, refs[0][1].split()[0]),
                    'A memory that points at something gone can send a session down a dead path.',
                    append='(Audit %s: %s no longer exist%s. Check whether this memory still applies before relying on it.)'
                    % (d0, what, plural))
        probs = injection(m, doms, emails)
        if probs:
            sections['inject'].append('%s: %s' % (m['name'], '; '.join(probs)))
            propose('%s has text that looks injected or unvetted (%s)' % (m['name'], probs[0]), 'retire', m['name'],
                    dream.trim(m['body'], 160), 'Memory text should come from the owner or the assistant, never from an '
                    'email or web page.', reason='audit %s: %s' % (d0, '; '.join(probs)))
    st, note = stale(mems, usage, a.stale_days)
    for m in st:
        sections['stale'].append('%s (modified %s, last used %s)' % (m['name'], m['modified'], usage['last_seen'].get(m['name'], 'never')))
        propose('%s unused for %d+ days' % (m['name'], a.stale_days), 'retire', m['name'], dream.trim(m['desc'] or m['body'], 160),
                'Old, unread memories add noise to every session.', reason='audit %s: not used in %d days' % (d0, a.stale_days))

    out_dir = Path(a.out_dir) if a.out_dir else AUDITS
    json_dir = Path(a.out_dir) if a.out_dir else dream.DREAMS
    out_dir.mkdir(parents=True, exist_ok=True)
    json_dir.mkdir(parents=True, exist_ok=True)
    md = out_dir / ('memory-%s.md' % d0)
    L = ['# Memory audit %s' % d0, '',
         'Generated by scripts/memory_audit.py. %d memories checked. Proposals A1, A2 ... are applied only when the '
         'owner says "apply A1" (the chat session runs `python -I scripts/dream.py apply A1`); nothing here changed a '
         'memory.' % len(mems), '']
    for key, head in (('dead', 'Dead references'), ('inject', 'Injection check'), ('stale', 'Stale (old and unused)'),
                      ('index', 'Index integrity (MEMORY.md)')):
        L += ['## %s' % head, ''] + (['- %s' % x for x in sections[key]] or ['None.']) + ['']
    if note:
        L += ['Staleness: %s.' % note, '']
    L += ['## Proposals', '']
    for p in props:
        L += ['- %s. %s. Apply = %s.' % (p['n'], p['title'], dream.describe_change(p)),
              '  Evidence: "%s"' % p['evidence'][0]['quote']]
    if not props:
        L.append('None.')
    if info:
        L += ['', 'Not re-flagged: ' + '; '.join(info)]
    md.write_text('\n'.join(L) + '\n', encoding='utf-8')
    dj = {'date': d0, 'kind': 'audit', 'window': 'weekly', 'stats': {'memories': len(mems)}, 'proposals': props,
          'file': str(md)}
    (json_dir / ('audit-%s.json' % d0)).write_text(json.dumps(dj, ensure_ascii=False, indent=1), encoding='utf-8')
    s = ''
    if props:
        S = ['Memory audit %s: %d item%s flagged.' % (d0, len(props), '' if len(props) == 1 else 's')]
        S += ['%s. %s' % (p['n'], dream.trim(p['title'], 110)) for p in props[:8]]
        if len(props) > 8:
            S.append('(%d more in the report)' % (len(props) - 8))
        f = str(md).replace('\\', '/')
        S.append('Reply "apply A1" or "reject A1" (any ids). Report: %s' % (('logs/' + f.split('/logs/')[-1]) if '/logs/' in f else f))
        s = '\n'.join(S)
    if a.summary_out:
        Path(a.summary_out).write_text(s, encoding='utf-8')
    print(str(md))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description='Weekly memory staleness and injection sweep (no model)')
    sub = ap.add_subparsers(dest='cmd', required=True)
    r = sub.add_parser('report')
    r.add_argument('--look-in', action='append', default=[], help='extra folder to resolve paths in (repeatable)')
    r.add_argument('--out-dir')
    r.add_argument('--summary-out')
    r.add_argument('--stale-days', type=int, default=60)
    sub.add_parser('usage')
    a = ap.parse_args(argv)
    if a.cmd == 'usage':
        u = update_usage(load_memories())
        print('tracking since %s, %d memories seen' % (u['tracking_since'], len(u['last_seen'])))
        return 0
    return cmd_report(a)


if __name__ == '__main__':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
    sys.exit(main())
