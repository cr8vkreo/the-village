extends Node3D
## Builds the 3D cutaway Vault from the backend's room layout and dresses each room with props.
## Rooms are generated from data, so new rooms in layout.json appear automatically.

const Geo = preload("res://scripts/geo.gd")

const LAYER_ROOMS := 4

# Colours per room kind: back wall, floor, light colour.
const STYLE := {
	"office":      [Color("#5b4a33"), Color("#3b3026"), Color("#ffd89a")],
	"comms":       [Color("#2f4a55"), Color("#263238"), Color("#a8e8ff")],
	"research":    [Color("#3c5a46"), Color("#2c3a30"), Color("#d4ffc4")],
	"archives":    [Color("#5e4632"), Color("#3e2f22"), Color("#ffd7a0")],
	"engineering": [Color("#5a4232"), Color("#3a2c22"), Color("#ffc58a")],
	"inspection":  [Color("#46506a"), Color("#30364a"), Color("#e0e8ff")],
	"cafeteria":   [Color("#6a5436"), Color("#4a3a26"), Color("#ffe2a8")],
	"server":      [Color("#26323e"), Color("#1c242c"), Color("#9fd8ff")],
	"quarters":    [Color("#4a4258"), Color("#342e40"), Color("#f0d8ff")],
}

# Props per room kind. x = fraction across the room, z = metres from the back wall,
# h = height to scale to (or w = width), y = lift off the floor, r = rotation in degrees.
const PROPS := {
	"office": [
		{"m": "space/display-wall-wide", "x": 0.5, "z": 0.12, "h": 1.3, "y": 0.8},
		{"m": "furniture/desk", "x": 0.5, "z": 1.0, "h": 0.8},
		{"m": "furniture/computerScreen", "x": 0.5, "z": 0.95, "h": 0.45, "y": 0.8},
		{"m": "furniture/chairDesk", "x": 0.5, "z": 1.65, "h": 1.0, "r": 180},
		{"m": "furniture/bookcaseClosedWide", "x": 0.12, "z": 0.3, "h": 1.9},
		{"m": "space/container-tall", "x": 0.86, "z": 0.4, "h": 1.7},
		{"m": "furniture/pottedPlant", "x": 0.95, "z": 0.5, "h": 1.0},
	],
	"comms": [
		{"m": "space/display-wall", "x": 0.2, "z": 0.12, "h": 1.0, "y": 0.9},
		{"m": "space/display-wall", "x": 0.5, "z": 0.12, "h": 1.0, "y": 0.9},
		{"m": "space/display-wall", "x": 0.8, "z": 0.12, "h": 1.0, "y": 0.9},
		{"m": "space/computer-wide", "x": 0.5, "z": 0.7, "h": 0.95},
		{"m": "furniture/speaker", "x": 0.05, "z": 0.4, "h": 1.1},
		{"m": "furniture/radio", "x": 0.93, "z": 0.5, "h": 0.35},
	],
	"research": [
		{"station": true},
		{"m": "furniture/bookcaseOpen", "x": 0.965, "z": 0.35, "h": 1.9},
	],
	"archives": [
		{"m": "furniture/bookcaseClosedDoors", "x": 0.08, "z": 0.3, "h": 2.1},
		{"m": "furniture/bookcaseOpen", "x": 0.27, "z": 0.3, "h": 2.1, "books": true},
		{"m": "furniture/bookcaseClosedDoors", "x": 0.46, "z": 0.3, "h": 2.1},
		{"m": "furniture/bookcaseOpen", "x": 0.65, "z": 0.3, "h": 2.1, "books": true},
		{"m": "furniture/bookcaseClosedDoors", "x": 0.84, "z": 0.3, "h": 2.1},
		{"m": "furniture/tableRound", "x": 0.95, "z": 1.0, "h": 0.8},
		{"m": "furniture/books", "x": 0.95, "z": 1.0, "h": 0.25, "y": 0.8},
	],
	"engineering": [
		{"station": true, "screen": "furniture/laptop"},
		{"m": "space/computer-system", "x": 0.035, "z": 0.45, "h": 1.8},
		{"m": "space/container", "x": 0.965, "z": 0.5, "h": 1.0},
	],
	"inspection": [
		{"station": true},
		{"m": "space/table-display-small", "x": 0.965, "z": 0.6, "h": 1.0},
	],
	"cafeteria": [
		{"m": "furniture/kitchenFridgeLarge", "x": 0.04, "z": 0.45, "h": 2.0},
		{"m": "furniture/kitchenStove", "x": 0.12, "z": 0.4, "h": 0.95},
		{"m": "furniture/kitchenCabinet", "x": 0.18, "z": 0.4, "h": 0.95},
		{"m": "furniture/kitchenCoffeeMachine", "x": 0.18, "z": 0.4, "h": 0.4, "y": 0.95},
		{"m": "furniture/table", "x": 0.42, "z": 1.0, "h": 0.8},
		{"m": "furniture/table", "x": 0.66, "z": 1.0, "h": 0.8},
		{"m": "furniture/table", "x": 0.9, "z": 1.0, "h": 0.8},
		{"m": "furniture/chair", "x": 0.36, "z": 0.45, "h": 1.0},
		{"m": "furniture/chair", "x": 0.6, "z": 0.45, "h": 1.0},
		{"m": "furniture/chair", "x": 0.84, "z": 0.45, "h": 1.0},
	],
	"server": [
		{"m": "space/computer-system", "x": 0.1, "z": 0.45, "h": 2.1},
		{"m": "space/computer-system", "x": 0.28, "z": 0.45, "h": 2.1},
		{"m": "space/computer-system", "x": 0.46, "z": 0.45, "h": 2.1},
		{"m": "space/computer-system", "x": 0.64, "z": 0.45, "h": 2.1},
		{"m": "space/computer-system", "x": 0.82, "z": 0.45, "h": 2.1},
		{"m": "space/pipe", "x": 0.95, "z": 0.3, "h": 2.4},
	],
	"quarters": [
		{"m": "furniture/bedBunk", "x": 0.12, "z": 0.7, "h": 1.8},
		{"m": "furniture/bedBunk", "x": 0.37, "z": 0.7, "h": 1.8},
		{"m": "furniture/bedBunk", "x": 0.62, "z": 0.7, "h": 1.8},
		{"m": "furniture/bedBunk", "x": 0.87, "z": 0.7, "h": 1.8},
	],
}

