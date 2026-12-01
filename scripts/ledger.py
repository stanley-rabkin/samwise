#!/usr/bin/env python3
"""ledger.py - safe writes to Ledger.md: an append-only event log plus compaction.

Why: Ledger.md (the list of open loops) can be written by the chat session, helper agents, scheduled jobs and
the nightly reset at the same time. Two writers editing the file in place can silently drop a line (read,
edit, write over the other's change). This script turns every write into an appended event instead.

How it works (standard library only, no model, no network):
  - Writers record a change as one JSON line in logs/ledger-events.jsonl (add / close / update). Appends hold
    a file lock (logs/.ledger.lock; msvcrt on Windows, fcntl elsewhere), so many processes can append at once
    without interleaving.
  - Compaction applies pending events to Ledger.md under the same lock, writing a temp file and swapping it in
    (os.replace), so a reader never sees half a file. It applies them to the CURRENT Ledger.md, so your own
    hand edits (in Obsidian or any editor) are kept. A hand edit is detected (hash differs from the last
    compaction) and noted.
  - Every operation is idempotent: running compaction twice, or the same event twice, changes nothing more.
  - Nothing is lost silently: an event that can't be applied (its --match finds no open line, or several)
    stays in logs/ledger-state.json as a conflict, is retried on every compaction, and is shown by `status`
    and in logs/hot.md. Adds from the last 7 days that are missing from Ledger.md are reported too.
  - Other scripts that must rewrite lines directly can call edit(fn), which runs their change under the same
    lock with the same atomic write.
  - make_hot.py runs compaction first, so no extra scheduled task is needed.

Dates use "timezone" from config/assistant.json when set and loadable, else the computer's local date.

Usage:
  python scripts/ledger.py add "what | waiting on: who | since YYYY-MM-DD | next: ..." [--by NAME]
  python scripts/ledger.py close --match "unique text from the open line" [--note "outcome in a few words"]
  python scripts/ledger.py update --match "unique text" [--field next --value "3/14"] [--note "text to add"]
  python scripts/ledger.py compact          # apply pending events now (make_hot.py also does this)
  python scripts/ledger.py status           # pending events, conflicts, missing adds
  python scripts/ledger.py drop EVENT_ID    # give up on a conflict (recorded, never silent)
  python scripts/ledger.py replace --base OLD --new NEW [--by NAME]   # full rewrite (nightly flush): 3-way merge
add/close/update compact right away unless --no-compact; if the lock is busy the event still waits in the log.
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

HERE = os.path.dirname(os.path.abspath(__file__))
VAULT = os.path.dirname(HERE)
LEDGER = os.path.join(VAULT, 'Ledger.md')
EVENTS = os.path.join(VAULT, 'logs', 'ledger-events.jsonl')
STATE = os.path.join(VAULT, 'logs', 'ledger-state.json')
LOCKF = os.path.join(VAULT, 'logs', '.ledger.lock')
OPEN_RE = re.compile(r'^## Open\s*$')
MARK_RE = re.compile(r'^- \[[ xX-]\] (?:✅ \S+ (?:\([^)]*\) )?)?')
MISSING_DAYS = 7

_depth = 0
_fh = None


def _config_tz():
    try:
        with open(os.path.join(VAULT, 'config', 'assistant.json'), encoding='utf-8-sig') as f:
            return (json.load(f).get('timezone') or '').strip()
    except Exception:
        return ''


def today_local():
    """Today in the configured timezone, else the computer's local date. (Windows Python may need
    `pip install tzdata` before zoneinfo can load a named timezone.)"""
    tz = _config_tz()
    if tz:
        try:
            from zoneinfo import ZoneInfo
            return dt.datetime.now(ZoneInfo(tz)).date()
        except Exception:
            pass
    return dt.date.today()


def now_utc():
    return dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


@contextlib.contextmanager
def lock(timeout=60.0):
    """Exclusive cross-process lock (re-entrant within one process). Released by the OS if the process dies."""
    global _depth, _fh
    if _depth:
        _depth += 1
        try:
            yield
        finally:
            _depth -= 1
        return
    os.makedirs(os.path.dirname(LOCKF), exist_ok=True)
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
                raise TimeoutError('ledger lock busy for %ss' % timeout)
            time.sleep(0.01 + random.random() * 0.04)
    _fh, _depth = fh, 1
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
            _fh = None


def sha(b):
    return hashlib.sha256(b).hexdigest()


def write_atomic(path, data):
    """Temp file in the same folder, flushed to disk, then swapped in. Retries if Windows has the file open."""
    tmp = '%s.tmp-%d-%s' % (path, os.getpid(), uuid.uuid4().hex[:6])
    with open(tmp, 'wb') as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    for i in range(50):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            time.sleep(0.1)
    os.remove(tmp)
    raise PermissionError('could not replace %s (file in use)' % path)


def load_state():
    try:
        with open(STATE, encoding='utf-8') as f:
            s = json.load(f)
    except FileNotFoundError:
        s = {}
    s.setdefault('offset', 0)
    s.setdefault('ledger_sha', '')
    s.setdefault('conflicts', [])
    s.setdefault('dropped', [])
    s.setdefault('hand_edits_seen', 0)
    return s


def save_state(s):
    write_atomic(STATE, (json.dumps(s, indent=1, ensure_ascii=False) + '\n').encode('utf-8'))


# ---------- reading and writing Ledger.md as text, keeping its bytes ----------

def read_ledger():
    with open(LEDGER, 'rb') as f:
        raw = f.read()
    bom = raw.startswith(b'\xef\xbb\xbf')
    text = raw[3:].decode('utf-8') if bom else raw.decode('utf-8')
    nl = '\r\n' if '\r\n' in text else '\n'
    return raw, text, nl, bom


def encode_ledger(text, bom):
    return (b'\xef\xbb\xbf' if bom else b'') + text.encode('utf-8')


# ---------- event log ----------

def one_line(s):
    return re.sub(r'\s*[\r\n]+\s*', ' ', str(s)).strip()


def append_event(ev, timeout=60.0):
    ev = dict(ev)
    ev.setdefault('id', uuid.uuid4().hex)
    ev.setdefault('ts', now_utc())
    ev.setdefault('date', today_local().isoformat())
    data = (json.dumps(ev, ensure_ascii=False) + '\n').encode('utf-8')
    with lock(timeout):
        os.makedirs(os.path.dirname(EVENTS), exist_ok=True)
        with open(EVENTS, 'ab') as f:
            if f.tell() > 0:                        # a writer killed mid-line left no newline: close that line
                with open(EVENTS, 'rb') as r:
                    r.seek(-1, 2)
                    if r.read(1) != b'\n':
                        data = b'\n' + data
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
    return ev


def read_events(offset):
    """Complete event lines from offset. Returns (events, bad, new_offset). A torn last line is left for later."""
    try:
        with open(EVENTS, 'rb') as f:
            f.seek(offset)
            buf = f.read()
    except FileNotFoundError:
        return [], [], offset
    events, bad, pos = [], [], 0
    while True:
        i = buf.find(b'\n', pos)
        if i < 0:
            break
        chunk = buf[pos:i].strip()
        if chunk:
            try:
                ev = json.loads(chunk.decode('utf-8'))
                if not isinstance(ev, dict) or 'op' not in ev:
                    raise ValueError('no op')
                events.append(ev)
            except Exception as ex:
                bad.append({'id': 'bad-%d' % (offset + pos), 'op': 'unreadable',
                            'raw': chunk.decode('utf-8', 'replace')[:500], 'reason': 'unreadable line: %s' % ex})
        pos = i + 1
    return events, bad, offset + pos


# ---------- applying one event to the text ----------

def open_section(lines):
    for i, ln in enumerate(lines):
        if OPEN_RE.match(ln):
            return i
    return None


def body_of(ln):
    return MARK_RE.sub('', ln, count=1).strip()


def apply_event(lines, ev):
    """Change lines in place. Returns (status, detail): 'applied', 'noop' (already done) or 'conflict'."""
    op = ev.get('op')
    if op == 'add':
        line = one_line(ev.get('line', ''))
        if not line:
            return 'conflict', 'empty add'
        if not line.startswith('- ['):
            line = '- [ ] ' + line
        if any(l.strip() == line for l in lines):
            return 'noop', 'line already present'
        b = body_of(line)
        if any(l.startswith('- [') and b in l for l in lines):          # also closed as "... Was: <b>"
            return 'noop', 'same item already present (maybe closed)'
        h = open_section(lines)
        if h is None:
            return 'conflict', 'Ledger.md has no "## Open" heading'
        lines.insert(h + 1, line)
        return 'applied', 'added'
    if op in ('close', 'update'):
        m = one_line(ev.get('match', ''))
        if len(m) < 6:
            return 'conflict', '--match too short to be safe'
        hits = [i for i, l in enumerate(lines) if l.startswith('- [ ] ') and m in l]
        if len(hits) > 1:
            return 'conflict', '--match fits %d open lines; use more of the line' % len(hits)
        if not hits:
            if op == 'close' and any(l.startswith(('- [x]', '- [X]')) and m in l for l in lines):
                return 'noop', 'already closed'
            if op == 'update' and any(m in l and update_done(l, ev) for l in lines if l.startswith('- [')):
                return 'noop', 'already updated'
            return 'conflict', 'no open line contains --match'
        i = hits[0]
        if op == 'close':
            rest = lines[i][6:]
            note = one_line(ev.get('note', ''))
            day = ev.get('date') or today_local().isoformat()
            lines[i] = ('- [x] ✅ %s %s. Was: %s' % (day, note.rstrip('.'), rest)) if note else ('- [x] ✅ %s %s' % (day, rest))
            return 'applied', 'closed'
        new = update_line(lines[i], ev)
        if new == lines[i]:
            return 'noop', 'already updated'
        lines[i] = new
        return 'applied', 'updated'
    return 'conflict', 'unknown op %r' % op


def update_line(ln, ev):
    field, value, note = ev.get('field'), ev.get('value'), one_line(ev.get('note', ''))
    if note and note not in ln:
        parts = ln.split(' | ')
        parts[0] = parts[0].rstrip() + ' ' + note
        ln = ' | '.join(parts)
    if field:
        field, value = one_line(field).lower().rstrip(':'), one_line(value or '')
        parts = ln.split(' | ')
        key = field if field == 'since' else field + ':'
        for j, p in enumerate(parts[1:], 1):
            if p.strip().lower().startswith(key):
                parts[j] = ('since ' + value) if field == 'since' else ('%s: %s' % (field, value))
                break
        else:
            seg = ('since ' + value) if field == 'since' else ('%s: %s' % (field, value))
            cj = next((j for j, p in enumerate(parts[1:], 1) if p.strip().lower().startswith('card:')), None)
            parts.insert(cj if cj else len(parts), seg)
        ln = ' | '.join(parts)
    return ln


def update_done(ln, ev):
    return update_line(ln, ev) == ln


# ---------- compaction ----------

def compact_locked(state=None, quiet=True):
    """Apply pending events. Caller holds lock(). Returns a summary dict."""
    s = state or load_state()
    raw, text, nl, bom = read_ledger()
    hand = bool(s['ledger_sha']) and sha(raw) != s['ledger_sha']
    if hand:
        s['hand_edits_seen'] += 1
        s['last_hand_edit_seen'] = now_utc()
    events, bad, new_off = read_events(s['offset'])
    lines = text.split(nl)
    applied, conflicts = 0, []
    dropped = {d['id'] for d in s['dropped']}
    for ev in [c['event'] for c in s['conflicts']] + events:
        if ev.get('id') in dropped:
            continue
        st, why = apply_event(lines, ev)
        if st == 'applied':
            applied += 1
        elif st == 'conflict':
            conflicts.append({'event': ev, 'reason': why, 'seen': now_utc()})
    for b in bad:
        if b['id'] not in dropped and not any(c['event'].get('id') == b['id'] for c in conflicts):
            conflicts.append({'event': b, 'reason': b['reason'], 'seen': now_utc()})
    new_text = nl.join(lines)
    out = raw
    if new_text != text:
        out = encode_ledger(new_text, bom)
        write_atomic(LEDGER, out)
    s.update(offset=new_off, ledger_sha=sha(out), conflicts=conflicts, last_compact=now_utc())
    s['missing_adds'] = missing_adds(new_text)
    save_state(s)
    res = {'events': len(events), 'applied': applied, 'conflicts': len(conflicts), 'hand_edit_seen': hand,
           'missing_adds': len(s['missing_adds']), 'changed': new_text != text}
    if not quiet:
        print(json.dumps(res))
    return res


def compact(timeout=60.0, quiet=True):
    with lock(timeout):
        return compact_locked(quiet=quiet)


def missing_adds(text):
    """Adds from the last 7 days whose item is no longer anywhere in Ledger.md (open, closed or parked)."""
    cut = (today_local() - dt.timedelta(days=MISSING_DAYS)).isoformat()
    bodies = {body_of(l) for l in text.splitlines() if l.startswith('- [')}
    flat = text
    out = []
    try:
        with open(EVENTS, encoding='utf-8') as f:
            for ln in f:
                try:
                    ev = json.loads(ln)
                except Exception:
                    continue
                if ev.get('op') != 'add' or ev.get('date', '') < cut:
                    continue
                b = body_of(one_line(ev.get('line', '')) if one_line(ev.get('line', '')).startswith('- [')
                            else '- [ ] ' + one_line(ev.get('line', '')))
                if b and b not in bodies and b not in flat:
                    out.append({'id': ev.get('id'), 'line': b[:200]})
    except FileNotFoundError:
        pass
    return out


def edit(fn, timeout=60.0):
    """For scripts that rewrite lines directly: compacts, then runs fn(text) -> new text under the lock and
    writes atomically. Returns whatever fn's caller needs via the new text."""
    with lock(timeout):
        s = load_state()
        compact_locked(s)
        s = load_state()
        raw, text, nl, bom = read_ledger()
        new = fn(text)
        if new != text:
            out = encode_ledger(new, bom)
            write_atomic(LEDGER, out)
            s['ledger_sha'] = sha(out)
            save_state(s)
        return new


