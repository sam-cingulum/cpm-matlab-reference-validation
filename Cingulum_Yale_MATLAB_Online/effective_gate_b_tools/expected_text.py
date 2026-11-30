"""What the gate B workflows and MATLAB files must say, written by hand for test_workflows.py.

make_workflows.py never reads or writes this file. It re-pins whatever the suite files say, so its output can't
show that a change is wrong: regenerating makes any change look consistent. Every text and hash here is
therefore changed by hand, in the same commit as the change that a reviewer reads.

In the workflow texts, <V>, <DIR>, <RUN> and <SUFFIXES> stand for the values in SUITES.
"""

SUITES = {
    "matlab-r2026b-mixed-regress-v1427-effective-mkl.yml": {
        "<V>": "V1427", "<DIR>": "mixed_regress_v1427_effective", "<RUN>": "run_v1427",
        "<SUFFIXES>": "words:bin fields:csv status:tsv",
        "<TITLE>": "fresh mixed regress holdout"},
    "matlab-r2026b-gammaln-v1428-effective-mkl.yml": {
        "<V>": "V1428", "<DIR>": "gammaln_v1428_effective", "<RUN>": "run_v1428",
        "<SUFFIXES>": "words:bin status:tsv",
        "<TITLE>": "positive-real gammaln holdout"},
}

# Everything before the first step.
HEADER = '''name: "MATLAB R2026b <V> <TITLE>, effective MKL gate B"
on:
  workflow_dispatch:
permissions:
  contents: read
env:
  MKL_NUM_THREADS: "1"
  OMP_NUM_THREADS: "1"
  # The job label only: the gate judges the effective mode MKL reports in process (AUTO), not this label.
  MKL_CBWR: COMPATIBLE
  # Backend rule, ruled by Sam 30 Nov 2026: each BLAS/LAPACK wrapper entry point must be proven to reach the
  # qualified provider by wrapper_target.py (fails closed without a reviewed proof; verify_effective.py).
  CPM_BACKEND_RULE: WRAPPER_TO_PROVIDER
jobs:
  original-only:
    strategy:
      fail-fast: false
      # A hosted runner's CPU cannot be chosen: a job on an unapproved CPU refuses before MATLAB. Replicas
      # give every OS a chance at an approved CPU; the private scorer takes the lowest-numbered replica on
      # AMD EPYC 7763, else on 9V45, whatever its outcome (README), and rerunning is never done.
      max-parallel: 6
      matrix:
        os: [ubuntu-22.04, ubuntu-24.04]
        replica: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14]
    runs-on: ${{ matrix.os }}
    env:
      CPM_MATRIX_OS: ${{ matrix.os }}
    timeout-minutes: 30
    steps:
'''

# The first line of every step, in order.
STEP_LINES = [
    "      - uses: actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683",
    "      - name: Refuse an undecided backend rule and pin every suite file",
    "      - name: Reject CPUs outside the approved AMD 7763 or 9V45 pool",
    "      - name: Regenerate and verify immutable inputs",
    "      - uses: matlab-actions/setup-matlab@f9e43010f1ae678f7cfa0542fe2a4f60f7d1ad8d",
    "      - name: Enforce the genuine original binaries, the pinned MKL build and the action bundles, without a PATH shim",
    "      - name: Static record of MATLAB's BLAS/LAPACK wrapper libraries, before MATLAB starts (record only)",
    "      - name: Execute two original MATLAB repetitions",
    "      - name: Qualify the pinned MKL provider, the effective profile, the wrapper targets and the backend rule",
    "      - name: Compare repetitions and write manifest",
    "      - name: Preserve original evidence and rejected CPU diagnostic",
    "      - name: Bind uploaded artifact identity to the successful matrix job",
]

