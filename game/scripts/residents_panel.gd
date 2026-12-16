extends PanelContainer
## Residents editor: pick a resident, then change
##   Brain       - which AI thinks for them (provider + model), download recommended models, hear a test line
##   Personality - specialty, personality, how they speak, interests, backstory
##   Look        - a ready-made preset, then swap single parts (skin, hair, outfit, hat...)
## Nothing is saved until "Save changes". Everything goes through the Vault backend, which validates it.

const AMBER := "#ffd35a"
const MUTED := "#9c917a"
const PART_ORDER := ["skin", "hair", "hair_color", "beard", "glasses", "hat", "hat_color", "outfit", "outfit_color",
	"pants_color", "shoes_color"]
const NEW_ROLES := ["researcher", "archivist", "engineer", "inspector"]

var profiles: Dictionary = {}           # shared with main.gd: id -> profile
var catalog: Dictionary = {}
var current := ""                        # selected resident id
var draft: Dictionary = {}               # edited copy of the profile
var dirty := false

var roster: VBoxContainer
var title: Label
var portrait: Control
var name_edit: LineEdit
var provider_pick: OptionButton
var model_pick: OptionButton
var model_info: RichTextLabel
var cpu_check: CheckBox
var all_btn: Button
var _cpu_updating := false
var download_btn: Button
var download_bar: ProgressBar
var test_btn: Button
var test_out: RichTextLabel
var specialty: LineEdit
var personality: TextEdit
var speech: TextEdit
var interests: LineEdit
var backstory: TextEdit
var part_picks: Dictionary = {}          # part -> OptionButton
var preset_grid: GridContainer
var parts_grid: GridContainer
var looks: Dictionary = {}               # from /api/art/looks: parts, labels, presets
var portrait_tex: TextureRect
var _portrait_sheet: Texture2D
var _portrait_frame := 0.0
var _preview_seq := 0
var save_btn: Button
var status: Label
var remove_btn: Button
var confirm: ConfirmationDialog
var new_dialog: ConfirmationDialog
var new_name: LineEdit
var new_role: OptionButton
var new_warn: Label
var _pending_download := ""
var _model_items: Array = []             # index -> model name ("" = Vault default)
var _poll_at := 0.0


