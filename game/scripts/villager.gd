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
var props: Node2D               # tools and little effects drawn on top of the sprite (acting out the activity)
var _act_t := 0.0

## What each everyday activity looks like: a tool and a motion.
const ACT_LOOK := {
	"chop_tree": "axe", "gather_wood": "axe", "mine": "pick",
	"build": "hammer", "fix_fence": "hammer", "tinker": "hammer", "work_at_building": "hammer",
	"water_trees": "can", "tend_garden": "can",
	"plant_tree": "dig", "plant_wild_tree": "dig", "plant_crops": "dig", "flowers": "dig", "wild_flowers": "dig",
	"harvest": "pick_up", "pick_berries": "pick_up", "forage": "pick_up", "feed_birds": "birds",
	"fish": "rod", "sit_by_pond": "sit", "sandcastle": "sit",
	"read": "book", "story_time": "book", "tidy_archive": "book", "money_ideas": "think",
	"cook": "steam", "coffee": "steam", "sweep_square": "broom", "check_machines": "think",
	"watch_clouds": "lie", "stretch": "jump", "festival": "jump", "play_tag": "jump", "hide_seek": "jump",
	"butterflies": "jump", "climb_tree": "jump", "gaze_tree": "think",
}


func setup(p: Dictionary, map_: Node2D) -> void:
	map = map_
	cid = str(p["id"])
	name = "Villager_" + cid
	sprite = Sprite2D.new()
	sprite.hframes = 4
	sprite.vframes = 4
	sprite.offset = Vector2(0, -12)
	add_child(sprite)
	props = Node2D.new()
	props.draw.connect(_draw_props)
	add_child(props)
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
	_stepped = not first and target.distance_to(_to) > 0.05     # the backend moved them since the last tick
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


var _stepped := false


func moving() -> bool:
	return _stepped and (Time.get_ticks_msec() / 1000.0 - _t0) < tick_interval + 0.1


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
			["chopping", "icon_chop"], ["mining", "icon_mine"], ["sweeping", "icon_sweep"], ["mending", "icon_fix"],
			["taking a walk", "icon_stroll"], ["coffee", "icon_cook"], ["library", "icon_book"], ["tinkering", "icon_fix"], ["machines", "icon_work"],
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
	_act_t += delta
	var look := "" if walking else str(ACT_LOOK.get(str(runtime.get("act", "")), ""))
	var kid_scale := 0.7 if str(profile.get("role", "")) == "child" else 1.0
	sprite.rotation = 0.0
	sprite.scale = Vector2.ONE * kid_scale
	match look:
		"jump":
			sprite.position.y = -roundf(absf(sin(_act_t * 5.0)) * 4.0)
		"dig", "pick_up", "birds":     # bending down to the ground, again and again
			var bend := (sin(_act_t * 3.0) + 1.0) * 0.5
			sprite.scale = Vector2(kid_scale, kid_scale * (1.0 - 0.12 * bend))
		"sit":
			sprite.scale = Vector2(kid_scale, kid_scale * 0.82)
		"lie":
			sprite.rotation = -PI / 2.0
			sprite.position = Vector2(-10, -2)
		"axe", "pick", "hammer":       # a little lean into each swing
			sprite.position.y = 1.0 if _swing(look) > 0.85 else 0.0
	if look != "lie":
		sprite.position.x = 0.0
	props.queue_redraw()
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


## 0..1 through a swing: a slow wind-up, then a fast strike (1 = the moment the tool hits).
func _swing(look: String) -> float:
	var period := 0.9 if look == "axe" else (1.1 if look == "pick" else 0.6)
	var ph := fmod(_act_t, period) / period
	return ph / 0.75 if ph < 0.75 else 1.0


