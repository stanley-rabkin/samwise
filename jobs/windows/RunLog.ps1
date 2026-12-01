# RunLog.ps1: dot-sourced by Common.ps1, so every job script has it.
# Appends ONE JSON line per job run to <vault>\logs\run-log.jsonl (same format as scripts\run_log.py):
#   {"ts":"<local ISO>","job":"...","model":"sonnet|haiku|none","status":"ok|fail|skipped","seconds":N,"note":"...","cost_usd":N,"turns":N}
# How a script uses it:
#   Start-RunLog 'job-name' [-Quiet]        right after its guards; -Quiet = don't write runs that did nothing
#   try { <job body> } finally { Stop-RunLog }
# Invoke-Claude records the model, cost and turns; Write-Log lines become the note, and a Write-Log line that
# reads like a failure marks the run "fail". Explicit Set-RunStatus wins. Dry runs (-DryRun) are never logged.
# Logging can never break a job: its own errors are swallowed.
# ASCII-only source (Windows PowerShell 5.1 reads BOM-less files as ANSI).

$script:RunLogFile = Join-Path $VaultPath 'logs\run-log.jsonl'
$script:RunLog = $null
$script:FailWords = '(?i)fail|error|exception|refused|still down'

function Start-RunLog([string]$job, [switch]$Quiet) {
    $dry = $false
    try { $dry = [bool](Get-Variable -Name DryRun -Scope Script -ValueOnly -ErrorAction Stop) } catch {}
    if ($dry) { $script:RunLog = $null; return }
    $script:RunLog = @{
        job = $job; start = Get-Date; quiet = [bool]$Quiet; status = ''; fail = $false
        notes = New-Object System.Collections.Generic.List[string]
        models = New-Object System.Collections.Generic.List[string]
        cost = 0.0; turns = 0; done = $false
    }
}

function Add-RunLogLine([string]$msg) {
    if (-not $script:RunLog -or -not $msg) { return }
    if ($msg -match '^claude \w+: cost=') { return }   # Invoke-Claude's own cost line; recorded separately
    if ($msg -match $script:FailWords) { $script:RunLog.fail = $true }
    $script:RunLog.notes.Add($msg)
}

function Add-RunClaude([string]$model, $cost = 0, $turns = 0) {
    if (-not $script:RunLog) { return }
    $m = $model.ToLower()
    $short = if ($m -match 'haiku') { 'haiku' } elseif ($m -match 'sonnet') { 'sonnet' } elseif ($m -match 'opus') { 'opus' } else { $m }
    if (-not $script:RunLog.models.Contains($short)) { $script:RunLog.models.Add($short) }
    try { $script:RunLog.cost += [double]$cost } catch {}
    try { $script:RunLog.turns += [int]$turns } catch {}
}

function Set-RunStatus([string]$status, [string]$note = '') {
    if (-not $script:RunLog) { return }
    $script:RunLog.status = $status
    if ($note) { $script:RunLog.notes.Add($note) }
}

function Stop-RunLog {
    $r = $script:RunLog
    if (-not $r -or $r.done) { return }
    $r.done = $true
    try {
        $status = if ($r.status) { $r.status } elseif ($r.fail) { 'fail' }
                  elseif ($r.notes.Count -or $r.models.Count) { 'ok' } else { 'skipped' }
        if ($r.quiet -and $status -eq 'skipped') { return }
        # failure lines first, so a truncated note still shows the error
        $notes = @($r.notes | Where-Object { $_ -match $script:FailWords }) + @($r.notes | Where-Object { $_ -notmatch $script:FailWords })
        $note = ($notes | Select-Object -Unique) -join ' | '
        if ($note.Length -gt 300) { $note = $note.Substring(0, 297) + '...' }
        $rec = [ordered]@{
            ts = [DateTimeOffset]::Now.ToString('yyyy-MM-ddTHH:mm:sszzz'); job = $r.job
            model = $(if ($r.models.Count) { $r.models -join '+' } else { 'none' })
            status = $status; seconds = [Math]::Round(((Get-Date) - $r.start).TotalSeconds, 1); note = $note
        }
        if ($r.cost -gt 0) { $rec.cost_usd = [Math]::Round($r.cost, 4) }
        if ($r.turns -gt 0) { $rec.turns = $r.turns }
        $line = ($rec | ConvertTo-Json -Compress) + "`n"
        $enc = [Text.UTF8Encoding]::new($false)
        [void](New-Item -ItemType Directory -Force -Path (Split-Path $script:RunLogFile))
        for ($i = 0; $i -lt 5; $i++) {
            try { [IO.File]::AppendAllText($script:RunLogFile, $line, $enc); break } catch { Start-Sleep -Milliseconds 200 }
        }
    } catch {
        try { Add-Content -Path (Join-Path $PSScriptRoot 'watchers.log') -Value ('{0:yyyy-MM-dd HH:mm:ss} run log write problem: {1}' -f (Get-Date), $_.Exception.Message) -Encoding utf8 } catch {}
    }
}

# Failed runs from the run log since a time (used by the watchdog). Returns objects with job, ts, time, model, note, seconds.
function Get-RunLogFailures([datetime]$since) {
    if (-not (Test-Path $script:RunLogFile)) { return @() }
    $out = @()
    foreach ($ln in (Get-Content $script:RunLogFile -Tail 500 -Encoding utf8)) {
        if (-not $ln.Trim()) { continue }
        try { $r = $ln | ConvertFrom-Json } catch { continue }
        if ($r.status -ne 'fail') { continue }
        $t = [DateTimeOffset]::Parse($r.ts).LocalDateTime
        if ($t -lt $since) { continue }
        $out += [pscustomobject]@{ job = $r.job; ts = $r.ts; time = $t; model = $r.model; note = [string]$r.note; seconds = [double]$r.seconds }
    }
    $out
}
