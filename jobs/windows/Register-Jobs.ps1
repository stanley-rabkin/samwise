# One-time setup: registers the jobs in Windows Task Scheduler. Run it yourself, once, after testing each job
# with -DryRun. The tasks run as you, only while you are signed in.
#   powershell -ExecutionPolicy Bypass -File Register-Jobs.ps1
# Undo:  Unregister-ScheduledTask -TaskName '<prefix>*' -Confirm:$false
# ASCII-only source.

. (Join-Path $PSScriptRoot 'jobs.config.ps1')
$d = $PSScriptRoot

function New-JobAction([string]$script) {
    # conhost --headless: no window at all (plain -WindowStyle Hidden can still flash a terminal tab)
    New-ScheduledTaskAction -Execute 'conhost.exe' -WorkingDirectory $d `
        -Argument "--headless powershell.exe -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$d\$script`""
}
# StartWhenAvailable: if the computer was asleep at the scheduled time, run as soon as it wakes
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 15) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries

# Morning preview: 6:30am, retried every 15 minutes until noon (the script sends once per day)
$preview = New-ScheduledTaskTrigger -Daily -At '6:30 AM'
$preview.Repetition = (New-ScheduledTaskTrigger -Once -At '6:30 AM' -RepetitionInterval (New-TimeSpan -Minutes 15) `
    -RepetitionDuration (New-TimeSpan -Hours 5 -Minutes 30)).Repetition
Register-ScheduledTask -TaskName "$TaskPrefix Morning Preview" -Action (New-JobAction 'Run-MorningPreview.ps1') -Trigger $preview `
    -Settings $settings -Force -Description "Today's calendar, tasks due and failed jobs, to Telegram (Haiku)" | Out-Null

# Email brief: 9am and 8pm
$brief = @((New-ScheduledTaskTrigger -Daily -At '9:00 AM'), (New-ScheduledTaskTrigger -Daily -At '8:00 PM'))
Register-ScheduledTask -TaskName "$TaskPrefix Email Brief" -Action (New-JobAction 'Run-EmailBrief.ps1') -Trigger $brief `
    -Settings $settings -Force -Description 'Email brief and reply drafts since the last brief, to Telegram (Sonnet). Never sends email.' | Out-Null

# Nightly dream: 3:30am, before the reset (proposes memory fixes; never applies them). On $AuditDay it also runs
# the free memory audit.
Register-ScheduledTask -TaskName "$TaskPrefix Dream" -Action (New-JobAction 'Run-Dream.ps1') `
    -Trigger (New-ScheduledTaskTrigger -Daily -At '3:30 AM') -Settings $settings -Force `
    -Description 'Reviews the last day for repeated mistakes and proposes memory fixes for you to approve (one capped model run)' | Out-Null

# Nightly reset: 4am (flush chat to files, snapshot, fresh bot)
$resetSettings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 10) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName "$TaskPrefix Nightly Reset" -Action (New-JobAction 'Run-NightlyReset.ps1') `
    -Trigger (New-ScheduledTaskTrigger -Daily -At '4:00 AM') -Settings $resetSettings -Force `
    -Description 'Flushes the day''s chat into handoff and ledger, commits the vault, restarts the bot fresh' | Out-Null

# Watchdog: every 30 minutes, all day (no model, costs nothing)
$wd = New-ScheduledTaskTrigger -Daily -At '12:05 AM'
$wd.Repetition = (New-ScheduledTaskTrigger -Once -At '12:05 AM' -RepetitionInterval (New-TimeSpan -Minutes 30) `
    -RepetitionDuration (New-TimeSpan -Hours 23 -Minutes 55)).Repetition
$wdSettings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 5) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName "$TaskPrefix Watchdog" -Action (New-JobAction 'Run-Watchdog.ps1') -Trigger $wd `
    -Settings $wdSettings -Force -Description 'Pings Telegram about failed or missed jobs (no model)' | Out-Null

# Bot at sign-in: starts the launcher 30 seconds after you sign in (gives Wi-Fi time to connect)
$logon = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$logon.Delay = 'PT30S'
$botSettings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName "$TaskPrefix Bot At Logon" -Action (New-ScheduledTaskAction -Execute $LauncherPath -WorkingDirectory $VaultPath) `
    -Trigger $logon -Settings $botSettings -Force -Description 'Opens the Telegram bot window at sign-in' | Out-Null

Get-ScheduledTask -TaskName "$TaskPrefix*" | Select-Object TaskName, State
