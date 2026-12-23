#!/usr/bin/env bash
# Rebuild model/assets/*.glb from the original open-hardware sources.
# Needs: git, KiCad 9 (kicad-cli + kicad-packages3d), Python 3.13 with
# `pip install bpy==5.3.0 cascadio`.
set -euo pipefail
cd "$(dirname "$0")/.."
WORK=build/sources
mkdir -p "$WORK" model/assets

# 1. HackRF Pro PCB (Great Scott Gadgets, CERN-OHL-P-2.0)
[ -d "$WORK/hackrf-pro" ] || git clone --depth 1 https://github.com/greatscottgadgets/hackrf-pro.git "$WORK/hackrf-pro"
# 2. Flipper Zero body (Flipper Devices, GPL-3.0)
[ -d "$WORK/flipperzero-3d-models" ] || \
  git clone --depth 1 https://github.com/flipperdevices/flipperzero-3d-models.git "$WORK/flipperzero-3d-models"

export KICAD9_3DMODEL_DIR=${KICAD9_3DMODEL_DIR:-/usr/share/kicad/3dmodels}
export KICAD6_3DMODEL_DIR=$KICAD9_3DMODEL_DIR KICAD7_3DMODEL_DIR=$KICAD9_3DMODEL_DIR KICAD8_3DMODEL_DIR=$KICAD9_3DMODEL_DIR
kicad-cli pcb export step --subst-models -f -o "$WORK/hackrf-pro.step" "$(find "$WORK/hackrf-pro" -name praline.kicad_pcb | head -1)"

# STEP -> glTF binary for Blender
python3 -I -c "
import cascadio
cascadio.step_to_glb('$WORK/hackrf-pro.step', 'model/assets/hackrf-pro.glb', tol_linear=0.05, tol_angular=0.5)
cascadio.step_to_glb('$WORK/flipperzero-3d-models/flipper-zero/body-3d/flipper-zero-body-3d.stp', 'model/assets/flipper-zero.glb', tol_linear=0.05, tol_angular=0.5)
"
echo "assets written to model/assets/"
