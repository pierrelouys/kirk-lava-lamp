# PSPLink workflow

`run.sh` (or `run.ps1` on Windows) loads `KIRK-LAVA-LAMP/kirk-lava-lamp.prx` on a PSP running PSPLink.

## When elevation is asked for

- **Linux/WSL, sudo:** only if the current user cannot read and write the PSP's USB node. Run `./tools/psplink/install-udev-rule.sh` once to never need it. Override with `USBHOSTFS_SUDO=0` (never) or `1` (always).
- **Windows, UAC (WSL2):** only for the first-time `usbipd bind`, when Windows reports the PSP as `Not shared`. Attaching to WSL and already-shared devices run unelevated.
