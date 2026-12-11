# Handoff record: v020-game-polish (creative/game specialist)

**Owner:** track-game
**Updated:** 2026-12-11T02:20+05:30
**Status:** in progress

## Current objective

Transform Echoes of Outpost 7 (`game/`, v1.2 snapshot) into a polished, playable
demonstration game for the v0.2.0-alpha release media: original artwork and audio
(managed GPU pipelines only), a quest progression data model exposed through the
reference adapter's `observe_state` for the dashboard quest graph (capability 6),
a coherent visual identity + readable HUD with visible progression feedback, and
genuine in-game screenshots under `docs/media/`. Headless adapter behaviour and
the existing scenario/contract tests must stay green.

## Completed work

- [x] Quest progression data model implemented and verified (see smoke driver
  below): `QUEST_DEFS` graph metadata, dependency-driven availability
  (`locked → available → done`), observation projection `{title, deps, status}`,
  legacy-save compatibility, 10-action catalog unchanged.
- [x] `tests/e2e/test_godot_adapter.py::test_observe_initial_shape` updated
  minimally for the new shape/vocabulary (disclosed; allowed by brief).
- [x] UI rewrite in `game/main.gd`: themed palette/typography, title screen,
  region view with generated-art slots + graceful fallbacks, quest panel with
  status glyphs + dependency hints, dialogue box with Ren portrait slot, HUD
  (energy bar/region/abilities), action grid, progression feedback in log,
  audio hooks (music loop + per-cue SFX players, volume slider, mute toggle,
  headless/screenshot runs skip audio), screenshot capture mode
  (`--screenshot <name> --shot-dir <path>`).
- [x] `game/project.godot`: 1280×720 window override.
- [x] `game/RELEASNOTES.md`: operations-polish notes under the 1.2.0 line.
- [x] Verified: headless UI smoke (`--quit-after 3`, exit 0, no script errors);
  windowed software-GL screenshot pipeline produces a real 1280×720 PNG
  (`.audit-scratch/game-polish/shots/title.png`, inspected: fallback title
  screen renders correctly — palette, scrim, typography, button); adapter
  smoke driver `ALL CHECKS PASSED` (28 checks incl. legacy fixture path).

## Modified files

- `docs/handoffs/v020-game-polish.md` — this record (new).
- `game/services/game_state.gd` — quest graph + projection + availability.
- `game/adapter/cl_adapter.gd` — quest_status query description text.
- `game/main.gd` — UI rewrite + screenshot mode (adapter loop untouched).
- `game/project.godot` — window size override.
- `game/RELEASNOTES.md` — polish notes.
- `tests/e2e/test_godot_adapter.py` — minimal shape/vocabulary assertion update.

## Technical decisions

- Quest observation shape (per task brief): `quests = {quest_id: {title, deps,
  status}}` with `status ∈ locked|available|active|done`. Internal save state
  keeps `{status, stage}` (save-format compatibility with the immutable hashed
  fixtures and the v1.0/v1.1 snapshots); `observe()` projects quests to the
  required shape, mapping internal `completed` → observation `done`.
  - rationale: the brief fixes the observation shape; the save format is an
    internal detail (established in docs/handoffs/godot-game.md), and the
    fixtures under examples/demo-project/fixtures/ are immutable and hashed.
- Quest graph: q_reactor (deps []) and q_medbay (deps []) start active;
  q_comms (deps ["q_reactor"]) becomes `available` when q_reactor is completed
  (dependency-driven refresh after every action, monotonic). The previous
  dialogue-briefing unlock of q_comms is replaced by this dependency gate —
  action catalog (10 actions, ids/params) is unchanged.
  - rationale: a dependency-gated graph is what the dashboard quest graph
    renders; no e2e scenario/contract test exercises restore_comms ordering.
- Artwork/audio: generated only via the managed creative tools (automatic GPU
  handover), never competing with Godot test runs (AGENTS rule 7). Sequence:
  generate all assets first → integrate → run Godot tests/screenshots.
- Version stays 1.2.0 (presentation + quest-model polish, not a new gameplay
  version); disclosed to lead in case a bump is wanted.

## Test results

