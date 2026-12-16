extends Node2D
## THE VILLAGE: a living, top-down view of the residents. Everything shown comes from the backend:
## the map and all pixel art (drawn by code), the residents and where they walk, what they say.

const VillageMap = preload("res://scripts/village_map.gd")
const Villager = preload("res://scripts/villager.gd")
const Cam = preload("res://scripts/camera2d.gd")
const Hud = preload("res://scripts/hud.gd")
const OpsPanel = preload("res://scripts/ops_panel.gd")
const ResidentsPanel = preload("res://scripts/residents_panel.gd")
const QuestsPanel = preload("res://scripts/quests_panel.gd")
const ResourcesPanel = preload("res://scripts/resources_panel.gd")
const AccountsPanel = preload("res://scripts/accounts_panel.gd")
const FocusPanel = preload("res://scripts/focus_panel.gd")
const FilesPanel = preload("res://scripts/files_panel.gd")
const GodPanel = preload("res://scripts/god_panel.gd")
const SkyLayer = preload("res://scripts/sky_layer.gd")
const Avatar = preload("res://scripts/avatar.gd")
const ChatPanel = preload("res://scripts/chat_panel.gd")
const CreatureNode = preload("res://scripts/creature.gd")
const VillagesPanel = preload("res://scripts/villages_panel.gd")
const InteriorPanel = preload("res://scripts/interior_panel.gd")
const CommandPanel = preload("res://scripts/command_panel.gd")

var map: Node2D
var people: Node2D
var cam: Camera2D
var hud: CanvasLayer
var ops: PanelContainer
var editor: PanelContainer
var quests: PanelContainer
var load_panel: PanelContainer
var accounts: PanelContainer
var focus_panel: PanelContainer
var files_panel: PanelContainer
var god_panel: PanelContainer
var sky: Node2D
var avatar: Node2D = null       # The GOD walking among the villagers (Walk mode)
var chat: PanelContainer
var pets := {}                  # creature id -> node following its finder
var villages_panel: PanelContainer
var interior: PanelContainer
var command: PanelContainer
var village_slug := ""
var residents := {}          # id -> Villager node
var profiles := {}           # id -> profile dict (shared with the panels)
var layout := {}
var built := false
var selected := {}           # {"kind": "character"/"room", "id": ...}
var last_snapshot := {}
var system_info := {}
var _recent_convs := {}      # character id -> list of their recent conversations (for the info panel)
var _last_click := 0.0
var _last_hit := {}

# automated screenshots:  -- --shot=path.png --shot-delay=8 --select=ada --focus=cafeteria --ops=Orders --edit=rosa --zoom=3 --panel=quests|load
var _shot := {}
var _shot_pins := {}
var _started := 0.0
var _shot_prepared := false


