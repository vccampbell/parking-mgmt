# Interactive login: obtain a fresh auth token and write it to token.json.
# Run this when the daily job warns the token is expiring (roughly quarterly).
#
#   .\scripts\login.ps1
#
# Sends an SMS code to the configured phone, prompts you for it, and saves the
# returned JWT to token.json.

[CmdletBinding()]
param(
    [string]$Otp,
    [switch]$Telegram,
    [switch]$VerboseLog
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$venvPython = "$root\.venv\Scripts\python.exe"
if (-not (Test-Path $venvPython)) {
    throw "Virtual environment not found. Run .\scripts\setup.ps1 first."
}

$moduleArgs = @()
if ($Otp)        { $moduleArgs += @('--otp', $Otp) }
if ($Telegram)   { $moduleArgs += '--telegram' }
if ($VerboseLog) { $moduleArgs += '--verbose' }

& $venvPython -m parking_sync.login @moduleArgs
exit $LASTEXITCODE
