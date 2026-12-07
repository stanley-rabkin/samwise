# Nightly dream (registered for 3:30am, before the nightly reset). Reviews the last day for repeated mistakes and
# proposes memory or rule fixes. It never applies them: the owner answers "apply 1,3" or "reject 2" in chat, and
# the chat session runs scripts\dream.py apply, which writes through scripts\memory_write.py (versioned).
#  0. scripts\memory_write.py sync   records any out-of-band memory edits in logs\memory-events.jsonl (log only)
#  1. scripts\dream.py gather        free: pre-filters the chat, failed tool calls and failed jobs, builds a capped prompt
#  2. one model run with no tools and no MCP servers, capped by $DreamBudgetUsd
#  3. scripts\dream.py ingest        free: checks every proposal, writes logs\dreams\<date>.md and .json
#  4. one Telegram message, only if there are proposals
# On $AuditDay it also runs scripts\memory_audit.py (free, no model) and sends its flags the same way.
# The job guard (job-settings.json, loaded by Invoke-Claude) blocks the model from editing memory or rules, and
# memory_write.py refuses writes inside job runs. Never sends email.
# Test:  powershell -ExecutionPolicy Bypass -File Run-Dream.ps1 -DryRun              gather only, no model
#        powershell -ExecutionPolicy Bypass -File Run-Dream.ps1 -DryRun -WithModel   plus the model step; prints, sends nothing
#        add -Hours 48 to look further back.
# ASCII-only source.

param([switch]$DryRun, [switch]$WithModel, [int]$Hours = 24)

. (Join-Path $PSScriptRoot 'Common.ps1')
$ErrorActionPreference = 'Continue'
if (-not (Get-Variable DreamBudgetUsd -ErrorAction SilentlyContinue)) { $DreamBudgetUsd = '1.00' }
if (-not (Get-Variable AuditDay -ErrorAction SilentlyContinue)) { $AuditDay = 'Sunday' }
$utf8 = [Text.UTF8Encoding]::new($false)
$env:PYTHONIOENCODING = 'utf-8'
$tag = if ($DryRun) { 'dream (dry run)' } else { 'dream' }
# Work files hold chat excerpts: keep them in the jobs folder (outside the vault and its git history).
$work = if ($DryRun) { Join-Path $env:TEMP 'assistant-dream-dryrun' } else { Join-Path $PSScriptRoot 'tmp\dream' }
New-Item -ItemType Directory -Force $work | Out-Null
$date = (Get-Date).ToString('yyyy-MM-dd')
Start-RunLog 'dream' -Quiet
try {

function Invoke-Py([string]$script, [string[]]$pyArgs) {
    $errFile = Join-Path $work 'py-stderr.txt'
    $out = & $PythonExe -I (Join-Path $VaultPath "scripts\$script") @pyArgs 2> $errFile | Out-String
    if ($LASTEXITCODE -ne 0) {
        $err = Get-Content $errFile -Raw -ErrorAction SilentlyContinue
        throw "$script $($pyArgs[0]) exited $LASTEXITCODE`: $("$err".Trim())"
    }
    $out.Trim()
}

function Send-Summary([string]$file, [string]$what) {
    $text = if (Test-Path $file) { [IO.File]::ReadAllText($file, $utf8).Trim() } else { '' }
    if (-not $text) { Write-Log "${tag}: no $what"; return }
    if ($DryRun) { Write-Output $text; Write-Output "(dry run: not sent)"; return }
    try { Send-Telegram $text; Write-Log "${tag}: sent $what" }
    catch { Write-Log "${tag}: telegram send failed: $($_.Exception.Message)" }
}

# 0. Version log for memory (no memory file is modified)
if (-not $DryRun) {
    try { Write-Log "${tag}: $(Invoke-Py 'memory_write.py' @('sync'))" }
    catch { Write-Log "${tag}: memory sync failed: $($_.Exception.Message)" }
}

# Weekly memory audit (free). Its proposals are applied the same way: "apply A1".
if ((Get-Date).DayOfWeek -eq $AuditDay) {
    $auditSum = Join-Path $work "$date-audit-summary.txt"
    try {
        $auditArgs = @('report', '--look-in', $PSScriptRoot, '--summary-out', $auditSum)
        if ($DryRun) { $auditArgs += @('--out-dir', (Join-Path $work 'out')) }
        [void](Invoke-Py 'memory_audit.py' $auditArgs)
        Send-Summary $auditSum 'memory audit flags'
    } catch { Write-Log "${tag}: memory audit failed: $($_.Exception.Message)" }
}

# 1. Gather (free)
try {
    $g = Invoke-Py 'dream.py' @('gather', '--hours', "$Hours", '--work-dir', $work, '--date', $date,
        '--jobs-log', (Join-Path $PSScriptRoot 'watchers.log')) | ConvertFrom-Json
} catch {
    Write-Log "${tag}: gather failed: $($_.Exception.Message)"
    return
}
if (-not $g.worth_running) {
    Write-Log "${tag}: nothing to review ($($g.owner_messages) messages from the owner, no corrections, errors or failed jobs)"
    return
}
Write-Log ("${tag}: gathered {0} candidates ({1} found), {2} tool errors, {3} job failures, prompt {4} chars" -f `
    $g.candidates_sent, $g.candidates_found, $g.tool_errors, $g.job_failures, $g.prompt_chars)
if ($DryRun -and -not $WithModel) {
    Write-Output "Dry run, no model step. Prompt: $($g.prompt)"
    return
}

# 2. One model run: no tools, no MCP servers, hard budget, nothing saved as a session
$raw = Join-Path $work "$date-raw.txt"
try {
    $prompt = [IO.File]::ReadAllText($g.prompt, $utf8)
    $res = Invoke-Claude $prompt 'sonnet' @() @('--max-turns', '2', '--max-budget-usd', "$DreamBudgetUsd", '--tools=',
        '--strict-mcp-config', '--no-session-persistence')
    [IO.File]::WriteAllText($raw, $res, $utf8)
} catch {
    Write-Log "${tag}: model step failed: $($_.Exception.Message)"
    return
}

# 3. Check and write the proposals (free)
$sumFile = Join-Path $work "$date-summary.txt"
try {
    $ingestArgs = @('ingest', '--raw', $raw, '--material', $g.material, '--summary-out', $sumFile)
    if ($DryRun) { $ingestArgs += @('--out-dir', (Join-Path $work 'out')) }
    if ($script:RunLog -and [double]$script:RunLog.cost -gt 0) { $ingestArgs += @('--cost', ('{0:N4}' -f [double]$script:RunLog.cost)) }
    [void](Invoke-Py 'dream.py' $ingestArgs)
} catch {
    Write-Log "${tag}: ingest failed: $($_.Exception.Message)"
    return
}

# 4. Telegram, only when there is something to decide
Send-Summary $sumFile 'dream proposals'

} finally { Stop-RunLog }
