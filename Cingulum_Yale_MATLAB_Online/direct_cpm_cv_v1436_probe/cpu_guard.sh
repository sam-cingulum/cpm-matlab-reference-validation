#!/usr/bin/env bash
# V1435 exact CPU guard (lead ruling, 15 Dec 2026): the whole lscpu "Model name" value must be one of these two
# strings, as every committed scored original_cpu.txt in cingulum-cpm records them (7763: 134 records; 9V45: 61, e.g.
# V1370 run 45846075133). No suffix, no trailing space, no case folding. Exit 0 = approved, 86 = refused.
set -u
case "${1-}" in
  "AMD EPYC 7763 64-Core Processor"|"AMD EPYC 9V45 96-Core Processor") exit 0 ;;
  *) exit 86 ;;
esac