var layout: Dictionary = {}
var rooms: Dictionary = {}         # room id -> {data, label, lights[], area}
var server_leds: Array[MeshInstance3D] = []
var elevator_cars: Array[Node3D] = []
var bounds := AABB()

var _mats := {}


func mat(color: Color, emission: float = 0.0, rough: float = 0.85, metal: float = 0.0) -> StandardMaterial3D:
	var key := "%s|%s|%s|%s" % [color.to_html(), emission, rough, metal]
	if _mats.has(key):
		return _mats[key]
	var m := StandardMaterial3D.new()
	m.albedo_color = color
	m.roughness = rough
	m.metallic = metal
	if emission > 0.0:
		m.emission_enabled = true
		m.emission = color
		m.emission_energy_multiplier = emission
	_mats[key] = m
	return m


func box(size: Vector3, center: Vector3, material: Material, parent: Node3D = null) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	var bm := BoxMesh.new()
	bm.size = size
	mi.mesh = bm
	mi.material_override = material
	mi.position = center
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	(parent if parent else self).add_child(mi)
	return mi


func build(layout_data: Dictionary) -> void:
	layout = layout_data
	for c in get_children():
		c.queue_free()
	rooms.clear()
	server_leds.clear()
	elevator_cars.clear()
	var width: float = float(layout["width"]) * Geo.U
	var floors := int(layout["floors"])
	var bottom := Geo.floor_y(floors - 1) - 0.6
	var top := Geo.ROOM_H + 0.5
	bounds = AABB(Vector3(0, bottom, 0), Vector3(width, top - bottom, Geo.DEPTH))
	_build_environment()
	_build_rock(width, floors)
	_build_surface(width)
	_build_shaft(floors)
	for r in layout["rooms"]:
		_build_room(r)


