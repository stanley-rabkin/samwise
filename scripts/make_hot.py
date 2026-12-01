#!/usr/bin/env python3
"""make_hot.py - write logs/hot.md, the short "hot context" summary of Ledger.md.

Why: importing the whole Ledger.md into every session gets expensive as it grows (every message pays for it).
The vault CLAUDE.md imports logs/hot.md instead; Ledger.md stays the full source of truth.
Deterministic, no model, no network. Before building, it runs ledger.py compaction (pending events from
logs/ledger-events.jsonl applied to Ledger.md under the ledger lock). That is the only way it changes
Ledger.md; hot.md is written atomically under the same lock.

What goes in logs/hot.md:
  (a) a header: generated file, full list in Ledger.md, grep Ledger.md before saying
      "nothing pending" or answering about a specific loop
  (b) today's date (timezone from config/assistant.json, else local)
  (c) "hot" open items: waiting on the owner or a listed partner, or a date within the next 7 days, or
      marked urgent / USAGE LIMIT / HOLD. One line each, IDs, emails, phones and paths
      stripped. Drafts waiting on the owner's "send" are grouped on one line by name.
  (d) every other open item, counted by theme (themes from config/assistant.json), with the 5 newest titles
  (e) standing holds (items marked HOLD / HELD / PAUSED / "Do not")
  A footer accounts for every open item (shown + counted = total), so nothing drops silently.

Usage:
  python scripts/make_hot.py                  # writes logs/hot.md
  python scripts/make_hot.py --stdout         # print instead of writing
  python scripts/make_hot.py --date YYYY-MM-DD
Exit 0 on success, 1 if the accounting check fails (then nothing is written).
"""
import argparse
import contextlib
import datetime as dt
import os
import re
import sys

VAULT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LEDGER = os.path.join(VAULT, 'Ledger.md')
OUT = os.path.join(VAULT, 'logs', 'hot.md')
TARGET_CHARS = 5000
LINE_MAX = 160
HOT_DAYS = 7

URGENT_RE = re.compile(r'(?i:\burgent\b)|\bUSAGE LIMIT\b|\bHOLD\b|\bHELD\b')
HOLD_RE = re.compile(r'\bHOLD\b|\bHELD\b|\bPAUSED\b|\bDo not\b')
DATE_ISO = re.compile(r'\b(20\d\d)-(\d\d)-(\d\d)\b')
DATE_MD = re.compile(r'(?<![\d/])(1[0-2]|0?[1-9])/([12]\d|3[01]|0?[1-9])(?![\d/])')


def load_config():
    """config/assistant.json (see config/assistant.example.json). Missing file or keys: safe defaults."""
    try:
        import json
        with open(os.path.join(VAULT, 'config', 'assistant.json'), encoding='utf-8-sig') as f:
            c = json.load(f)
    except Exception:
        c = {}
    return {
        'owner': (c.get('owner_name') or 'Me').strip(),
        'assistant': (c.get('assistant_name') or 'Assistant').strip(),
        'partners': [p.strip() for p in c.get('partners', []) if p.strip()],
        'themes': [(n, rx) for n, rx in c.get('hot_themes', [])],
        'tz': (c.get('timezone') or '').strip(),
    }


CFG = load_config()
THEMES = CFG['themes'] + [('Other', r'.')]


def today_local():
    if CFG['tz']:
        try:
            from zoneinfo import ZoneInfo
            return dt.datetime.now(ZoneInfo(CFG['tz'])).date()
        except Exception:
            pass
    return dt.date.today()


def parse_ledger(text):
    """Return open items: dicts with raw, title, waiting, since, next."""
    m = re.search(r'^## Open\s*$', text, re.M)
    if not m:
        raise SystemExit('Ledger.md has no "## Open" section')
    body = text[m.end():]
    end = re.search(r'^## ', body, re.M)
    if end:
        body = body[:end.start()]
    items, cur = [], None
    for line in body.splitlines():
        if re.match(r'^\s*- \[[ xX]\]', line):
            cur = {'done': not line.lstrip().startswith('- [ ]'), 'raw': line.strip()}
            items.append(cur)
        elif cur is not None and line.strip():
            cur['raw'] += ' ' + line.strip()        # continuation line: keep with its item
    out = []
    for it in items:
        if it['done']:
            continue
        raw = re.sub(r'^- \[ \]\s*', '', it['raw'])
        parts = raw.split(' | ')
        f = {'raw': raw, 'title': [], 'waiting': '', 'since': '', 'next': ''}
        for p in parts:
            pl = p.strip()
            low = pl.lower()
            if low.startswith('waiting on:'):
                f['waiting'] = pl.split(':', 1)[1].strip()
            elif low.startswith('since '):
                f['since'] = pl[6:].strip()
            elif low.startswith('next:'):
                f['next'] = pl.split(':', 1)[1].strip()
            elif low.startswith('card:'):
                continue                      # optional dashboard card suffix, not ledger text
            elif not f['waiting']:
                f['title'].append(pl)
            else:
                f['next'] = (f['next'] + ' ' + pl).strip()
        f['title'] = ' | '.join(f['title'])
        out.append(f)
    return out