func _ready() -> void:
	anchor_left = 1.0
	anchor_right = 1.0
	anchor_bottom = 1.0
	offset_left = -800
	offset_right = -12
	offset_top = 58
	offset_bottom = -40
	visible = false
	var root := HBoxContainer.new()
	root.add_theme_constant_override("separation", 10)
	add_child(root)

	# ---- left: the roster
	var left := VBoxContainer.new()
	left.custom_minimum_size.x = 200
	root.add_child(left)
	var h := Label.new()
	h.text = "RESIDENTS"
	h.add_theme_color_override("font_color", Color(AMBER))
	left.add_child(h)
	var rs := ScrollContainer.new()
	rs.size_flags_vertical = Control.SIZE_EXPAND_FILL
	rs.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	left.add_child(rs)
	roster = VBoxContainer.new()
	roster.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	rs.add_child(roster)
	var add := Button.new()
	add.text = "+ New resident"
	add.pressed.connect(_open_new)
	left.add_child(add)

	# ---- right: the editor
	var right := VBoxContainer.new()
	right.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	root.add_child(right)
	var top := HBoxContainer.new()
	right.add_child(top)
	title = Label.new()
	title.add_theme_font_size_override("font_size", 20)
	title.add_theme_color_override("font_color", Color(AMBER))
	title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	top.add_child(title)
	var close := Button.new()
	close.text = "Close ✕"
	close.pressed.connect(func(): visible = false)
	top.add_child(close)

	var scroll := ScrollContainer.new()
	scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	right.add_child(scroll)
	var body := VBoxContainer.new()
	body.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	body.add_theme_constant_override("separation", 6)
	scroll.add_child(body)

	var head := HBoxContainer.new()
	body.add_child(head)
	portrait = PanelContainer.new()
	portrait.custom_minimum_size = Vector2(84, 112)
	head.add_child(portrait)
	portrait_tex = TextureRect.new()
	portrait_tex.texture_filter = CanvasItem.TEXTURE_FILTER_NEAREST
	portrait_tex.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	portrait_tex.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_CENTERED
	portrait_tex.custom_minimum_size = Vector2(72, 108)
	portrait.add_child(portrait_tex)
	var nv := VBoxContainer.new()
	nv.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	head.add_child(nv)
	nv.add_child(_small("Name"))
	name_edit = LineEdit.new()
	name_edit.custom_minimum_size.x = 120
	name_edit.text_changed.connect(func(t): _put("name", t))
	nv.add_child(name_edit)
	status = Label.new()
	status.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	status.add_theme_color_override("font_color", Color(MUTED))
	nv.add_child(status)

	# Brain
	body.add_child(_section("BRAIN  ·  which AI thinks for this resident"))
	var brow := HBoxContainer.new()
	body.add_child(brow)
	provider_pick = OptionButton.new()
	provider_pick.custom_minimum_size.x = 170
	provider_pick.clip_text = true
	provider_pick.fit_to_longest_item = false
	provider_pick.item_selected.connect(_on_provider)
	brow.add_child(provider_pick)
	model_pick = OptionButton.new()
	model_pick.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	model_pick.clip_text = true
	model_pick.fit_to_longest_item = false
	model_pick.custom_minimum_size.x = 200
	model_pick.item_selected.connect(_on_model)
	brow.add_child(model_pick)
	model_info = _rich()
	body.add_child(model_info)
	cpu_check = CheckBox.new()
	cpu_check.text = "Run this model on the processor (keeps the graphics card for the others)"
	cpu_check.tooltip_text = "For one big model (like the Overseer's) next to small ones: it answers slower, but the PC doesn't have to swap models in and out of the graphics card. Applies to everyone who uses this model."
	cpu_check.toggled.connect(_on_cpu_toggled)
	body.add_child(cpu_check)
	all_btn = Button.new()
	all_btn.text = "Give this model to every resident"
	all_btn.tooltip_text = "Everyone except the Overseer thinks with this model (one model on the graphics card = no swapping). Residents on Claude keep Claude."
	all_btn.pressed.connect(_assign_all)
	body.add_child(all_btn)
	var drow := HBoxContainer.new()
	body.add_child(drow)
	download_btn = Button.new()
	download_btn.text = "Download this model"
	download_btn.visible = false
	download_btn.pressed.connect(_ask_download)
	drow.add_child(download_btn)
	download_bar = ProgressBar.new()
	download_bar.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	download_bar.visible = false
	drow.add_child(download_bar)
	var trow := HBoxContainer.new()
	body.add_child(trow)
	test_btn = Button.new()
	test_btn.text = "▶ Test: hear them talk"
	test_btn.tooltip_text = "Asks this resident for one line with the chosen model (not saved)"
	test_btn.pressed.connect(_test)
	trow.add_child(test_btn)
	test_out = _rich()
	body.add_child(test_out)

	# Personality
	body.add_child(_section("PERSONALITY"))
	body.add_child(_small("Specialty"))
	specialty = LineEdit.new()
	specialty.text_changed.connect(func(t): _put("specialty", t))
	body.add_child(specialty)
	body.add_child(_small("Personality"))
	personality = _text(60)
	personality.text_changed.connect(func(): _put("personality", personality.text))
	body.add_child(personality)
	body.add_child(_small("How they talk"))
	speech = _text(50)
	speech.text_changed.connect(func(): _put("communication_style", speech.text))
	body.add_child(speech)
	body.add_child(_small("Interests (comma separated)"))
	interests = LineEdit.new()
	interests.text_changed.connect(func(t): _put("interests", _split(t)))
	body.add_child(interests)
	body.add_child(_small("Backstory"))
	backstory = _text(50)
	backstory.text_changed.connect(func(): _put("backstory", backstory.text))
	body.add_child(backstory)

	# Look
	body.add_child(_section("LOOK"))
	body.add_child(_small("Start from a preset, then change any part:"))
	preset_grid = GridContainer.new()
	preset_grid.columns = 6
	body.add_child(preset_grid)
	parts_grid = GridContainer.new()
	parts_grid.columns = 4
	body.add_child(parts_grid)
	VaultAPI.request_json(HTTPClient.METHOD_GET, "/api/art/looks", func(code, data):
		if code == 200 and data is Dictionary:
			looks = data
			_build_look_controls())

	# footer
	var foot := HBoxContainer.new()
	right.add_child(foot)
	save_btn = Button.new()
	save_btn.text = "Save changes"
	save_btn.pressed.connect(_save)
	foot.add_child(save_btn)
	var revert := Button.new()
	revert.text = "Undo changes"
	revert.pressed.connect(func(): _select(current))
	foot.add_child(revert)
	var sp := Control.new()
	sp.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	foot.add_child(sp)
	remove_btn = Button.new()
	remove_btn.text = "Remove resident"
	remove_btn.pressed.connect(func():
		confirm.dialog_text = "Remove %s from the Vault?\nTheir history is kept, but they leave the Vault." % draft.get("name", "")
		confirm.popup_centered())
	foot.add_child(remove_btn)

	confirm = ConfirmationDialog.new()
	confirm.title = "Remove resident"
	confirm.confirmed.connect(_remove)
	add_child(confirm)
	new_dialog = ConfirmationDialog.new()
	new_dialog.title = "New resident"
	var nb := VBoxContainer.new()
	new_name = LineEdit.new()
	new_name.placeholder_text = "Full name, e.g. Nora Quill"
	nb.add_child(new_name)
	new_role = OptionButton.new()
	for r in NEW_ROLES:
		new_role.add_item(r.capitalize())
	nb.add_child(new_role)
	new_warn = Label.new()
	new_warn.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	new_warn.custom_minimum_size.x = 380
	nb.add_child(new_warn)
	new_dialog.add_child(nb)
	new_dialog.confirmed.connect(_create)
	add_child(new_dialog)
	VaultAPI.download_progress.connect(_on_download)