# Whole steps. <FILES> is the suite's sorted file names.
CPU_STEP = r'''      - name: Reject CPUs outside the approved AMD 7763 or 9V45 pool
        shell: bash
        run: |
          set -euo pipefail
          d=Cingulum_Yale_MATLAB_Online/<DIR>
          mkdir -p "$d/out"
          { echo "Genuine original GitHub run=$GITHUB_RUN_ID"; echo "Public source commit=$GITHUB_SHA"; echo "Public ref=$GITHUB_REF"; echo "Run attempt=$GITHUB_RUN_ATTEMPT"; echo "Job key=$GITHUB_JOB"; echo "Job OS=${{ matrix.os }}"; echo "Replica=${{ matrix.replica }}"; echo "CBWR label=$MKL_CBWR"; echo "Backend rule=$CPM_BACKEND_RULE"; lscpu; uname -a; } > "$d/out/original_cpu.txt"
          (cd "$d" && sha256sum <FILES>) >> "$d/out/original_cpu.txt"
          model="$(lscpu | sed -n 's/^Model name:[[:space:]]*//p' | head -1)"
          if ! printf '%s' "$model" | grep -Eq '^AMD EPYC (7763|9V45)( [A-Za-z0-9-]+)*$'; then
            echo "<V> rejected unapproved CPU $model" >&2
            exit 86
          fi
'''

ENFORCE_STEP = r'''      - name: Enforce the genuine original binaries, the pinned MKL build and the action bundles, without a PATH shim
        shell: bash
        run: |
          set -euo pipefail
          d=Cingulum_Yale_MATLAB_Online/<DIR>
          file="$(find /opt/hostedtoolcache/MATLAB -name libmwmathspec.so -type f -print -quit)"
          test -n "$file"
          echo "625bc659a790963d52dca039c66bcbde68c319caba37f89b85dd977c6a3be848  $file" | sha256sum -c -
          # The one MKL build the rulings cover (inventory run 46253901459; probed in process by run 46316546091).
          mkl="$(dirname "$file")/mkl.so"
          test "$(stat -c %s "$mkl")" = 59532072
          echo "afbb1eb0bf3423ab2b049f10047f1d89de097848ded1dd25db060baf81427d04  $mkl" | sha256sum -c -
          real_matlab="$(readlink -f "$(command -v matlab)")"
          test -x "$real_matlab"
          case "$real_matlab" in /opt/hostedtoolcache/MATLAB/*) ;; *) echo 'Unexpected MATLAB executable location' >&2; exit 87 ;; esac
          actions_dir="$(dirname "$RUNNER_WORKSPACE")/_actions/matlab-actions"
          setup_bundle="$actions_dir/setup-matlab/f9e43010f1ae678f7cfa0542fe2a4f60f7d1ad8d/dist/setup/index.js"
          run_bundle="$actions_dir/run-command/bfa857648f4895aa98a446fe41c85e0788421ed5/dist/index.js"
          helper="$actions_dir/run-command/bfa857648f4895aa98a446fe41c85e0788421ed5/dist/bin/glnxa64/run-matlab-command"
          printf '%s  %s\n' '353b7e6f100697279efc400afb2e8c1ea8339b414e48343826af7a3aca374c90' "$setup_bundle" '6d250ed80a4d93a1e8c23057f9b8285be8d4171ad33aecd28d85db218388a491' "$run_bundle" '9450d17e364086ae75dce1fb2e324c969667d862109dfcdfe7fe4b9333f90afd' "$helper" | sha256sum -c -
          test "${MKL_NUM_THREADS-}" = 1
          test "${OMP_NUM_THREADS-}" = 1
          test "${MKL_CBWR-}" = COMPATIBLE
          test -z "${MKL_VERBOSE+x}"
          {
            sha256sum "$file" "$mkl" "$real_matlab"
            printf 'Setup action bundle SHA=353b7e6f100697279efc400afb2e8c1ea8339b414e48343826af7a3aca374c90\nRun action bundle SHA=6d250ed80a4d93a1e8c23057f9b8285be8d4171ad33aecd28d85db218388a491\nRun action helper SHA=9450d17e364086ae75dce1fb2e324c969667d862109dfcdfe7fe4b9333f90afd\n'
            printf 'Workflow pre-action MKL_NUM_THREADS=%s\n' "${MKL_NUM_THREADS-}"
            printf 'Workflow pre-action OMP_NUM_THREADS=%s\n' "${OMP_NUM_THREADS-}"
            printf 'Workflow pre-action MKL_CBWR=%s\n' "${MKL_CBWR-}"
          } >> "$d/out/original_cpu.txt"
'''

