extends Node2D
## One resident: an animated 16x24 sprite (drawn by the backend from their appearance),
## walking in four directions, with a name tag, a little activity icon and a speech bubble.
## Position comes from the backend every tick; this node only smooths and animates it.

const STATE_TEXT := {
	"idle": "Idle", "walking": "Walking", "socializing": "Talking", "working": "Working",
	"researching": "Researching", "waiting_for_assignment": "Waiting for a task",
	"waiting_for_model": "Waiting for the AI", "blocked": "Blocked", "taking_break": "On a break",
	"reporting": "Reporting", "awaiting_approval": "Awaiting approval",
}
const DIR_ROW := {"down": 0, "left": 1, "right": 2, "up": 3}

var cid := ""
var profile: Dictionary = {}
var runtime: Dictionary = {}
var map: Node2D
var selected := false
var tick_interval := 0.5
var bubble_since := 0.0

var sprite: Sprite2D
var name_label: Label
var bubble: PanelContainer
var bubble_label: Label
var _from := Vector2.ZERO
var _to := Vector2.ZERO
var _t0 := 0.0
var _anim := 0.0
var _last_bubble = null
var _sheet_key := ""


func setup(p: Dictionary, map_: Node2D) -> void:
	map = map_
	cid = str(p["id"])
	name = "Villager_" + cid
	sprite = Sprite2D.new()
	sprite.hframes = 4
	sprite.vframes = 4
	sprite.offset = Vector2(0, -12)
	add_child(sprite)
	name_label = Label.new()
	name_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	name_label.add_theme_font_size_override("font_size", 7)
	name_label.add_theme_constant_override("outline_size", 3)
	name_label.add_theme_color_override("font_outline_color", Color(0, 0, 0, 0.9))
	name_label.size = Vector2(100, 10)
	name_label.position = Vector2(-50, -36)
	name_label.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(name_label)
	bubble = PanelContainer.new()
	var sb := StyleBoxFlat.new()
	sb.bg_color = Color("#fff8e0")
	sb.border_color = Color("#2b2030")
	sb.set_border_width_all(1)
	sb.set_corner_radius_all(3)
	sb.content_margin_left = 3
	sb.content_margin_right = 3
	sb.content_margin_top = 1
	sb.content_margin_bottom = 1
	bubble.add_theme_stylebox_override("panel", sb)
	bubble.z_index = 60
	bubble.mouse_filter = Control.MOUSE_FILTER_IGNORE
	bubble.visible = false
	bubble_label = Label.new()
	bubble_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	bubble_label.custom_minimum_size = Vector2(120, 0)
	bubble_label.add_theme_font_size_override("font_size", 6)
	bubble_label.add_theme_color_override("font_color", Color("#1a1612"))
	bubble.add_child(bubble_label)
	add_child(bubble)
	update_profile(p)


var _badge := ""
var _base_name := ""
var _base_color := Color.WHITE


var npc := false


## NPCs (no AI brain right now) have a faded name.
func set_npc(on: bool) -> void:
	npc = on
	name_label.modulate = Color(1, 1, 1, 0.45) if on else Color.WHITE
	name_label.tooltip_text = "NPC: lives in the village without using the AI (can earn a brain back)" if on else ""


## The GOD's judgement shows on the name: ✦ blessed (gold), … doing penance (grey), ◉ ate the forbidden fruit (violet)
func set_badge(b: String) -> void:
	_badge = b
	if _base_name == "":
		return
	match b:
		"blessed":
			name_label.text = "✦ " + _base_name
			name_label.add_theme_color_override("font_color", Color("#ffe27a"))
		"penance":
			name_label.text = _base_name + " …"
			name_label.add_theme_color_override("font_color", Color("#9a9a9a"))
		"forbidden":
			name_label.text = "◉ " + _base_name
			name_label.add_theme_color_override("font_color", Color("#c9a0ff"))
		_:
			name_label.text = _base_name
			name_label.add_theme_color_override("font_color", _base_color)


func update_profile(p: Dictionary) -> void:
	profile = p
	var role := str(p.get("role", ""))
	var boss: bool = p.get("is_overseer", false) or role == "supervisor"
	var first := str(p["name"]).get_slice(" ", 0)
	if p.get("is_overseer", false):
		name_label.text = "Overseer"
	elif role == "supervisor":
		name_label.text = str(p["name"]).get_slice(" ", 1)
	else:
		name_label.text = first
	name_label.add_theme_color_override("font_color", Color("#ffd35a") if boss else Color("#ffffff"))
	# children are small (and their name sits lower)
	var kid := role == "child"
	sprite.scale = Vector2.ONE * (0.7 if kid else 1.0)
	name_label.position = Vector2(-50, -28 if kid else -36)
	_base_name = name_label.text
	_base_color = Color("#ffd35a") if boss else Color("#ffffff")
	set_badge(_badge)
	var key := JSON.stringify(p.get("appearance", {}))
	if key != _sheet_key:
		_sheet_key = key
		reload_sprite()


