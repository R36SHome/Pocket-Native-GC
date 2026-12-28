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
MOCK
cat > "$base/mock/timeout" <<'MOCK'
#!/bin/bash
printf '%s\n' "$@" > "$MOCK_TIMEOUT"
[[ "$1" == -k && "$2" == 5 && "$3" == 600 ]] || exit 8
shift 3
exec "$@"
MOCK
chmod +x "$base/mock/timeout" "$root/bin/pocket-native-gc"
export PATH="$base/mock:$PATH" MOCK_ARGS="$base/args" MOCK_TIMEOUT="$base/timeout"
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
echo "Launcher timer: PASS (normal unlimited, menu profile, menu off, legacy profile)"
