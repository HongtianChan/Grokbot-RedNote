#!/bin/bash
# Download one zip of this repo and unpack it.
# git clone often stops halfway when the link drops. A zip can resume.
set -euo pipefail

URL="${GROKBOT_REDNOTE_URL:-https://github.com/HongtianChan/Grokbot-RedNote/archive/refs/heads/main.zip}"
DEST="${1:-$HOME/Grokbot-RedNote}"

die() {
  echo "fetch.sh: $*" >&2
  exit 1
}

if [ -f "$DEST/install.sh" ] && [ -f "$DEST/src/grokbot_rednote.py" ]; then
  echo "Already installed: $DEST"
  exit 0
fi

check_destination() {
  if [ -e "$DEST" ] || [ -L "$DEST" ]; then
    [ -d "$DEST" ] && [ ! -L "$DEST" ] && entries="$(ls -Aq -- "$DEST")" && [ -z "$entries" ] ||
      die "$DEST is not an empty directory. Choose another folder."
  fi
}
check_destination

command -v curl >/dev/null || die "curl is required"
command -v unzip >/dev/null || die "unzip is required"

WORKDIR="$(mktemp -d "${TMPDIR:-/tmp}/grokbot-rednote.XXXXXX")"
cleanup() {
  rm -rf "$WORKDIR"
}
trap cleanup EXIT

ZIP="$WORKDIR/src.zip"
attempt=1
while [ "$attempt" -le 8 ]; do
  echo "Downloading (attempt $attempt): $URL"
  if [ -s "$ZIP" ]; then
    curl_ok=0
    curl -fL --connect-timeout 20 --retry 3 --retry-delay 2 -C - -o "$ZIP" "$URL" && curl_ok=1
  else
    curl_ok=0
    curl -fL --connect-timeout 20 --retry 3 --retry-delay 2 -o "$ZIP" "$URL" && curl_ok=1
  fi
  if [ "$curl_ok" -eq 1 ]; then
    break
  fi
  if [ "$attempt" -eq 8 ]; then
    die "download failed after 8 attempts"
  fi
  sleep $((attempt * 2))
  attempt=$((attempt + 1))
done

unzip -t "$ZIP" >/dev/null || die "download is not a complete zip"
unzip -q "$ZIP" -d "$WORKDIR/src"

inner=""
for dir in "$WORKDIR/src"/*; do
  [ -d "$dir" ] || continue
  [ "$(basename "$dir")" = "__MACOSX" ] && continue
  inner="$dir"
  break
done
[ -n "$inner" ] || die "zip had no project folder"
[ -f "$inner/install.sh" ] || die "zip is missing install.sh"
[ -f "$inner/src/grokbot_rednote.py" ] || die "zip is missing the search service"

check_destination
mkdir -p "$(dirname "$DEST")"
mkdir -p "$DEST"
cp -R "$inner"/. "$DEST"/

echo "Installed: $DEST"
echo "Next: cd \"$DEST\" && ./install.sh"
