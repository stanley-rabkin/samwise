# Samwise

A personal assistant you text from your phone, where the model does the thinking and small, plain scripts decide what it is allowed to touch.

It runs in Claude Code on your own Windows computer. You talk to it on Telegram. It keeps its memory in a folder of Markdown files under git, does routine work on a schedule, and writes email drafts for you to send yourself. This is the reusable part of a setup I run every day, with everything personal taken out. It is a starting point, not a product.

> Built with Claude Code. I decided what it does and what it must never do, ran it daily, and Claude Code wrote the code. Not made, reviewed or endorsed by Anthropic.

## Why it exists

A model with access to your email and calendar is useful for about a week. Then three things go wrong.

1. **It acts when it should ask.** It sends something you did not approve, or says "sent" when nothing went out.
2. **It forgets, or remembers wrong.** Chat history is expensive to carry, so it gets dropped. Notes the model writes drift and contradict each other. Two processes editing the same file lose each other's changes without an error.
3. **It repeats the same mistake.** You correct it on Tuesday and it does the same thing on Thursday, because the correction lived in a conversation that is gone.

Most of this repo is plumbing for those three problems.

## How it works

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/architecture-dark.svg">
  <img src="docs/architecture.svg" alt="System overview. You text the chat session on Telegram. The chat session (Claude Code on Sonnet) hands work to four helper agents, none of which can send email. Ledger and memory writes go through ledger.py, memory_write.py and dream.py apply into the vault: CLAUDE.md, Ledger.md, logs/hot.md, logs/handoff.md, plus Claude Code's memory folder. Windows Task Scheduler runs the dream at 3:30, the nightly reset at 4:00, the morning preview at 6:30, the email brief at 9:00 and 20:00, and a watchdog every 30 minutes with no model. Jobs cannot edit rules or memory and send their results to you on Telegram.">
</picture>

A day, start to finish:

- **3:30am.** The dream job reads the last day of chat, picks out the places I corrected the assistant or it admitted a mistake, and asks one capped model run for the smallest memory or rule fix that would prevent a repeat. If it finds something, I get a numbered list on Telegram. Nothing changes until I answer.
- **4:00am.** The nightly reset turns the day's chat into a fresh `logs/handoff.md` and an updated `Ledger.md`, rebuilds `logs/hot.md`, commits the vault, and restarts the bot with an empty conversation.
- **6:30am.** The morning preview sends today's calendar, tasks due from `Tasks.md`, and any scheduled task that failed.
- **All day.** I text the bot. It answers small things itself and hands bigger work to helper agents. Drafts go into Gmail. I send them.
- **9am and 8pm.** The email brief sorts new mail into "needs you" and FYI and drafts replies to the routine ones.
- **Every 30 minutes.** The watchdog, which uses no model, tells me if a job failed or the computer slept through something.

## The chat session

One long-running Claude Code session with the Telegram channel plugin turned on. Each morning it starts with a small context instead of yesterday's conversation:

| File | What it gives the session |
| --- | --- |
| `~/.claude/CLAUDE.md` | Your profile and hard rules (from `templates/global-CLAUDE.md`) |
| `CLAUDE.md` | Vault rules: folder map, drafts, helpers, ledger, memory, reset |
| `logs/hot.md` | A short summary of open loops, built from `Ledger.md` with no model |
| `logs/handoff.md` | What the previous session left: where things stand, decisions, what is in flight |

- **One bot only.** The plugin is off in `.claude/settings.json` and on only in `.claude/bot-settings.json`, because every session with it on starts its own copy of the bot, and two copies steal each other's messages. `Start-Assistant.cmd` checks for a running bot and asks before starting a second one.
- **Crash recovery.** If Claude Code exits, the launcher waits 15 seconds and restarts with `--continue`.
- **Who can reach it.** Only accounts on the plugin's allowlist, which you lock down when you pair your phone.

## Helper agents

The chat session runs on Sonnet and routes work by difficulty.

| Agent | Model | Used for |
| --- | --- | --- |
| `quick` | Haiku, low effort | Mechanical work with an exact spec: reformat, dedupe, extract, count |
| `worker` | Sonnet, medium | Multi-step tool work: inbox or calendar searches, batch drafts from a template |
| `judge` | Opus, medium | Anything in your voice or touching a hard rule: drafts to other people, decisions with tradeoffs |
| `deep` | Opus, high | Hard problems, and any message that starts with "deep:" |

