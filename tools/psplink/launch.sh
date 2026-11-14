#!/usr/bin/env bash
# Run the ALREADY BUILT app through PSPLink: no compiling. Assets and probe.txt are re-staged
# from the project (so you can tweak them and relaunch quickly); the PRX in dist/ is used as is.
#
#   tools/psplink/launch.sh
#   tools/psplink/launch.sh --mask 0x02 --blobs 6 --m3dfont     one-off probe.txt for this run
#   tools/psplink/launch.sh --restage-build                      also re-copy the PRX/ELF from build-psplink/
#   environment: PSPLINK_PORT=10000  USBHOSTFS_SUDO=0  PSPDEV=...
set -euo pipefail
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=tools/psplink/common.sh
source "$SCRIPT_DIR/common.sh"

RESTAGE=0
parse_probe_opt "$@"
for a in ${REST[@]+"${REST[@]}"}; do
  case "$a" in
    --restage-build) RESTAGE=1;;
    -h|--help) sed -n '2,8p' "${BASH_SOURCE[0]}"; exit 0;;
    *) die "Unknown option '$a' (try --help)";;
  esac
done

if [[ "$RESTAGE" == 1 ]]; then stage_build_outputs; fi
[[ -s "$HOST_DIR/$APP.prx" ]] || die "Nothing built yet ($HOST_DIR/$APP.prx missing). Run tools/psplink/run.sh --build-only first."
stage_assets
stage_probe
say "Using prebuilt $APP.prx from $(date -r "$HOST_DIR/$APP.prx" '+%F %T')"
launch_psplink