MATLAB_STEP = r'''      - name: Execute two original MATLAB repetitions
        timeout-minutes: 15
        uses: matlab-actions/run-command@bfa857648f4895aa98a446fe41c85e0788421ed5
        with:
          startup-options: -singleCompThread
          generate-summary: false
          command: cd('Cingulum_Yale_MATLAB_Online/<DIR>'); <RUN>
'''

QUALIFY_STEP = r'''      - name: Qualify the pinned MKL provider, the effective profile, the wrapper targets and the backend rule
        if: always()
        shell: bash
        run: |
          set -euo pipefail
          d=Cingulum_Yale_MATLAB_Online/<DIR>
          status=0
          python3 -I "$d/hash_loaded.py" "$d/out" || status=$?
          root="$(dirname "$(dirname "$(readlink -f "$(command -v matlab)")")")"
          python3 -I "$d/wrapper_target.py" "$d/out" "$root" || status=$?
          python3 -I "$d/verify_effective.py" "$d/out" "$CPM_BACKEND_RULE" "$root"
          test "$status" -eq 0
'''

COMPARE_STEP = r'''      - name: Compare repetitions and write manifest
        shell: bash
        run: |
          set -euo pipefail
          cd Cingulum_Yale_MATLAB_Online/<DIR>/out
          for suffix in <SUFFIXES>; do
            stem="${suffix%:*}"
            ext="${suffix#*:}"
            cmp "${stem}_1.${ext}" "${stem}_2.${ext}"
          done
          # side_effects.txt is written last: this step runs only if every earlier step passed, and this line only
          # if the repetitions are equal, so a job that any check refuses cannot contain NO_OBSERVED_WORD_EFFECT.
          python3 -I ../verify_effective.py --side-effects .
          sha256sum -- * > ../sha256_manifest.txt
          mv ../sha256_manifest.txt .
'''

STEPS = {2: CPU_STEP, 5: ENFORCE_STEP, 7: MATLAB_STEP, 8: QUALIFY_STEP, 9: COMPARE_STEP}

