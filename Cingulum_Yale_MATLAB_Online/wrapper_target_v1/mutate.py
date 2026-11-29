"""Each mutant of wrapper_target.c / wrapper_target.py must fail test_wrapper_target.py."""
import pathlib, shutil, subprocess, sys, tempfile
here = pathlib.Path(__file__).resolve().parent
MUTANTS = [
    ("wrapper_target.py", 'check(target[0] == "provider", ', 'check(True or target[0] == "provider", '),
    ("wrapper_target.py", 'check(under(row[4], root), ', 'check(True or under(row[4], root), '),
    ("wrapper_target.py", 'check(row[2] == str(root / "bin" / "glnxa64" / ENTRY[row[1]]), ', 'check(True, '),
    ("wrapper_target.py", 'check(body and body[0] == ["provider", "-", provider, *provider_id], ', 'check(body, '),
    ("wrapper_target.py", 'check(under(row[3], root), f"{path.name}: {current} slot outside', 'check(True or under(row[3], root), f"{path.name}: {current} slot outside'),
    ("wrapper_target.py", 'if not reasons and summary["before"] != summary["after"]:', 'if False:'),
    ("wrapper_target.py", 'if not reasons and seen_wrappers[0] != seen_wrappers[1]:', 'if False:'),
    ("wrapper_target.py", 'and c["hops"][-1][0] in SLOT_KINDS', ''),
    ("wrapper_target.py", 'EXECUTABLE.fullmatch(row[4]),\n                  f"{path.name}: {current} entry', 'True,\n                  f"{path.name}: {current} entry'),
    ("wrapper_target.py", 'raise ValueError(f"{path.name}: unknown record {kind}")', 'pass'),
    ("wrapper_target.c", 'if (strcmp(owner, provider) == 0) {', 'if (1) {'),
    ("wrapper_target.c", '} else if (q[0] == 0x68 || (q[0] == 0xff && q[1] == 0x35)) {', '} else if (0) {'),
    ("wrapper_target.c", 'at = 4;', 'at = 0;'),
    ("wrapper_target.c", 'if (!global || global != own ||', 'if (!global ||'),
    ("wrapper_target.c", 'kind = "bnd_jmp_slot"; slot = address + at + 7', 'kind = "bnd_jmp_slot"; slot = address + at + 6'),
    ("wrapper_target.c", 'kind = "mov_r11_jmp"; slot = address + at + 7', 'kind = "mov_r11_jmp"; slot = address + at + 8'),
    # Double indirection: mov GOT(<entry>vector)(%rip),%rax; jmp *(%rax)
    ("wrapper_target.c", 'q[7] == 0xff && q[8] == 0x20', 'q[7] == 0xff && q[8] == 0x21'),
    ("wrapper_target.c", 'kind = "mov_rax_jmp_deref"; deref = 1; slot = address + at + 7', 'kind = "mov_rax_jmp_deref"; deref = 1; slot = address + at + 6'),
    ("wrapper_target.c", 'if (!vec) {', 'if (0) {'),
    ("wrapper_target.c", 'if (!vector_owner(vec, vec_path, &vec_base)) {', 'if (0) {'),
    ("wrapper_target.c", "m.perms[2] == 'x' || end.perms[2] == 'x'", '0'),
    ("wrapper_target.c", 'own_vector && vec == own_vector ? "own" : "foreign"', '"own"'),
    ("wrapper_target.c", 'dlsym(hw, vector_name)', 'dlsym(RTLD_DEFAULT, vector_name)'),
    ("wrapper_target.c", 'if (!next) { fprintf(out, "target\\t%s\\tnull_vector', 'if (0) { fprintf(out, "target\\t%s\\tnull_vector'),
    ("wrapper_target.c", 'strcmp(fp_owner, wrapper) == 0', 'strcmp(fp_owner, wrapper) != 0'),
    ("wrapper_target.py", '"mov_r11_jmp", "mov_rax_jmp_deref"}\nSLOT_KINDS', '"mov_r11_jmp"}\nSLOT_KINDS'),
    ("wrapper_target.py", 'check(row[5] == "own", ', 'check(True, '),
    ("wrapper_target.py", 'check(under(row[3], root), f"{path.name}: {current} vector outside', 'check(True or under(row[3], root), f"{path.name}: {current} vector outside'),
    ("wrapper_target.py", 'and c["hops"][-1][0] in DEREF_KINDS\n', '\n'),
    ("wrapper_target.py", 'check(len(c["vectors"]) == sum(h[0] in DEREF_KINDS for h in c["hops"]), ', 'check(True, '),
    ("wrapper_target.py", 'and len(c["vectors"]) == sum(h[0] in DEREF_KINDS for h in c["hops"][:-1])', ''),
]
killed = 0
for name, old, new in MUTANTS:
    src = (here / name).read_text()
    assert src.count(old) == 1, (name, old)
    with tempfile.TemporaryDirectory() as t:
        t = pathlib.Path(t)
        for f in ("wrapper_target.c", "wrapper_target.py", "test_wrapper_target.py"):
            shutil.copy(here / f, t / f)
        (t / name).write_text(src.replace(old, new))
        r = subprocess.run([sys.executable, "-I", str(t / "test_wrapper_target.py"), "WrapperTargetTests"],
                           capture_output=True, timeout=600)
        ok = r.returncode != 0
        killed += ok
        print(("killed  " if ok else "SURVIVED"), name, old[:70].replace("\n", " "))
print(f"{killed}/{len(MUTANTS)} mutants killed")
sys.exit(0 if killed == len(MUTANTS) else 1)
