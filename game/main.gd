extends Control

const VersionInfo := preload("res://version.gd")
const ClAdapter := preload("res://adapter/cl_adapter.gd")

# Main — mode selection (headless adapter vs UI) + the polished UI.
#
# Adapter mode (headless): selected by the `--adapter` user arg (after `--`)
# or the CL_ADAPTER=1 env var. Runs the cl_protocol:1 stdio loop using the
# M1-verified pattern: blocking OS.read_string_from_stdin() on the main loop,
# print() responses to stdout, no threads (a thread blocked in stdin read
# prevents clean process exit). Launch with --no-header (NOT --quiet).
#
# UI mode: builds the Outpost 7 interface (title screen, region view, HUD,
# quest panel, dialogue, actions) driving the SAME GameState.execute_action()
# functions as the adapter — the game is real, not just an adapter shell.
#
# Screenshot mode (release media): `--screenshot <name> [--shot-dir <path>]`
# builds the UI, optionally drives a scripted gameplay state, waits for the
# layout to settle, captures the viewport to <shot-dir>/<name>.png and exits.
# Run with LIBGL_ALWAYS_SOFTWARE=1 for software-GL rendering (no GPU needed).
#
# Visual identity (v0.2.0 polish): deep blue-grey/teal palette with warm amber
# accent lighting, matching the generated artwork (docs/GAME_ASSETS.md).
# Artwork/audio are loaded when present; the UI degrades gracefully to styled
# panels/silence when an asset is missing, so headless runs never depend on it.

# ---------------------------------------------------------------- palette

const COL_BG := Color("#0d1b2a")
const COL_PANEL := Color("#1b263b")
const COL_PANEL_LIGHT := Color("#223349")
const COL_BORDER := Color("#3d5a80")
const COL_TEXT := Color("#e0e1dd")
const COL_TEXT_DIM := Color("#9aa7b8")
const COL_AMBER := Color("#f4a261")
const COL_DONE := Color("#7fb069")
const COL_AVAILABLE := Color("#f4a261")
const COL_ACTIVE := Color("#6fc3df")
const COL_LOCKED := Color("#6c757d")
const COL_ERROR := Color("#e07a5f")

# ---------------------------------------------------------------- assets

const TITLE_ART := "res://assets/art/title.png"
const REN_PORTRAIT := "res://assets/art/ren_portrait.png"
const REGION_ART := {
	"outpost": "res://assets/art/region_outpost.png",
	"lab": "res://assets/art/region_lab.png",
	"comms_array": "res://assets/art/region_comms_array.png",
	"med_bay": "res://assets/art/region_med_bay.png",
	"reactor_core": "res://assets/art/region_reactor_core.png",
}
const MUSIC_PATH := "res://assets/audio/theme.ogg"
const SFX_PATHS := {
	"click": "res://assets/audio/sfx_click.ogg",
	"quest": "res://assets/audio/sfx_quest.ogg",
	"craft": "res://assets/audio/sfx_craft.ogg",
	"scan": "res://assets/audio/sfx_scan.ogg",
	"travel": "res://assets/audio/sfx_travel.ogg",
	"error": "res://assets/audio/sfx_error.ogg",
}

# Quest status presentation (observation vocabulary: locked/available/active/done).
const QUEST_STATUS_STYLE := {
	"locked": {"color": COL_LOCKED, "glyph": "○", "hint": "Locked"},
	"available": {"color": COL_AVAILABLE, "glyph": "◉", "hint": "Cleared for work"},
	"active": {"color": COL_ACTIVE, "glyph": "◉", "hint": "In progress"},
	"done": {"color": COL_DONE, "glyph": "●", "hint": "Complete"},
}

# ---------------------------------------------------------------- state

var _adapter_mode := false
var _adapter = null
var _loop_done := false

var _screenshot_mode := false
var _screenshot_name := ""
var _screenshot_dir := ""

var _theme: Theme
var _status_label: Label
var _dialogue_label: Label
var _log_label: Label
var _explore_option: OptionButton
var _topic_option: OptionButton
var _region_art: TextureRect
var _region_fallback: ColorRect
var _region_caption: Label
var _quest_rows := {}
var _energy_bar: ProgressBar
var _abilities_label: Label
var _region_label: Label
var _prev_quest_status := {}

