#!/usr/bin/env bash
# Every process alive at this moment: pid, comm and the resolved executable
# ("-" when the kernel gives none, e.g. kernel threads). Run with sudo so
# other users' executables resolve too. Uses bash builtins and readlink only.
set -uo pipefail
export LC_ALL=C
for p in /proc/[0-9]*; do
  pid="${p#/proc/}"
  IFS= read -r comm < "$p/comm" 2> /dev/null || continue
  exe="$(readlink -- "$p/exe" 2> /dev/null)" || exe=-
  test -n "$exe" || exe=-
  printf '%s\t%s\t%s\n' "$pid" "$comm" "$exe"
done
