#!/usr/bin/env bash
# Runs KIRK LAVA LAMP on a PSP through PSPLink.
#   1. runs ./build.sh if KIRK-LAVA-LAMP/kirk-lava-lamp.prx does not exist yet
#   2. attaches the PSP over USB with PowerShell/usbipd-win (WSL only, only if not already visible)
#   3. starts usbhostfs_pc (with sudo only if the USB device is not accessible without it)
#   4. loads and starts the PRX
# Keep this terminal open; Ctrl-C stops usbhostfs_pc.
#   environment: PSPLINK_PORT=10000  PSPDEV=...
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd -- "$SCRIPT_DIR/../.." && pwd)"
APP="kirk-lava-lamp"
OUT="$ROOT/KIRK-LAVA-LAMP"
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
[[ -s "$OUT/$APP.prx" ]] || "$ROOT/build.sh"
[[ -s "$OUT/$APP.prx" ]] || die "$OUT/$APP.prx missing after build."

for t in usbhostfs_pc pspsh timeout; do
  command -v "$t" >/dev/null 2>&1 || die "$t not found (PSPDEV=$PSPDEV)."
done
USBHOSTFS="$(command -v usbhostfs_pc)"     # full path: sudo does not inherit PATH

# 2) USB attach through PowerShell, only on WSL and only if the PSP is not visible yet
if is_wsl; then ensure_wsl_psp_attached; fi

# 3) sudo only if the PSP's USB node is not writable by this user
need_sudo() {
  [[ "$(id -u)" -ne 0 ]] || return 1
  local d bus dev node
  for d in /sys/bus/usb/devices/*; do
    [[ -r "$d/idVendor" && -r "$d/idProduct" ]] || continue
    [[ "$(cat "$d/idVendor")$(cat "$d/idProduct")" == "054c01c9" ]] || continue
    bus="$(cat "$d/busnum")"; dev="$(cat "$d/devnum")"
    node="$(printf '/dev/bus/usb/%03d/%03d' "$bus" "$dev")"
    [[ -w "$node" ]] && return 1 || return 0
  done
  return 0
}
SUDO=()
if need_sudo; then
  command -v sudo >/dev/null 2>&1 || die "The PSP USB device needs root and sudo is not installed."
  sudo -v
  SUDO=(sudo)
fi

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
