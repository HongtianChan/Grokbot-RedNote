# Set up Grokbot-RedNote on Windows: register a per-user logon task and
# make sure the local service is running on port 18765.
#Requires -Version 5.1
$ErrorActionPreference = "Stop"

$Root = $PSScriptRoot
$TaskName = "Grokbot-RedNote"
$Runner = Join-Path $Root "windows\run-service.cmd"
$ServiceScript = Join-Path $Root "src\grokbot_rednote.py"
$Health = "http://127.0.0.1:18765/health"
$Log = Join-Path $env:TEMP "grokbot-rednote-service.log"

function Fail([string]$Message) {
  [Console]::Error.WriteLine("install.ps1: $Message")
  exit 1
}

if (-not (Test-Path -LiteralPath $ServiceScript)) {
  Fail "cannot find $ServiceScript. Run this script from a complete project checkout."
}
if (-not (Test-Path -LiteralPath $Runner)) {
  Fail "cannot find $Runner."
}

$py = Get-Command py -ErrorAction SilentlyContinue
if (-not $py) {
  Fail "py is missing. Install Python 3.9 or newer from https://www.python.org/downloads/windows/ and enable the py launcher."
}
& $py.Source -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)"
if ($LASTEXITCODE -ne 0) {
  Fail "py -3 must be Python 3.9 or newer."
}

function Test-Health {
  try {
    $response = Invoke-WebRequest -UseBasicParsing -TimeoutSec 1 -Uri $Health
    return ($response.StatusCode -eq 200) -and ($response.Content -match '"ok"\s*:\s*true')
  } catch {
    return $false
  }
}

$account = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$action = New-ScheduledTaskAction -Execute $Runner -WorkingDirectory $Root
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $account
$settings = New-ScheduledTaskSettingsSet `
  -AllowStartIfOnBatteries `
  -DontStopIfGoingOnBatteries `
  -StartWhenAvailable `
  -MultipleInstances IgnoreNew `
  -RestartCount 999 `
  -RestartInterval (New-TimeSpan -Minutes 1) `
  -ExecutionTimeLimit (New-TimeSpan -Seconds 0)
$principal = New-ScheduledTaskPrincipal -UserId $account -LogonType Interactive -RunLevel Limited

$alreadyUp = Test-Health
Register-ScheduledTask `
  -TaskName $TaskName `
  -Action $action `
  -Trigger $trigger `
  -Settings $settings `
  -Principal $principal `
  -Force | Out-Null

if ($alreadyUp) {
  Write-Host "Wrote scheduled task $TaskName."
  Write-Host "The service is already running on port 18765, so it was not started again."
} else {
  Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
  Get-CimInstance Win32_Process | Where-Object {
    $_.CommandLine -and $_.CommandLine -like "*grokbot_rednote.py*"
  } | ForEach-Object {
    Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
  }
  Start-ScheduledTask -TaskName $TaskName
  $i = 0
  while (-not (Test-Health) -and $i -lt 40) {
    Start-Sleep -Milliseconds 250
    $i += 1
  }
}

if (-not (Test-Health)) {
  Fail "the service did not respond at $Health. Check $Log."
}

Write-Host "Grokbot-RedNote is installed."
Write-Host "Project directory: $Root"
Write-Host "Scheduled task: $TaskName"
Write-Host "Logs: $Log"
Write-Host "Service: $Health"
