#!/bin/bash
# Only called by the port launcher. No frequency limit changes or elevated privileges.
hardware_snapshot() {
  local path item value
  printf 'sample uptime='
  cut -d' ' -f1 /proc/uptime
  for path in /sys/devices/system/cpu/cpufreq/policy* /sys/class/devfreq/*gpu* /sys/class/devfreq/*mali*; do
    [ -d "$path" ] || continue
    printf '%s' "$path"
    for item in scaling_governor scaling_cur_freq scaling_min_freq scaling_max_freq governor cur_freq min_freq max_freq; do
      [ -r "$path/$item" ] || continue
      IFS= read -r value < "$path/$item" || continue
      printf ' %s=%s' "$item" "$value"
    done
    printf '\n'
  done
  for path in /sys/class/thermal/thermal_zone*; do
    [ -r "$path/temp" ] && [ -r "$path/type" ] || continue
    local type
    IFS= read -r type < "$path/type" || continue
    IFS= read -r value < "$path/temp" || continue
    printf '%s type=%s temp_mC=%s\n' "$path" "$type" "$value"
  done
}
declare -a hardware_governors=() hardware_previous=()
hardware_stock_performance() {
  local path file available was
  for path in /sys/devices/system/cpu/cpufreq/policy* /sys/class/devfreq/*gpu* /sys/class/devfreq/*mali*; do
    [ -d "$path" ] || continue
    if [ -r "$path/scaling_governor" ]; then
      file="$path/scaling_governor"; available="$path/scaling_available_governors"
    else
      file="$path/governor"; available="$path/available_governors"
    fi
    [ -r "$available" ] && [ -w "$file" ] && [ -r "$file" ] || continue
    grep -qw performance "$available" || continue
    IFS= read -r was < "$file" || continue
    [ -n "$was" ] && [ "$was" != performance ] || continue
    if printf '%s\n' performance > "$file"; then
      hardware_governors+=("$file")
      hardware_previous+=("$was")
      printf 'Stock performance governor %s: %s -> performance\n' "$file" "$was"
    fi
  done
}
hardware_cleanup() {
  local i
  if [ -n "${hardware_sampler_pid:-}" ]; then
    kill "$hardware_sampler_pid" 2>/dev/null || :
    wait "$hardware_sampler_pid" 2>/dev/null || :
  fi
  for ((i=${#hardware_governors[@]}-1; i>=0; --i)); do
    if [ -w "${hardware_governors[i]}" ]; then
      printf '%s\n' "${hardware_previous[i]}" > "${hardware_governors[i]}" || :
    fi
  done
  hardware_snapshot >> "$ROOT/logs/hardware.log"
}
hardware_start() {
  hardware_snapshot > "$ROOT/logs/hardware.log"
  if [ -f "$ROOT/stock-performance.flag" ]; then
    hardware_stock_performance
    hardware_snapshot >> "$ROOT/logs/hardware.log"
  fi
  (
    set +x
    while sleep 5; do hardware_snapshot; done
  ) >> "$ROOT/logs/hardware.log" 2>&1 &
  hardware_sampler_pid=$!
}
