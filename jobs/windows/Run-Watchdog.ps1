# Watchdog (registered every 30 minutes, day and night). NO Claude call: costs nothing, and still works when
# connectors are down or the usage limit is hit. Pings you on Telegram (silently between 11pm and 7am) about:
#   1. a scheduled task (with your $TaskPrefix) whose last run failed
#   2. failed runs in <vault>\logs\run-log.jsonl since the last watchdog run (at most 5 listed per message)
#   3. usage-limit or claude errors in watchers.log in the last 40 minutes
#   4. a gap: the watchdog itself did not run for 2+ hours, so the computer was asleep or off and jobs may
#      have been skipped
# Every alert is sent once (state in watchdog-state.json). Sends nothing to anyone but you. Never sends email.
# Test: powershell -File Run-Watchdog.ps1 -DryRun   (prints what it would alert, writes no state, sends nothing)
# ASCII-only source.

param([switch]$DryRun)

. (Join-Path $PSScriptRoot 'Common.ps1')
$stateFile = Join-Path $PSScriptRoot 'watchdog-state.json'
$now = Get-Date

$state = @{ alerted = @{}; last_run = '' }
if (Test-Path $stateFile) {
    try {
        $o = Get-Content $stateFile -Raw -Encoding utf8 | ConvertFrom-Json
        $state.last_run = [string]$o.last_run
        foreach ($p in $o.alerted.PSObject.Properties) { $state.alerted[$p.Name] = [string]$p.Value }
    } catch { Write-Log "watchdog: state file unreadable, starting fresh ($($_.Exception.Message))" }
}
foreach ($k in @($state.alerted.Keys)) {   # forget alerts older than 3 days so the file stays small
    $t = [datetime]::MinValue
    if (-not [datetime]::TryParse($state.alerted[$k], [ref]$t) -or ($now - $t).TotalDays -gt 3) { $state.alerted.Remove($k) }
}

$alerts = New-Object System.Collections.Generic.List[string]
function Add-Alert([string]$key, [string]$text) {
    if ($state.alerted.ContainsKey($key)) { return }
    $alerts.Add($text); $state.alerted[$key] = $now.ToString('s')
}

try {
    # 4. gap since the last watchdog run
    $lr = [datetime]::MinValue
    if ($state.last_run -and [datetime]::TryParse($state.last_run, [ref]$lr)) {
        $gap = ($now - $lr).TotalHours
        if ($gap -ge 2) {
            Add-Alert ('gap-' + $lr.ToString('yyyyMMddHHmm')) ('Computer was asleep or off for about {0:N1} hours (since {1:ddd h:mm tt}). Jobs due then may have been skipped.' -f $gap, $lr)
        }
    }

    # 1. failed scheduled tasks (one alert per task per day)
    foreach ($i in @(Get-TaskIssues)) { Add-Alert ('task-' + $now.ToString('yyyyMMdd') + '-' + $i) ('Task check: ' + $i) }

    # 2. failed runs in the run log since the last watchdog run (first run or a long gap: last 24 hours)
    $since = $now.AddHours(-24)
    if ($lr -gt $since) { $since = $lr.AddMinutes(-5) }
    $runFails = @(Get-RunLogFailures $since)
    $shown = 0; $more = 0
    foreach ($f in $runFails) {
        $key = 'run-' + $f.job + '-' + $f.ts
        if ($state.alerted.ContainsKey($key)) { continue }
        if ($shown -ge 5) { $more++; $state.alerted[$key] = $now.ToString('s'); continue }
        $n = if ($f.note.Length -gt 160) { $f.note.Substring(0, 160) + '...' } else { $f.note }
        Add-Alert $key ('Job failed: {0} at {1:h:mm tt} ({2}). {3}' -f $f.job, $f.time, $f.model, $n)
        $shown++
    }
    if ($more) { $alerts.Add("...and $more more failed runs. Details: python scripts\run_log.py report --days 1") }

    # 3. usage-limit or claude errors in watchers.log in the last 40 minutes, unless check 2 already covers that run
    if (Test-Path $script:LogPath) {
        $cut = $now.AddMinutes(-40)
        foreach ($ln in (Get-Content $script:LogPath -Tail 200 -Encoding utf8)) {
            if ($ln -match '^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) (.*)$') {
                $ts = [datetime]::ParseExact($Matches[1], 'yyyy-MM-dd HH:mm:ss', $null); $msg = $Matches[2]
                $inRun = @($runFails | Where-Object { $ts -ge $_.time.AddSeconds(-$_.seconds - 5) -and $ts -le $_.time.AddSeconds(5) }).Count
                if ($ts -gt $cut -and -not $inRun -and $msg -match '(?i)usage limit|rate limit|limit reached|claude exited|claude error') {
                    $short = if ($msg.Length -gt 140) { $msg.Substring(0, 140) + '...' } else { $msg }
                    Add-Alert ('claude-' + $Matches[1]) ('A Claude job failed at {0:h:mm tt}: {1}' -f $ts, $short)
                }
            }
        }
    }
} catch {
    $e = $_.Exception.Message
    Write-Log "watchdog failed: $e"
    Add-Alert ('watchdog-error-' + $now.ToString('yyyyMMddHH')) ("The watchdog itself hit an error: $e")
}

if ($alerts.Count) {
    $text = 'Watchdog' + [Environment]::NewLine + (($alerts | ForEach-Object { '- ' + $_ }) -join [Environment]::NewLine)
    $quiet = ($now.Hour -ge 23 -or $now.Hour -lt 7)
    if ($DryRun) { Write-Output ('[dry run' + $(if ($quiet) { ', silent hours' } else { '' }) + '] ' + $text) }
    else {
        try { if ($quiet) { Send-Telegram $text -Silent } else { Send-Telegram $text }; Write-Log ('watchdog alerted: ' + $alerts.Count) }
        catch { Write-Log "watchdog could not reach Telegram: $($_.Exception.Message)" }
    }
} elseif ($DryRun) { Write-Output 'watchdog: nothing to report' }

if (-not $DryRun) {
    $state.last_run = $now.ToString('s')
    ($state | ConvertTo-Json -Depth 4) | Set-Content -Path $stateFile -Encoding utf8
}
