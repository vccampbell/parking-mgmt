# Entry point invoked by Windows Task Scheduler.
# Activates the venv Python and runs the sync module from the project root.
# Any arguments are forwarded to the module (e.g. -DryRun maps to --dry-run).
#
# Note: -VerboseLog (not -Verbose) enables module DEBUG logging. The name
# -Verbose is reserved by [CmdletBinding()] as a common parameter and cannot
# be redeclared here.

[CmdletBinding()]
param(
    [switch]$DryRun,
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
if ($DryRun)     { $moduleArgs += '--dry-run' }
if ($VerboseLog) { $moduleArgs += '--verbose' }

& $venvPython -m parking_sync @moduleArgs
exit $LASTEXITCODE
