# Git Investigation — Correlating Regressions with History

**Status:** v0.2.0-alpha · Capability 11 (ADR 0012) · backend/protocol track
**Companion script:** [`scripts/bisect_regression.sh`](../scripts/bisect_regression.sh)
**Research basis:** [`docs/research/v020-prior-art-extended.md`](research/v020-prior-art-extended.md) §11

ContinuityLab *detects* behavioural regressions across game versions. This
document covers the second half of the story: **attribution** — narrowing a
detected regression to the commit range that introduced it, using `git bisect`
driven by ContinuityLab's own stable exit codes.

---

## 1. The core principle: correlation is not causation

A bisect identifies the commit where an **observable regression first appears
under a given gate**. That is a *correlation*, and it must never be reported as
*causation*:

- **Surface ≠ cause.** A save-schema migration, an asset re-import, a fixture
  format change, or a dependency bump can make a regression *observable* many
  commits after (or before) the code change that actually caused it. The
  first-bad commit is where your gate first *sees* the problem, not necessarily
  where the problem was *written*.
- **Coverage ≠ truth.** The bisect predicate only tests what its scenario and
  contracts cover. A regression outside that coverage is invisible: bisect will
  happily report "no regression" for a build that is broken in ways the gate
  does not check.
- **Skips are not verdicts.** Commits that cannot be built or tested (exit 125)
  are *not judged*. The reported first-bad commit is the first bad commit
  **among those actually tested** — it may be later than the true first-bad
  commit in the range.
- **Monotonicity assumption.** `git bisect` assumes a good→bad transition
  along the searched history. Non-monotonic histories (a regression introduced,
  fixed, then reintroduced) need careful range choice or `--first-parent`.

**Rule of thumb:** treat the bisect result as a *starting point for
investigation* — "the behaviour changed somewhere around here" — and confirm
causation by reading the diff of the first-bad commit and its neighbours
against the specific regressed contract/rule.

## 2. Quick path: `git bisect run` with the gate (no extra tooling)

ContinuityLab's gate already has stable exit codes
([ADR 0012](adr/0012-attribution-layer-reports-and-git.md), `docs/BEHAVIOUR_CONTRACTS.md` §6):

| `continuitylab gate` exit | meaning | bisect semantics |
|---|---|---|
| 0 | all requirements satisfied | **good** |
| 1 | gate failure (regression / unsatisfied requirement) | **bad** |
| 2 | configuration error | **skip** (125) |
| 3 | execution error | **skip** (125) |
| 4 | inconclusive | **skip** (125) |

