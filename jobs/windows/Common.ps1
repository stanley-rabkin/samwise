# Shared helpers for the scheduled jobs (run by Task Scheduler, outside any Claude chat session).
# Keep this folder OUTSIDE your vault: copy jobs\windows to something like %USERPROFILE%\AssistantJobs.
# Each job runs one fresh `claude -p` call (or no model at all), sends its result to Telegram, logs one line and
# quits. Never use timers or /loop inside a chat for recurring work.
# ASCII-only source (Windows PowerShell 5.1 reads BOM-less files as ANSI).

$ErrorActionPreference = 'Stop'
$cfg = Join-Path $PSScriptRoot 'jobs.config.ps1'
if (-not (Test-Path $cfg)) { throw "Missing $cfg. Copy jobs.config.example.ps1 to jobs.config.ps1 and fill it in." }
. $cfg
$script:LogPath = Join-Path $PSScriptRoot 'watchers.log'

# Run log: Start-RunLog / Stop-RunLog / Set-RunStatus, one JSON line per job in <vault>\logs\run-log.jsonl
. (Join-Path $PSScriptRoot 'RunLog.ps1')

# Job guard. Every claude -p run below loads job-settings.json, which this function writes from jobs.config.ps1.
# Its PreToolUse hook (<vault>\scripts\job_guard.py) blocks edits to CLAUDE.md, memory, skills, settings and these
# job files, and it sets ASSISTANT_JOB_RUN=1 so scripts\memory_write.py and dream.py apply refuse to write.
# The variable is set only on the claude child process, never in this PowerShell session: the nightly reset starts
# the bot from here, and the bot must keep its write access. If the settings cannot be written, the job fails
# instead of running unguarded.
$script:JobSettings = Join-Path $PSScriptRoot 'job-settings.json'
function Update-JobSettings {
    $guard = Join-Path $VaultPath 'scripts\job_guard.py'
    if (-not (Test-Path $guard)) { throw "job guard not found at $guard" }
    $slash = { param($p) ($p -replace '\\', '/') }
    $protect = @('Common.ps1', 'RunLog.ps1', 'jobs.config.ps1', 'job-settings.json') |
        ForEach-Object { '--protect "' + (& $slash (Join-Path $PSScriptRoot $_)) + '"' }
    $cmd = '"{0}" -I "{1}" {2}' -f (& $slash $PythonExe), (& $slash $guard), ($protect -join ' ')
    $hook = @{ type = 'command'; command = $cmd; timeout = 15 }
    $settings = @{
        env   = @{ ASSISTANT_JOB_RUN = '1' }
        # No scheduled run may send or trash mail, whatever the global allow list says (deny beats allow).
        permissions = @{ deny = @('mcp__claude_ai_Gmail__send_message', 'mcp__claude_ai_Gmail__reply', 'mcp__claude_ai_Gmail__forward', 'mcp__claude_ai_Gmail__trash_message', 'mcp__claude_ai_Gmail__trash_thread') }
        hooks = @{ PreToolUse = @(@{ matcher = 'Edit|Write|MultiEdit|NotebookEdit|Bash|PowerShell'; hooks = @($hook) }) }
    }
    $json = $settings | ConvertTo-Json -Depth 8
    $old = if (Test-Path $script:JobSettings) { [IO.File]::ReadAllText($script:JobSettings) } else { '' }
    if ($old -ne $json) { [IO.File]::WriteAllText($script:JobSettings, $json, [Text.UTF8Encoding]::new($false)) }
}

function Write-Log([string]$msg) {
    $line = '{0:yyyy-MM-dd HH:mm:ss} {1}' -f (Get-Date), $msg
    Add-Content -Path $script:LogPath -Value $line -Encoding utf8
    Add-RunLogLine $msg   # the job's log lines become its run-log note
}

function Get-BotToken {
    $envFile = Join-Path $env:USERPROFILE '.claude\channels\telegram\.env'
    $line = Get-Content $envFile | Where-Object { $_ -match '^TELEGRAM_BOT_TOKEN=' } | Select-Object -First 1
    if (-not $line) { throw "No TELEGRAM_BOT_TOKEN in $envFile" }
    ($line -replace '^TELEGRAM_BOT_TOKEN=', '').Trim()
}

function Get-ChatId {
    if ($ChatId) { return $ChatId }
    $access = Join-Path $env:USERPROFILE '.claude\channels\telegram\access.json'
    $a = Get-Content $access -Raw -Encoding utf8 | ConvertFrom-Json
    $id = @($a.allowFrom)[0]
    if (-not $id) { throw "No chat id: set `$ChatId in jobs.config.ps1 or pair your phone first." }
    [string]$id
}

