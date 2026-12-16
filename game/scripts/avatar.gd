extends Node2D
## The GOD's own avatar: a robed figure with a golden halo. Walk with WASD / arrow keys; walk up to a
## villager and press E (or click Talk) to speak with them in person. Next to a tree, press F to swing
## an axe: three good hits and it comes down (the village gets the wood).

signal chop(tile: Vector2i)

const HITS_TO_FELL := 3

const SPEED := 72.0
var walk: Array = []          # rows of "0"/"1" from the backend: where you can walk
var T := 16.0
var _t := 0.0
var _facing := 1.0
var _moving := false
var near_id := ""
var near_name := ""
var near_tree := Vector2i(-1, -1)
var map: Node2D
var _hits := 0
var _hit_tree := Vector2i(-1, -1)
var _swing_t := -1.0          # seconds since the last swing started (-1 = not swinging)
var prompt: Label


func _ready() -> void:
	z_index = 5
	prompt = Label.new()
	prompt.position = Vector2(-80, -52)
	prompt.size = Vector2(160, 20)
	prompt.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	prompt.add_theme_font_size_override("font_size", 9)
	prompt.add_theme_color_override("font_color", Color("#ffe27a"))
	prompt.add_theme_color_override("font_outline_color", Color(0, 0, 0, 0.9))
	prompt.add_theme_constant_override("outline_size", 3)
	add_child(prompt)


func can_walk(p: Vector2) -> bool:
	var x := int(p.x / T)
	var y := int(p.y / T)
	if y < 0 or y >= walk.size():
		return false
	var row: String = walk[y]
	return x >= 0 and x < row.length() and row[x] == "1"


func step(delta: float, typing: bool) -> void:
	_t += delta
	var v := Vector2.ZERO
	if not typing:
		v = Vector2(Input.get_axis("ui_left", "ui_right"), Input.get_axis("ui_up", "ui_down"))
		for k in [[KEY_A, Vector2.LEFT], [KEY_D, Vector2.RIGHT], [KEY_W, Vector2.UP], [KEY_S, Vector2.DOWN]]:
			if Input.is_key_pressed(k[0]):
				v += k[1]
	_moving = v.length() > 0.01
	if _swing_t >= 0.0:
		_swing_t += delta
		if _swing_t > 0.35:
			_swing_t = -1.0
	_find_tree()
	if _moving:
		v = v.normalized() * SPEED * delta
		if v.x != 0:
			_facing = sign(v.x)
		# slide along walls: try both axes, then each alone
		for d in [v, Vector2(v.x, 0), Vector2(0, v.y)]:
			if can_walk(position + d + Vector2(0, 2)):
				position += d
				break
	queue_redraw()


func set_near(cid: String, name_: String) -> void:
	near_id = cid
	near_name = name_
	_update_prompt()


func _update_prompt() -> void:
	var lines: Array = []
	if near_id != "":
		lines.append("E: talk to %s" % near_name)
	if near_tree.x >= 0:
		lines.append("F: chop tree" + ("  (%d/%d)" % [_hits, HITS_TO_FELL] if _hits > 0 and _hit_tree == near_tree else ""))
	prompt.text = "\n".join(lines)
	prompt.position.y = -52 - (10 if lines.size() > 1 else 0)


## The closest tree within reach, in front of the GOD.
func _find_tree() -> void:
	var best := Vector2i(-1, -1)
	var best_d := 22.0
	if map:
		for t in map.choppable_trees():
			var c := Vector2((t.x + 0.5) * T, (t.y + 0.7) * T)
			var d := c.distance_to(position + Vector2(_facing * 4.0, -4.0))
			if d < best_d:
				best_d = d
				best = t
	if best != near_tree:
		near_tree = best
		_update_prompt()


## F pressed: one swing of the axe. Returns true if it hit a tree.
func swing() -> bool:
	if _swing_t >= 0.0 or near_tree.x < 0:
		return false
	_swing_t = 0.0
	if near_tree.x * T + T / 2.0 > position.x + 1.0:
		_facing = 1.0
	elif near_tree.x * T + T / 2.0 < position.x - 1.0:
		_facing = -1.0
	if _hit_tree != near_tree:
		_hit_tree = near_tree
		_hits = 0
	_hits += 1
	var trunk := Vector2((near_tree.x + 0.5) * T, (near_tree.y + 0.9) * T)
	map.add_fx("chips", trunk)
	map.add_fx("leaves", trunk + Vector2(0, -14))
	if _hits >= HITS_TO_FELL:
		_hits = 0
		chop.emit(near_tree)
	_update_prompt()
	return true


func _draw() -> void:
	var bob := sin(_t * 9.0) * 1.0 if _moving else sin(_t * 2.0) * 0.5
	# soft glow
	for r in [16.0, 11.0]:
		draw_circle(Vector2(0, -10), r, Color(1, 0.9, 0.5, 0.07))
	draw_circle(Vector2(0, 1), 6, Color(0, 0, 0, 0.25))                     # shadow
	# robe
	var robe := PackedVector2Array([Vector2(-6, 0 + bob), Vector2(6, 0 + bob), Vector2(4, -14 + bob), Vector2(-4, -14 + bob)])
	draw_colored_polygon(robe, Color("#f4f1ea"))
	draw_polyline(robe + PackedVector2Array([robe[0]]), Color("#2b2030"), 1.0)
	draw_line(Vector2(0, -13 + bob), Vector2(0, -1 + bob), Color("#e8c24a"), 1.0)  # gold trim
	# head
	draw_circle(Vector2(0, -18 + bob), 4.2, Color("#2b2030"))
	draw_circle(Vector2(0, -18 + bob), 3.5, Color("#f2c9a0"))
	draw_rect(Rect2(-3.5 + _facing, -22 + bob, 7, 2), Color("#d9d4c8"))      # white hair
	# halo
	draw_arc(Vector2(0, -24 + bob), 5.0, 0, TAU, 24, Color("#ffe27a"), 1.5)
	# an axe in hand when next to a tree; a swing when F is pressed
	if near_tree.x >= 0 or _swing_t >= 0.0:
		var hand := Vector2(5.0 * _facing, -9.0 + bob)
		var ang := 0.2
		if _swing_t >= 0.0:
			var k := _swing_t / 0.35
			ang = lerpf(-1.6, 1.4, k * 2.0) if k < 0.5 else lerpf(1.4, 0.2, (k - 0.5) * 2.0)
		var dir := Vector2(sin(ang) * _facing, -cos(ang))
		var tip := hand + dir * 10.0
		draw_line(hand, tip, Color("#8a5a3a"), 1.6)
		var perp := dir.orthogonal() * -_facing
		draw_colored_polygon(PackedVector2Array([tip - dir * 3.0, tip, tip + perp * 3.5 + dir * 0.5,
			tip + perp * 3.5 - dir * 3.5]), Color("#c8d0da"))
