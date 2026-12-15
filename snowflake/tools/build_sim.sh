#!/bin/sh
# Rebuild the simulator page's 3D model, sim/board.glb, from
# snowflake.kicad_pcb. Needs KiCad and Blender. Takes under a minute.
set -e
cd "$(dirname "$0")/.."
KICAD=${KICAD:-$HOME/.local/share/appimages/KiCad.AppImage}
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

"$KICAD" kicad-cli pcb export glb -f --subst-models --include-tracks --include-pads \
    --include-zones --include-silkscreen --include-soldermask --cut-vias-in-body \
    -o "$TMP/board.glb" snowflake.kicad_pcb
blender -b --python tools/export_web.py -- "$TMP/board.glb" sim/board.glb >/dev/null
ls -la sim