func _ready() -> void:
	for arg in OS.get_cmdline_user_args():
		for key in ["shot", "shot-delay", "select", "focus", "ops", "edit", "zoom", "panel", "between", "ui-scale", "hour", "weather", "walk", "talk", "inside", "acts", "chop"]:
			if arg.begins_with("--%s=" % key):
				_shot[key] = arg.substr(key.length() + 3)
	_started = Time.get_ticks_msec() / 1000.0
	RenderingServer.set_default_clear_color(Color("#2a5a32"))
	_init_ui_scale()

	map = VillageMap.new()
	add_child(map)
	people = Node2D.new()
	people.y_sort_enabled = true
	add_child(people)
	cam = Cam.new()
	add_child(cam)
	sky = SkyLayer.new()
	sky.cam = cam
	add_child(sky)
	hud = Hud.new()
	add_child(hud)
	hud.pause_pressed.connect(_on_pause)
	hud.stop_confirmed.connect(func(): VaultAPI.control("emergency-stop"))
	hud.overview_pressed.connect(func(): cam.overview(map.bounds))
	hud.close_info.connect(func(): _select({}))
	var ui: Control = hud.get_child(0)
	ops = OpsPanel.new()
	ops.profiles = profiles
	ui.add_child(ops)
	editor = ResidentsPanel.new()
	editor.profiles = profiles
	ui.add_child(editor)
	quests = QuestsPanel.new()
	quests.profiles = profiles
	ui.add_child(quests)
	load_panel = ResourcesPanel.new()
	ui.add_child(load_panel)
	accounts = AccountsPanel.new()
	ui.add_child(accounts)
	hud.accounts_pressed.connect(func(): _close_panels(accounts); accounts.open())
	focus_panel = FocusPanel.new()
	ui.add_child(focus_panel)
	hud.focus_pressed.connect(func(): _close_panels(focus_panel); focus_panel.open())
	quests.focus_pressed.connect(func(): _close_panels(focus_panel); focus_panel.open())
	files_panel = FilesPanel.new()
	ui.add_child(files_panel)
	hud.files_pressed.connect(func(): _close_panels(files_panel); files_panel.open())
	god_panel = GodPanel.new()
	ui.add_child(god_panel)
	hud.god_pressed.connect(func(): _close_panels(god_panel); god_panel.open())
	chat = ChatPanel.new()
	ui.add_child(chat)
	villages_panel = VillagesPanel.new()
	ui.add_child(villages_panel)
	interior = InteriorPanel.new()
	ui.add_child(interior)
	command = CommandPanel.new()
	ui.add_child(command)
	hud.command_pressed.connect(func(): _close_panels(command); command.open())
	hud.villages_pressed.connect(func(): _close_panels(villages_panel); villages_panel.open())
	hud.walk_pressed.connect(_toggle_walk)
	god_panel.changed.connect(hud.set_god)
	god_panel.changed.connect(_apply_badges)
	VaultAPI.god_changed.connect(_refresh_god)
	VaultAPI.map_changed.connect(_reload_map)
	hud.ops_pressed.connect(func(tab): _close_panels(ops); ops.show_tab(tab))
	hud.residents_pressed.connect(func(): _open_editor(""))
	hud.quests_pressed.connect(func(): _close_panels(quests); quests.open())
	hud.load_pressed.connect(func(): load_panel.visible = not load_panel.visible)
	quests.count_changed.connect(hud.set_quest_count)
	quests.questions_count_changed.connect(hud.set_question_count)
	VaultAPI.vault_event.connect(ops.on_event)
	VaultAPI.vault_event.connect(hud.add_event)
	VaultAPI.vault_event.connect(_on_event)
	VaultAPI.state_loaded.connect(_on_state)
	VaultAPI.tick.connect(_on_tick)
	VaultAPI.connection_changed.connect(hud.set_connection)
	VaultAPI.system_updated.connect(_on_system)
	VaultAPI.world_changed.connect(func(): map.refresh_world())
	VaultAPI.resources_updated.connect(func(info):
		hud.set_load(info)
		load_panel.show_info(info))
	hud.set_connection(false)


func _close_panels(except: Control) -> void:
	for p in [ops, editor, quests, accounts, focus_panel, files_panel, god_panel, villages_panel, command, interior]:
		if p != except:
			p.visible = false


var _god_pending := false


func _refresh_god() -> void:
	# many small changes arrive together: ask once a second at most
	if _god_pending:
		return
	_god_pending = true
	get_tree().create_timer(1.0).timeout.connect(func():
		_god_pending = false
		VaultAPI.request_json(HTTPClient.METHOD_GET, "/api/god", func(code, data):
			if code == 200 and data is Dictionary:
				hud.set_god(data)
				_apply_badges(data)))


## Bless (reward, costs 5 Favor) or rebuke (chores instead of idea talks for a few hours). The villager
## remembers the reason, so say what it was for.
func _judge(cid: String, act: String) -> void:
	var name_ := str(profiles.get(cid, {}).get("name", cid))
	var dlg := ConfirmationDialog.new()
	dlg.title = ("Bless " if act == "bless" else "Rebuke ") + name_
	var vb := VBoxContainer.new()
	var hint := Label.new()
	hint.text = ("What are you rewarding? (they'll remember it and do more of it; costs 5 Favor)" if act == "bless"
		else "What did they do wrong? (they'll remember it; chores instead of idea talks for a few hours)")
	hint.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	hint.custom_minimum_size = Vector2(420, 0)
	vb.add_child(hint)
	var edit := LineEdit.new()
	edit.placeholder_text = "e.g. great research on niches" if act == "bless" else "e.g. kept repeating old ideas"
	vb.add_child(edit)
	dlg.add_child(vb)
	dlg.ok_button_text = "Bless" if act == "bless" else "Rebuke"
	add_child(dlg)
	dlg.popup_centered(Vector2i(460, 160))
	edit.grab_focus()
	dlg.confirmed.connect(func():
		VaultAPI.request_json(HTTPClient.METHOD_POST, "/api/god/%s/%s" % [act, cid], func(code, data):
			if code == 200:
				hud.toast(("✦ Blessed " if act == "bless" else "Rebuked ") + name_, Color("#ffd35a"), 6.0)
				_refresh_god()
			elif data is Dictionary:
				hud.toast(str(data.get("error", "Couldn't do that.")), Color("#ff8a7a"), 6.0), JSON.stringify({"reason": edit.text}))
		dlg.queue_free())
	dlg.canceled.connect(dlg.queue_free)