`git bisect run` itself uses: exit 0 = good, 1–127 except 125 = bad,
125 = skip (<https://git-scm.com/docs/git-bisect>). So a raw gate invocation
needs a small wrapper to map 2/3/4 → 125:

```bash
git bisect start v1.2-tag v1.0-tag
git bisect run bash -c '
  continuitylab gate --project myproj --json >/dev/null 2>&1
  rc=$?
  case $rc in 0) exit 0;; 1) exit 1;; *) exit 125;; esac
'
```

This works today with zero additional tooling, provided the project's versions
are materialised at each commit (see §3 for the guided script that handles
materialisation automatically).

## 3. Guided workflow: `scripts/bisect_regression.sh`

The guided script automates the full loop for the demo game (and any Godot
project with a materialisable `game/` directory):

```bash
scripts/bisect_regression.sh --good <rev> --bad <rev> [options]
```

For every candidate commit it:

1. materialises `game/` from the checked-out working tree (the commit bisect
   has checked out);
2. builds a fresh throwaway ContinuityLab project (baseline build materialised
   once from `--good`, candidate build per commit);
3. imports the fixture, writes the scenario + contract, and runs
   `continuitylab run --json`;
4. maps the comparison exit code onto bisect semantics (0→good, 1→bad,
   2/3/4→skip/125).

Options: `--scenario`, `--contract` (repeatable), `--fixture`, `--godot-bin`,
`--cli`, `--dry-run` (setup only, keeps the context directory for inspection),
`--keep`. The predicate is written **outside the repository** before bisecting
starts, so the test harness itself cannot change mid-bisection.

**Preflight refusals:** the script refuses to run on a working tree with
uncommitted changes to tracked files (bisect checks revisions out; untracked
files are fine), on unknown revisions, and when the Godot binary, CLI, or
fixture cannot be found.

**Honesty in the output:** on completion the script prints the first-bad
commit *and* the caveats from §1 of this document — the result is always
labelled as an observable-regression locator, never as a root-cause claim.

### Verified evidence (v0.2.0-alpha)

The script was verified end-to-end in a throwaway clone (main repository
history untouched):

- a regression was introduced in the clone (`restore_power` no longer unlocks
  the `scan` ability — mirroring the historical v1.1 regression);
- `scripts/bisect_regression.sh --good 862a8a9 --bad HEAD` bisected a 32-commit
  range and reported the introduced-regression commit as the **first bad
  commit** — exact SHA match;
- the predicate was also exercised standalone (baseline materialisation from an
  arbitrary revision, candidate materialisation, project scaffolding, real
  Godot 4.7.2 comparison, exit-code mapping).

## 4. SZZ-style correlation: why it is *not* implemented

The prior-art survey (§11a of
[`v020-prior-art-extended.md`](research/v020-prior-art-extended.md)) lists the
**SZZ algorithm** (Śliwerski, Zimmermann & Zeller 2005) as the research-side
analogue: it connects bug-*fixing* commits to the earlier commits that
*introduced* bugs by analysing changed lines, and is used for defect
prediction.

ContinuityLab deliberately does **not** ship SZZ-style automatic attribution,
because of its known limits (see "Evaluating SZZ Implementations: An Empirical
Study on the Linux Kernel",
<https://ieeexplore.ieee.org/document/10541859>, and "SZZ Unleashed",
<https://ar5iv.labs.arxiv.org/html/1903.01742>, as cited in §11a):

- **Line-based heuristics are noisy.** SZZ infers introduction commits from
  *which lines changed* in a fix commit. Refactors, reformatting, line moves
  and vendored code produce false positives; empirical studies on the Linux
  kernel report substantial precision loss for naive implementations.
- **It needs a fix commit.** SZZ attributes bugs *backwards from a fix*.
  ContinuityLab's bisect finds the first-bad commit *forwards from a detected
  regression* — a different (and for this project's workflow, more direct)
  question. There is no "fix commit" to anchor SZZ to until a human decides
  what the fix is.
- **It answers a different question.** SZZ predicts *where bugs are likely to
  live*; bisect locates *where this observable behaviour changed*. Mixing the
  two would invite exactly the causation-from-correlation error §1 warns
  about.

If SZZ-inspired correlation is ever added (surfacing commits that touch the
relevant game systems around the first-bad commit), it must be **clearly
labelled as a heuristic aid** — never as an attribution result. That is the
position §11c/§11d of the prior-art survey takes, and this document adopts it.

## 5. Prior art (summary)

Full survey with links: [`docs/research/v020-prior-art-extended.md`](research/v020-prior-art-extended.md) §11.

- **git bisect / `git bisect run`** — the foundational binary-search tool;
  exit-code predicate contract (0 good, 1–127≠125 bad, 125 skip).
- **"Fighting regressions with git bisect"** (Hamano, kernel.org) — bisect
  applied to non-crash (performance/behavioural) regressions with custom test
  scripts — exactly the pattern ContinuityLab's gate follows.
- **mozregression** (Mozilla) — canonical "bisect builds to find a regression
  range" tool; `--command` harness with exit-code semantics.
- **rustynes `scripts/regression-bisect/`** — automated `git bisect run`
  workflows for an NES emulator: harness exit-code translation + temp-worktree
  overlay. Direct game-adjacent precedent for this script's design.
- **Godot "Bisecting regressions"** — the Godot project's own bisect workflow;
  recommends narrowing with official builds first (analogous to bisecting
  between tagged releases before searching arbitrary commits).
- **SZZ** — see §4.

## 6. Limitations (explicit)

1. **Build cost.** Each bisect step materialises and launches two game builds
   (baseline + candidate). Binary search keeps this to O(log n) steps, but each
   step is a full build/run — bisecting a 1000-commit range is ~10 steps ×
   (build + compare) time.
2. **Materialisability.** Arbitrary commits may not build (missing assets,
   broken project files). The script exits 125 (skip) for those commits rather
   than guessing — reported first-bad commits are therefore *lower bounds* on
   how early the regression could have appeared.
3. **Coverage.** Only the configured scenario + contracts are tested. Widen
   coverage (more scenarios/contracts) to make bisect results more meaningful.
4. **Determinism substrate.** If the game's observations are non-deterministic,
   gate verdicts are unreliable and bisect results are meaningless. Run
   `continuitylab determinism` (or a matrix run, which gates on substrate
   determinism) *before* trusting a bisect.
5. **No distributed execution.** Bisect runs locally, sequentially. (Deferred:
   distributed execution — see the Phase 2 engine handoff.)

## 7. Relationship to the rest of the toolchain

- **Detection:** `continuitylab run` / `gate` / matrix runs (capabilities 7, 9)
  produce the regression verdict that bisect consumes.
- **Attribution:** this script narrows the verdict to a commit range.
- **Root-causing:** a human reads the first-bad commit's diff against the
  regressed contract/rule (the matrix cell's `regression_paths` and the run's
  first-divergence step are the starting points).
- **Fix verification:** after the fix, re-run the gate (or the matrix) on the
  fixed build; `scripts/verify_gate_outcomes.sh` pins both gate outcomes.