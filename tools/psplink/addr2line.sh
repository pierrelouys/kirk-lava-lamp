#!/usr/bin/env bash
# Map crash addresses from kirk-lava-lamp.log to source lines using the staged unstripped ELF.
# The log's EXC lines print "offset 0x...": that is the value to pass here.
#   tools/psplink/addr2line.sh 0x1a2b4 [0x...]
set -euo pipefail
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=tools/psplink/common.sh
source "$SCRIPT_DIR/common.sh"
resolve_pspdev; need_tools psp-addr2line
ELF="$HOST_DIR/$APP.elf"
if [[ ! -s "$ELF" ]]; then ELF="$(find "$BUILD_DIR/app" -maxdepth 3 -type f \( -name '*.elf' -o -name "$APP" \) -print -quit)"; fi
[[ -n "${ELF:-}" && -s "$ELF" ]] || die "No ELF found (build first)."
[[ $# -gt 0 ]] || die "Usage: $0 <offset> [offset...]"
say "ELF: $ELF"
psp-addr2line -f -C -p -e "$ELF" "$@"
