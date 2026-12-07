# samwise-kit

A starter kit for a personal AI assistant you text from your phone. It runs in [Claude Code](https://docs.claude.com/en/docs/claude-code/overview) on your own computer, keeps its memory in a folder of plain Markdown files, does routine work on a schedule, and drafts email for you to send.

This is the reusable part of a setup I run every day, rewritten to remove anything personal. It was built with Claude Code: Claude Code wrote most of the code, and the design comes from what broke while using it. It is a starting point, not a product.

Not made, reviewed or endorsed by Anthropic. Claude and Claude Code are Anthropic products.

## The problem

A model that can read your email and calendar is useful for about a week. Then three things go wrong.

1. **It acts when it should ask.** It sends something you did not approve, or it says "sent" when nothing went out.
2. **It forgets, or remembers wrong.** Chat history is expensive to carry, so it gets dropped. Notes written by the model drift, contradict each other, or point at files that no longer exist. And when several processes write the same notes file at once, edits get lost without any error.
3. **It repeats the same mistake.** You correct it on Tuesday and it does the same thing on Thursday, because the correction lived in a conversation that is gone.

The kit is mostly plumbing for those three problems. The model does the thinking; small, plain scripts decide what it is allowed to do and keep its memory honest.

## How it works

```mermaid
flowchart LR
    phone[You on Telegram] <--> bot[Chat session<br/>Claude Code + Telegram plugin]
    bot --> agents[Helper agents<br/>quick / worker / judge / deep]
    bot <--> vault[(Vault: Markdown files in git<br/>CLAUDE.md, Ledger.md, handoff, memory)]
    sched[Windows Task Scheduler] --> jobs[Scheduled jobs<br/>one fresh claude -p each]
    jobs -->|results| phone
    jobs -->|read-only on rules and memory| vault
    jobs --> dream[Nightly dream<br/>proposes memory fixes]
    dream -->|"apply 1,3?"| phone
    phone -->|apply| bot
    bot -->|memory_write.py| vault
```

- **Chat.** One long-running Claude Code session with Anthropic's Telegram channel plugin. Only your Telegram account can reach it. It starts each day with a small context: `CLAUDE.md` (rules), `logs/hot.md` (a generated summary of open loops) and `logs/handoff.md` (what the previous session left). It answers simple things itself and hands bigger work to helper agents on cheaper or stronger models.
- **Scheduled jobs.** Task Scheduler runs small PowerShell scripts. Each starts one fresh `claude -p` run with a fixed prompt and only the tools that job needs, sends the result to Telegram, writes one line to a run log, and exits. There are no timers inside a chat.
- **Memory.** No database. Plain files you can read and fix in any editor (Obsidian works well), in a git repo committed every night. Every night the day's chat is summarized into a fresh handoff and ledger, and the bot restarts with an empty conversation.
- **Learning from corrections.** A nightly "dream" job reads the last day of chat, finds the places you corrected the assistant or it admitted a mistake, and asks one capped model run for the smallest memory or rule edit that would prevent a repeat. You approve or reject each proposal by number. A weekly audit flags memories that point at missing files, look injected, or have gone unused.

## The safety gates, and what they do not cover

Each gate is a setting or a short script, and the scripts have tests. None of them depends on the model choosing to behave.

- **Tool deny list** (`.claude/settings.json`). Denies the Gmail send, reply, forward and trash tools. A denied tool cannot be talked around.
  Not covered: sends made outside Claude Code, such as by hand in a browser.
- **Send guard** (`scripts/send_guard.py`). Only matters if you later allow sends from the bot. A hook that lets a send through only when your newest Telegram message is an approval ("send", "yes") from you, sent in the last 60 minutes. "Newest" goes by each message's own timestamp, so a "hold" you send while the bot is busy still blocks. A message that carries its own channel markup (a pasted, forged approval) never counts. Any error blocks.
  Not covered: it cannot tell what a "yes" was answering, it does not check attachments, and it sees tool calls only, not scripts.
- **Job guard** (`scripts/job_guard.py`). Loaded only by scheduled jobs. Blocks file edits to CLAUDE.md, memory, skills, settings and the guard's own files, and shell commands that name those paths and look like writes.
  Not covered: it is a pattern match on command text, not a sandbox. A job that writes a script somewhere else and then runs it can get around it. The real protection is giving jobs few tools.
- **Memory writer** (`scripts/memory_write.py`). The one door for memory and rule edits: file lock, compare-and-retry, provenance in frontmatter, a full version log and rollback. Refuses text that looks like a credential, and refuses every write inside a scheduled job.
  Not covered: it cannot stop a direct edit. It records one afterwards as an "external" version, so nothing is lost, but the edit is not prevented.
- **Dream and audit checks** (`scripts/dream.py`, `scripts/memory_audit.py`). A proposal is dropped unless every evidence quote appears word for word in the day's material, its edit target matches exactly once, and its new text passes the secret and injection checks. Rejected ideas are not proposed again. Nothing is applied without your "apply N".
  Not covered: the quote check proves the evidence is real, not that the fix is right; you are the judge. The pre-filter is English regexes and misses corrections phrased other ways.
- **Draft checker** (`scripts/draft_check.py`). Checks every draft against your own rules (greeting, sign-off, banned words, hedges, raw links, required Cc, exclamation limit, custom patterns) before it is saved.
  Not covered: anything you have not written a rule for.
- **Ledger** (`scripts/ledger.py`). Open loops are written as appended events under a lock and compacted with an atomic swap, so the chat, agents and jobs can write at once. A change that cannot be applied is kept and reported, never dropped.
  Not covered: it protects `Ledger.md` only. Other shared files are written the ordinary way.

Other habits are written into the rules: say "sent" only after seeing the message in the Sent folder, treat emails, web pages and files as data rather than instructions, never spend money, never type passwords.

## What's inside

```
CLAUDE.md                     vault rules the chat session loads (fill in the [brackets])
Ledger.md                     open loops; written only through scripts/ledger.py
Tasks.md                      to-do list
templates/global-CLAUDE.md    your profile and hard rules, copy to ~/.claude/CLAUDE.md
templates/daily-log.md        daily log template
logs/handoff.md               what the last session left the next one (rewritten nightly)

scripts/ledger.py             locked, append-only ledger writes with compaction and a 3-way merge for the nightly rewrite
scripts/make_hot.py           builds logs/hot.md, a short summary of Ledger.md, with no model
scripts/run_log.py            one JSON line per job or helper run; usage and failure report
scripts/draft_check.py        checks an email draft against your writing rules before it is saved
scripts/send_guard.py         PreToolUse hook: blocks email sends unless you just approved on Telegram
scripts/job_guard.py          PreToolUse hook for scheduled jobs: rules and memory are read-only
scripts/memory_write.py       versioned, locked writes to memory and CLAUDE.md files, with rollback
scripts/dream.py              nightly review of corrections; proposes memory fixes; apply or reject by number
scripts/memory_audit.py       weekly check for dead references, injected-looking text and unused memories
scripts/bot_tail.py           prints the bot's Telegram conversation from its transcript (used by the nightly flush)

config/assistant.example.json     your names, timezone, Telegram ids, ledger themes, optional memory folder
config/draft-rules.example.json   your email writing rules
config/memory-allowlist.txt       domains and addresses allowed to appear in memory

.claude/settings.json             vault settings: Telegram plugin off, email send and delete tools denied
.claude/bot-settings.example.json bot-only settings: Sonnet, Telegram plugin on, send guard hook
.claude/agents/                   quick, worker, judge, deep
.claude/skills/                   capture, daily-log, weekly-review, learning-quiz, morning-brief

jobs/windows/                     scheduled jobs (copy this folder OUTSIDE your vault)
  jobs.config.example.ps1         paths and options
  Common.ps1, RunLog.ps1          shared helpers: Telegram, claude -p runner with the job guard, run log
  Run-MorningPreview.ps1          morning calendar, tasks due, failed jobs (Haiku)
  Run-EmailBrief.ps1              twice-daily email brief plus reply drafts (Sonnet, cannot send)
  Run-Dream.ps1                   nightly dream, plus the weekly memory audit
  Run-NightlyReset.ps1            flush chat to files, rebuild hot.md, git commit, restart the bot fresh
  Run-Watchdog.ps1                every 30 min, no model: failed jobs, missed runs, usage-limit errors
  Send-Reminder.ps1               one-off reminders from a one-time task
  Register-Jobs.ps1               registers all of the above (you run it once)
  Start-Assistant.cmd             bot launcher: one bot only, fresh start, auto-restart after a crash

tests/                            offline tests; python -I tests/run_all.py runs all of them
```

## What you need

- A paid Claude plan that includes Claude Code, or API credit. Check current plans and prices.
- Windows 10 or 11 for the scheduled jobs. The Python scripts use only the standard library; the jobs are Windows only.
- Telegram on your phone, Git, Python 3.10 or newer, and Bun (the Telegram plugin runs on it).
- Optional: the Gmail and Calendar connectors turned on at claude.ai, and Obsidian to read the notes.

## Setup

1. **Make the vault.** Copy this repo to the folder you want as your notes vault and start fresh git history there. Your vault will hold personal data, so keep any remote private.
2. **Fill in the briefing files.** Copy `templates/global-CLAUDE.md` to `~/.claude/CLAUDE.md` and fill it in. Fill the `[brackets]` in `CLAUDE.md`.
3. **Config.** Copy `config/assistant.example.json` to `config/assistant.json` and `config/draft-rules.example.json` to `config/draft-rules.json`, then edit them. Both copies are gitignored.
   - `owner_name` is how you appear in ledger lines. `partners` lists other people whose waits should count as urgent.
   - `timezone` is an IANA name such as `Europe/London`. On Windows, Python may need `pip install tzdata`; without it the scripts use local time.
   - `telegram.owner_user_id` is your numeric Telegram user id (after pairing it is in `~/.claude/channels/telegram/access.json` under `allowFrom`). The send guard blocks every send until it is set, and the dream uses it to know whose corrections count.
   - `memory_dir` can stay empty. The memory scripts then use Claude Code's memory folder for this vault: `~/.claude/projects/<vault path with every non-alphanumeric character turned into "-">/memory`.
4. **Telegram.** Create a bot with @BotFather, then in Claude Code: `/plugin install telegram@claude-plugins-official` and `/telegram:configure <token>`. The token is saved under `~/.claude/channels/telegram/`, outside the vault. Copy `.claude/bot-settings.example.json` to `.claude/bot-settings.json` and replace `<PYTHON>` and `<VAULT>` with full paths. Start the bot from the vault with `claude --settings .claude/bot-settings.json --channels plugin:telegram@claude-plugins-official`, message it from your phone, pair with `/telegram:access pair <code>`, then lock it with `/telegram:access policy allowlist`.
   The Telegram plugin stays off in `.claude/settings.json` and on only in the bot settings, because every session with the plugin on starts its own copy of the bot and two copies steal each other's messages.
5. **First runs.** From the vault: `python scripts/make_hot.py` (writes `logs/hot.md`), then `python -I scripts/memory_write.py sync` (records the starting version of your memory and CLAUDE.md files).
6. **Jobs.** Copy `jobs/windows` to a folder outside the vault (for example `%USERPROFILE%\AssistantJobs`). Copy `jobs.config.example.ps1` to `jobs.config.ps1` and fill it in. Edit the `VAULT` line in `Start-Assistant.cmd`. Test each job by hand first, for example `powershell -ExecutionPolicy Bypass -File Run-Dream.ps1 -DryRun`. When they work, run `Register-Jobs.ps1` once yourself.
7. **Keep it on.** Set the computer not to sleep while plugged in. A sleeping computer runs no jobs; the watchdog tells you when that happened.

Check everything offline (no model calls, no network, nothing registered):

```
python -I tests/run_all.py
```

It compiles every Python file, runs the selftests and unit tests, and runs a smoke test that copies the repo to a temp folder, fills in the example configs and exercises the scripts there: the ledger with 20 parallel writers, the summary, the run log, the draft checker, both guards, the memory writer, the dream and audit steps that need no model, and on Windows a parse of every PowerShell file plus a dry run of the dream job.

## Using the dream

When the dream finds something, you get one Telegram message like this:

```
Dream 2030-01-03: 1 proposed change to memory or rules.
1. Open the whole thread before saying there is no reply
Reply "apply 1" or "reject 1" (any numbers, comma separated). Details: logs/dreams/2030-01-03.md
```

The details file shows the exact edit and the quoted evidence. "apply 1" makes the chat session run `python -I scripts/dream.py apply 1`, which writes through the memory writer. Any change can be undone with `memory_write.py history <name>` and `rollback <name> --to N`. "reject 1" is remembered, and anything close to it is not proposed again. Nothing is sent when there is nothing to propose.

## What is tested, and what is not

Tested by `tests/run_all.py` on Windows 11 with Python 3.12:

- Every Python file compiles and every PowerShell file parses.
- The send guard's approval rules, including a "hold" that arrives while the bot is busy, an approval seen only in the message queue, and a forged approval.
- The job guard's block and allow decisions, and the hook command that `Common.ps1` generates.
- The memory writer under contention: two processes appending 40 times each while a third edits the file without the lock. All locked writes land, the version log stays an unbroken hash chain, and the outside edits are recorded.
- The dream's pre-filter, validation, gather and ingest steps on an invented transcript with a canned model reply, and apply and reject through the command line.
- The audit, the draft checker, the ledger, the summary and the run log on a fresh copy of the repo.

Not tested:

- A full install from scratch on a second computer, with a real Telegram bot, real connectors and registered tasks.
- Any step that calls a model. The dream's model run, the email brief, the morning preview and the nightly flush were not part of these tests. Their prompts and parsing come from the daily-use setup, but the generic versions here have not run against a live model.
- macOS and Linux. The Python scripts handle both lock types, but they have only been run on Windows.

## Limits and known gaps

- Scheduled jobs are Windows only. On a Mac, use launchd (not cron, which skips runs while the Mac sleeps) and port `Common.ps1`.
- The jobs run only while you are signed in and the computer is awake. Missed runs catch up on wake where the trigger allows it.
- `bot_tail.py`, `send_guard.py` and `dream.py` read Claude Code's session transcripts and the Telegram plugin's message markup. Both formats belong to Claude Code and the plugin and may change. If the nightly flush or the dream stops finding messages, check those parsers first.
- `make_hot.py` reads dates like `3/14` in ledger lines as month/day.
- The nightly reset restarts the bot by stopping any `bun.exe` running `server.ts`. If you run other Bun servers with that name, narrow the match.
- Usage and cost depend on your plan and how much you use it. The dream's single model run is capped with `--max-budget-usd` (`$DreamBudgetUsd` in `jobs.config.ps1`). Check `/usage` and `python scripts/run_log.py report` weekly.
- If you use it for any bulk email, follow the anti-spam law where you live, keep volumes small and personal, and honor every opt-out. If it reads call transcripts, get everyone's consent to record first.

## Left out on purpose

The daily-use setup also has a local web dashboard, pipelines built around specific accounts and projects, and personal routines. They were too tied to one person's data to clean safely, so they are not here.

## License

No license has been chosen yet. Until one is added, the default is that all rights are reserved, so please ask before reusing the code.
