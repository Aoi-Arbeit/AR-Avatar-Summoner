#!/usr/bin/env bash
# Fetch the CC0 MakeHuman / MPFB2 data used by the asset pipeline into ./_data/mpfb
set -euo pipefail
cd "$(dirname "$0")"
rm -rf _src && git clone --depth 1 --filter=blob:none --sparse https://github.com/makehumancommunity/mpfb2.git _src
cd _src
git sparse-checkout set src/mpfb/data/3dobjs src/mpfb/data/mesh_metadata src/mpfb/data/rigs/standard src/mpfb/data/textures src/mpfb/data/targets
cd ..
rm -rf _data && mkdir -p _data && mv _src/src/mpfb/data _data/mpfb && rm -rf _src
echo "OK: $(du -sh _data/mpfb | cut -f1) in tools/asset_pipeline/_data/mpfb"