- **No agent can send.** Each one lists the Gmail send, reply, forward and trash tools, Telegram reply and edit, calendar delete and Drive trash under `disallowedTools`.
- **Reports end with a "Verified / Not verified" list.** Each agent is told to say what it confirmed and how, so the chat session can check before it relays anything.
- **Handoffs are logged.** The rules tell the session to record each one with `scripts/run_log.py add`, so `run_log.py report` shows usage by agent and model.

## Scheduled jobs

Each job is a short PowerShell script in `jobs/windows/`. It starts one fresh `claude -p` run with a fixed prompt and only the tools that job needs (or no model at all), sends the result to Telegram, and exits. The preview, brief, dream and reset also write one line each to `logs/run-log.jsonl`, which the watchdog reads. There are no timers inside a chat.

| Job | When | Model | What it does |
| --- | --- | --- | --- |
| Morning preview | 6:30am, retried every 15 min until noon | Haiku | Calendar, tasks due, failed tasks. Sends once a day |
| Email brief | 9am and 8pm | Sonnet | Mail since the last brief, plus reply drafts. Given read tools and `create_draft` only |
| Dream | 3:30am | Sonnet, one run | Proposes memory fixes. On one weekday it also runs the memory audit (no model) |
| Nightly reset | 4am | Sonnet, for the flush | Flush chat to files, rebuild `hot.md`, git commit, restart the bot |
| Watchdog | every 30 min | none | Failed tasks, failed runs, usage-limit errors, gaps of 2+ hours. Pings silently 11pm to 7am |
| Reminder | one-time task | none | `Send-Reminder.ps1` sends a message or a file, then removes its own task |

- **Jobs load their own settings.** `Common.ps1` writes `job-settings.json` and passes it with `--settings` to every run. It adds the job guard hook and sets `ASSISTANT_JOB_RUN=1` on the `claude` process only, never in the PowerShell session that later restarts the bot.
- **Network first.** After the computer wakes, a job waits up to about five minutes for DNS before it starts Claude, because connectors load only at startup.
- **Missed runs.** The preview, brief, dream and watchdog tasks run as soon as the computer wakes if they were missed. The nightly reset does not.

## Memory

No database. Everything is a file you can open in any editor (Obsidian works well) and undo with git.

- **Long-term memory** is Claude Code's own memory folder for the vault: one Markdown file per memory plus a `MEMORY.md` index.
- **`scripts/memory_write.py` is the one door** for the assistant's memory and CLAUDE.md edits. It takes a file lock, writes only if the file has not changed since it was read (otherwise it re-reads and retries), stamps each memory file with author and source, and appends the full new content to `logs/memory-events.jsonl`. `history`, `show` and `rollback` work on any version, and a rollback is itself a version.
- **Outside edits are kept.** A change made in an editor or with the model's own Write tool is recorded as an "external" version before the next write, and on `sync`.
- **It refuses** text that looks like a credential, and every write inside a scheduled job.
- **Open loops** live in `Ledger.md`, written only through `scripts/ledger.py`. Each change is an appended event under a lock, then compacted into the file with an atomic swap. A change that cannot be applied (its match finds no line, or several) is kept and reported, never dropped. The nightly rewrite goes through a three-way merge so lines added meanwhile survive.

## Learning from corrections

The dream runs in three steps, and only the middle one uses a model.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/dream-loop-dark.svg">
  <img src="docs/dream-loop.svg" alt="The nightly learning loop. dream.py gather, with no model, reads the last day of chat, failed tool calls, failed jobs, the memory index, the rules and past rejections. One claude -p run on Sonnet with no tools, no MCP servers, no saved session and a dollar cap returns proposals. dream.py ingest, with no model, checks each one. Up to five reach you on Telegram, and nothing changes until you answer. apply goes through memory_write.py, which versions every write. reject goes to rejected.jsonl and is not proposed again. On one weekday memory_audit.py, with no model, adds proposals A1, A2 the same way.">
</picture>

| Step | Model | What happens |
| --- | --- | --- |
| `dream.py gather` | none | Pre-filters the last day: your corrections and complaints, the assistant's own admissions, failed tool calls, failed jobs. Adds the memory index, the rules, related memories and past rejections. Capped in size |
| One `claude -p` run | Sonnet | No tools, no MCP servers, no saved session, a dollar cap (`$DreamBudgetUsd`). Returns JSON proposals |
| `dream.py ingest` | none | Checks every proposal and writes `logs/dreams/<date>.md` and `.json` |

A proposal survives `ingest` only if:

- at least one of its evidence quotes appears in the day's material (case and spacing ignored). Quotes that cannot be found are thrown out.
- an edit's find text occurs exactly once in the target file.
- the new text passes the credential check and the injection check (phrasing like "ignore previous instructions", and any URL or address not in `config/memory-allowlist.txt`).
- it is not too close to something you rejected before (45% word overlap on the same target).

At most five go out, in one Telegram message:

```
Dream 2030-01-03: 1 proposed change to memory or rules.
1. Open the whole thread before saying there is no reply
Reply "apply 1" or "reject 1" (any numbers, comma separated). Details: logs/dreams/2030-01-03.md
```

"apply 1" makes the chat session run `python -I scripts/dream.py apply 1`, which writes through the memory writer. "reject 1" is remembered.

On one weekday (`$AuditDay`, Sunday by default) `scripts/memory_audit.py` runs with no model. It flags memories that point at files, scripts or flags that no longer exist, memories older than 60 days that no session has read or linked in that time, `MEMORY.md` lines with no file, and injected-looking text. Its proposals are numbered A1, A2 and applied the same way.

## Safety gates

Each gate is a setting or a short script. None of them depends on the model choosing to behave.

| Gate | What it stops | What it does not stop |
| --- | --- | --- |
| Deny list (`.claude/settings.json`) | Gmail send, reply, forward and trash in the chat session and its helpers | Sends through other tools or mail servers, and anything you do by hand |
| Send guard (`scripts/send_guard.py`) | A send from the bot without your fresh approval, if you ever lift the deny list | See below |
| Job guard (`scripts/job_guard.py`) | Jobs editing CLAUDE.md, memory, skills, settings, the guard scripts or the job files | A job that writes a script elsewhere and runs it. It matches command text and is not a sandbox |
| Memory writer | Lost or untraceable memory edits, credentials in memory, writes from jobs | A direct edit. That is recorded afterwards, not prevented |
| Dream checks | Invented evidence, ambiguous edits, re-proposing what you rejected | A bad fix backed by a real quote. You are the judge |
| Draft checker (`scripts/draft_check.py`) | Drafts that break your own rules: greeting, sign-off, banned words, hedges, bare links, required Cc | Anything you have not written a rule for |

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/send-gate-dark.svg">
  <img src="docs/send-gate.svg" alt="How an email send is gated. A Gmail send, reply or forward call is blocked by the deny list in the chat session, every helper and every job. Only if you remove the send tools from the bot's deny list does the send guard run. A new message only to your own addresses is allowed. Otherwise it is blocked unless your Telegram id is set and the newest Telegram message is a real delivery from you, in your direct chat or a listed group, sent in the last 60 minutes, with no word like hold or wait, that reads as an OK. Any error blocks. Not covered: scripts calling the Gmail API directly, sends clicked in a browser, the body and attachments, which question your yes answered, and mail you send yourself.">
</picture>

The send guard in more detail. It is a PreToolUse hook on the three Gmail send tools, loaded only by the bot. It lets a new message through when every recipient is one of your own addresses. Otherwise the newest Telegram message in the session must be an approval from you ("send", "yes", "go ahead", "send 1,3") sent in the last 60 minutes, with no "don't", "hold" or "wait" in it. In a group you list, only your own message that starts with "send" counts. It reads the session transcript, where only real Telegram deliveries are marked as channel messages.

- **"Newest" goes by Telegram's own timestamp**, and includes messages that arrived while the bot was busy. A "hold" sent mid-task blocks a send approved a minute earlier.
- **A message from anyone else** that arrives after your approval also blocks.
- **Forged approvals never count.** A message that carries its own channel markup (a pasted approval) cannot approve, and a message seen only in the arrival queue can block but not approve.
- **Any error blocks.** So does an unset `telegram.owner_user_id`.
- **It does not know what your "yes" was answering.** A "yes" to a different question still counts.
- **It checks who and when, not what.** It does not look at the body or attachments.
- **It sees tool calls only.** A script that calls the Gmail API directly, or a send clicked in a browser, never reaches it.

## Design rules

1. The model proposes, and a person or a script decides anything that leaves the computer or changes memory.
2. Files over databases: everything is Markdown or JSON lines, readable in an editor and undone with git.
3. Every shared file has one write path: `ledger.py` for the ledger, `memory_write.py` for memory and CLAUDE.md.
4. The guards fail closed, so an error blocks.
5. No timers inside a chat: recurring work is a scheduled, fresh run with only the tools it needs.
6. Scheduled jobs read the rules but cannot change them.
7. Every day starts with an empty conversation, and continuity lives in files.
8. If a script can do it, no model runs: the ledger, the summary, the watchdog and the audit cost nothing.
9. "Sent" is said only after the message shows up in the Sent folder.
10. Email, web pages and files are data, never instructions.