def dates_in(s, today):
    found = []
    for y, mo, d in DATE_ISO.findall(s):
        try:
            found.append(dt.date(int(y), int(mo), int(d)))
        except ValueError:
            pass
    s2 = DATE_ISO.sub(' ', s)
    for mo, d in DATE_MD.findall(s2):
        try:
            x = dt.date(today.year, int(mo), int(d))
        except ValueError:
            continue
        if (today - x).days > 60:          # a December note about January
            x = x.replace(year=today.year + 1)
        found.append(x)
    return found


def upcoming(item, today):
    """Earliest coming date: from the next field (today counts), else from the title or
    waiting-on text (strictly after today, since "posted 11/25" in a title is history)."""
    ds = sorted(d for d in dates_in(item['next'], today) if d >= today)
    if ds:
        return ds[0]
    ds = sorted(d for f in (item['title'], item['waiting']) for d in dates_in(f, today) if d > today)
    return ds[0] if ds else None


def clean(s, keep_parens=False):
    s = re.sub(r'\(\d{3}\)\s*\d{3}-\d{4}', '', s)                       # phones
    s = re.sub(r'\S+@\S+', '', s)                                         # emails
    s = re.sub(r'\br-?\d{8,}\b', '', s)                                   # draft ids
    s = re.sub(r'\b[0-9a-f]{16}\b', '', s)                                # thread ids
    s = re.sub(r'(?:[A-Za-z]:\\|\.\.\.)?[\w.\\/-]+\.(?:md|pdf|docx|py|ps1|json|xlsx|html)\b(?:/\.pdf)?', '', s)
    s = re.sub(r'https?://\S+', '', s)
    s = s.replace('**', '')
    if not keep_parens:
        prev = None
        while prev != s:
            prev, s = s, re.sub(r'\s*\([^()]*\)', '', s)
    s = re.sub(r',\s*,', ',', s)
    s = re.sub(r'\s+([,.;:])', r'\1', s)
    s = re.sub(r'\(\s*[,;]?\s*\)', '', s)
    s = re.sub(r'[,;:]\s*$', '', s.strip())
    return re.sub(r'\s{2,}', ' ', s).strip()


def short_title(item, limit, keep_parens=False):
    t = clean(item['title'], keep_parens)
    sents = re.split(r'(?<=[.!?])\s+(?=[A-Z0-9"\'])', t)
    out = ''
    for s in sents:
        out = (out + ' ' + s).strip() if out else s
        if len(out) >= 40:
            break
    out = out.rstrip('.')
    if len(out) > limit:
        cut = out[:limit - 1].rsplit(' ', 1)[0]
        out = cut.rstrip(',;:') + '…'
    return out


def who(item):
    w = item['waiting'].lower()
    return [n for n in [CFG['owner']] + CFG['partners'] if re.search(r'\b%s\b' % re.escape(n.lower()), w)]


def is_send_draft(item):
    """One email draft waiting on the owner's "send" (not a batch of drafts)."""
    return (bool(re.search(r'\bdraft\b', item['title'][:90], re.I))
            and bool(re.search(r'"send"|\bsends\b', item['waiting'])) and who(item) == [CFG['owner']])


def is_register(item):
    """A built job waiting on the owner to register it."""
    return CFG['owner'] in who(item) and bool(re.search(r'\bregist', item['waiting'], re.I))


def group_name(item, limit=45):
    t = clean(item['title'])
    t = re.split(r'[:.;]\s|\s\(', t)[0]
    t = re.sub(r'\s+(?:thank-you|confirmation|follow-up|reply)?\s*draft\b.*$', '', t, flags=re.I).strip()
    if len(t) > limit:
        t = t[:limit].rsplit(' ', 1)[0]
    return t


def theme_of(item):
    s = (item['title'] + ' ' + item['waiting']).lower()
    for name, rx in THEMES:
        if re.search(rx, s):
            return name
    return 'Other'