# Sends through the Telegram Bot API directly. sendMessage does not conflict with the live bot's polling.
function Send-Telegram([string]$text, [string]$chatId = '', [switch]$Silent) {
    if (-not $chatId) { $chatId = Get-ChatId }
    $token = Get-BotToken
    $uri = "https://api.telegram.org/bot$token/sendMessage"
    for ($i = 0; $i -lt $text.Length; $i += 4000) {   # Telegram caps messages at 4096 characters
        $chunk = $text.Substring($i, [Math]::Min(4000, $text.Length - $i))
        $body = @{ chat_id = $chatId; text = $chunk; disable_notification = [bool]$Silent } | ConvertTo-Json -Compress
        $bytes = [System.Text.Encoding]::UTF8.GetBytes($body)
        [void](Invoke-RestMethod -Uri $uri -Method Post -ContentType 'application/json; charset=utf-8' -Body $bytes)
    }
}

# After the computer wakes, Wi-Fi can lag. claude.ai connectors load only when claude starts, so starting
# offline leaves them missing for the whole run. Wait up to ~5 minutes for DNS.
function Wait-Network([int]$maxSeconds = 300) {
    $deadline = (Get-Date).AddSeconds($maxSeconds)
    while ((Get-Date) -lt $deadline) {
        try {
            [void][Net.Dns]::GetHostEntry('api.anthropic.com')
            [void][Net.Dns]::GetHostEntry('claude.ai')
            return $true
        } catch { Start-Sleep -Seconds 10 }
    }
    Write-Log 'network still down after wait'
    return $false
}

# One headless Claude run with a fresh context and ONLY the tools listed. Returns the result text.
function Invoke-Claude([string]$prompt, [string]$model, [string[]]$allowedTools = @(), [string[]]$extraArgs = @()) {
    [void](Wait-Network)
    Add-RunClaude $model   # run log: record the model even if this call fails
    Update-JobSettings
    $cliArgs = @('-p', '--model', $model, '--output-format', 'json', '--settings', $script:JobSettings) + $extraArgs
    if ($allowedTools.Count) { $cliArgs += @('--allowedTools', ($allowedTools -join ',')) }
    # Explicit UTF-8 pipes both ways: PowerShell 5.1's native piping can mangle non-ASCII text
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $ClaudeExe
    $psi.Arguments = ($cliArgs | ForEach-Object { if ($_ -match '[\s"]') { '"' + ($_ -replace '"', '\"') + '"' } else { $_ } }) -join ' '
    $psi.WorkingDirectory = $PSScriptRoot
    $psi.UseShellExecute = $false
    $psi.RedirectStandardInput = $true; $psi.RedirectStandardOutput = $true; $psi.RedirectStandardError = $true
    $psi.StandardOutputEncoding = [Text.UTF8Encoding]::new($false)
    $psi.StandardErrorEncoding = [Text.UTF8Encoding]::new($false)
    $psi.CreateNoWindow = $true
    $psi.EnvironmentVariables['ASSISTANT_JOB_RUN'] = '1'   # memory_write.py and dream.py apply refuse writes
    $proc = [Diagnostics.Process]::Start($psi)
    $errTask = $proc.StandardError.ReadToEndAsync()
    $stdin = New-Object IO.StreamWriter($proc.StandardInput.BaseStream, [Text.UTF8Encoding]::new($false))
    $stdin.Write($prompt); $stdin.Close()
    $raw = $proc.StandardOutput.ReadToEnd()
    $proc.WaitForExit()
    if ($proc.ExitCode -ne 0) {
        $detail = try { ($raw | ConvertFrom-Json).result } catch { $errTask.Result }
        throw "claude exited $($proc.ExitCode): $detail"
    }
    $res = $raw | ConvertFrom-Json
    if ($res.is_error) { throw "claude error: $($res.result)" }
    Write-Log ("claude {0}: cost={1:N4} turns={2}" -f $model, $res.total_cost_usd, $res.num_turns)
    Add-RunClaude $model $res.total_cost_usd $res.num_turns
    $res.result
}

# Scheduled tasks with the configured prefix whose last run failed. Codes treated as fine: 0 (ok), 0x41301
# (running), 0x41303 (not yet run), 0x41325 (queued), 0x800710E0 (refused, e.g. outside its time window).
function Get-TaskIssues {
    $ok = @('0', '41301', '41303', '41325', '800710E0')
    $out = @()
    foreach ($t in @(Get-ScheduledTask -ErrorAction SilentlyContinue | Where-Object { $_.TaskName -like "$TaskPrefix*" -and $_.State -ne 'Disabled' })) {
        $inf = $t | Get-ScheduledTaskInfo -ErrorAction SilentlyContinue
        if (-not $inf) { continue }
        $code = '{0:X}' -f $inf.LastTaskResult
        if ($ok -notcontains $code) { $out += ('{0}: last run failed (0x{1}) at {2:ddd h:mm tt}' -f $t.TaskName, $code, $inf.LastRunTime) }
    }
    $out
}
