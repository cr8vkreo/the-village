extends Camera2D
## Pan with right/middle-drag or WASD/arrows, zoom with the mouse wheel (towards the cursor).
## Zoom snaps to whole steps so pixel art stays crisp. Keys are ignored while typing in a text box.

const STEPS := [1.0, 1.5, 2.0, 3.0, 4.0, 5.0, 6.0]

var step := 2
var _drag := false
var _target := Vector2.ZERO
var _zoom_target := 2.0
var bounds := Rect2(0, 0, 640, 816)


func _ready() -> void:
	_target = position
	zoom = Vector2.ONE * STEPS[step]
	_zoom_target = STEPS[step]


func overview(b: Rect2) -> void:
	bounds = b
	var vs := get_viewport_rect().size
	var fit: float = min(vs.x / b.size.x, (vs.y - 60) / b.size.y)
	_zoom_target = fit
	step = 0
	for i in STEPS.size():
		if STEPS[i] <= fit:
			step = i
	_target = b.get_center()


func focus(p: Vector2, width_px: float) -> void:
	var vs := get_viewport_rect().size
	var want: float = vs.x / max(width_px, 64.0)
	step = 0
	for i in STEPS.size():
		if STEPS[i] <= want:
			step = i
	_zoom_target = STEPS[step]
	_target = p


func snap() -> void:
	position = _target
	zoom = Vector2.ONE * _zoom_target


var follow := false        # Walk mode: the camera follows the avatar


func follow_point(p: Vector2) -> void:
	_target = p


func _typing() -> bool:
	var f := get_viewport().gui_get_focus_owner()
	return f is LineEdit or f is TextEdit


func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventMouseButton:
		var mb := event as InputEventMouseButton
		if mb.button_index in [MOUSE_BUTTON_RIGHT, MOUSE_BUTTON_MIDDLE]:
			_drag = mb.pressed
		elif mb.pressed and mb.button_index in [MOUSE_BUTTON_WHEEL_UP, MOUSE_BUTTON_WHEEL_DOWN]:
			var before := get_global_mouse_position()
			step = clampi(step + (1 if mb.button_index == MOUSE_BUTTON_WHEEL_UP else -1), 0, STEPS.size() - 1)
			_zoom_target = STEPS[step]
			# keep the point under the cursor in place
			var vs := get_viewport_rect().size
			var mouse := get_viewport().get_mouse_position()
			_target = before - (mouse - vs / 2.0) / _zoom_target
	elif event is InputEventMouseMotion and _drag:
		_target -= (event as InputEventMouseMotion).relative / zoom.x


func _process(delta: float) -> void:
	if not _typing() and not follow:
		var v := Vector2(Input.get_axis("ui_left", "ui_right"), Input.get_axis("ui_up", "ui_down"))
		for k in [[KEY_A, Vector2.LEFT], [KEY_D, Vector2.RIGHT], [KEY_W, Vector2.UP], [KEY_S, Vector2.DOWN]]:
			if Input.is_key_pressed(k[0]):
				v += k[1]
		_target += v.normalized() * 420.0 * delta / zoom.x
	_target = _target.clamp(bounds.position, bounds.end)
	var z: float = lerp(zoom.x, _zoom_target, min(1.0, delta * 10.0))
	if abs(z - _zoom_target) < 0.01:
		z = _zoom_target
	zoom = Vector2(z, z)
	position = position.lerp(_target, min(1.0, delta * 10.0))