func _apply_creatures(d: Dictionary) -> void:
	var seen := {}
	for c in d.get("creatures", []):
		var id := str(c.get("id"))
		seen[id] = true
		if not pets.has(id):
			var n = CreatureNode.new()
			n.setup(c)
			people.add_child(n)
			pets[id] = n
			var f = residents.get(str(c.get("finder")))
			if f:
				n.position = f.position
		pets[id].follow = residents.get(str(c.get("finder")))
	for id in pets.keys():
		if not seen.has(id):
			pets[id].queue_free()
			pets.erase(id)


func _apply_badges(d: Dictionary) -> void:
	_apply_creatures(d)
	var badges: Dictionary = d.get("badges", {})
	for cid in residents:
		residents[cid].set_badge(str(badges.get(cid, "")))


## New land explored or a new building finished: reload the map (the picture and the places).
func _reload_map() -> void:
	VaultAPI.request_json(HTTPClient.METHOD_GET, "/api/state", func(code, data):
		if code == 200 and data is Dictionary and data.has("layout"):
			layout = data["layout"]
			sky.set_lights(layout, map.T)
			if avatar:
				avatar.walk = layout.get("walk", [])
			map.build(layout)
			cam.bounds = map.bounds)


func _open_editor(cid: String) -> void:
	hud.hide_info()
	_close_panels(editor)
	editor.open(cid)


# ---------------------------------------------------------------- backend data
func _on_state(state: Dictionary) -> void:
	layout = state.get("layout", {})
	var vi: Dictionary = state.get("village_info", {})
	var slug := str(vi.get("slug", "home"))
	if built and slug != village_slug:        # switched to another village: new map, new people
		built = false
		for id in pets.keys():
			pets[id].queue_free()
		pets.clear()
		if avatar:
			_toggle_walk()
	village_slug = slug
	hud.set_village(str(vi.get("name", "The Village")))
	if layout.has("rooms"):
		sky.bounds = Rect2(0, 0, float(layout.get("width", 100)) * map.T, float(layout.get("height", 70)) * map.T)
		sky.set_lights(layout, map.T)
	if not built and layout.has("rooms"):
		map.build(layout)
		cam.overview(map.bounds)
		cam.snap()
		built = true
	var seen := {}
	for p in state.get("characters", []):
		var cid := str(p["id"])
		seen[cid] = true
		profiles[cid] = p
		if residents.has(cid):
			residents[cid].update_profile(p)
		else:
			var r = Villager.new()
			people.add_child(r)
			r.setup(p, map)
			residents[cid] = r
	for cid in residents.keys():
		if not seen.has(cid):
			residents[cid].queue_free()
			residents.erase(cid)
			profiles.erase(cid)
	var npcs: Array = state.get("npcs", [])
	for cid in residents:
		residents[cid].set_npc(npcs.has(cid))
	_apply_snapshot({"clock": state.get("clock", {}), "paused": state.get("paused", false), "sky": state.get("sky", {}),
		"occupancy": state.get("occupancy", {}), "characters": state.get("runtime", [])}, true)
	editor.refresh_profiles()
	ops.fill_people()
	quests.refresh()
	_refresh_god()
	VaultAPI.request_json(HTTPClient.METHOD_GET, "/api/resources", func(code, data):
		if code == 200 and data is Dictionary:
			hud.set_load(data)
			load_panel.show_info(data))


func _on_tick(snap: Dictionary) -> void:
	if built:
		_apply_snapshot(snap, false)


