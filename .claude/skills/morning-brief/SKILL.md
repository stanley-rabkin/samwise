---
name: morning-brief
description: Use when the owner asks for a morning brief, "what's today", or "plan my day".
---

# Morning brief

1. Read `config/priorities.md` (if it exists), `logs/hot.md`, and yesterday's `logs/daily/` file (the "Open" and "Blocked" sections).
2. Check today's calendar and unread important email if those tools are connected. If not, skip them without comment.
3. Create today's `logs/daily/YYYY-MM-DD.md` from `templates/daily-log.md` if it doesn't exist.
4. Fill "Top 3" with the three things that matter most today, weighted toward the owner's priorities, anything carried over, and ledger items due today.
5. Reply in no more than 8 lines: schedule highlights, the top 3, and anything due.

The scheduled 6:30 preview (jobs/windows/Run-MorningPreview.ps1) is a separate, cheaper job. This skill is for when the owner asks in chat.
