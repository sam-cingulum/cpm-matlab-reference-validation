#!/usr/bin/env bash
# V1440 TIMING ONLY (record only): every 5 s, the machine's MemAvailable and the summed RSS of MATLAB processes,
# until the workflow stops it by the PID it saved. One ps per sample, so the sampler costs almost no CPU.
set -u
out="$1"
printf 'epoch\tmem_available_kb\tmatlab_rss_kb\tmatlab_processes\n' > "$out"
while :; do
  avail="$(awk '/^MemAvailable:/{print $2}' /proc/meminfo)"
  rss="$(ps -C MATLAB -o rss= 2>/dev/null | awk '{s+=$1; n++} END {printf "%d\t%d", s, n}')"
  printf '%s\t%s\t%s\n' "$(date +%s)" "$avail" "$rss" >> "$out"
  sleep 5
done