# ------------------------------------------------------------------ open / list
func open(cid: String = "") -> void:
	visible = true
	_load_catalog()
	_build_roster()
	var pick := cid if profiles.has(cid) else (current if profiles.has(current) else _first_id())
	if pick != current or not dirty:
		_select(pick)


func refresh_profiles() -> void:
	if not visible:
		return
	_build_roster()
	if not dirty and profiles.has(current):
		_select(current)


func _first_id() -> String:
	for id in profiles:
		return id
	return ""


func _build_roster() -> void:
	for c in roster.get_children():
		c.queue_free()
	for id in profiles:
		var p: Dictionary = profiles[id]
		var b := Button.new()
		b.alignment = HORIZONTAL_ALIGNMENT_LEFT
		b.expand_icon = false
		_load_icon(b, "/api/art/character/%s.png" % id)
		var brain := str(p.get("model")) if p.get("model") else "default brain"
		b.text = "%s\n%s · %s" % [p["name"], _role(p), brain]
		b.add_theme_font_size_override("font_size", 12)
		b.toggle_mode = true
		b.button_pressed = id == current
		b.pressed.connect(func(): _select(id))
		roster.add_child(b)


func _role(p: Dictionary) -> String:
	return "Overseer" if p.get("is_overseer", false) else str(p.get("role", "")).capitalize()


func _select(cid: String) -> void:
	current = cid
	if not profiles.has(cid):
		return
	draft = (profiles[cid] as Dictionary).duplicate(true)
	draft["appearance"] = resolve_look(draft.get("appearance", {}), cid)
	dirty = false
	title.text = "%s  ·  %s" % [draft["name"], _role(draft)]
	name_edit.text = str(draft["name"])
	specialty.text = str(draft.get("specialty", ""))
	personality.text = str(draft.get("personality", ""))
	speech.text = str(draft.get("communication_style", ""))
	interests.text = ", ".join(PackedStringArray(draft.get("interests", [])))
	backstory.text = str(draft.get("backstory", ""))
	remove_btn.disabled = draft.get("is_overseer", false)
	test_out.text = ""
	dirty = false
	_fill_brain()
	_fill_parts()
	_build_roster()
	_mark()


func _open_new() -> void:
	new_name.text = ""
	new_warn.text = "Checking what your PC can handle…"
	new_warn.add_theme_color_override("font_color", Color(MUTED))
	new_dialog.popup_centered(Vector2i(420, 190))
	VaultAPI.request_json(HTTPClient.METHOD_GET, "/api/resources", func(code, data):
		if code != 200 or not (data is Dictionary):
			new_warn.text = ""
			return
		var m: Dictionary = data.get("metrics", {})
		var n := int(m.get("residents", 0))
		var rec := int(m.get("recommended_residents", 8))
		if n + 1 > rec:
			new_warn.text = "⚠ You'd have %d residents; about %d suit this PC. They all share 2 AI slots, so everyone will wait longer for the AI." % [n + 1, rec]
			new_warn.add_theme_color_override("font_color", Color("#ffa24a"))
		elif str(data.get("level", "ok")) in ["strained", "overloaded"]:
			new_warn.text = "⚠ Your PC is already %s. Adding a resident will slow things down further." % str(data.get("label", "")).to_lower()
			new_warn.add_theme_color_override("font_color", Color("#ffa24a"))
		else:
			new_warn.text = "%d residents now; about %d suit this PC." % [n, rec])


