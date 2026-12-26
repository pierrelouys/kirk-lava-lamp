# Firmware reading tools (host only)

1. Unpack pspdecompiler into DIR and run `make -j"$(nproc)"` there.
2. `sh build_relocate.sh DIR`, then `./relocate LIBWWW.PRX /tmp/LIBWWW.rel`.
3. `cc -O2 -w -IDIR dis.c DIR/allegrex.c -o dis`
4. `tb.py` lists script methods and properties and marks the stubs.
   `an.py` is the shared disassembly helper.

The scripts expect to work under /home/claude/w (edit the paths in `an.py` and `tb.py`).
Inputs not included here: enc.zip and pspdecompiler.
