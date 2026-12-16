extends PanelContainer
## Your villages: switch between them, found a new one (its own theme, mission, residents and files), and
## send residents between villages as envoys carrying ideas.

var list: VBoxContainer
var name_edit: LineEdit
var theme_pick: OptionButton
var purpose_edit: TextEdit
var status: Label
var current := ""
var themes := ["village", "city", "vault"]
signal switching


func _ready() -> void:
	anchor_left = 0.5
	anchor_right = 0.5
	anchor_bottom = 1.0
	offset_left = -360
	offset_right = 360
	offset_top = 58
	offset_bottom = -40
	visible = false
	var vb := VBoxContainer.new()
	vb.add_theme_constant_override("separation", 8)
	add_child(vb)
	var top := HBoxContainer.new()
	vb.add_child(top)
	var h := Label.new()
	h.text = "YOUR VILLAGES"
	h.add_theme_font_size_override("font_size", 20)
	h.add_theme_color_override("font_color", Color("#ffd35a"))
	h.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	top.add_child(h)
	var close := Button.new()
	close.text = "Close ✕"
	close.pressed.connect(func(): visible = false)
	top.add_child(close)
	var hint := Label.new()
	hint.text = "Each village has its own mission, residents, memories, files and map. One runs at a time: switching saves this one and wakes the other up. To send someone to another village, click them on the map and choose \"Send to...\"."
	hint.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	hint.add_theme_color_override("font_color", Color("#9c917a"))
	vb.add_child(hint)
	list = VBoxContainer.new()
	vb.add_child(list)
	var t := Label.new()
	t.text = "Found a new village"
	t.add_theme_font_size_override("font_size", 16)
	t.add_theme_color_override("font_color", Color("#ffd35a"))
	vb.add_child(t)
	name_edit = LineEdit.new()
	name_edit.placeholder_text = "Name, e.g. Neon City"
	vb.add_child(name_edit)
	theme_pick = OptionButton.new()
	for th in ["Village (fields, woods, cottages)", "City (streets, plazas, lamp posts)", "Vault (underground, metal, crystals)"]:
		theme_pick.add_item(th)
	vb.add_child(theme_pick)
	purpose_edit = TextEdit.new()
	purpose_edit.placeholder_text = "Its mission, e.g. Ideas for selling AI services to local shops"
	purpose_edit.custom_minimum_size = Vector2(0, 60)
	purpose_edit.wrap_mode = TextEdit.LINE_WRAPPING_BOUNDARY
	vb.add_child(purpose_edit)
	var b := Button.new()
	b.text = "Found it"
	b.pressed.connect(_create)
	vb.add_child(b)
	status = Label.new()
	status.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	status.add_theme_color_override("font_color", Color("#6fdc7a"))
	vb.add_child(status)


func open() -> void:
	visible = true
	refresh()


func refresh() -> void:
	VaultAPI.request_json(HTTPClient.METHOD_GET, "/api/villages", func(code, data):
		if code != 200 or not (data is Dictionary):
			return
		current = str(data.get("current", ""))
		for c in list.get_children():
			c.queue_free()
		for v in data.get("villages", []):
			var row := HBoxContainer.new()
			var l := Label.new()
			var here: bool = str(v["slug"]) == current
			l.text = "%s%s (%s): %s" % ["▶ " if here else "", str(v.get("name")), str(v.get("theme")), str(v.get("purpose", ""))]
			l.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
			l.size_flags_horizontal = Control.SIZE_EXPAND_FILL
			if here:
				l.add_theme_color_override("font_color", Color("#ffd35a"))
			row.add_child(l)
			if not here:
				var go := Button.new()
				go.text = "Go there"
				var slug := str(v["slug"])
				go.pressed.connect(func(): switch_to(slug))
				row.add_child(go)
			list.add_child(row))


func switch_to(slug: String) -> void:
	status.text = "Switching... the village is saved and the other one wakes up."
	switching.emit()
	VaultAPI.request_json(HTTPClient.METHOD_POST, "/api/villages/switch", func(code, data):
		if code == 200:
			status.text = "Welcome to " + str(data.get("village", {}).get("name", "the village")) + "."
			visible = false
		else:
			status.text = str(data.get("error", "Couldn't switch.")) if data is Dictionary else "Couldn't switch.",
		JSON.stringify({"slug": slug}), 120.0)


func _create() -> void:
	var body := {"name": name_edit.text, "theme": themes[theme_pick.selected], "purpose": purpose_edit.text}
	VaultAPI.request_json(HTTPClient.METHOD_POST, "/api/villages", func(code, data):
		if code == 200:
			status.text = "%s is ready. Press \"Go there\" to visit (its residents arrive on the first visit)." % str(data.get("name"))
			name_edit.text = ""
			purpose_edit.text = ""
			refresh()
		else:
			status.text = str(data.get("error", "Couldn't create it.")) if data is Dictionary else "Couldn't create it.",
		JSON.stringify(body))


## Choose where a villager should go, then send them.
func send_envoy(cid: String, name_: String, host: Node) -> void:
	VaultAPI.request_json(HTTPClient.METHOD_GET, "/api/villages", func(code, data):
		if code != 200 or not (data is Dictionary):
			return
		var others := []
		for v in data.get("villages", []):
			if str(v["slug"]) != str(data.get("current")):
				others.append(v)
		var dlg := ConfirmationDialog.new()
		dlg.title = "Send %s to another village" % name_
		var vb := VBoxContainer.new()
		var l := Label.new()
		l.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		l.custom_minimum_size = Vector2(420, 0)
		var pick := OptionButton.new()
		if others.is_empty():
			l.text = "You have only one village. Found another one first (Villages)."
		else:
			l.text = "%s leaves this village and arrives in the other one (with their memories and this village's best ideas) next time you open it." % name_
			for v in others:
				pick.add_item(str(v["name"]))
		vb.add_child(l)
		vb.add_child(pick)
		dlg.add_child(vb)
		dlg.ok_button_text = "Send"
		host.add_child(dlg)
		dlg.popup_centered(Vector2i(460, 170))
		dlg.confirmed.connect(func():
			if not others.is_empty():
				VaultAPI.request_json(HTTPClient.METHOD_POST, "/api/villages/envoy", func(c2, d2):
					status.text = (("%s set off for %s." % [str(d2.get("sent")), str(d2.get("to"))]) if c2 == 200
						else str(d2.get("error", "Couldn't send them."))),
					JSON.stringify({"cid": cid, "to": str(others[pick.selected]["slug"])}))
			dlg.queue_free())
		dlg.canceled.connect(dlg.queue_free))
