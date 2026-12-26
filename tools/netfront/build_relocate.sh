#!/bin/sh
# build_relocate.sh PSPDECOMPILER_DIR  ->  tools/relocate (host tool)
set -eu
T=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
D=$1
cc -O2 -w -I"$D" -o "$T/relocate" "$T/relocate.c" "$D/prx.c" "$D/relocs.c" "$D/utils.c" "$D/alloc.c" "$D/hash.c" "$D/module.c" "$D/nids.c" "$D/lists.c" -lexpat
