"""Draft checker: checks an email draft against your writing rules BEFORE the assistant saves it as a draft.

The assistant fills a small JSON form, this script checks it, and only a clean result goes on to create_draft.
It never touches your mailbox and needs no network.

  python -I scripts/draft_check.py form.json          (or pipe the JSON on stdin)

Form fields:
  kind         "reply" | "first" | "followup" | "other"
  to           ["person@example.com"]
  cc           ["someone@example.com"]
  subject      string
  body         plain-text body, without the signature block
  html         optional htmlBody; required when the body holds a URL (a link must sit behind words)
  attachments  names of attachments you approved (normally empty)
  first_name   recipient's first name (optional; used for the greeting and subject checks)
  reply_original_has_image  true when the message being answered has an inline image or attachment
                            (some mail clients copy those into the reply draft)

Rules live in config/draft-rules.json (copy config/draft-rules.example.json and edit it). Every rule is optional.
Output: {"ok": bool, "errors": [...], "warnings": [...]}; exit code 1 when there are errors.
"""
import json
import re
import sys
from pathlib import Path

VAULT = Path(__file__).resolve().parent.parent
DEFAULTS = {
    "sign_off_name": "",                 # e.g. "Sam": the last line of the body must be this name
    "closers": ["Best,"],                # the line before the name must be one of these
    "greeting_regex": r"^(Hi|Hello|Dear) [^\n,]+,$",
    "forbid_semicolons": False,
    "forbid_dashes": False,              # em and en dashes
    "forbidden_words": [],               # whole words, case-insensitive, e.g. ["thanks"]
    "hedges": ["no pressure", "no worries if", "sorry to bother", "feel free to ignore"],
    "never_mention": [],                 # regexes for things that must never appear in writing
    "contact_block_regex": r"linkedin\.com",   # typed-by-hand contact details; the real signature adds them
    "name_in_subject_is_error": True,
    "required_cc": {},                   # e.g. {"first": ["partner@example.com"]}: kind -> addresses that must be on Cc
    "known_recipients_folder": "",       # e.g. "people": warn when a first/followup recipient has no page there
    "max_reply_words": 150,
    "max_exclamations": 0,               # e.g. 1: at most one "!" in body and subject together (0 = no limit)
    "reply_openers": [],                 # e.g. ["Perfect."]: a reply may open with one of these instead of a greeting
    "short_confirm_max_words": 25,       # a reply that opens that way should stay this short (warning)
    "error_patterns": [],                # [{"regex": "...", "message": "..."}]: anything you never want to send
    "warn_patterns": [],                 # same shape, shown as warnings, e.g. relative days like "tomorrow"
}


def load_rules():
    rules = dict(DEFAULTS)
    p = VAULT / "config" / "draft-rules.json"
    if p.exists():
        rules.update(json.loads(p.read_text(encoding="utf-8-sig")))
    return rules


def known_emails(folder):
    out = set()
    for p in (VAULT / folder).glob("*.md"):
        m = re.search(r"^email:\s*\"?([^\s\"]+@[^\s\"]+)", p.read_text(encoding="utf-8", errors="replace"), re.M)
        if m:
            out.add(m.group(1).lower())
    return out