func _apply_snapshot(snap: Dictionary, first: bool) -> void:
	last_snapshot = snap
	var now := Time.get_ticks_msec() / 1000.0
	var clock: Dictionary = snap.get("clock", {})
	var sk: Dictionary = snap.get("sky", {})
	sky.set_sky(sk, clock)
	if _shot.has("hour"):            # screenshots: show a chosen time and weather
		sky.minute = float(_shot["hour"]) * 60.0
	if _shot.has("weather"):
		sky.weather = str(_shot["weather"])
	var wx := {"clear": "☀", "cloudy": "☁", "rain": "☂", "storm": "⚡", "snow": "❄", "fog": "≋"}
	var label := str(clock.get("label", ""))
	if not sk.is_empty():
		label += "  %s %s, %s" % [wx.get(str(sk.get("kind")), ""), str(sk.get("label", "")), str(sk.get("season", "")).capitalize()]
	hud.set_clock(label, bool(snap.get("paused", false)))
	if snap.has("village"):
		map.village = snap["village"]
	var occ := {}
	var inside_rows := []
	var act_i := 0
	for rt in snap.get("characters", []):
		var cid := str(rt["id"])
		if _shot.has("acts") and rt.get("inside") == null:     # screenshots: everyone busy with something
			var acts: Array = ["chop_tree", "fish", "water_trees", "read", "mine", "sweep_square", "harvest",
				"build", "cook", "watch_clouds", "festival", "feed_birds", "plant_crops", "money_ideas"]
			rt["act"] = acts[act_i % acts.size()]
			rt["state"] = "idle"
			rt["bubble"] = null
			if not _shot_pins.has(cid):
				_shot_pins[cid] = [rt["x"], rt["y"]]
			rt["x"] = _shot_pins[cid][0]
			rt["y"] = _shot_pins[cid][1]
			act_i += 1
		if residents.has(cid):
			residents[cid].set_runtime(rt, now, first)
		var ins = rt.get("inside")
		if ins != null:
			occ[str(ins)] = int(occ.get(str(ins), 0)) + 1
			if interior.visible and str(ins) == str(interior.building.get("id", "")):
				inside_rows.append({"cid": cid, "name": str(profiles.get(cid, {}).get("name", cid)),
					"activity": str(rt.get("activity", "")),
					"tex": residents[cid].sprite.texture if residents.has(cid) else null})
	map.occupancy = occ
	map.queue_redraw()
	if interior.visible:
		interior.update_people(inside_rows)
	# only the newest speaker of each conversation pair shows a bubble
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


func _on_event(ev: Dictionary) -> void:
	var ty := str(ev.get("type", ""))
	var imp := int(ev.get("importance", 1))
	if ty == "announcement":
		hud.toast("Announcement: " + str(ev.get("summary", "")), Color("#ffd35a"), 14.0)
	elif ty == "god" and imp >= 3:
		hud.toast("✦ " + str(ev.get("summary", "")).left(180), Color("#c9a8ff"), 10.0)
	if ty == "quest" and imp >= 4:
		hud.toast("💡 " + str(ev.get("summary", "")), Color("#ffd35a"), 12.0)
	elif ty == "resources" and imp >= 4:
		hud.toast("⚠ " + str(ev.get("summary", "")), Color("#ffa24a"), 12.0)
	elif ty == "mission" and imp >= 4 and str(ev.get("summary", "")).begins_with("MISSION COMPLETE"):
		hud.toast("✓ " + str(ev.get("summary", "")).left(160), Color("#6fdc7a"), 10.0)
	if ty == "conversation" and not selected.is_empty():
		_recent_convs.clear()


func _on_system(info: Dictionary) -> void:
	system_info = info
	hud.set_system(info)
	var o: Dictionary = info.get("ollama", {})
	map.set_server_status(o.get("reachable"), (info.get("inference", {}).get("active", []) as Array).size())


func _on_pause() -> void:
	VaultAPI.control("resume" if bool(last_snapshot.get("paused", false)) else "pause")


func _process(delta: float) -> void:
	if _shot.has("shot"):
		_screenshot_check()
	if avatar:
		avatar.step(delta, cam._typing() or chat.visible)
		cam.follow_point(avatar.position)
		var best := ""
		var best_d := 34.0
		for cid in residents:
			var d: float = residents[cid].position.distance_to(avatar.position)
			if d < best_d:
				best_d = d
				best = cid
		avatar.set_near(best, str(profiles.get(best, {}).get("name", "")).get_slice(" ", 0) if best != "" else "")