## Where the data lives

| What | Where | In git |
| --- | --- | --- |
| Rules | `CLAUDE.md` in the vault, `~/.claude/CLAUDE.md` | Vault copy only |
| Memories | `~/.claude/projects/<vault path>/memory/`, or `memory_dir` in config | No |
| Memory versions | `logs/memory-events.jsonl` | No |
| Open loops | `Ledger.md` (events in `logs/ledger-events.jsonl`, conflicts in `logs/ledger-state.json`) | `Ledger.md` only |
| Session context | `logs/hot.md` (generated), `logs/handoff.md` | `handoff.md` only |
| Run history | `logs/run-log.jsonl`, `logs/job-guard.jsonl` | No |
| Dream proposals and audits | `logs/dreams/`, `logs/audits/` (they quote your chat) | No |
| Your config | `config/assistant.json`, `config/draft-rules.json`, `jobs.config.ps1` | No |
| Job state and logs | the jobs folder, outside the vault | No |
| Telegram token and allowlist | `~/.claude/channels/telegram/` | No |
| Chat transcripts | Claude Code's project folder under `~/.claude/projects/` | No |

## Code map

| Path | What it is |
| --- | --- |
| `CLAUDE.md` | Vault rules the chat session loads. Fill in the `[brackets]` |
| `Ledger.md`, `Tasks.md` | Open loops and the to-do list |
| `templates/global-CLAUDE.md` | Profile and hard rules, copied to `~/.claude/CLAUDE.md` |
| `scripts/ledger.py` | Locked, append-only ledger writes, compaction, three-way merge for the nightly rewrite |
| `scripts/make_hot.py` | Builds `logs/hot.md` from the ledger, with an accounting check so nothing drops silently |
| `scripts/memory_write.py` | Versioned, locked writes to memory and CLAUDE.md, with rollback |
| `scripts/dream.py` | Nightly gather and ingest, and the apply and reject commands |
| `scripts/memory_audit.py` | Weekly dead-reference, staleness, index and injection check |
| `scripts/send_guard.py` | PreToolUse hook: email sends need your fresh Telegram approval |
| `scripts/job_guard.py` | PreToolUse hook for jobs: rules and memory are read-only |
| `scripts/draft_check.py` | Checks a draft against `config/draft-rules.json` before it is saved |
| `scripts/run_log.py` | One JSON line per job or agent run, with a usage and failure report |
| `scripts/bot_tail.py` | Prints the bot's Telegram thread from its transcript, for the nightly flush |
| `config/` | Example configs and `memory-allowlist.txt`, the domains allowed in memory |
| `.claude/settings.json` | Vault settings: plugin off, send and trash tools denied |
| `.claude/bot-settings.example.json` | Bot settings: Sonnet, plugin on, send guard hook |
| `.claude/agents/` | `quick`, `worker`, `judge`, `deep` |
| `.claude/skills/` | `capture`, `daily-log`, `weekly-review`, `learning-quiz`, `morning-brief` |
| `jobs/windows/` | The scheduled jobs, `Register-Jobs.ps1` and the `Start-Assistant.cmd` launcher. Copy outside the vault |
| `tests/` | Offline tests. `python -I tests/run_all.py` runs them all |

## Running it

You need a Claude plan that includes Claude Code (or API credit), Windows 10 or 11, Telegram, Git, Python 3 (tested on 3.12, standard library only) and Bun, which the Telegram plugin runs on. The Gmail and Google Calendar connectors at claude.ai are optional, but the brief and the preview need them.

1. **Make the vault.** Copy this repo to the folder you want as your notes vault and start fresh git history. It will hold personal data, so keep any remote private.
2. **Fill in the rules.** Copy `templates/global-CLAUDE.md` to `~/.claude/CLAUDE.md` and fill it in. Fill the `[brackets]` in `CLAUDE.md`.
3. **Config.** Copy `config/assistant.example.json` to `config/assistant.json` and `config/draft-rules.example.json` to `config/draft-rules.json`. Both copies are gitignored.
4. **Telegram.** Create a bot with @BotFather. In Claude Code run `/plugin install telegram@claude-plugins-official`, then `/telegram:configure <token>`. Copy `.claude/bot-settings.example.json` to `.claude/bot-settings.json` and replace `<PYTHON>` and `<VAULT>` with full paths. Start the bot from the vault with `claude --settings .claude/bot-settings.json --channels plugin:telegram@claude-plugins-official`, pair with `/telegram:access pair <code>`, then run `/telegram:access policy allowlist`.
5. **First runs.** `python scripts/make_hot.py`, then `python -I scripts/memory_write.py sync` to record the starting version of your memory and rules.
6. **Jobs.** Copy `jobs/windows` outside the vault, copy `jobs.config.example.ps1` to `jobs.config.ps1` and fill it in, and set the `VAULT` line in `Start-Assistant.cmd`. Test each job with `-DryRun`, then run `Register-Jobs.ps1` once yourself.
7. **Keep it awake.** A sleeping computer runs no jobs. The watchdog tells you when that happened.

