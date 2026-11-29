#!/usr/bin/env python3
"""Synthetic tests for effective_gate.py (no MATLAB). No mock here is MATLAB evidence.

Run: python3 -I -B test_effective_gate.py
Every phase below is built in CPM probe 0d249fb3's record order. The gate must
accept only complete, qualified phases with the job's effective profile, and the
driver must run the before gate ahead of the first original Yale call.
"""
import pathlib
import re
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
ROOT = "/opt/hostedtoolcache/MATLAB/2026.2.999/x64"
PROVIDER = f"{ROOT}/bin/glnxa64/mkl.so"
IDENTITY = "2049\t4242\t123456"
DIGEST = "b" * 64
PINS = ["header\tmkl_service.h\t02ff230034b626727576886decbdce2a01b76728e59b9d708e884d5bd153e2c7",
        "header\tmkl_types.h\t0039030497854ba329fe20f6a89bef50c9ab3901f44a1aaef39fbc842a1a0cc4",
        "constant\tMKL_DOMAIN_BLAS\t1\tmkl_types.h:119", "constant\tMKL_DOMAIN_LAPACK\t5\tmkl_types.h:123",
        "constant\tMKL_CBWR_BRANCH\t1\tmkl_types.h:128", "constant\tMKL_CBWR_ALL\t-1\tmkl_types.h:129"]
SYMBOLS = ("MKL_Get_Max_Threads", "MKL_Domain_Get_Max_Threads", "MKL_Get_Dynamic",
           "MKL_Get_Version_String", "MKL_CBWR_Get")
BACKEND = ("dgemm_", "ddot_", "dgeqrf_", "dpotrf_")


def phase(branch=3, values=None, digest_post=DIGEST):
    queries = {"MKL_Get_Max_Threads": "1", "MKL_Domain_Get_Max_Threads:BLAS": "1",
               "MKL_Domain_Get_Max_Threads:LAPACK": "1", "MKL_Get_Dynamic": "1",
               "MKL_Get_Version_String": "Intel(R) oneAPI MKL 2025.3",
               "MKL_CBWR_Get:BRANCH": str(branch), "MKL_CBWR_Get:ALL": str(branch), **(values or {})}

    def check(name, digest):
        return [f"symbol\t{name}\t{s}\t{PROVIDER}\tr-xp" for s in SYMBOLS] + [
            f"digest\t{name}\t{PROVIDER}\t{digest}\t123456"]
    rows = [*PINS, "native_getenv\tMKL_NUM_THREADS\t<empty>", "native_getenv\tOMP_NUM_THREADS\t1",
            "native_getenv\tMKL_CBWR\tCOMPATIBLE", "native_getenv\tMKL_VERBOSE\t<unset>",
            f"library\t{PROVIDER}\t{IDENTITY}", "provider_precheck\tsame_mapped_provider",
            *check("precheck", DIGEST)]
    for name, value in queries.items():
        rows += [f"library\t{PROVIDER}\t{IDENTITY}", f"query\t{name}\t{value}\t{PROVIDER}"]
    rows += [f"library\t{PROVIDER}\t{IDENTITY}", *check("postcheck", digest_post),
             "provider_postcheck\tsame_mapped_provider", "native_getenv\tMKL_NUM_THREADS\t<empty>"]
    rows += [f"backend\t{scope}\t{name}\t" + (f"{PROVIDER}\tr-xp" if scope == "provider" else "unresolved\t-")
             for name in BACKEND for scope in ("provider", "global")]
    return ("\n".join(rows) + "\n").encode()


def gate(directory, which, cbwr, before=None, after=None):
    out = directory / "out"
    out.mkdir(exist_ok=True)
    for name, data in (("mkl_before.tsv", before), ("mkl_after.tsv", after)):
        path = out / name
        if data is None:
            path.unlink(missing_ok=True)
        else:
            path.write_bytes(data)
    result = subprocess.run([sys.executable, "-I", "-B", str(directory / "effective_gate.py"), which, str(out), cbwr],
                            capture_output=True)
    verdict = out / {"before": "precall_gate.txt", "after": "postcall_gate.txt"}[which]
    return result.returncode, verdict.read_bytes() if verdict.exists() else None