# ------------------------------------------------------------------ brain
func _load_catalog() -> void:
	VaultAPI.request_json(HTTPClient.METHOD_GET, "/api/models", func(code, data):
		if code == 200 and data is Dictionary:
			catalog = data
			_fill_brain()
			_track_downloads())


func _fill_brain() -> void:
	if catalog.is_empty() or draft.is_empty():
		model_info.text = "[color=%s]Loading models…[/color]" % MUTED
		return
	provider_pick.clear()
	var prov := str(draft.get("provider")) if draft.get("provider") else "ollama"
	for p in catalog.get("providers", []):
		provider_pick.add_item(str(p["label"]) + ("" if p["connected"] else "  (not connected yet)"))
		var i := provider_pick.item_count - 1
		provider_pick.set_item_metadata(i, p["id"])
		provider_pick.set_item_disabled(i, not p["connected"])
		provider_pick.set_item_tooltip(i, str(p["note"]))
		if str(p["id"]) == prov:
			provider_pick.select(i)
	model_pick.clear()
	_model_items.clear()
	if prov != "ollama":
		for m in catalog.get("cloud_models", {}).get(prov, []):
			_add_model(str(m["name"]), "☁ %s  ·  %s" % [m["label"], m["name"]])
		for i in model_pick.item_count:
			if str(model_pick.get_item_metadata(i)) == str(draft.get("model", "")):
				model_pick.select(i)
		_show_model_info()
		return
	var defaults: Dictionary = catalog.get("defaults", {})
	var dflt := str(defaults.get("overseer" if draft.get("is_overseer", false) else "worker", "?"))
	_add_model("", "Vault default  (%s)" % dflt)
	var have := []
	for m in catalog.get("recommended", []):
		if m["installed"] == true:
			have.append(m)
	for m in catalog.get("other_installed", []):
		have.append(m)
	if not have.is_empty():
		model_pick.add_separator("On this PC")
	for m in have:
		_add_model(str(m["name"]), "✓ %s  ·  %s" % [m["name"], m.get("label", "")])
	model_pick.add_separator("Recommended downloads")
	for m in catalog.get("recommended", []):
		if m["installed"] != true:
			_add_model(str(m["name"]), "⬇ %s  ·  %s GB  ·  %s" % [m["name"], m["size_gb"], m["label"]])
	var want := str(draft.get("model")) if draft.get("model") else ""
	var found := false
	for i in model_pick.item_count:
		if not model_pick.is_item_separator(i) and str(model_pick.get_item_metadata(i)) == want:
			model_pick.select(i)
			found = true
	if not found and want != "":
		_add_model(want, "%s  (not on this PC)" % want)
		model_pick.select(model_pick.item_count - 1)
	_show_model_info()


func _add_model(name_: String, text: String) -> void:
	model_pick.add_item(text)
	model_pick.set_item_metadata(model_pick.item_count - 1, name_)


func _entry(name_: String) -> Dictionary:
	for m in catalog.get("recommended", []) + catalog.get("other_installed", []):
		if str(m["name"]) == name_:
			return m
	for prov in catalog.get("cloud_models", {}):
		for m in catalog["cloud_models"][prov]:
			if str(m["name"]) == name_:
				var d: Dictionary = (m as Dictionary).duplicate()
				d["installed"] = true
				d["cloud"] = prov
				return d
	return {}


