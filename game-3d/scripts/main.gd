extends Node3D
## THE VAULT game view. Everything shown comes from the Vault backend:
## rooms from its layout, residents and their positions from its live stream.

const Geo = preload("res://scripts/geo.gd")
const VaultWorld = preload("res://scripts/vault_world.gd")
const Resident = preload("res://scripts/resident.gd")
const CameraRig = preload("res://scripts/camera_rig.gd")
const Hud = preload("res://scripts/hud.gd")
const OpsPanel = preload("res://scripts/ops_panel.gd")

const HUMAN_MODELS := ["character-male-a", "character-female-b", "character-male-d", "character-female-c",
	"character-male-e", "character-female-d", "character-male-f", "character-female-e", "character-male-b",
	"character-female-f", "character-male-g"]
const ROLE_MODELS := {"engineer": "character-worker"}
const SEED_MODELS := {"overseer": "character-male-c", "ada": "character-female-b", "milo": "character-male-e",
	"rosa": "character-worker", "theo": "character-male-b"}

var world: Node3D
var rig: Node3D
var hud: CanvasLayer
var ops: PanelContainer
var residents := {}          # id -> Resident node
var profiles := {}           # id -> profile dict
var layout := {}
var built := false
var selected := {}           # {"kind": "character"/"room", "id": ...}
var last_snapshot := {}
var system_info := {}

# automated screenshot support:  -- --shot=path.png --shot-delay=8 --select=ada --focus=cafeteria
var _shot_path := ""
var _shot_delay := 8.0
var _shot_select := ""
var _shot_focus := ""
var _shot_ops := ""
var _started := 0.0
var _last_click := 0.0


func _ready() -> void:
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--shot="):
			_shot_path = arg.substr(7)
		elif arg.begins_with("--shot-delay="):
			_shot_delay = float(arg.substr(13))
		elif arg.begins_with("--select="):
			_shot_select = arg.substr(9)
		elif arg.begins_with("--focus="):
			_shot_focus = arg.substr(8)
		elif arg.begins_with("--ops="):
			_shot_ops = arg.substr(6)
	_started = Time.get_ticks_msec() / 1000.0

	world = VaultWorld.new()
	add_child(world)
	rig = CameraRig.new()
	add_child(rig)
	hud = Hud.new()
	add_child(hud)
	hud.pause_pressed.connect(_on_pause)
	hud.stop_confirmed.connect(func(): VaultAPI.control("emergency-stop"))
	hud.overview_pressed.connect(func(): rig.overview(world.bounds))
	hud.close_info.connect(func(): _select({}))
	ops = OpsPanel.new()
	ops.profiles = profiles
	hud.get_child(0).add_child(ops)
	hud.ops_pressed.connect(func(tab): ops.show_tab(tab))
	VaultAPI.vault_event.connect(ops.on_event)

	VaultAPI.state_loaded.connect(_on_state)
	VaultAPI.tick.connect(_on_tick)
	VaultAPI.vault_event.connect(hud.add_event)
	VaultAPI.connection_changed.connect(hud.set_connection)
	VaultAPI.system_updated.connect(_on_system)
	hud.set_connection(false)


# ---------------------------------------------------------------- backend data
func _on_state(state: Dictionary) -> void:
	layout = state.get("layout", {})
	if not built and layout.has("rooms"):
		world.build(layout)
		rig.overview(world.bounds)
		rig.snap()
		built = true
	var seen := {}
	for p in state.get("characters", []):
		var cid := str(p["id"])
		seen[cid] = true
		profiles[cid] = p
		if residents.has(cid):
			residents[cid].update_profile(p)
		else:
			var r = Resident.new()
			world.add_child(r)
			r.setup(p, "characters/" + _model_for(p))
			residents[cid] = r
	for cid in residents.keys():
		if not seen.has(cid):
			residents[cid].queue_free()
			residents.erase(cid)
	_apply_snapshot({"clock": state.get("clock", {}), "paused": state.get("paused", false),
		"occupancy": state.get("occupancy", {}), "characters": state.get("runtime", [])}, true)


