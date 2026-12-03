#!/bin/bash
# Usage: make_audio.sh <script.md> <out.m4a> [voice]
# Converts a podcast script to an AAC .m4a with macOS `say`.
# [PAUSE n] lines become n seconds of silence. Markdown symbols are stripped.
# With no voice given, picks the most natural British (England) voice installed.
set -euo pipefail
in="$1"; out="$2"; voice="${3:-}"
[ -f "$in" ] || { echo "Script not found: $in" >&2; exit 1; }
command -v say >/dev/null || { echo "macOS 'say' not available" >&2; exit 1; }

installed="$(say -v '?')"
has_voice() { printf '%s\n' "$installed" | grep -q "^$1 "; }

if [ -z "$voice" ]; then
  # Natural-sounding (neural) UK voices first, then the basic ones.
  for v in "Jamie (Premium)" "Serena (Premium)" "Oliver (Enhanced)" "Kate (Enhanced)" \
           "Stephanie (Enhanced)" "Daniel (Enhanced)" "Serena (Enhanced)" "Jamie (Enhanced)" \
           "Oliver" "Kate" "Serena" "Daniel"; do
    if has_voice "$v"; then voice="$v"; break; fi
  done
  voice="${voice:-Daniel}"
  case "$voice" in
    *Premium*|*Enhanced*) ;;
    *) echo "Note: no natural (Premium/Enhanced) British voice installed, using '$voice'." >&2
       echo "      Download one: System Settings → Accessibility → Spoken Content → System voice → Manage Voices… → English (United Kingdom) → Jamie (Premium) or Serena (Premium)." >&2 ;;
  esac
fi

# Premium voices sound most natural at their default pace.
case "$voice" in *Premium*) rate=180 ;; *) rate=170 ;; esac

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
say -v "$voice" -r "$rate" -f "$tmp" -o "$out" --file-format=m4af --data-format=aac

secs=$(afinfo "$out" | awk '/estimated duration/ {print int($3)}')
printf 'Saved %s (%d min %02d s, voice %s)\n' "$out" $((secs/60)) $((secs%60)) "$voice"
