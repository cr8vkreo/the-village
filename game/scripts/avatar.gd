extends Node2D
## The GOD's own avatar: a robed figure with a golden halo. Walk with WASD / arrow keys; walk up to a
## villager and press E (or click Talk) to speak with them in person.

const SPEED := 72.0
var walk: Array = []          # rows of "0"/"1" from the backend: where you can walk
var T := 16.0
var _t := 0.0
var _facing := 1.0
var _moving := false
var near_id := ""
var near_name := ""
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
	prompt.text = ("E: talk to %s" % name_) if cid != "" else ""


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