```
# Game e2e (adapter + recording), with CONTINUITYLAB_GODOT_BIN set:
$ CONTINUITYLAB_GODOT_BIN=/home/ry/AI/tools/godot-4.7.2/godot LIBGL_ALWAYS_SOFTWARE=1 \
    .venv/bin/python -m pytest tests/e2e/test_godot_adapter.py tests/e2e/test_recording_godot.py -q
14 passed in 7.81s

# Full e2e suite at an earlier point (before track-dash2's in-flight dashboard edits):
$ CONTINUITYLAB_GODOT_BIN=... LIBGL_ALWAYS_SOFTWARE=1 .venv/bin/python -m pytest tests/e2e -q
21 passed

# Full suite (no godot bin env; godot e2e skipped):
$ .venv/bin/python -m pytest -q
216 passed, 18 skipped

# Quest-model smoke driver (28 checks incl. legacy fixture + save round-trip):
$ .venv/bin/python .audit-scratch/game-polish/smoke_quests.py
ALL CHECKS PASSED

# Headless UI smoke + windowed software-GL screenshot runs: exit 0, no script errors.
```

Note: `tests/e2e/test_dashboard.py::test_matrix_view` and
`::test_cancel_button_on_running_jobs` fail against the current dashboard
build (badge casing / cancel locator). Cause: track-dash2's uncommitted
in-flight dashboard edits (git status shows dashboard/ modified). Outside this
track's write scope; reported to lead. Game e2e unaffected (14/14).

## Screenshot verification (inspected with read_image, 2026-12-11)

- `docs/media/game-title.png` — title screen: title, tagline, Begin Shift,
  version line. Verified visually.
- `docs/media/game-midgame.png` — mid-game: quest panel shows Restore Reactor
  Power **Complete** (green), Restore Communications **Cleared for work**
  (amber), Supply the Medbay **In progress** (blue); HUD abilities
  `override, scan`; inventory `scrap x4, fuel_cell x1`; Ren reactor dialogue;
  log progression feedback. Verified visually.
- `docs/media/game-completion.png` — all three operations **Complete**;
  abilities `override, repair, scan`; completion log line. Verified visually.
- `docs/media/game-feedback.png` — repeat `restore_power` fails cleanly with
  the game-level error in the log. Verified visually.
- Captured pre-artwork: region views show styled fallback panels (generated
  artwork pending the GPU window; re-capture planned after integration).

## Unresolved issues

- docs/ADAPTER_PROTOCOL.md §6 still documents the old quest shape
  `{status, stage}` — outside this track's write scope; lead should update it
  when integrating (disclosed).
- Generated artwork + audio (7 images, music, 6 SFX) are **pending**: every
  `mcp__creative__generate_image` call fails with "GPU orchestration stopped:
  Qwen4 is busy" while lead/track-engine2/track-dash2 hold the single
  inference slot. Lead instructed: HOLD GPU retries; lead will message when a
  GPU window opens. On that message: generate the batch, integrate into
  `game/assets/`, re-capture screenshots, fill `docs/GAME_ASSETS.md` inventory.
- `tests/e2e/test_dashboard.py` two failures are track-dash2's in-flight
  dashboard edits (reported to lead; not this track's scope).

## Exact next steps

1. (Blocked on lead's GPU-window message) Generate 7 images (title + 5 region
   views + Ren portrait, seed 7, 16:9 / portrait, shared art direction),
   1 music theme + 6 SFX via the managed tools; transcode audio FLAC→OGG;
   copy into `game/assets/art|audio/`.
2. Re-capture the four screenshots (artwork now present) and re-inspect.
3. Fill `docs/GAME_ASSETS.md` asset inventory with real seeds/paths/durations.
4. Re-run game e2e + full suite; finalise this record.

## Verified vs unfinished

**Verified:** quest data model (shape, dependency progression, legacy saves,
save round-trip, 10-action catalog); themed UI + HUD + quest panel +
progression feedback; screenshot capture pipeline (windowed software GL) and
four inspected genuine captures; headless UI smoke; game e2e 14/14; full suite
216 passed at last clean run; adapter protocol behaviour unchanged.
**Unfinished:** generated artwork/audio integration (GPU window pending per
lead); screenshot re-capture with artwork; GAME_ASSETS.md inventory fill-in.