#!/usr/bin/env python3
"""Receipt for the R2026b MKL export inventory, which never runs MATLAB.

usage: inventory_receipt.py OUT_DIR [--write RECEIPT.json]

Two verdicts, kept apart:

no_matlab  MATLAB_EXECUTION_EXCLUDED only if every check below holds,
           otherwise MATLAB_EXECUTION_NOT_EXCLUDED with every reason:
           - the strace execve/execveat trace of inventory.sh parses completely, no exec
             attempt names a path under the MATLAB or matlab-batch tool cache or
             a MATLAB/MathWorks/mpm program, every successful exec is an
             allowlisted tool under /usr/bin or /bin, the trace starts with env
             and shows readelf, nm and strings running;
           - the three process snapshots (before setup-matlab, after it, after
             the inventory) show no process whose comm or executable is MATLAB,
             MathWorks, mpm or under those tool caches;
           - ~/.matlab (MATLAB's preference folder, created when MATLAB starts)
             is absent before setup and after the inventory;
           - matlab, matlab-batch and mpm are off PATH, the traced script
             exited 0.
inventory  INVENTORY_COMPLETE only if every generated file has exact grammar
           and every present target library's readelf/nm views parse;
           otherwise INVENTORY_INCOMPLETE with every reason. Raw tool output is
           custody either way; a parse gap never hides it.

Files the workflow and inventory.sh generate are read as exact bytes: strict
UTF-8, LF only, final LF, no CR. Tool output (readelf, nm, strings, grep of
MathWorks text) is decoded strictly where parsed; MathWorks' own text files
are recorded by digest only.

The receipt records facts only: which of the probe's five entry points, and
their case or Fortran variants, each target library exports, which installed
files import or define CBWR/MKL/thread/OpenMP/KMP symbols, and the CBWR/CNR
and environment-name strings in mkl.so. It qualifies nothing.

Exit 0 only when both verdicts pass.
"""
import argparse
import hashlib
import json
import posixpath
import re
import sys
from pathlib import Path

TARGETS = (
    "bin/glnxa64/mkl.so",
    "bin/glnxa64/libmwblas.so",
    "bin/glnxa64/libmwlapack.so",
    "bin/glnxa64/libmwompwrapper.so",
    "sys/os/glnxa64/libiomp5.so",
    "bin/glnxa64/libmwmathspec.so",
)
LIB_VIEWS = ("dynamic", "dynsym", "versions", "nm-defined", "nm-undefined", "strings")
PROBE_NAMES = (
    "MKL_Get_Max_Threads",
    "MKL_Domain_Get_Max_Threads",
    "MKL_Get_Dynamic",
    "MKL_Get_Version_String",
    "MKL_CBWR_Get",
)
MATHSPEC_SHA256 = "625bc659a790963d52dca039c66bcbde68c319caba37f89b85dd977c6a3be848"
INTEREST = re.compile(r"cbwr|mkl_|threads|omp_|kmp_", re.I)
ALLOWED_TOOLS = frozenset({
    "env", "bash", "mktemp", "mkdir", "readelf", "nm", "strings", "sha256sum",
    "find", "sort", "stat", "cut", "grep", "cat",
})
REQUIRED_TOOLS = ("readelf", "nm", "strings")
TOOL_DIRS = ("/usr/bin/", "/bin/")
MATLAB_PREFIXES = ("/opt/hostedtoolcache/MATLAB/", "/opt/hostedtoolcache/matlab-batch/")
PHASES = ("before_setup", "after_setup", "after_inventory")
IDENTITY_KEYS = ("run", "attempt", "ref", "head", "job", "os")
IDENTITY_GRAMMAR = {
    "run": re.compile(r"[1-9][0-9]*"), "attempt": re.compile(r"[1-9][0-9]*"),
    "ref": re.compile(r"refs/[A-Za-z0-9._/-]+"), "head": re.compile(r"[0-9a-f]{40}"),
    "job": re.compile(r"[A-Za-z0-9_-]+"), "os": re.compile(r"ubuntu-(?:22\.04|24\.04)"),
}
NO_MATLAB_FIXED = (
    ("home_matlab_before_setup", "absent"),
    ("path_command_matlab", "absent"),
    ("path_command_matlab-batch", "absent"),
    ("path_command_mpm", "absent"),
    ("traced_exit", "0"),
    ("home_matlab_after_inventory", "absent"),
)
SHA = re.compile(r"[0-9a-f]{64}")
EXEC_START = re.compile(r'(\d+) +execve\("([^"\\]*)", (.*)$')
# execveat(dirfd, "path", ...): strace prints AT_FDCWD or a descriptor, possibly with its path.
EXECAT_START = re.compile(r'(\d+) +execveat\((AT_FDCWD|\d+(?:<[^>]*>)?), "([^"\\]*)", (.*)$')
EXEC_RESUMED = re.compile(r"(\d+) +<\.\.\. execve(?:at)? resumed>(.*)$")
EXEC_RESULT = re.compile(r".*\) += (0|-1 [A-Z][A-Z0-9]* \([^()]*\))$")
DYNSYM_HEAD = re.compile(r"Symbol table '\.dynsym' contains (\d+) entr(?:y|ies):")
DYNSYM_COLS = re.compile(r" +Num: +Value +Size +Type +Bind +Vis +Ndx +Name")
# readelf prints a type or binding it has no name for as "<OS specific>: 10" (GNU_UNIQUE is
# STB_LOOS = 10) or "<processor specific>: N"; the libmw* libraries have 8 such rows each.
DYNSYM_TOKEN = r"[A-Z_0-9]+|<(?:OS|processor) specific>: \d+"
DYNSYM_ROW = re.compile(
    r" *(\d+): ([0-9a-f]+) +(\d+|0x[0-9a-f]+) (" + DYNSYM_TOKEN + r") +(" + DYNSYM_TOKEN + r") +"
    r"([A-Z_0-9]+) +(UND|ABS|COM|\d+) ?(.*)"
)
NM_LINE = re.compile(r"(?:[0-9a-f]+| +) ([A-Za-z?]) (\S+)")


