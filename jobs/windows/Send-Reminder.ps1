# One-off Telegram reminder, run by a one-time scheduled task. Optional -File attaches a document.
# Example (the assistant can create this for you; you approve it):
#   $a = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument '-NoProfile -ExecutionPolicy Bypass -File "<jobs>\Send-Reminder.ps1" -Text "Call the dentist" -TaskName "Assistant Reminder 1"'
#   Register-ScheduledTask -TaskName 'Assistant Reminder 1' -Action $a -Trigger (New-ScheduledTaskTrigger -Once -At '2030-01-01 09:00')
# The task removes itself after it runs.
# ASCII-only source.

param([Parameter(Mandatory)][string]$Text, [string]$File, [string]$TaskName)

. (Join-Path $PSScriptRoot 'Common.ps1')

try {
    if ($File -and (Test-Path $File)) {
        $token = Get-BotToken
        $uri = "https://api.telegram.org/bot$token/sendDocument"
        Add-Type -AssemblyName System.Net.Http
        $client = New-Object System.Net.Http.HttpClient
        $form = New-Object System.Net.Http.MultipartFormDataContent
        $form.Add((New-Object System.Net.Http.StringContent((Get-ChatId))), 'chat_id')
        $form.Add((New-Object System.Net.Http.StringContent($Text, [Text.Encoding]::UTF8)), 'caption')
        $bytes = [IO.File]::ReadAllBytes($File)
        $fc = New-Object System.Net.Http.ByteArrayContent(,$bytes)
        $form.Add($fc, 'document', [IO.Path]::GetFileName($File))
        $resp = $client.PostAsync($uri, $form).Result
        if (-not $resp.IsSuccessStatusCode) { throw "sendDocument failed: $($resp.StatusCode)" }
    } else {
        if ($File) { $Text += "`n`n(Attachment missing: $File)" }
        Send-Telegram $Text
    }
    Write-Log "reminder sent: $Text"
} catch {
    Write-Log "reminder failed: $($_.Exception.Message)"
    try { Send-Telegram "Reminder: $Text" } catch {}
}

if ($TaskName) { try { Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false } catch {} }