## Walk mode: The GOD's avatar appears in the Town Square. WASD / arrows walk; E talks to whoever is close.
func _toggle_walk() -> void:
	if avatar:
		avatar.queue_free()
		avatar = null
		cam.follow = false
		hud.set_walking(false)
		chat.close_chat()
		return
	avatar = Avatar.new()
	avatar.walk = layout.get("walk", [])
	avatar.T = map.T
	avatar.map = map
	avatar.chop.connect(_chop_tree)
	var start: Vector2 = map.rooms.get("comms", {}).get("center", map.bounds.get_center())
	avatar.position = start
	people.add_child(avatar)
	cam.follow = true
	cam.focus(start, 260.0)
	hud.set_walking(true)


## The GOD's third axe hit: the tree comes down (the backend gives the village the wood).
func _chop_tree(tile: Vector2i) -> void:
	var painted := false
	for t in layout.get("trees", []):
		if int(t[0]) == tile.x and int(t[1]) == tile.y:
			painted = true
	var away := 1.0 if (tile.x + 0.5) * map.T >= avatar.position.x else -1.0
	map.fell_tree(tile.x, tile.y, map.tree_sprite_at(tile.x, tile.y), away)
	if painted:
		map.cover_tree(tile.x, tile.y)
	VaultAPI.request_json(HTTPClient.METHOD_POST, "/api/world/chop", func(code, data):
		var at := Vector2((tile.x + 0.5) * map.T, tile.y * map.T)
		if code == 200 and data is Dictionary:
			_float_text(at, "+%d wood" % int(data.get("wood", 0)))
			map.refresh_world()
		else:
			map.covers.clear()
			_float_text(at, str(data.get("error", "Couldn't chop it")) if data is Dictionary else "Couldn't chop it")
		, JSON.stringify({"x": tile.x, "y": tile.y}))


## A short message that floats up from a spot in the world and fades ("+3 wood").
func _float_text(at: Vector2, text: String) -> void:
	var l := Label.new()
	l.text = text
	l.z_index = 80
	l.add_theme_font_size_override("font_size", 9)
	l.add_theme_color_override("font_color", Color("#ffe27a"))
	l.add_theme_color_override("font_outline_color", Color(0, 0, 0, 0.85))
	l.add_theme_constant_override("outline_size", 3)
	people.add_child(l)
	l.position = at - Vector2(l.get_minimum_size().x / 2.0, 10)
	var tw := l.create_tween()
	tw.tween_property(l, "position:y", l.position.y - 18.0, 1.4)
	tw.parallel().tween_property(l, "modulate:a", 0.0, 0.6).set_delay(0.8)
	tw.tween_callback(l.queue_free)


## Keep the laptop cool: a pixel village looks the same at 30 frames a second, and when the window is in the
## background or minimized it only needs a few.
func _notification(what: int) -> void:
	match what:
		NOTIFICATION_APPLICATION_FOCUS_OUT, NOTIFICATION_WM_WINDOW_FOCUS_OUT:
			Engine.max_fps = 6
		NOTIFICATION_APPLICATION_FOCUS_IN, NOTIFICATION_WM_WINDOW_FOCUS_IN:
			Engine.max_fps = 30
		NOTIFICATION_APPLICATION_PAUSED:
			Engine.max_fps = 2


func _talk_to(cid: String) -> void:
	_close_panels(null)
	chat.owner_name = str(hud.owner_name) if hud.owner_name != "" else "The GOD"
	chat.open_chat(cid, str(profiles.get(cid, {}).get("name", cid)))