class Refusal(ValueError):
    pass


def require(ok, message):
    if not ok:
        raise Refusal(message)


def exact_text(path):
    """Strict UTF-8, LF only, empty or ending in LF."""
    require(path.is_file(), f"{path.name}: missing")
    try:
        text = path.read_bytes().decode("utf-8")
    except UnicodeDecodeError as error:
        raise Refusal(f"{path.name}: not strict UTF-8 ({error.reason})") from None
    require("\r" not in text, f"{path.name}: CR byte")
    require(text == "" or text.endswith("\n"), f"{path.name}: no final LF")
    return text


def lf_lines(path):
    text = exact_text(path)
    return [] if text == "" else text[:-1].split("\n")


def tsv(path, width):
    rows = []
    for number, line in enumerate(lf_lines(path), 1):
        cells = line.split("\t")
        require(len(cells) == width and all(cells), f"{path.name}:{number}: expected {width} non-empty fields")
        rows.append(cells)
    return rows


def matlab_name(name):
    lowered = name.lower()
    return "matlab" in lowered or "mathworks" in lowered or lowered == "mpm"


def under_matlab(path):
    """Under a MATLAB tool cache once the path is normalised: repeated slashes, "." and ".."
    are resolved lexically first, so /opt/hostedtoolcache//MATLAB/x is still caught."""
    if path.startswith("/"):
        path = posixpath.normpath("/" + path.lstrip("/"))
    return any(path.startswith(prefix) or path == prefix[:-1] for prefix in MATLAB_PREFIXES)


# ---------------------------------------------------------------- identity

def identity(out):
    lines = lf_lines(out / "identity.txt")
    require(len(lines) > len(IDENTITY_KEYS), "identity.txt: too short")
    record = {}
    for key, line in zip(IDENTITY_KEYS, lines):
        require(line.startswith(key + "="), f"identity.txt: expected {key}= line")
        value = line[len(key) + 1:]
        require(value != "" and value == value.strip() and IDENTITY_GRAMMAR[key].fullmatch(value) is not None,
                f"identity.txt: bad {key} value")
        record[key] = value
    models = [line[len("Model name:"):].lstrip(" ") for line in lines if line.startswith("Model name:")]
    require(len(models) >= 1 and models[0] != "", "identity.txt: no lscpu Model name")
    record["cpu_model"] = models[0]
    roots = [line[len("root="):] for line in lines if line.startswith("root=")]
    record["root"] = roots[-1] if roots else None
    return record


