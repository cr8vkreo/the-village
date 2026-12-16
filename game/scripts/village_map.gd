extends Node2D
## The village, top-down. The ground picture and every sprite are drawn by the Vault backend
## (pixel art made by code), so the game holds no art files of its own.
## This node also draws what changes: trees and crops as they grow, flowers, meals on the café tables,
## and the Machine House lights that show whether the AI is online and busy.

const T := 16.0

var layout: Dictionary = {}
var rooms: Dictionary = {}           # id -> {rect, data, center, width}
var bounds := Rect2(0, 0, 800, 544)
var objects: Array = []              # world objects from /api/world
var village: Dictionary = {}         # meals / produce / fish counts
var obj_tex: Texture2D
var obj_meta: Dictionary = {}
var map_tex: Texture2D
var server_online = null
var server_jobs := 0
var show_names := true
var _time := 0.0
var _font: Font


func build(layout_: Dictionary) -> void:
	layout = layout_
	rooms.clear()
	_font = ThemeDB.fallback_font
	bounds = Rect2(0, 0, float(layout.get("width", 50)) * T, float(layout.get("height", 34)) * T)
	for r in layout.get("rooms", []):
		var rect := Rect2(float(r["x"]) * T, float(r["y"]) * T, float(r["w"]) * T, float(r["h"]) * T)
		rooms[str(r["id"])] = {"rect": rect, "data": r, "center": rect.get_center(), "width": rect.size.x}
	VaultAPI.fetch_texture("/api/art/map.png", func(tex):
		map_tex = tex
		queue_redraw())
	VaultAPI.fetch_texture("/api/art/wild.png", func(tex):
		wild_tex = tex
		queue_redraw())
	VaultAPI.fetch_texture("/api/art/objects.png", func(tex):
		obj_tex = tex
		queue_redraw())
	VaultAPI.request_json(HTTPClient.METHOD_GET, "/api/art/objects.json", func(code, data):
		if code == 200 and data is Dictionary:
			obj_meta = data)
	refresh_world()


## Land nobody has explored yet: a drifting fog with the region's name.
func _fogged() -> Array:
	var out := []
	for r in layout.get("regions", []):
		if not bool(r.get("explored", false)):
			out.append(r)
	return out


func _in_fog(p: Vector2) -> bool:
	for r in _fogged():
		if Rect2(float(r["x"]) * T, float(r["y"]) * T, float(r["w"]) * T, float(r["h"]) * T).has_point(p):
			return true
	return false


func _draw_fog() -> void:
	for r in _fogged():
		var rect := Rect2(float(r["x"]) * T, float(r["y"]) * T, float(r["w"]) * T, float(r["h"]) * T)
		draw_rect(rect, Color(0.08, 0.13, 0.1, 0.78))
		# soft drifting puffs so it reads as fog, not a wall
		var n := int(rect.size.x * rect.size.y / 9000.0)
		for i in n:
			var hx := fmod(abs(sin(i * 12.9898 + float(r["x"])) * 43758.5453), 1.0)
			var hy := fmod(abs(sin(i * 78.233 + float(r["y"])) * 12543.123), 1.0)
			var drift := sin(_time * 0.15 + i) * 6.0
			var c := rect.position + Vector2(hx * rect.size.x + drift, hy * rect.size.y)
			draw_circle(c, 18.0 + 14.0 * fmod(hx * 7.0, 1.0), Color(0.75, 0.82, 0.78, 0.06))
		var title := "? %s" % str(r.get("name", "Unexplored"))
		var sub := "Unexplored. An expedition card will come up in Decisions."
		var mid := rect.get_center()
		var tw := _font.get_string_size(title, HORIZONTAL_ALIGNMENT_LEFT, -1, 14).x
		draw_string(_font, mid + Vector2(-tw / 2.0, 0), title, HORIZONTAL_ALIGNMENT_LEFT, -1, 14, Color(1, 0.92, 0.7, 0.85))
		var sw := _font.get_string_size(sub, HORIZONTAL_ALIGNMENT_LEFT, -1, 8).x
		draw_string(_font, mid + Vector2(-sw / 2.0, 14), sub, HORIZONTAL_ALIGNMENT_LEFT, -1, 8, Color(1, 1, 1, 0.55))


func refresh_world() -> void:
	VaultAPI.request_json(HTTPClient.METHOD_GET, "/api/world", func(code, data):
		if code == 200 and data is Dictionary:
			objects = data.get("objects", [])
			village = data.get("village", {})
			queue_redraw())


func pos(x: float, y: float) -> Vector2:
	return Vector2(x * T, y * T)


var occupancy := {}            # building id -> number of people inside (drawn as a little badge)


func building_at(p: Vector2) -> Dictionary:
	for b in layout.get("buildings", []):
		var r := Rect2(float(b["x"]) * T, float(b["y"]) * T, float(b["w"]) * T, float(b["h"]) * T)
		if r.has_point(p):
			return b
	return {}


