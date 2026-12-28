#!/bin/bash
# Experimental graphics diagnostic; headless.flag selects the previous mode.
ROOT="$(cd "$(dirname "$0")" && pwd)/pocket-native-gc"
cd "$ROOT" || exit 1
mkdir -p logs
exec >logs/runtime.log 2>&1
set -x
echo "Pocket Native GC v0.0.11-dev8 GX Draw Submission Optimization — Unlimited Play"
uname -a
cat /etc/os-release
free -m
ls -l /dev/dri /dev/mali0
if [ -d /sys/module/panfrost ]; then echo panfrost; elif [ -e /dev/mali0 ]; then echo libmali; fi
printf 'Wayland=%s DISPLAY_WIDTH=%s DISPLAY_HEIGHT=%s SDL_AUDIODRIVER=%s\n' "${WAYLAND_DISPLAY:-unset}" "${DISPLAY_WIDTH:-unset}" "${DISPLAY_HEIGHT:-unset}" "${SDL_AUDIODRIVER:-unset}"
unset SDL_VIDEODRIVER
ISO="$ROOT/Resident Evil Zero Disc1.iso"
[ -f "$ISO" ] || { echo "ISO missing: $ISO"; exit 1; }
chmod +x bin/gcbe bin/gc-headless-gcbe bin/pocket-native-gc
if [ ! -f headless.flag ]; then
  mkdir -p saves cache logs/captures
  captures="$(mktemp -d "$ROOT/logs/captures/run-XXXXXX")" || exit 1
  ldd bin/pocket-native-gc
  export GCRT_VERBOSE=1
  unset PNGC_ASYNC_SHADERS PNGC_DISPLAY_PROBE PNGC_XFB_PROBE PNGC_XFB_RAM PNGC_FORCE_PRESENT
  unset PNGC_HALF_EFB PNGC_BASELINE_PERF PNGC_NO_SHADER_PREBUILD PNGC_PREBUILD_PROBE PNGC_NO_LINK_REPLAY PNGC_LEGACY_FIFO PNGC_FIFO_PROBE GCRT_GX_INLINE GCRT_GL_INLINE GCRT_GX_EAGER GCRT_COPY_SYNC GCRT_SYNC_LIVE
  # Settings are data, never sourced as shell commands. Legacy flags are defaults before the first menu save.
  export PNGC_MENU_CONFIG="$ROOT/performance.cfg"
  unset PNGC_MENU_GOVERNOR PNGC_MENU_PROFILE PNGC_MENU_PROBE
  if [ -f "$PNGC_MENU_CONFIG" ]; then
    grep -qx 'half=1' "$PNGC_MENU_CONFIG" && export PNGC_HALF_EFB=1
    grep -qx 'governor=1' "$PNGC_MENU_CONFIG" && export PNGC_MENU_GOVERNOR=1
    grep -qx 'profile=1' "$PNGC_MENU_CONFIG" && export PNGC_MENU_PROFILE=1
  else
    [ ! -f half-efb.flag ] || export PNGC_HALF_EFB=1
    [ ! -f stock-performance.flag ] || export PNGC_MENU_GOVERNOR=1
    [ ! -f profile-gameplay.flag ] || export PNGC_MENU_PROFILE=1
  fi
  # dev3 async poke is retired; stale flags cannot re-enable it.
  unset PNGC_ASYNC_EFB_POKE PNGC_FULL_DEPTH_READBACK PNGC_LATE_GL_SEGMENTS PNGC_EARLY_GL_SEGMENTS PNGC_LEGACY_DEPTH_POINT PNGC_NO_AUTO_CPU_PROFILE
  [ ! -f async-efb-poke.flag ] || echo "Ignoring retired async-efb-poke.flag"
  [ ! -f full-depth-readback.flag ] || export PNGC_FULL_DEPTH_READBACK=1
  [ ! -f late-gl-segments.flag ] || export PNGC_LATE_GL_SEGMENTS=1
  [ ! -f early-gl-segments.flag ] || export PNGC_EARLY_GL_SEGMENTS=1
  [ ! -f legacy-depth-point.flag ] || export PNGC_LEGACY_DEPTH_POINT=1
  [ ! -f no-auto-cpu-profile.flag ] || export PNGC_NO_AUTO_CPU_PROFILE=1
  unset PNGC_LEGACY_GX_WORKER PNGC_LEGACY_PSQ PNGC_LEGACY_DRAW_SUBMIT
  [ ! -f legacy-gx-worker.flag ] || export PNGC_LEGACY_GX_WORKER=1
  [ ! -f legacy-psq.flag ] || export PNGC_LEGACY_PSQ=1
  [ ! -f legacy-draw-submit.flag ] || export PNGC_LEGACY_DRAW_SUBMIT=1
  [ ! -f baseline-perf.flag ] || export PNGC_BASELINE_PERF=1
  [ ! -f no-shader-prebuild.flag ] || export PNGC_NO_SHADER_PREBUILD=1
  [ ! -f no-link-replay.flag ] || export PNGC_NO_LINK_REPLAY=1
  [ ! -f legacy-fifo.flag ] || export PNGC_LEGACY_FIFO=1
  [ ! -f fifo-probe.flag ] || export PNGC_DISPLAY_PROBE=1 PNGC_FIFO_PROBE=1
  [ ! -f force-present.flag ] || export PNGC_FORCE_PRESENT=1
  [ ! -f xfb-ram.flag ] || export PNGC_XFB_RAM=1
  [ ! -f gx-inline.flag ] || export GCRT_GX_INLINE=1
  [ ! -f gl-inline.flag ] || export GCRT_GL_INLINE=1
  [ ! -f gx-eager.flag ] || export GCRT_GX_EAGER=1
  [ ! -f copy-sync.flag ] || export GCRT_COPY_SYNC=1
  [ ! -f sync-live.flag ] || export GCRT_SYNC_LIVE=1
  [ ! -f async-shaders.flag ] || export PNGC_ASYNC_SHADERS=1
  capture_every=1800
  [ ! -f baseline-perf.flag ] && [ ! -f capture.flag ] || capture_every=600
  args=(--capture "$captures" --capture-every "$capture_every")
  timed_profile=0
  if [ -f profile.flag ]; then
    args+=(--profile-from 5)
    timed_profile=1
  fi
  if [ -n "${PNGC_MENU_PROFILE:-}" ]; then
    profile_start=90
    if [ -r profile-start.txt ]; then
      IFS= read -r candidate < profile-start.txt
      [[ "$candidate" =~ ^[0-9]{1,3}$ ]] && (( 10#$candidate < 240 )) && profile_start="$candidate"
    fi
    args+=(--profile-from "$profile_start")
    timed_profile=1
  fi
  [ ! -f windowed.flag ] || args+=(--windowed)
  [ ! -f display-probe.flag ] || export PNGC_DISPLAY_PROBE=1
  [ ! -f xfb-probe.flag ] || export PNGC_DISPLAY_PROBE=1 PNGC_XFB_PROBE=1
  if [ -r bin/hardware.sh ]; then
    source bin/hardware.sh
    trap hardware_cleanup EXIT
    trap 'exit 130' INT
    trap 'exit 143' TERM
    hardware_start
  fi
  # Normal gameplay is unlimited; only explicitly requested timed profiles stop.
  if [ "$timed_profile" -eq 1 ]; then
    echo "Gameplay timer: diagnostic profile only (240 seconds; watchdog 600 seconds)"
    timeout -k 5 600 bin/pocket-native-gc "$ISO" "$ROOT/saves" "$ROOT/cache" --seconds 240 "${args[@]}"
    rc=$?
  else
    echo "Gameplay timer: disabled (unlimited)"
    bin/pocket-native-gc "$ISO" "$ROOT/saves" "$ROOT/cache" "${args[@]}"
    rc=$?
  fi
  echo "Graphics exit: $rc"
  exit "$rc"
fi
ldd bin/gcbe
ldd bin/gc-headless-gcbe
timeout 180 bin/gcbe --disc "$ISO" --out re-zero.gcbe || exit $?
GCBE_BLOB="$ROOT/re-zero.gcbe" timeout 150 bin/gc-headless-gcbe "$ISO" 120