def main():
    count = 0
    with tempfile.TemporaryDirectory(prefix="effective-gate-test-") as temp:
        work = pathlib.Path(temp)
        for name in ("effective_gate.py", "hash_loaded.py"):
            (work / name).write_bytes((HERE / name).read_bytes())
        for cbwr, branch, other in (("COMPATIBLE", 3, 1), ("DEFAULT", 1, 3)):
            good = phase(branch)
            assert gate(work, "before", cbwr, good) == (0, b"PRECALL_EFFECTIVE_PROFILE_MATCH\n")
            assert gate(work, "after", cbwr, good, good) == (0, b"POSTCALL_EFFECTIVE_PROFILE_MATCH\n")
            text = good.decode()
            provider_digest = f"digest\tprecheck\t{PROVIDER}\t{DIGEST}\t123456"
            # D3 hold (29 Nov): everything the MATLAB-side check missed fails before any original call.
            before_negatives = {
                "digest_unavailable": text.replace(provider_digest, f"digest_unavailable\tprecheck\t{PROVIDER}"),
                "digest missing": text.replace(provider_digest + "\n", ""),
                "pre/post digest differ": phase(branch, digest_post="c" * 64).decode(),
                "noload_unavailable": text.replace("provider_precheck", f"noload_unavailable\t{ROOT}/bin/glnxa64/libmwblas.so\nprovider_precheck", 1),
                "query_unavailable": text + "query_unavailable\tMKL_Get_Max_Threads\tmissing\n",
                "header missing": text.replace(PINS[0] + "\n", ""),
                "header digest wrong": text.replace(PINS[1], PINS[1][:-1] + "0"),
                "constant wrong": text.replace("MKL_CBWR_ALL\t-1", "MKL_CBWR_ALL\t1"),
                "symbol missing": text.replace(f"symbol\tprecheck\tMKL_Get_Dynamic\t{PROVIDER}\tr-xp\n", ""),
                "symbol writable": text.replace(f"symbol\tpostcheck\tMKL_CBWR_Get\t{PROVIDER}\tr-xp", f"symbol\tpostcheck\tMKL_CBWR_Get\t{PROVIDER}\trw-p"),
                "dynamic 2": phase(branch, {"MKL_Get_Dynamic": "2"}).decode(),
                "dynamic empty": phase(branch, {"MKL_Get_Dynamic": ""}).decode(),
                "version empty": phase(branch, {"MKL_Get_Version_String": " "}).decode(),
                "dynamic missing": text.replace(f"query\tMKL_Get_Dynamic\t1\t{PROVIDER}\n", ""),
                "threads 2": phase(branch, {"MKL_Get_Max_Threads": "2"}).decode(),
                "LAPACK threads 2": phase(branch, {"MKL_Domain_Get_Max_Threads:LAPACK": "2"}).decode(),
                "branch other profile": phase(other).decode(),
                "branch AUTO": phase(branch, {"MKL_CBWR_Get:BRANCH": "2", "MKL_CBWR_Get:ALL": "2"}).decode(),
                "ALL STRICT bit": phase(branch, {"MKL_CBWR_Get:ALL": "65539"}).decode(),
                "unqualified precheck": text.replace("provider_precheck\tsame_mapped_provider", "provider_precheck\tunqualified"),
                "postcheck missing": text.replace("provider_postcheck\tsame_mapped_provider\n", ""),
                "backend record missing": text.replace(f"backend\tglobal\tdpotrf_\tunresolved\t-\n", ""),
                "mixed provider": text.replace(f"query\tMKL_CBWR_Get:ALL\t{branch}\t{PROVIDER}", f"query\tMKL_CBWR_Get:ALL\t{branch}\t{ROOT}/bin/glnxa64/libmwblas.so"),
                "provider outside root": text.replace(PROVIDER, "/usr/lib/libmkl_rt.so"),
                "unknown record": text + "setter\tMKL_Set_Num_Threads\t1\n",
                "CR": text.replace("\n", "\r\n"),
                "no final LF": text[:-1],
                "empty": "",
                "not UTF-8": None,
            }
            for label, bad in before_negatives.items():
                data = b"\xff" + good if bad is None else bad.encode()
                code, verdict = gate(work, "before", cbwr, data)
                assert code == 1 and verdict is not None and verdict.startswith(b"PRECALL_REFUSED: ") \
                    and verdict.endswith(b"\n") and verdict.count(b"\n") == 1 and b"\r" not in verdict, (cbwr, label, code, verdict)
                count += 1
            code, verdict = gate(work, "before", cbwr, None)
            assert code == 1 and verdict.startswith(b"PRECALL_REFUSED: FileNotFoundError"), verdict
            # After: both phases, provider/identity/bytes unchanged across phases, profile in both.
            moved = good.replace(IDENTITY.encode(), b"2049\t4243\t123456")
            for label, (before, after) in {
                    "after threads 2": (good, phase(branch, {"MKL_Get_Max_Threads": "2"})),
                    "after branch other": (good, phase(other)),
                    "after digest differs": (good, phase(branch).replace(DIGEST.encode(), b"d" * 64)),
                    "after identity moved": (good, moved),
                    "after missing": (good, None),
                    "before refused": (phase(branch, {"MKL_Get_Dynamic": "2"}), good)}.items():
                code, verdict = gate(work, "after", cbwr, before, after)
                assert code == 1 and verdict.startswith(b"POSTCALL_REFUSED: ") and verdict.count(b"\n") == 1, (label, verdict)
                count += 1
            for argv in ([], ["before"], ["middle", "out", cbwr], ["before", "out", "compatible"], ["before", "out", ""],
                         ["before", "out", cbwr, "extra"]):
                result = subprocess.run([sys.executable, "-I", "-B", str(work / "effective_gate.py"), *argv], capture_output=True)
                assert result.returncode == 2, argv
        # A validator that is not CPM's pinned bytes is refused before it runs.
        (work / "hash_loaded.py").write_bytes((HERE / "hash_loaded.py").read_bytes() + b"\n")
        code, verdict = gate(work, "before", "COMPATIBLE", phase(3))
        assert code == 1 and b"differs from the pinned CPM validator" in verdict, verdict
    # Driver order: census first, then the before probe, then the before gate, then any Yale
    # source path or original call; the after gate follows the last case and the after probe.
    driver = (HERE / "run_yale36_original_only.m").read_text()
    body = driver.split("\nfunction ", 1)[0]

    def at(pattern, unique=True):
        found = [m.start() for m in re.finditer(pattern, body)]
        assert found and (len(found) == 1 or not unique), (pattern, len(found))
        return found[0]
    order = [at(r"fopen\('/proc/self/cmdline'"), at(r"mkl_probe\(matlabroot,fullfile\(outdir,'mkl_before\.tsv'\)\);"),
             at(r"run_effective_gate\(root,'before',outdir,cbwr\);"), at(r"addpath\(fullfile\(upstream", unique=False),
             at(r"primary = capture_profile\("), at(r"mkl_probe\(matlabroot,fullfile\(outdir,'mkl_after\.tsv'\)\);"),
             at(r"run_effective_gate\(root,'after',outdir,cbwr\);"),
             at(r"write_json\(fullfile\(outdir,'provenance\.json'\),provenance\);\nend")]
    assert order == sorted(order), order
    assert "capture_profile(" not in body[:order[2]] and "check_effective_mkl" not in driver
    helper = driver.split("\nfunction run_effective_gate(root,phase,outdir,cbwr)\n", 1)[1].split("\nend\n", 1)[0]
    assert "/usr/bin/env -u LD_LIBRARY_PATH -u LD_PRELOAD /usr/bin/python3 -I -B" in helper
    assert "assert(status == 0 && isequal(text,uint8([matches.(phase) newline]))" in helper
    assert not re.search(r"(?i)set_num_threads|cbwr_set|set_dynamic|mkl_set", driver)
    print(f"PASS: effective_gate.py, {count} refusals before/after (both profiles), pinned validator only, "
          "driver runs the before gate ahead of the first original call")


if __name__ == "__main__":
    main()