# ---------------------------------------------------------------- selection
func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventMouseButton and event.pressed and event.button_index == MOUSE_BUTTON_LEFT:
		var now := Time.get_ticks_msec() / 1000.0
		var hit := _pick(get_global_mouse_position())
		var double := now - _last_click < 0.35 and hit == _last_hit
		_last_click = now
		_last_hit = hit
		if double and hit.get("kind", "") == "character":
			_open_editor(str(hit["id"]))
			return
		if double and hit.get("kind", "") == "room":
			cam.focus(map.rooms[hit["id"]]["center"], float(map.rooms[hit["id"]]["width"]) * 1.6)
		_select(hit)
	elif event is InputEventKey and event.pressed and avatar and (event as InputEventKey).keycode == KEY_E \
			and not cam._typing() and avatar.near_id != "":
		_talk_to(avatar.near_id)
		get_viewport().set_input_as_handled()
		return
	elif event is InputEventKey and event.pressed and not (event as InputEventKey).echo and avatar \
			and (event as InputEventKey).keycode == KEY_F and not cam._typing() and not chat.visible:
		if avatar.swing():
			get_viewport().set_input_as_handled()
		return
	elif event is InputEventKey and event.pressed:
		var k := (event as InputEventKey).keycode
		var ctrl := (event as InputEventKey).ctrl_pressed or (event as InputEventKey).meta_pressed
		if ctrl and k in [KEY_EQUAL, KEY_PLUS, KEY_KP_ADD]:
			_set_ui_scale(ui_scale + 0.25, true)
		elif ctrl and k in [KEY_MINUS, KEY_KP_SUBTRACT]:
			_set_ui_scale(ui_scale - 0.25, true)
		elif ctrl and k in [KEY_0, KEY_KP_0]:
			_set_ui_scale(_auto_ui_scale(), true, true)
		elif k == KEY_HOME:
			cam.overview(map.bounds)
		elif k == KEY_N and not cam._typing():
			map.show_names = not map.show_names
			map.queue_redraw()


func _pick(p: Vector2) -> Dictionary:
	var best := ""
	var best_d := 1e9
	for cid in residents:
		var r: Node2D = residents[cid]
		if Rect2(r.position + Vector2(-8, -24), Vector2(16, 26)).has_point(p):
			var d := p.distance_to(r.position + Vector2(0, -10))
			if d < best_d:
				best_d = d
				best = cid
	if best != "":
		return {"kind": "character", "id": best}
	var b: Dictionary = map.building_at(p)
	if not b.is_empty():
		return {"kind": "building", "id": str(b["id"]), "data": b}
	var rid: String = map.room_at(p)
	return {"kind": "room", "id": rid} if rid != "" else {}


func _select(target: Dictionary) -> void:
	selected = target
	for cid in residents:
		residents[cid].selected = target.get("kind", "") == "character" and target.get("id", "") == cid
	if target.is_empty():
		hud.hide_info()
		return
	if target.get("kind") == "building":
		_close_panels(null)
		hud.hide_info()
		interior.open(target["data"])
		_apply_snapshot(last_snapshot, false)
		return
	if target.get("kind") == "character":
		var cid := str(target["id"])
		var acts := [["Talk", func(): _talk_to(cid)], ["Edit", func(): _open_editor(cid)], ["Chat history", func(): ops.show_between(cid)]]
		if not bool(profiles.get(cid, {}).get("is_overseer", false)):
			acts.append(["✦ Bless", func(): _judge(cid, "bless")])
			acts.append(["Rebuke", func(): _judge(cid, "rebuke")])
			acts.append(["Send to...", func(): villages_panel.send_envoy(cid, str(profiles.get(cid, {}).get("name", cid)), self)])
		hud.set_info_actions(acts)
		_load_recent(cid)
	else:
		hud.set_info_actions([])
	_refresh_info()


func _load_recent(cid: String) -> void:
	VaultAPI.request_json(HTTPClient.METHOD_GET, "/api/conversations?limit=5&character=" + cid, func(code, data):
		if code == 200 and data is Array:
			_recent_convs[cid] = data
			_refresh_info())