func _model_for(p: Dictionary) -> String:
	var ap: Dictionary = p.get("appearance", {})
	if ap.has("model"):
		return str(ap["model"])
	var cid := str(p["id"])
	if SEED_MODELS.has(cid):
		return SEED_MODELS[cid]
	if ROLE_MODELS.has(str(p.get("role", ""))):
		return ROLE_MODELS[str(p["role"])]
	return HUMAN_MODELS[abs(hash(cid)) % HUMAN_MODELS.size()]


func _on_tick(snap: Dictionary) -> void:
	if built:
		_apply_snapshot(snap, false)


func _apply_snapshot(snap: Dictionary, first: bool) -> void:
	last_snapshot = snap
	var now := Time.get_ticks_msec() / 1000.0
	var clock: Dictionary = snap.get("clock", {})
	hud.set_clock(str(clock.get("label", "")), bool(snap.get("paused", false)))
	world.update_occupancy(snap.get("occupancy", {}))
	world.set_time_of_day(float(clock.get("minute_of_day", 720.0)))
	for rt in snap.get("characters", []):
		var cid := str(rt["id"])
		if residents.has(cid):
			residents[cid].set_runtime(rt, now, first)
	# Only the newest speaker in each room shows a bubble, so lines never pile on top of each other.
	var newest := {}
	for cid in residents:
		var r = residents[cid]
		if r.bubble.visible:
			var room := str(r.runtime.get("room_id"))
			if not newest.has(room) or r.bubble_since > newest[room].bubble_since:
				newest[room] = r
	for cid in residents:
		var r = residents[cid]
		if r.bubble.visible and newest.get(str(r.runtime.get("room_id"))) != r:
			r.bubble.visible = false
	if not selected.is_empty():
		_refresh_info()


func _on_system(info: Dictionary) -> void:
	system_info = info
	hud.set_system(info)
	var o: Dictionary = info.get("ollama", {})
	world.set_server_status(o.get("reachable"), (info.get("inference", {}).get("active", []) as Array).size())


func _on_pause() -> void:
	VaultAPI.control("resume" if bool(last_snapshot.get("paused", false)) else "pause")


# ---------------------------------------------------------------- frame update
func _process(_delta: float) -> void:
	_update_elevator()
	if _shot_path != "":
		_screenshot_check()


func _update_elevator() -> void:
	if not built:
		return
	var ex := float(layout["elevator_x"]) * Geo.U
	var i := 0
	for cid in residents:
		var r: Node3D = residents[cid]
		var rt: Dictionary = residents[cid].runtime
		if rt.is_empty():
			continue
		var f := float(rt["floor"])
		if abs(float(rt["x"]) - float(layout["elevator_x"])) < 0.05 and abs(f - round(f)) > 0.01:
			var car := world.elevator_car(i) as Node3D
			car.visible = true
			car.position = Vector3(ex, r.position.y, Geo.WALK_Z)
			i += 1
	for j in range(i, world.elevator_cars.size()):
		world.elevator_cars[j].visible = false


# ---------------------------------------------------------------- selection
func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventMouseButton and event.pressed and event.button_index == MOUSE_BUTTON_LEFT:
		var now := Time.get_ticks_msec() / 1000.0
		var double := now - _last_click < 0.35
		_last_click = now
		var hit := _pick(event.position)
		if double and hit.get("kind", "") == "room":
			rig.focus(world.rooms[hit["id"]]["center"], max(9.0, float(world.rooms[hit["id"]]["width"]) * 1.1))
		_select(hit)
	elif event is InputEventKey and event.pressed and (event as InputEventKey).keycode == KEY_HOME:
		rig.overview(world.bounds)


func _pick(screen_pos: Vector2) -> Dictionary:
	var cam: Camera3D = rig.camera
	var from := cam.project_ray_origin(screen_pos)
	var to := from + cam.project_ray_normal(screen_pos) * 300.0
	var space := get_world_3d().direct_space_state
	for mask in [Resident.LAYER_CHARS, VaultWorld.LAYER_ROOMS]:
		var q := PhysicsRayQueryParameters3D.create(from, to, mask)
		q.collide_with_areas = true
		q.collide_with_bodies = false
		var res := space.intersect_ray(q)
		if not res.is_empty():
			var col: Object = res["collider"]
			if col.has_meta("character_id"):
				return {"kind": "character", "id": col.get_meta("character_id")}
			if col.has_meta("room_id"):
				return {"kind": "room", "id": col.get_meta("room_id")}
	return {}


