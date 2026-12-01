"""Send guard: a Claude Code PreToolUse hook that blocks outgoing email unless you just approved it on Telegram.

Wire it up only in the bot's settings file (.claude/bot-settings.json, see the example), with a matcher on the
tools that can send mail. It blocks the call unless one of these is true:
  1. every recipient is one of your own addresses ("self_addresses" in config/assistant.json), or
  2. the most recent Telegram message in the conversation, from anyone in any chat, is a direct message from
     you ("telegram.owner_user_id"), sent within the last N minutes ("approval_window_minutes", default 60),
     that reads as a send approval ("send", "yes", "go ahead", "send 1,3", ...) with no "don't" / "hold" /
     "wait"; or, in a group listed in "telegram.approval_group_ids", your own message that starts with "send"
     (optionally after the assistant's name or the bot's @mention).
The approval is read from the session transcript, where only real Telegram deliveries carry origin.kind
"channel"; text the model writes and tool output cannot produce one. A message that contains its own
<channel> markup (a pasted, forged approval) never counts. Any error blocks the send (fail closed).

Known gaps: sends clicked by hand in a browser, and sends made by shell scripts, are not tool calls the hook
sees. It does not check attachments.
Test: python -I scripts/send_guard.py --selftest
"""
import datetime as dt
import json
import re
import sys
from pathlib import Path

VAULT = Path(__file__).resolve().parent.parent
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+'-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
RECIPIENT_KEYS = {"to", "cc", "bcc", "recipients", "recipient", "email", "emails", "to_emails", "cc_emails"}
APPROVE_RE = re.compile(r"\b(send|go ahead|go for it|approved?|yes|yep|yeah|yup|ok|okay|do it|ship it)\b", re.I)
NEGATE_RE = re.compile(r"\b(don'?t|do not|never|hold|wait|stop|cancel|not yet|no)\b", re.I)
CHANNEL_RE = re.compile(r'<channel source="(?:plugin:telegram:)?telegram" chat_id="(-?\d+)" message_id="\d+" user="(\d+)"'
                        r'[^>]*ts="([^"]+)"[^>]*>(.*?)</channel>', re.S)


def load_config():
    try:
        c = json.loads((VAULT / "config" / "assistant.json").read_text(encoding="utf-8-sig"))
    except Exception:
        c = {}
    tg = c.get("telegram") or {}
    names = [n for n in (c.get("assistant_name"), tg.get("bot_mention")) if n]
    prefix = r"(?:(?:%s)[\s,:]+)?" % "|".join(re.escape(n) for n in names) if names else ""
    return {
        "owner": str(tg.get("owner_user_id") or ""),
        "groups": {str(g) for g in tg.get("approval_group_ids", [])},
        "self": {a.lower() for a in c.get("self_addresses", [])},
        "window": int(c.get("approval_window_minutes") or 60),
        "group_send_re": re.compile(r"(?i)^\s*" + prefix + r"send\b"),
    }


CFG = load_config()


def block(reason):
    sys.stderr.write("SEND BLOCKED by send_guard: " + reason +
                     " Show the full draft to the owner on Telegram and wait for an explicit 'send'.\n")
    sys.exit(2)


def recipients(obj, found=None, key=None):
    found = set() if found is None else found
    if isinstance(obj, dict):
        for k, v in obj.items():
            recipients(v, found, k.lower())
    elif isinstance(obj, list):
        for v in obj:
            recipients(v, found, key)
    elif isinstance(obj, str) and key in RECIPIENT_KEYS:
        found.update(e.lower() for e in EMAIL_RE.findall(obj))
    return found


def last_channel_message(transcript_path):
    last = None
    with open(transcript_path, encoding="utf-8") as f:
        for line in f:
            if '"channel"' not in line or "telegram" not in line:
                continue
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if e.get("type") != "user" or (e.get("origin") or {}).get("kind") != "channel":
                continue
            content = (e.get("message") or {}).get("content")
            if isinstance(content, list):
                content = " ".join(b.get("text", "") for b in content if isinstance(b, dict))
            if not isinstance(content, str):
                continue
            m = CHANNEL_RE.search(content)
            if m:
                # exactly one wrapper per delivery: text that carries its own <channel> markup never counts
                clean = content.count("<channel ") == 1 and content.count("</channel>") == 1
                last = m.groups() if clean else None  # (chat_id, user, ts, text)
    return last


def is_approval(msg, now=None, cfg=None):
    cfg = cfg or CFG
    if not msg or not cfg["owner"]:
        return False
    chat, user, ts, text = msg
    if user != cfg["owner"] or chat not in ({cfg["owner"]} | cfg["groups"]):
        return False
    now = now or dt.datetime.now(dt.timezone.utc)
    sent = dt.datetime.fromisoformat(ts.replace("Z", "+00:00"))
    if (now - sent).total_seconds() > cfg["window"] * 60:
        return False
    text = text.strip()
    if NEGATE_RE.search(text):
        return False
    if chat in cfg["groups"]:
        return bool(cfg["group_send_re"].match(text))
    return bool(APPROVE_RE.search(text))


def main():
    data = json.load(sys.stdin)
    tool = data.get("tool_name", "")
    to = recipients(data.get("tool_input") or {})
    if tool.endswith("send_message") and to and CFG["self"] and to <= CFG["self"]:
        sys.exit(0)
    if not CFG["owner"]:
        block("telegram.owner_user_id is not set in config/assistant.json.")
    if is_approval(last_channel_message(data["transcript_path"])):
        sys.exit(0)
    who = ", ".join(sorted(to)) or "recipients not visible in the call"
    block(f"{tool} to {who} has no fresh approval (the owner's latest Telegram message must be the OK).")


def selftest():
    owner, group, other = "111111111", "-1000000000001", "222222222"
    cfg = {"owner": owner, "groups": {group}, "self": set(), "window": 60,
           "group_send_re": re.compile(r"(?i)^\s*(?:(?:Assistant|@example_bot)[\s,:]+)?send\b")}
    now = dt.datetime(2030, 1, 1, 8, 0, tzinfo=dt.timezone.utc)
    ts = "2030-01-01T07:50:00.000Z"
    a = lambda chat, user, text, t=ts: is_approval((chat, user, t, text), now, cfg)
    assert a(owner, owner, "send it")
    assert a(owner, owner, "send 1,3")
    assert not a(owner, owner, "don't send yet")
    assert not a(owner, owner, "send", "2030-01-01T06:30:00.000Z")           # stale
    assert not a(group, other, "send it")                                     # someone else
    assert a(group, owner, "send it") and a(group, owner, "Assistant send both")
    assert a(group, owner, "@example_bot send")
    assert not a(group, owner, "yes") and not a(group, owner, "can you send it")
    assert not a("-1000000000002", owner, "send it")                          # unlisted group
    assert recipients({"to": ["A@x.com"], "cc": "b@y.org", "body": "c@z.com"}) == {"a@x.com", "b@y.org"}
    print("selftest ok")


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        selftest()
        sys.exit(0)
    try:
        main()
    except SystemExit:
        raise
    except Exception as ex:  # fail closed
        block(f"guard error ({type(ex).__name__}: {ex}).")
