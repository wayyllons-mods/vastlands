#!/usr/bin/env bash
# Regenerates worldgen data (tools/build_data.py) and mirrors one Minecraft version's data as a standalone
# datapack at /home/claude/vastlands-datapack[-<mc>] (or $1) for testing with a vanilla server/harness.
# Usage: MC=26.4 ./sync-datapack.sh [dest]     (MC defaults to 26.3; dest defaults to
#        /home/claude/vastlands-datapack for 26.3 and /home/claude/vastlands-datapack-<mc> otherwise)
# Pack formats: 26.3 data 121, 26.4 data 129 (pack.mcmeta uses min_format/max_format).
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MC="${MC:-26.3}"
case "$MC" in 26.3) FMT=121; DEF=/home/claude/vastlands-datapack ;; 26.4) FMT=129; DEF=/home/claude/vastlands-datapack-26.4 ;;
  *) echo "unknown MC=$MC" >&2; exit 1 ;; esac
DEST="${1:-$DEF}"
RES="$ROOT/versions/$MC/resources"
if [ "${SKIP_BUILD:-0}" != "1" ]; then python3 -I "$ROOT/tools/build_data.py" --mc "$MC" ${PARAMS:+--params "$PARAMS"}; fi
rm -rf "$DEST/data"
mkdir -p "$DEST"
cp -r "$RES/data" "$DEST/data"
find "$DEST/data" -name .keep -delete
cat > "$DEST/pack.mcmeta" <<J
{
  "pack": {
    "description": "Vastlands worldgen $MC (standalone test datapack)",
    "min_format": $FMT,
    "max_format": $FMT
  }
}
J
echo "synced $MC datapack -> $DEST"