func reload_sprite() -> void:
	VaultAPI.fetch_texture("/api/art/character/%s.png?v=%d" % [cid, Time.get_ticks_msec()], func(tex):
		if tex:
			sprite.texture = tex)


func set_runtime(rt: Dictionary, now: float, first: bool = false) -> void:
	runtime = rt
	# inside a building (asleep at home, working at a desk): hidden from the street; see the building's view
	visible = rt.get("inside") == null
	var target: Vector2 = map.pos(float(rt["x"]), float(rt["y"]))
	_from = target if first else position
	if first:
		position = target
	_to = target
	_t0 = now
	var b = rt.get("bubble")
	if b != null:
		var line := str(b)
		if line != str(_last_bubble):
			bubble_since = now
		bubble_label.text = "Hi!" if line == "wave" else (line if line.length() <= 150 else line.left(147) + "…")
		var short := bubble_label.text.length() < 24
		bubble_label.autowrap_mode = TextServer.AUTOWRAP_OFF if short else TextServer.AUTOWRAP_WORD_SMART
		bubble_label.custom_minimum_size = Vector2(0 if short else 120, 0)
	bubble.visible = b != null
	_last_bubble = b


func moving() -> bool:
	return _from.distance_to(_to) > 0.05 and (Time.get_ticks_msec() / 1000.0 - _t0) < tick_interval + 0.1


func activity_icon() -> String:
	var st := str(runtime.get("state", ""))
	var act := str(runtime.get("activity", "")).to_lower()
	if st == "walking":
		return ""
	if st == "waiting_for_model":
		return "icon_wait"
	for pair in [["forbidden tree", "icon_wait"], ["exploring", "icon_explore"], ["building the", "icon_build"], ["festival", "icon_party"],
			["playing", "icon_play"], ["chasing", "icon_play"], ["sandcastle", "icon_play"], ["climbing", "icon_play"],
			["stories", "icon_book"]]:
		if act.contains(pair[0]):
			return pair[1]
	if st == "socializing":
		return "icon_talk"
	if st in ["working", "researching", "reporting"]:
		return "icon_work"
	for pair in [["water", "icon_water"], ["planting a fruit", "icon_seed"], ["planting veg", "icon_seed"],
			["planting a tree", "icon_seed"], ["berries", "icon_harvest"], ["firewood", "icon_harvest"],
			["coffee", "icon_cook"], ["library", "icon_book"], ["tinkering", "icon_work"], ["machines", "icon_work"],
			["harvest", "icon_harvest"], ["cook", "icon_cook"], ["fish", "icon_fish"], ["flowers", "icon_flower"],
			["reading", "icon_book"], ["money", "icon_money"], ["resting", "icon_sleep"], ["off duty", "icon_sleep"]]:
		if act.contains(pair[0]):
			return pair[1]
	return ""


func _process(delta: float) -> void:
	var now := Time.get_ticks_msec() / 1000.0
	var a: float = clamp((now - _t0) / tick_interval, 0.0, 1.0)
	position = _from.lerp(_to, a).round()
	var walking := moving()
	var row: int = DIR_ROW.get(str(runtime.get("facing", "down")), 0)
	if walking:
		_anim += delta * 8.0
		sprite.frame = row * 4 + int(_anim) % 4
	else:
		_anim = 0.0
		sprite.frame = row * 4
	# a gentle bob while talking
	sprite.position.y = -1.0 if (str(runtime.get("state", "")) == "socializing" and bubble.visible and int(now * 4) % 2 == 0) else 0.0
	if bubble.visible:
		bubble.size = Vector2.ZERO
		bubble.position = Vector2(-round(bubble.size.x / 2.0), -40.0 - bubble.size.y)
	queue_redraw()


func _draw() -> void:
	draw_set_transform(Vector2(0, 0), 0, Vector2(1, 0.4))
	draw_circle(Vector2.ZERO, 6.0, Color(0, 0, 0, 0.3))
	if selected:
		draw_arc(Vector2.ZERO, 9.0, 0, TAU, 24, Color("#ffd35a"), 1.5)
	draw_set_transform(Vector2.ZERO, 0, Vector2.ONE)
	var icon := activity_icon()
	if icon != "" and not bubble.visible and map.obj_tex and map.obj_meta.has("frames") and map.obj_meta["frames"].has(icon):
		var f: Array = map.obj_meta["frames"][icon]
		# the icon cell is 32x32 with the bubble in its middle (8..23): show it above the head at half size
		var src := Rect2(f[0] + 8, f[1] + 8, 16, 16)
		draw_texture_rect_region(map.obj_tex, Rect2(Vector2(-6, -52), Vector2(12, 12)), src)
	if bubble.visible:
		var tip := Vector2(0, -28)
		draw_colored_polygon(PackedVector2Array([tip + Vector2(-3, -12), tip + Vector2(3, -12), tip + Vector2(0, -8)]), Color("#2b2030"))
