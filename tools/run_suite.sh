#!/usr/bin/env bash
# Runs every tools/test_*.py and enforces the zero-skip and zero-empty baselines.
# Single source for README step 7 (local) and .github/workflows/tools-tests.yml (CI).
#
# Fails on any failing test file AND on any skipped test: a skip is exactly how the
# rent-comp retirement breakage hid (2026-08-05). A genuinely-needed skip goes in
# ALLOWED_SKIPS as an exact-count `path=N` entry with a reason -- that file may report
# exactly skipped=N, no more, so a missing dependency (e.g. PyMuPDF -> census
# skipped=7) still fails.
#
# Also fails on any file that exits 0 having run ZERO tests (2026-09-23, found by the
# adversarial merge gate on PR #79): tools/test_reimport_cycle.py shipped as bare
# pytest-style `def test_*` functions with no unittest runner, so `python <file>`
# executed nothing, exited 0, and was reported `ok` -- the zero-skip check cannot see
# that, because nothing reports as skipped. Every file must print unittest's
# `Ran N tests` with N >= 1. The only exemption is a non-unittest check script listed
# by exact path in NON_UNITTEST, which must instead print `all checks passed`.
# A file whose tests only PARTLY run is caught statically: any module-level
# `def test_*` (a bare function next to a TestCase never executes) fails as BARE.
# (NON_UNITTEST scripts are exempt from BARE: they call their own functions.) A
# whole-module skip (`Ran 0 tests ... skipped=N`, e.g. setUpModule raising SkipTest)
# is still EMPTY, never an allowed skip. ALLOWED_SKIPS only compares unittest's
# skipped=N count, and that count is not always per test: a module whose setUpModule
# raises SkipTest, or a class whose setUpClass does, reports skipped=1 however many
# tests it hides (an @unittest.skip decorator does count each test). So a file that
# ran >= 1 test can still hide a whole setUpClass-skipped class behind a matching
# `path=1` entry -- keep entries for per-test skipUnless cases only (like the census
# long-path test).
#
# Usage: bash tools/run_suite.sh [GLOB ...]   (needs `pip install pymupdf`)
#   No args = tools/test_*.py (README step 7 / tools-tests.yml). With args, each GLOB is a
#   repo-root-relative test-file glob expanded AFTER the cd below, so the caller's cwd does
#   not matter -- used by tools/run_skill_suites.sh to gate skill-level suites
#   (2026-10-03) under these exact same FAIL/BARE/EMPTY/SKIP rules. A GLOB matching no
#   file fails as NOMATCH: a renamed or deleted suite must not silently drop out of the gate.
# Writes a markdown table to $GITHUB_STEP_SUMMARY when set (CI).

cd "$(dirname "$0")/.." || exit 2

# One heavy run at a time on Gabriel's PC (2026-12-19): the full tools sweep (no args) and any
# run of 6+ patterns wait their turn on the machine-wide lock in ~/.claude, then re-run this
# script under it. The lock only delays: at its wait limit, or if it breaks, the suite runs
# anyway. Short runs, CI, and machines without the lock file go straight through.
heavy_lock="$HOME/.claude/hooks/lib/heavy_lock.py"
if { [ "$#" -eq 0 ] || [ "$#" -ge 6 ]; } && [ -z "${ORA_SUITE_QUEUED:-}" ] && [ -z "${CI:-}" ] \
    && [ -f "$heavy_lock" ] && python "$heavy_lock" status >/dev/null 2>&1; then
  # Patterns travel in the environment, one per line: Git Bash re-expands wildcards and braces
  # in arguments it gets from a Windows program. "$BASH", not `bash`, which can resolve to WSL.
  export ORA_SUITE_QUEUED=1 ORA_SUITE_PATTERNS=''
  [ "$#" -gt 0 ] && ORA_SUITE_PATTERNS=$(printf '%s\n' "$@")
  exec python "$heavy_lock" run --label "ora-skills suite ($# patterns)" -- "$BASH" tools/run_suite.sh
fi
if [ -n "${ORA_SUITE_QUEUED:-}" ] && [ -n "${ORA_SUITE_PATTERNS:-}" ]; then
  mapfile -t queued_patterns <<< "$ORA_SUITE_PATTERNS"
  set -- "${queued_patterns[@]}"
fi
unset ORA_SUITE_QUEUED ORA_SUITE_PATTERNS  # a suite started by one of these tests decides for itself

# The RCT leak test's value scan needs the private table (tools/RCT_TABLE.md), which CI never has; it
# skips exactly one test there and says why. With the table present it runs and the count is zero.
ALLOWED_SKIPS='tools/test_rct_public_leak.py=1'
if [ "${OS:-}" != "Windows_NT" ]; then
  # test_path_over_260_characters is skipUnless(os.name == "nt"); it cannot run
  # off Windows. On Windows the baseline stays zero.
  ALLOWED_SKIPS="$ALLOWED_SKIPS tools/test_package_census.py=1"