# --- MATLAB -----------------------------------------------------------------------------------------------------
# Each runner is its registered runner (unchanged on main since commit 58ae693) with exactly these replacements, so
# the inputs, the case loop, the calls under test and the output files are the registered ones.
WARM_AND_PROBE = '''% Warm-up first, before the probe MEX is compiled or called: MATLAB maps mkl.so lazily, and the wrapper
% libraries (libmwblas, libmwlapack) fill their dispatch vectors at the first call of each entry point. The same
% workload is run again after the last probe; verify_effective.py requires the two files to be equal bytes.
effective_warmup(fullfile(out,'warmup_before.bin'));
probe_dir=fullfile(tempdir,'<v>_effective_mkl_probe'); if ~exist(probe_dir,'dir'); mkdir(probe_dir); end
mex('-R2018a','-ldl','-outdir',probe_dir,'-output','mkl_probe',fullfile(root,'mkl_probe.c'));
mex('-R2018a','-ldl','-outdir',probe_dir,'-output','wrapper_target',fullfile(root,'wrapper_target.c'));
addpath(probe_dir);
assert(strcmp(which('mkl_probe'),fullfile(probe_dir,['mkl_probe.',mexext])),'Unexpected MKL probe');
assert(strcmp(which('wrapper_target'),fullfile(probe_dir,['wrapper_target.',mexext])),'Unexpected wrapper-target probe');
mkl_probe(matlabroot,fullfile(out,'mkl_before.tsv'));
[provider_before,dynamic_before]=check_effective_mkl(fullfile(out,'mkl_before.tsv'));
wrapper_target(matlabroot,provider_before,fullfile(out,'wrapper_before.tsv'));
'''
AFTER = '''mkl_probe(matlabroot,fullfile(out,'mkl_after.tsv'));
[provider_after,dynamic_after]=check_effective_mkl(fullfile(out,'mkl_after.tsv'));
wrapper_target(matlabroot,provider_after,fullfile(out,'wrapper_after.tsv'));
effective_warmup(fullfile(out,'warmup_after.bin'));
assert(strcmp(dynamic_before,dynamic_after),'MKL dynamic flag changed');
assert(strcmp(provider_before,provider_after),'Effective MKL provider changed');
'''
RUNNER_EDITS = [
    ("initial_mkl=getenv('MKL_NUM_THREADS');",
     "% Owner ruling 29 Nov 2026: current MKL_NUM_THREADS is recorded only (MATLAB\n"
     "% clears it); the loaded-provider probe below is the effective thread proof.\n"
     "initial_mkl=getenv('MKL_NUM_THREADS');"),
    ("assert(initial_threads==1 && strcmp(initial_mkl,'1') && strcmp(initial_omp,'1')",
     "assert(initial_threads==1 && strcmp(initial_omp,'1')"),
    ("for rep=1:2\n", WARM_AND_PROBE + "for rep=1:2\n"),
    ("assert(final_threads==1 && strcmp(final_mkl,'1') && strcmp(final_omp,'1') && strcmp(final_cbwr,'COMPATIBLE'));\n",
     "assert(final_threads==1 && strcmp(final_omp,'1') && strcmp(final_cbwr,'COMPATIBLE'));\n" + AFTER),
    ("    'run_id',getenv('GITHUB_RUN_ID'),",
     "    'effective_mkl_gate','pinned_provider_internal_getters_cbwr_auto_v2','expected_cbwr_effective_mode',2, ...\n"
     "    'mkl_provider',provider_before,'run_id',getenv('GITHUB_RUN_ID'),"),
]
RUNNERS = {"mixed_regress_v1427_effective/run_v1427.m": ("mixed_regress_v1427/run_v1427.m", "v1427"),
           "gammaln_v1428_effective/run_v1428.m": ("gammaln_v1428/run_v1428.m", "v1428")}

# effective_warmup.m without its comment lines.
WARMUP_CODE = r'''function effective_warmup(path)
words=cell(1,0);
for n=[4 64]
    a=reshape(mod(1:n^2,7),n,n)/7+(n+1)*eye(n);
    b=reshape(mod(1:n^2,5),n,n)/5;
    r=(mod(1:n,3).'-1)/3;
    t=reshape(mod(1:n^2,11)-5,n,n)/11;
    s=t+t.'+2*(n+1)*eye(n);
    words{end+1}=reshape(a*b,[],1); %#ok<AGROW>
    words{end+1}=reshape(a\r,[],1); %#ok<AGROW>
    words{end+1}=reshape(chol(s),[],1); %#ok<AGROW>
end
u=(mod(1:32768,101)-50)/101;
v=(mod(1:32768,107)-53)/107;
x=reshape(mod(1:256*96,113)-56,256,96)/113;
x(1:96,:)=x(1:96,:)+4*eye(96);
words{end+1}=reshape(dot(u,v),[],1);
[q,r]=qr(x,0);
words{end+1}=reshape(q,[],1);
words{end+1}=reshape(r,[],1);
payload=vertcat(words{:});
assert(isa(payload,'double') && isreal(payload) && numel(payload)==42085);
fid=fopen(path,'wb','ieee-le'); assert(fid>=0);
count=fwrite(fid,typecast(payload,'uint64'),'uint64');
status=fclose(fid);
assert(count==numel(payload) && status==0);
end
'''