# Audio (UI mode only; headless runs skip audio entirely).
var _audio_enabled := false
var _audio_muted := false
var _audio_volume := 0.7
var _music_player: AudioStreamPlayer
var _sfx_players := {}
var _mute_button: Button


func _ready() -> void:
	_adapter_mode = _detect_adapter_mode()
	if _adapter_mode:
		_adapter = ClAdapter.new()
		printerr("[cl] adapter mode: game=%s version=%s save_schema=%d" % [
			VersionInfo.GAME_ID, VersionInfo.GAME_VERSION, VersionInfo.SAVE_SCHEMA_VERSION])
		return
	_screenshot_mode = _detect_screenshot_mode()
	_setup_ui()
	_refresh_ui()
	if _screenshot_mode:
		_run_screenshot()


func _detect_adapter_mode() -> bool:
	var user_args: Array = OS.get_cmdline_user_args()
	for arg in user_args:
		if String(arg) == "--adapter":
			return true
	return OS.get_environment("CL_ADAPTER") == "1"


# Screenshot mode: `--screenshot <name> [--shot-dir <path>]` (user args after
# `--`), with CL_SHOT_DIR as the directory fallback.
func _detect_screenshot_mode() -> bool:
	var user_args: Array = OS.get_cmdline_user_args()
	for i in user_args.size():
		if String(user_args[i]) == "--screenshot" and i + 1 < user_args.size():
			_screenshot_name = String(user_args[i + 1])
			break
	if _screenshot_name.is_empty():
		return false
	for i in user_args.size():
		if String(user_args[i]) == "--shot-dir" and i + 1 < user_args.size():
			_screenshot_dir = String(user_args[i + 1])
			break
	if _screenshot_dir.is_empty():
		_screenshot_dir = OS.get_environment("CL_SHOT_DIR")
	if _screenshot_dir.is_empty():
		_screenshot_dir = "user://shots"
	return true


func _process(_delta: float) -> void:
	if _adapter_mode and not _loop_done:
		_loop_done = true
		_run_adapter_loop()


func _run_adapter_loop() -> void:
	while true:
		var line := OS.read_string_from_stdin()
		if line.strip_edges() == "":
			printerr("[cl] stdin EOF — shutting down")
			break
		var response: String = _adapter.handle_line(line)
		if response != "":
			print(response)
		if _adapter.should_exit:
			printerr("[cl] terminate received — exiting")
			break
	get_tree().quit()


# ---------------------------------------------------------------- theme


func _build_theme() -> Theme:
	var theme := Theme.new()
	theme.default_font_size = 14

	var panel := StyleBoxFlat.new()
	panel.bg_color = COL_PANEL
	panel.border_color = COL_BORDER
	panel.set_border_width_all(1)
	panel.set_corner_radius_all(6)
	panel.set_content_margin_all(10)
	theme.set_stylebox("panel", "PanelContainer", panel)

	var bg := StyleBoxFlat.new()
	bg.bg_color = COL_BG
	theme.set_stylebox("background", "PanelContainer", bg)

	var button_normal := StyleBoxFlat.new()
	button_normal.bg_color = COL_PANEL_LIGHT
	button_normal.border_color = COL_BORDER
	button_normal.set_border_width_all(1)
	button_normal.set_corner_radius_all(4)
	button_normal.set_content_margin_all(8)
	theme.set_stylebox("normal", "Button", button_normal)

	var button_hover := button_normal.duplicate()
	button_hover.bg_color = COL_BORDER
	theme.set_stylebox("hover", "Button", button_hover)

	var button_pressed := button_normal.duplicate()
	button_pressed.bg_color = COL_AMBER
	theme.set_stylebox("pressed", "Button", button_pressed)

	for type in ["Label", "Button"]:
		theme.set_color("font_color", type, COL_TEXT)
	theme.set_color("font_color", "OptionButton", COL_TEXT)
	theme.set_color("font_hover_color", "Button", COL_TEXT)
	theme.set_color("font_pressed_color", "Button", COL_BG)

	var progress_bg := StyleBoxFlat.new()
	progress_bg.bg_color = COL_PANEL_LIGHT
	progress_bg.set_corner_radius_all(3)
	theme.set_stylebox("background", "ProgressBar", progress_bg)
	var progress_fill := StyleBoxFlat.new()
	progress_fill.bg_color = COL_AMBER
	progress_fill.set_corner_radius_all(3)
	theme.set_stylebox("fill", "ProgressBar", progress_fill)
	return theme


