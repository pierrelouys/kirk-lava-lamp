#!/usr/bin/env bash
# Runs KIRK LAVA LAMP on a PSP through PSPLink.
#   1. runs ./build.sh psplink if dist/psplink/kirk-lava-lamp.prx does not exist yet
#   2. attaches the PSP over USB with PowerShell/usbipd-win (WSL only, only if not already visible)
#   3. starts usbhostfs_pc (with sudo only if the USB device is not accessible without it)
#   4. loads and starts the PRX
# Keep this terminal open; Ctrl-C stops usbhostfs_pc.
#   environment: PSPLINK_PORT=10000  PSPDEV=...  USBHOSTFS_SUDO=auto|0|1
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd -- "$SCRIPT_DIR/../.." && pwd)"
APP="kirk-lava-lamp"
OUT="$ROOT/dist/psplink"
PORT="${PSPLINK_PORT:-10000}"

say()  { printf '\033[1;34m[psplink]\033[0m %s\n' "$*"; }
die()  { printf '\033[1;31m[error]\033[0m %s\n' "$*" >&2; exit 1; }
warn() { printf '\033[1;33m[warn]\033[0m %s\n' "$*" >&2; }

# shellcheck source=tools/psplink/wsl-usb.sh
source "$SCRIPT_DIR/wsl-usb.sh"

if [[ -z "${PSPDEV:-}" ]]; then
  for c in "$HOME/pspdev" /usr/local/pspdev /opt/pspdev; do
    [[ -x "$c/bin/psp-gcc" ]] && { PSPDEV="$c"; break; }
  done
fi
[[ -n "${PSPDEV:-}" && -d "$PSPDEV" ]] || die "PSPDEV not found. Install the PSP toolchain or export PSPDEV."
export PSPDEV PATH="$PSPDEV/bin:$PATH"

# 1) build only if there is no prx yet
[[ -s "$OUT/$APP.prx" ]] || "$ROOT/build.sh" psplink
[[ -s "$OUT/$APP.prx" ]] || die "$OUT/$APP.prx missing after build."

for t in usbhostfs_pc pspsh timeout; do
  command -v "$t" >/dev/null 2>&1 || die "$t not found (PSPDEV=$PSPDEV)."
done
USBHOSTFS="$(command -v usbhostfs_pc)"     # full path: sudo does not inherit PATH

# 2) USB attach through PowerShell, only on WSL and only if the PSP is not visible yet
if is_wsl; then ensure_wsl_psp_attached; fi

# 3) sudo only if the PSP's USB node is not readable and writable by this user.
#    USBHOSTFS_SUDO=auto (default) | 0 (never) | 1 (always)
psp_usb_device_node() {
  local sysfs_root="${PSP_USB_SYSFS_ROOT:-/sys/bus/usb/devices}"
  local device_root="${PSP_USB_DEVICE_ROOT:-/dev/bus/usb}"
  local dev vendor product busnum devnum node
  [[ -d "$sysfs_root" ]] || return 1
  for dev in "$sysfs_root"/*; do
    [[ -r "$dev/idVendor" && -r "$dev/idProduct" ]] || continue
    vendor="$(tr '[:upper:]' '[:lower:]' < "$dev/idVendor" | tr -d '[:space:]')"
    product="$(tr '[:upper:]' '[:lower:]' < "$dev/idProduct" | tr -d '[:space:]')"
    [[ "$vendor:$product" == "054c:01c9" ]] || continue
    busnum="$(cat "$dev/busnum" 2>/dev/null || true)"
    devnum="$(cat "$dev/devnum" 2>/dev/null || true)"
    [[ "$busnum" =~ ^[0-9]+$ && "$devnum" =~ ^[0-9]+$ ]] || continue
    node="$(printf '%s/%03d/%03d' "$device_root" "$((10#$busnum))" "$((10#$devnum))")"
    [[ -e "$node" ]] && { printf '%s\n' "$node"; return 0; }
  done
  return 1
}

SUDO=()
choose_usbhostfs_privilege() {
  local node=""
  if [[ "${EUID:-$(id -u)}" -eq 0 ]]; then
    say "Already running as root; usbhostfs_pc does not need sudo."
    return 0
  fi
  case "${USBHOSTFS_SUDO:-auto}" in
    auto)
      node="$(psp_usb_device_node || true)"
      [[ -n "$node" ]] || die "PSP USB device 054c:01c9 is not visible in Linux USBFS; cannot start usbhostfs_pc."
      if [[ -r "$node" && -w "$node" ]]; then
        say "PSP USB node $node is accessible; no sudo needed."
        return 0
      fi
      say "PSP USB node $node is not accessible to this user; requesting sudo for usbhostfs_pc."
      ;;
    1|yes|true) say "USBHOSTFS_SUDO forces sudo for usbhostfs_pc." ;;
    0|no|false) say "USBHOSTFS_SUDO disables sudo; using current USB permissions."; return 0 ;;
    *) die "USBHOSTFS_SUDO must be auto, 0, or 1." ;;
  esac
  command -v sudo >/dev/null 2>&1 || die "sudo is required for USB access. Install the udev rule with $SCRIPT_DIR/install-udev-rule.sh or run as root."
  sudo -v
  SUDO=(sudo)
}
psp_usb_device_node >/dev/null || die "PSP Type-B USB interface 054c:01c9 is not visible to Linux. On WSL, check usbipd attach; otherwise reconnect the PSP in PSPLink USB mode."
choose_usbhostfs_privilege

HOSTFS_LOG="$(mktemp)"
say "Starting usbhostfs_pc on port $PORT (host0:/ = $OUT)"
( cd "$OUT" && exec "${SUDO[@]}" "$USBHOSTFS" -v -b "$PORT" ) >"$HOSTFS_LOG" 2>&1 &
HOSTFS_PID=$!
trap 'kill "$HOSTFS_PID" 2>/dev/null || true; wait "$HOSTFS_PID" 2>/dev/null || true; rm -f "$HOSTFS_LOG"' EXIT INT TERM

say "Waiting for PSPLink on port $PORT; start PSPLink on the PSP and connect USB."
connected=0
for _ in $(seq 1 60); do
  kill -0 "$HOSTFS_PID" 2>/dev/null || { cat "$HOSTFS_LOG" >&2; die "usbhostfs_pc exited before PSPLink connected."; }
  if timeout 3 pspsh -p "$PORT" -e "modlist" >/dev/null 2>&1; then connected=1; break; fi
  sleep 1
done
[[ "$connected" == 1 ]] || { cat "$HOSTFS_LOG" >&2; die "PSPLink did not answer on port $PORT."; }

# 4) load and start (unload a copy left over from an earlier run first)
if pspsh -p "$PORT" -e "modlist" 2>&1 | grep -q "$APP"; then
  pspsh -p "$PORT" -e "stopunld $APP" >/dev/null 2>&1 || true
  sleep 1
fi
say "ldstart host0:/$APP.prx"
pspsh -p "$PORT" -e "ldstart host0:/$APP.prx" 2>&1 || true
pspsh -p "$PORT" -e "modlist" 2>&1 | grep -q "$APP" || die "$APP is not loaded after ldstart."

say "Running. Press HOME on the PSP, then Ctrl-C here."
while kill -0 "$HOSTFS_PID" 2>/dev/null; do sleep 1; done
