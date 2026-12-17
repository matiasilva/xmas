#!/bin/sh
# Render the finished keychain into renders/keychain-*.png: the board from
# flag.kicad_pcb, with a clear film round it.
# Needs KiCad and Blender. Options go on to tools/render.py,
# for example:   tools/render.sh --only front --samples 64
set -e
cd "$(dirname "$0")/.."
KICAD=${KICAD:-$HOME/.local/share/appimages/KiCad.AppImage}
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

"$KICAD" kicad-cli pcb export glb -f --subst-models --include-tracks --include-pads \
    --include-zones --include-silkscreen --include-soldermask --cut-vias-in-body \
    -o "$TMP/board.glb" flag.kicad_pcb >/dev/null 2>&1
blender -b --python tools/render.py -- "$TMP/board.glb" renders "$@" 2>&1 | grep -E '^wrote|Error|Traceback|  File|rror:'