func _build_environment() -> void:
	var env := Environment.new()
	env.background_mode = Environment.BG_COLOR
	env.background_color = Color("#120d09")
	env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	env.ambient_light_color = Color("#6b5a48")
	env.ambient_light_energy = 0.55
	env.tonemap_mode = Environment.TONE_MAPPER_FILMIC
	env.glow_enabled = true
	env.glow_intensity = 0.6
	env.glow_bloom = 0.05
	var we := WorldEnvironment.new()
	we.environment = env
	add_child(we)
	var sun := DirectionalLight3D.new()
	sun.light_energy = 0.35
	sun.light_color = Color("#ffe8cc")
	sun.rotation_degrees = Vector3(-35, -20, 0)
	sun.shadow_enabled = false
	add_child(sun)


func _rock_material() -> StandardMaterial3D:
	var noise := FastNoiseLite.new()
	noise.frequency = 0.035
	noise.fractal_octaves = 4
	var grad := Gradient.new()
	grad.set_color(0, Color("#2a1e15"))
	grad.set_color(1, Color("#5a4330"))
	var tex := NoiseTexture2D.new()
	tex.width = 256
	tex.height = 256
	tex.seamless = true
	tex.noise = noise
	tex.color_ramp = grad
	var m := StandardMaterial3D.new()
	m.albedo_texture = tex
	m.uv1_triplanar = true
	m.uv1_scale = Vector3(0.35, 0.35, 0.35)
	m.roughness = 1.0
	return m


func _build_rock(width: float, floors: int) -> void:
	var rock := _rock_material()
	var z := Geo.DEPTH + 0.3
	# Big slab of earth behind everything.
	box(Vector3(width + 40, 60, 1.0), Vector3(width / 2, -20, -0.6), rock)
	# Earth around the vault (front face), with gaps where rooms and the shaft are.
	var occupied := {}
	for r in layout["rooms"]:
		occupied[int(r["floor"])] = occupied.get(int(r["floor"]), []) + [[float(r["x0"]) * Geo.U, float(r["x1"]) * Geo.U]]
	var ex := float(layout["elevator_x"]) * Geo.U
	var ehw := float(layout["elevator_half_width"]) * Geo.U
	for f in floors:
		var spans: Array = occupied.get(f, []) + [[ex - ehw, ex + ehw]]
		spans.sort_custom(func(a, b): return a[0] < b[0])
		var cursor := -20.0
		var y0 := Geo.floor_y(f)
		for s in spans:
			if s[0] > cursor + 0.01:
				box(Vector3(s[0] - cursor, Geo.ROOM_H, 0.6), Vector3((cursor + s[0]) / 2, y0 + Geo.ROOM_H / 2, z), rock)
			cursor = max(cursor, s[1])
		box(Vector3(width + 20 - cursor, Geo.ROOM_H, 0.6), Vector3((cursor + width + 20) / 2, y0 + Geo.ROOM_H / 2, z), rock)
		# slab between this floor and the one below (and the floor structure)
		var slab_h := Geo.FH - Geo.ROOM_H
		box(Vector3(width + 40, slab_h, 0.6), Vector3(width / 2, y0 - slab_h / 2, z), rock)
	var below := Geo.floor_y(floors - 1) - (Geo.FH - Geo.ROOM_H)
	box(Vector3(width + 40, 20, 0.6), Vector3(width / 2, below - 10, z), rock)


