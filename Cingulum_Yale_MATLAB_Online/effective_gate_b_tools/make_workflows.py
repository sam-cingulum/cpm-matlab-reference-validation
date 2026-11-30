"""Generate the two gate B workflows from one template, and check that they are what is committed.

    python3 -I make_workflows.py --write   rewrite both workflow files from the suite directories
    python3 -I make_workflows.py           exit 1 unless both committed files equal what this would write

The workflow pins every suite file by SHA-256 in its first step, so editing a suite file without regenerating its
workflow breaks the dispatch by design (and test_workflows.py fails first). Regenerating makes any change look
consistent, so expected_text.py holds the reviewed text and hashes; this script never reads or writes it.
REPLICAS (per workflow and OS) is the lead's decision of 30 Nov 2026; gate_b_luck.py has its CPU-luck figures.
"""
import hashlib
import pathlib
import sys

REPO = pathlib.Path(__file__).resolve().parents[2]
REPLICAS = 14
MAX_PARALLEL = 6

TEMPLATE = r'''name: "MATLAB R2026b @V@ @TITLE@, effective MKL gate B"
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
      max-parallel: @MAXPAR@
      matrix:
        os: [ubuntu-22.04, ubuntu-24.04]
        replica: [@REPLICA_LIST@]
    runs-on: ${{ matrix.os }}
    env:
      CPM_MATRIX_OS: ${{ matrix.os }}
    timeout-minutes: 45
    steps:
      - uses: actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683
        with:
          persist-credentials: false
      - name: Refuse an undecided backend rule and pin every suite file
        shell: bash
        run: |
          set -euo pipefail
          case "$CPM_BACKEND_RULE" in OWNS_ALL|WRAPPER_TO_PROVIDER) ;; *) echo "Backend rule $CPM_BACKEND_RULE is not decided" >&2; exit 85 ;; esac
          d=Cingulum_Yale_MATLAB_Online/@DIR@
          (cd "$d" && sha256sum -c --strict - <<'PINS'
@PINS@
          PINS
          )
          test "$(find "$d" -mindepth 1 | wc -l)" -eq @NFILES@
      - name: Reject CPUs outside the approved AMD 7763 or 9V45 pool
        shell: bash
        run: |
          set -euo pipefail
          d=Cingulum_Yale_MATLAB_Online/@DIR@
          mkdir -p "$d/out"
          { echo "Genuine original GitHub run=$GITHUB_RUN_ID"; echo "Public source commit=$GITHUB_SHA"; echo "Public ref=$GITHUB_REF"; echo "Run attempt=$GITHUB_RUN_ATTEMPT"; echo "Job key=$GITHUB_JOB"; echo "Job OS=${{ matrix.os }}"; echo "Replica=${{ matrix.replica }}"; echo "CBWR label=$MKL_CBWR"; echo "Backend rule=$CPM_BACKEND_RULE"; lscpu; uname -a; } > "$d/out/original_cpu.txt"
          (cd "$d" && sha256sum @FILES@) >> "$d/out/original_cpu.txt"
          model="$(lscpu | sed -n 's/^Model name:[[:space:]]*//p' | head -1)"
          if ! printf '%s' "$model" | grep -Eq '^AMD EPYC (7763|9V45)( [A-Za-z0-9-]+)*$'; then
            echo "@V@ rejected unapproved CPU $model" >&2
            exit 86
          fi
      - name: Regenerate and verify immutable inputs
        shell: bash
        run: |
          set -euo pipefail
          d=Cingulum_Yale_MATLAB_Online/@DIR@
          python3 -I "$d/make_inputs.py" "$d/input"
          (cd "$d/input" && sha256sum -c ../input_sha256.txt)
          cp "$d/input_sha256.txt" "$d/out/input_sha256.txt"
      - uses: matlab-actions/setup-matlab@f9e43010f1ae678f7cfa0542fe2a4f60f7d1ad8d
        with:
          release: R2026b
@PRODUCTS@      - name: Enforce the genuine original binaries, the pinned MKL build and the action bundles, without a PATH shim
        shell: bash
        run: |
          set -euo pipefail
          d=Cingulum_Yale_MATLAB_Online/@DIR@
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
      - name: Static record of MATLAB's BLAS/LAPACK wrapper libraries, before MATLAB starts (record only)
        continue-on-error: true
        timeout-minutes: 5
        shell: bash
        run: |
          d=Cingulum_Yale_MATLAB_Online/@DIR@
          file="$(find /opt/hostedtoolcache/MATLAB -name libmwmathspec.so -type f -print -quit)"
          # readelf and objdump only, in a process of their own: nothing is loaded or run, no verdict reads the
          # file, and the script always exits 0 (the same step as in step (b), run 46316546091).
          bash "$d/wrapper_static.sh" "$(dirname "$file")/../.." "$d/out"
      - name: Record the clean run's start, before any MATLAB run
        shell: bash
        run: |
          set -euo pipefail
          d=Cingulum_Yale_MATLAB_Online/@DIR@
          root="$(dirname "$(dirname "$(readlink -f "$(command -v matlab)")")")"
          python3 -I "$d/pair_gate.py" begin-clean "$d" "$root" "${{ matrix.os }}" "${{ matrix.replica }}"
      - name: Clean run, two original MATLAB repetitions with no warm-up, MEX compile, probe or addpath
        timeout-minutes: 15
        uses: matlab-actions/run-command@bfa857648f4895aa98a446fe41c85e0788421ed5
        with:
          startup-options: -singleCompThread
          generate-summary: false
          command: cd('Cingulum_Yale_MATLAB_Online/@DIR@'); @RUN@_clean
      - name: Seal the clean run and record the probed run's start
        shell: bash
        run: |
          set -euo pipefail
          d=Cingulum_Yale_MATLAB_Online/@DIR@
          root="$(dirname "$(dirname "$(readlink -f "$(command -v matlab)")")")"
          python3 -I "$d/pair_gate.py" begin-probed "$d" "$root" "${{ matrix.os }}" "${{ matrix.replica }}" "$RUNNER_TEMP/clean_run_sealed"
      - name: Probed run, two original MATLAB repetitions with the warm-up and probes
        timeout-minutes: 15
        uses: matlab-actions/run-command@bfa857648f4895aa98a446fe41c85e0788421ed5
        with:
          startup-options: -singleCompThread
          generate-summary: false
          command: cd('Cingulum_Yale_MATLAB_Online/@DIR@'); @RUN@
      - name: Reopen the sealed clean run for the checks and the artifact
        if: always()
        shell: bash
        run: |
          set -euo pipefail
          d=Cingulum_Yale_MATLAB_Online/@DIR@
          python3 -I "$d/pair_gate.py" reopen "$d" "$RUNNER_TEMP/clean_run_sealed"
      - name: Qualify the pinned MKL provider, the effective profile, the wrapper targets and the backend rule
        if: always()
        shell: bash
        run: |
          set -euo pipefail
          d=Cingulum_Yale_MATLAB_Online/@DIR@
          status=0
          python3 -I "$d/hash_loaded.py" "$d/out" || status=$?
          root="$(dirname "$(dirname "$(readlink -f "$(command -v matlab)")")")"
          python3 -I "$d/wrapper_target.py" "$d/out" "$root" || status=$?
          python3 -I "$d/verify_effective.py" "$d/out" "$CPM_BACKEND_RULE" "$root"
          test "$status" -eq 0
      - name: Compare the clean and probed runs and write the manifest
        shell: bash
        run: |
          set -euo pipefail
          cd Cingulum_Yale_MATLAB_Online/@DIR@
          # side_effects.txt is the last thing finish writes. This step runs only if every earlier step passed, and
          # finish writes the file only if its own checks pass, so a refused job cannot contain NO_OBSERVED_WORD_EFFECT.
          python3 -I pair_gate.py finish .
          find out out_clean out_pair -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum -- > sha256_manifest.txt
          mv sha256_manifest.txt out_pair/
      - name: Preserve original evidence and rejected CPU diagnostic
        if: always()
        id: original_artifact
        uses: actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02
        with:
          name: @ARTIFACT@-${{ matrix.os }}-r${{ matrix.replica }}-attempt-${{ github.run_attempt }}
          path: |
            Cingulum_Yale_MATLAB_Online/@DIR@/out
            Cingulum_Yale_MATLAB_Online/@DIR@/out_clean
            Cingulum_Yale_MATLAB_Online/@DIR@/out_pair
          if-no-files-found: warn
          retention-days: 90
      - name: Bind uploaded artifact identity to the successful matrix job
        if: success()
        shell: bash
        env:
          CPM_ARTIFACT_ID: ${{ steps.original_artifact.outputs.artifact-id }}
          CPM_ARTIFACT_DIGEST: ${{ steps.original_artifact.outputs.artifact-digest }}
        run: |
          set -euo pipefail
          [[ "$CPM_ARTIFACT_ID" =~ ^[1-9][0-9]*$ ]]
          [[ "$CPM_ARTIFACT_DIGEST" =~ ^[0-9a-f]{64}$ ]]
          printf 'CPM custody artifact_id=%s digest=%s\n' "$CPM_ARTIFACT_ID" "$CPM_ARTIFACT_DIGEST"
'''

