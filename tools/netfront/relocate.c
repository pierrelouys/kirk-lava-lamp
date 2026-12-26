/* relocate IN.PRX OUT: write IN with its relocations applied (module base 0),
 * using pspdecompiler's loader. Build: tools/build_relocate.sh <pspdecompiler dir> */
#include <stdio.h>
#include "prx.h"

int main(int argc, char **argv)
{
    struct prx *p;
    FILE *f;
    if (argc != 3 || (p = prx_load(argv[1])) == NULL)
        return 1;
    f = fopen(argv[2], "wb");
    if (f == NULL || fwrite(p->data, 1, p->size, f) != p->size)
        return 1;
    return fclose(f) != 0;
}
