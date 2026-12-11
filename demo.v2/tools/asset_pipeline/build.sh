#!/usr/bin/env bash
# Chibi style ("chibi"): rebuild faces 101-103, bodies 104-106, hair 108-109 / 114-124, accessories 110-113 + base_rig into
# frontend/public/assets/v1/chibi.   (The semi-real parts: tools/asset_pipeline_real/build.sh)
#   requirements: Python 3.13 + `pip install bpy numpy pillow scikit-image`, Node 20+
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$HERE/../.."
[ -d "$HERE/_data/mpfb" ] || "$HERE/fetch_data.sh"
python3 "$HERE/build_chibi.py" --out "$HERE/_build/chibi_raw"
(cd "$ROOT/tools/glb_optimize" && npm install --silent && node optimize.mjs "$HERE/_build/chibi_raw" "$HERE/_build/chibi_final")
mkdir -p "$ROOT/frontend/public/assets/v1/chibi/thumbs"
cp "$HERE/_build/chibi_final/"*.glb "$ROOT/frontend/public/assets/v1/chibi/"
# thumbnails are rendered from the real (toon) viewer, not from Blender:
#   npm run dev (frontend) + API → python3 tools/thumbnails/make_thumbs.py --style chibi
echo "chibi assets installed"; cat "$HERE/_build/chibi_raw/_chibi_meta.json"
