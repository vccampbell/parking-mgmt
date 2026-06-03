# Creates a local virtual environment and installs dependencies.
# Run once on the target machine:  .\scripts\setup.ps1
# Use -Dev to also install test dependencies.

[CmdletBinding()]
param(
    [switch]$Dev
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

# Prefer the 'py' launcher (avoids the Microsoft Store 'python' stub); fall back to python.
$launcher = $null
if (Get-Command py -ErrorAction SilentlyContinue) {
    $launcher = @('py', '-3')
} elseif (Get-Command python -ErrorAction SilentlyContinue) {
    $launcher = @('python')
} else {
    throw "Python was not found. Install Python 3.10+ (and ensure 'py' or 'python' is on PATH)."
}

if (-not (Test-Path "$root\.venv")) {
    Write-Host "Creating virtual environment in .venv ..."
    & $launcher[0] $launcher[1..($launcher.Length - 1)] -m venv "$root\.venv"
}

$venvPython = "$root\.venv\Scripts\python.exe"
& $venvPython -m pip install --upgrade pip

$req = if ($Dev) { "requirements-dev.txt" } else { "requirements.txt" }
Write-Host "Installing dependencies from $req ..."
& $venvPython -m pip install -r "$root\$req"

if (-not (Test-Path "$root\.env")) {
    Copy-Item "$root\.env.example" "$root\.env"
    Write-Host "Created .env from .env.example - edit it with your real API key." -ForegroundColor Yellow
}

if (-not (Test-Path "$root\payload.json")) {
    Copy-Item "$root\payload.example.json" "$root\payload.json"
    Write-Host "Created payload.json from payload.example.json - edit it with your real POST body." -ForegroundColor Yellow
}

# token.json holds the rotating JWT and must come from a real login - it is not
# created from a template (a placeholder token would fail at request time).
if (-not (Test-Path "$root\token.json")) {
    Write-Host "token.json not found - run .\scripts\login.ps1 to obtain an auth token (after setting PARKING_AUTH_* in .env)." -ForegroundColor Yellow
}

Write-Host "Setup complete." -ForegroundColor Green
