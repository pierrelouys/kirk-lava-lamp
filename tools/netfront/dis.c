#include <stdio.h>
#include <stdlib.h>
#include "allegrex.h"
int main(int argc,char**argv){FILE*f=fopen(argv[1],"rb");unsigned off=strtoul(argv[2],0,0),va=strtoul(argv[3],0,0),n=strtoul(argv[4],0,0),i,w;
fseek(f,off,SEEK_SET);for(i=0;i<n/4&&fread(&w,4,1,f)==1;i++)printf("%x %s\n",va+i*4,allegrex_disassemble(w,va+i*4,0));return 0;}
