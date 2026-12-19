#!/usr/bin/env bash
# Regenerates worldgen data (tools/build_data.py) and mirrors it as a standalone datapack
# at /home/claude/vastlands-datapack (or $1) for testing with a vanilla server/harness.
# 26.3: data pack format 121 (resource 97); pack.mcmeta uses min_format/max_format (required for >81).
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEST="${1:-/home/claude/vastlands-datapack}"
RES="$ROOT/common/src/main/resources"
if [ "${SKIP_BUILD:-0}" != "1" ]; then python3 -I "$ROOT/tools/build_data.py" --out "$RES" ${PARAMS:+--params "$PARAMS"}; fi
rm -rf "$DEST/data"
mkdir -p "$DEST"
cp -r "$RES/data" "$DEST/data"
find "$DEST/data" -name .keep -delete
cat > "$DEST/pack.mcmeta" <<'J'
{
  "pack": {
    "description": "Vastlands worldgen (standalone test datapack)",
    "min_format": 121,
    "max_format": 999
  }
}
J
echo "synced datapack -> $DEST"