# ---------------------------------------------------------------- UI mode


func _setup_ui() -> void:
	_theme = _build_theme()
	theme = _theme
	_setup_audio()
	if _screenshot_mode and _screenshot_name != "title":
		_build_main_screen()
	else:
		# Interactive play (and the title screenshot) starts on the title screen.
		_build_title_screen()


func _setup_audio() -> void:
	# Headless runs have no audio device: skip audio entirely so the headless
	# adapter path and UI smoke tests are unaffected (AGENTS rule 7 / brief).
	if DisplayServer.get_name() == "headless":
		return
	# Screenshot runs render under software GL: keep them silent and device-free.
	if _screenshot_mode:
		return
	if OS.get_environment("CL_AUDIO_MUTE") == "1":
		_audio_muted = true
	var theme_stream = _load_stream(MUSIC_PATH)
	if theme_stream != null:
		_music_player = AudioStreamPlayer.new()
		_music_player.stream = theme_stream
		add_child(_music_player)
		_apply_audio_volumes()
		_music_player.play()
	for sfx_id in SFX_PATHS:
		var stream = _load_stream(SFX_PATHS[sfx_id])
		if stream != null:
			var player := AudioStreamPlayer.new()
			player.stream = stream
			add_child(player)
			_sfx_players[sfx_id] = player
	_apply_audio_volumes()
	_audio_enabled = _music_player != null or not _sfx_players.is_empty()


func _load_stream(path: String):
	if not ResourceLoader.exists(path):
		return null
	return load(path)


func _load_texture(path: String) -> Texture2D:
	if not ResourceLoader.exists(path):
		return null
	return load(path)


func _apply_audio_volumes() -> void:
	var music_db := linear_to_db(maxf(_audio_volume, 0.01) * 0.45) if _audio_volume > 0.01 else -60.0
	var sfx_db := linear_to_db(maxf(_audio_volume, 0.01)) if _audio_volume > 0.01 else -60.0
	if _audio_muted:
		music_db = -60.0
		sfx_db = -60.0
	if _music_player != null:
		_music_player.volume_db = music_db
	for player in _sfx_players.values():
		player.volume_db = sfx_db


func _play_sfx(sfx_id: String) -> void:
	if _audio_muted or not _audio_enabled:
		return
	if _sfx_players.has(sfx_id):
		_sfx_players[sfx_id].play()


# ---------------------------------------------------------------- title screen


