#!/usr/bin/env bash
# Semi-real style ("real"): rebuild the original semi-realistic parts and install them into
# frontend/public/assets/v1/real (this is the first, realistic version of the pipeline, kept as is).
#   requirements: Python 3.13 + `pip install bpy numpy pillow`, Node 20+
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$HERE/../.."
# shares the CC0 MakeHuman / MPFB2 data with tools/asset_pipeline
export MPFB_DATA="${MPFB_DATA:-$ROOT/tools/asset_pipeline/_data/mpfb}"
[ -d "$MPFB_DATA" ] || (cd "$ROOT/tools/asset_pipeline" && ./fetch_data.sh)
python3 "$HERE/build_assets.py" --out "$HERE/_build/raw"
(cd "$ROOT/tools/glb_optimize" && npm install --silent && node optimize.mjs "$HERE/_build/raw" "$HERE/_build/final")
mkdir -p "$ROOT/frontend/public/assets/v1/real/thumbs"
cp "$HERE/_build/final/"*.glb "$ROOT/frontend/public/assets/v1/real/"
cp "$HERE/_build/raw/thumbs/"*.webp "$ROOT/frontend/public/assets/v1/real/thumbs/"
echo "real assets installed"; cat "$HERE/_build/raw/_build_meta.json"
