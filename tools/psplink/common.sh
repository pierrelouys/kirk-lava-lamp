#!/usr/bin/env bash
# Shared helpers for run.sh / launch.sh / addr2line.sh (sourced, not executed).
# Needs SCRIPT_DIR (this folder) set by the caller.
ROOT="$(cd -- "$SCRIPT_DIR/../.." && pwd)"
APP="kirk-lava-lamp"
PORT="${PSPLINK_PORT:-10000}"
JOBS="$(nproc)"                                   # always use every core
BUILD_DIR="$ROOT/build-psplink"
HOST_DIR="$ROOT/dist/psplink-$APP"                # becomes host0:/ on the PSP
APP_LOG="$HOST_DIR/$APP.log"

say()  { printf '\033[1;34m[psplink]\033[0m %s\n' "$*"; }
die()  { printf '\033[1;31m[error]\033[0m %s\n' "$*" >&2; exit 1; }
warn() { printf '\033[1;33m[warn]\033[0m %s\n' "$*" >&2; }

# shellcheck source=tools/psplink/wsl-usb.sh
source "$SCRIPT_DIR/wsl-usb.sh"

resolve_pspdev() {
  if [[ -z "${PSPDEV:-}" ]]; then
    for candidate in "${HOME:-}/pspdev" "/home/${USER:-}/pspdev" "/usr/local/pspdev" "/opt/pspdev"; do
      if [[ -n "$candidate" && -x "$candidate/bin/psp-gcc" ]]; then PSPDEV="$candidate"; break; fi
    done
  fi
  if [[ -z "${PSPDEV:-}" ]]; then
    local t; t="$(command -v psp-gcc || command -v psp-config || true)"
    [[ -n "$t" ]] && PSPDEV="$(cd -- "$(dirname -- "$t")/.." && pwd)"
  fi
  if [[ -n "${PSPDEV:-}" && -d "$PSPDEV" ]]; then
    PSPDEV="$(cd -- "$PSPDEV" && pwd)"; export PSPDEV; export PATH="$PSPDEV/bin:$PATH"
  else
    die "Could not find PSPDEV. Looked for \$HOME/pspdev, /home/\$USER/pspdev, /usr/local/pspdev and /opt/pspdev. Set PSPDEV explicitly if it is installed elsewhere."
  fi
}

need_tools() {
  local t
  for t in "$@"; do command -v "$t" >/dev/null 2>&1 || die "$t not found. Check PSPDEV=$PSPDEV and PATH."; done
}

# Writes probe.txt into the staged host dir from --mask/--blobs/--m3dfont options,
# or copies $ROOT/probe.txt, or removes any stale one.
stage_probe() {
  mkdir -p "$HOST_DIR"
  rm -f "$HOST_DIR/probe.txt"
  if [[ -n "${PROBE_MASK:-}${PROBE_BLOBS:-}${PROBE_M3DFONT:-}" ]]; then
    {
      if [[ -n "${PROBE_MASK:-}" ]]; then echo "mask=$PROBE_MASK"; fi
      if [[ -n "${PROBE_BLOBS:-}" ]]; then echo "blobs=$PROBE_BLOBS"; fi
      if [[ -n "${PROBE_M3DFONT:-}" ]]; then echo "font=m3d"; fi
    } > "$HOST_DIR/probe.txt"
    say "probe.txt (from options): $(tr '\n' ' ' < "$HOST_DIR/probe.txt")"
  elif [[ -f "$ROOT/probe.txt" ]]; then
    cp "$ROOT/probe.txt" "$HOST_DIR/probe.txt"
    say "probe.txt (from project root): $(grep -v '^#' "$HOST_DIR/probe.txt" | tr '\n' ' ')"
  fi
}

