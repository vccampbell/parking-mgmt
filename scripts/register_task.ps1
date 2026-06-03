# Registers (or updates) a Windows Task Scheduler job that runs the sync
# every weekday (Mon-Fri) at the given time.
#
# Example:
#   .\scripts\register_task.ps1 -Time "06:30"
#   .\scripts\register_task.ps1 -Time "06:30" -RunWhenLoggedOff   # needs credentials
#
# Remove it later with:
#   Unregister-ScheduledTask -TaskName "ParkingSync" -Confirm:$false

[CmdletBinding()]
param(
    [string]$TaskName = "ParkingSync",
    [string]$Time = "06:30",
    [switch]$RunWhenLoggedOff
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$runScript = Join-Path $root "scripts\run_sync.ps1"

if (-not (Test-Path $runScript)) {
    throw "Cannot find $runScript"
}

# Run PowerShell hidden, bypassing execution policy, pointed at run_sync.ps1.
$action = New-ScheduledTaskAction `
    -Execute "powershell.exe" `
    -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$runScript`"" `
    -WorkingDirectory $root

$trigger = New-ScheduledTaskTrigger `
    -Weekly `
    -DaysOfWeek Monday, Tuesday, Wednesday, Thursday, Friday `
    -At $Time

# -StartWhenAvailable        : run a missed start (PC off/asleep at the trigger) when next available
# -AllowStartIfOnBatteries   : still run on a laptop that is unplugged
# -DontStopIfGoingOnBatteries: don't kill the run if it unplugs mid-run
# -RunOnlyIfNetworkAvailable : wait for a network connection instead of running and failing
$settings = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -DontStopOnIdleEnd `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -RunOnlyIfNetworkAvailable `
    -ExecutionTimeLimit (New-TimeSpan -Hours 1)

if ($RunWhenLoggedOff) {
    # Runs whether or not the user is logged on. Prompts for the account password.
    $cred = Get-Credential -Message "Account to run the scheduled task as"
    Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger `
        -Settings $settings -User $cred.UserName `
        -Password $cred.GetNetworkCredential().Password -Force | Out-Null
} else {
    # Runs only when the current user is logged on.
    Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger `
        -Settings $settings -Force | Out-Null
}

Write-Host "Registered scheduled task '$TaskName' for Mon-Fri at $Time." -ForegroundColor Green
Write-Host "Run it now to test:  Start-ScheduledTask -TaskName '$TaskName'"
