# Release media — Echoes of Outpost 7

Genuine in-game captures of the reference game, rendered by the actual Godot
project (`game/`) — not mockups, not dashboard screenshots.

## How these were captured

Each shot is produced by the game's built-in screenshot mode:

```
LIBGL_ALWAYS_SOFTWARE=1 DISPLAY=:0 \
  godot --no-header --resolution 1280x720 --path game -- \
  --screenshot <name> --shot-dir <this directory>
```

- Rendering runs under software OpenGL (llvmpipe) on the workstation; no GPU
  generation job is active during capture (AGENTS rule 7 sequencing).
- `title` captures the title screen at startup.
- `midgame` / `completion` / `feedback` drive **real gameplay actions** through
  `GameState.execute_action()` (the same functions the cl_protocol:1 adapter
  exposes) before capturing, so the shown quest states, inventory, abilities
  and log lines are genuine game state — see `_run_screenshot()` in
  `game/main.gd` for the exact scripted sequences.
- Every shot was visually inspected after capture (see the handoff record
  `docs/handoffs/v020-game-polish.md` for the inspection notes).

## Shots

Captured 2026-12-11 from the polished build (pre-artwork pass: region views
show the styled fallback panels until the generated artwork lands; a re-capture
follows the GPU window per the lead's sequencing). Each shot was visually
inspected after capture.

| File | Scene | State shown (verified by inspection) |
|---|---|---|
| `game-title.png` | Title screen | Fresh start; title, tagline, Begin Shift, version line `v1.2.0 — save schema 3 — Godot 4.7.2-stable (official)` |
| `game-midgame.png` | Main screen, mid-game | Quests: Restore Reactor Power **Complete**, Restore Communications **Cleared for work**, Supply the Medbay **In progress**; HUD abilities `override, scan` (scan = reactor reward); inventory `scrap x4, fuel_cell x1`; Ren's reactor dialogue line; log progression feedback |
| `game-completion.png` | Main screen, end of shift | All three operations **Complete**; abilities `override, repair, scan`; log `Quest complete: Supply the Medbay — all operations cleared.` |
| `game-feedback.png` | Main screen, failure feedback | Repeat `restore_power` fails cleanly: log `restore_power failed: reactor power is already restored` (game-level error, observation unchanged) |