# Every line of capture_entry.m and check_effective_mkl.m that can stop MATLAB, in order. The form of the -batch
# command is recorded but stops nothing (S1).
CAPTURE_ENTRY_STOPS = '''fid=fopen(fullfile(root,'out','argv_census.tsv'),'w'); assert(fid>=0,'Cannot record MATLAB argv census');
assert(strcmp(cmdline_status,'OK'),'MATLAB process command line %s',cmdline_status);
fid=fopen('/proc/self/environ','rb'); assert(fid>=0,'Initial process environment unavailable');
    assert(numel(found)==1,'Missing or duplicate initial process control');
fid=fopen(fullfile(root,'out','original_cpu.txt'),'a'); assert(fid>=0);
assert(isequal(initial,expected),'Initial MATLAB process environment mismatch');
assert(isequal(current(2:3),expected(2:3)),'Current MATLAB process environment mismatch');
assert(threads==1,'A single computational thread is required at entry');
assert(single_count==1,'Exactly one -singleCompThread argument required');
assert(batch_count==1,'Exactly one -batch argument required');
assert(r_count==0,'The -r startup route is not allowed');
assert(~isempty(regexp(entry.run_attempt,'^[1-9][0-9]*$','once')));
assert(strcmp(entry.job_key,'original-only'));
assert(any(strcmp(entry.job_os,{'ubuntu-22.04','ubuntu-24.04'})));
'''
CAPTURE_ENTRY_RECORDS = [
    "fprintf(fid,'batch_command\\t%s\\n',batch_command);",
    "fprintf(fid,'MATLAB entry argv -batch command=%s\\n',batch_command);",
    "single_count=census_counts(1); batch_count=census_counts(2); r_count=census_counts(3);",
    "for j=1:numel(census_flags); census_counts(j)=sum(strcmp(argv,census_flags{j})); end",
]
CHECK_STOPS = '''assert(~isempty(text) && text(end)==newline, 'Malformed effective MKL evidence');
            error('Effective MKL evidence unavailable: %s',row{1});
            assert(isequal(row,{'provider_precheck','same_mapped_provider'}) && isempty(pre), ...
            assert(isequal(row,{'provider_postcheck','same_mapped_provider'}) && isempty(post), ...
            assert(numel(row)==4, 'Malformed effective MKL query');
            assert(~isempty(pre) && isempty(post), 'Effective MKL query outside checks');
                assert(~seen(j), 'Duplicate effective MKL query %s',row{2});
                assert(strcmp(row{3},required{j,2}), 'Effective MKL %s=%s',row{2},row{3});
                assert(any(strcmp(row{3},{'0','1'})) && isempty(dynamic), 'Effective MKL dynamic flag %s',row{3});
                assert(contains(row{3},'Version 2025.3-Product Build 20251007') && ~version_seen, ...
assert(all(seen) && ~isempty(dynamic) && version_seen && ~isempty(post), 'Missing effective MKL query or provider check');
assert(numel(unique(providers))==1, 'Mixed effective MKL providers');
'''

