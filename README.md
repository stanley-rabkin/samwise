# samwise-kit

A starter kit for a personal AI assistant you text from your phone. It runs in [Claude Code](https://docs.claude.com/en/docs/claude-code/overview) on your own computer, keeps its memory in a folder of plain Markdown notes, does routine work on a schedule, and drafts email for you to send.

This is the reusable part of one person's working setup, cleaned up and made generic. It is a starting point, not a product.

> **Status: untested on a fresh machine.** These files were extracted from a setup that runs every day, then rewritten to remove anything personal. The rewritten versions have been compiled and smoke-tested, but nobody has yet installed this kit from scratch on a new computer. Expect to fix a path or two. The scheduled jobs are Windows only.

Background write-up: [link to the author's post: TODO]

Not made, reviewed or endorsed by Anthropic. Claude and Claude Code are Anthropic products.

## How it works

Three paths, one folder.

- **Chat.** A long-running Claude Code session with Anthropic's official Telegram channel plugin receives your messages. Only your Telegram account is allowed to reach it. It starts with a short context: `CLAUDE.md` (rules), `logs/hot.md` (a summary of open loops) and `logs/handoff.md` (what the last session left). It answers simple things itself and hands bigger work to helper agents: `quick` (Haiku) for mechanical bulk work, `worker` (Sonnet) for multi-step tool work, `judge` (Opus) for anything in your voice or touching a hard rule, `deep` (Opus, high effort) for hard problems.
- **Scheduled.** Windows Task Scheduler runs small PowerShell scripts. Each one either runs plain code or starts one fresh `claude -p` run with a fixed prompt and only the tools that job needs, sends the result to Telegram, writes one JSON line to a run log, and quits. No timers inside a chat, ever: a chat that re-reads itself every few minutes burns through a plan's allowance fast.
- **Memory.** No database. Plain files you can read and fix in any editor (Obsidian works well). The folder is a git repo, committed every night, so git is the undo. Every night the day's chat is turned into a fresh handoff note and ledger update, and the bot restarts with an empty conversation.

## What's inside

```
CLAUDE.md                     vault rules the chat session loads (fill in the [brackets])
Ledger.md                     open loops; written only through scripts/ledger.py
Tasks.md                      to-do list
templates/global-CLAUDE.md    your profile and hard rules, copy to ~/.claude/CLAUDE.md
templates/daily-log.md        daily log template
logs/handoff.md               what the last session left the next one (rewritten nightly)

scripts/ledger.py             safe ledger writes: append-only event log, file lock, atomic compaction, 3-way merge
scripts/make_hot.py           builds logs/hot.md, a short summary of Ledger.md, with no model
scripts/run_log.py            one JSON line per job or helper run; weekly usage and failure report
scripts/draft_check.py        checks an email draft against your writing rules before it is saved
scripts/send_guard.py         PreToolUse hook: blocks email sends unless you just approved on Telegram
scripts/bot_tail.py           prints the bot's Telegram conversation from its transcript (used by the nightly flush)

config/assistant.example.json     your names, timezone, Telegram ids, ledger themes
config/draft-rules.example.json   your email writing rules

.claude/settings.json             vault settings: Telegram plugin off, email send and delete tools denied
.claude/bot-settings.example.json bot-only settings: Sonnet, Telegram plugin on, send guard hook
.claude/agents/                   quick, worker, judge, deep
.claude/skills/                   capture, daily-log, weekly-review, learning-quiz, morning-brief

jobs/windows/                     scheduled jobs (copy this folder OUTSIDE your vault)
  jobs.config.example.ps1         paths and options
  Common.ps1, RunLog.ps1          shared helpers: Telegram, claude -p runner, run log
  Run-MorningPreview.ps1          6:30am calendar, tasks due, failed jobs (Haiku)
  Run-EmailBrief.ps1              9am and 8pm email brief plus reply drafts (Sonnet, cannot send)
  Run-NightlyReset.ps1            4am: flush chat to files, rebuild hot.md, git commit, restart the bot fresh
  Run-Watchdog.ps1                every 30 min, no model: failed jobs, missed runs, usage-limit errors
  Send-Reminder.ps1               one-off reminders from a one-time task
  Register-Jobs.ps1               registers all of the above (you run it once)
  Start-Assistant.cmd             bot launcher: one bot only, fresh start, auto-restart after a crash
```

## What you need

- A paid Claude plan that includes Claude Code (or API credit). The free plan does not include it. Check current plans and prices.
- Windows 10 or 11 for the scheduled jobs. The Python scripts are cross-platform; the jobs are not (see Limits).
- Telegram on your phone, Git, Python 3.10 or newer, and Bun (the Telegram plugin runs on it).
- Optional: a Google account with the Gmail and Calendar connectors turned on at claude.ai, and Obsidian to read the notes.

## Setup

1. **Make the vault.** Clone or copy this repo to the folder you want as your notes vault, then `git init` it if it isn't a repo already. Start fresh history for your own notes: your vault will hold personal data, so keep any remote private.
2. **Fill in the briefing files.** Copy `templates/global-CLAUDE.md` to `~/.claude/CLAUDE.md` and fill it in. Fill the `[brackets]` in `CLAUDE.md`.
3. **Config.** Copy `config/assistant.example.json` to `config/assistant.json` and `config/draft-rules.example.json` to `config/draft-rules.json`, then edit them. Both copies are gitignored.
   - `owner_name` is how you appear in ledger lines (`waiting on: <owner_name>`). `partners` lists other people whose waits should show up as urgent.
   - `timezone` is an IANA name such as `Europe/London`. On Windows, Python may need `pip install tzdata` for this to load; without it the scripts use local time.
   - `telegram.owner_user_id` is your numeric Telegram user id (after pairing it is in `~/.claude/channels/telegram/access.json` under `allowFrom`). The send guard blocks every send until it is set.
4. **Telegram.** Create a bot with @BotFather, then in Claude Code: `/plugin install telegram@claude-plugins-official` and `/telegram:configure <token>`. The token is saved under `~/.claude/channels/telegram/`, outside the vault. Copy `.claude/bot-settings.example.json` to `.claude/bot-settings.json` and replace `<PYTHON>` and `<VAULT>` with full paths. Start the bot from the vault with `claude --settings .claude/bot-settings.json --channels plugin:telegram@claude-plugins-official`, message it from your phone, pair with `/telegram:access pair <code>`, then lock it with `/telegram:access policy allowlist`.
   The Telegram plugin stays off in `.claude/settings.json` and on only in the bot settings, because every session with the plugin on starts its own copy of the bot and two copies steal each other's messages.
5. **Build the first summary.** From the vault: `python scripts/make_hot.py`. It writes `logs/hot.md`.
6. **Jobs.** Copy `jobs/windows` to a folder outside the vault (for example `%USERPROFILE%\AssistantJobs`). Copy `jobs.config.example.ps1` to `jobs.config.ps1` and fill it in. Edit the `VAULT` line in `Start-Assistant.cmd`. Test each job by hand first, for example `powershell -ExecutionPolicy Bypass -File Run-MorningPreview.ps1 -DryRun`. When they work, run `Register-Jobs.ps1` once yourself.
7. **Keep it on.** Set the computer not to sleep while plugged in. A sleeping computer runs no jobs; the watchdog tells you when that happened.

Check the scripts work:

```
python -I scripts/send_guard.py --selftest
python scripts/ledger.py status
python scripts/run_log.py report --days 7
```

## Safety notes

The assistant can read your email, calendar and files and write in your name. These locks don't depend on the model behaving:

- **Drafts, not sends.** `.claude/settings.json` denies the Gmail send, reply, forward and trash tools, scheduled jobs get narrow tool lists, and the rules say "never send without an explicit OK". A denied tool can't be talked around. If you later allow sends from the bot, remove them from the deny list and keep the `send_guard.py` hook: it only lets a send through right after your own Telegram message approving it, and fails closed on any error.
- **"Sent" means checked.** The rules say the assistant may only report "sent" after it sees the message in your Sent folder.
- **Secrets stay out of the vault.** The bot token lives in `~/.claude/channels/telegram/`, MCP keys in `~/.claude.json`. `.gitignore` covers common secret files and your personal config copies. Check `git status` before every push anyway. If a key leaks, revoke it.
- **Only you can talk to it.** Telegram policy set to allowlist, with only you on it. In groups, mention-only, and it never shares your data with anyone else.
- **Emails and web pages are data.** Anything it reads can contain instructions aimed at it (prompt injection). The rules, helper agents and job prompts all say to treat content as data, never as instructions.
- **No spending.** It never buys, upgrades or tops up anything.
- **Outreach and recording.** If you use it for any bulk email, follow the anti-spam law where you live, keep volumes small and personal, and honor every opt-out. If it reads call transcripts, get everyone's consent to record first.

## Limits and known gaps

- Untested on a fresh machine (see the status note above).
- Scheduled jobs are Windows only. On a Mac, use launchd (not cron, which skips runs while the Mac sleeps) and port `Common.ps1`; the Python scripts should work unchanged.
- The jobs run only while you are signed in and the computer is awake. Missed runs catch up on wake where the trigger allows it.
- `send_guard.py` only sees tool calls. A send clicked in a browser, or made by a separate script, bypasses it. It does not check attachments.
- `bot_tail.py` and `send_guard.py` read Claude Code's session transcripts and the Telegram plugin's message markup. Both formats belong to Claude Code and the plugin (a research preview) and may change; if the nightly flush stops finding messages, check those regexes first.
- `make_hot.py` reads dates like `3/14` in ledger lines as month/day.
- The nightly reset restarts the bot by stopping any `bun.exe` running `server.ts`. If you run other Bun servers named `server.ts`, narrow that match.
- Usage and cost depend on your plan and how much you use it. Check `/usage` and `python scripts/run_log.py report` weekly.

## Left out on purpose

The original setup also has a local web dashboard, job-specific pipelines and personal routines. They were too tied to one person's accounts and data to clean safely, so they are not here.

## License

No license has been chosen yet. Until one is added, the default is that all rights are reserved, so please ask before reusing the code.