stage_assets() {
  if [[ ! -d "$ROOT/assets/models" ]]; then
    command -v python3 >/dev/null 2>&1 || die "assets/ is missing and python3 is not available to generate it."
    say "Generating assets (tools/gen_assets.py)"; python3 "$ROOT/tools/gen_assets.py" >/dev/null
  fi
  mkdir -p "$HOST_DIR"
  rm -rf "$HOST_DIR/assets"; cp -r "$ROOT/assets" "$HOST_DIR/assets"
}

# Incremental PSPLink-only build (no wipe, no standalone EBOOT).
build_psplink() {
  resolve_pspdev
  need_tools psp-gcc psp-prxgen psp-build-exports psp-fixup-imports mksfoex pack-pbp xxd cmake
  if [[ "${CLEAN:-0}" == 1 ]]; then say "Clean build requested"; rm -rf "$BUILD_DIR"; fi
  if [[ ! -f "$BUILD_DIR/CMakeCache.txt" ]]; then
    say "Configuring ($BUILD_DIR)"
    cmake -S "$ROOT" -B "$BUILD_DIR" -DCMAKE_TOOLCHAIN_FILE="$PSPDEV/psp/share/pspdev.cmake" -DBUILD_PSPLINK=ON "${CMAKE_EXTRA[@]}"
  fi
  say "Building with $JOBS jobs"
  cmake --build "$BUILD_DIR" --parallel "$JOBS"
}

# Copies the freshly built PRX + helper PRX (+ unstripped ELF) next to the assets.
stage_build_outputs() {
  local app_prx kcall_prx app_elf
  app_prx="$(find "$BUILD_DIR/app" -maxdepth 3 -type f -name '*.prx' -print -quit)"
  kcall_prx="$BUILD_DIR/kernel/kcall.prx"
  [[ -n "$app_prx" && -s "$app_prx" ]] || die "App PRX not found under $BUILD_DIR/app. Inspect the build output above."
  [[ -s "$kcall_prx" ]] || die "kernel/kcall.prx was not produced."
  mkdir -p "$HOST_DIR"
  cp "$app_prx" "$HOST_DIR/$APP.prx"
  cp "$kcall_prx" "$HOST_DIR/kcall.prx"
  app_elf="$(find "$BUILD_DIR/app" -maxdepth 3 -type f \( -name '*.elf' -o -name "$APP" \) -print -quit)"
  if [[ -n "$app_elf" && -s "$app_elf" ]]; then cp "$app_elf" "$HOST_DIR/$APP.elf"; else warn "No unstripped ELF found; crash addresses cannot be symbolized."; fi
}

