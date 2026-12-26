TARGET = xpd_extract
OBJS = main.o
BUILD_PRX = 1
PSP_FW_VERSION = 371
CFLAGS = -Os -G0 -Wall -ffreestanding -fno-builtin -fno-tree-loop-distribute-patterns \
         -fno-asynchronous-unwind-tables
# no crt0 or C library: main.c supplies module_start itself
LDFLAGS = -nostartfiles -nostdlib -Wl,-e,module_start
LIBS = -lpspdisplay -lpspuser -lgcc
EXTRA_TARGETS = EBOOT.PBP
PSP_EBOOT_TITLE = Installer
ifneq ($(wildcard ICON0.PNG),)
PSP_EBOOT_ICON = ICON0.PNG
endif
PSPSDK = $(shell psp-config --pspsdk-path)
include $(PSPSDK)/lib/build.mak

main.o: font.h inflate.h
