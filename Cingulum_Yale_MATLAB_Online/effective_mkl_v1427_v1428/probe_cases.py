"""Synthetic probe-phase cases shared by test_hash_loaded.py and test_arm_receipt.py.

build() returns {name: (before_rows, after_rows, expected, job_profile)}. A row
list of None means the phase file is absent. expected is True (qualified, OWNS_ALL,
effective profile match), False (provider evidence unqualified), "profile"
(qualified, profile mismatch), "backend-unproven" (qualified, profile match,
backend unproven), or a job-label case: "unset" (job MKL_CBWR unset, a match:
the effective mode is judged, not the label), "AUTO" and "empty" (unsupported
job labels, qualified with a profile mismatch). job_profile is the job's
MKL_CBWR (None when unset).

The fixtures describe the pinned genuine build: provider bin/glnxa64/mkl.so,
the oneMKL 2025.3 build 20251007 version string, internal mkl_serv_* thread
getters and MKL_CBWR_Get reporting AUTO (2). The test supplies the mock
provider's own digest and size as the pinned ones.
"""
import pathlib

NAMES = ("mkl_serv_get_max_threads", "mkl_serv_domain_get_max_threads", "mkl_serv_get_dynamic",
         "MKL_Get_Version_String", "MKL_CBWR_Get")
VERSION = ("Intel(R) oneAPI Math Kernel Library Version 2025.3-Product Build 20251007 "
           "for Intel(R) 64 architecture applications")
BACKEND = ("dgemm_", "ddot_", "dgeqrf_", "dpotrf_")
PINS = ["header\tmkl_service.h\t02ff230034b626727576886decbdce2a01b76728e59b9d708e884d5bd153e2c7",
        "header\tmkl_types.h\t0039030497854ba329fe20f6a89bef50c9ab3901f44a1aaef39fbc842a1a0cc4",
        "constant\tMKL_DOMAIN_BLAS\t1\tmkl_types.h:119", "constant\tMKL_DOMAIN_LAPACK\t5\tmkl_types.h:123",
        "constant\tMKL_CBWR_BRANCH\t1\tmkl_types.h:128", "constant\tMKL_CBWR_ALL\t-1\tmkl_types.h:129",
        "constant\tMKL_CBWR_BRANCH_OFF\t1\tmkl_types.h:137", "constant\tMKL_CBWR_AUTO\t2\tmkl_types.h:138",
        "constant\tMKL_CBWR_COMPATIBLE\t3\tmkl_types.h:139"]


# Cases whose only defect is against the files on disk: they pass the shared
# structural validator and only hash_loaded.post_run() can refuse them.
# Each maps to hash_loaded's exact provider_qualification_error.txt.
# The in-process digests equal the pinned digest here, so that case alone also
# needs the provider's bytes flipped in place (same size) before the run.
POST_RUN_ONLY = {
    "both phases: in-process digests agree but differ from post-run":
        "PostRunError: ValueError: post-run provider digest differs from in-process digest\n",
    "both phases: identity disagrees with the file on disk":
        "PostRunError: ValueError: library identity differs from post-run stat\n",
}


