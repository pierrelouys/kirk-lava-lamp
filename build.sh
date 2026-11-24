#!/usr/bin/env bash
# Builds EBOOT.PBP and kirk-lava-lamp.prx and packs everything needed to run into ./KIRK-LAVA-LAMP/
#   - Memory Stick: copy KIRK-LAVA-LAMP/ to ms0:/PSP/GAME/ and start it from the XMB.
#   - PSPLink:      ldstart kirk-lava-lamp.prx from inside that folder.
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
APP="kirk-lava-lamp"
OUT="$ROOT/KIRK-LAVA-LAMP"
BUILD="$ROOT/build"

die() { printf '\033[1;31m[error]\033[0m %s\n' "$*" >&2; exit 1; }

if [[ -z "${PSPDEV:-}" ]]; then
  for c in "$HOME/pspdev" /usr/local/pspdev /opt/pspdev; do
    [[ -x "$c/bin/psp-gcc" ]] && { PSPDEV="$c"; break; }
  done
fi
[[ -n "${PSPDEV:-}" && -d "$PSPDEV" ]] || die "PSPDEV not found. Install the PSP toolchain or export PSPDEV."
export PSPDEV PATH="$PSPDEV/bin:$PATH"

for t in psp-gcc psp-prxgen psp-build-exports psp-fixup-imports mksfoex pack-pbp xxd cmake; do
  command -v "$t" >/dev/null 2>&1 || die "$t not found (PSPDEV=$PSPDEV)."
done

if [[ ! -d "$ROOT/assets/models" ]]; then
  python3 "$ROOT/tools/gen_assets.py"
fi
if [[ ! -f "$ROOT/assets/girl/girl.m3a" || ! -f "$ROOT/app/girl_layout.h" ]]; then
  python3 "$ROOT/tools/import_girl.py"  # the player character, from assets_src/girl_tripo.glb (needs numpy + Pillow)
fi

rm -rf "$BUILD"
cmake -S "$ROOT" -B "$BUILD" -DCMAKE_TOOLCHAIN_FILE="$PSPDEV/psp/share/pspdev.cmake"
cmake --build "$BUILD" --parallel "$(nproc)"

[[ -s "$BUILD/eboot/EBOOT.PBP" ]]      || die "EBOOT.PBP was not produced."
[[ -s "$BUILD/prx/$APP.prx" ]]         || die "$APP.prx was not produced."

rm -rf "$OUT"
mkdir -p "$OUT"
cp "$BUILD/eboot/EBOOT.PBP" "$OUT/EBOOT.PBP"
cp "$BUILD/prx/$APP.prx"    "$OUT/$APP.prx"
cp -r "$ROOT/assets"        "$OUT/assets"
cp "$ROOT/README.md"        "$OUT/README.md"

echo "Done: $OUT"
ls -1 "$OUT"