func _build_surface(width: float) -> void:
	var y := Geo.ROOM_H
	var grass := mat(Color("#4d5a2c"))
	var dirt := _rock_material()
	box(Vector3(width + 40, 0.5, Geo.DEPTH + 1.2), Vector3(width / 2, y + 0.25, Geo.DEPTH / 2), dirt)
	box(Vector3(width + 40, 0.12, Geo.DEPTH + 1.2), Vector3(width / 2, y + 0.56, Geo.DEPTH / 2), grass)
	# Sky backdrop
	var sky := mat(Color("#2b3b4a"), 0.25)
	box(Vector3(width + 60, 14, 0.2), Vector3(width / 2, y + 7.5, -1.5), sky)
	# A round vault door set into the hillside, top-left (an original design, not a copy of any game's door).
	var door_root := Node3D.new()
	door_root.position = Vector3(-2.2, Geo.ROOM_H * 0.5, Geo.DEPTH + 0.62)
	add_child(door_root)
	var ring := MeshInstance3D.new()
	var tm := TorusMesh.new()
	tm.inner_radius = 1.05
	tm.outer_radius = 1.35
	ring.mesh = tm
	ring.rotation_degrees = Vector3(90, 0, 0)
	ring.material_override = mat(Color("#6e6e6a"), 0.0, 0.45, 0.6)
	door_root.add_child(ring)
	var disc := MeshInstance3D.new()
	var cm := CylinderMesh.new()
	cm.top_radius = 1.05
	cm.bottom_radius = 1.05
	cm.height = 0.25
	disc.mesh = cm
	disc.rotation_degrees = Vector3(90, 0, 0)
	disc.material_override = mat(Color("#8a8a80"), 0.0, 0.5, 0.5)
	door_root.add_child(disc)
	for i in 6:
		var bolt := box(Vector3(0.18, 0.5, 0.1), Vector3.ZERO, mat(Color("#c9a640"), 0.2, 0.4, 0.6), door_root)
		var a := TAU * i / 6.0
		bolt.position = Vector3(cos(a) * 0.75, sin(a) * 0.75, 0.15)
		bolt.rotation.z = a + PI / 2
	var door_sign := Label3D.new()
	door_sign.text = "VAULT"
	door_sign.font_size = 64
	door_sign.pixel_size = 0.006
	door_sign.modulate = Color("#ffd35a")
	door_sign.outline_size = 10
	door_sign.position = Vector3(0, 0, 0.2)
	door_root.add_child(door_sign)


func _build_shaft(floors: int) -> void:
	var ex := float(layout["elevator_x"]) * Geo.U
	var ehw := float(layout["elevator_half_width"]) * Geo.U
	var top := Geo.ROOM_H
	var bottom := Geo.floor_y(floors - 1)
	var h := top - bottom
	box(Vector3(ehw * 2, h, 0.1), Vector3(ex, bottom + h / 2, 0.05), mat(Color("#1b1f24")))
	var rail := mat(Color("#7b838c"), 0.0, 0.35, 0.8)
	for dx in [-ehw * 0.8, ehw * 0.8]:
		box(Vector3(0.08, h, 0.08), Vector3(ex + dx, bottom + h / 2, 0.4), rail)
	for f in floors:
		var y := Geo.floor_y(f)
		box(Vector3(ehw * 2 + 0.4, 0.12, Geo.DEPTH), Vector3(ex, y - 0.06, Geo.DEPTH / 2), mat(Color("#3b4148"), 0.0, 0.5, 0.5))
		box(Vector3(ehw * 2, 0.05, 0.05), Vector3(ex, y + Geo.ROOM_H - 0.1, Geo.DEPTH - 0.1), mat(Color("#ffb347"), 1.5))
	var light := OmniLight3D.new()
	light.position = Vector3(ex, bottom + h / 2, 2.0)
	light.omni_range = h
	light.light_energy = 0.4
	light.light_color = Color("#ffcf8a")
	add_child(light)