func _show_model_info() -> void:
	var name_ := str(draft.get("model")) if draft.get("model") else ""
	var defaults: Dictionary = catalog.get("defaults", {})
	var effective := name_ if name_ != "" else str(defaults.get("overseer" if draft.get("is_overseer", false) else "worker", ""))
	var m := _entry(effective)
	var t := ""
	if name_ == "":
		t += "Uses the Vault's default brain: [b]%s[/b]. " % effective
	if m.has("cloud"):
		t = "[b]%s[/b]  ·  ☁ runs on Anthropic's servers\n%s\n[color=%s]Billed by Anthropic per request. The village caps Claude requests per day (AI accounts).[/color]" % [
			m.get("label", effective), str(m.get("good_for", "")), MUTED]
		model_info.text = t
		download_btn.visible = false
		cpu_check.visible = false
		all_btn.visible = false
		_mark()
		return
	if m.is_empty():
		t += "[color=%s]%s isn't on this PC.[/color]" % ["#ffb347", effective]
	else:
		var fitc: String = {"good": "#6fdc7a", "tight": "#ffd35a", "too_big": "#ff6a5a"}.get(str(m.get("fit")), MUTED)
		t += "[b]%s[/b]  ·  %s GB  ·  [color=%s]%s[/color]\n%s" % [m.get("label", effective), str(m.get("size_gb", "?")),
			fitc, _fit_text(m), str(m.get("good_for", ""))]
		if m.get("installed") != true:
			t += "\n[color=#ffb347]Not downloaded yet. Download it before saving.[/color]"
	var users: Array = catalog.get("used_by", {}).get(effective, [])
	if not users.is_empty():
		t += "\n[color=%s]Also used by: %s[/color]" % [MUTED, ", ".join(PackedStringArray(users))]
	if catalog.get("vram_gb"):
		t += "\n[color=%s]Your GPU has %s GB. %s[/color]" % [MUTED, str(catalog["vram_gb"]), str(catalog.get("note", ""))]
	model_info.text = t
	_cpu_updating = true
	cpu_check.visible = not m.is_empty() and str(catalog.get("ai_mode", "gpu")) == "gpu"
	cpu_check.button_pressed = catalog.get("cpu_models", []).has(effective)
	_cpu_updating = false
	all_btn.visible = not m.is_empty() and m.get("installed") == true and not draft.get("is_overseer", false)
	var dl: bool = not m.is_empty() and m.get("installed") != true and name_ != ""
	var st = m.get("download")
	download_btn.visible = dl and not (st is Dictionary and st.get("state") == "downloading")
	_mark()


func _assign_all() -> void:
	var defaults: Dictionary = catalog.get("defaults", {})
	var name_ := str(draft.get("model")) if draft.get("model") else str(defaults.get("worker", ""))
	all_btn.disabled = true
	VaultAPI.request_json(HTTPClient.METHOD_POST, "/api/models/assign", func(code, data):
		all_btn.disabled = false
		if code == 200:
			all_btn.text = "Done: every resident uses %s" % name_
			_load_catalog()
		else:
			all_btn.text = "Couldn't change it: %s" % (data.get("error", "?") if data is Dictionary else "?"),
		JSON.stringify({"model": name_, "group": "residents"}))


func _on_cpu_toggled(on: bool) -> void:
	if _cpu_updating:
		return
	var defaults: Dictionary = catalog.get("defaults", {})
	var name_ := str(draft.get("model")) if draft.get("model") else ""
	var effective := name_ if name_ != "" else str(defaults.get("overseer" if draft.get("is_overseer", false) else "worker", ""))
	VaultAPI.request_json(HTTPClient.METHOD_PUT, "/api/models/placement", func(code, data):
		if code == 200 and data is Dictionary:
			catalog["cpu_models"] = data.get("cpu_models", [])
			_show_model_info(), JSON.stringify({"model": effective, "on_processor": on}))


func _fit_text(m: Dictionary) -> String:
	return {"good": "Fits your GPU", "tight": "Tight fit: uses the whole GPU", "too_big": "Too big: runs partly on CPU (slow)"}.get(str(m.get("fit")), "Unknown fit")


func _on_provider(i: int) -> void:
	var prov := str(provider_pick.get_item_metadata(i))
	if prov == "ollama":
		_put("provider", "")
		_put("model", "")
	else:
		var models: Array = catalog.get("cloud_models", {}).get(prov, [])
		if models.is_empty():
			status.text = "That provider isn't connected. Open AI accounts to add a key."
			_fill_brain()
			return
		_put("provider", prov)
		if not str(draft.get("model", "")).begins_with("claude-"):
			_put("model", str(models[0]["name"]))
	_fill_brain()