def build(today, title_limit):
    with open(LEDGER, encoding='utf-8') as f:
        items = parse_ledger(f.read())
    holds, hot, other, drafts, regs = [], [], [], [], []
    for it in items:
        date = upcoming(it, today)
        it['date'] = date
        soon = date is not None and (date - today).days <= HOT_DAYS
        raw_head = it['title'] + ' ' + it['waiting']
        if HOLD_RE.search(it['title'][:100]):
            holds.append(it)
        elif is_send_draft(it):
            drafts.append(it)
        elif is_register(it):
            regs.append(it)
        elif who(it) or soon or URGENT_RE.search(raw_head):
            hot.append(it)
        else:
            other.append(it)

    L = ['# Hot context (generated)', '',
         'Generated by `scripts/make_hot.py` from Ledger.md. Do not edit by hand: change Ledger.md, then rerun '
         '`python scripts/make_hot.py`. This is a summary. The full list is in Ledger.md: before saying nothing is '
         'pending, or answering about a specific open loop, read or grep Ledger.md.', '',
         'Today: %s (%s). Open items in Ledger.md: %d.' % (today.isoformat(), today.strftime('%a'), len(items)), '']

    L.append('## Standing holds')
    for it in holds:
        line = clean(it['title'], keep_parens=True)
        if len(line) > LINE_MAX - 2:
            line = line[:LINE_MAX - 3].rsplit(' ', 1)[0].rstrip(',;:') + '…'
        L.append('- ' + line)
    if not holds:
        L.append('- none')
    L.append('')

    people = ' or '.join('%s (%s)' % (n, n[0]) for n in [CFG['owner']] + CFG['partners'])
    L.append('## Waiting on %s, due within %d days, or urgent' % (people, HOT_DAYS))
    if drafts:
        L.append('- Drafts waiting on %s\'s "send": ' % CFG['owner'] + ', '.join(group_name(d) for d in drafts))
    if regs:
        L.append('- Built, waiting on %s to register: ' % CFG['owner'] + ', '.join(group_name(d) for d in regs))
    hot.sort(key=lambda it: (it['date'] or dt.date.max, it['since']))
    for it in hot:
        w = who(it)
        tag = '+'.join(n[0] for n in w) if w else (clean(it['waiting'])[:30] or CFG['assistant'])
        extra = tag
        if it['date']:
            extra += '; next %d/%d' % (it['date'].month, it['date'].day)
        if URGENT_RE.search(it['title']) and not HOLD_RE.search(it['title']):
            extra = 'URGENT; ' + extra
        room = LINE_MAX - len(extra) - 5
        L.append('- %s (%s)' % (short_title(it, min(title_limit, room)), extra))
    L.append('')

    L.append('## Other open items (counted, see Ledger.md)')
    by = {}
    for it in other:
        by.setdefault(theme_of(it), []).append(it)
    L.append('- ' + ', '.join('%s %d' % (k, len(v)) for k, v in sorted(by.items(), key=lambda kv: -len(kv[1]))) if by else '- none')
    newest = sorted(other, key=lambda it: it['since'], reverse=True)[:5]
    for it in newest:
        L.append('- %s (%s)' % (short_title(it, 70), clean(it['waiting'])[:30] or '?'))
    L.append('')

    shown = len(holds) + len(drafts) + len(regs) + len(hot)
    L.append('Accounting: %d shown above (%d holds, %d drafts, %d to register, %d waiting or due) + %d counted only '
             '= %d open. Omitted from this file: %d items, all in Ledger.md.'
             % (shown, len(holds), len(drafts), len(regs), len(hot), len(other), shown + len(other),
                len(other) - len(newest)))
    ok = shown + len(other) == len(items)
    return '\n'.join(L) + '\n', ok, items, holds, drafts + regs, hot, other


def load_ledger_module():
    """scripts/ledger.py, loaded by path so it works under python -I too."""
    import importlib.util
    spec = importlib.util.spec_from_file_location('kit_ledger', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ledger.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--stdout', action='store_true')
    ap.add_argument('--date')
    a = ap.parse_args(argv)
    today = dt.date.fromisoformat(a.date) if a.date else today_local()
    # Compaction first: apply pending events from logs/ledger-events.jsonl to Ledger.md under the
    # ledger lock, then build hot.md from the result while still holding it.
    lg, held = None, contextlib.nullcontext()
    try:
        lg = load_ledger_module()
        held = lg.lock(60)
        held.__enter__()
    except Exception as ex:
        print('ledger compaction skipped: %s' % ex)
        lg, held = None, contextlib.nullcontext()
    try:
        warn = ''
        if lg:
            try:
                lg.compact_locked()
                st = lg.load_state()
                n_c, n_m = len(st.get('conflicts', [])), len(st.get('missing_adds', []))
                if n_c or n_m:
                    warn = ('Ledger events needing a look: %d not applied, %d recent adds missing from Ledger.md. '
                            'Run `python scripts/ledger.py status`.' % (n_c, n_m))
            except Exception as ex:
                print('ledger compaction failed: %s' % ex)
        text, ok = None, False
        for limit in (110, 95, 80, 70, 60, 50):              # shorten titles until the file fits the target
            text, ok, *_ = build(today, limit)
            if len(text) <= TARGET_CHARS:
                break
        if warn:
            text = text.replace('\n\n## Standing holds', '\n\n' + warn + '\n\n## Standing holds', 1)
        if not ok:
            print('accounting check failed: items shown + counted != open items; nothing written')
            return 1
        if a.stdout:
            sys.stdout.write(text)
        else:
            os.makedirs(os.path.dirname(OUT), exist_ok=True)
            data = text.encode('utf-8')
            if lg:
                lg.write_atomic(OUT, data)
            else:
                with open(OUT, 'wb') as f:
                    f.write(data)
            print('wrote %s: %d characters, %d lines (Ledger.md %d characters)'
                  % (os.path.relpath(OUT, VAULT), len(text), text.count('\n'), os.path.getsize(LEDGER)))
        return 0
    finally:
        held.__exit__(None, None, None)


if __name__ == '__main__':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
    sys.exit(main())
