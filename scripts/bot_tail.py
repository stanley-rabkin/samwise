"""Print the Telegram conversation from the bot session's transcript (used by the nightly reset flush).

Only the human-readable thread: incoming Telegram messages and the assistant's Telegram replies, in order, with
timestamps. Tool calls and tool output are left out, which keeps it small.

  python -I scripts/bot_tail.py --since 2030-01-01T03:00:00Z     messages after that time (UTC ISO)
  python -I scripts/bot_tail.py --last-ts                        just the UTC timestamp of the newest incoming message

The transcript is the newest .jsonl in this vault's Claude Code project folder (~/.claude/projects/<vault path
with every non-alphanumeric character turned into "-">) that contains Telegram channel messages.
Display names come from "telegram.names" in config/assistant.json ({"<telegram user id>": "Name"}).
"""
import json
import re
import sys
from pathlib import Path

VAULT = Path(__file__).resolve().parent.parent
PROJECT = Path.home() / ".claude" / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(VAULT))
CHANNEL_RE = re.compile(r'<channel source="(?:plugin:telegram:)?telegram" chat_id="(-?\d+)" message_id="\d+" user="(\d+)"'
                        r'[^>]*ts="([^"]+)"[^>]*>(.*?)</channel>', re.S)


def load_config():
    try:
        c = json.loads((VAULT / "config" / "assistant.json").read_text(encoding="utf-8-sig"))
    except Exception:
        c = {}
    names = {str(k): v for k, v in ((c.get("telegram") or {}).get("names") or {}).items()}
    return names, c.get("assistant_name") or "Assistant"


NAMES, ME = load_config()


def transcript():
    for p in sorted(PROJECT.glob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True):
        with open(p, encoding="utf-8") as f:
            if any('"kind":"channel"' in line for line in f):
                return p
    raise SystemExit("no bot transcript found in %s" % PROJECT)


def events(path):
    seen = set()
    with open(path, encoding="utf-8") as f:
        for line in f:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            msg = e.get("message") or {}
            content = msg.get("content")
            att = e.get("attachment") or {}
            text = None
            if e.get("type") == "user" and (e.get("origin") or {}).get("kind") == "channel":
                text = content if isinstance(content, str) else " ".join(
                    b.get("text", "") for b in content or [] if isinstance(b, dict))
            elif e.get("type") == "attachment" and att.get("type") == "queued_command":
                # Messages that arrive while the bot is busy are stored as queued_command attachments, not as
                # user turns. They are often corrections ("why didn't you check?"), so the flush must see them.
                text = str(att.get("prompt", ""))
            if text is not None:
                for chat, user, ts, body in CHANNEL_RE.findall(text):
                    key = (chat, ts, body[:40])
                    if key in seen:
                        continue
                    seen.add(key)
                    where = "DM" if chat == user else f"group {chat}"
                    yield ts, f"{NAMES.get(user, user)} ({where})", body.strip()
            elif e.get("type") == "assistant" and isinstance(content, list):
                for b in content:
                    if b.get("type") == "tool_use" and b.get("name") == "mcp__plugin_telegram_telegram__reply":
                        inp = b.get("input") or {}
                        chat = str(inp.get("chat_id"))
                        where = "DM" if not chat.startswith("-") else f"group {chat}"
                        yield e.get("timestamp", ""), f"{ME} -> {where}", str(inp.get("text", "")).strip()


def main():
    args = sys.argv[1:]
    evs = list(events(transcript()))
    if "--last-ts" in args:
        incoming = [ts for ts, who, _ in evs if not who.startswith(ME + " ->")]
        print(max(incoming) if incoming else "")
        return
    since = args[args.index("--since") + 1] if "--since" in args else ""
    for ts, who, text in evs:
        if ts > since:
            print(f"[{ts[:16]}Z] {who}: {text}\n")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