# ---------------------------------------------------------------- no MATLAB

def check_trace(path):
    """Return (problems, successful exec paths)."""
    problems = []
    lines = lf_lines(path)
    pending = {}
    attempts = []  # (path, ok)
    for number, line in enumerate(lines, 1):
        if "execve" not in line:
            continue
        start = EXEC_START.fullmatch(line)
        at = EXECAT_START.fullmatch(line)
        resumed = EXEC_RESUMED.fullmatch(line)
        if start or at:
            if start:
                pid, exe, rest = start.groups()
            else:
                pid, dirfd, exe, rest = at.groups()
                # execveat relative to a descriptor, or of no path at all (fexecve), names no
                # file this reader can place outside the MATLAB caches: refuse it.
                if exe == "" or (dirfd != "AT_FDCWD" and not exe.startswith("/")):
                    problems.append(f"execve.trace:{number}: execveat of a file that is not named by an absolute path")
            if rest.endswith("<unfinished ...>"):
                if pid in pending:
                    problems.append(f"execve.trace:{number}: second unfinished exec for pid {pid}")
                pending[pid] = exe
                continue
            result = EXEC_RESULT.fullmatch(rest)
            if not result:
                problems.append(f"execve.trace:{number}: unparsed execve result")
                continue
            attempts.append((exe, result.group(1) == "0"))
        elif resumed:
            pid, rest = resumed.groups()
            if pid not in pending:
                problems.append(f"execve.trace:{number}: resumed exec with no start for pid {pid}")
                continue
            result = EXEC_RESULT.fullmatch(rest)
            if not result:
                problems.append(f"execve.trace:{number}: unparsed execve result")
                continue
            attempts.append((pending.pop(pid), result.group(1) == "0"))
        else:
            problems.append(f"execve.trace:{number}: unparsed execve record")
    for pid in sorted(pending):
        problems.append(f"execve.trace: exec for pid {pid} never finished")
    if not attempts:
        problems.append("execve.trace: no exec records")
    succeeded = [exe for exe, ok in attempts if ok]
    for exe, ok in attempts:
        base = exe.rsplit("/", 1)[-1]
        if under_matlab(exe) or matlab_name(base):
            problems.append(f"execve.trace: MATLAB exec attempt {exe}")
        elif ok and (base not in ALLOWED_TOOLS or exe not in {d + base for d in TOOL_DIRS}):
            problems.append(f"execve.trace: exec outside the allowlist {exe}")
    if succeeded and succeeded[0].rsplit("/", 1)[-1] != "env":
        problems.append(f"execve.trace: first exec is {succeeded[0]}, not env")
    ran = {exe.rsplit("/", 1)[-1] for exe in succeeded}
    for tool in REQUIRED_TOOLS:
        if tool not in ran:
            problems.append(f"execve.trace: {tool} never ran, so the trace did not cover the inventory")
    return problems, succeeded


def check_snapshot(path):
    problems = []
    lines = lf_lines(path)
    if not lines:
        return [f"{path.name}: empty"]
    pids = set()
    for number, line in enumerate(lines, 1):
        cells = line.split("\t")
        if len(cells) != 3 or not cells[0].isdigit() or cells[2] == "":
            problems.append(f"{path.name}:{number}: expected pid, comm, exe")
            continue
        pid, comm, exe = cells
        if pid in pids:
            problems.append(f"{path.name}:{number}: duplicate pid {pid}")
        pids.add(pid)
        if matlab_name(comm) or under_matlab(exe) or (exe != "-" and matlab_name(exe.rsplit("/", 1)[-1])):
            problems.append(f"{path.name}:{number}: MATLAB process {comm} {exe}")
    return problems


def check_no_matlab_record(path):
    problems = []
    rows = tsv(path, 2)
    keys = [key for key, _ in rows]
    fixed = [key for key in keys if key != "path_removed"]
    removed = [i for i, key in enumerate(keys) if key == "path_removed"]
    if fixed != [key for key, _ in NO_MATLAB_FIXED] or (
            removed and (keys[:1] != ["home_matlab_before_setup"]
                         or removed != list(range(1, 1 + len(removed))))):
        problems.append("no_matlab.txt: records out of order, missing or repeated")
    values = {key: value for key, value in rows if key != "path_removed"}
    for key, expected in NO_MATLAB_FIXED:
        if values.get(key) != expected:
            problems.append(f"no_matlab.txt: {key} is {values.get(key, 'missing')}, need {expected}")
    for key, value in rows:
        if key == "path_removed" and not under_matlab(value + "/"):
            problems.append(f"no_matlab.txt: removed PATH entry {value} is not a MATLAB tool cache")
    return problems


