#!/usr/bin/env bash
# Runs KIRK LAVA LAMP on a PSP through PSPLink and leaves you in the live PSPLink shell.
#   tools/psplink/run.sh               build if needed, launch, shell
#   tools/psplink/run.sh --build-only  build and stage only
#   PSPDEV=/path/to/pspdev JOBS=4 PSPLINK_PORT=10000 USBHOSTFS_SUDO=auto
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
ROOT="$(cd -- "$SCRIPT_DIR/../.." && pwd -P)"
MODE="${1:---push}"
PORT="${PSPLINK_PORT:-10000}"
JOBS="${JOBS:-$(nproc 2>/dev/null || getconf _NPROCESSORS_ONLN 2>/dev/null || echo 1)}"
APP="kirk-lava-lamp"
HOST_DIR="${PSPLINK_HOST_DIR:-$ROOT/dist/psplink}"
APP_PRX="$APP.prx"
APP_LOG="$HOST_DIR/$APP.log"

say()  { printf '\033[1;34m[psplink]\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[warn]\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[1;31m[error]\033[0m %s\n' "$*" >&2; exit 1; }

# WSL2 USB/IP helper. Keep attach-psp-wsl.ps1 alongside this script.
# shellcheck source=tools/psplink/wsl-usb.sh
source "$SCRIPT_DIR/wsl-usb.sh"

case "$MODE" in
  --run|--push|--build-only) ;;
  *) die "Usage: $0 [--run|--push|--build-only]" ;;
esac
[[ "$PORT" =~ ^[0-9]{1,5}$ ]] && (( PORT >= 1 && PORT <= 65535 )) || die "Invalid PSPLINK_PORT: $PORT"
[[ "$JOBS" =~ ^[1-9][0-9]*$ ]] || die "Invalid JOBS: $JOBS"

# Resolve PSPDEV without requiring a shell profile edit.
if [[ -z "${PSPDEV:-}" ]]; then
  for candidate in "${HOME:-}/pspdev" "/home/${USER:-}/pspdev" "/usr/local/pspdev" "/opt/pspdev"; do
    if [[ -n "$candidate" && -x "$candidate/bin/psp-gcc" ]]; then
      PSPDEV="$candidate"
      break
    fi
  done
fi
if [[ -z "${PSPDEV:-}" ]]; then
  PSP_TOOL="$(command -v psp-gcc || command -v psp-config || true)"
  if [[ -n "$PSP_TOOL" ]]; then
    PSPDEV="$(cd -- "$(dirname -- "$PSP_TOOL")/.." && pwd -P)"
  fi
fi
if [[ -n "${PSPDEV:-}" && -d "$PSPDEV" ]]; then
  PSPDEV="$(cd -- "$PSPDEV" && pwd -P)"
  export PSPDEV
  export PATH="$PSPDEV/bin:$PATH"
else
  die "Could not find PSPDEV. Set PSPDEV or install it under ~/pspdev, /usr/local/pspdev, or /opt/pspdev."
fi

for tool in cmake psp-gcc psp-prxgen; do
  command -v "$tool" >/dev/null 2>&1 || die "$tool not found. Check PSPDEV=$PSPDEV and PATH."
done

if [[ "$MODE" == "--build-only" || ! -s "$HOST_DIR/$APP_PRX" ]]; then
  say "Building and staging $HOST_DIR (build.sh psplink, -j$JOBS)"
  JOBS="$JOBS" "$ROOT/build.sh" psplink
fi
[[ -s "$HOST_DIR/$APP_PRX" ]] || die "$HOST_DIR/$APP_PRX missing after build."
ls -lh "$HOST_DIR/$APP_PRX"
if [[ "$MODE" == "--build-only" ]]; then
  say "Build-only requested; staged output is $HOST_DIR"
  exit 0
fi

USBHOSTFS="$(command -v usbhostfs_pc || true)"
PSPSH="$(command -v pspsh || true)"
[[ -n "$USBHOSTFS" ]] || die "usbhostfs_pc not found in PSPDEV/bin or PATH."
[[ -n "$PSPSH" ]] || die "pspsh not found in PSPDEV/bin or PATH."
command -v timeout >/dev/null 2>&1 || die "timeout command not found."
command -v tail >/dev/null 2>&1 || die "tail command not found."

if is_wsl; then ensure_wsl_psp_attached; fi

# Resolve the PSP's USBFS node so sudo is requested only when the current
# user cannot open that exact device. This also works for usbipd's WSL device.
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

