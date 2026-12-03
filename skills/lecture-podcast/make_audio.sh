#!/bin/bash
# Usage: make_audio.sh <script.md> <out.m4a> [voice]
# Converts a podcast script to an AAC .m4a with macOS `say`.
# [PAUSE n] lines become n seconds of silence. Markdown symbols are stripped.
set -euo pipefail
in="$1"; out="$2"; voice="${3:-Daniel}"
[ -f "$in" ] || { echo "Script not found: $in" >&2; exit 1; }
command -v say >/dev/null || { echo "macOS 'say' not available" >&2; exit 1; }

tmp="$(mktemp -t podcast).txt"
trap 'rm -f "$tmp"' EXIT

# Strip markdown, turn [PAUSE n] into say's silence command (milliseconds).
sed -E \
  -e 's/\[PAUSE ([0-9]+)\]/[[slnc \1000]]/g' \
  -e 's/^#+ *//' \
  -e 's/\*\*|__|\*|`//g' \
  -e 's/^[-•] +//' \
  -e 's/ — |—/, /g' \
  "$in" > "$tmp"

mkdir -p "$(dirname "$out")"
say -v "$voice" -r 170 -f "$tmp" -o "$out" --file-format=m4af --data-format=aac

secs=$(afinfo "$out" | awk '/estimated duration/ {print int($3)}')
printf 'Saved %s (%d min %02d s, voice %s)\n' "$out" $((secs/60)) $((secs%60)) "$voice"
