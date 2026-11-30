"""Each mutant of wrapper_target.c / wrapper_target.py must fail test_wrapper_target.py."""
import pathlib, shutil, subprocess, sys, tempfile
here = pathlib.Path(__file__).resolve().parent
FIELDS = '("entry", "hops", "slots", "vectors", "target", "export")'
COMPARE = "if before[name][field] != after[name][field]]"
# One recorded column of one field that the cross-phase comparison could leave out. Not listed, because other checks
# already fix them in both phases: the entry's library and a vector's library (its wrapper), "own", a slot's or
# vector's hop number, and a target's verdict and path (the qualified provider).
COLUMNS = {"entry": {"offset": 1, "permissions": 2}, "hops": {"kind": 0, "library": 1, "offset": 2, "bytes": 3},
           "slots": {"library": 1, "offset": 2}, "vectors": {"offset": 2},
           "target": {"offset": 2, "permissions": 3, "symbol": 4}}


def without(field, column):
    """The comparison with one column of one field left out."""
    def cut(value):
        row = f"{{0}}[:{column}] + {{0}}[{column + 1}:]"
        rows = row.format(value) if field in ("entry", "target") else f"[{row.format('r')} for r in {value}]"
        return f'({rows} if field == "{field}" else {value})'
    return f'if {cut("before[name][field]")} != {cut("after[name][field]")}]'


