#!/usr/bin/env bash
# Guided git bisect for behavioural regressions (capability 11, ADR 0012).
#
# Bisects the commit range between a known-good and a known-bad revision and
# runs the ContinuityLab compatibility comparison as the bisect predicate at
# every step:
#
#   scripts/bisect_regression.sh --good v0.1.0-alpha --bad HEAD
#
# Predicate contract (git bisect run semantics, git-bisect(1)):
#   exit 0    -> commit is GOOD (comparison passes: no regression detected)
#   exit 1    -> commit is BAD  (comparison reports a regression)
#   exit 125  -> SKIP (the build could not be materialised, the comparison
#                could not run, or the verdict was inconclusive — bisect must
#                not judge a commit it could not actually test)
#
# How it works:
#   1. Refuses to run on a dirty working tree (bisect checks revisions out).
#   2. Materialises the BASELINE build once from the --good revision
#      (git archive of game/ at that revision).
#   3. Writes a stable predicate script into a context directory OUTSIDE the
#      repository, so the predicate itself cannot change mid-bisection.
#   4. For every candidate commit, the predicate materialises game/ from the
#      checked-out working tree, builds a fresh throwaway ContinuityLab
#      project (baseline + candidate versions, fixture, scenario, contract),
#      runs `continuitylab run --json` and maps its exit code.
#   5. On completion, reports the first-bad commit and the honesty caveats
#      from docs/GIT_INVESTIGATION.md (correlation is not causation).
#
# Usage:
#   scripts/bisect_regression.sh --good <rev> --bad <rev> [options]
#
# Options:
#   --good <rev>        Revision known to be good (gate passes). Required.
#   --bad <rev>         Revision known to be bad (regression detected). Required.
#   --scenario <file>   Scenario JSON. Default: built-in outpost-7 scenario
#                       (explore reactor_core + restore_power).
#   --contract <file>   Contract JSON (repeatable). Default: built-in
#                       abilities-never-lost contract.
#   --fixture <file>    Save fixture to replay. Default:
#                       examples/demo-project/fixtures/outpost-v1.0-midgame.save
#   --godot-bin <path>  Godot binary. Default: $CONTINUITYLAB_GODOT_BIN or
#                       `godot` on PATH.
#   --cli <path>        continuitylab CLI. Default: $CONTINUITYLAB_BIN or
#                       `continuitylab` on PATH.
#   --dry-run           Perform all setup (preflight, baseline materialisation,
#                       predicate generation) and exit without bisecting.
#   --keep              Keep the context directory for inspection.
#
# Env:
#   CONTINUITYLAB_GODOT_BIN, CONTINUITYLAB_BIN (same defaults as above)
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

GOOD=""
BAD=""
SCENARIO_FILE=""
CONTRACT_FILES=()
FIXTURE_FILE=""
GODOT_BIN="${CONTINUITYLAB_GODOT_BIN:-}"
CLI="${CONTINUITYLAB_BIN:-}"
DRY_RUN=0
KEEP=0

die() { echo "error: $*" >&2; exit 2; }

while [[ $# -gt 0 ]]; do
	case "$1" in
		--good) GOOD="${2:-}"; shift 2 ;;
		--bad) BAD="${2:-}"; shift 2 ;;
		--scenario) SCENARIO_FILE="${2:-}"; shift 2 ;;
		--contract) CONTRACT_FILES+=("${2:-}"); shift 2 ;;
		--fixture) FIXTURE_FILE="${2:-}"; shift 2 ;;
		--godot-bin) GODOT_BIN="${2:-}"; shift 2 ;;
		--cli) CLI="${2:-}"; shift 2 ;;
		--dry-run) DRY_RUN=1; shift ;;
		--keep) KEEP=1; shift ;;
		-h|--help) sed -n '2,40p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
		*) die "unknown argument: $1 (see --help)" ;;
	esac
done

[[ -n "$GOOD" ]] || die "--good <rev> is required"
[[ -n "$BAD" ]] || die "--bad <rev> is required"

cd "$REPO_ROOT"

# -- preflight ---------------------------------------------------------------

# 1. Clean working tree: git bisect checks revisions out; uncommitted changes
#    to tracked files risk being lost and make results irreproducible.
#    Untracked files are fine (bisect never touches them) — hence
#    --untracked-files=no.
if [[ -n "$(git status --porcelain --untracked-files=no)" ]]; then
	die "working tree has uncommitted changes to tracked files; commit or stash them before bisecting"
