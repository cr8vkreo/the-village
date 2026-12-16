extends Node3D
## One Vault resident in 3D: model, walk/idle animation, name tag, state line, greeting bubble.
## Position comes from the backend every tick; this node only smooths it between ticks.

const Geo = preload("res://scripts/geo.gd")
const LAYER_CHARS := 2

const STATE_TEXT := {
	"idle": "Idle", "walking": "Walking", "socializing": "Talking", "working": "Working",
	"researching": "Researching", "waiting_for_assignment": "Waiting for assignment",
	"waiting_for_model": "Waiting for AI", "blocked": "Blocked", "taking_break": "On break",
	"reporting": "Reporting", "awaiting_approval": "Awaiting approval",
}

var cid := ""
var profile: Dictionary = {}
var runtime: Dictionary = {}
var model: Node3D
var body: Node3D
var anim: AnimationPlayer
var name_label: Label3D
var state_label: Label3D
var bubble: Label3D
var ring: MeshInstance3D
var tick_interval := 0.5
var selected := false

var _from := Vector3.ZERO
var _to := Vector3.ZERO
var _t0 := 0.0
var _yaw := 0.0
var _current_anim := ""
var _emote_until := 0.0
var _last_bubble = null
var bubble_since := 0.0     # when the current line was first shown (newest speaker wins in a room)


func setup(p: Dictionary, model_id: String) -> void:
	profile = p
	cid = str(p["id"])
	name = "Resident_" + cid
	model = Geo.load_model(model_id)
	if model == null:
		model = Node3D.new()
		var mi := MeshInstance3D.new()
		var cap := CapsuleMesh.new()
		cap.radius = 0.25
		cap.height = Geo.CHAR_HEIGHT
		mi.mesh = cap
		mi.position.y = Geo.CHAR_HEIGHT / 2
		model.add_child(mi)
	body = Node3D.new()
	add_child(body)
	body.add_child(model)
	Geo.place(model, Vector3.ZERO, Geo.CHAR_HEIGHT)
	var players := model.find_children("*", "AnimationPlayer", true, false)
	if players.size() > 0:
		anim = players[0]
		for a in ["idle", "walk", "sit"]:
			if anim.has_animation(a):
				anim.get_animation(a).loop_mode = Animation.LOOP_LINEAR
	_play("idle")

	var suit := Color(str(p.get("appearance", {}).get("suit", "#3c6e8f")))
	ring = MeshInstance3D.new()
	var tm := TorusMesh.new()
	tm.inner_radius = 0.32
	tm.outer_radius = 0.4
	tm.rings = 24
	ring.mesh = tm
	ring.scale = Vector3(1, 0.3, 1)
	ring.position.y = 0.02
	var rm := StandardMaterial3D.new()
	rm.albedo_color = suit
	rm.emission_enabled = true
	rm.emission = suit
	rm.emission_energy_multiplier = 0.6
	ring.material_override = rm
	add_child(ring)

	name_label = _label(str(p["name"]).get_slice(" ", 0) if not p.get("is_overseer", false) else "OVERSEER",
		34, Geo.CHAR_HEIGHT + 0.52, Color("#ffd35a") if p.get("is_overseer", false) else Color("#f4ecd6"))
	state_label = _label("", 24, Geo.CHAR_HEIGHT + 0.22, Color("#b9d7e6"))
	bubble = _label("Hi!", 28, Geo.CHAR_HEIGHT + 0.85, Color("#1a1a1a"))
	bubble.outline_modulate = Color("#fff6d0")
	bubble.outline_size = 26
	bubble.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	bubble.width = 520
	bubble.vertical_alignment = VERTICAL_ALIGNMENT_BOTTOM
	bubble.visible = false

	var area := Area3D.new()
	area.collision_layer = LAYER_CHARS
	area.collision_mask = 0
	area.set_meta("character_id", cid)
	var shape := CollisionShape3D.new()
	var cs := CapsuleShape3D.new()
	cs.radius = 0.38
	cs.height = Geo.CHAR_HEIGHT
	shape.shape = cs
	shape.position.y = Geo.CHAR_HEIGHT / 2
	area.add_child(shape)
	add_child(area)


func _label(text: String, size: int, y: float, color: Color) -> Label3D:
	var l := Label3D.new()
	l.text = text
	l.font_size = size
	l.pixel_size = 0.0065
	l.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	l.modulate = color
	l.outline_size = 9
	l.outline_modulate = Color(0, 0, 0, 0.85)
	l.position.y = y
	l.no_depth_test = false
	add_child(l)
	return l


func update_profile(p: Dictionary) -> void:
	profile = p
	var suit := Color(str(p.get("appearance", {}).get("suit", "#3c6e8f")))
	(ring.material_override as StandardMaterial3D).albedo_color = suit
	(ring.material_override as StandardMaterial3D).emission = suit
	if not p.get("is_overseer", false):
		name_label.text = str(p["name"]).get_slice(" ", 0)


func set_runtime(rt: Dictionary, now: float, first: bool = false) -> void:
	runtime = rt
	var target := Geo.pos(float(rt["floor"]), float(rt["x"]))
	if first:
		position = target
		_from = target
	else:
		_from = position
	_to = target
	_t0 = now
	state_label.text = STATE_TEXT.get(str(rt.get("state", "")), str(rt.get("state", "")))
	var b = rt.get("bubble")
	bubble.visible = b != null
	if b != null:
		var line := str(b)
		if line != str(_last_bubble):
			bubble_since = now
		bubble.text = "Hi!" if line == "wave" else (line if line.length() <= 90 else line.left(87) + "…")
		bubble.sorting_offset = 10.0
	if b != null and _last_bubble == null:
		_emote_until = now + 1.6
	_last_bubble = b


func _process(_delta: float) -> void:
	var now := Time.get_ticks_msec() / 1000.0
	var a: float = clamp((now - _t0) / tick_interval, 0.0, 1.0)
	position = _from.lerp(_to, a)
	var moving := _from.distance_to(_to) > 0.002 and a < 1.0
	var dx := _to.x - _from.x
	var want := 0.0
	if moving and abs(dx) > 0.001:
		want = PI / 2 if dx > 0 else -PI / 2
	elif moving:
		want = PI  # riding the elevator: face the back like waiting at the doors
	_yaw = lerp_angle(_yaw, want, 0.18)
	body.rotation.y = _yaw
	if moving:
		_play("walk", 1.25)
	elif now < _emote_until and anim and anim.has_animation("emote-yes"):
		_play("emote-yes")
	else:
		_play("idle")
	ring.visible = true
	var s := 1.25 if selected else 1.0
	ring.scale = Vector3(s, 0.3, s)
	(ring.material_override as StandardMaterial3D).emission_energy_multiplier = 2.5 if selected else 0.6
	name_label.font_size = 40 if selected else 34


func _play(name_: String, speed: float = 1.0) -> void:
	if anim == null or not anim.has_animation(name_):
		return
	if _current_anim != name_:
		anim.play(name_, 0.2)
		_current_anim = name_
	anim.speed_scale = speed
