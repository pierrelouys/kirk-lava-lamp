#!/usr/bin/env bash
# One build script for kirk-lava-lamp.
#
#   ./build.sh           build the EBOOT.PBP only            -> build/eboot/EBOOT.PBP
#   ./build.sh release   build the EBOOT with the profiler compiled out and package KIRK_LAVA_LAMP_YYYYMMDD/ at the repo root
#   ./build.sh all       build every target (EBOOT and the PSPLink PRX) with the profiler, package the release,
#                        stage dist/psplink/ and run the PRX through PSPLink
#   ./build.sh psplink   build every target and stage dist/psplink/ only
#   ./build.sh ppsspp    TEMP: EBOOT with KIRK switched off (software PRNG, no kcall.prx) for PPSSPP -> dist/ppsspp/ (EBOOT.PBP + assets/)
#   ./build.sh clean
#
# The release folder holds the EBOOT, assets/, README, LICENSE and THIRD_PARTY_NOTICES.md. The PRX is for PSPLink only:
# it never goes into the release folder and is staged in dist/psplink/ (with its own copy of assets/).
# The release is built in build-release/ with -DKLL_PERF=0, apart from build/, so switching between them never recompiles.
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
WHAT="${1:-psp}"
APP="kirk-lava-lamp"
BUILD="$ROOT/build"
BUILD_REL="$ROOT/build-release"
BUILD_PPSSPP="$ROOT/build-ppsspp"
DIST_PPSSPP="$ROOT/dist/ppsspp"
DIST_PSPLINK="$ROOT/dist/psplink"
# Release folder: PROJECT_NAME_YYYYMMDD, never longer than 31 characters (the name part is cut to fit).
RELNAME_BASE="KIRK_LAVA_LAMP"
RELNAME="${RELNAME_BASE:0:22}_$(date +%Y%m%d)"
RELEASE="$ROOT/$RELNAME"
JOBS="${JOBS:-$(nproc 2>/dev/null || getconf _NPROCESSORS_ONLN 2>/dev/null || echo 1)}"

say() { printf '\033[1;34m[build]\033[0m %s\n' "$*"; }
die() { printf '\033[1;31m[error]\033[0m %s\n' "$*" >&2; exit 1; }

find_toolchain() {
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
}

generate_assets() {
  if [[ ! -d "$ROOT/assets/models" ]]; then
    python3 "$ROOT/tools/gen_assets.py"
  fi
  if [[ ! -f "$ROOT/assets/girl/girl.m3a" || ! -f "$ROOT/app/girl_layout.h" ]]; then
    python3 "$ROOT/tools/import_girl.py"  # the player character, from assets_src/girl_tripo_rigged.glb (needs numpy + Pillow)
  fi
}

configure() {
  cmake -S "$ROOT" -B "$BUILD" -DCMAKE_TOOLCHAIN_FILE="$PSPDEV/psp/share/pspdev.cmake"
}

configure_release() {
  cmake -S "$ROOT" -B "$BUILD_REL" -DCMAKE_TOOLCHAIN_FILE="$PSPDEV/psp/share/pspdev.cmake" \
    -DCMAKE_C_FLAGS="-DKLL_PERF=0" -DCMAKE_CXX_FLAGS="-DKLL_PERF=0"
}

package_release() {
  local pbp="$BUILD_REL/eboot/EBOOT.PBP"
  [[ -s "$pbp" ]] || die "$pbp was not produced."
  (( ${#RELNAME} <= 31 )) || die "Release folder name $RELNAME is longer than 31 characters."
  rm -rf "$ROOT"/"$RELNAME_BASE"_[0-9]*/ "$RELEASE"; mkdir -p "$RELEASE"
  cp -f "$pbp" "$RELEASE/EBOOT.PBP"
  cp -r "$ROOT/assets" "$RELEASE/assets"
  cp -f "$ROOT/tools/release/README.md" "$RELEASE/README.md"
  cp -f "$ROOT/LICENSE.md" "$RELEASE/LICENSE"
  {
    cat "$ROOT/tools/release/THIRD_PARTY_NOTICES.md"
    printf '\n\n---\n\n# M3D licence text (third_party/M3D/LICENSE.md)\n\n'
    cat "$ROOT/third_party/M3D/LICENSE.md"
    printf '\n\n---\n\n# OSLib licence text (third_party/M3D/OSLIB-LICENSE.md)\n\n'
    cat "$ROOT/third_party/M3D/OSLIB-LICENSE.md"
  } > "$RELEASE/THIRD_PARTY_NOTICES.md"
  say "Release: $RELEASE"
}

stage_ppsspp() {
  local pbp="$BUILD_PPSSPP/eboot/EBOOT.PBP"
  [[ -s "$pbp" ]] || die "$pbp was not produced."
  rm -rf "$DIST_PPSSPP"; mkdir -p "$DIST_PPSSPP"
  cp -f "$pbp" "$DIST_PPSSPP/EBOOT.PBP"
  cp -r "$ROOT/assets" "$DIST_PPSSPP/assets"
  say "PPSSPP folder (KIRK OFF): $DIST_PPSSPP"
}

stage_psplink() {
  local prx="$BUILD/prx/$APP.prx"
  [[ -s "$prx" ]] || die "$prx was not produced."
  mkdir -p "$DIST_PSPLINK"
  rm -f "$DIST_PSPLINK/$APP.prx"; rm -rf "$DIST_PSPLINK/assets"
  cp -f "$prx" "$DIST_PSPLINK/$APP.prx"
  rm -f "$DIST_PSPLINK/$APP.elf"; [[ -s "$BUILD/prx/$APP" ]] && cp -f "$BUILD/prx/$APP" "$DIST_PSPLINK/$APP.elf"   # unstripped, for tools/psplink/sym.sh
  cp -r "$ROOT/assets" "$DIST_PSPLINK/assets"
  say "PSPLink folder: $DIST_PSPLINK"
}

find_toolchain
case "$WHAT" in
  psp)
    generate_assets
    configure
    cmake --build "$BUILD" --target "$APP" --parallel "$JOBS"
    ;;
  release)
    generate_assets
    configure_release
    cmake --build "$BUILD_REL" --target "$APP" --parallel "$JOBS"
    package_release
    ;;
  ppsspp)
    generate_assets
    cmake -S "$ROOT" -B "$BUILD_PPSSPP" -DCMAKE_TOOLCHAIN_FILE="$PSPDEV/psp/share/pspdev.cmake" -DKIRK_LAVA_NO_KIRK=ON
    cmake --build "$BUILD_PPSSPP" --target "$APP" --parallel "$JOBS"
    stage_ppsspp
    ;;
  psplink)
    generate_assets
    configure
    cmake --build "$BUILD" --parallel "$JOBS"
    stage_psplink
    ;;
  all)
    generate_assets
    configure
    cmake --build "$BUILD" --parallel "$JOBS"
    configure_release
    cmake --build "$BUILD_REL" --target "$APP" --parallel "$JOBS"
    package_release
    stage_psplink
    # everything is built already: run.sh only launches
    exec "$ROOT/tools/psplink/run.sh"
    ;;
  clean)
    rm -rf "$BUILD" "$BUILD_REL" "$BUILD_PPSSPP" "$ROOT"/"$RELNAME_BASE"_[0-9]*/ "$ROOT/dist" "$ROOT/KIRK-LAVA-LAMP"
    ;;
  *)
    echo "usage: $0 [psp|release|ppsspp|psplink|all|clean]" >&2; exit 2 ;;
esac
