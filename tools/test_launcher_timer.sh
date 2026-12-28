#!/bin/bash
set -euo pipefail
base="$(mktemp -d)"
trap 'rm -rf "$base"' EXIT
mkdir -p "$base/pocket-native-gc/bin" "$base/mock"
cp "launcher/Pocket Native GC.sh" "$base/launch.sh"
root="$base/pocket-native-gc"
# Dummy zero-byte file satisfies the launcher path check; no actual game data.
touch "$root/Resident Evil Zero Disc1.iso" "$root/bin/gcbe" "$root/bin/gc-headless-gcbe"
cat > "$root/bin/pocket-native-gc" <<'MOCK'
#!/bin/bash
printf '%s\n' "$@" > "$MOCK_ARGS"
printf '%s\n' "${PNGC_ASYNC_EFB_POKE-unset}" "${PNGC_FULL_DEPTH_READBACK-unset}" "${PNGC_LATE_GL_SEGMENTS-unset}" > "$MOCK_ENV"
printf '%s\n' "${PNGC_EARLY_GL_SEGMENTS-unset}" "${PNGC_LEGACY_DEPTH_POINT-unset}" "${PNGC_NO_AUTO_CPU_PROFILE-unset}" > "$MOCK_DEV6"
printf '%s\n' "${PNGC_LEGACY_GX_WORKER-unset}" "${PNGC_LEGACY_PSQ-unset}" > "$MOCK_DEV7"
printf '%s\n' "${PNGC_LEGACY_DRAW_SUBMIT-unset}" > "$MOCK_DEV8"
MOCK
cat > "$base/mock/timeout" <<'MOCK'
#!/bin/bash
printf '%s\n' "$@" > "$MOCK_TIMEOUT"
[[ "$1" == -k && "$2" == 5 && "$3" == 600 ]] || exit 8
shift 3
exec "$@"
MOCK
chmod +x "$base/mock/timeout" "$root/bin/pocket-native-gc"
export PATH="$base/mock:$PATH" MOCK_ARGS="$base/args" MOCK_TIMEOUT="$base/timeout" MOCK_ENV="$base/env" MOCK_DEV6="$base/dev6" MOCK_DEV7="$base/dev7" MOCK_DEV8="$base/dev8"
run() { rm -f "$MOCK_ARGS" "$MOCK_TIMEOUT"; bash "$base/launch.sh"; [[ -s "$MOCK_ARGS" ]]; }
run
! grep -qx -- --seconds "$MOCK_ARGS"
[[ ! -e "$MOCK_TIMEOUT" ]]
grep -F 'Gameplay timer: disabled (unlimited)' "$root/logs/runtime.log"
printf 'profile=1\n' > "$root/performance.cfg"
run
grep -qx -- --seconds "$MOCK_ARGS"
grep -qx 240 "$MOCK_ARGS"
grep -qx -- --profile-from "$MOCK_ARGS"
grep -qx 90 "$MOCK_ARGS"
grep -qx 600 "$MOCK_TIMEOUT"
printf 'profile=0\n' > "$root/performance.cfg"
run
! grep -qx -- --seconds "$MOCK_ARGS"
[[ ! -e "$MOCK_TIMEOUT" ]]
touch "$root/profile.flag"
run
grep -qx -- --seconds "$MOCK_ARGS"
grep -qx -- --profile-from "$MOCK_ARGS"
grep -qx 5 "$MOCK_ARGS"
grep -qx 600 "$MOCK_TIMEOUT"
# A stale flag and inherited environment cannot enable the retired async path.
rm -f "$root/profile.flag"
touch "$root/async-efb-poke.flag"
export PNGC_ASYNC_EFB_POKE=1 PNGC_FULL_DEPTH_READBACK=1 PNGC_LATE_GL_SEGMENTS=1
run
[[ "$(cat "$MOCK_ENV")" == $'unset\nunset\nunset' ]]
grep -F 'Ignoring retired async-efb-poke.flag' "$root/logs/runtime.log"
touch "$root/full-depth-readback.flag"
run
[[ "$(cat "$MOCK_ENV")" == $'unset\n1\nunset' ]]
rm -f "$root/full-depth-readback.flag"
touch "$root/late-gl-segments.flag"
run
[[ "$(cat "$MOCK_ENV")" == $'unset\nunset\n1' ]]
rm -f "$root/late-gl-segments.flag"
run
[[ "$(cat "$MOCK_ENV")" == $'unset\nunset\nunset' ]]
export PNGC_EARLY_GL_SEGMENTS=1 PNGC_LEGACY_DEPTH_POINT=1 PNGC_NO_AUTO_CPU_PROFILE=1
run
[[ "$(cat "$MOCK_DEV6")" == $'unset\nunset\nunset' ]]
touch "$root/early-gl-segments.flag" "$root/legacy-depth-point.flag" "$root/no-auto-cpu-profile.flag"
run
[[ "$(cat "$MOCK_DEV6")" == $'1\n1\n1' ]]
! grep -qx -- --seconds "$MOCK_ARGS"
echo "Dev6 launcher: PASS (comparison flags isolated, no timer)"
echo "Pipeline launcher: PASS (isolated late segments comparison)"
echo "Depth launcher: PASS (async retired, comparison flag isolated)"
echo "Launcher timer: PASS (normal unlimited, menu profile, menu off, legacy profile)"
# dev7 comparison flags are independent and default to optimized worker/PSQ.
export PNGC_LEGACY_GX_WORKER=1 PNGC_LEGACY_PSQ=1
run
[[ "$(cat "$MOCK_DEV7")" == $'unset\nunset' ]]
touch "$root/legacy-gx-worker.flag"
run
[[ "$(cat "$MOCK_DEV7")" == $'1\nunset' ]]
rm "$root/legacy-gx-worker.flag"
touch "$root/legacy-psq.flag"
run
[[ "$(cat "$MOCK_DEV7")" == $'unset\n1' ]]
rm "$root/legacy-psq.flag"
run
[[ "$(cat "$MOCK_DEV7")" == $'unset\nunset' ]]
! grep -qx -- --seconds "$MOCK_ARGS"
echo "Dev7 launcher: PASS (independent rollback flags, no timer)"
export PNGC_LEGACY_DRAW_SUBMIT=1
run
[[ "$(cat "$MOCK_DEV8")" == unset ]]
touch "$root/legacy-draw-submit.flag"
run
[[ "$(cat "$MOCK_DEV8")" == 1 ]]
rm "$root/legacy-draw-submit.flag"
run
[[ "$(cat "$MOCK_DEV8")" == unset ]]
! grep -qx -- --seconds "$MOCK_ARGS"
echo "Dev8 launcher: PASS (independent submission comparison, unlimited)"