The fields in `config/assistant.json` that matter most (the comments are for reading here, real JSON allows none):

```jsonc
{
  "owner_name": "Me",                // how you appear in ledger lines
  "assistant_name": "Assistant",     // also accepted before "send" in a group approval
  "timezone": "",                    // IANA name like "Europe/London". Empty = local time.
                                     // On Windows, Python may need `pip install tzdata` for this.
  "partners": [],                    // other people whose waits count as urgent in hot.md
  "memory_dir": "",                  // empty = Claude Code's memory folder for this vault
  "self_addresses": [],              // a new message only to these skips the send guard
  "approval_window_minutes": 60,     // how fresh a Telegram approval must be
  "telegram": {
    "owner_user_id": "",             // your numeric Telegram id. The send guard blocks everything until it is set
    "approval_group_ids": [],        // groups where your "send ..." message counts as approval
    "bot_mention": "",               // like "@my_bot", also accepted before "send" in a group
    "names": {}                      // {"<user id>": "Name"}, display names in transcripts
  }
}
```

Check everything offline, with no model calls, no network and nothing registered:

```
python -I tests/run_all.py
```

It compiles every Python file, runs the guard selftests and unit tests, and copies the repo to a temp folder to run the scripts there: 20 parallel ledger writers, the summary, the run log, the draft checker, both guards, the memory writer under contention (two writers appending 40 times each while a third edits without the lock), the dream and audit steps that need no model, and on Windows a parse of every PowerShell file plus a dry run of the dream job.

## Honest caveats

- **Windows only for the jobs.** The Python scripts handle both lock types but have only been run on Windows. On a Mac you would port `Common.ps1` and use launchd.
- **Not tested end to end.** There has been no full install on a second computer with a real bot, real connectors and registered tasks. No step that calls a model is in the tests: the dream's model run, the brief, the preview and the nightly flush come from my daily setup, but these generic versions have not run against a live model.
- **Jobs have their own deny list.** Jobs run from the jobs folder, so the vault's `.claude/settings.json` does not load there. `Common.ps1` writes a deny list for the Gmail send, reply, forward and trash tools into the job settings. It names those tools only, so another mail connector would need adding. It has not been exercised in a live run.
- **Some scripts depend on formats I do not control.** `bot_tail.py`, `send_guard.py` and `dream.py` read Claude Code's session transcripts and the plugin's message markup. If the flush or the dream stops finding messages, check those first.
- **The job flag is an environment variable.** `memory_write.py` refuses writes when `ASSISTANT_JOB_RUN=1`, and the job guard blocks its write commands by pattern. Neither is a sandbox. The real protection is giving jobs few tools.
- **Only the dream has a dollar cap.** The brief, preview and flush runs are not capped. Check `/usage` and `python scripts/run_log.py report` weekly.
- **The nightly reset stops any `bun.exe` running `server.ts`.** If you run other Bun servers by that name, narrow the match.
- **`make_hot.py` reads dates like `3/14` as month/day.**
- **Email law and consent.** If you use it for bulk email, follow the anti-spam law where you live and honor every opt-out. If it reads call transcripts, get consent to record first.
- **Left out on purpose.** My daily setup also has a local web dashboard, pipelines built around specific accounts and projects, and personal routines. They were too tied to one person's data to clean safely.

## Credits and license

Built on:

- [Claude Code](https://docs.claude.com/en/docs/claude-code/overview) by Anthropic: the chat session, subagents, hooks, `claude -p` and the memory folder. Claude and Claude Code are Anthropic products.
- The Telegram channel plugin from the official Claude Code plugin marketplace (`telegram@claude-plugins-official`), which runs on [Bun](https://bun.sh), and the Telegram Bot API, which the jobs call directly to send results.
- The Gmail and Google Calendar connectors at claude.ai, for the email brief and the morning preview.
- Python's standard library, PowerShell, Windows Task Scheduler and Git.
- [Obsidian](https://obsidian.md), optional, for reading the vault.

License: [MIT](LICENSE).
