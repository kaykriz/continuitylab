@tool
extends EditorPlugin
## Registers the ContinuityLab dock panel (ADR 0007).
##
## Thin wrapper: all logic lives in editor_dock.gd (UI + HTTP) and
## editor_client.gd (pure URL building / parsing / formatting). The plugin
## itself never launches processes, never parses project files and never
## touches anything beyond its own dock slot. It is a pure HTTP client of the
## loopback API started by the user (`continuitylab serve`).

const ContinuityLabDock := preload("editor_dock.gd")

var _dock: Control


func _enter_tree() -> void:
    _dock = ContinuityLabDock.new()
    _dock.name = "ContinuityLab"
    add_control_to_dock(DOCK_SLOT_LEFT_UL, _dock)


func _exit_tree() -> void:
    if _dock != null:
        remove_control_from_docks(_dock)
        _dock.queue_free()
        _dock = null