func _build_room(r: Dictionary) -> void:
	var kind := str(r["kind"])
	var style: Array = STYLE.get(kind, STYLE["office"])
	var x0 := float(r["x0"]) * Geo.U
	var x1 := float(r["x1"]) * Geo.U
	var w := x1 - x0
	var cx := (x0 + x1) / 2
	var y0 := Geo.floor_y(float(r["floor"]))
	var root := Node3D.new()
	root.name = "Room_" + str(r["id"])
	add_child(root)
	var wall_mat := mat(style[0], 0.0, 0.8, 0.15)
	var trim := mat(Color("#8b9097"), 0.0, 0.35, 0.7)
	# shell: floor, back wall, ceiling, side walls
	box(Vector3(w, 0.16, Geo.DEPTH), Vector3(cx, y0 - 0.08, Geo.DEPTH / 2), mat(style[1], 0.0, 0.7), root)
	box(Vector3(w, Geo.ROOM_H, 0.12), Vector3(cx, y0 + Geo.ROOM_H / 2, 0.0), wall_mat, root)
	box(Vector3(w, 0.14, Geo.DEPTH), Vector3(cx, y0 + Geo.ROOM_H + 0.07, Geo.DEPTH / 2), mat(style[0].darkened(0.35)), root)
	for sx in [x0 + 0.06, x1 - 0.06]:
		box(Vector3(0.12, Geo.ROOM_H, Geo.DEPTH), Vector3(sx, y0 + Geo.ROOM_H / 2, Geo.DEPTH / 2), mat(style[0].darkened(0.2)), root)
	# panelling details on the back wall: vertical ribs, a baseboard and an accent stripe
	var ribs := int(w / 1.4)
	for i in range(1, ribs):
		box(Vector3(0.06, Geo.ROOM_H - 0.2, 0.06), Vector3(x0 + w * i / ribs, y0 + Geo.ROOM_H / 2, 0.08), mat(style[0].lightened(0.12)), root)
	box(Vector3(w, 0.18, 0.08), Vector3(cx, y0 + 0.09, 0.09), trim, root)
	box(Vector3(w, 0.05, 0.05), Vector3(cx, y0 + Geo.ROOM_H - 0.35, 0.1), mat(style[2], 0.6), root)
	# front frame (the cut edge of the cutaway)
	var frame := mat(Color("#5d6168"), 0.0, 0.4, 0.7)
	box(Vector3(w + 0.3, 0.2, 0.25), Vector3(cx, y0 + Geo.ROOM_H + 0.05, Geo.DEPTH + 0.05), frame, root)
	box(Vector3(w + 0.3, 0.14, 0.25), Vector3(cx, y0 - 0.07, Geo.DEPTH + 0.05), frame, root)
	for sx in [x0 - 0.05, x1 + 0.05]:
		box(Vector3(0.2, Geo.ROOM_H + 0.3, 0.25), Vector3(sx, y0 + Geo.ROOM_H / 2, Geo.DEPTH + 0.05), frame, root)
	# ceiling lamps + lights
	var lights: Array[OmniLight3D] = []
	var lamp_mat := mat(style[2], 2.2)
	var n_lamps := 2 if w < 8 else 3
	for i in n_lamps:
		var lx := x0 + w * (i + 0.5) / n_lamps
		box(Vector3(0.9, 0.06, 0.35), Vector3(lx, y0 + Geo.ROOM_H - 0.04, Geo.DEPTH * 0.45), lamp_mat, root)
	var light := OmniLight3D.new()
	light.position = Vector3(cx, y0 + Geo.ROOM_H - 0.4, Geo.DEPTH * 0.6)
	light.omni_range = max(w * 0.75, 5.0)
	light.omni_attenuation = 0.8
	light.light_energy = 1.6
	light.light_color = style[2]
	light.shadow_enabled = false
	root.add_child(light)
	lights.append(light)
	# room sign
	var label := Label3D.new()
	label.text = str(r["name"]).to_upper()
	label.font_size = 56
	label.pixel_size = 0.0055
	label.modulate = Color("#ffe6a8")
	label.outline_size = 8
	label.outline_modulate = Color(0, 0, 0, 0.8)
	label.horizontal_alignment = HORIZONTAL_ALIGNMENT_LEFT
	label.position = Vector3(x0 + 0.35, y0 + Geo.ROOM_H - 0.62, 0.16)
	label.offset = Vector2(0, 0)
	root.add_child(label)
	# click area
	var area := Area3D.new()
	area.collision_layer = LAYER_ROOMS
	area.collision_mask = 0
	area.set_meta("room_id", str(r["id"]))
	var shape := CollisionShape3D.new()
	var bs := BoxShape3D.new()
	bs.size = Vector3(w, Geo.ROOM_H, Geo.DEPTH)
	shape.shape = bs
	area.position = Vector3(cx, y0 + Geo.ROOM_H / 2, Geo.DEPTH / 2)
	area.add_child(shape)
	root.add_child(area)
	rooms[str(r["id"])] = {"data": r, "label": label, "lights": lights, "center": Vector3(cx, y0 + Geo.ROOM_H / 2, Geo.DEPTH / 2), "width": w}
	_dress_room(r, root, x0, w, y0)