func _on_model(i: int) -> void:
	var name_ := str(model_pick.get_item_metadata(i))
	_put("model", name_)
	_put("provider", ("anthropic" if name_.begins_with("claude-") else "ollama") if name_ != "" else "")
	_show_model_info()


func _ask_download() -> void:
	var name_ := str(draft.get("model", ""))
	var m := _entry(name_)
	var d := ConfirmationDialog.new()
	d.title = "Download a model"
	d.dialog_text = "Download %s (%s GB) with Ollama?\n\n%s\n\nIt downloads in the background; you can keep using the Vault." % [
		name_, str(m.get("size_gb", "?")), _fit_text(m)]
	d.confirmed.connect(func():
		_pending_download = name_
		VaultAPI.request_json(HTTPClient.METHOD_POST, "/api/models/pull", func(code, data):
			if code == 200:
				status.text = "Downloading %s…" % name_
				_on_download(data)
			else:
				status.text = "Download refused: %s" % (data.get("error", "no answer") if data is Dictionary else "no answer"),
			JSON.stringify({"name": name_, "confirm": true}))
		d.queue_free())
	d.canceled.connect(d.queue_free)
	add_child(d)
	d.popup_centered()


func _on_download(st: Dictionary) -> void:
	var name_ := str(st.get("name", ""))
	for m in catalog.get("recommended", []):
		if str(m["name"]) == name_:
			m["download"] = st
	if name_ != str(draft.get("model", "")):
		_track_downloads()
		return
	download_btn.visible = false
	download_bar.visible = st.get("state") == "downloading"
	download_bar.value = float(st.get("percent", 0))
	if st.get("state") == "done":
		status.text = "%s is downloaded. Press Save to give it to %s." % [name_, draft.get("name", "")]
		_load_catalog()
	elif st.get("state") == "failed":
		status.text = "Download failed: %s" % st.get("error", "")
		download_btn.visible = true


func _track_downloads() -> void:
	for st in catalog.get("downloads", []):
		if st.get("state") == "downloading" and str(st.get("name")) == str(draft.get("model", "")):
			download_bar.visible = true
			download_bar.value = float(st.get("percent", 0))
			download_btn.visible = false


func _process(_d: float) -> void:
	if visible and _portrait_sheet:
		var before := int(_portrait_frame)
		_portrait_frame += _d * 5.0
		if int(_portrait_frame) != before:
			_show_portrait_frame()
	# safety net: if live updates are missed, re-check downloads every few seconds while one is running
	if visible and download_bar.visible and Time.get_ticks_msec() / 1000.0 > _poll_at:
		_poll_at = Time.get_ticks_msec() / 1000.0 + 4.0
		_load_catalog()


func _test() -> void:
	if current == "":
		return
	var body := {}
	if draft.get("model"):
		body = {"provider": str(draft.get("provider")) if draft.get("provider") else "ollama", "model": draft["model"]}
	test_btn.disabled = true
	test_out.text = "[color=%s]Asking %s… (the first answer from a model can take a minute while it loads)[/color]" % [MUTED, draft.get("name", "")]
	VaultAPI.request_json(HTTPClient.METHOD_POST, "/api/characters/%s/test" % current, func(code, data):
		test_btn.disabled = false
		if code == 200 and data is Dictionary:
			test_out.text = "[i]\"%s\"[/i]\n[color=%s]%s · %s s[/color]" % [str(data["line"]), MUTED, data["model"], str(data["seconds"])]
		else:
			test_out.text = "[color=#ff6a5a]%s[/color]" % (data.get("error", "No answer") if data is Dictionary else "No answer from the Vault (timed out)"),
		JSON.stringify(body), 300.0)