func _build_title_screen() -> void:
	var root := Control.new()
	root.set_anchors_preset(Control.PRESET_FULL_RECT)
	add_child(root)

	var art := _load_texture(TITLE_ART)
	if art != null:
		var bg := TextureRect.new()
		bg.set_anchors_preset(Control.PRESET_FULL_RECT)
		bg.texture = art
		bg.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_COVERED
		bg.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
		root.add_child(bg)
	else:
		var fallback := ColorRect.new()
		fallback.color = COL_BG
		fallback.set_anchors_preset(Control.PRESET_FULL_RECT)
		root.add_child(fallback)

	# Readability scrim: horizontal gradient (dark at the text column, fading to
	# transparent) so the art stays visible on the right.
	var gradient := Gradient.new()
	gradient.offsets = PackedFloat32Array([0.0, 0.55, 1.0])
	gradient.colors = PackedColorArray([
		Color(0.03, 0.07, 0.12, 0.78),
		Color(0.03, 0.07, 0.12, 0.42),
		Color(0.03, 0.07, 0.12, 0.0),
	])
	var scrim_texture := GradientTexture2D.new()
	scrim_texture.gradient = gradient
	scrim_texture.width = 128
	scrim_texture.height = 8
	scrim_texture.fill_from = Vector2(0.0, 0.5)
	scrim_texture.fill_to = Vector2(1.0, 0.5)
	var scrim := TextureRect.new()
	scrim.texture = scrim_texture
	scrim.set_anchors_preset(Control.PRESET_FULL_RECT)
	scrim.stretch_mode = TextureRect.STRETCH_SCALE
	scrim.mouse_filter = Control.MOUSE_FILTER_IGNORE
	root.add_child(scrim)

	var column := VBoxContainer.new()
	column.set_anchors_preset(Control.PRESET_CENTER_LEFT)
	column.offset_left = 80
	column.offset_top = -170
	column.offset_right = 600
	column.offset_bottom = 170
	column.add_theme_constant_override("separation", 14)
	root.add_child(column)

	var title := Label.new()
	title.text = "ECHOES OF\nOUTPOST 7"
	title.add_theme_font_size_override("font_size", 54)
	title.add_theme_color_override("font_color", COL_TEXT)
	title.add_theme_color_override("font_outline_color", COL_BG)
	title.add_theme_constant_override("outline_size", 10)
	column.add_child(title)

	var subtitle := Label.new()
	subtitle.text = "The lights are still on. Keep them that way."
	subtitle.add_theme_font_size_override("font_size", 18)
	subtitle.add_theme_color_override("font_color", COL_AMBER)
	column.add_child(subtitle)

	var spacer := Control.new()
	spacer.custom_minimum_size = Vector2(0, 12)
	column.add_child(spacer)

	var begin := Button.new()
	begin.text = "Begin Shift"
	begin.add_theme_font_size_override("font_size", 18)
	begin.pressed.connect(func() -> void:
		_play_sfx("click")
		_enter_main_screen())
	column.add_child(begin)

	var meta := Label.new()
	meta.text = "v%s — save schema %d — Godot %s" % [
		VersionInfo.GAME_VERSION, VersionInfo.SAVE_SCHEMA_VERSION, Engine.get_version_info().string]
	meta.add_theme_font_size_override("font_size", 12)
	meta.add_theme_color_override("font_color", COL_TEXT_DIM)
	column.add_child(meta)


func _enter_main_screen() -> void:
	for child in get_children():
		child.queue_free()
	_build_main_screen()
	_refresh_ui()


# ---------------------------------------------------------------- main screen


func _build_main_screen() -> void:
	var margin := MarginContainer.new()
	margin.set_anchors_preset(Control.PRESET_FULL_RECT)
	margin.add_theme_constant_override("margin_left", 14)
	margin.add_theme_constant_override("margin_top", 10)
	margin.add_theme_constant_override("margin_right", 14)
	margin.add_theme_constant_override("margin_bottom", 10)
	add_child(margin)
	var vbox := VBoxContainer.new()
	vbox.add_theme_constant_override("separation", 8)
	margin.add_child(vbox)

	vbox.add_child(_build_hud_bar())

	var content := HBoxContainer.new()
	content.add_theme_constant_override("separation", 10)
	content.size_flags_vertical = Control.SIZE_EXPAND_FILL
	vbox.add_child(content)
	content.add_child(_build_region_view())
	content.add_child(_build_quest_panel())

	vbox.add_child(_build_dialogue_box())
	vbox.add_child(_build_action_grid())

	_log_label = Label.new()
	_log_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_log_label.add_theme_color_override("font_color", COL_TEXT_DIM)
	_log_label.text = "Ready. Talk to Ren about the reactor to start the shift."
	vbox.add_child(_log_label)


func _build_hud_bar() -> Control:
	var panel := PanelContainer.new()
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 14)
	panel.add_child(row)

	var brand := Label.new()
	brand.text = "ECHOES OF OUTPOST 7"
	brand.add_theme_color_override("font_color", COL_AMBER)
	brand.add_theme_font_size_override("font_size", 15)
	row.add_child(brand)

	row.add_child(_make_label("Energy", COL_TEXT_DIM))
	_energy_bar = ProgressBar.new()
	_energy_bar.custom_minimum_size = Vector2(180, 16)
	_energy_bar.show_percentage = false
	_energy_bar.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	row.add_child(_energy_bar)

	_region_label = _make_label("", COL_TEXT)
	row.add_child(_region_label)
	_abilities_label = _make_label("", COL_TEXT_DIM)
	row.add_child(_abilities_label)

	var spacer := Control.new()
	spacer.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	row.add_child(spacer)

	var volume := HSlider.new()
	volume.custom_minimum_size = Vector2(90, 16)
	volume.min_value = 0.0
	volume.max_value = 1.0
	volume.step = 0.05
	volume.value = _audio_volume
	volume.tooltip_text = "Volume"
	volume.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	volume.value_changed.connect(func(value: float) -> void:
		_audio_volume = value
		_apply_audio_volumes())
	row.add_child(volume)

	_mute_button = Button.new()
	_mute_button.text = "Sound: %s" % ("Off" if _audio_muted else "On")
	_mute_button.pressed.connect(func() -> void:
		_audio_muted = not _audio_muted
		_mute_button.text = "Sound: %s" % ("Off" if _audio_muted else "On")
		_apply_audio_volumes()
		if not _audio_muted:
			_play_sfx("click"))
	row.add_child(_mute_button)
	return panel