choose_usbhostfs_privilege() {
  local node=""
  USBHOSTFS_SUDO_ARGS=()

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
    1|yes|true)
      say "USBHOSTFS_SUDO forces sudo for usbhostfs_pc."
      ;;
    0|no|false)
      say "USBHOSTFS_SUDO disables sudo; using current USB permissions."
      return 0
      ;;
    *)
      die "USBHOSTFS_SUDO must be auto, 0, or 1."
      ;;
  esac

  command -v sudo >/dev/null 2>&1 || die "sudo is required for USB access. Install the udev rule with $SCRIPT_DIR/install-udev-rule.sh or run as root."
  sudo -v
  USBHOSTFS_SUDO_ARGS=(sudo)
}

psp_usb_device_node >/dev/null || die "PSP Type-B USB interface 054c:01c9 is not visible to Linux. On WSL, check usbipd attach; otherwise reconnect the PSP in PSPLINK USB mode."
choose_usbhostfs_privilege

HOSTFS_LOG="$HOST_DIR/usbhostfs.log"

say "Starting usbhostfs_pc on port $PORT (host0:/ = $HOST_DIR)"
( cd "$HOST_DIR" && exec "${USBHOSTFS_SUDO_ARGS[@]}" "$USBHOSTFS" -v -b "$PORT" ) >"$HOSTFS_LOG" 2>&1 &
HOSTFS_PID=$!
TAIL_PID=""
cleanup() {
  restore_tty 2>/dev/null || true
  if [[ -n "$TAIL_PID" ]]; then
    kill "$TAIL_PID" 2>/dev/null || true
    wait "$TAIL_PID" 2>/dev/null || true
  fi
  kill "$HOSTFS_PID" 2>/dev/null || true
  wait "$HOSTFS_PID" 2>/dev/null || true
}
trap cleanup EXIT INT TERM
STTY_SAVED="$(stty -g 2>/dev/null || true)"
restore_tty() { [[ -n "${STTY_SAVED:-}" ]] && stty "$STTY_SAVED" 2>/dev/null || stty sane 2>/dev/null || true; }

say "Waiting for PSPLINK; start PSPLINK on the PSP and connect USB."
CONNECTED=0
for _ in $(seq 1 60); do
  if ! kill -0 "$HOSTFS_PID" 2>/dev/null; then
    cat "$HOSTFS_LOG" >&2 || true
    die "usbhostfs_pc exited before PSPLINK connected."
  fi
  if timeout 3 "$PSPSH" -p "$PORT" -e "modlist" >/dev/null 2>&1; then
    CONNECTED=1
    break
  fi
  sleep 1
done
[[ "$CONNECTED" == 1 ]] || {
  cat "$HOSTFS_LOG" >&2 || true
  die "PSPLINK did not answer on port $PORT. Check USB passthrough and the PSPLINK app."
}

# Relative paths (assets/, the log) resolve against the
# PSPLINK shell's working directory, so point it at host0:/ first.
"$PSPSH" -p "$PORT" -e "cd host0:/" >/dev/null 2>&1 || warn "Could not set the PSPLINK working directory to host0:/."
# A copy left over from an earlier run would make ldstart fail.
if "$PSPSH" -p "$PORT" -e "modlist" 2>&1 | grep -q "$APP"; then
  "$PSPSH" -p "$PORT" -e "stopunld $APP" >/dev/null 2>&1 || true
  sleep 1
fi

say "Loading KIRK LAVA LAMP through PSPLINK: host0:/$APP_PRX"
LOAD_OUTPUT="$("$PSPSH" -p "$PORT" -e "ldstart host0:/$APP_PRX" 2>&1 || true)"
printf '%s\n' "$LOAD_OUTPUT"
if grep -qiE '(^|[^[:alpha:]])(error|fail(ed|ure)?)([^[:alpha:]]|$)' <<<"$LOAD_OUTPUT"; then
  "$PSPSH" -p "$PORT" -e "modlist" 2>&1 || true
  die "PSPLINK reported a module load failure. See the output above."
fi

say "Launched. Game log (host0:/$APP.log) streams below; the PSPLINK shell is live under it."
say "Crash: psplink prints the exception here (EPC, registers). Resolve a module offset with tools/psplink/sym.sh <hexoffset>."
say "Useful: help | thlist | modlist | exprint | exit (quits and stops usbhostfs_pc)"
: > "$APP_LOG" 2>/dev/null || true
tail -n +1 -F "$APP_LOG" 2>/dev/null &
TAIL_PID=$!
"$PSPSH" -p "$PORT" || true