# ---------- full rewrite with merge (nightly flush) ----------

def merge(base, cur, new):
    """3-way line merge: start from `new` (the rewrite), keep every list line that appeared in `cur` since
    `base` was read. A status change of a base line replaces that line; anything else goes to the top of Open.
    Returns (text, kept, notes)."""
    nl = '\r\n' if '\r\n' in new else '\n'
    bl = set(base.splitlines())
    nlines = new.split(nl)
    nset = set(l for l in nlines)
    kept, notes = 0, []
    base_by_body = {}
    for l in base.splitlines():
        if l.startswith('- ['):
            base_by_body.setdefault(body_of(l), l)
    to_top = []
    for l in cur.splitlines():
        if l in bl or l in nset or not l.strip():
            continue
        if not l.startswith('- ['):
            notes.append('non-item line changed during the rewrite, not carried: ' + l[:120])
            continue
        b = body_of(l)
        old = base_by_body.get(b)
        if old is None and '. Was: ' in b:                      # closed by `ledger.py close --note`
            b = b.split('. Was: ', 1)[1].strip()
            old = base_by_body.get(b)
        if old is not None and old in nset:
            nlines[nlines.index(old)] = l
            kept += 1
            continue
        if any(x.startswith('- [') and body_of(x) == b for x in nlines):
            continue                                            # the rewrite already has this item
        to_top.append(l)
    h = open_section(nlines)
    if to_top:
        if h is None:
            nlines.extend(to_top)
        else:
            nlines[h + 1:h + 1] = to_top
        kept += len(to_top)
    return nl.join(nlines), kept, notes


