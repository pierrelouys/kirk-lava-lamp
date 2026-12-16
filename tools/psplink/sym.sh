#!/usr/bin/env bash
# Resolve module offsets (EPC / RA minus the module base psplink prints) to function and line in the unstripped ELF.
#   tools/psplink/sym.sh 0x1a2b3c 0x1a2b40
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd -P)"
ELF="${KLL_ELF:-$(ls -t "$ROOT"/dist/psplink/*.elf 2>/dev/null | head -n1)}"
[[ -f "$ELF" ]] || { echo "no ELF at $ELF (run run.sh --build-only)"; exit 1; }
for a in "$@"; do printf '%s  ' "$a"; psp-addr2line -f -C -e "$ELF" "$a" | paste -sd' '; done
