#!/bin/bash
# Graphics diagnostic; create headless.flag to use the previous diagnostic.
ROOT="$(cd "$(dirname "$0")" && pwd)/pocket-native-gc"
cd "$ROOT" || exit 1
mkdir -p logs
exec >logs/runtime.log 2>&1
set -x
uname -a
cat /etc/os-release
free -m
ls -l /dev/dri /dev/mali0
if [ -d /sys/module/panfrost ]; then echo panfrost; elif [ -e /dev/mali0 ]; then echo libmali; fi
unset SDL_VIDEODRIVER
ISO="$ROOT/Resident Evil Zero Disc1.iso"
[ -f "$ISO" ] || { echo "ISO missing: $ISO"; exit 1; }
chmod +x bin/gcbe bin/gc-headless-gcbe bin/pocket-native-gc
if [ ! -f headless.flag ]; then
  mkdir -p saves cache logs/captures
  ldd bin/pocket-native-gc
  export GCRT_VERBOSE=1
  bin/pocket-native-gc "$ISO" "$ROOT/saves" "$ROOT/cache" --seconds 120 --capture "$ROOT/logs/captures" --capture-every 600
  rc=$?
  echo "Graphics exit: $rc"
  exit "$rc"
fi
ldd bin/gcbe
ldd bin/gc-headless-gcbe
timeout 180 bin/gcbe --disc "$ISO" --out re-zero.gcbe || exit $?
GCBE_BLOB="$ROOT/re-zero.gcbe" timeout 150 bin/gc-headless-gcbe "$ISO" 120
