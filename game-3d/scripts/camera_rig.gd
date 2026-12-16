extends Node3D
## Side-on cutaway camera: pan (right/middle drag, WASD/arrows), zoom (wheel, +/-), focus on a room.

var camera: Camera3D
var target := Vector3.ZERO
var distance := 24.0
var min_dist := 6.0
var max_dist := 48.0
var bounds := AABB(Vector3(-10, -20, 0), Vector3(40, 30, 4))

var _goal_target := Vector3.ZERO
var _goal_dist := 24.0
var _dragging := false


func _ready() -> void:
	camera = Camera3D.new()
	camera.fov = 34.0
	camera.near = 0.2
	camera.far = 200.0
	add_child(camera)
	camera.make_current()


func overview(b: AABB) -> void:
	bounds = b
	var c := b.get_center()
	_goal_target = Vector3(c.x + 1.5, c.y - 1.4, 1.9)
	# distance so the whole vault fits vertically (and roughly horizontally)
	var vfit := (b.size.y * 0.5 + 2.6) / tan(deg_to_rad(camera.fov * 0.5))
	var aspect := 16.0 / 9.0
	if get_viewport():
		var vs := get_viewport().get_visible_rect().size
		aspect = vs.x / max(vs.y, 1.0)
	var hfit := (b.size.x * 0.5 + 3.0) / (tan(deg_to_rad(camera.fov * 0.5)) * aspect)
	_goal_dist = clamp(max(vfit, hfit), min_dist, max_dist * 1.4)
	max_dist = max(max_dist, _goal_dist)


func focus(point: Vector3, dist: float = 9.0) -> void:
	_goal_target = Vector3(point.x, point.y, 1.9)
	_goal_dist = clamp(dist, min_dist, max_dist)


func snap() -> void:
	target = _goal_target
	distance = _goal_dist
	_apply()


func _typing() -> bool:
	# don't pan the camera while the owner is typing an order
	return get_viewport().gui_get_focus_owner() is TextEdit or get_viewport().gui_get_focus_owner() is LineEdit


func _process(delta: float) -> void:
	var pan := Vector3.ZERO
	if _typing():
		pan = Vector3.ZERO
		_clamp_goal()
		var k0: float = 1.0 - pow(0.001, delta)
		target = target.lerp(_goal_target, k0)
		distance = lerp(distance, _goal_dist, k0)
		_apply()
		return
	if Input.is_key_pressed(KEY_A) or Input.is_key_pressed(KEY_LEFT):
		pan.x -= 1
	if Input.is_key_pressed(KEY_D) or Input.is_key_pressed(KEY_RIGHT):
		pan.x += 1
	if Input.is_key_pressed(KEY_W) or Input.is_key_pressed(KEY_UP):
		pan.y += 1
	if Input.is_key_pressed(KEY_S) or Input.is_key_pressed(KEY_DOWN):
		pan.y -= 1
	if pan != Vector3.ZERO:
		_goal_target += pan * distance * 0.9 * delta
	_clamp_goal()
	var k: float = 1.0 - pow(0.001, delta)
	target = target.lerp(_goal_target, k)
	distance = lerp(distance, _goal_dist, k)
	_apply()


func _apply() -> void:
	# Slightly above and in front, looking a little down into the rooms.
	camera.position = target + Vector3(0, distance * 0.05, distance)
	camera.look_at(target, Vector3.UP)


func _clamp_goal() -> void:
	_goal_target.x = clamp(_goal_target.x, bounds.position.x - 4, bounds.end.x + 4)
	_goal_target.y = clamp(_goal_target.y, bounds.position.y - 2, bounds.end.y + 2)


func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventMouseButton:
		var mb := event as InputEventMouseButton
		if mb.button_index == MOUSE_BUTTON_WHEEL_UP and mb.pressed:
			_goal_dist = clamp(_goal_dist * 0.88, min_dist, max_dist)
		elif mb.button_index == MOUSE_BUTTON_WHEEL_DOWN and mb.pressed:
			_goal_dist = clamp(_goal_dist * 1.12, min_dist, max_dist)
		elif mb.button_index in [MOUSE_BUTTON_RIGHT, MOUSE_BUTTON_MIDDLE]:
			_dragging = mb.pressed
	elif event is InputEventMouseMotion and _dragging:
		var mm := event as InputEventMouseMotion
		var s := distance * 0.0016
		_goal_target += Vector3(-mm.relative.x * s, mm.relative.y * s, 0)
	elif event is InputEventKey and event.pressed:
		var key := (event as InputEventKey).keycode
		if key == KEY_EQUAL or key == KEY_KP_ADD:
			_goal_dist = clamp(_goal_dist * 0.85, min_dist, max_dist)
		elif key == KEY_MINUS or key == KEY_KP_SUBTRACT:
			_goal_dist = clamp(_goal_dist * 1.15, min_dist, max_dist)