fi

# 2. Revisions must exist.
git rev-parse --verify "${GOOD}^{commit}" >/dev/null 2>&1 \
	|| die "unknown revision: $GOOD"
git rev-parse --verify "${BAD}^{commit}" >/dev/null 2>&1 \
	|| die "unknown revision: $BAD"

# 3. Tooling.
if [[ -z "$GODOT_BIN" ]]; then
	GODOT_BIN="$(command -v godot || true)"
fi
[[ -n "$GODOT_BIN" && -x "$GODOT_BIN" ]] \
	|| die "godot binary not found; set CONTINUITYLAB_GODOT_BIN or pass --godot-bin"
if [[ -z "$CLI" ]]; then
	CLI="$(command -v continuitylab || true)"
fi
if [[ -z "$CLI" ]]; then
	# Fall back to the module entry point inside the repo venv.
	if [[ -x "$REPO_ROOT/.venv/bin/python" ]]; then
		CLI="$REPO_ROOT/.venv/bin/python -m continuitylab.cli.main"
	else
		die "continuitylab CLI not found; set CONTINUITYLAB_BIN or pass --cli"
	fi
fi

# 4. Fixture.
if [[ -z "$FIXTURE_FILE" ]]; then
	FIXTURE_FILE="$REPO_ROOT/examples/demo-project/fixtures/outpost-v1.0-midgame.save"
fi
[[ -f "$FIXTURE_FILE" ]] || die "fixture not found: $FIXTURE_FILE"

# 5. Scenario + contracts: user-provided, else the built-in outpost-7 pair.
CONTEXT_DIR="$(mktemp -d "${TMPDIR:-/tmp}/cl-bisect.XXXXXX")"
cleanup() {
	if [[ $KEEP -eq 0 ]]; then
		rm -rf "$CONTEXT_DIR"
	else
		echo "context kept at: $CONTEXT_DIR"
	fi
}
trap cleanup EXIT

if [[ -n "$SCENARIO_FILE" ]]; then
	[[ -f "$SCENARIO_FILE" ]] || die "scenario not found: $SCENARIO_FILE"
	cp "$SCENARIO_FILE" "$CONTEXT_DIR/scenario.json"
else
	cat > "$CONTEXT_DIR/scenario.json" <<'JSON'
{
  "schema": "cl-scenario/1",
  "scenario_id": "bisect-reactor-quest",
  "title": "Bisect: restore reactor power",
  "fixture_id": "bisect-fixture",
  "baseline_version_id": "bisect-baseline",
  "candidate_version_id": "bisect-candidate",
  "actions": [
    {"action_id": "explore", "params": {"region": "reactor_core"}},
    {"action_id": "restore_power", "params": {}}
  ],
  "contracts": ["bisect-contract.json"],
  "check_save_reload": false
}
JSON
fi

