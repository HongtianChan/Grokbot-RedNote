# Run the local service in this window.
#Requires -Version 5.1
$ErrorActionPreference = "Stop"

Set-Location $PSScriptRoot
$py = Get-Command py -ErrorAction SilentlyContinue
if (-not $py) {
  [Console]::Error.WriteLine("py is missing. Install Python 3.9 or newer from https://www.python.org/downloads/windows/ and enable the py launcher.")
  exit 1
}
& $py.Source -3 (Join-Path $PSScriptRoot "src\grokbot_rednote.py") --service
exit $LASTEXITCODE
