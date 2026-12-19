# Set up Grokbot-RedNote on Windows. The service starts when it is called
# and exits when idle, so this removes a leftover logon task instead of
# leaving one running.
#Requires -Version 5.1
$ErrorActionPreference = "Stop"

$Root = $PSScriptRoot
$TaskName = "Grokbot-RedNote"
$Runner = Join-Path $Root "windows\run-service.cmd"
$ServiceScript = Join-Path $Root "src\grokbot_rednote.py"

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

Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue

Write-Host "Grokbot-RedNote starts when you call it and exits when idle."
Write-Host "Project directory: $Root"
Write-Host "Run: py -3 src/grokbot_rednote.py --service"