def replace(base_path, new_path, by='rewrite', timeout=120.0):
    with open(base_path, 'rb') as f:
        base = f.read().decode('utf-8-sig')
    with open(new_path, 'rb') as f:
        new = f.read().decode('utf-8-sig')
    if not re.search(r'^## Open\s*$', new, re.M):
        raise SystemExit('refused: new ledger has no "## Open" heading')
    with lock(timeout):
        s = load_state()
        compact_locked(s)
        s = load_state()
        raw, cur, nl, bom = read_ledger()
        if cur.replace('\r\n', '\n') == base.replace('\r\n', '\n'):
            text, kept, notes = new, 0, []
        else:
            text, kept, notes = merge(base, cur, new)
        if nl == '\r\n' and '\r\n' not in text:
            text = text.replace('\n', '\r\n')
        out = encode_ledger(text, bom)
        if out != raw:
            write_atomic(LEDGER, out)
        s['ledger_sha'] = sha(out)
        s['last_replace'] = {'by': by, 'ts': now_utc(), 'kept_from_concurrent': kept, 'notes': notes}
        s['missing_adds'] = missing_adds(text)
        save_state(s)
    print(json.dumps({'replaced': True, 'kept_from_concurrent': kept, 'notes': notes}))
    return 0


# ---------- CLI ----------