func _draw_occupancy() -> void:
	for b in layout.get("buildings", []):
		var n := int(occupancy.get(str(b["id"]), 0))
		if n <= 0:
			continue
		var p := Vector2((float(b["x"]) + float(b["w"]) - 0.6) * T, (float(b["y"]) + 0.4) * T)
		draw_circle(p, 6.5, Color("#2b2030"))
		draw_circle(p, 5.5, Color("#ffd35a"))
		var t := str(n)
		draw_string(_font, p + Vector2(-3 if n < 10 else -6, 4), t, HORIZONTAL_ALIGNMENT_LEFT, -1, 10, Color("#2b2030"))


func room_at(p: Vector2) -> String:
	for rid in rooms:
		if (rooms[rid]["rect"] as Rect2).has_point(p):
			return rid
	return ""


func set_server_status(online, jobs: int) -> void:
	server_online = online
	server_jobs = jobs


func _process(delta: float) -> void:
	_time += delta
	if int(_time * 4.0) != int((_time - delta) * 4.0):
		queue_redraw()


func draw_object(name_: String, tile_x: float, tile_y: float, modulate_: Color = Color.WHITE) -> void:
	if obj_tex == null or not obj_meta.has("frames") or not obj_meta["frames"].has(name_):
		return
	var f: Array = obj_meta["frames"][name_]
	var anchor: Array = obj_meta.get("anchor", [16, 28])
	var at := Vector2(tile_x * T + T / 2.0 - float(anchor[0]), (tile_y + 1) * T - float(anchor[1]))
	draw_texture_rect_region(obj_tex, Rect2(at, Vector2(f[2], f[3])), Rect2(f[0], f[1], f[2], f[3]), modulate_)


var wild_tex: Texture2D


func _draw() -> void:
	if wild_tex:            # endless wild forest all around the map (no flat green anywhere)
		texture_repeat = CanvasItem.TEXTURE_REPEAT_ENABLED
		var outside := bounds.grow(3000)
		outside.position = (outside.position / 256.0).floor() * 256.0
		draw_texture_rect(wild_tex, outside, true)
	if map_tex:
		draw_texture(map_tex, Vector2.ZERO)
	else:
		draw_rect(bounds, Color("#6fae4f"))
		for rid in rooms:
			draw_rect(rooms[rid]["rect"], Color(0.85, 0.75, 0.55, 0.6))
	# things the residents made, back to front so lower ones overlap
	var sorted_objs := objects.duplicate()
	sorted_objs.sort_custom(func(a, b): return int(a["y"]) < int(b["y"]))
	for o in sorted_objs:
		var kind := str(o["kind"])
		var stage := int(o.get("stage", 0))
		if kind == "site":
			draw_object("site_%d" % clampi(stage, 0, 3), float(o["x"]), float(o["y"]))
			draw_object("site_%d" % clampi(stage, 0, 3), float(o["x"]) - 2.0, float(o["y"]))
			draw_object("site_%d" % clampi(stage, 0, 3), float(o["x"]) + 2.0, float(o["y"]))
			continue
		if kind == "flowers":
			draw_object("flowers_%d" % (abs(hash(str(o["id"]))) % 3), float(o["x"]), float(o["y"]))
		else:
			draw_object("%s_%d" % [kind, clampi(stage, 0, 3)], float(o["x"]), float(o["y"]))
	# meals waiting on the café tables
	var meals := int(village.get("meals", 0))
	var tables: Array = layout.get("plots", {}).get("cafeteria", [])
	for i in min(meals, tables.size() * 2):
		var p: Array = tables[i % tables.size()]
		draw_object("meal", float(p[0]) + (0.2 if i >= tables.size() else -0.2), float(p[1]) - 0.55)
	# Machine House lights: green = AI online, amber = thinking, red = offline
	if rooms.has("server"):
		var rr: Rect2 = rooms["server"]["rect"]
		for i in 4:
			var on := fmod(_time * (1.2 + i * 0.35) + i * 0.37, 1.0) < (0.7 if server_jobs > 0 else 0.45)
			var c := Color("#5aff7a")
			if server_online == false:
				c = Color("#ff4a3a")
			elif server_jobs > 0:
				c = Color("#ffc44a")
			if on:
				draw_rect(Rect2(rr.position.x + 40 + i * 6, rr.position.y - 36, 2, 2), c)
	_draw_fog()
	_draw_occupancy()
	# place names
	if show_names:
		for rid in rooms:
			var rect: Rect2 = rooms[rid]["rect"]
			if _in_fog(rect.get_center()):
				continue
			var label := str(rooms[rid]["data"]["name"])
			var w := _font.get_string_size(label, HORIZONTAL_ALIGNMENT_LEFT, -1, 7).x
			var at := Vector2(rect.position.x + 2, rect.end.y - 11)
			draw_rect(Rect2(at, Vector2(w + 8, 10)), Color(0.13, 0.09, 0.07, 0.72))
			draw_string(_font, at + Vector2(4, 8), label, HORIZONTAL_ALIGNMENT_LEFT, -1, 7, Color("#ffe9b0"))
