#!/bin/bash
# Set up Grokbot-RedNote on this Mac. The service starts when it is called
# and exits when idle, so this removes a leftover LaunchAgent instead of
# leaving one running.
set -euo pipefail

die() {
  echo "install.sh: $*" >&2
  exit 1
}

source="${BASH_SOURCE[0]}"
while [ -L "$source" ]; do
  dir="$(cd -P "$(dirname "$source")" && pwd)"
  source="$(readlink "$source")"
  case "$source" in
    /*) ;;
    *) source="$dir/$source" ;;
  esac
done
ROOT="$(cd -P "$(dirname "$source")" && pwd)"

LABEL="com.drunk.grokbotrednote"
SERVICE_SCRIPT="$ROOT/src/grokbot_rednote.py"
DEST="$HOME/Library/LaunchAgents/${LABEL}.plist"

[ -f "$SERVICE_SCRIPT" ] || die "cannot find $SERVICE_SCRIPT. Run this script from a complete project checkout."
[ -x /usr/bin/python3 ] || die "/usr/bin/python3 is missing. Install the macOS Command Line Tools (xcode-select --install)."
/usr/bin/python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)' \
  || die "/usr/bin/python3 must be Python 3.9 or newer."
command -v launchctl >/dev/null || die "launchctl is required to unload a leftover LaunchAgent."

uid="$(id -u)"
service="gui/${uid}/${LABEL}"
if launchctl print "$service" >/dev/null 2>&1; then
  launchctl bootout "$service" 2>/dev/null || true
fi
if [ -f "$DEST" ]; then
  rm -f "$DEST"
fi

echo "Grokbot-RedNote starts when you call it and exits when idle."
echo "Project directory: $ROOT"
echo "Open ./Grokbot-RedNote.app, or run: /usr/bin/python3 src/grokbot_rednote.py --service"