SUITES = [
    dict(V="V1427", TITLE="fresh mixed regress holdout", DIR="mixed_regress_v1427_effective", RUN="run_v1427",
         ARTIFACT="v1427-mixed-regress-effective",
         PRODUCTS="          products: Statistics_and_Machine_Learning_Toolbox\n",
         WF="matlab-r2026b-mixed-regress-v1427-effective-mkl.yml"),
    dict(V="V1428", TITLE="positive-real gammaln holdout", DIR="gammaln_v1428_effective", RUN="run_v1428",
         ARTIFACT="v1428-gammaln-effective",
         PRODUCTS="", WF="matlab-r2026b-gammaln-v1428-effective-mkl.yml"),
]


def render(suite, repo=REPO):
    directory = repo / "Cingulum_Yale_MATLAB_Online" / suite["DIR"]
    names = sorted(p.name for p in directory.iterdir() if p.is_file())
    pins = "\n".join(f"          {hashlib.sha256((directory / n).read_bytes()).hexdigest()}  {n}" for n in names)
    values = dict(suite, PINS=pins, NFILES=str(len(names)), FILES=" ".join(names), MAXPAR=str(MAX_PARALLEL),
                  REPLICA_LIST=", ".join(str(i) for i in range(1, REPLICAS + 1)))
    text = TEMPLATE
    for key, value in values.items():
        text = text.replace(f"@{key}@", value)
    return text


def main(argv):
    write = argv[1:] == ["--write"]
    bad = 0
    for suite in SUITES:
        path = REPO / ".github" / "workflows" / suite["WF"]
        text = render(suite)
        if write:
            path.write_text(text)
            print("wrote", suite["WF"])
        elif not path.is_file() or path.read_text() != text:
            print("STALE", suite["WF"])
            bad = 1
    return bad


if __name__ == "__main__":
    sys.exit(main(sys.argv))