func _build_region_view() -> Control:
	var column := VBoxContainer.new()
	column.add_theme_constant_override("separation", 6)
	column.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	column.size_flags_vertical = Control.SIZE_EXPAND_FILL

	var view := Control.new()
	view.custom_minimum_size = Vector2(520, 260)
	view.size_flags_vertical = Control.SIZE_EXPAND_FILL
	column.add_child(view)

	var art := _load_texture(_current_region_art_path())
	_region_fallback = ColorRect.new()
	_region_fallback.color = COL_PANEL
	_region_fallback.set_anchors_preset(Control.PRESET_FULL_RECT)
	view.add_child(_region_fallback)
	_region_art = TextureRect.new()
	_region_art.set_anchors_preset(Control.PRESET_FULL_RECT)
	_region_art.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_COVERED
	_region_art.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	_region_art.mouse_filter = Control.MOUSE_FILTER_IGNORE
	if art != null:
		_region_art.texture = art
	view.add_child(_region_art)

	_region_caption = Label.new()
	_region_caption.set_anchors_preset(Control.PRESET_BOTTOM_LEFT)
	_region_caption.offset_left = 10
	_region_caption.offset_top = -34
	_region_caption.offset_right = -10
	_region_caption.offset_bottom = -8
	_region_caption.add_theme_font_size_override("font_size", 16)
	_region_caption.add_theme_color_override("font_color", COL_TEXT)
	_region_caption.add_theme_color_override("font_outline_color", COL_BG)
	_region_caption.add_theme_constant_override("outline_size", 8)
	_region_caption.mouse_filter = Control.MOUSE_FILTER_IGNORE
	view.add_child(_region_caption)

	var travel_row := HBoxContainer.new()
	travel_row.add_theme_constant_override("separation", 6)
	column.add_child(travel_row)
	travel_row.add_child(_make_label("Travel to:", COL_TEXT_DIM))
	_explore_option = OptionButton.new()
	for region_id in GameState.REGION_IDS:
		_explore_option.add_item(region_id)
	travel_row.add_child(_explore_option)
	var explore_button := Button.new()
	explore_button.text = "Explore"
	explore_button.pressed.connect(func() -> void:
		_play_sfx("click")
		_do_action("explore", {"region": _selected_text(_explore_option)}))
	travel_row.add_child(explore_button)
	return column


func _current_region_art_path() -> String:
	var region := String(GameState.state.world.current_region)
	return String(REGION_ART.get(region, ""))


func _build_quest_panel() -> Control:
	var panel := PanelContainer.new()
	panel.custom_minimum_size = Vector2(360, 0)
	var column := VBoxContainer.new()
	column.add_theme_constant_override("separation", 6)
	panel.add_child(column)

	var header := Label.new()
	header.text = "OPERATIONS"
	header.add_theme_color_override("font_color", COL_AMBER)
	header.add_theme_font_size_override("font_size", 15)
	column.add_child(header)

	for quest_id in GameState.QUEST_IDS:
		column.add_child(_build_quest_row(quest_id))

	var inv_header := Label.new()
	inv_header.text = "INVENTORY"
	inv_header.add_theme_color_override("font_color", COL_AMBER)
	inv_header.add_theme_font_size_override("font_size", 13)
	inv_header.add_theme_constant_override("margin_top", 8)
	column.add_child(inv_header)
	_status_label = Label.new()
	_status_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_status_label.add_theme_color_override("font_color", COL_TEXT_DIM)
	column.add_child(_status_label)
	return panel