def no_matlab(out):
    problems = []
    try:
        problems += check_no_matlab_record(out / "no_matlab.txt")
    except Refusal as error:
        problems.append(str(error))
    try:
        trace_problems, _ = check_trace(out / "execve.trace")
        problems += trace_problems
    except Refusal as error:
        problems.append(str(error))
    for phase in PHASES:
        try:
            problems += check_snapshot(out / f"procs-{phase}.tsv")
        except Refusal as error:
            problems.append(str(error))
    return problems


# ---------------------------------------------------------------- inventory

def parse_dynsym(text, name):
    lines = text.split("\n")
    require(text.endswith("\n"), f"{name}: no final LF")
    lines = lines[:-1]
    heads = [i for i, line in enumerate(lines) if DYNSYM_HEAD.fullmatch(line)]
    require(len(heads) == 1, f"{name}: expected one .dynsym table")
    head = heads[0]
    count = int(DYNSYM_HEAD.fullmatch(lines[head]).group(1))
    require(head + 1 < len(lines) and DYNSYM_COLS.fullmatch(lines[head + 1]), f"{name}: no column header")
    rows = lines[head + 2:]
    require(all(line == "" for line in lines[:head]), f"{name}: text before the table")
    while rows and rows[-1] == "":
        rows.pop()
    require(len(rows) == count, f"{name}: {len(rows)} rows, header says {count}")
    symbols = []
    for index, line in enumerate(rows):
        match = DYNSYM_ROW.fullmatch(line)
        require(match is not None, f"{name}: unparsed row {index}")
        num, _value, _size, kind, bind, vis, ndx, label = match.groups()
        require(int(num) == index, f"{name}: row {index} numbered {num}")
        full = label.split(" ", 1)[0]
        base = full.split("@", 1)[0]
        symbols.append({
            "name": base, "versioned": full, "type": kind, "bind": bind,
            "vis": vis, "ndx": ndx,
        })
    return symbols


def parse_nm(text, name):
    require(text == "" or text.endswith("\n"), f"{name}: no final LF")
    found = {}
    for number, line in enumerate(text.split("\n")[:-1], 1):
        match = NM_LINE.fullmatch(line)
        require(match is not None, f"{name}:{number}: unparsed nm line")
        kind, full = match.groups()
        found.setdefault(full.split("@", 1)[0], set()).add(kind)
    return found


def exported_function(symbol):
    return (symbol["ndx"] != "UND" and symbol["type"] in ("FUNC", "IFUNC")
            and symbol["bind"] in ("GLOBAL", "WEAK") and symbol["vis"] in ("DEFAULT", "PROTECTED"))


def describe(symbols):
    if not symbols:
        return "absent"
    return ";".join(sorted({f'{s["type"]}/{s["bind"]}/{s["vis"]}/{"UND" if s["ndx"] == "UND" else "defined"}'
                            for s in symbols}))


def normal(name):
    return name.lower().rstrip("_")


def tool_text(path):
    require(path.is_file(), f"{path.name}: missing")
    try:
        return path.read_bytes().decode("utf-8")
    except UnicodeDecodeError:
        raise Refusal(f"{path.name}: not strict UTF-8") from None