MUTANTS = [
    ("wrapper_target.py", 'check(target[0] == "provider", ', 'check(True or target[0] == "provider", '),
    ("wrapper_target.py", 'check(under(row[4], root), ', 'check(True or under(row[4], root), '),
    ("wrapper_target.py", 'check(row[2] == str(root / "bin" / "glnxa64" / ENTRY[row[1]]), ', 'check(True, '),
    ("wrapper_target.py", 'check(body and body[0] == ["provider", "-", provider, *provider_id], ', 'check(body, '),
    ("wrapper_target.py", 'check(under(row[3], root), f"{path.name}: {current} slot outside', 'check(True or under(row[3], root), f"{path.name}: {current} slot outside'),
    ("wrapper_target.py", '        if changed:\n', '        if False:\n'),
    ("wrapper_target.py", 'if not reasons and seen_wrappers[0] != seen_wrappers[1]:', 'if False:'),
    ("wrapper_target.py", 'and c["hops"][-1][0] in SLOT_KINDS', ''),
    ("wrapper_target.py", 'EXECUTABLE.fullmatch(row[4]),\n                  f"{path.name}: {current} entry', 'True,\n                  f"{path.name}: {current} entry'),
    ("wrapper_target.py", 'raise ValueError(f"{path.name}: unknown record {kind}")', 'pass'),
    ("wrapper_target.c", 'if (strcmp(owner, provider) == 0) {', 'if (strcmp(owner, provider) == 0 || 1) {'),
    ("wrapper_target.c", '} else if (q[0] == 0x68 || (q[0] == 0xff && q[1] == 0x35)) {', '} else if (0) {'),
    ("wrapper_target.c", 'at = 4;', 'at = 0;'),
    # "global != own" alone is not listed because its removal is equivalent: the owner check already requires the
    # global definition to be in the wrapper, and then it is also the first one that the wrapper's handle finds.
    ("wrapper_target.c", 'if (!global || global != own || !code_owner((uintptr_t)global, owner, &base, perms) || strcmp(owner, wrapper) != 0) {',
     'if (!global || !own || !code_owner((uintptr_t)global, owner, &base, perms)) {'),
    ("wrapper_target.c", 'kind = "bnd_jmp_slot"; slot = address + at + 7', 'kind = "bnd_jmp_slot"; slot = address + at + 6'),
    ("wrapper_target.c", 'kind = "mov_r11_jmp"; slot = address + at + 7', 'kind = "mov_r11_jmp"; slot = address + at + 8'),
    # Double indirection: mov GOT(<entry>vector)(%rip),%rax; jmp *(%rax)
    ("wrapper_target.c", 'q[7] == 0xff && q[8] == 0x20', 'q[7] == 0xff && q[8] == 0x21'),
    ("wrapper_target.c", 'kind = "mov_rax_jmp_deref"; deref = 1; slot = address + at + 7', 'kind = "mov_rax_jmp_deref"; deref = 1; slot = address + at + 6'),
    ("wrapper_target.c", 'if (!vec) {', 'if (0) {'),
    ("wrapper_target.c", 'if (!vector_owner(vec, vec_path, &vec_base)) {', 'if (!vector_owner(vec, vec_path, &vec_base) && 0) {'),
    ("wrapper_target.c", "m.perms[2] == 'x' || end.perms[2] == 'x'", '0'),
    ("wrapper_target.c", 'own_vector && vec == own_vector && strcmp(vec_path, wrapper) == 0 ? "own" : "foreign"',
     'own_vector || wrapper ? "own" : "foreign"'),
    ("wrapper_target.c", 'dlsym(hw, vector_name)', 'dlsym(RTLD_DEFAULT, vector_name)'),
    ("wrapper_target.c", 'if (!next) { fprintf(out, "target\\t%s\\tnull_vector', 'if (0) { fprintf(out, "target\\t%s\\tnull_vector'),
    ("wrapper_target.c", 'strcmp(fp_owner, wrapper) == 0', 'strcmp(fp_owner, wrapper) != 0'),
    ("wrapper_target.py", '"mov_r11_jmp", "mov_rax_jmp_deref"}\nSLOT_KINDS', '"mov_r11_jmp"}\nSLOT_KINDS'),
    ("wrapper_target.py", 'check(row[5] == "own", ', 'check(True, '),
    ("wrapper_target.py", 'check(under(row[3], root), f"{path.name}: {current} vector outside', 'check(True or under(row[3], root), f"{path.name}: {current} vector outside'),
    ("wrapper_target.py", 'and c["hops"][-1][0] in DEREF_KINDS\n', '\n'),
    ("wrapper_target.py", 'check(len(c["vectors"]) == sum(h[0] in DEREF_KINDS for h in c["hops"]), ', 'check(True, '),
    ("wrapper_target.py", 'and len(c["vectors"]) == sum(h[0] in DEREF_KINDS for h in c["hops"][:-1])', ''),
    # B1: the whole chain is compared across phases, and hop 0 is the entry point in each phase
    *[("wrapper_target.py", f"CHAIN_FIELDS = {FIELDS}",
       "CHAIN_FIELDS = " + FIELDS.replace(f'"{field}", ', "").replace(f', "{field}"', ""))
      for field in ("entry", "hops", "slots", "vectors", "target", "export")],
    *[("wrapper_target.py", COMPARE, without(field, column))
      for field, columns in COLUMNS.items() for column in columns.values()],
    ("wrapper_target.py", 'for name in ENTRY:\n        fields =', 'for name in list(ENTRY)[:3]:\n        fields ='),
    ("wrapper_target.py", 'check([hop[1:3] for hop in c["hops"][:1]] == [c["entry"][:2]], ', 'check(True, '),
    ("wrapper_target.py", '[hop[1:3] for hop in c["hops"][:1]] == [c["entry"][:2]]', '[hop[1:2] for hop in c["hops"][:1]] == [c["entry"][:1]]'),
    ("wrapper_target.py", '[hop[1:3] for hop in c["hops"][:1]] == [c["entry"][:2]]', '[hop[2:3] for hop in c["hops"][:1]] == [c["entry"][1:2]]'),
    # B2: "own" also means in the wrapper library itself, in the C code and in the reader
    ("wrapper_target.c", ' && strcmp(vec_path, wrapper) == 0 ? "own"', ' ? "own"'),
    ("wrapper_target.py", 'check(row[3] == wrappers[current][0], ', 'check(True, '),
    # S2: the verdict records which provider function each wrapper reaches
    ("wrapper_target.py", '"export" if offset == chain["export"] else "internal"', '"export"'),
    ("wrapper_target.py", ', offset {offset}, ', ', '),
    # S3: each check of the decoder that a mapped address is the code it claims to be
    ("wrapper_target.c", 'm.inode != (unsigned long)st.st_ino || ', ''),
    ("wrapper_target.c", 'm.maj != major(st.st_dev) || ', ''),
    ("wrapper_target.c", ' || m.min != minor(st.st_dev)', ''),
    ("wrapper_target.c", 'strcmp(m.path, path) != 0 ||', ''),
    ("wrapper_target.c", "!(m.perms[0] == 'r' && m.perms[1] == '-' && m.perms[2] == 'x') || ", ''),
    ("wrapper_target.c", "m.perms[0] == 'r' && m.perms[1] == '-' && m.perms[2] == 'x'", "m.perms[1] == '-' && m.perms[2] == 'x'"),
    ("wrapper_target.c", "m.perms[0] == 'r' && m.perms[1] == '-' && m.perms[2] == 'x'", "m.perms[0] == 'r' && m.perms[2] == 'x'"),
    ("wrapper_target.c", "m.perms[0] == 'r' && m.perms[1] == '-' && m.perms[2] == 'x'", "m.perms[0] == 'r' && m.perms[1] == '-'"),
    ("wrapper_target.c", " || m.perms[0] != 'r' || end.perms[0] != 'r'", ''),
    ("wrapper_target.c", " || m.perms[0] != 'r' || end.perms[0] != 'r'", " || end.perms[0] != 'r'"),
    ("wrapper_target.c", " || m.perms[0] != 'r' || end.perms[0] != 'r'", " || m.perms[0] != 'r'"),
    ("wrapper_target.c", '!code_owner((uintptr_t)global, owner, &base, perms) || strcmp(owner, wrapper) != 0',
     '!code_owner((uintptr_t)global, owner, &base, perms)'),
    ("wrapper_target.c", 'code_owner(address + 15, end_owner', 'code_owner(address, end_owner'),
    # S3: the reader's checks that the C code cannot fail, or that the full gate also makes
    ("wrapper_target.py", 'if ident is not None and ident != (provider, provider_id, digest):', 'if False:'),
    ("wrapper_target.py", 'check(len(ids) == 1 and len(digests) == 1,', 'check(len(digests) == 1,'),
    ("wrapper_target.py", 'check(len(ids) == 1 and len(digests) == 1,', 'check(len(ids) == 1,'),
    ("wrapper_target.py", 'check(len(c["hops"]) <= MAX_HOPS,', 'check(True,'),
    ("wrapper_target.py", 'check(c["hops"], f"{path.name}: {name} reached', 'check(True, f"{path.name}: {name} reached'),
    ("wrapper_target.py", 'len(target) == 5 and target[1] == provider and', 'len(target) == 5 and'),
    ("wrapper_target.py", 'and OFFSET.fullmatch(target[2]) and EXECUTABLE.fullmatch(target[3])', 'and EXECUTABLE.fullmatch(target[3])'),
    ("wrapper_target.py", 'and OFFSET.fullmatch(target[2]) and EXECUTABLE.fullmatch(target[3])', 'and OFFSET.fullmatch(target[2])'),
]
killed = 0
# A test that fails on the real code would "kill" every mutant, so the real code must pass first.
subprocess.run([sys.executable, "-I", str(here / "test_wrapper_target.py"), "WrapperTargetTests"], capture_output=True,
               timeout=600, check=True)
for name, old, new in MUTANTS:
    src = (here / name).read_text()
    assert src.count(old) == 1, (name, old)
    with tempfile.TemporaryDirectory() as t:
        t = pathlib.Path(t)
        for f in ("wrapper_target.c", "wrapper_target.py", "test_wrapper_target.py"):
            shutil.copy(here / f, t / f)
        (t / name).write_text(src.replace(old, new))
        r = subprocess.run([sys.executable, "-I", str(t / "test_wrapper_target.py"), "-f", "WrapperTargetTests"],
                           capture_output=True, text=True, timeout=600)
        ok = r.returncode != 0
        killed += ok
        # The test that failed shows what killed the mutant. A compile error would be a weak kill, so it is named.
        why = next((line for line in r.stderr.split("\n") if line.startswith(("FAIL:", "ERROR:"))), "").split(" (")[0]
        if "CalledProcessError" in r.stderr and "wrapper_target.c" in r.stderr and "error:" in r.stderr:
            why += " COMPILE ERROR"
        print(("killed  " if ok else "SURVIVED"), name, repr(old[:60]), "->", repr(new[:60]), "|", why, flush=True)
print(f"{killed}/{len(MUTANTS)} mutants killed")
sys.exit(0 if killed == len(MUTANTS) else 1)
