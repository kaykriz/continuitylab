
extends Control

var _label: Label

func _ready() -> void:
    _label = Label.new()
    add_child(_label)
    _label.text = "hello"

func _make_request(url: String) -> void:
    var http := HTTPRequest.new()
    http.timeout = 5.0
    add_child(http)
    http.request_completed.connect(func(_r, _c, _h, _b): http.call_deferred("free"))
    http.request(url)
