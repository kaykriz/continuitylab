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

All artwork generated 2026-12-11 with the local FLUX pipeline (`generate_image`,
seed 7, prefix `outpost7_*`); delivered copies Lanczos-downscaled from the
2048×1152 (backgrounds) / 1536×1536 (portrait) natives. Audio generated the
same day: theme with ACE-Step 1.5 Turbo (`generate_music`), SFX with Stable
Audio 3 Medium (`generate_sound_batch`, one GPU lease); lossless FLAC masters
retained in the workstation ComfyUI output directories, OGG Vorbis (q6)
delivery copies committed here.

| File | Purpose | Source job / clip | Native → delivered | Prompt summary |
|---|---|---|---|---|
| `game/assets/art/title.png` | Title-screen vista | `outpost7_title_00001_.png` | 2048×1152 → 1600×900 | Dusk outpost on alien plain; amber-lit habitats, comms mast, landing pad; two moons + ringed planet; painterly, muted teal/blue-grey + amber |
| `game/assets/art/region_outpost.png` | Outpost region view | `outpost7_region_outpost_00001_.png` | 2048×1152 → 1600×900 | Courtyard at blue hour: shuttle on amber-ringed pad, crates, floodlights, habitat modules |
| `game/assets/art/region_lab.png` | Lab region view | `outpost7_region_lab_00001_.png` | 2048×1152 → 1600×900 | Worn lab interior: benches, instruments, disassembled reactor coil, amber task lamps |
| `game/assets/art/region_comms_array.png` | Comms array region view | `outpost7_region_comms_00001_.png` | 2048×1152 → 1600×900 | Parabolic dish on rocky ridge at dusk, amber maintenance lights, layered haze |
| `game/assets/art/region_med_bay.png` | Medbay region view | `outpost7_region_medbay_00001_.png` | 2048×1152 → 1600×900 | Calm medbay interior: cots, cabinets, synthesizer counter, teal light + one amber lamp |
| `game/assets/art/region_reactor_core.png` | Reactor core region view | `outpost7_region_reactor_00001_.png` | 2048×1152 → 1600×900 | Dormant reactor vessel with copper coils, catwalks, amber strips + teal instrument glow |
| `game/assets/art/ren_portrait.png` | Engineer Ren dialogue portrait | `outpost7_ren_portrait_00001_.png` | 1536×1536 → 512×512 | Bust portrait: weathered woman engineer, grey-streaked hair, blue-grey uniform, amber-trimmed collar |
| `game/assets/audio/theme.ogg` | Ambient outpost theme (loop) | music job `2b42ca99c08a`, clip `..._1` | 72.0 s FLAC 48 kHz stereo → OGG q6 | Ambient sci-fi theme: synth pads, sub-bass drone, bell fragments, radio static; D minor, 70 BPM, instrumental |
| `game/assets/audio/sfx_click.ogg` | UI confirm cue | sound job `9ee2ba6a5e39`, clip `_1` | 1.02 s FLAC 44.1 kHz → OGG q6 | Mechanical switch tick + warm sine blip |
| `game/assets/audio/sfx_quest.ogg` | Quest progression cue | clip `_2` | 2.97 s → OGG q6 | Two-note rising bell chime + pad swell |
| `game/assets/audio/sfx_craft.ogg` | Crafting cue | clip `_3` | 2.04 s → OGG q6 | Wrench ratchet + clamp snap + steam hiss |
| `game/assets/audio/sfx_scan.ogg` | Scan cue | clip `_4` | 2.04 s → OGG q6 | Rising filtered sweep + digital shimmer |
| `game/assets/audio/sfx_travel.ogg` | Travel cue | clip `_5` | 2.04 s → OGG q6 | Airlock whoosh + hydraulic hum |
| `game/assets/audio/sfx_error.ogg` | Failure cue | clip `_6` | 1.49 s → OGG q6 | Muted double low-tone denial beep |

Licence for every row: **original, generated for this project** by the local
managed pipelines listed above; released under the project MIT licence. No
ripped, purchased or third-party-pack assets are used anywhere in `game/`.

## Art direction

One coherent identity across all artwork: painterly digital illustration,
muted desaturated sci-fi palette of deep blue-grey and teal, warm amber accent
lighting (the outpost's only warm light source — it reads as "life" against
the cold exterior), atmospheric haze. The in-game UI palette mirrors the same
colours (`game/main.gd` palette constants), so generated art and procedural UI
share one visual language.