# Starts usbhostfs_pc, waits for PSPLink, ldstart's the PRX, follows the app log.
launch_psplink() {
  resolve_pspdev
  need_tools usbhostfs_pc pspsh timeout
  [[ -s "$HOST_DIR/$APP.prx" ]] || die "$HOST_DIR/$APP.prx not found. Build first: tools/psplink/run.sh --build-only"
  local USBHOSTFS PSPSH; USBHOSTFS="$(command -v usbhostfs_pc)"; PSPSH="$(command -v pspsh)"
  if is_wsl; then ensure_wsl_psp_attached; fi

  local HOSTFS_LOG="$HOST_DIR/usbhostfs.log"
  touch "$APP_LOG"
  local LOG_START_LINE=$(( $(wc -l < "$APP_LOG") + 1 ))
  local SUDO=()
  if [[ "$(uname -s)" == Linux && "${EUID:-$(id -u)}" -ne 0 && "${USBHOSTFS_SUDO:-1}" != 0 ]]; then
    command -v sudo >/dev/null 2>&1 || die "sudo is needed to access USB (or set USBHOSTFS_SUDO=0 if your udev rules allow it)."
    sudo -v; SUDO=(sudo)
  fi

  say "Starting usbhostfs_pc on port $PORT (host0:/ = $HOST_DIR)"
  ( cd "$HOST_DIR" && exec "${SUDO[@]}" "$USBHOSTFS" -v -b "$PORT" ) >"$HOSTFS_LOG" 2>&1 &
  HOSTFS_PID=$!
  LOG_TAIL_PID=""
  trap '_psplink_cleanup' EXIT INT TERM

  say "Waiting for PSPLink on port $PORT; start PSPLink on the PSP and connect USB."
  local connected=0 _
  for _ in $(seq 1 60); do
    if ! kill -0 "$HOSTFS_PID" 2>/dev/null; then cat "$HOSTFS_LOG" >&2 || true; die "usbhostfs_pc exited before PSPLink connected."; fi
    if timeout 3 "$PSPSH" -p "$PORT" -e "modlist" >/dev/null 2>&1; then connected=1; break; fi
    sleep 1
  done
  [[ "$connected" == 1 ]] || { cat "$HOSTFS_LOG" >&2 || true; die "PSPLink did not answer on port $PORT. Check USB passthrough and the PSPLink app."; }

  # A copy from an earlier run may still be loaded (e.g. after HOME): stop and unload it first (best effort).
  if "$PSPSH" -p "$PORT" -e "modlist" 2>&1 | grep -q "$APP"; then
    say "Previous $APP is still loaded; stopping and unloading it first"
    "$PSPSH" -p "$PORT" -e "stopunld $APP" >/dev/null 2>&1 || true
    sleep 1
  fi

  say "Loading user PRX: host0:/$APP.prx"
  local out mods; out="$("$PSPSH" -p "$PORT" -e "ldstart host0:/$APP.prx" 2>&1 || true)"
  printf '%s\n' "$out"
  # Judge success by what is actually loaded, not by words in the load output (PSPLink prints
  # status text that can contain "error"/"fail" even when the module started fine).
  mods="$("$PSPSH" -p "$PORT" -e "modlist" 2>&1 || true)"
  if grep -q "$APP" <<<"$mods"; then
    if grep -qiE '(^|[^a-z])(error|fail(ed)?)([^a-z]|$)' <<<"$out"; then
      warn "ldstart output mentioned an error, but $APP is in the module list, so it is running. Check the log below."
    fi
  else
    printf '%s\n' "$mods"
    die "$APP is not in PSPLink's module list after ldstart: the load really failed. See the ldstart output above."
  fi

  say "App launched. Log: $APP_LOG  (host0:/$APP.log).  EXCEPTION/WATCHDOG lines are highlighted."
  ( tail -n "+$LOG_START_LINE" -F "$APP_LOG" 2>/dev/null | \
      sed -u -e '/EXCEPTION\|EXC:\|WATCHDOG/s/.*/\x1b[1;31m&\x1b[0m/' \
             -e '/DIAG:\|TEXT:/s/.*/\x1b[0;36m&\x1b[0m/' ) &
  LOG_TAIL_PID=$!
  say "Leave this terminal open to keep hostfs available. Press HOME on the PSP, then Ctrl-C here."
  say "Live PSPLink prompt in another terminal: pspsh -p $PORT"
  while kill -0 "$HOSTFS_PID" 2>/dev/null; do sleep 1; done
}

_psplink_cleanup() {
  if [[ -n "${LOG_TAIL_PID:-}" ]]; then kill "$LOG_TAIL_PID" 2>/dev/null || true; wait "$LOG_TAIL_PID" 2>/dev/null || true; fi
  if [[ -n "${HOSTFS_PID:-}" ]]; then kill "$HOSTFS_PID" 2>/dev/null || true; wait "$HOSTFS_PID" 2>/dev/null || true; fi
}

# Shared option parser for the probe switches (see probe.txt.example for the bit meanings).
# usage: parse_probe_opt "$@"   -> sets PROBE_* and REST (array of the remaining args)
parse_probe_opt() {
  REST=()
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --mask)    PROBE_MASK="${2:?--mask needs a value like 0x02}"; shift 2;;
      --blobs)   PROBE_BLOBS="${2:?--blobs needs 1..9}"; shift 2;;
      --m3dfont) PROBE_M3DFONT=1; shift;;
      *) REST+=("$1"); shift;;
    esac
  done
}
