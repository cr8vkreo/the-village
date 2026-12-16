extends Node2D
## A creature found in the Library: a small round being that follows the villager who found it, hopping
## along a little behind them. Colour and markings come from its element; rare ones sparkle.

var data: Dictionary = {}
var follow: Node2D = null
var _t := 0.0
var _offset := Vector2(-12, 4)


func setup(d: Dictionary) -> void:
	data = d
	_t = randf() * 10.0
	_offset = Vector2(randf_range(-14, 14), randf_range(2, 8))
	z_index = 2


func _process(delta: float) -> void:
	_t += delta
	if follow and is_instance_valid(follow):
		var target: Vector2 = follow.position + _offset
		position = position.lerp(target, min(1.0, delta * 2.5))
	queue_redraw()


func _draw() -> void:
	var body := Color("#" + str(data.get("color", "e8605a")))
	var belly := Color("#" + str(data.get("belly", "ffd0c8")))
	var moving := follow != null and is_instance_valid(follow) and position.distance_to(follow.position + _offset) > 2.0
	var hop: float = -abs(sin(_t * 10.0)) * 3.0 if moving else sin(_t * 2.0) * 0.6
	draw_circle(Vector2(0, 1), 4.5, Color(0, 0, 0, 0.22))
	draw_circle(Vector2(0, -4 + hop), 5.2, Color("#2b2030"))
	draw_circle(Vector2(0, -4 + hop), 4.6, body)
	draw_circle(Vector2(0, -2.6 + hop), 2.6, belly)
	for ex in [-1.7, 1.7]:
		draw_circle(Vector2(ex, -5.4 + hop), 0.9, Color("#2b2030"))
		draw_circle(Vector2(ex + 0.3, -5.7 + hop), 0.3, Color.WHITE)
	match str(data.get("element", "")):        # a little mark on top
		"lore":
			draw_rect(Rect2(-1.5, -10.5 + hop, 3, 2), belly)
		"gold":
			draw_circle(Vector2(0, -9.8 + hop), 1.2, Color("#fff0b0"))
		"craft":
			draw_line(Vector2(-2, -9 + hop), Vector2(2, -11 + hop), Color("#7d7f8a"), 1.0)
		"spirit":
			draw_arc(Vector2(0, -9.5 + hop), 1.6, PI, TAU, 6, belly, 1.0)
		"insight":
			draw_circle(Vector2(0, -9.8 + hop), 1.1, Color("#ffffff"))
		_:
			draw_line(Vector2(0, -9 + hop), Vector2(1, -11.5 + hop), Color("#ffd24a"), 1.0)
	var rarity := str(data.get("rarity", "common"))
	if rarity != "common":
		var n := 2 if rarity == "rare" else 4
		for i in n:
			var a := _t * 2.0 + i * TAU / n
			draw_circle(Vector2(cos(a) * 7.0, -4 + sin(a) * 4.0 + hop), 0.7, Color(1, 0.95, 0.6, 0.9))