func _build_quest_row(quest_id: String) -> Control:
	var panel := PanelContainer.new()
	panel.custom_minimum_size = Vector2(0, 56)
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 8)
	panel.add_child(row)

	var glyph := Label.new()
	glyph.custom_minimum_size = Vector2(18, 0)
	glyph.add_theme_font_size_override("font_size", 16)
	row.add_child(glyph)

	var text_column := VBoxContainer.new()
	text_column.add_theme_constant_override("separation", 2)
	text_column.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	row.add_child(text_column)

	var title := Label.new()
	title.text = String(GameState.QUEST_DEFS[quest_id].title)
	title.add_theme_font_size_override("font_size", 14)
	text_column.add_child(title)

	var hint := Label.new()
	hint.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	hint.add_theme_font_size_override("font_size", 11)
	hint.add_theme_color_override("font_color", COL_TEXT_DIM)
	text_column.add_child(hint)

	_quest_rows[quest_id] = {"panel": panel, "glyph": glyph, "hint": hint, "title": title}
	return panel


func _build_dialogue_box() -> Control:
	var panel := PanelContainer.new()
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 10)
	panel.add_child(row)

	var portrait_frame := Control.new()
	portrait_frame.custom_minimum_size = Vector2(84, 84)
	portrait_frame.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	row.add_child(portrait_frame)
	var portrait_bg := ColorRect.new()
	portrait_bg.color = COL_PANEL_LIGHT
	portrait_bg.set_anchors_preset(Control.PRESET_FULL_RECT)
	portrait_frame.add_child(portrait_bg)
	var portrait := _load_texture(REN_PORTRAIT)
	if portrait != null:
		var portrait_rect := TextureRect.new()
		portrait_rect.set_anchors_preset(Control.PRESET_FULL_RECT)
		portrait_rect.texture = portrait
		portrait_rect.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_COVERED
		portrait_rect.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
		portrait_frame.add_child(portrait_rect)

	var text_column := VBoxContainer.new()
	text_column.add_theme_constant_override("separation", 4)
	text_column.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	row.add_child(text_column)
	var speaker := Label.new()
	speaker.text = "ENGINEER REN"
	speaker.add_theme_color_override("font_color", COL_AMBER)
	speaker.add_theme_font_size_override("font_size", 12)
	text_column.add_child(speaker)
	_dialogue_label = Label.new()
	_dialogue_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_dialogue_label.custom_minimum_size = Vector2(0, 54)
	_dialogue_label.text = "Ren: Outpost 7 still stands. Barely. What do you need?"
	text_column.add_child(_dialogue_label)

	var talk_column := VBoxContainer.new()
	talk_column.add_theme_constant_override("separation", 4)
	talk_column.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	row.add_child(talk_column)
	_topic_option = OptionButton.new()
	for topic in GameState.REN_TOPICS:
		_topic_option.add_item(topic)
	talk_column.add_child(_topic_option)
	var talk_button := Button.new()
	talk_button.text = "Talk"
	talk_button.pressed.connect(func() -> void:
		_play_sfx("click")
		_do_action("talk_ren", {"topic": _selected_text(_topic_option)}))
	talk_column.add_child(talk_button)
	return panel


func _build_action_grid() -> Control:
	var panel := PanelContainer.new()
	var grid := GridContainer.new()
	grid.columns = 4
	grid.add_theme_constant_override("h_separation", 6)
	grid.add_theme_constant_override("v_separation", 6)
	panel.add_child(grid)
	_add_button(grid, "Collect scrap", func() -> void: _do_action("collect_scrap", {"amount": 1}))
	_add_button(grid, "Craft coil", func() -> void: _do_action("craft_coil", {"amount": 1}))
	_add_button(grid, "Craft medkit", func() -> void: _do_action("craft_medkit", {}))
	_add_button(grid, "Restore power", func() -> void: _do_action("restore_power", {}))
	_add_button(grid, "Restore comms", func() -> void: _do_action("restore_comms", {}))
	_add_button(grid, "Scan area", func() -> void: _do_action("scan_area", {}))
	_add_button(grid, "Rest", func() -> void: _do_action("rest", {}))
	_add_button(grid, "Save game", func() -> void: _do_action("save_game", {}))
	return panel


