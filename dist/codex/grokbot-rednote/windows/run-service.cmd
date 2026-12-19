@echo off
cd /d "%~dp0.."
py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)"
if errorlevel 1 (
  echo Python 3.9 or newer is required. Install it from https://www.python.org/downloads/windows/>> "%TEMP%\grokbot-rednote-service.log"
  exit /b 1
)
:again
py -3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:18765/health', timeout=1).read()" >nul 2>&1
if not errorlevel 1 (
  ping -n 11 127.0.0.1 >nul
  goto again
)
py -3 "%~dp0..\src\grokbot_rednote.py" --service >> "%TEMP%\grokbot-rednote-service.log" 2>&1
ping -n 3 127.0.0.1 >nul
goto again
