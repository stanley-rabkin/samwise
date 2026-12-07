#!/usr/bin/env python3
"""memory_write.py - the one safe writer for the assistant's long-term memory and rule files.

Claude Code keeps per-project memory as Markdown files in ~/.claude/projects/<project>/memory/ (one file per memory,
plus a MEMORY.md index), and rules in CLAUDE.md files. Several writers touch them: the chat session, helper agents,
the nightly dream job's approved proposals, and you in an editor. This script is the single door for the assistant's
writes, so every change is recorded, attributed and reversible.

What it does (standard library only, no model, no network):
  - Versioning: every change appends one JSON line to logs/memory-events.jsonl. Each event carries the full new
    content, so any version can be shown or restored with `history` / `show` / `rollback`. A rollback is itself an
    event, so it can be undone too.
  - Provenance: memory files get created / modified / source / author in a `metadata:` block in their frontmatter.
    The full trail (every author and source) lives in the event log.
  - Concurrency: a cross-process lock (logs/.memory.lock) plus compare-and-retry: hash the file before computing the
    change, and write only if the hash is unchanged under the lock; otherwise re-read and retry.
  - Out-of-band edits (the model's own Write tool, a hand edit) are not lost: before any write, and on `sync`, a
    changed file is captured as an "external" event first.
  - Secrets: content that looks like a credential is refused (writes) or withheld from the log (captures).
  - Scheduled jobs: Common.ps1 starts every `claude -p` job with ASSISTANT_JOB_RUN=1, and every write command
    refuses to run then. Only `sync`, `history`, `show` and `list` work inside a job.

Targets: a memory name (`verify-sends` or `verify-sends.md`), `index` (MEMORY.md), `rules:vault` (the vault's
CLAUDE.md) or `rules:user` (~/.claude/CLAUDE.md).

The memory folder is ~/.claude/projects/<vault path with every non-alphanumeric character turned into "-">/memory,
or "memory_dir" in config/assistant.json if you set it.

Usage (python -I scripts/memory_write.py <cmd> ...; every write needs --author and --source):
  add NAME --description D --type feedback|project|user|reference (--body T | --body-file F)
          [--title T] [--hook H] --author bot|owner|dream --source chat:<message id>|dream:<date>#<n>|...
  update NAME (--body T | --body-file F | --append T | --find X --replace Y) [--description D] --author --source
  retire NAME --reason R --author --source         marks it retired and drops its MEMORY.md line (file is kept)
  index NAME --title T --hook H --author --source    add or rewrite its MEMORY.md line
  rule rules:vault|rules:user (--find X --replace Y | --section "## Rules" --append-text T) --author --source
  history TARGET                     versions, oldest first
  show TARGET [--version N]          content of a version (default: newest recorded)
  rollback TARGET --to N --author --source
  sync                               record out-of-band changes as events (no file is modified)
  list                               memories with their provenance
Exit codes: 0 ok, 1 error, 2 refused (bad input, conflict), 3 refused (secret or job run).
"""
import argparse
import contextlib
import datetime as dt
import hashlib
import json
import os
import random
import re
import sys
import time
import uuid
from pathlib import Path

HOME = Path.home()
VAULT = Path(__file__).resolve().parent.parent
JOB_ENV = 'ASSISTANT_JOB_RUN'