func _refresh_info() -> void:
	var kind := str(selected.get("kind", ""))
	var id := str(selected.get("id", ""))
	if kind == "character" and profiles.has(id) and residents.has(id):
		var p: Dictionary = profiles[id]
		var rt: Dictionary = residents[id].runtime
		var role := "Overseer" if p.get("is_overseer", false) else str(p.get("role", "")).capitalize()
		var t := "[font_size=22][color=#ffd35a][b]%s[/b][/color][/font_size]\n" % p["name"]
		t += "[color=#9c917a]%s · brain: %s[/color]\n\n" % [role, str(p["model"]) if p.get("model") else "village default"]
		t += "[b]Now:[/b] %s\n" % rt.get("activity", "")
		t += "[b]Where:[/b] %s\n" % _room_name(rt.get("room_id"))
		t += "[b]Energy:[/b] %d%%\n\n" % int(float(rt.get("energy", 0)) * 100)
		t += "%s\n" % p.get("personality", "")
		var recent: Array = _recent_convs.get(id, [])
		if not recent.is_empty():
			t += "\n[b]Recent conversations[/b]\n"
			for c in recent:
				var other := ""
				for x in c["participants"]:
					if str(x) != id:
						other = str(profiles.get(str(x), {}).get("name", x)).get_slice(" ", 0)
				t += "[color=#9c917a]%s[/color] with %s: %s\n" % [str(c["started_at"]).substr(11, 5), other, str(c["topic"]).left(46)]
		hud.show_info(t)
	elif kind == "room" and map.rooms.has(id):
		var room: Dictionary = map.rooms[id]["data"]
		var occ: Array = last_snapshot.get("occupancy", {}).get(id, [])
		var t := "[font_size=22][color=#ffd35a][b]%s[/b][/color][/font_size]\n" % room["name"]
		t += "[color=#9c917a]%s[/color]\n\n[b]Here now (%d)[/b]\n" % [room["purpose"], occ.size()]
		for cid in occ:
			if residents.has(cid):
				t += "• %s — %s\n" % [profiles[cid]["name"], residents[cid].runtime.get("activity", "")]
		if occ.is_empty():
			t += "[color=#9c917a]Nobody right now.[/color]\n"
		var v: Dictionary = map.village
		if id == "cafeteria":
			t += "\nMeals ready: %d · Vegetables in store: %d\n" % [int(v.get("meals", 0)), int(v.get("produce", 0))]
		if id == "pond":
			t += "\nFish caught so far: %d\n" % int(v.get("fish", 0))
		if id in ["orchard", "garden", "comms"]:
			var n := 0
			for o in map.objects:
				if str(o["location_id"]) == id:
					n += 1
			t += "\nPlanted here so far: %d\n" % n
		if id == "server" and not system_info.is_empty():
			var o: Dictionary = system_info.get("ollama", {})
			var inf: Dictionary = system_info.get("inference", {})
			t += "\n[b]AI (Ollama):[/b] %s\n" % ("online" if o.get("reachable") == true else "offline")
			t += "[b]AI jobs:[/b] %d running / %d max, %d waiting\n" % [(inf.get("active", []) as Array).size(), int(inf.get("max_concurrent", 2)), int(inf.get("queued", 0))]
		hud.show_info(t)
	else:
		hud.hide_info()


func _room_name(rid) -> String:
	if rid == null:
		return "Out and about"
	if map.rooms.has(str(rid)):
		return str(map.rooms[str(rid)]["data"]["name"])
	return str(rid)


# ---------------------------------------------------------------- automated screenshots (testing)
func _screenshot_check() -> void:
	var t := Time.get_ticks_msec() / 1000.0 - _started
	var delay := float(_shot.get("shot-delay", "8"))
	if not _shot_prepared and built and t > delay * 0.5:
		_shot_prepared = true
		if _shot.has("select"):
			_select({"kind": "character", "id": _shot["select"]})
		if _shot.has("ops"):
			ops.show_tab(_shot["ops"])
		if _shot.has("between"):
			var ab: PackedStringArray = str(_shot["between"]).split(",")
			ops.show_between(ab[0], ab[1] if ab.size() > 1 else "")
		if _shot.has("edit"):
			_open_editor(_shot["edit"])
		if _shot.get("panel", "") == "quests":
			quests.open()
		if _shot.get("panel", "") == "files":
			files_panel.open()
		if _shot.get("panel", "") == "focus":
			focus_panel.open()
		if _shot.get("panel", "") == "accounts":
			accounts.open()
		if _shot.has("walk") or _shot.has("chop"):
			_toggle_walk()
		if _shot.has("chop") and avatar:     # stand below the nearest choppable tree and keep swinging
			var best := Vector2i(-1, -1)
			var bd := 1e9
			for tt in map.choppable_trees():
				var c := Vector2((tt.x - 0.4) * map.T, (tt.y + 1.0) * map.T)
				if avatar.can_walk(c) and c.distance_to(avatar.position) < bd:
					bd = c.distance_to(avatar.position)
					best = tt
			if best.x >= 0:
				avatar.position = Vector2((best.x - 0.4) * map.T, (best.y + 1.0) * map.T)
				cam.focus(avatar.position, 160.0)
				for i in int(_shot.get("chop", "1")):
					get_tree().create_timer(delay * 0.3 + i * 0.45).timeout.connect(func(): avatar.swing())
		if _shot.has("talk"):
			_talk_to(str(_shot["talk"]))
		if _shot.has("inside"):
			for b in layout.get("buildings", []):
				if str(b["id"]) == str(_shot["inside"]):
					_select({"kind": "building", "id": str(b["id"]), "data": b})
		if _shot.get("panel", "") == "command":
			command.open()
		if _shot.get("panel", "") == "villages":
			villages_panel.open()
		if _shot.get("panel", "") == "god":
			god_panel.open()
		if _shot.get("panel", "") == "load":
			load_panel.visible = true
		if _shot.has("focus") and map.rooms.has(_shot["focus"]):
			cam.focus(map.rooms[_shot["focus"]]["center"], float(map.rooms[_shot["focus"]]["width"]) * 1.6)
		if _shot.has("zoom"):
			cam.step = int(_shot["zoom"])
			cam._zoom_target = cam.STEPS[cam.step]
	if t > delay:
		var img := get_viewport().get_texture().get_image()
		img.save_png(_shot["shot"])
		print("SCREENSHOT_SAVED ", _shot["shot"], " built=", built, " residents=", residents.size(), " connected=", VaultAPI.connected)
		get_tree().quit()


