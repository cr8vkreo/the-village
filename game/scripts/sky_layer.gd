extends Node2D
## Time of day and weather over the village: darkness at night with glowing windows and lamps, a warm tint
## at sunrise and sunset, clouds, rain, snow and fog. Pure drawing: costs nothing on the backend.

var bounds := Rect2(0, 0, 1600, 1120)
var minute := 720.0          # minute of the day (0-1439)
var weather := "clear"
var lights: Array = []       # world positions of windows / lamps that glow at night
var cam: Camera2D
var _drops: Array = []
var _t := 0.0
var _shade: Node2D           # darkness / tint (multiply)
var _glow: Node2D            # lit windows (add)


func _ready() -> void:
	z_index = 40
	_shade = Node2D.new()
	var m := CanvasItemMaterial.new()
	m.blend_mode = CanvasItemMaterial.BLEND_MODE_MUL
	_shade.material = m
	_shade.draw.connect(_draw_shade)
	add_child(_shade)
	_glow = Node2D.new()
	var g := CanvasItemMaterial.new()
	g.blend_mode = CanvasItemMaterial.BLEND_MODE_ADD
	_glow.material = g
	_glow.draw.connect(_draw_glow)
	add_child(_glow)
	for i in 260:
		_drops.append(Vector3(randf(), randf(), randf()))


func set_sky(sky: Dictionary, clock: Dictionary) -> void:
	weather = str(sky.get("kind", "clear"))
	minute = float(clock.get("minute_of_day", minute))


func set_lights(layout: Dictionary, T: float) -> void:
	lights.clear()
	for b in layout.get("buildings", []):
		# two windows on the front of each building
		var y := (float(b["y"]) + float(b["h"]) - 1.2) * T
		lights.append(Vector2((float(b["x"]) + float(b["w"]) * 0.3) * T, y))
		lights.append(Vector2((float(b["x"]) + float(b["w"]) * 0.7) * T, y))
	for r in layout.get("rooms", []):
		if str(r.get("kind", "")) in ["square", "comms", "plaza"] or str(r.get("id")) == "comms":
			lights.append(Vector2(float(r["x"]) * T + 2, (float(r["y"]) + float(r["h"]) - 2) * T))
			lights.append(Vector2((float(r["x"]) + float(r["w"])) * T - 3, (float(r["y"]) + float(r["h"]) - 2) * T))
	# street lamps (the same spots the map picture draws them at)
	if str(layout.get("theme", "village")) == "village":
		for xy in [[13, 25], [34, 13], [12, 13], [40, 13], [20, 21]]:
			lights.append(Vector2(xy[0] * T + 8, xy[1] * T - 8))
	for r in layout.get("rooms", []):
		if str(r.get("id")) in ["research", "inspection"]:
			lights.append(Vector2((float(r["x"]) + float(r["w"])) * T - 4, float(r["y"]) * T + 2))
	var ft = layout.get("forbidden_tree", null)
	if ft is Dictionary:
		lights.append(Vector2((float(ft["x"]) + 0.5) * T, (float(ft["y"]) + 0.1) * T))


## 0 = night, 1 = day (dawn 5:30-7:30, dusk 18:00-20:30), same as the backend
func daylight() -> float:
	var h := minute / 60.0
	if h < 5.5 or h >= 20.5:
		return 0.0
	if h < 7.5:
		return (h - 5.5) / 2.0
	if h < 18.0:
		return 1.0
	return max(0.0, 1.0 - (h - 18.0) / 2.5)


func tint() -> Color:
	var d := daylight()
	var night := Color(0.30, 0.33, 0.47)
	var golden := Color(1.0, 0.82, 0.62)
	var h := minute / 60.0
	var c := night.lerp(Color.WHITE, d)
	if d > 0.0 and d < 1.0:                     # sunrise / sunset glow
		c = c.lerp(golden * c, 0.5 * (1.0 - abs(d - 0.5) * 2.0) + 0.2)
	elif h >= 16.5 and h < 18.0:               # late afternoon warmth
		c = c.lerp(golden, (h - 16.5) / 1.5 * 0.25)
	match weather:
		"cloudy", "fog":
			c *= Color(0.9, 0.92, 0.95)
		"rain":
			c *= Color(0.78, 0.82, 0.9)
		"storm":
			c *= Color(0.6, 0.64, 0.75)
		"snow":
			c *= Color(0.95, 0.97, 1.05)
	c.a = 1.0
	return c


func _process(delta: float) -> void:
	_t += delta
	_shade.queue_redraw()
	_glow.queue_redraw()
	queue_redraw()


func _view() -> Rect2:
	if cam == null:
		return bounds
	var size := get_viewport_rect().size / cam.zoom
	return Rect2(cam.get_screen_center_position() - size / 2.0, size)


func _draw_shade() -> void:
	var v := _view().grow(64)
	_shade.draw_rect(v, tint())
	if weather == "storm" and fmod(_t, 7.3) < 0.12:  # lightning
		_shade.draw_rect(v, Color(1.6, 1.6, 1.7))


func _draw_glow() -> void:
	var dark := 1.0 - daylight()
	if dark <= 0.05:
		return
	for p in lights:
		var flicker := 0.9 + 0.1 * sin(_t * 3.0 + p.x)
		for r in [22.0, 12.0, 5.0]:
			_glow.draw_circle(p, r, Color(1.0, 0.7, 0.3, 0.10 * dark * flicker))


func _draw() -> void:
	var v := _view()
	match weather:
		"rain", "storm":
			var n := 140 if weather == "rain" else 240
			var col := Color(0.75, 0.82, 1.0, 0.45)
			for i in n:
				var d: Vector3 = _drops[i]
				var x := v.position.x + fmod(d.x * v.size.x + _t * 60.0, v.size.x)
				var y := v.position.y + fmod(d.y * v.size.y + _t * (380.0 + d.z * 160.0), v.size.y)
				draw_line(Vector2(x, y), Vector2(x - 2.5, y + 9.0), col, 1.0)
		"snow":
			for i in 200:
				var d: Vector3 = _drops[i]
				var x := v.position.x + fmod(d.x * v.size.x + sin(_t + d.z * 6.0) * 12.0, v.size.x)
				var y := v.position.y + fmod(d.y * v.size.y + _t * (25.0 + d.z * 25.0), v.size.y)
				draw_circle(Vector2(x, y), 1.0 + d.z, Color(1, 1, 1, 0.85))
		"fog":
			for i in 18:
				var d: Vector3 = _drops[i]
				var c := v.position + Vector2(fmod(d.x * v.size.x + _t * 6.0, v.size.x), d.y * v.size.y)
				draw_circle(c, 60.0 + d.z * 60.0, Color(0.92, 0.94, 0.96, 0.12))
	if weather in ["cloudy", "rain", "storm"]:     # slow cloud shadows
		for i in 6:
			var d: Vector3 = _drops[i + 20]
			var c := v.position + Vector2(fmod(d.x * v.size.x * 1.5 + _t * 9.0, v.size.x * 1.5) - v.size.x * 0.25,
				d.y * v.size.y)
			draw_circle(c, 90.0 + d.z * 80.0, Color(0, 0, 0.05, 0.07))