def target_report(out, rel, files):
    base = rel.rsplit("/", 1)[-1]
    report = {"present": True}
    entry = files.get(rel)
    if entry is None:
        raise Refusal(f"files.tsv: target {rel} not listed")
    report["size"], report["sha256"] = int(entry[0]), entry[1]
    dynsym = parse_dynsym(tool_text(out / "lib" / f"{base}.dynsym.txt"), f"{base}.dynsym.txt")
    nm_defined = parse_nm(tool_text(out / "lib" / f"{base}.nm-defined.txt"), f"{base}.nm-defined.txt")
    nm_undefined = parse_nm(tool_text(out / "lib" / f"{base}.nm-undefined.txt"), f"{base}.nm-undefined.txt")
    dynamic = tool_text(out / "lib" / f"{base}.dynamic.txt")
    for view in ("versions", "strings"):
        tool_text(out / "lib" / f"{base}.{view}.txt")
    report["needed"] = re.findall(r"\(NEEDED\) +Shared library: \[([^\]]+)\]", dynamic)
    sonames = re.findall(r"\(SONAME\) +Library soname: \[([^\]]+)\]", dynamic)
    report["soname"] = sonames[0] if sonames else None
    report["runpath"] = re.findall(r"\((?:RUNPATH|RPATH)\) +Library r(?:un)?path: \[([^\]]+)\]", dynamic)
    by_name = {}
    for symbol in dynsym:
        by_name.setdefault(symbol["name"], []).append(symbol)
    report["probe_names"] = {
        name: {
            "readelf": describe(by_name.get(name, [])),
            "exported_function": any(exported_function(s) for s in by_name.get(name, [])),
            "nm_defined": "".join(sorted(nm_defined.get(name, set()))) or "absent",
            "nm_undefined": "".join(sorted(nm_undefined.get(name, set()))) or "absent",
        }
        for name in PROBE_NAMES
    }
    wanted = {normal(name) for name in PROBE_NAMES}
    report["probe_name_variants"] = sorted(
        s["versioned"] for s in dynsym if exported_function(s) and normal(s["name"]) in wanted
        and s["name"] not in PROBE_NAMES
    )
    report["interest_exports"] = sorted({s["versioned"] for s in dynsym if exported_function(s) and INTEREST.search(s["name"])})
    report["interest_imports"] = sorted({s["versioned"] for s in dynsym if s["ndx"] == "UND" and INTEREST.search(s["name"])})
    report["dynsym_entries"] = len(dynsym)
    return report


def mkl_strings(out):
    text = tool_text(out / "lib" / "mkl.so.strings.txt")
    lines = text.split("\n")
    cbwr = sorted({line for line in lines if re.search(r"CBWR|CNR", line)})
    env = sorted({token for line in lines for token in re.findall(r"\b(?:MKL|KMP|OMP)_[A-Z0-9_]+\b", line)})
    return {"cbwr_cnr_lines": cbwr, "env_like_names": env}