# ------------------------------------------------------------------ look
func _build_look_controls() -> void:
	for c in preset_grid.get_children():
		c.queue_free()
	for c in parts_grid.get_children():
		c.queue_free()
	part_picks.clear()
	for pname in looks.get("presets", {}):
		var b := Button.new()
		b.text = str(looks.get("preset_labels", {}).get(pname, pname))
		b.vertical_icon_alignment = VERTICAL_ALIGNMENT_TOP
		b.icon_alignment = HORIZONTAL_ALIGNMENT_CENTER
		b.add_theme_font_size_override("font_size", 11)
		b.custom_minimum_size = Vector2(80, 70)
		b.pressed.connect(_apply_preset.bind(pname))
		preset_grid.add_child(b)
		_load_icon(b, "/api/art/preview.png", JSON.stringify({"appearance": {"preset": pname}}))
	var labels: Dictionary = looks.get("labels", {})
	for part in PART_ORDER:
		if not looks.get("parts", {}).has(part):
			continue
		parts_grid.add_child(_small(str(labels.get(part, part))))
		var prev := Button.new()
		prev.text = "◀"
		prev.pressed.connect(_step_part.bind(part, -1))
		parts_grid.add_child(prev)
		var ob := OptionButton.new()
		ob.custom_minimum_size.x = 150
		for v in looks["parts"][part]:
			ob.add_item(str(v).capitalize())
			ob.set_item_metadata(ob.item_count - 1, str(v))
		ob.item_selected.connect(func(i): _set_part(part, str(ob.get_item_metadata(i))))
		parts_grid.add_child(ob)
		var next := Button.new()
		next.text = "▶"
		next.pressed.connect(_step_part.bind(part, 1))
		parts_grid.add_child(next)
		part_picks[part] = ob
	if not draft.is_empty():
		draft["appearance"] = resolve_look(draft.get("appearance", {}), current)
		_fill_parts()
	_build_roster()


## Same rules as the backend: valid explicit choices win over the preset.
func resolve_look(appearance: Dictionary, cid: String) -> Dictionary:
	var presets: Dictionary = looks.get("presets", {})
	if presets.is_empty():
		return appearance.duplicate()
	var preset := str(appearance.get("preset", ""))
	if not presets.has(preset):
		preset = cid if presets.has(cid) else "farmer"
	var out: Dictionary = (presets[preset] as Dictionary).duplicate()
	out["preset"] = preset
	for part in looks.get("parts", {}):
		var v := str(appearance.get(part, ""))
		if (looks["parts"][part] as Array).has(v):
			out[part] = v
	return out


func _fill_parts() -> void:
	var ap: Dictionary = draft.get("appearance", {})
	for part in part_picks:
		var ob: OptionButton = part_picks[part]
		for i in ob.item_count:
			if str(ob.get_item_metadata(i)) == str(ap.get(part, "")):
				ob.select(i)
	_draw_portrait()


func _apply_preset(pname: String) -> void:
	draft["appearance"] = resolve_look({"preset": pname}, "")
	_dirty()
	_fill_parts()


func _set_part(part: String, value: String) -> void:
	var ap: Dictionary = draft.get("appearance", {})
	ap[part] = value
	draft["appearance"] = ap
	_dirty()
	_draw_portrait()


func _step_part(part: String, d: int) -> void:
	var ob: OptionButton = part_picks[part]
	var i := posmod(ob.selected + d, ob.item_count)
	ob.select(i)
	_set_part(part, str(ob.get_item_metadata(i)))


func _draw_portrait() -> void:
	_preview_seq += 1
	var seq := _preview_seq
	VaultAPI.fetch_texture("/api/art/preview.png", func(tex):
		if tex and seq == _preview_seq:
			_portrait_sheet = tex
			_show_portrait_frame(),
		HTTPClient.METHOD_POST, JSON.stringify({"appearance": draft.get("appearance", {}), "id": current}))


func _show_portrait_frame() -> void:
	if _portrait_sheet == null:
		return
	var at := AtlasTexture.new()
	at.atlas = _portrait_sheet
	var f := int(_portrait_frame) % 16          # walk through the four directions
	at.region = Rect2((f % 4) * 16, (f / 4) * 24, 16, 24)
	portrait_tex.texture = at


## Put frame 0 (facing you) of a sprite sheet on a button.
func _load_icon(b: Button, path: String, body: String = "") -> void:
	var bid := b.get_instance_id()     # the button may be gone (list rebuilt) before the picture arrives
	VaultAPI.fetch_texture(path, func(tex):
		var btn = instance_from_id(bid)
		if tex == null or btn == null or not is_instance_valid(btn):
			return
		var img: Image = tex.get_image().get_region(Rect2i(0, 0, 16, 24))
		img.resize(32, 48, Image.INTERPOLATE_NEAREST)
		(btn as Button).icon = ImageTexture.create_from_image(img),
		HTTPClient.METHOD_POST if body != "" else HTTPClient.METHOD_GET, body)


# ------------------------------------------------------------------ save / create / remove
func _put(key: String, value) -> void:
	if draft.is_empty():
		return
	draft[key] = value
	_dirty()


