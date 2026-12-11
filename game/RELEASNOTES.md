# Echoes of Outpost 7 — Release Notes

In-world maintenance log for the outpost terminal software.

## 1.2.0 — Compatibility fix (current build)

- **Save migration repaired.** Engineer Ren's conversation memory (dialogue
  flags) is preserved when older saves are migrated forward (schema 1 → 3).
  This release is a compatibility fix; no gameplay rules changed.
- **Reactor reward in place.** Completing the reactor power restoration grants
  the `scan` ability, per the original engineering charter.
- **Save format restructure reverted.** The 1.1.0 inventory `keywords` field is
  back to `tags`; `world.current` is back to `world.current_region`. Migration
  from 1.1.0-era saves is lossless.

### Operations polish (same 1.2.0 build line)

- **Operations board.** Quests now carry titles and dependencies in the
  observation stream (`{title, deps, status}` with
  locked/available/active/done), so the outpost terminal — and any monitoring
  dashboard reading the adapter — can render the progression graph. Restoring
  reactor power now clears the communications operation; the comms array
  unlocks from the quest dependency, not from a conversation briefing.
  Older saves keep working: a comms quest already in progress stays in
  progress.
- **Outpost artwork and audio.** The terminal now draws generated region
  artwork (title vista, five region views, Engineer Ren's portrait) and plays
  an original ambient theme plus interface cues. Volume and mute are
  respected; headless runs skip audio entirely. See `docs/GAME_ASSETS.md` for
  provenance.
- **Interface pass.** Cohesive deep blue-grey/teal palette with amber accent
  lighting, readable HUD (energy bar, region, abilities), quest panel with
  status glyphs and dependency hints, and progression feedback in the log.

## 1.1.0 — Comms update

See `history/v1.1/RELEASNOTES.md` for the original notes.

## 1.0.0 — Initial release

See `history/v1.0/RELEASNOTES.md`.