@echo off
rem Bot launcher. Edit the VAULT line below, then double-click this file or let the "Bot At Logon" task start it.
rem 1. Refuses to start a second bot if one is already running: two bots steal each other's messages.
rem 2. A normal launch starts a FRESH conversation. Long-term memory lives in files, not in chat history.
rem 3. If Claude exits or crashes, waits 15 seconds and restarts with --continue, so a mid-task crash resumes.
rem    Press Q during the countdown, or close the window, to stop the bot for good.
rem 4. The nightly reset job closes this window and starts it again every night.
title Assistant
set "VAULT=C:\path\to\your\vault"
cd /d "%VAULT%"
set "RLOG=%~dp0restarts.log"
rem The bot is the one place memory may be written; never let a job's flag leak into it.
set "ASSISTANT_JOB_RUN="
set "BOTARGS=--settings "%VAULT%\.claude\bot-settings.json" --channels plugin:telegram@claude-plugins-official"

powershell -NoProfile -Command "if (Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'bun.exe' -and $_.CommandLine -match 'server\.ts' }) { exit 1 } else { exit 0 }"
if errorlevel 1 goto alreadyrunning

:start
echo %date% %time% starting fresh >> "%RLOG%"
claude %BOTARGS%
goto exited

:loop
claude --continue %BOTARGS%

:exited
echo %date% %time% bot exited with code %errorlevel% >> "%RLOG%"
echo.
choice /c RQ /t 15 /d R /m "Bot stopped. Restarting in 15 seconds. Press Q to quit"
if errorlevel 2 exit /b
echo %date% %time% restarting with --continue >> "%RLOG%"
goto loop

:alreadyrunning
echo A Telegram bot process already exists. Starting a second copy would steal its messages.
choice /c NY /m "Start anyway? N = no, Y = yes"
if errorlevel 2 goto start
exit /b