func _draw_props() -> void:
	if not visible:
		return
	var look := "" if moving() else str(ACT_LOOK.get(str(runtime.get("act", "")), ""))
	if look == "":
		return
	var face := str(runtime.get("facing", "down"))
	var side := -1.0 if face == "left" else 1.0
	var hand := Vector2(5.0 * side, -9.0)
	var ink := Color("#2b2030")
	var wood := Color("#8a5a3a")
	var steel := Color("#b8c0cc")
	var t := _act_t
	match look:
		"axe", "pick", "hammer":
			var period := 0.9 if look == "axe" else (1.1 if look == "pick" else 0.6)
			var ph := fmod(t, period) / period
			# wind up slowly (tool raised behind the shoulder), then a fast strike down in front
			var ang := lerpf(0.3, -1.7, ph / 0.75) if ph < 0.75 else lerpf(-1.7, 1.5, (ph - 0.75) / 0.25)
			var dir := Vector2(sin(ang) * side, -cos(ang))        # 0 = straight up, + = forward
			var length := 10.0 if look != "hammer" else 7.0
			var tip := hand + dir * length
			props.draw_line(hand, tip, wood, 1.6)
			var perp := dir.orthogonal() * -side                 # points forward from the head
			if look == "axe":
				props.draw_colored_polygon(PackedVector2Array([tip - dir * 3.0, tip, tip + perp * 3.5 + dir * 0.5,
					tip + perp * 3.5 - dir * 3.5]), steel)
			elif look == "pick":
				props.draw_line(tip - perp * 4.0 - dir, tip + perp * 4.0 - dir, steel, 1.5)
			else:
				props.draw_line(tip - perp * 2.0, tip + perp * 3.0, Color("#7d7f8a"), 2.5)
			# chips (wood) or sparks (stone) right after each hit
			if ph >= 0.75 and ph < 0.95:
				var k := (ph - 0.75) / 0.2
				var col := Color("#d9b07a") if look != "pick" else Color("#ffe27a")
				for i in 4:
					var a := -PI / 2.0 + (i - 1.5) * 0.5
					props.draw_rect(Rect2(tip + Vector2(cos(a) * side, sin(a)) * (3.0 + k * 7.0) + Vector2(0, k * k * 6.0),
						Vector2(1.5, 1.5)), Color(col, 1.0 - k))
		"can":
			var tilt := 0.35 + sin(t * 2.0) * 0.1
			var c := hand + Vector2(2.0 * side, 1.0)
			props.draw_rect(Rect2(c + Vector2(-2.5, -2.5), Vector2(5, 4)), Color("#5a8ad8"))
			var spout := c + Vector2(4.5 * side, -1.0 + tilt * 3.0)
			props.draw_line(c + Vector2(2.0 * side, -1), spout, Color("#5a8ad8"), 1.2)
			for i in 3:
				var k := fmod(t * 1.6 + i / 3.0, 1.0)
				props.draw_rect(Rect2(spout + Vector2(side * k * 2.0, k * 9.0), Vector2(1, 1.5)), Color(0.6, 0.8, 1.0, 1.0 - k))
		"dig":
			var k := fmod(t * 0.5, 1.0)
			if k < 0.5:
				for i in 3:
					var a := k * 2.0
					props.draw_rect(Rect2(Vector2(side * (3.0 + i * 2.0), -2.0 - a * 4.0 + a * a * 6.0), Vector2(1, 1)),
						Color("#8a6a40", 1.0 - a))
		"pick_up":
			# a little basket that fills over time
			var b := Vector2(-7.0 * side, -4.0)
			props.draw_rect(Rect2(b + Vector2(-3, -2), Vector2(6, 4)), Color("#c49a5a"))
			props.draw_rect(Rect2(b + Vector2(-3, -2), Vector2(6, 1)), Color("#8a6a3a"))
			for i in int(fmod(t * 0.4, 1.0) * 4.0):
				props.draw_rect(Rect2(b + Vector2(-2 + i * 1.5, -3), Vector2(1.2, 1.2)), Color("#e0463a"))
		"birds":
			for i in 3:
				var hop := absf(sin(t * 6.0 + i * 1.7)) * 2.0
				var bp := Vector2(side * (6.0 + i * 4.0), -hop - 1.0)
				props.draw_rect(Rect2(bp, Vector2(2.5, 2)), Color("#6b5a4a"))
				props.draw_rect(Rect2(bp + Vector2(2.5 if side > 0 else -1.0, 0.5), Vector2(1, 1)), Color("#e8a040"))
			if fmod(t, 1.4) < 0.5:
				props.draw_rect(Rect2(Vector2(side * 4.0, -6.0 + fmod(t, 1.4) * 10.0), Vector2(1, 1)), Color("#e8d8a8"))
		"rod":
			var tip := Vector2(14.0 * side, -18.0)
			props.draw_line(hand, tip, wood, 1.2)
			var bob := Vector2(20.0 * side, 2.0 + sin(t * 2.5) * 1.0)
			props.draw_line(tip, bob, Color(1, 1, 1, 0.55), 1.0)
			props.draw_circle(bob, 1.5, Color("#e0463a"))
			if fmod(t, 3.0) < 0.6:          # ripples
				props.draw_arc(bob + Vector2(0, 1), 2.0 + fmod(t, 3.0) * 6.0, 0, TAU, 16, Color(1, 1, 1, 0.5 - fmod(t, 3.0) * 0.8), 1.0)
		"book":
			var b := Vector2(0, -8)
			props.draw_rect(Rect2(b + Vector2(-4, -2), Vector2(8, 5)), ink)
			props.draw_rect(Rect2(b + Vector2(-3.5, -1.5), Vector2(3.3, 4)), Color("#f4f0e8"))
			props.draw_rect(Rect2(b + Vector2(0.2, -1.5), Vector2(3.3, 4)), Color("#f4f0e8"))
			if fmod(t, 4.0) < 0.3:          # turning a page
				props.draw_line(b + Vector2(0, -1.5), b + Vector2(2.5 - fmod(t, 4.0) * 16.0, -2.5), Color("#ffffff"), 1.0)
		"steam":
			for i in 3:
				var k := fmod(t * 0.7 + i / 3.0, 1.0)
				props.draw_circle(Vector2(6.0 * side + sin(k * 6.0 + i) * 1.5, -10.0 - k * 12.0), 1.0 + k * 1.5,
					Color(1, 1, 1, 0.45 * (1.0 - k)))
		"broom":
			var sw := sin(t * 4.0)
			var top := Vector2(3.0 * side, -12.0)
			var bottom := Vector2(3.0 * side + sw * 5.0, 0.0)
			props.draw_line(top, bottom, wood, 1.2)
			props.draw_line(bottom + Vector2(-3, 0), bottom + Vector2(3, 0), Color("#e0b84a"), 2.0)
			if absf(sw) > 0.8:
				props.draw_circle(bottom + Vector2(sw * 4.0, -1.0), 1.5, Color(0.85, 0.75, 0.55, 0.5))
		"think":
			var k := fmod(t * 0.5, 1.0)
			for i in 3:
				props.draw_circle(Vector2(6.0 + i * 2.5, -26.0 - i * 3.0), 0.8 + i * 0.5, Color(1, 1, 1, 0.7 * (1.0 - absf(k - 0.5))))
		"lie":
			if fmod(t, 6.0) < 3.0:        # pointing at a cloud shape
				props.draw_line(Vector2(-4, -6), Vector2(-2, -14), Color("#f2c9a0"), 1.2)
