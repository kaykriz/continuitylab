# Game asset provenance — Echoes of Outpost 7

Every artwork and audio asset used by the reference game (`game/`) is **original
to this project**. Nothing is ripped from existing games, and no third-party
asset packs are used. This record satisfies the release requirement that the
demo's media be original or properly licensed, and documents how each asset was
produced so the provenance is auditable.

Licence: all assets in `game/assets/` are released under the project's MIT
licence (see `LICENSE`), like the rest of ContinuityLab.

## Production method

All generative assets were produced with the **local managed creative
pipelines** exposed by the Creative MCP server (automatic GPU handover through
the studio resource coordinator; no cloud creative processing):

| Media | Pipeline | Tool |
|---|---|---|
| Background artwork / portrait | Local FLUX image pipeline (NVFP4) | `generate_image` |
| Music theme | ACE-Step 1.5 Turbo (local, 48 kHz stereo FLAC) | `generate_music` |
| Interface sound effects | Stable Audio 3 Medium (local, 44.1 kHz stereo FLAC) | `generate_sound_batch` |

Generated audio masters are lossless FLAC; the copies committed under
`game/assets/audio/` are FFmpeg-transcoded to OGG Vorbis (the format Godot
imports natively) at high quality. Transcoding does not alter content.

UI typography uses the font bundled with the Godot engine (Open Sans family,
OFL-licensed, distributed with Godot 4.x); no external font files are added.
Quest status glyphs (○ ◉ ●) are Unicode code points rendered by the engine's
default font. All panel styling, icons and layout are procedural Godot code
(`game/main.gd`).

## Asset inventory

(Filled in as assets are generated; see `docs/handoffs/v020-game-polish.md`
for live status.)

| File | Purpose | Generated | Seed | Notes |
|---|---|---|---|---|
| `game/assets/art/title.png` | Title-screen vista | pending | 7 | 16:9 |
| `game/assets/art/region_outpost.png` | Outpost region view | pending | 7 | 16:9 |
| `game/assets/art/region_lab.png` | Lab region view | pending | 7 | 16:9 |
| `game/assets/art/region_comms_array.png` | Comms array region view | pending | 7 | 16:9 |
| `game/assets/art/region_med_bay.png` | Medbay region view | pending | 7 | 16:9 |
| `game/assets/art/region_reactor_core.png` | Reactor core region view | pending | 7 | 16:9 |
| `game/assets/art/ren_portrait.png` | Engineer Ren dialogue portrait | pending | 7 | bust portrait |
| `game/assets/audio/theme.ogg` | Ambient outpost theme (loop) | pending | — | from FLAC master |
| `game/assets/audio/sfx_click.ogg` | UI confirm cue | pending | — | |
| `game/assets/audio/sfx_quest.ogg` | Quest progression cue | pending | — | |
| `game/assets/audio/sfx_craft.ogg` | Crafting cue | pending | — | |
| `game/assets/audio/sfx_scan.ogg` | Scan cue | pending | — | |
| `game/assets/audio/sfx_travel.ogg` | Travel cue | pending | — | |
| `game/assets/audio/sfx_error.ogg` | Failure cue | pending | — | |

## Art direction

One coherent identity across all artwork: painterly digital illustration,
muted desaturated sci-fi palette of deep blue-grey and teal, warm amber accent
lighting (the outpost's only warm light source — it reads as "life" against
the cold exterior), atmospheric haze. The in-game UI palette mirrors the same
colours (`game/main.gd` palette constants), so generated art and procedural UI
share one visual language.