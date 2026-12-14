<#
.SYNOPSIS
  Registers PoRR as Windows scheduled tasks (built in; no extra software):
    * PoRR-Worker-1..N  - waitress workers on 127.0.0.1:8101.. that start at boot and restart on failure
    * PoRR-ExpiryNotifications - daily 08:00 run of send_expiry_notifications

.NOTES
  Review before running. Run in an elevated PowerShell on the application server:
    powershell -ExecutionPolicy Bypass -File deploy\windows\register_tasks.ps1 -ProjectDir D:\apps\porr -Workers 4 -ServiceUser "IDLC\svc-porr"
  The service account needs read access to the project, write access to storage\, logs\ and .cache\,
  and must NOT be an administrator. You will be prompted for its password.
#>
param(
    [Parameter(Mandatory = $true)][string]$ProjectDir,
    [int]$Workers = 4,
    [int]$FirstPort = 8101,
    [int]$Threads = 8,
    [Parameter(Mandatory = $true)][string]$ServiceUser
)

$ErrorActionPreference = "Stop"
$python = Join-Path $ProjectDir ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) { throw "Python virtual environment not found: $python" }
$credential = Get-Credential -UserName $ServiceUser -Message "Password for the PoRR service account"

$settings = New-ScheduledTaskSettingsSet -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) `
    -ExecutionTimeLimit ([TimeSpan]::Zero) -StartWhenAvailable -MultipleInstances IgnoreNew

for ($i = 0; $i -lt $Workers; $i++) {
    $port = $FirstPort + $i
    $name = "PoRR-Worker-$($i + 1)"
    $action = New-ScheduledTaskAction -Execute $python -WorkingDirectory $ProjectDir `
        -Argument "deploy\serve.py --port $port --threads $Threads --behind-proxy"
    $trigger = New-ScheduledTaskTrigger -AtStartup
    Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Settings $settings `
        -User $credential.UserName -Password $credential.GetNetworkCredential().Password -RunLevel Limited -Force | Out-Null
    Start-ScheduledTask -TaskName $name
    Write-Host "Registered and started $name on 127.0.0.1:$port"
}

$notifyAction = New-ScheduledTaskAction -Execute $python -WorkingDirectory $ProjectDir -Argument "manage.py send_expiry_notifications"
$notifyTrigger = New-ScheduledTaskTrigger -Daily -At 08:00
Register-ScheduledTask -TaskName "PoRR-ExpiryNotifications" -Action $notifyAction -Trigger $notifyTrigger `
    -Settings (New-ScheduledTaskSettingsSet -StartWhenAvailable) `
    -User $credential.UserName -Password $credential.GetNetworkCredential().Password -RunLevel Limited -Force | Out-Null
Write-Host "Registered PoRR-ExpiryNotifications (daily 08:00)"
Write-Host "Add 127.0.0.1:$FirstPort..$($FirstPort + $Workers - 1) to the IIS ARR server farm 'porr-farm'."
