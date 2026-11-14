#!/usr/bin/env bash
# Build KIRK LAVA LAMP as a PSPLink PRX (incremental), stage it with its assets into
# dist/psplink-kirk-lava-lamp (= host0:/), launch it through usbhostfs_pc + pspsh and follow its log.
#
#   tools/psplink/run.sh                    build, stage, launch, follow the log
#   tools/psplink/run.sh --build-only       build and stage only
#   tools/psplink/run.sh --clean            wipe build-psplink first
#   tools/psplink/run.sh --mask 0x02 --blobs 6 --m3dfont     write a probe.txt for this run (bisecting)
#   tools/psplink/run.sh --no-light-att --m3d-font-build     CMake switches (KIRK_LAVA_NO_LIGHT_ATT / KIRK_LAVA_M3D_FONT)
#   tools/psplink/run.sh --exc-handler                       opt in to the in-app crash handler (KIRK_LAVA_EXC_HANDLER)
#   environment: PSPLINK_PORT=10000  USBHOSTFS_SUDO=0  PSPDEV=...  (job count is always nproc)
set -euo pipefail
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=tools/psplink/common.sh
source "$SCRIPT_DIR/common.sh"

MODE=push; CLEAN=0; CMAKE_EXTRA=()
parse_probe_opt "$@"
for a in ${REST[@]+"${REST[@]}"}; do
  case "$a" in
    --build-only) MODE=build;;
    --clean) CLEAN=1;;
    --no-light-att) CMAKE_EXTRA+=(-DKIRK_LAVA_NO_LIGHT_ATT=ON);;
    --m3d-font-build) CMAKE_EXTRA+=(-DKIRK_LAVA_M3D_FONT=ON);;
    --exc-handler) CMAKE_EXTRA+=(-DKIRK_LAVA_EXC_HANDLER=ON);;
    -h|--help) sed -n '2,12p' "${BASH_SOURCE[0]}"; exit 0;;
    *) die "Unknown option '$a' (try --help)";;
  esac
done
# CMake -D switches only apply when (re)configuring: force that if any were given.
if [[ ${#CMAKE_EXTRA[@]} -gt 0 ]]; then rm -f "$BUILD_DIR/CMakeCache.txt"; fi

build_psplink
stage_assets
stage_build_outputs
stage_probe
say "Staged $HOST_DIR:"; ls -lh "$HOST_DIR"
if [[ "$MODE" == build ]]; then say "Build-only requested; output is $HOST_DIR"; exit 0; fi
launch_psplink
