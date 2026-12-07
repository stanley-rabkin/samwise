# Copy this file to jobs.config.ps1 (same folder) and fill it in. jobs.config.ps1 is gitignored.
# Every job script loads it through Common.ps1. Keep secrets out of it: the Telegram bot token is read at run
# time from ~/.claude/channels/telegram/.env, where the Telegram plugin saved it.

# Your notes vault (the folder with CLAUDE.md, Ledger.md and scripts\).
$VaultPath = 'C:\path\to\your\vault'

# Prefix for the Task Scheduler task names, e.g. "Assistant Morning Preview". The watchdog checks tasks with it.
$TaskPrefix = 'Assistant'

# Python and Claude Code. 'python' works if it is on PATH; otherwise give the full path to python.exe.
$PythonExe = 'python'
$ClaudeExe = Join-Path $env:USERPROFILE '.local\bin\claude.exe'

# Telegram chat to send job results to. Leave empty to use the first allowFrom id in
# ~/.claude/channels/telegram/access.json (that is you, once you have paired your phone).
$ChatId = ''

# Calendar for the morning preview ('primary' = the main calendar of the signed-in Google account).
$CalendarId = 'primary'

# The bot launcher the nightly reset reopens.
$LauncherPath = Join-Path $PSScriptRoot 'Start-Assistant.cmd'

# Nightly reset: also run `git push` for the vault after the snapshot commit. Only turn this on after you have
# a PRIVATE remote set up and checked that .gitignore keeps every secret out.
$PushBackup = $false

# Nightly dream: the most its one model run may cost (passed to claude --max-budget-usd), and the weekday the free
# memory audit runs with it.
$DreamBudgetUsd = '1.00'
$AuditDay = 'Sunday'
