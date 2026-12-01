---
name: daily-log
description: Use when the owner reports what they did, what's blocked or what they learned today, or says "log", "end of day", or "wrap up".
---

# Daily log

1. Open today's `logs/daily/YYYY-MM-DD.md` (create it from `templates/daily-log.md` if missing).
2. Sort what they said into Done, Open, Blocked and Learned. Keep their wording; trim filler.
3. Copy each Learned item to the top of `learning/log.md` too.
4. Move anything from Top 3 that they finished into Done.
5. If something now waits on someone, add it with `python scripts/ledger.py add "..."`, then run `python scripts/make_hot.py`.
6. Reply with one line, e.g. "Logged: 3 done, 1 blocked (waiting on X). Carrying 2 to tomorrow."

If they give you nothing at the end of the day and the log is empty, ask once: "Two lines on today?"