# --- Reviewed bytes ---------------------------------------------------------------------------------------------
# The whole of every suite file, and of each workflow with every pinned digest replaced by <sha256> (the suite files'
# bytes are pinned here separately). A reviewed change updates these by hand (sha256sum).
WORKFLOW_SHA256 = {
    "matlab-r2026b-mixed-regress-v1427-effective-mkl.yml":
        "10354ddedd8820d8b7e4659d700cc970af89116882c5da223c59998325a323e3",
    "matlab-r2026b-gammaln-v1428-effective-mkl.yml":
        "a73d77871396e46f4c23655b072bd31577fb3fe745fcb3af40ab4b26f4a4e6c5",
}
FILE_SHA256 = {
    "mixed_regress_v1427_effective/README.md":
        "e88424479bf73efa3fbdea70cedf911b2fb542e9335095e3d1a158d80121e72b",
    "mixed_regress_v1427_effective/capture_entry.m":
        "184c7beaa93c8009e2b96b503a68f17832c2831c358b9aa977ee13dc2e5135e6",
    "mixed_regress_v1427_effective/check_effective_mkl.m":
        "d1ad0f9572ba352bcd88b4817ef35ac0986562f8b5569eda8b68c3cf8fccffb0",
    "mixed_regress_v1427_effective/effective_warmup.m":
        "3cbea9601bf33083b97b2a350e104a36ba304326084f18c5a2e2a2ccbde5547d",
    "mixed_regress_v1427_effective/hash_loaded.py":
        "5786eb535e7dc4f50611537ad76ff718f85b934079d405a28bf6834763ed1e3c",
    "mixed_regress_v1427_effective/input_sha256.txt":
        "1655e2f20e6bb466a77c64a0dd3f83543d9b5114a32d3359a246e2856ced3c5e",
    "mixed_regress_v1427_effective/make_inputs.py":
        "c29d6832946120378f36f4bec2fdc3bcd2bc9452a572c55fe2454d2c49f8a83d",
    "mixed_regress_v1427_effective/mkl_probe.c":
        "af2d5b773e2f3d55b17b580aef1fd2b40b9c9fed713d18eef7e1f39d22979c9d",
    "mixed_regress_v1427_effective/run_v1427.m":
        "b5d3e12469a760eae72872c636b6dcbd320e0ace1dd191ac6c9fda1c3837c55c",
    "mixed_regress_v1427_effective/verify_effective.py":
        "0afb94db5563c666420403c993db213ab8780b391fd6cf4cb103bf4fc093fcb9",
    "mixed_regress_v1427_effective/wrapper_static.sh":
        "c581b91597f990b2e9104804f93d9ef8d32fd612de49d3958df2f89f902b150f",
    "mixed_regress_v1427_effective/wrapper_target.c":
        "9bd59c36920b69dc2727dfb9c6331ee3614b6fb6eaa8a674c5f4b4a5b046bbcc",
    "mixed_regress_v1427_effective/wrapper_target.py":
        "2f8820d603a29edb70899971e295bebf3b25fd86279a4f48eccb65a63409946c",
    "gammaln_v1428_effective/README.md":
        "d901ad90ed1ea40e7d3b39dc2b793752748a9feae816155fc9b4fbaa1830629b",
    "gammaln_v1428_effective/capture_entry.m":
        "184c7beaa93c8009e2b96b503a68f17832c2831c358b9aa977ee13dc2e5135e6",
    "gammaln_v1428_effective/check_effective_mkl.m":
        "d1ad0f9572ba352bcd88b4817ef35ac0986562f8b5569eda8b68c3cf8fccffb0",
    "gammaln_v1428_effective/effective_warmup.m":
        "3cbea9601bf33083b97b2a350e104a36ba304326084f18c5a2e2a2ccbde5547d",
    "gammaln_v1428_effective/hash_loaded.py":
        "5786eb535e7dc4f50611537ad76ff718f85b934079d405a28bf6834763ed1e3c",
    "gammaln_v1428_effective/input_sha256.txt":
        "54a249f0cd0dc7597fb99f9ea15f0fab433696958e37aa525f2a87bdb98f30d0",
    "gammaln_v1428_effective/make_inputs.py":
        "7bd3c360b806fa32bedc9299a0157b1b9e2377940a8a59b3808ecddef30d7702",
    "gammaln_v1428_effective/mkl_probe.c":
        "af2d5b773e2f3d55b17b580aef1fd2b40b9c9fed713d18eef7e1f39d22979c9d",
    "gammaln_v1428_effective/run_v1428.m":
        "9dd25eccfa1e9ed9a6198ca4defa8cb166b2d1303fa429c821bf1dca41092a4c",
    "gammaln_v1428_effective/verify_effective.py":
        "0afb94db5563c666420403c993db213ab8780b391fd6cf4cb103bf4fc093fcb9",
    "gammaln_v1428_effective/wrapper_static.sh":
        "c581b91597f990b2e9104804f93d9ef8d32fd612de49d3958df2f89f902b150f",
    "gammaln_v1428_effective/wrapper_target.c":
        "9bd59c36920b69dc2727dfb9c6331ee3614b6fb6eaa8a674c5f4b4a5b046bbcc",
    "gammaln_v1428_effective/wrapper_target.py":
        "2f8820d603a29edb70899971e295bebf3b25fd86279a4f48eccb65a63409946c",
}
