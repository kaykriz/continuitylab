# Handoff record: research-v020-core

**Owner:** research-core (research specialist subagent)
**Updated:** 2026-12-10T21:42+05:30
**Status:** complete

## Current objective

Investigate prior art and design options for three v0.2.0-alpha candidate capabilities
(Native Godot editor integration; gameplay recording → semantic test scenarios; visual
behavioural contract builder) and deliver a design-investigation document plus this handoff.
No product code was modified; nothing was published or pushed.

## Completed work

- [x] Read project foundations before research: `ARCHITECTURE.md`, `docs/ADAPTER_PROTOCOL.md`,
      `docs/BEHAVIOUR_CONTRACTS.md`, `docs/adr/0001–0006`, `DEVELOPMENT_STATUS.md`,
      `docs/PRIOR_ART.md` (to build on, not duplicate), `ROADMAP.md`, handoff template.
- [x] Prior-art research for all three capabilities via `web_search`, `web_fetch`, GitHub REST
      API, npm registry API and HTTP status checks (2026-12-10).
- [x] URL verification: every cited URL returned HTTP 200 (or was verified via GitHub/npm API
      metadata) except ACM DL pages (403 to curl — bot protection; abstracts confirmed via search
      results and cross-referenced with `docs/PRIOR_ART.md`, which inspected them earlier) and
      dblp (202 anti-bot response; proceedings page exists).
- [x] Wrote `docs/research/v020-prior-art-core.md` — per-capability sections (a) prior-art survey,
      (b) exists-vs-adds, (c) design sketch with effort/risks, (d) recommendation; summary table;
      full reference list.
- [x] Incremental research notes kept in `.audit-scratch/research-v020-core/notes.md` (scratch,
      not part of the deliverable).

## Modified files

- `docs/research/v020-prior-art-core.md` — **new** (the deliverable; `docs/research/` directory
  created for it).
- `docs/handoffs/research-v020-core.md` — **new** (this handoff).
- `.audit-scratch/research-v020-core/notes.md` — scratch notes (not committed deliverable).

No product code, schemas, API routes or dashboard files were modified.

## Technical decisions

- **Build on `docs/PRIOR_ART.md` rather than repeat it** — rationale: that document already
  verifies the core-product landscape (SaveCompat, Desync Doctor, recorders, patents); this
  document focuses on the three v0.2.0 features and cross-references it.
- **Capability 1 recommendation: IMPLEMENT thin EditorPlugin dock, DEFER webview embed** —
  rationale: editor-plugin mechanism is mature/official; our FastAPI API already exposes every
  operation the dock needs (health/project/versions/contracts/scenarios/runs/gate/jobs), so the
  plugin is a pure HTTP client (~3–5 dev-days); webview embedding (Godot WRY / godot-servo) is
  runtime-oriented with an always-on-top rendering caveat and unproven editor support — requires
  an ADR + evidence to revisit.
- **Capability 2 recommendation: IMPLEMENT scoped semantic-first recording + converter; ADAPT
  jfmherokiller MIT recorder patterns for an optional input-trace layer; DEFER raw-input→semantic
  inference** — rationale: raw input replay tests one build against itself (determinism + frame
  timing), while semantic actions are version-independent and already modelled by the adapter
  action catalog (`enumerate_actions`/`execute_action`) and consumed by `cl-scenario/1`; no
  verified public tool converts a session into a cross-version semantic scenario. Patent note:
  CN115510454A (NetEase, replay of recorded control data) flagged per `PRIOR_ART.md` §7.6.
- **Capability 3 recommendation: IMPLEMENT bespoke per-rule-kind forms; do NOT adopt rjsf/dmn-js
  as a core dependency** — rationale: `cl-contract/1` is a discriminated union with bespoke
  pattern syntax (`$qid` bindings) that generic JSON-Schema form libraries model poorly; four
  closed rule kinds is a small stable surface; one new API endpoint (`GET
  /api/profiles/{game_id}/paths`) enables path autocomplete, the highest-UX-value piece.
- **Verification standard applied:** named projects verified via GitHub/npm API metadata or
  direct page retrieval; snippet-only facts marked as such in the document (e.g. hi-godot/godot-ai
  README, EchoAPI market signal, plasmatic-engg excluded as unverified).

## Test results

```
# URL verification (excerpt — full batch in .audit-scratch/research-v020-core/notes.md)
curl status checks: 24/24 target URLs → HTTP 200 (ACM DL 403 bot-protection, dblp 202 anti-bot,
  noted in document); GitHub API metadata verified for 9 repos; npm registry verified for 4 packages.
# No code changes → no test suite run required for this task.
```

## Unresolved issues

- **plasmatic-engg** (npm user listing claims a React JSONLogic rule builder with flow-diagram
  view) was not found in npm registry search — excluded from claims; listed as a lead only.
  Impact: none (not relied upon).
- **hi-godot/godot-ai license** not inspected (README only, via search-fetched raw). Impact:
  cited as pattern evidence only, not as a reuse candidate.
- **pie-studio and ro-nan/godot-demo-recorder have no stated license** — flagged in the document;
  they are cited as prior art, not adaptation candidates.
- Star counts / push dates are point-in-time (2026-12-10) signals.

## Exact next steps

1. Lead: review `docs/research/v020-prior-art-core.md` §1.3/§2.3/§3.3 design sketches and the
   summary table (§4); decide v0.2.0 scope ordering (suggested: 3 → 1 → 2 if capacity-constrained).
2. If Capability 1 is approved: create the editor-plugin addon scaffold (`addons/continuitylab_editor/`)
   as a bounded task for the Godot gameplay engineer; no API changes needed for MVP.
3. If Capability 2 is approved: draft a `cl-session/1` schema ADR (new schema → ADR per AGENTS.md
   rule 1) before implementation; scope to the reference adapter + demo game.
4. If Capability 3 is approved: bounded task for the frontend/UX engineer — four rule forms +
   waiver form + `GET /api/profiles/{game_id}/paths` endpoint + two-way JSON sync + a11y pass.
5. Fold durable outcomes into `DEVELOPMENT_STATUS.md` and, if a design decision is adopted,
   a new ADR (orchestrator's job per AGENTS.md rule 4 — one writer per file).

## Verified vs unfinished

**Verified:** all three capability investigations complete; every cited URL resolves (or is
explicitly marked snippet-only/bot-blocked); design sketches grounded in the actual codebase
(API routes enumerated from `src/continuitylab/api/routes.py`; current contract editor read from
`dashboard/src/views/Contracts.tsx`; scenario/contract schemas read from
`src/continuitylab/core/models.py` and `docs/BEHAVIOUR_CONTRACTS.md`); deliverable document and
this handoff written.

**Unfinished:** none for this task. Implementation of any recommended capability is explicitly
out of scope for research-core (no product code modified, per task brief and AGENTS.md rule 4).
