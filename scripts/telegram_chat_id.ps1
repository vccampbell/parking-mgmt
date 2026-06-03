# Setup helper: print the Telegram chat id(s) that have messaged your bot.
# 1. Create a bot via @BotFather and put its token in .env as PARKING_TELEGRAM_BOT_TOKEN.
# 2. Open Telegram, find your bot, and send it any message.
# 3. Run this script and copy the printed id into .env as PARKING_TELEGRAM_CHAT_ID.

[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$venvPython = "$root\.venv\Scripts\python.exe"
if (-not (Test-Path $venvPython)) {
    throw "Virtual environment not found. Run .\scripts\setup.ps1 first."
}

& $venvPython -m parking_sync.telegram
exit $LASTEXITCODE
