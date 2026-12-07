#!/bin/sh
# Run KiCad's DRC (with schematic parity) on the board and plot both copper
# layers to PNG for a quick look.   tools/check.sh [output-dir]
set -e
cd "$(dirname "$0")/.."
KICAD="${KICAD:-$HOME/.local/share/appimages/KiCad.AppImage}"
OUT="${1:-/tmp/snowflake-check}"
rm -rf "$OUT"; mkdir -p "$OUT"
"$KICAD" kicad-cli pcb drc --schematic-parity --severity-all -o "$OUT/drc.rpt" snowflake.kicad_pcb 2>&1 | grep -E '^(Found|Saved)'
grep -E '^\[' "$OUT/drc.rpt" | cut -c1-140 | sort | uniq -c || true
"$KICAD" kicad-cli pcb export svg --mode-multi -l B.Cu,F.Cu --cl Edge.Cuts \
    --exclude-drawing-sheet --page-size-mode 2 --black-and-white -o "$OUT" snowflake.kicad_pcb >/dev/null 2>&1
for f in "$OUT"/*.svg; do rsvg-convert -z 6 -b white "$f" -o "${f%.svg}.png"; done
echo "plots in $OUT"