func _dirty() -> void:
	dirty = true
	_mark()


func _mark() -> void:
	if draft.is_empty():
		return
	var model := str(draft.get("model")) if draft.get("model") else ""
	var m := _entry(model)
	var blocked: bool = model != "" and (m.is_empty() or m.get("installed") != true)
	save_btn.disabled = not dirty or blocked
	if blocked:
		status.text = "Download %s first, or pick a model that's already on this PC." % model
	elif dirty:
		status.text = "Unsaved changes."
	elif status.text == "Unsaved changes." or status.text.begins_with("Download "):
		status.text = ""


func _save() -> void:
	var body := {
		"name": str(draft["name"]).strip_edges(), "specialty": draft.get("specialty", ""),
		"personality": draft.get("personality", ""), "communication_style": draft.get("communication_style", ""),
		"interests": draft.get("interests", []), "backstory": draft.get("backstory", ""),
		"appearance": draft.get("appearance", {}),
		"provider": str(draft.get("provider")) if draft.get("model") else "",
		"model": str(draft.get("model")) if draft.get("model") else "",
	}
	save_btn.disabled = true
	status.text = "Saving…"
	VaultAPI.request_json(HTTPClient.METHOD_PATCH, "/api/characters/" + current, func(code, data):
		if code == 200 and data is Dictionary:
			profiles[current] = data
			dirty = false
			status.text = "Saved. %s will use these settings from their next thought." % data["name"]
			_select(current)
			status.text = "Saved."
			VaultAPI.fetch_state()
		else:
			status.text = "Not saved: %s" % (data.get("error", "no answer") if data is Dictionary else "no answer")
			save_btn.disabled = false,
		JSON.stringify(body))


func _create() -> void:
	var nm := new_name.text.strip_edges()
	if nm == "":
		return
	var role: String = NEW_ROLES[new_role.selected]
	var preset: String = {"researcher": "scholar", "archivist": "elder", "engineer": "tinkerer", "inspector": "farmer"}[role]
	var body := {"name": nm, "role": role, "appearance": resolve_look({"preset": preset}, "")}
	VaultAPI.request_json(HTTPClient.METHOD_POST, "/api/characters", func(code, data):
		if code in [200, 201] and data is Dictionary:
			profiles[str(data["id"])] = data
			_select(str(data["id"]))
			status.text = "%s moved into the Vault. Give them a personality and press Save." % data["name"]
			VaultAPI.fetch_state()
		else:
			status.text = "Couldn't add them: %s" % (data.get("error", "no answer") if data is Dictionary else "no answer"),
		JSON.stringify(body))


func _remove() -> void:
	var cid := current
	VaultAPI.request_json(HTTPClient.METHOD_DELETE, "/api/characters/" + cid, func(code, data):
		if code == 200:
			profiles.erase(cid)
			current = ""
			_select(_first_id())
			status.text = "Removed."
			VaultAPI.fetch_state()
		else:
			status.text = "Not removed: %s" % (data.get("error", "no answer") if data is Dictionary else "no answer"))


# ------------------------------------------------------------------ small helpers
func _section(text: String) -> Control:
	var v := VBoxContainer.new()
	var sep := HSeparator.new()
	v.add_child(sep)
	var l := Label.new()
	l.text = text
	l.add_theme_color_override("font_color", Color(AMBER))
	l.add_theme_font_size_override("font_size", 14)
	v.add_child(l)
	return v


func _small(text: String) -> Label:
	var l := Label.new()
	l.text = text
	l.add_theme_font_size_override("font_size", 12)
	l.add_theme_color_override("font_color", Color(MUTED))
	return l


func _text(h: float) -> TextEdit:
	var t := TextEdit.new()
	t.custom_minimum_size.y = h
	t.wrap_mode = TextEdit.LINE_WRAPPING_BOUNDARY
	return t


func _rich() -> RichTextLabel:
	var r := RichTextLabel.new()
	r.bbcode_enabled = true
	r.fit_content = true
	r.scroll_active = false
	r.add_theme_font_size_override("normal_font_size", 13)
	r.add_theme_font_size_override("bold_font_size", 13)
	r.add_theme_font_size_override("italics_font_size", 14)
	return r


func _split(t: String) -> Array:
	var out := []
	for s in t.split(","):
		if s.strip_edges() != "":
			out.append(s.strip_edges())
	return out