def check(f, rules=None):
    r = rules or load_rules()
    err, warn = [], []
    body = f.get("body") or ""
    html = f.get("html") or ""
    subject = f.get("subject") or ""
    kind = f.get("kind", "other")
    to = [x.lower() for x in f.get("to", [])]
    cc = [x.lower() for x in f.get("cc", [])]
    plain = re.sub(r"https?://\S+", "", body)   # judge the prose, not URLs

    bangs = plain.count("!") + subject.count("!")
    if r["max_exclamations"] and bangs > r["max_exclamations"]:
        err.append(f'{bangs} exclamation points (your limit is {r["max_exclamations"]}).')
    for rule in r["error_patterns"]:
        if re.search(rule["regex"], plain + "\n" + subject, re.I):
            err.append(rule.get("message") or f'Matches the error pattern {rule["regex"]}.')
    if r["forbid_semicolons"] and ";" in plain:
        err.append("Semicolon in the body. Use a comma or a new sentence.")
    if r["forbid_dashes"] and ("—" in plain or "–" in plain or "—" in subject):
        err.append("Em dash or en dash found.")
    for w in r["forbidden_words"]:
        if re.search(r"\b%s\b" % re.escape(w), plain, re.I):
            err.append(f'Uses "{w}", which your rules forbid.')
    for h in r["hedges"]:
        if h.lower() in plain.lower():
            err.append(f'Hedge phrase "{h}". Be polite and direct.')
    for rx in r["never_mention"]:
        if re.search(rx, body + " " + subject, re.I):
            err.append(f"Mentions something on your never-mention list ({rx}).")

    urls = re.findall(r"https?://\S+", body)
    if urls:
        if not html or "<a " not in html.lower():
            err.append("Body has a raw URL. Put the link behind plain words (htmlBody with an <a> tag).")
        elif any(f">{u}<" in html for u in urls):
            err.append("The link text in htmlBody is the raw URL. Put it behind plain words.")
    if html and re.search(r">\s*https?://[^<]{20,}<", html):
        err.append("A long raw URL is visible in the htmlBody text.")

    lines = [l for l in body.strip().splitlines()]
    first = lines[0].strip() if lines else ""
    short_open = kind == "reply" and any(first.startswith(o) for o in r["reply_openers"])
    if r["greeting_regex"] and not short_open and not re.match(r["greeting_regex"], first):
        err.append('First line should be a greeting such as "Hi Sam," ending in a comma'
                   + (f' (or one of {r["reply_openers"]} on a reply).' if r["reply_openers"] else '.'))
    fn = (f.get("first_name") or "").strip().lower()
    if r["name_in_subject_is_error"] and fn and re.search(r"\b%s\b" % re.escape(fn), subject.lower()):
        err.append("Recipient's name is in the subject.")
    tail = [l.strip() for l in lines if l.strip()]
    name = r["sign_off_name"]
    if name and (len(tail) < 2 or tail[-1] != name or tail[-2] not in r["closers"]):
        err.append(f'Must end with one of {r["closers"]} and then "{name}" on separate lines.')
    if r["contact_block_regex"] and re.search(r["contact_block_regex"], body, re.I):
        err.append("Contact details typed by hand. Let the real email signature add them.")

    if f.get("attachments"):
        warn.append("Draft has attachments: " + ", ".join(f["attachments"]) + ". Confirm each one was approved.")
    if f.get("reply_original_has_image"):
        warn.append("The email being answered has an image or attachment. The mail client may copy it into the "
                    "draft. Check the attachment bar before sending.")

    for addr in r["required_cc"].get(kind, []):
        if addr.lower() not in cc:
            err.append(f"{addr} must be on Cc for {kind} emails.")
    if kind in ("first", "followup"):
        if not to:
            err.append("No recipient.")
        elif r["known_recipients_folder"]:
            known = known_emails(r["known_recipients_folder"])
            for t in to:
                if t not in known:
                    warn.append(f"{t} is not on any page in {r['known_recipients_folder']}/. Check where it came from.")
    if kind == "reply" and not subject.lower().startswith("re:"):
        warn.append('Reply subject usually starts with "Re:".')
    words = len(re.findall(r"\w+", plain))
    if kind == "reply" and r["max_reply_words"] and words > r["max_reply_words"]:
        warn.append(f"Reply is {words} words (your limit is {r['max_reply_words']}).")
    if short_open and r["short_confirm_max_words"]:
        closing = {c.strip().rstrip(",").lower() for c in r["closers"]} | {r["sign_off_name"].lower()}
        body_words = [w for w in re.findall(r"\w+", plain) if w.lower() not in closing]
        if len(body_words) > r["short_confirm_max_words"]:
            warn.append(f'A reply that opens with "{first.split()[0]}" is meant to be a quick confirm; this one is '
                        f'{len(body_words)} words (aim for {r["short_confirm_max_words"]} or fewer).')
    for rule in r["warn_patterns"]:
        if re.search(rule["regex"], plain + "\n" + subject, re.I):
            warn.append(rule.get("message") or f'Matches the warning pattern {rule["regex"]}.')
    return {"ok": not err, "errors": err, "warnings": warn}


if __name__ == "__main__":
    raw = Path(sys.argv[1]).read_text(encoding="utf-8-sig") if len(sys.argv) > 1 else sys.stdin.read()
    res = check(json.loads(raw))
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(res, indent=2, ensure_ascii=False))
    sys.exit(0 if res["ok"] else 1)