def status():
    s = load_state()
    events, bad, _ = read_events(s['offset'])
    print('pending events: %d, unreadable: %d' % (len(events), len(bad)))
    for c in s['conflicts']:
        e = c['event']
        print('CONFLICT %s %s %s: %s' % (e.get('id', '?')[:12], e.get('op'), (e.get('match') or e.get('line') or e.get('raw') or '')[:80], c['reason']))
    for m in s.get('missing_adds', []):
        print('MISSING add %s: %s' % (m['id'][:12], m['line'][:100]))
    print('last compaction %s; hand edits noticed so far: %d' % (s.get('last_compact', 'never'), s['hand_edits_seen']))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description='Safe Ledger.md writes (event log + compaction).')
    sub = ap.add_subparsers(dest='cmd', required=True)
    a = sub.add_parser('add'); a.add_argument('line')
    c = sub.add_parser('close'); c.add_argument('--match', required=True); c.add_argument('--note', default='')
    u = sub.add_parser('update'); u.add_argument('--match', required=True)
    u.add_argument('--field'); u.add_argument('--value', default=''); u.add_argument('--note', default='')
    for p in (a, c, u):
        p.add_argument('--by', default=os.environ.get('ASSISTANT_WRITER', 'chat'))
        p.add_argument('--no-compact', action='store_true')
    sub.add_parser('compact'); sub.add_parser('status')
    d = sub.add_parser('drop'); d.add_argument('event_id')
    r = sub.add_parser('replace'); r.add_argument('--base', required=True); r.add_argument('--new', required=True)
    r.add_argument('--by', default='rewrite')
    x = ap.parse_args(argv)

    if x.cmd in ('add', 'close', 'update'):
        ev = {'op': x.cmd, 'by': x.by}
        if x.cmd == 'add':
            ev['line'] = one_line(x.line)
        else:
            ev['match'] = one_line(x.match)
            if x.note:
                ev['note'] = one_line(x.note)
        if x.cmd == 'update':
            if not x.field and not x.note:
                ap.error('update needs --field/--value or --note')
            if x.field:
                ev['field'], ev['value'] = x.field, x.value
        ev = append_event(ev)
        print('logged %s %s' % (x.cmd, ev['id'][:12]))
        if not x.no_compact:
            try:
                with lock(30):
                    compact_locked()
                    s = load_state()
                hit = [cf for cf in s['conflicts'] if cf['event'].get('id') == ev['id']]
                print('NOT APPLIED: %s (kept; see `ledger.py status`)' % hit[0]['reason'] if hit else 'applied to Ledger.md')
                return 2 if hit else 0
            except TimeoutError:
                print('lock busy: event saved, applies at the next compaction (make_hot.py)')
        return 0
    if x.cmd == 'compact':
        compact(quiet=False)
        return 0
    if x.cmd == 'status':
        return status()
    if x.cmd == 'drop':
        with lock():
            s = load_state()
            hit = [cf for cf in s['conflicts'] if cf['event'].get('id', '').startswith(x.event_id)]
            if len(hit) != 1:
                print('no single conflict starts with %s' % x.event_id)
                return 1
            s['dropped'].append({'id': hit[0]['event']['id'], 'ts': now_utc(), 'event': hit[0]['event']})
            s['conflicts'] = [cf for cf in s['conflicts'] if cf is not hit[0]]
            save_state(s)
        print('dropped %s (recorded in ledger-state.json)' % hit[0]['event']['id'][:12])
        return 0
    if x.cmd == 'replace':
        return replace(x.base, x.new, x.by)
    return 1


if __name__ == '__main__':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
    sys.exit(main())
