#!/usr/bin/env bash
# Read-only export inventory of the installed MATLAB R2026b maths libraries.
# It never executes MATLAB: it only reads files with readelf, nm, strings,
# sha256sum, stat, find, sort, grep, cat and cut. The workflow runs it under
# strace (execve and execveat) with PATH=/usr/bin:/bin; inventory_receipt.py refuses any
# exec under the MATLAB root or of a tool not on its allowlist.
#
# usage: inventory.sh MATLAB_ROOT OUT_DIR
set -euo pipefail
export LC_ALL=C
root="$1"
out="$2"
test -d "$root/bin/glnxa64"
test -d "$out"
mkdir -p "$out/lib" "$out/text"
tmp="$(mktemp)"

{
  readelf --version
  nm --version
  strings --version
  sha256sum --version
} > "$out/tools.txt"

printf '%s\n' "$root" > "$out/inventory_root.txt"

# Raw ELF views of each target library.
targets=(
  bin/glnxa64/mkl.so
  bin/glnxa64/libmwblas.so
  bin/glnxa64/libmwlapack.so
  bin/glnxa64/libmwompwrapper.so
  sys/os/glnxa64/libiomp5.so
  bin/glnxa64/libmwmathspec.so
)
for t in "${targets[@]}"; do
  f="$root/$t"
  n="${t##*/}"
  if test -f "$f"; then
    readelf -W --file-header --dynamic "$f" > "$out/lib/$n.dynamic.txt"
    readelf -W --dyn-syms "$f" > "$out/lib/$n.dynsym.txt"
    readelf -W --version-info "$f" > "$out/lib/$n.versions.txt"
    nm -D --defined-only "$f" > "$out/lib/$n.nm-defined.txt"
    nm -D --undefined-only "$f" > "$out/lib/$n.nm-undefined.txt"
    strings -a -n 4 "$f" > "$out/lib/$n.strings.txt"
    printf 'present\t%s\n' "$t"
  else
    printf 'missing\t%s\n' "$t"
  fi
done > "$out/targets.tsv"

# Size and SHA-256 of every installed file whose name marks it as part of
# the maths backend, plus libmwmathspec.so.
find "$root" -type f \( -iname '*mkl*' -o -iname '*blas*' -o -iname '*lapack*' \
  -o -iname '*libiomp*' -o -iname '*ompwrapper*' -o -iname '*gomp*' \
  -o -iname '*.spec' -o -name libmwmathspec.so \) -print0 | sort -z > "$tmp"
while IFS= read -r -d '' f; do
  size="$(stat -c %s -- "$f")"
  digest="$(sha256sum -- "$f" | cut -d ' ' -f 1)"
  printf '%s\t%s\t%s\n' "${f#"$root"/}" "$size" "$digest"
done < "$tmp" > "$out/files.tsv"

# Every installed library, MEX file and executable under bin/glnxa64 and
# sys/os/glnxa64: dynamic symbols naming CBWR, MKL, thread, OpenMP or KMP
# entry points, imported (U/w/v) or defined.
find "$root/bin/glnxa64" "$root/sys/os/glnxa64" -type f \( -name '*.so' \
  -o -name '*.so.*' -o -name '*.mexa64' -o -perm -u+x \) -print0 | sort -z > "$tmp"
: > "$out/scanned.tsv"
: > "$out/symbols.tsv"
nmout="$(mktemp)"
while IFS= read -r -d '' f; do
  rel="${f#"$root"/}"
  # not_elf only when readelf does not recognise the file as ELF; an ELF file whose
  # dynamic symbols nm cannot read is elf_nm_failed, which the receipt reports.
  if ! readelf -h -- "$f" > /dev/null 2>&1; then
    printf 'not_elf\t%s\n' "$rel" >> "$out/scanned.tsv"
  elif nm -D -- "$f" > "$nmout" 2> /dev/null; then
    printf 'elf\t%s\n' "$rel" >> "$out/scanned.tsv"
    while IFS= read -r line; do
      printf '%s\t%s\n' "$rel" "$line"
    done < <(grep -iE 'cbwr|mkl_|threads|omp_|kmp_' "$nmout" || test "$?" = 1) >> "$out/symbols.tsv"
  else
    printf 'elf_nm_failed\t%s\n' "$rel" >> "$out/scanned.tsv"
  fi
done < "$tmp"

# MATLAB's own startup scripts, and every text line under bin/ or
# toolbox/local that names an MKL, KMP or OpenMP variable or the BLAS and
# LAPACK selectors.
for s in bin/matlab bin/.matlab7rc.sh VersionInfo.xml; do
  if test -f "$root/$s"; then
    cat -- "$root/$s" > "$out/text/${s//\//__}"
  fi
done
dirs=()
for s in bin toolbox/local; do
  if test -d "$root/$s"; then dirs+=("$root/$s"); fi
done
rc=0
grep -rIns -E 'MKL_|KMP_|OMP_|CBWR|BLAS_VERSION|LAPACK_VERSION' -- "${dirs[@]}" \
  > "$out/text/references.txt" || rc="$?"
# 0 = lines found, 1 = none; 2 = some file unreadable (lines kept).
printf 'grep_exit\t%s\n' "$rc" > "$out/text/references.status"