func _make_label(text: String, color: Color) -> Label:
	var label := Label.new()
	label.text = text
	label.add_theme_color_override("font_color", color)
	label.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	return label


func _add_button(parent: Container, text: String, handler: Callable) -> void:
	var button := Button.new()
	button.text = text
	button.pressed.connect(handler)
	parent.add_child(button)


func _selected_text(option: OptionButton) -> String:
	if option.selected < 0:
		return ""
	return option.get_item_text(option.selected)


func _do_action(action_id: String, params: Dictionary) -> void:
	var result := GameState.execute_action(action_id, params)
	if bool(result.get("ok", false)):
		var message := "%s: ok" % action_id
		if result.has("save_path"):
			message += " — saved to %s" % String(result.get("save_path"))
		_set_log(message)
		if action_id == "talk_ren":
			_dialogue_label.text = GameState.ren_line(_selected_text(_topic_option))
		match action_id:
			"craft_coil", "craft_medkit":
				_play_sfx("craft")
			"scan_area":
				_play_sfx("scan")
			"explore":
				_play_sfx("travel")
	else:
		_set_log("%s failed: %s" % [action_id, String(result.get("error", "unknown error"))])
		_play_sfx("error")
	_check_quest_feedback()
	_refresh_ui()


# Progression feedback: quest status changes are surfaced in the log (and with
# the quest chime) so the player sees the dependency graph move.
func _check_quest_feedback() -> void:
	var observation := GameState.observe()
	for quest_id in observation.quests:
		var status := String(observation.quests[quest_id].status)
		var previous := String(_prev_quest_status.get(quest_id, ""))
		if previous != "" and previous != status:
			var title := String(observation.quests[quest_id].title)
			if status == "done":
				_set_log("Quest complete: %s" % title)
			else:
				_set_log("Quest updated: %s — %s" % [title, status])
			_play_sfx("quest")
		_prev_quest_status[quest_id] = status


func _set_log(message: String) -> void:
	if _log_label != null:
		_log_label.text = message


func _refresh_ui() -> void:
	if _region_caption == null:
		return
	var observation := GameState.observe()
	var region_id := String(observation.world.current_region)

	# Region view.
	var art_path := String(REGION_ART.get(region_id, ""))
	var art := _load_texture(art_path) if not art_path.is_empty() else null
	if art != null:
		_region_art.texture = art
		_region_fallback.color = Color(0, 0, 0, 0)
	else:
		_region_art.texture = null
		_region_fallback.color = COL_PANEL
	var region_info: Dictionary = observation.world.regions[region_id]
	var region_state := "undiscovered"
	if bool(region_info.discovered):
		region_state = "discovered"
	elif bool(region_info.accessible):
		region_state = "accessible"
	_region_caption.text = "%s — %s" % [region_id.replace("_", " ").capitalize(), region_state]

	# HUD.
	_energy_bar.max_value = int(observation.energy["max"])
	_energy_bar.value = int(observation.energy["current"])
	# Tint the whole bar red only when energy is critical (a green tint over the
	# amber fill reads as mud).
	_energy_bar.modulate = Color(1, 1, 1, 1) if int(observation.energy["current"]) > 30 else COL_ERROR
	_region_label.text = "Region: %s" % region_id.replace("_", " ")
	var abilities: Array = observation.abilities.unlocked
	_abilities_label.text = "Abilities: " + (", ".join(abilities) if not abilities.is_empty() else "(none)")

	# Quest panel.
	for quest_id in observation.quests:
		if not _quest_rows.has(quest_id):
			continue
		var quest: Dictionary = observation.quests[quest_id]
		var status := String(quest.status)
		var style: Dictionary = QUEST_STATUS_STYLE.get(status, QUEST_STATUS_STYLE["locked"])
		var row: Dictionary = _quest_rows[quest_id]
		(row.glyph as Label).add_theme_color_override("font_color", style.color)
		(row.glyph as Label).text = String(style.glyph)
		var hint := String(style.hint)
		var deps: Array = quest.deps
		if status == "locked" and not deps.is_empty():
			var dep_titles: Array = []
			for dep_id in deps:
				dep_titles.append(String(GameState.QUEST_DEFS[dep_id].title))
			hint = "Requires: " + ", ".join(dep_titles)
		(row.hint as Label).text = hint
		(row.hint as Label).add_theme_color_override("font_color",
			COL_TEXT_DIM if status == "locked" else style.color)

	# Inventory summary (quest panel footer).
	var inventory_parts: Array = []
	for item_id in observation.inventory.items:
		var item: Dictionary = observation.inventory.items[item_id]
		if int(item.count) > 0:
			inventory_parts.append("%s x%d" % [item_id, int(item.count)])
	_status_label.text = ", ".join(inventory_parts) if not inventory_parts.is_empty() else "(empty)"