# ---------------------------------------------------------------- screen size (HiDPI)
const SETTINGS_FILE := "user://display.cfg"
var ui_scale := 1.0


## Sharp, high-resolution screens (a Retina MacBook running Ubuntu, 4K monitors) make everything tiny
## unless it's scaled up. Pick a size from the screen, and let the owner change it: Ctrl + / Ctrl - /
## Ctrl 0 (back to automatic). The choice is remembered.
func _auto_ui_scale() -> float:
	var screen := DisplayServer.window_get_current_screen()
	var os_scale := DisplayServer.screen_get_scale(screen)
	var size := DisplayServer.screen_get_size(screen)
	var dpi := DisplayServer.screen_get_dpi(screen)
	var by_size := 1.0
	if size.y >= 1700:
		by_size = 2.0
	elif size.y >= 1400:
		by_size = 1.5
	elif size.y >= 1200:
		by_size = 1.25
	var by_dpi := 1.0
	if dpi >= 180:
		by_dpi = 2.0
	elif dpi >= 140:
		by_dpi = 1.5
	# On macOS the system already scales the window (os_scale 2 on Retina): nothing extra needed there.
	if OS.get_name() == "macOS":
		return 1.0
	var want := maxf(os_scale, maxf(by_size, by_dpi))
	# keep at least 1600 points of width so the top bar and panels still fit side by side
	var fit_width := floorf(float(size.x) / 1600.0 * 4.0) / 4.0
	return clampf(minf(want, fit_width), 1.0, 3.0)


func _init_ui_scale() -> void:
	var s := _auto_ui_scale()
	var cfg := ConfigFile.new()
	if cfg.load(SETTINGS_FILE) == OK and not bool(cfg.get_value("display", "auto", true)):
		s = float(cfg.get_value("display", "ui_scale", s))
	if _shot.has("ui-scale"):
		s = float(_shot["ui-scale"])
	_set_ui_scale(s, false)
	if s > 1.0 and not _shot.has("shot"):
		# a 1600x900 window is small on a sharp screen too: fill the screen instead
		get_window().mode = Window.MODE_MAXIMIZED


func _set_ui_scale(s: float, save: bool, auto := false) -> void:
	ui_scale = clampf(snappedf(s, 0.25), 0.75, 3.0)
	get_window().content_scale_factor = ui_scale
	if save:
		var cfg := ConfigFile.new()
		cfg.set_value("display", "ui_scale", ui_scale)
		cfg.set_value("display", "auto", auto)
		cfg.save(SETTINGS_FILE)
		if hud:
			hud.toast("Screen size %d%%  (Ctrl + / Ctrl - to change, Ctrl 0 = automatic)" % int(ui_scale * 100),
				Color("#ffd35a"), 4.0)