def inventory(out, record):
    problems = []
    report = {"targets": {}}
    root = None
    try:
        root_lines = lf_lines(out / "inventory_root.txt")
        require(len(root_lines) == 1 and root_lines[0].startswith(MATLAB_PREFIXES[0]),
                "inventory_root.txt: expected one MATLAB tool-cache root")
        root = root_lines[0]
        if record.get("root") != root:
            problems.append("inventory_root.txt: differs from identity.txt root")
    except Refusal as error:
        problems.append(str(error))
    report["root"] = root
    try:
        targets = tsv(out / "targets.tsv", 2)
        require([rel for _, rel in targets] == list(TARGETS), "targets.tsv: targets out of order")
        require(all(state in ("present", "missing") for state, _ in targets), "targets.tsv: bad state")
    except Refusal as error:
        problems.append(str(error))
        targets = []
    files = {}
    try:
        rows = tsv(out / "files.tsv", 3)
        rels = [rel for rel, _, _ in rows]
        require(rels == sorted(set(rels), key=lambda s: s.encode()), "files.tsv: not sorted unique")
        for rel, size, digest in rows:
            require(size.isdigit() and SHA.fullmatch(digest), f"files.tsv: bad size or digest for {rel}")
            files[rel] = (size, digest)
        mathspec = files.get("bin/glnxa64/libmwmathspec.so")
        require(mathspec is not None and mathspec[1] == MATHSPEC_SHA256, "files.tsv: libmwmathspec.so digest is not the pinned install")
    except Refusal as error:
        problems.append(str(error))
    report["backend_files"] = {rel: {"size": int(size), "sha256": digest} for rel, (size, digest) in files.items()}
    for state, rel in targets:
        if state == "missing":
            report["targets"][rel] = {"present": False}
            problems.append(f"targets.tsv: {rel} missing from the install")
            continue
        try:
            report["targets"][rel] = target_report(out, rel, files)
        except Refusal as error:
            problems.append(str(error))
            report["targets"][rel] = {"present": True, "unparsed": str(error)}
    variants = {}
    for rel, target in report["targets"].items():
        for name in target.get("probe_name_variants", []):
            variants.setdefault(name, []).append(rel)
    report["probe_name_variants"] = variants
    try:
        scanned = tsv(out / "scanned.tsv", 2)
        require(all(state in ("elf", "not_elf", "elf_nm_failed") for state, _ in scanned), "scanned.tsv: bad state")
        elf = {rel for state, rel in scanned if state == "elf"}
        require(len(scanned) == len({rel for _, rel in scanned}), "scanned.tsv: repeated file")
        # A file that is ELF but whose dynamic symbols could not be read is a gap in the scan, not "not ELF".
        failed = sorted(rel for state, rel in scanned if state == "elf_nm_failed")
        if failed:
            problems.append("scanned.tsv: nm -D failed on ELF files: " + ", ".join(failed))
        for state, rel in targets:
            if state == "present" and rel.startswith(("bin/glnxa64/", "sys/os/glnxa64/")):
                require(rel in elf, f"scanned.tsv: target {rel} not scanned as ELF")
        importers, definers = {}, {}
        for number, line in enumerate(lf_lines(out / "symbols.tsv"), 1):
            rel, sep, nm_line = line.partition("\t")
            require(sep == "\t" and rel in elf, f"symbols.tsv:{number}: file not scanned as ELF")
            match = NM_LINE.fullmatch(nm_line)
            require(match is not None, f"symbols.tsv:{number}: unparsed nm line")
            kind, full = match.groups()
            name = full.split("@", 1)[0]
            require(INTEREST.search(name) is not None, f"symbols.tsv:{number}: symbol outside the filter")
            (importers if kind in "Uwv" and not nm_line[0].isalnum() else definers).setdefault(name, set()).add(rel)
        report["elf_files_scanned"] = len(elf)
        report["importers"] = {name: sorted(rels) for name, rels in sorted(importers.items())}
        report["definers"] = {name: sorted(rels) for name, rels in sorted(definers.items())}
        report["probe_name_definers"] = {
            name: sorted(rels) for name, rels in sorted(definers.items())
            if normal(name) in {normal(probe) for probe in PROBE_NAMES}
        }
    except Refusal as error:
        problems.append(str(error))
    try:
        if any(state == "present" and rel.endswith("/mkl.so") for state, rel in targets):
            report["mkl_strings"] = mkl_strings(out)
    except Refusal as error:
        problems.append(str(error))
    try:
        status = tsv(out / "text" / "references.status", 2)
        require(len(status) == 1 and status[0][0] == "grep_exit" and status[0][1] in ("0", "1", "2"),
                "references.status: bad")
        report["text_reference_grep_exit"] = int(status[0][1])
        data = (out / "text" / "references.txt").read_bytes()
        report["text_references_sha256"] = hashlib.sha256(data).hexdigest()
    except (Refusal, OSError) as error:
        problems.append(str(error))
    return problems, report


def receipt(out):
    out = Path(out)
    record, problems = {}, []
    try:
        record = identity(out)
    except Refusal as error:
        problems.append(str(error))
    no_matlab_problems = no_matlab(out)
    inventory_problems, report = inventory(out, record)
    inventory_problems = problems + inventory_problems
    return {
        "identity": record,
        "no_matlab": "MATLAB_EXECUTION_EXCLUDED" if not no_matlab_problems else "MATLAB_EXECUTION_NOT_EXCLUDED",
        "no_matlab_reasons": no_matlab_problems,
        "inventory": "INVENTORY_COMPLETE" if not inventory_problems else "INVENTORY_INCOMPLETE",
        "inventory_reasons": inventory_problems,
        "report": report,
    }


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument("out")
    parser.add_argument("--write")
    args = parser.parse_args(argv)
    result = receipt(args.out)
    text = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.write:
        Path(args.write).write_text(text, encoding="utf-8")
    print(f'no_matlab={result["no_matlab"]}')
    for reason in result["no_matlab_reasons"]:
        print(f"  {reason}")
    print(f'inventory={result["inventory"]}')
    for reason in result["inventory_reasons"]:
        print(f"  {reason}")
    ok = result["no_matlab"] == "MATLAB_EXECUTION_EXCLUDED" and result["inventory"] == "INVENTORY_COMPLETE"
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