# ---------------------------------------------------------------- screenshots


func _run_screenshot() -> void:
	# Scripted gameplay states for release media (real GameState actions, real
	# rendering — no fabricated UI).
	match _screenshot_name:
		"midgame":
			_quiet_action("talk_ren", {"topic": "reactor"})
			_set_dialogue_to_topic("reactor")
			_quiet_action("explore", {"region": "lab"})
			_quiet_action("collect_scrap", {"amount": 3})
			_quiet_action("craft_coil", {"amount": 1})
			_quiet_action("explore", {"region": "reactor_core"})
			_quiet_action("restore_power", {})
			_set_log("Reactor power restored. The comms array can be re-powered next.")
		"completion":
			_quiet_action("talk_ren", {"topic": "reactor"})
			_set_dialogue_to_topic("reactor")
			_quiet_action("explore", {"region": "lab"})
			_quiet_action("collect_scrap", {"amount": 3})
			_quiet_action("craft_coil", {"amount": 1})
			_quiet_action("explore", {"region": "reactor_core"})
			_quiet_action("restore_power", {})
			_quiet_action("explore", {"region": "comms_array"})
			_quiet_action("restore_comms", {})
			_quiet_action("collect_scrap", {"amount": 1})
			_quiet_action("craft_coil", {"amount": 1})
			_quiet_action("craft_medkit", {})
			_set_log("Quest complete: Supply the Medbay — all operations cleared.")
		"feedback":
			_quiet_action("talk_ren", {"topic": "reactor"})
			_set_dialogue_to_topic("reactor")
			_quiet_action("explore", {"region": "lab"})
			_quiet_action("collect_scrap", {"amount": 3})
			_quiet_action("craft_coil", {"amount": 1})
			_quiet_action("explore", {"region": "reactor_core"})
			_quiet_action("restore_power", {})
			# A game-level failure: the contract-relevant moment (scan is kept,
			# the repeat attempt fails cleanly).
			_do_action("restore_power", {})
	_refresh_ui()
	# Let the layout settle and textures draw, then capture. Every exit path
	# must quit: a dead coroutine would otherwise hang the process.
	for _i in 8:
		await get_tree().process_frame
	var viewport := get_viewport()
	var viewport_texture := viewport.get_texture() if viewport != null else null
	if viewport_texture == null:
		printerr("[cl] screenshot failed: no viewport texture (headless renderer cannot capture)")
		get_tree().quit(1)
		return
	var image := viewport_texture.get_image()
	if image == null:
		printerr("[cl] screenshot failed: viewport texture returned no image (headless renderer cannot capture)")
		get_tree().quit(1)
		return
	var path := _screenshot_dir.path_join(_screenshot_name + ".png")
	var error := image.save_png(path)
	if error != OK:
		printerr("[cl] screenshot save failed (%d): %s" % [error, path])
		get_tree().quit(1)
	else:
		printerr("[cl] screenshot saved: %s (%dx%d)" % [path, image.get_width(), image.get_height()])
		get_tree().quit()


func _quiet_action(action_id: String, params: Dictionary) -> void:
	var result := GameState.execute_action(action_id, params)
	if not bool(result.get("ok", false)):
		printerr("[cl] scripted action '%s' failed: %s" % [action_id, String(result.get("error", ""))])


# Scripted screenshot states show Ren's actual line for the scripted topic and
# sync the topic selector to it.
func _set_dialogue_to_topic(topic: String) -> void:
	if _dialogue_label != null:
		_dialogue_label.text = GameState.ren_line(topic)
	if _topic_option != null:
		for i in _topic_option.item_count:
			if _topic_option.get_item_text(i) == topic:
				_topic_option.selected = i
				break