mkdir -p "$CONTEXT_DIR/contracts"
if [[ ${#CONTRACT_FILES[@]} -gt 0 ]]; then
	i=0
	for cf in "${CONTRACT_FILES[@]}"; do
		[[ -f "$cf" ]] || die "contract not found: $cf"
		cp "$cf" "$CONTEXT_DIR/contracts/contract-$i.json"
		i=$((i + 1))
	done
else
	cat > "$CONTEXT_DIR/contracts/bisect-contract.json" <<'JSON'
{
  "schema": "cl-contract/1",
  "contract_id": "bisect-contract",
  "title": "Abilities are never lost",
  "rules": [
    {
      "rule_id": "abilities-superset",
      "kind": "set_compare",
      "set_op": "superset",
      "baseline_path": "abilities.unlocked",
      "candidate_path": "abilities.unlocked",
      "severity": "regression",
      "description": "candidate abilities must be a superset of baseline abilities"
    }
  ],
  "waivers": []
}
JSON
fi

# When the user provides their own scenario, its contract references must
# resolve to the copies in the context directory; normalise the list.
if [[ -n "$SCENARIO_FILE" && ${#CONTRACT_FILES[@]} -gt 0 ]]; then
	python3 - "$CONTEXT_DIR" <<'PY'
import json, sys
from pathlib import Path
ctx = Path(sys.argv[1])
scenario = json.loads((ctx / "scenario.json").read_text())
scenario["contracts"] = [f"contract-{i}.json" for i in range(
    len(list((ctx / "contracts").glob("contract-*.json"))))]
(ctx / "scenario.json").write_text(json.dumps(scenario, indent=2))
PY
fi

# 6. Materialise the baseline build from the --good revision.
mkdir -p "$CONTEXT_DIR/baseline"
if ! git archive "$GOOD" game/ | tar -x -C "$CONTEXT_DIR" 2>/dev/null; then
	die "could not extract game/ from revision $GOOD (does game/ exist there?)"
fi
if [[ ! -f "$CONTEXT_DIR/game/project.godot" ]]; then
	die "revision $GOOD has no game/project.godot; cannot build a baseline"
fi
rsync -a --exclude '.godot/' --exclude 'history/' --exclude 'build/' \
	"$CONTEXT_DIR/game/" "$CONTEXT_DIR/baseline/"
rm -rf "$CONTEXT_DIR/game"

# -- the predicate (stable: written once, outside the repo) --------------------

cat > "$CONTEXT_DIR/predicate.sh" <<'PREDICATE'
#!/usr/bin/env bash
# Bisect predicate: test the CURRENTLY CHECKED OUT commit against the
# pre-materialised baseline. Exit 0 = good, 1 = bad, 125 = skip.
set -uo pipefail

CONTEXT_DIR="__CONTEXT_DIR__"
GODOT_BIN="__GODOT_BIN__"
CLI="__CLI__"
FIXTURE_FILE="__FIXTURE_FILE__"
REPO_ROOT="__REPO_ROOT__"

# The game at the checked-out commit must be materialisable.
if [[ ! -f "$REPO_ROOT/game/project.godot" ]]; then
	echo "skip: no game/project.godot at this commit" >&2
	exit 125
fi

STEP_DIR="$(mktemp -d "$CONTEXT_DIR/step.XXXXXX")"
candidate="$STEP_DIR/candidate"
mkdir -p "$candidate"
if ! rsync -a --exclude '.godot/' --exclude 'history/' --exclude 'build/' \
		"$REPO_ROOT/game/" "$candidate/"; then
	echo "skip: could not materialise candidate build" >&2
	rm -rf "$STEP_DIR"
	exit 125
fi

proj="$STEP_DIR/proj"
# shellcheck disable=SC2086
if ! $CLI init "$proj" --project-id "bisect-$$" --name "Bisect step" >/dev/null 2>&1; then
	echo "skip: project init failed" >&2
	rm -rf "$STEP_DIR"
	exit 125
fi

# Register baseline + candidate (the build under test at this commit).
# Note: option values beginning with "--" use the --command=VALUE form so
# click does not parse them as options.
# shellcheck disable=SC2086
$CLI version add bisect-baseline --project "$proj" --game-id echoes-of-outpost-7 \
	--label "bisect baseline" --adapter godot \
	--command="$GODOT_BIN" --command=--headless --command=--no-header \
	--command=--path --command="$CONTEXT_DIR/baseline" \
	--command=-- --command=--adapter \
	--env="XDG_DATA_HOME=$STEP_DIR/xdg-baseline" >/dev/null 2>&1 || {
	echo "skip: baseline version registration failed" >&2
	rm -rf "$STEP_DIR"
	exit 125
}
# shellcheck disable=SC2086
$CLI version add bisect-candidate --project "$proj" --game-id echoes-of-outpost-7 \
	--label "bisect candidate" --adapter godot \
	--command="$GODOT_BIN" --command=--headless --command=--no-header \
	--command=--path --command="$candidate" \
	--command=-- --command=--adapter \
	--env="XDG_DATA_HOME=$STEP_DIR/xdg-candidate" >/dev/null 2>&1 || {
	echo "skip: candidate version registration failed" >&2
	rm -rf "$STEP_DIR"
	exit 125
}

# Fixture + scenario + contracts into the project.
# shellcheck disable=SC2086
$CLI fixture import "$FIXTURE_FILE" --id bisect-fixture --version bisect-baseline \
	--schema 1 --tag bisect --project "$proj" >/dev/null 2>&1 || {
	echo "skip: fixture import failed" >&2
	rm -rf "$STEP_DIR"
	exit 125
}
mkdir -p "$proj/scenarios" "$proj/contracts"
cp "$CONTEXT_DIR/scenario.json" "$proj/scenarios/bisect.json"
for cf in "$CONTEXT_DIR"/contracts/*.json; do
	cp "$cf" "$proj/contracts/$(basename "$cf")"
done

# Run the comparison (contract references resolve from the scenario file).
# Map ContinuityLab exit codes onto bisect semantics:
#   0 pass/waived                 -> 0   (good)
#   1 regression                  -> 1   (bad)
#   2 usage / 3 exec / 4 inconclusive -> 125 (skip: bisect must not judge a
#       commit it could not actually test; git bisect treats 1-127 except 125
#       as BAD, so these must be translated explicitly)
# shellcheck disable=SC2086
$CLI run --project "$proj" \
	--scenario "$proj/scenarios/bisect.json" \
	--json > "$STEP_DIR/run.json" 2> "$STEP_DIR/run.err"
rc=$?
case "$rc" in
	0) verdict="good" ;;
	1) verdict="bad" ;;
	*) verdict="skip (continuitylab exit $rc)" ;;
esac
echo "predicate: $verdict (commit $(git -C "$REPO_ROOT" rev-parse --short HEAD 2>/dev/null || echo '?'))" >&2
rm -rf "$STEP_DIR"
case "$rc" in
	0) exit 0 ;;
	1) exit 1 ;;
	*) exit 125 ;;
esac
PREDICATE

# Substitute the context values into the predicate.
python3 - "$CONTEXT_DIR/predicate.sh" "$CONTEXT_DIR" "$GODOT_BIN" "$CLI" \
	"$FIXTURE_FILE" "$REPO_ROOT" <<'PY'
import sys
path, ctx, godot, cli, fixture, repo = sys.argv[1:7]
text = open(path, encoding="utf-8").read()
text = text.replace("__CONTEXT_DIR__", ctx)
text = text.replace("__GODOT_BIN__", godot)
text = text.replace("__CLI__", cli)
text = text.replace("__FIXTURE_FILE__", fixture)
text = text.replace("__REPO_ROOT__", repo)
open(path, "w", encoding="utf-8").write(text)
PY
chmod +x "$CONTEXT_DIR/predicate.sh"

if [[ $DRY_RUN -eq 1 ]]; then
	echo "dry run: setup complete"
	echo "  context dir: $CONTEXT_DIR"
	echo "  baseline:    $CONTEXT_DIR/baseline (from $GOOD)"
	echo "  predicate:   $CONTEXT_DIR/predicate.sh"
	echo "  scenario:    $CONTEXT_DIR/scenario.json"
	echo "  contracts:   $CONTEXT_DIR/contracts/"
	KEEP=1  # keep the context so the operator can inspect it
	cleanup  # prints the kept path (trap would do it on exit anyway)
	trap - EXIT
	exit 0
fi

# -- run the bisection ---------------------------------------------------------

echo "bisecting: good=$GOOD bad=$BAD"
echo "context:   $CONTEXT_DIR"
git bisect start "$BAD" "$GOOD"
# Capture git's own verdict: it prints "<sha> is the first bad commit" when
# the run completes. Parsing this is robust regardless of where HEAD is left.
BISECT_OUT="$(git bisect run "$CONTEXT_DIR/predicate.sh" 2>&1)"
bisect_rc=$?
echo "$BISECT_OUT"

FIRST_BAD="$(printf '%s\n' "$BISECT_OUT" \
	| grep -oE '^[0-9a-f]{7,40} is the first bad commit' \
	| awk '{print $1}' | head -1 || true)"
git bisect reset >/dev/null 2>&1 || true

echo
if [[ $bisect_rc -eq 0 && -n "$FIRST_BAD" ]]; then
	echo "first-bad commit: $FIRST_BAD"
	git --no-pager log -1 --format='  %h %ad %s' --date=short "$FIRST_BAD" || true
elif [[ $bisect_rc -eq 0 ]]; then
	echo "bisect finished without identifying a first-bad commit"
else
	echo "bisect did not complete (exit $bisect_rc); tree state reset"
fi
cat <<'CAVEATS'

Honesty notes (docs/GIT_INVESTIGATION.md):
  * The first-bad commit is where the observable regression FIRST APPEARS
    under this gate — it is not automatically the commit that CAUSED it.
    Save-schema migrations, asset changes or fixture drift can surface a
    regression earlier than its true cause (correlation != causation).
  * The predicate only covers what its scenario + contract check; a
    regression outside that coverage is invisible to this bisect.
  * Skipped commits (exit 125) are NOT judged: the first-bad commit is the
    first bad commit among those actually tested, which may be later than
    the true first-bad commit in the range.
CAVEATS

exit "$bisect_rc"