def build(provider, other, outside, root, identity, digest):
    """identity(path) -> (dev, inode, size); digest(path) -> (sha256 hex, size)."""
    def record(path, alias=None, shift=(0, 0, 0)):
        values = [value + delta for value, delta in zip(identity(path), shift)]
        return "library\t{}\t{}\t{}\t{}".format(alias or path, *values)

    def fixture(path, alias=None, shift=(0, 0, 0)):
        library = record(path, alias, shift)
        path = alias or path
        return [
            library,
            "provider_precheck\tsame_mapped_provider",
            library,
            f"query\tmkl_serv_get_max_threads\t1\t{path}",
            f"query\tmkl_serv_domain_get_max_threads:BLAS\t1\t{path}",
            f"query\tmkl_serv_domain_get_max_threads:LAPACK\t1\t{path}",
            f"query\tmkl_serv_get_dynamic\t1\t{path}",
            f"query\tMKL_Get_Version_String\t{VERSION}\t{path}",
            f"query\tMKL_CBWR_Get:BRANCH\t2\t{path}",
            f"query\tMKL_CBWR_Get:ALL\t2\t{path}",
            library,
            "provider_postcheck\tsame_mapped_provider",
        ]

    def extras(path, phase, alias=None):
        hexdigest, size = digest(path)
        path = alias or path
        return ([f"symbol\t{phase}\t{name}\t{path}\tr-xp" for name in NAMES]
                + [f"digest\t{phase}\t{path}\t{hexdigest}\t{size}"])

    def wrap(rows, path=provider, owners=None, glob=None, alias=None):
        if rows is None:
            return None
        result = PINS + list(rows)
        for marker, phase, offset in (("provider_precheck\tsame_mapped_provider", "precheck", 1),
                                      ("provider_postcheck\tsame_mapped_provider", "postcheck", 0)):
            if marker in result:
                at = result.index(marker) + offset
                result[at:at] = extras(path, phase, alias)
        path = alias or path
        owners = owners or {}
        result += [f"backend\tprovider\t{name}\t{owners.get(name, path)}\tr-xp" for name in BACKEND]
        glob = glob or {}
        result += [f"backend\tglobal\t{name}\t{glob[name][0]}\t{glob[name][1]}" if name in glob
                   else f"backend\tglobal\t{name}\tunresolved\t-" for name in BACKEND]
        return result

    good = fixture(provider)
    branch_off = [row.replace("\t2\t", "\t1\t") if "MKL_CBWR_Get" in row else row for row in good]
    compatible = [row.replace("\t2\t", "\t3\t") if "MKL_CBWR_Get" in row else row for row in good]

    def replace(index, value):
        result = good.copy()
        result[index] = value
        return result

    cases = {
        "good": (good, True),
        "missing provider column": (replace(6, "query\tmkl_serv_get_dynamic\t1"), False),
        "all phase identity missing": ([r for r in good if not r.startswith("library\t")], False),
        "invalid global limit": (replace(3, good[3].replace("\t1\t", "\tnonsense\t")), False),
        "zero BLAS limit": (replace(4, good[4].replace("\t1\t", "\t0\t")), False),
        "negative LAPACK limit": (replace(5, good[5].replace("\t1\t", "\t-2\t")), False),
        "overflow C int": (replace(3, good[3].replace("\t1\t", "\t2147483648\t")), False),
        "noninteger thread limit": (replace(3, good[3].replace("\t1\t", "\t1.0\t")), False),
        "invalid dynamic flag": (replace(6, good[6].replace("\t1\t", "\t2\t")), False),
        "dynamic flag 17": (replace(6, good[6].replace("\t1\t", "\t17\t")), False),
        "empty version": (replace(7, good[7].replace(VERSION, "")), False),
        "blank version": (replace(7, good[7].replace(VERSION, "  ")), False),
        "extra query column": (replace(6, good[6] + "\textra"), False),
        "duplicate query": (replace(6, good[3]), False),
        "missing query": (good[:6] + good[7:], False),
        "unavailable query": (good + ["query_unavailable\tmkl_serv_get_dynamic\tmissing"], False),
        "unqualified postcheck": (replace(11, "provider_postcheck\tunqualified"), False),
        "duplicate check": (good + [good[11]], False),
        "query outside checks": (good[:1] + [good[3], good[1], good[2]] + good[4:], False),
        "missing postquery identity": (good[:10] + good[11:], False),
        "missing prequery identity": (good[:2] + good[3:], False),
        "only identity moved before the precheck": ([good[0]] + [r for r in good if not r.startswith("library\t")], False),
        "mixed query provider": (replace(6, good[6].replace(str(provider), str(other))), False),
        "zero size identity": (replace(10, record(provider).rsplit("\t", 1)[0] + "\t0"), False),
        "size identity disagrees with digest": (replace(10, record(provider).rsplit("\t", 1)[0]
                                                         + f"\t{identity(provider)[2] + 1}"), False),
        "zero inode identity": (replace(10, "library\t{}\t0\t0\t{}".format(provider, identity(provider)[2])), False),
        "malformed identity": (replace(10, record(provider).rsplit("\t", 1)[0] + "\tx"), False),
        "leading zero identity": (replace(10, record(provider).rsplit("\t", 1)[0] + f"\t0{identity(provider)[2]}"), False),
        "missing CBWR branch": (good[:8] + good[9:], False),
        "missing CBWR all": (good[:9] + good[10:], False),
        "duplicate CBWR branch": (replace(9, good[8]), False),
        "noninteger CBWR": (replace(8, good[8].replace("\t2\t", "\tCOMPATIBLE\t")), False),
        "overflow CBWR": (replace(8, good[8].replace("\t2\t", "\t2147483648\t")), False),
        "leading zero CBWR": (replace(8, good[8].replace("\t2\t", "\t03\t")), False),
        "mixed CBWR provider": (replace(9, good[9].replace(str(provider), str(other))), False),
        "unavailable CBWR": (good + ["query_unavailable\tMKL_CBWR_Get\tmissing"], False),
        "CBWR COMPATIBLE after": (replace(8, good[8].replace("\t2\t", "\t3\t")), "profile"),
        "CBWR branch off after": (replace(8, good[8].replace("\t2\t", "\t1\t")), "profile"),
        "CBWR AVX2 all after": (replace(9, good[9].replace("\t2\t", "\t10\t")), "profile"),
        "CBWR error code after": (replace(8, good[8].replace("\t2\t", "\t-2\t")), "profile"),
        "CBWR AUTO with strict bit after": (replace(9, good[9].replace("\t2\t", "\t65538\t")), "profile"),
        "dynamic flag changes after": (replace(6, good[6].replace("\t1\t", "\t0\t")), "dynamic"),
        "two global threads after": (replace(3, good[3].replace("\t1\t", "\t2\t")), "profile"),
        "two LAPACK threads after": (replace(5, good[5].replace("\t1\t", "\t2\t")), "profile"),
        "noncanonical query provider": (replace(6, good[6].replace(str(provider), str(root) + "/./libmkl.so")), False),
        "dot-dot query provider": (replace(6, good[6].replace(str(provider), str(root) + "/x/../libmkl.so")), False),
        "unknown external query provider": (replace(6, good[6].replace(str(provider), str(outside))), False),
        "missing phase": (None, False),
        "unset job label, effective AUTO": (good, "unset"),
        "unsupported job label AUTO": (good, "AUTO"),
        "empty job label": (good, "empty"),
        "COMPATIBLE label but effective branch off": (branch_off, "profile"),
        "COMPATIBLE label but effective COMPATIBLE": (compatible, "profile"),
        "unset label and effective branch off": (branch_off, "unset-profile"),
    }
    cases = {name: (wrap(rows), expected) for name, (rows, expected) in cases.items()}
    cases["different provider across phases"] = (wrap(fixture(other), other), False)
    for label, alias in (("dot-dot", f"{root}/sub/../{pathlib.PurePosixPath(provider).name}"),
                         ("dot", f"{root}/./{pathlib.PurePosixPath(provider).name}"),
                         ("double slash", f"{root}//{pathlib.PurePosixPath(provider).name}")):
        cases[f"both phases: {label} provider path throughout"] = (wrap(fixture(provider, alias), alias=alias), False)
    cases["both phases: identity disagrees with the file on disk"] = (wrap(fixture(provider, shift=(0, 1, 0))), False)
    wrapped = wrap(good)

    def unqualified(path, branch, every, record_path=None):
        """A phase whose precheck failed: raw CBWR reads are still recorded."""
        record_path = record_path or str(path)
        return ["provider_precheck\tunqualified",
                f"unqualified_record\tMKL_CBWR_Get:BRANCH\t{branch}\t{record_path}",
                f"unqualified_record\tMKL_CBWR_Get:ALL\t{every}\t{record_path}"] + [
                f"query_unavailable\t{name}\tprovider_set_unqualified" for name in NAMES]

    def edit(old, new):
        rows = wrapped.copy()
        rows[rows.index(old)] = new
        return rows

    def without(prefix):
        return [r for r in wrapped if not r.startswith(prefix)]
    symbol = f"symbol\tprecheck\tMKL_CBWR_Get\t{provider}\tr-xp"
    post_digest = [r for r in wrapped if r.startswith("digest\tpostcheck")][0]
    first_query = [r for r in wrapped if r.startswith("query\t")][0]
    first_version = [r for r in wrapped if r.startswith("query\tMKL_Get_Version_String")][0]
    cases.update({
        "missing header pin": (without("header\tmkl_types.h"), False),
        "wrong header pin": (edit(PINS[0], PINS[0][:-1] + "8"), False),
        "wrong domain constant": (edit(PINS[3], "constant\tMKL_DOMAIN_LAPACK\t4\tmkl_types.h:123"), False),
        "wrong constant line": (edit(PINS[2], "constant\tMKL_DOMAIN_BLAS\t1\tmkl_types.h:120"), False),
        "wrong CBWR ALL constant": (edit(PINS[5], "constant\tMKL_CBWR_ALL\t4294967295\tmkl_types.h:129"), False),
        "missing constant": (without("constant\tMKL_CBWR_BRANCH"), False),
        "constant after precheck": ([r for r in wrapped if r != PINS[2]][:12] + [PINS[2]] + [r for r in wrapped if r != PINS[2]][12:], False),
        "missing precheck symbol": ([r for r in wrapped if r != symbol], False),
        "missing postcheck symbols": (without("symbol\tpostcheck"), False),
        "read-only symbol mapping": (edit(symbol, symbol.replace("r-xp", "r--p")), False),
        "writable executable symbol": (edit(symbol, symbol.replace("r-xp", "rwxp")), False),
        "symbol in other provider": (edit(symbol, symbol.replace(str(provider), str(other))), False),
        "symbol after first query": ([r for r in wrapped if r != symbol][:wrapped.index(first_query)]
                                     + [symbol] + [r for r in wrapped if r != symbol][wrapped.index(first_query):], False),
        "provider bytes changed during queries": (edit(post_digest, post_digest.replace(post_digest.split("\t")[3], "0" * 64)), False),
        "in-process digest disagrees with post-run": ([r if not r.startswith("digest\t") else
            r.replace(r.split("\t")[3], "1" * 64) for r in wrapped], False),
        "digest size wrong": ([r if not r.startswith("digest\t") else r.rsplit("\t", 1)[0] + "\t7" for r in wrapped], False),
        "digest unavailable": (without("digest\tprecheck") + [f"digest_unavailable\tprecheck\t{provider}"], False),
        "noload unavailable for the provider (after)": (wrapped + [f"noload_unavailable\t{provider}"], False),
        "noload unavailable before the queries (after)": ([wrapped[0], f"noload_unavailable\t{provider}"] + wrapped[1:], False),
        "before only: noload unavailable for the provider": (wrapped + [f"noload_unavailable\t{provider}"], False),
        "before only: noload unavailable for another library": ([f"noload_unavailable\t{other}"] + wrapped, False),
        "both phases: noload unavailable (before phase too)": ([f"noload_unavailable\t{other}"] + wrapped, False),
        "missing digest": (without("digest\tpostcheck"), False),
        "missing backend record": (without("backend\tglobal\tdpotrf_"), False),
        "duplicate backend record": (wrapped + [wrapped[-1]], False),
        "backend before postcheck": ([wrapped[-1]] + wrapped[:-1], False),
        "unknown probe record": (wrapped + ["mystery\tvalue"], False),
        "extra library outside the root": (wrapped + [record(other, str(outside))], False),
        "extra library with a dot-dot path": (wrapped + [record(other, f"{root}/sub/../x.so")], False),
        "extra library equal to the root": (wrapped + [record(other, str(root))], False),
        "other library identity differs across phases": (wrapped + [record(other, shift=(0, 0, 1))], False),
        "native_getenv extra column": (wrapped + ["native_getenv\tMKL_NUM_THREADS\t1\tx"], False),
        "empty line": (wrapped + [""], False),
        "both phases: empty": ([], False),
        "global LAPACK defined by another object": (wrap(good, provider, glob={"dgeqrf_": (other, "r-xp")}), "backend-unproven"),
        "global BLAS not executable-mapped": (wrap(good, provider, glob={"ddot_": (provider, "not_executable_mapped")}), "backend-unproven"),
        "global BLAS owner appears only after the queries": (wrap(good, provider, glob={"dgemm_": (provider, "r-xp")}), "backend-unproven"),
        "BLAS owned by another object": (wrap(good, provider, {"dgemm_": other}), "backend-unproven"),
        "both phases: global LAPACK defined by another object":
            (wrap(good, provider, glob={"dgeqrf_": (other, "r-xp")}), "backend-unproven"),
        "both phases: global BLAS resolves to the provider":
            (wrap(good, provider, glob={"dgemm_": (provider, "r-xp")}), True),
        "both phases: in-process digests agree but differ from post-run": (wrapped, False),
        "both phases: in-process digests agree but are not the pinned build":
            ([r if not r.startswith("digest\t") else r.replace(r.split("\t")[3], "1" * 64)
              for r in wrapped], False),
        "version string of another build": (edit(first_version, first_version.replace(
            "Version 2025.3-Product Build 20251007", "Version 2026.0-Product Build 20260401")), False),
        "version string without a build": (edit(first_version, first_version.replace(VERSION, "synthetic")), False),
        "version string with the build in another word order": (edit(first_version, first_version.replace(
            VERSION, "Build 20251007 Version 2025.3-Product")), False),
        "both phases: provider is another library": (wrap(fixture(other), other), False),
        "both phases: provider under a pinned-looking directory but another name": (
            wrap(fixture(provider, str(pathlib.PurePosixPath(provider).with_name("mkl.so.bak")),),
                 alias=str(pathlib.PurePosixPath(provider).with_name("mkl.so.bak"))), False),
        "both phases: unqualified with raw CBWR records": (
            wrap(unqualified(provider, 2, 2)), False),
        "unqualified phase with raw CBWR records, non-AUTO": (
            wrap(unqualified(provider, 3, 1)), False),
        "unqualified phase with a malformed raw CBWR record": (
            wrap(unqualified(provider, "x", 2)), False),
        "unqualified phase with a duplicate raw CBWR record": (
            wrap(unqualified(provider, 2, 2) + [f"unqualified_record\tMKL_CBWR_Get:ALL\t2\t{provider}"]), False),
        "unqualified phase with a raw CBWR record outside the root": (
            wrap(unqualified(provider, 2, 2, str(outside))), False),
        "raw CBWR record inside a qualified phase": (
            wrapped[:-8] + [f"unqualified_record\tMKL_CBWR_Get:ALL\t2\t{provider}"] + wrapped[-8:], False),
        "raw record for another name": (
            wrap(unqualified(provider, 2, 2) + [f"unqualified_record\tmkl_serv_get_dynamic\t1\t{provider}"]), False),
        "both phases: native_getenv record": (wrapped + ["native_getenv\tMKL_NUM_THREADS\t1"], True),
    })
    result = {}
    for name, (after, expected) in cases.items():
        before = wrap(good)
        if name.startswith("both phases: "):
            before = after
        if name.startswith("before only: "):
            before, after = after, wrapped
        if name == "other library identity differs across phases":
            before = wrapped + [record(other)]
        profile = {"unset": None, "unset-profile": None, "AUTO": "AUTO", "empty": ""}.get(expected, "COMPATIBLE")
        result[name] = (before, after, expected, profile)
    return result


def text(rows):
    return None if rows is None else "".join(row + "\n" for row in rows)