func _dress_room(r: Dictionary, root: Node3D, x0: float, w: float, y0: float) -> void:
	var kind := str(r["kind"])
	for p in PROPS.get(kind, []):
		if p.get("station", false):
			for sx in r.get("spots", []):
				var px := float(sx) * Geo.U
				_prop(root, "furniture/desk", Vector3(px, y0, 0.95), 0.8)
				_prop(root, p.get("screen", "furniture/computerScreen"), Vector3(px, y0 + 0.8, 0.85), 0.42)
				_prop(root, "furniture/chairDesk", Vector3(px, y0, 1.0), 0.9, 0.0, 180)
			continue
		var pos := Vector3(x0 + w * float(p["x"]), y0 + float(p.get("y", 0.0)), float(p["z"]))
		_prop(root, str(p["m"]), pos, float(p.get("h", 0.0)), float(p.get("w", 0.0)), float(p.get("r", 0.0)))
		if p.get("books", false):
			# fill the open shelves so the library looks lived-in
			for k in 4:
				_prop(root, "furniture/books", pos + Vector3(-0.2 + (k % 2) * 0.4, 0.12 + k * 0.48, 0.05), 0.28)
	if kind == "server":
		var led_mat := mat(Color("#555555"), 1.0)
		for i in 5:
			for j in 4:
				var led := box(Vector3(0.12, 0.05, 0.03),
					Vector3(x0 + w * (0.1 + i * 0.18) - 0.15 + j * 0.1, y0 + 2.2, 1.0), led_mat, root)
				server_leds.append(led)


func _prop(root: Node3D, id: String, pos: Vector3, height: float, width: float = 0.0, rot: float = 0.0) -> void:
	var m := Geo.load_model(id)
	if m == null:
		return
	root.add_child(m)
	Geo.place(m, pos, height, width, rot)
	for n in m.find_children("*", "GeometryInstance3D", true, false):
		(n as GeometryInstance3D).cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF


# ---------------------------------------------------------------- live updates
func update_occupancy(occ: Dictionary) -> void:
	for rid in rooms:
		var info: Dictionary = rooms[rid]
		var n := (occ.get(rid, []) as Array).size()
		info["label"].text = "%s   %d/%d" % [str(info["data"]["name"]).to_upper(), n, int(info["data"]["capacity"])]


func set_server_status(reachable, active: int) -> void:
	var t := Time.get_ticks_msec() / 250
	for i in server_leds.size():
		var led := server_leds[i]
		var c := Color("#555555")
		if reachable == true:
			c = Color("#39ff6e") if (i + t) % 5 != 0 else Color("#0b6b2a")
			if active > 0 and i % 4 < active * 2:
				c = Color("#ffe14a") if (i + t) % 2 == 0 else Color("#39ff6e")
		elif reachable == false:
			c = Color("#ff4a3c")
		led.material_override = mat(c, 2.0)


func set_time_of_day(minute: float) -> void:
	var night := minute < 360.0 or minute >= 1320.0
	for rid in rooms:
		var kind := str(rooms[rid]["data"]["kind"])
		var dim := night and kind != "server" and kind != "office"
		for l in rooms[rid]["lights"]:
			(l as OmniLight3D).light_energy = 0.45 if dim else 1.6


func elevator_car(index: int) -> Node3D:
	while elevator_cars.size() <= index:
		var car := Node3D.new()
		var frame := mat(Color("#9aa3ad"), 0.0, 0.35, 0.8)
		var w := float(layout["elevator_half_width"]) * Geo.U * 1.6
		box(Vector3(w, 0.08, 1.4), Vector3(0, 0, 0), frame, car)
		box(Vector3(w, 0.08, 1.4), Vector3(0, 2.0, 0), frame, car)
		for dx in [-w / 2, w / 2]:
			box(Vector3(0.06, 2.0, 0.06), Vector3(dx, 1.0, 0.7), frame, car)
			box(Vector3(0.06, 2.0, 0.06), Vector3(dx, 1.0, -0.7), frame, car)
		box(Vector3(w, 0.05, 0.05), Vector3(0, 1.9, 0.7), mat(Color("#ffb347"), 1.5), car)
		add_child(car)
		elevator_cars.append(car)
	return elevator_cars[index]