fi
# test_reimport_claims.py's RealClaimWork class is skipUnless the real ~/.claude claim library
# exists (it lives in the separate ora-claude-config repo, which CI never checks out). Where the
# library is present it runs and the baseline stays zero. RealClaimWork has TWO test methods
# (reimport claims; reconcile claims, added 2026-12-10 with --claim-reconcile) -- adding a
# third makes CI report skipped=3 and fail, which is the intended alarm.
if [ ! -f "$HOME/.claude/hooks/lib/claim_work.py" ]; then
  ALLOWED_SKIPS="$ALLOWED_SKIPS tools/test_reimport_claims.py=2"
  # Same library, same reason: test_sweep_capture_prs.py's ReconcileClaimRealLibTests re-runs
  # all 15 ReconcileClaimTests cases against the real claim_work (temp store). The fake-lib copy
  # of those cases always runs, so CI keeps the coverage. A 16th case makes CI fail: update this.
  ALLOWED_SKIPS="$ALLOWED_SKIPS tools/test_sweep_capture_prs.py=15"
fi

# Plain-assert check scripts with no unittest runner; each prints `all checks passed`
# on success. A listed file that stops printing it still fails.
NON_UNITTEST='tools/test_description_budget.py'

summary_file=${GITHUB_STEP_SUMMARY:-/dev/null}
failed=()
skipped=()
empty=()
nomatch=()
{
  echo '| Test file | Result |'
  echo '|---|---|'
} >> "$summary_file"

[ "$#" -eq 0 ] && set -- 'tools/test_*.py'
files=()
shopt -s nullglob
for pat in "$@"; do
  # shellcheck disable=SC2206  # intentional glob expansion of a repo-relative pattern
  expanded=( $pat )
  matches=()
  # a glob-free pattern survives nullglob as a literal word; keep only real files
  for m in "${expanded[@]}"; do [ -f "$m" ] && matches+=("$m"); done
  if [ "${#matches[@]}" -eq 0 ]; then
    nomatch+=("$pat")
    echo "NOMATCH $pat -- glob matched no test file"
    [ -n "${GITHUB_ACTIONS:-}" ] && echo "::error::run_suite.sh glob '$pat' matched no test file"
    echo "| \`$pat\` | NOMATCH (no file) |" >> "$summary_file"
  fi
  files+=("${matches[@]}")
done
shopt -u nullglob

for f in "${files[@]}"; do
  [ -n "${GITHUB_ACTIONS:-}" ] && echo "::group::$f"
  out=$(python "$f" 2>&1)
  rc=$?
  [ -n "${GITHUB_ACTIONS:-}" ] && { printf '%s\n' "$out"; echo "::endgroup::"; }
  summary=$(printf '%s\n' "$out" | grep -E '^(Ran [0-9]+ tests? in|OK|FAILED|all checks passed)' | tr '\n' ' ')
  skip=$(printf '%s\n' "$out" | grep -o 'skipped=[0-9]*' | head -1)
  ran=$(printf '%s\n' "$out" | grep -oE '^Ran [0-9]+ tests? in' | grep -oE '[0-9]+' | tail -1)
  bare=''
  if [[ " $NON_UNITTEST " == *" $f "* ]]; then
    printf '%s\n' "$out" | grep -q '^all checks passed' && executed=1 || executed=0
  else
    [ "${ran:-0}" -ge 1 ] && executed=1 || executed=0
    bare=$(grep -nE '^(async[[:space:]]+)?def test_' "$f" | tr '\n' ' ')
  fi
  if [ "$rc" -ne 0 ]; then
    failed+=("$f")
    echo "FAIL $f (exit $rc) $summary"
    [ -n "${GITHUB_ACTIONS:-}" ] && echo "::error file=$f::exit $rc -- $summary"
    echo "| \`$f\` | FAIL (exit $rc) $summary |" >> "$summary_file"
  elif [ -n "$bare" ]; then
    empty+=("$f")
    echo "BARE $f -- module-level def test_* never runs under 'python <file>': $bare"
    [ -n "${GITHUB_ACTIONS:-}" ] && echo "::error file=$f::module-level def test_* never runs -- move it into a unittest.TestCase"
    echo "| \`$f\` | BARE (module-level def test_*) $summary |" >> "$summary_file"
  elif [ "$executed" -ne 1 ]; then
    empty+=("$f")
    echo "EMPTY $f -- exit 0 but no tests ran (needs 'Ran N tests' with N>=1)"
    [ -n "${GITHUB_ACTIONS:-}" ] && echo "::error file=$f::exit 0 but no tests ran -- a file with no unittest runner reports ok while testing nothing"
    echo "| \`$f\` | EMPTY (no tests ran) $summary |" >> "$summary_file"
  elif [ -n "$skip" ] && [[ " $ALLOWED_SKIPS " != *" $f=${skip#skipped=} "* ]]; then
    skipped+=("$f")
    echo "SKIP $f $skip -- the skip baseline is zero"
    [ -n "${GITHUB_ACTIONS:-}" ] && echo "::error file=$f::$skip -- the skip baseline is zero; a skip hid the rent-comp retirement breakage"
    echo "| \`$f\` | SKIP ($skip) $summary |" >> "$summary_file"
  else
    echo "| \`$f\` | ok $summary |" >> "$summary_file"
  fi
done

echo "files: ${#files[@]}  failed: ${#failed[@]}  unallowed skips: ${#skipped[@]}  ran no/bare tests: ${#empty[@]}  unmatched globs: ${#nomatch[@]}"
[ "${#failed[@]}" -eq 0 ] && [ "${#skipped[@]}" -eq 0 ] && [ "${#empty[@]}" -eq 0 ] && [ "${#nomatch[@]}" -eq 0 ] && [ "${#files[@]}" -gt 0 ]