func _select(target: Dictionary) -> void:
	selected = target
	for cid in residents:
		residents[cid].selected = target.get("kind", "") == "character" and target.get("id", "") == cid
	if target.is_empty():
		hud.hide_info()
	else:
		_refresh_info()


func _refresh_info() -> void:
	var kind := str(selected.get("kind", ""))
	var id := str(selected.get("id", ""))
	if kind == "character" and profiles.has(id) and residents.has(id):
		var p: Dictionary = profiles[id]
		var rt: Dictionary = residents[id].runtime
		var role := "Overseer" if p.get("is_overseer", false) else str(p.get("role", "")).capitalize()
		var t := "[font_size=22][color=#ffd35a][b]%s[/b][/color][/font_size]\n" % p["name"]
		t += "[color=#9c917a]%s · %s[/color]\n\n" % [role, p.get("department", "")]
		t += "[b]State:[/b] %s\n" % Resident.STATE_TEXT.get(str(rt.get("state", "")), str(rt.get("state", "")))
		t += "[b]Doing:[/b] %s\n" % rt.get("activity", "")
		t += "[b]Location:[/b] %s\n" % _room_name(rt.get("room_id"))
		t += "[b]Energy:[/b] %d%%\n\n" % int(float(rt.get("energy", 0)) * 100)
		t += "[b]Specialty:[/b] %s\n" % p.get("specialty", "")
		t += "[b]Personality:[/b] %s\n" % p.get("personality", "")
		t += "[b]Speaks:[/b] %s\n" % p.get("communication_style", "")
		hud.show_info(t)
	elif kind == "room" and world.rooms.has(id):
		var room: Dictionary = world.rooms[id]["data"]
		var occ: Array = last_snapshot.get("occupancy", {}).get(id, [])
		var t := "[font_size=22][color=#ffd35a][b]%s[/b][/color][/font_size]\n" % room["name"]
		t += "[color=#9c917a]%s[/color]\n\n[b]Occupancy %d/%d[/b]\n" % [room["purpose"], occ.size(), int(room["capacity"])]
		for cid in occ:
			if residents.has(cid):
				t += "• %s — %s\n" % [profiles[cid]["name"], residents[cid].runtime.get("activity", "")]
		if occ.is_empty():
			t += "[color=#9c917a]Empty.[/color]\n"
		if id == "server" and not system_info.is_empty():
			var o: Dictionary = system_info.get("ollama", {})
			var inf: Dictionary = system_info.get("inference", {})
			t += "\n[b]Ollama:[/b] %s\n" % ("online" if o.get("reachable") == true else "offline")
			t += "[b]AI jobs:[/b] %d running / %d max, %d waiting\n" % [(inf.get("active", []) as Array).size(), int(inf.get("max_concurrent", 2)), int(inf.get("queued", 0))]
			var gpu = system_info.get("gpu")
			if gpu is Dictionary and gpu.has("gpus"):
				for g in gpu["gpus"]:
					t += "[b]GPU:[/b] %s, %d/%d MB\n" % [g["name"], int(g["mem_used_mb"]), int(g["mem_total_mb"])]
		hud.show_info(t)
	else:
		hud.hide_info()


func _room_name(rid) -> String:
	if rid == null:
		return "Elevator / hallway"
	if world.rooms.has(str(rid)):
		return str(world.rooms[str(rid)]["data"]["name"])
	return str(rid)


# ---------------------------------------------------------------- automated screenshots (testing)
var _shot_prepared := false

func _screenshot_check() -> void:
	var t := Time.get_ticks_msec() / 1000.0 - _started
	if not _shot_prepared and built and t > _shot_delay * 0.5:
		_shot_prepared = true
		if _shot_select != "":
			_select({"kind": "character", "id": _shot_select})
		if _shot_ops != "":
			ops.show_tab(_shot_ops)
		if _shot_focus != "" and world.rooms.has(_shot_focus):
			rig.focus(world.rooms[_shot_focus]["center"], float(world.rooms[_shot_focus]["width"]) * 1.1)
	if t > _shot_delay:
		var img := get_viewport().get_texture().get_image()
		img.save_png(_shot_path)
		print("SCREENSHOT_SAVED ", _shot_path, " built=", built, " residents=", residents.size(), " connected=", VaultAPI.connected)
		get_tree().quit()
