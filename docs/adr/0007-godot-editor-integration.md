# ADR 0007 — Godot editor integration via a thin EditorPlugin dock

**Status:** accepted (v0.2.0-alpha)
**Date:** 2026-12-10
**Related:** ADR 0002 (adapter transport), ADR 0004 (Godot demo game),
`docs/research/v020-prior-art-core.md` §1

## Context

Developers live in the Godot editor. Surfacing compatibility runs, contracts
and gates inside the editor raises discoverability without changing the engine
architecture. Prior art (verified in the research doc): Godot's official
`EditorPlugin`/`plugin.cfg`/dock mechanism; the godot-mcp family and
Godot Stagehand/UI Automation as editor↔external-process bridges (MIT); Unity
Test Runner and Unreal Slate windows as editor-embedded testing precedents;
Godot Save Shape Check as the closest analogue (an editor plugin for a
save-compatibility tool that explicitly disclaims proving gameplay works —
exactly the boundary ContinuityLab draws differently). No public tool surfaces
cross-version compatibility runs/gates in the editor.

## Decision

1. Ship a **thin Godot editor plugin** (`editor-plugin/` addon) implemented as
   an `EditorPlugin` with a dock panel that is a **pure HTTP client of the
   existing FastAPI API** (health, project, versions, runs, gate, jobs). Zero
   API changes for the MVP; the plugin never launches processes or parses
   project files beyond pointing the user at a lab project directory.
2. The plugin talks only to a loopback server the user starts (`continuitylab
   serve`); it displays connection state, version list, run/gate results and
   job progress, and offers "open report" / "copy gate command" actions.
3. **Defer** any embedded webview (godot-servo/WRY pattern): always-on-top
   caveats and unproven editor support; revisit with evidence and a new ADR.
4. No novelty claims: the plugin adds workflow surfacing, not a new mechanism;
   positioning follows `docs/PRIOR_ART.md`.

## Consequences

- Positive: high discoverability, small surface, testable headlessly (the dock
  logic is GDScript over HTTP; CI can test the API it consumes).
- Negative: requires the user to run `serve`; editor API drift across Godot
  versions must be handled (plugin declares Godot 4.x compatibility and fails
  gracefully).
- Security: the plugin inherits the loopback trust model (SECURITY.md §4.4);
  it performs no privileged operations.