def _config():
    try:
        return json.loads((VAULT / 'config' / 'assistant.json').read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return {}


def project_dir(vault=VAULT):
    """Claude Code's folder for a project: the absolute path with every non-alphanumeric character turned into '-'."""
    return HOME / '.claude' / 'projects' / re.sub(r'[^A-Za-z0-9]', '-', str(vault))


_root = os.environ.get('MEMORY_WRITE_ROOT')  # tests only: everything under one temp folder
if _root:
    R = Path(_root)
    MEM_DIR = R / 'memory'
    EVENTS = R / 'memory-events.jsonl'
    LOCKF = R / '.memory.lock'
    RULES = {'rules:vault': R / 'vault-CLAUDE.md', 'rules:user': R / 'user-CLAUDE.md'}
else:
    _md = _config().get('memory_dir')
    MEM_DIR = Path(os.path.expanduser(_md)) if _md else project_dir() / 'memory'
    EVENTS = VAULT / 'logs' / 'memory-events.jsonl'
    LOCKF = VAULT / 'logs' / '.memory.lock'
    RULES = {'rules:vault': VAULT / 'CLAUDE.md', 'rules:user': HOME / '.claude' / 'CLAUDE.md'}
INDEX = MEM_DIR / 'MEMORY.md'
NAME_RE = re.compile(r'^[a-z0-9][a-z0-9\-]{1,80}$')
TYPES = ('feedback', 'project', 'user', 'reference')
STATS = {'retries': 0}

# Secret VALUES (key formats, tokens, credentials in URLs), not words like "password".
SECRET_RES = [re.compile(p) for p in (
    r'-----BEGIN [A-Z ]*PRIVATE KEY-----', r'sk-ant-[A-Za-z0-9_\-]{20,}', r'\bsk-(or-v1-|proj-)?[A-Za-z0-9_\-]{32,}',
    r'\b(gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})', r'\bxox[abprs]-[A-Za-z0-9\-]{10,}',
    r'\bAIza[0-9A-Za-z_\-]{35}', r'\bya29\.[0-9A-Za-z_\-]{20,}|\b1//0[0-9A-Za-z_\-]{20,}', r'\bAKIA[0-9A-Z]{16}\b',
    r'\beyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}',
    r'\b\d{8,10}:[A-Za-z0-9_\-]{35}\b',  # Telegram bot token
    r'(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=\-]{20,}',
    r'(?i)"(refresh_token|access_token|client_secret|private_key|id_token|api_?key|apikey|secret|password|token)"\s*:\s*"[^"]{8,}"',
    r'(?i)\b(api[_-]?key|apikey|secret|token|passwd|password|access[_-]?key)\b["\']?\s*[:=]\s*["\']?[A-Za-z0-9_\-+/=.]{16,}',
    r'(?i)[?&](token|key|access_token|api_key|apikey|sig|signature|secret|auth)=[A-Za-z0-9._%\-]{16,}',
    r'(?i)\b[a-z][a-z0-9+.\-]*://[^/\s:@]+:[^/\s:@]{6,}@',   # user:password@host
    r'(?i)/private-[0-9a-f]{16,}/',                          # private calendar feed URLs
    r'(?m)^01000000d08c9ddf0115d1118c7a00c04fc297eb')]       # Windows DPAPI blob (an exported encrypted credential)


class Refused(Exception):
    code = 2


class SecretRefused(Refused):
    code = 3


def looks_secret(text):
    return any(r.search(text or '') for r in SECRET_RES)


def now_utc():
    return dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def sha(b):
    return None if b is None else hashlib.sha256(b).hexdigest()


def in_job():
    return os.environ.get(JOB_ENV) == '1'


# ---------------------------------------------------------------- lock
_depth = 0


@contextlib.contextmanager
def lock(timeout=60.0):
    """Exclusive cross-process lock, re-entrant within one process. The OS releases it if the process dies."""
    global _depth
    if _depth:
        _depth += 1
        try:
            yield
        finally:
            _depth -= 1
        return
    LOCKF.parent.mkdir(parents=True, exist_ok=True)
    fh = open(LOCKF, 'a+b')
    deadline = time.monotonic() + timeout
    while True:
        try:
            if os.name == 'nt':
                import msvcrt
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except OSError:
            if time.monotonic() > deadline:
                fh.close()
                raise TimeoutError('memory lock busy for %ss' % timeout)
            time.sleep(0.01 + random.random() * 0.04)
    _depth = 1
    try:
        yield
    finally:
        _depth = 0
        try:
            if os.name == 'nt':
                import msvcrt
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(fh, fcntl.LOCK_UN)
        finally:
            fh.close()


def prepare_tmp(path, data):
    """Write the new content to a temp file next to the target and flush it to disk (the slow part)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name('%s.tmp-%d-%s' % (path.name, os.getpid(), uuid.uuid4().hex[:6]))
    with open(tmp, 'wb') as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    return tmp


def commit_tmp(tmp, path):
    """Swap the temp file in. Retries while Windows has the target open."""
    for _ in range(50):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            time.sleep(0.1)
    os.remove(tmp)
    raise PermissionError('could not replace %s (file in use)' % path)


def read_or_none(path):
    try:
        return Path(path).read_bytes()
    except FileNotFoundError:
        return None


# ---------------------------------------------------------------- targets and events
def target_key(name):
    n = name.strip()
    if n in RULES or n == 'index':
        return n
    if n.lower() in ('memory.md', 'memory'):
        return 'index'
    n = n[:-3] if n.endswith('.md') else n
    if not NAME_RE.match(n):
        raise Refused('bad memory name %r: use lowercase letters, digits and dashes' % name)
    return n


def target_path(key):
    if key in RULES:
        return RULES[key]
    if key == 'index':
        return INDEX
    return MEM_DIR / (key + '.md')


def load_events(key=None):
    out = []
    try:
        with open(EVENTS, encoding='utf-8') as f:
            for line in f:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if key is None or e.get('target') == key:
                    out.append(e)
    except FileNotFoundError:
        pass
    return out


def append_event(ev):
    EVENTS.parent.mkdir(parents=True, exist_ok=True)
    with lock():
        with open(EVENTS, 'ab') as f:
            f.write((json.dumps(ev, ensure_ascii=False) + '\n').encode('utf-8'))
            f.flush()
            os.fsync(f.fileno())


def make_event(op, key, before, after, author, source, note=''):
    text = None if after is None else after.decode('utf-8', errors='replace')
    ev = {'id': uuid.uuid4().hex[:12], 'ts': now_utc(), 'op': op, 'target': key, 'author': author,
          'source': source, 'before_sha': sha(before), 'after_sha': sha(after)}
    if note:
        ev['note'] = note
    if text is not None and looks_secret(text):
        ev['content'] = None
        ev['withheld'] = 'secret-scan'
    else:
        ev['content'] = text
    return ev


def capture_external(key, current):
    """Under the lock: if the file differs from what the log last recorded, record it first (never lost)."""
    evs = load_events(key)
    last = evs[-1]['after_sha'] if evs else 'none'
    if last == sha(current):
        return None
    if current is None and not evs:
        return None
    op = 'baseline' if not evs else 'external'
    ev = make_event(op, key, None, current, 'external', 'out-of-band change found by memory_write.py',
                    '' if evs else 'first version on record')
    if evs:
        ev['before_sha'] = last
    append_event(ev)
    return ev


def cas_write(key, transform, op, author, source, note='', retries=30):
    """Compare-and-retry write. transform(old_bytes_or_None) -> new bytes, or None for no change.

    Optimistic first: read and compute outside the lock, then under the lock write only if the hash is still the
    one we read. After 3 misses it turns pessimistic: read and compute inside the lock, which stops other
    memory_write.py writers; only an unlocked outside writer can still force a retry."""
    if in_job():
        raise SecretRefused('refused: memory and rule writes are not allowed inside a scheduled job run')
    if not author or not source:
        raise Refused('--author and --source are required for every write')
    path = target_path(key)
    for attempt in range(retries):
        if attempt:
            STATS['retries'] += 1
            time.sleep(random.random() * 0.01 * min(attempt, 10))
        outer = lock() if attempt >= 3 else contextlib.nullcontext()
        with outer:
            old = read_or_none(path)
            h0 = sha(old)
            new = transform(old)
            if new is None or new == old:
                return {'status': 'unchanged', 'target': key}
            if looks_secret(new.decode('utf-8', errors='replace')):
                raise SecretRefused('refused: the new text looks like it contains a secret (keep secrets out of memory)')
            tmp = prepare_tmp(path, new)  # slow disk flush before the final hash check keeps the race window small
            try:
                with lock():
                    cur = read_or_none(path)
                    if sha(cur) != h0:
                        continue  # changed between our read and the lock: recompute from the fresh content
                    capture_external(key, cur)
                    if sha(read_or_none(path)) != h0:  # last look right before the swap (unlocked writers)
                        continue
                    commit_tmp(tmp, path)
                    tmp = None
                    check = read_or_none(path)
                    ev = make_event(op, key, cur, new, author, source, note)
                    if sha(check) != sha(new):
                        ev['note'] = (ev.get('note', '') + ' | file changed again right after the write').strip(' |')
                    append_event(ev)
                    return {'status': 'ok', 'target': key, 'op': op, 'event': ev['id'], 'before': (h0 or '')[:8],
                            'after': sha(new)[:8], 'retries': attempt}
            finally:
                if tmp is not None:
                    try:
                        os.remove(tmp)
                    except OSError:
                        pass
    raise Refused('gave up after %d retries: %s kept changing under us' % (retries, path.name))


# ---------------------------------------------------------------- frontmatter helpers (line based, no YAML library)
def split_fm(text):
    if not text.startswith('---'):
        return None, text
    lines = text.split('\n')
    for i in range(1, len(lines)):
        if lines[i].strip() == '---':
            return lines[1:i], '\n'.join(lines[i + 1:])
    return None, text


def join_fm(fm, body):
    return '---\n' + '\n'.join(fm) + '\n---\n' + body


def yq(v):
    v = str(v)
    if v == '' or re.search(r'[:#\'"\[\]{}&*!|>%@`,]|^[\s\-?]|\s$', v):
        return json.dumps(v, ensure_ascii=False)
    return v


def _unquote(v):
    v = v.strip()
    if v.startswith('"'):
        try:
            return json.loads(v)
        except ValueError:
            return v.strip('"')
    return v


def get_meta(fm, key):
    inblock = False
    for ln in fm or []:
        if ln.startswith('metadata:'):
            inblock = True
            continue
        if inblock:
            if not ln.startswith('  '):
                inblock = False
                continue
            m = re.match(r'^  ([\w\-]+):\s*(.*)$', ln)
            if m and m.group(1) == key:
                return _unquote(m.group(2))
    return None


def get_top(fm, key):
    for ln in fm or []:
        m = re.match(r'^([\w\-]+):\s*(.*)$', ln)
        if m and m.group(1) == key:
            return _unquote(m.group(2))
    return None


def set_meta(fm, key, value):
    fm = list(fm)
    start = next((i for i, ln in enumerate(fm) if ln.startswith('metadata:')), None)
    line = '  %s: %s' % (key, yq(value))
    if start is None:
        return fm + ['metadata:', line]
    end = start + 1
    while end < len(fm) and fm[end].startswith('  '):
        if re.match(r'^  %s:' % re.escape(key), fm[end]):
            fm[end] = line
            return fm
        end += 1
    fm.insert(end, line)
    return fm


def set_top(fm, key, value):
    fm = list(fm)
    line = '%s: %s' % (key, yq(value))
    for i, ln in enumerate(fm):
        if re.match(r'^%s:' % re.escape(key), ln):
            fm[i] = line
            return fm
    meta = next((i for i, ln in enumerate(fm) if ln.startswith('metadata:')), len(fm))
    fm.insert(meta, line)
    return fm


def stamp(fm, author, source):
    fm = set_meta(fm, 'modified', now_utc())
    fm = set_meta(fm, 'source', source)
    return set_meta(fm, 'author', author)


# ---------------------------------------------------------------- operations
def body_arg(a):
    if getattr(a, 'body_file', None):
        return Path(a.body_file).read_text(encoding='utf-8')
    return a.body


def index_line(name, title, hook):
    return '- [%s](%s.md) - %s' % (title.strip(), name, hook.strip())


def set_index(name, title, hook, author, source, remove=False):
    want = None if remove else index_line(name, title, hook)

    def tf(old):
        lines = (old or b'').decode('utf-8').split('\n')
        pat = re.compile(r'\]\(%s\.md\)' % re.escape(name))
        hit = [i for i, ln in enumerate(lines) if pat.search(ln)]
        if remove:
            if not hit:
                return None
            lines = [ln for i, ln in enumerate(lines) if i not in hit]
        elif hit:
            if lines[hit[0]] == want:
                return None
            lines[hit[0]] = want
        else:
            while lines and lines[-1] == '':
                lines.pop()
            lines += [want, '']
        return '\n'.join(lines).encode('utf-8')
    return cas_write('index', tf, 'index-remove' if remove else 'index', author, source, note=name)


def op_add(name, description, mtype, body, title, hook, author, source):
    key = target_key(name)
    if key in RULES or key == 'index':
        raise Refused('add is for memories; use rule for CLAUDE.md files')
    if mtype not in TYPES:
        raise Refused('--type must be one of %s' % ', '.join(TYPES))
    if not body or not body.strip():
        raise Refused('empty body')
    ts = now_utc()
    fm = ['name: %s' % key, 'description: %s' % yq(description), 'metadata:', '  node_type: memory',
          '  type: %s' % mtype, '  created: %s' % ts, '  modified: %s' % ts, '  source: %s' % yq(source),
          '  author: %s' % yq(author)]
    content = join_fm(fm, '\n' + body.strip() + '\n').encode('utf-8')

    def tf(old):
        if old is not None:
            raise Refused('%s.md already exists: use update' % key)
        return content
    r = cas_write(key, tf, 'add', author, source)
    r['index'] = set_index(key, title or key.replace('-', ' ').capitalize(), hook or description, author, source)
    return r


def op_update(name, author, source, body=None, append=None, find=None, replace=None, description=None):
    key = target_key(name)
    if key in RULES or key == 'index':
        raise Refused('update is for memories; use rule for CLAUDE.md files')

    def tf(old):
        if old is None:
            raise Refused('%s.md does not exist: use add' % key)
        text = old.decode('utf-8')
        fm, b = split_fm(text)
        if find is not None:
            n = text.count(find)
            if n != 1:
                raise Refused('--find text occurs %d times in %s.md (needs exactly 1)' % (n, key))
            if fm is not None and find not in b:
                raise Refused('--find must be in the body, not the frontmatter')
            b = b.replace(find, replace or '', 1)
        if body is not None:
            b = '\n' + body.strip() + '\n'
        if append:
            b = b.rstrip('\n') + '\n' + append.strip() + '\n'
        if fm is None:
            return b.encode('utf-8') if b != text else None
        if description:
            fm = set_top(fm, 'description', description)
        return join_fm(stamp(fm, author, source), b).encode('utf-8')
    return cas_write(key, tf, 'update', author, source)


def op_retire(name, reason, author, source):
    key = target_key(name)

    def tf(old):
        if old is None:
            raise Refused('%s.md does not exist' % key)
        fm, b = split_fm(old.decode('utf-8'))
        fm = set_meta(fm if fm is not None else ['name: %s' % key], 'status', 'retired')
        fm = set_meta(fm, 'retired_reason', reason)
        return join_fm(stamp(fm, author, source), b).encode('utf-8')
    r = cas_write(key, tf, 'retire', author, source, note=reason)
    r['index'] = set_index(key, '', '', author, source, remove=True)
    return r


def op_rule(target, author, source, find=None, replace=None, section=None, append_text=None):
    if target not in RULES:
        raise Refused('rule target must be one of %s' % ', '.join(RULES))

    def tf(old):
        if old is None:
            raise Refused('%s not found' % RULES[target])
        text = old.decode('utf-8')
        if find is not None:
            n = text.count(find)
            if n != 1:
                raise Refused('--find text occurs %d times in %s (needs exactly 1)' % (n, RULES[target].name))
            return text.replace(find, replace or '', 1).encode('utf-8')
        if section and append_text:
            lines = text.split('\n')
            try:
                s = next(i for i, ln in enumerate(lines) if ln.strip() == section.strip())
            except StopIteration:
                raise Refused('section %r not found' % section)
            e = next((i for i in range(s + 1, len(lines)) if lines[i].startswith('## ')), len(lines))
            ins = e
            while ins > s + 1 and lines[ins - 1].strip() == '':
                ins -= 1
            lines[ins:ins] = [append_text.rstrip() + ('\r' if '\r\n' in text else '')]  # keep the file's line endings
            return '\n'.join(lines).encode('utf-8')
        raise Refused('give --find/--replace or --section/--append-text')
    return cas_write(target, tf, 'rule', author, source)


def op_rollback(name, to, author, source):
    key = target_key(name)
    evs = load_events(key)
    if not 1 <= to <= len(evs):
        raise Refused('%s has versions 1-%d' % (key, len(evs)))
    ev = evs[to - 1]
    if ev.get('content') is None:
        raise Refused('version %d has no stored content (%s)' % (to, ev.get('withheld') or 'file was absent'))
    data = ev['content']
    if key not in RULES and key != 'index':
        fm, b = split_fm(data)
        if fm is not None:
            data = join_fm(stamp(fm, author, source), b)
    return cas_write(key, lambda old: data.encode('utf-8'), 'rollback', author, source,
                     note='to v%d (%s)' % (to, ev['id']))


def all_targets():
    keys = ['index'] + sorted(p.stem for p in MEM_DIR.glob('*.md') if p.name != 'MEMORY.md') + list(RULES)
    logged = {e['target'] for e in load_events()}
    return keys + sorted(k for k in logged if k not in keys)


def op_sync():
    found = []
    with lock():
        for key in all_targets():
            ev = capture_external(key, read_or_none(target_path(key)))
            if ev:
                found.append('%s %s' % (ev['op'], key))
    return found


def op_list():
    rows = []
    for p in sorted(MEM_DIR.glob('*.md')):
        if p.name == 'MEMORY.md':
            continue
        fm, _ = split_fm(p.read_text(encoding='utf-8'))

        def g(k):
            return get_meta(fm, k) or '-'
        rows.append('%-42s created %-20s modified %-20s author %-12s %s%s' % (
            p.stem, g('created'), g('modified'), g('author'), g('source'),
            '  [retired]' if get_meta(fm, 'status') == 'retired' else ''))
    return rows


# ---------------------------------------------------------------- CLI
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)

    def w(p):
        p.add_argument('--author', required=True)
        p.add_argument('--source', required=True)
        return p
    p = w(sub.add_parser('add'))
    p.add_argument('name'); p.add_argument('--description', required=True); p.add_argument('--type', required=True)
    p.add_argument('--body'); p.add_argument('--body-file'); p.add_argument('--title'); p.add_argument('--hook')
    p = w(sub.add_parser('update'))
    p.add_argument('name'); p.add_argument('--body'); p.add_argument('--body-file'); p.add_argument('--append')
    p.add_argument('--find'); p.add_argument('--replace'); p.add_argument('--description')
    p = w(sub.add_parser('retire'))
    p.add_argument('name'); p.add_argument('--reason', required=True)
    p = w(sub.add_parser('index'))
    p.add_argument('name'); p.add_argument('--title', required=True); p.add_argument('--hook', required=True)
    p = w(sub.add_parser('rule'))
    p.add_argument('target'); p.add_argument('--find'); p.add_argument('--replace'); p.add_argument('--section')
    p.add_argument('--append-text')
    p = sub.add_parser('history'); p.add_argument('target')
    p = sub.add_parser('show'); p.add_argument('target'); p.add_argument('--version', type=int)
    p = w(sub.add_parser('rollback')); p.add_argument('target'); p.add_argument('--to', type=int, required=True)
    sub.add_parser('sync')
    sub.add_parser('list')
    a = ap.parse_args(argv)
    try:
        if a.cmd == 'add':
            r = op_add(a.name, a.description, a.type, body_arg(a), a.title, a.hook, a.author, a.source)
        elif a.cmd == 'update':
            if a.find is not None and a.replace is None:
                raise Refused('--find needs --replace (use --replace "" to delete)')
            r = op_update(a.name, a.author, a.source, body_arg(a), a.append, a.find, a.replace, a.description)
        elif a.cmd == 'retire':
            r = op_retire(a.name, a.reason, a.author, a.source)
        elif a.cmd == 'index':
            r = set_index(target_key(a.name), a.title, a.hook, a.author, a.source)
        elif a.cmd == 'rule':
            r = op_rule(a.target, a.author, a.source, a.find, a.replace, a.section, a.append_text)
        elif a.cmd == 'history':
            for i, e in enumerate(load_events(target_key(a.target)), 1):
                print('v%d %s %-12s by %s (%s) %s->%s %s' % (i, e['ts'], e['op'], e.get('author'), e.get('source'),
                      (e.get('before_sha') or 'none')[:8], (e.get('after_sha') or 'none')[:8], e.get('note', '')))
            return 0
        elif a.cmd == 'show':
            evs = load_events(target_key(a.target))
            if not evs:
                raise Refused('no recorded versions (run sync first)')
            n = a.version or len(evs)
            if not 1 <= n <= len(evs):
                raise Refused('versions are 1-%d' % len(evs))
            e = evs[n - 1]
            sys.stdout.write(e['content'] if e.get('content') is not None else '[no content: %s]\n' % (e.get('withheld') or 'absent'))
            return 0
        elif a.cmd == 'rollback':
            r = op_rollback(a.target, a.to, a.author, a.source)
        elif a.cmd == 'sync':
            f = op_sync()
            print('sync: %d change(s) recorded%s' % (len(f), (': ' + '; '.join(f[:20])) if f else ''))
            return 0
        else:
            print('\n'.join(op_list()) or 'no memories in %s' % MEM_DIR)
            return 0
        print(json.dumps(r, ensure_ascii=False))
        return 0
    except Refused as e:
        print('REFUSED: %s' % e, file=sys.stderr)
        return e.code
    except (TimeoutError, OSError) as e:
        print('ERROR: %s' % e, file=sys.stderr)
        return 1


if __name__ == '__main__':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    except Exception:
        pass
    sys.exit(main())
