extends PanelContainer
## The Command Center: one place to steer everything. Mission, who has an AI brain (and which model), coins,
## what everyone is doing, requests waiting for you, tools, the night report, this PC's package and the
## Claude desk.

const AMBER := "#ffd35a"
const MUTED := "#9c917a"

var tabs: TabContainer
var mission: TextEdit
var roster_spin: SpinBox
var hw_label: RichTextLabel
var pkg_pick: OptionButton
var people_box: VBoxContainer
var requests_box: VBoxContainer
var web_chk: CheckButton
var workshop_chk: CheckButton
var img_chk: CheckButton
var allow_edit: LineEdit
var tools_info: RichTextLabel
var night_text: RichTextLabel
var status: Label
var data: Dictionary = {}


func _ready() -> void:
	anchor_left = 0.5
	anchor_right = 0.5
	anchor_bottom = 1.0
	offset_left = -520
	offset_right = 520
	offset_top = 58
	offset_bottom = -40
	visible = false
	var vb := VBoxContainer.new()
	add_child(vb)
	var top := HBoxContainer.new()
	vb.add_child(top)
	var h := Label.new()
	h.text = "COMMAND CENTER"
	h.add_theme_font_size_override("font_size", 20)
	h.add_theme_color_override("font_color", Color(AMBER))
	h.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	top.add_child(h)
	status = Label.new()
	status.add_theme_color_override("font_color", Color("#6fdc7a"))
	top.add_child(status)
	var rb := Button.new()
	rb.text = "Refresh"
	rb.pressed.connect(refresh)
	top.add_child(rb)
	var close := Button.new()
	close.text = "Close ✕"
	close.pressed.connect(func(): visible = false)
	top.add_child(close)
	tabs = TabContainer.new()
	tabs.size_flags_vertical = Control.SIZE_EXPAND_FILL
	vb.add_child(tabs)
	_build_overview()
	_build_people()
	_build_requests()
	_build_tools()
	_build_night()


func _page(title: String) -> VBoxContainer:
	var sc := ScrollContainer.new()
	sc.name = title
	sc.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	tabs.add_child(sc)
	var v := VBoxContainer.new()
	v.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	v.add_theme_constant_override("separation", 8)
	sc.add_child(v)
	return v


func _hint(t: String) -> Label:
	var l := Label.new()
	l.text = t
	l.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	l.add_theme_color_override("font_color", Color(MUTED))
	return l


func _title(t: String) -> Label:
	var l := Label.new()
	l.text = t
	l.add_theme_font_size_override("font_size", 16)
	l.add_theme_color_override("font_color", Color(AMBER))
	return l


func _build_overview() -> void:
	var p := _page("Overview")
	p.add_child(_title("This village's mission"))
	p.add_child(_hint("What every villager works on when you haven't given an order. Change it any time: talks, trips, the meeting and the night shift follow it from now on."))
	mission = TextEdit.new()
	mission.custom_minimum_size = Vector2(0, 70)
	mission.wrap_mode = TextEdit.LINE_WRAPPING_BOUNDARY
	p.add_child(mission)
	var sm := Button.new()
	sm.text = "Save mission"
	sm.pressed.connect(func():
		VaultAPI.request_json(HTTPClient.METHOD_PUT, "/api/focus", func(c, _d): _ok(c, "Mission saved."),
			JSON.stringify({"preset": "custom", "topic": mission.text})))
	p.add_child(sm)
	p.add_child(_title("AI brains"))
	p.add_child(_hint("How many villagers keep an AI brain. The rest live as NPCs (no AI use). Every night the most useful ones get the brains; you can pin someone on the Villagers tab."))
	var row := HBoxContainer.new()
	p.add_child(row)
	roster_spin = SpinBox.new()
	roster_spin.min_value = 3
	roster_spin.max_value = 40
	row.add_child(roster_spin)
	var sr := Button.new()
	sr.text = "Set"
	sr.pressed.connect(func():
		VaultAPI.request_json(HTTPClient.METHOD_PUT, "/api/roster", func(c, _d): _ok(c, "Roster updated."); refresh(),
			JSON.stringify({"size": int(roster_spin.value)})))
	row.add_child(sr)
	p.add_child(_title("This PC and its model package"))
	hw_label = RichTextLabel.new()
	hw_label.bbcode_enabled = true
	hw_label.fit_content = true
	p.add_child(hw_label)
	var r2 := HBoxContainer.new()
	p.add_child(r2)
	pkg_pick = OptionButton.new()
	for n in ["starter", "standard", "strong", "power", "ultra"]:
		pkg_pick.add_item(n)
	r2.add_child(pkg_pick)
	var ap := Button.new()
	ap.text = "Apply package (downloads missing models)"
	ap.pressed.connect(func():
		VaultAPI.request_json(HTTPClient.METHOD_POST, "/api/hardware/apply", func(c, d):
			_ok(c, "Package applied. Downloads start by themselves.", d); refresh(),
			JSON.stringify({"package": pkg_pick.get_item_text(pkg_pick.selected), "confirm": true})))
	r2.add_child(ap)
	p.add_child(_title("Claude desk"))
	p.add_child(_hint("Write a digest of the village (ideas, talks, night reports, problems) into Village Files/Claude Desk/For Claude. Give it to Claude; put Claude's guides into Claude Desk/From Claude and every villager learns them."))
	var ex := Button.new()
	ex.text = "Write a digest for Claude"
	ex.pressed.connect(func():
		VaultAPI.request_json(HTTPClient.METHOD_POST, "/api/claude_desk/export", func(c, d):
			_ok(c, "Saved: " + str(d.get("file", "")) if d is Dictionary else ""), "", 60.0))
	p.add_child(ex)


func _build_people() -> void:
	var p := _page("Villagers")
	p.add_child(_hint("Everyone in this village: their brain (AI model or NPC), coins, and what they're doing now. Pin: Always AI / Always NPC / Auto (the nightly ranking decides)."))
	people_box = VBoxContainer.new()
	p.add_child(people_box)


func _build_requests() -> void:
	var p := _page("Requests")
	p.add_child(_hint("Things waiting for you. Ideas to approve are on the Quest board."))
	requests_box = VBoxContainer.new()
	p.add_child(requests_box)


func _build_tools() -> void:
	var p := _page("Tools")
	p.add_child(_hint("Real-world tools. The permission check is done by the Vault's own code, never by the AI, and every use is logged below. Web access is read-only: pages are downloaded as plain text by the Vault itself (no scripts, no downloads, never your home network). Email comes later, once you've made the village its own email account."))
	web_chk = CheckButton.new()
	web_chk.text = "Web research (search + read pages) for villagers whose role allows it"
	p.add_child(web_chk)
	p.add_child(_hint("Allowed sites (optional, comma separated). Empty = any public site."))
	allow_edit = LineEdit.new()
	allow_edit.placeholder_text = "e.g. wikipedia.org, etsy.com, reddit.com"
	p.add_child(allow_edit)
	workshop_chk = CheckButton.new()
	workshop_chk.text = "Workshop: each villager may write files in Village Files/Workshop/<their name> (nowhere else)"
	p.add_child(workshop_chk)
	img_chk = CheckButton.new()
	img_chk.text = "Pictures at night (uses ComfyUI if it's running on this PC; otherwise writes the prompts)"
	p.add_child(img_chk)
	var save := Button.new()
	save.text = "Save tool settings"
	save.pressed.connect(func():
		var allow := []
		for a in allow_edit.text.split(","):
			if a.strip_edges() != "":
				allow.append(a.strip_edges())
		VaultAPI.request_json(HTTPClient.METHOD_PUT, "/api/tools", func(c, _d): _ok(c, "Tool settings saved."),
			JSON.stringify({"web": web_chk.button_pressed, "workshop": workshop_chk.button_pressed,
				"image_gen": img_chk.button_pressed, "allowlist": allow})))
	p.add_child(save)
	tools_info = RichTextLabel.new()
	tools_info.bbcode_enabled = true
	tools_info.fit_content = true
	p.add_child(tools_info)


func _build_night() -> void:
	var p := _page("Night")
	p.add_child(_hint("While the village sleeps, the Overseer (strongest model) reviews the day, plans one approved idea, and the night owl reads the pictures in your files. The newest night report:"))
	night_text = RichTextLabel.new()
	night_text.fit_content = true
	night_text.selection_enabled = true
	p.add_child(night_text)


func _ok(code: int, msg: String, d = null) -> void:
	if code == 200:
		status.text = msg
	else:
		status.text = str(d.get("error", "That didn't work.")) if d is Dictionary else "That didn't work."


func open() -> void:
	visible = true
	refresh()


func refresh() -> void:
	VaultAPI.request_json(HTTPClient.METHOD_GET, "/api/command", func(code, d):
		if code == 200 and d is Dictionary:
			data = d
			_show(d), "", 30.0)


func _show(d: Dictionary) -> void:
	mission.text = str(d.get("focus", {}).get("topic", ""))
	roster_spin.value = int(d.get("roster_size", 8))
	var hw: Dictionary = d.get("hardware", {})
	var s: Dictionary = hw.get("spec", {})
	var pkg: Dictionary = hw.get("package", {})
	hw_label.text = "%s, %s GB memory, %s%s. Recommended: [b]%s[/b] (villagers %s, Overseer %s, %d AI brains). Current: %s.%s" % [
		str(s.get("os", "")), str(s.get("ram_gb", "?")), str(s.get("gpu") if s.get("gpu") else "no graphics card"),
		(" %s GB" % str(s.get("vram_gb"))) if s.get("vram_gb") else "", str(hw.get("recommended", "")),
		str(pkg.get("worker", "")), str(pkg.get("overseer", "")), int(pkg.get("roster", 0)),
		str(hw.get("current") if hw.get("current") else "your own settings"),
		("\n[color=#ffd35a]Missing models: %s[/color]" % ", ".join(hw.get("missing", []))) if not hw.get("missing", []).is_empty() else ""]
	var names := ["starter", "standard", "strong", "power", "ultra"]
	pkg_pick.selected = max(0, names.find(str(hw.get("recommended", "strong"))))
	# villagers
	for c in people_box.get_children():
		c.queue_free()
	var people: Array = d.get("people", [])
	people.sort_custom(func(a, b): return int(a.get("score", 0)) > int(b.get("score", 0)))
	for p in people:
		var row := HBoxContainer.new()
		var l := Label.new()
		var brain := "NPC" if p.get("npc", false) else str(p.get("model", ""))
		l.text = "%s (%s) · %s · %s ◎ · %s" % [str(p["name"]), str(p["role"]), brain,
			str(p.get("coins")) if p.get("coins") != null else "-", str(p.get("task", "")) if str(p.get("task", "")) != "" else str(p.get("activity", ""))]
		l.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		l.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		if p.get("npc", false):
			l.add_theme_color_override("font_color", Color(MUTED))
		row.add_child(l)
		if not p.get("is_overseer", false):
			var pick := OptionButton.new()
			for t in ["Auto", "Always AI", "Always NPC"]:
				pick.add_item(t)
			pick.selected = {"ai": 1, "npc": 2}.get(str(p.get("pin")), 0)
			var cid := str(p["id"])
			pick.item_selected.connect(func(i):
				VaultAPI.request_json(HTTPClient.METHOD_PUT, "/api/roster", func(c2, _d2): _ok(c2, "Saved."); refresh(),
					JSON.stringify({"cid": cid, "pin": [null, "ai", "npc"][i]})))
			row.add_child(pick)
		people_box.add_child(row)
	# requests
	for c in requests_box.get_children():
		c.queue_free()
	var reqs: Array = d.get("requests", [])
	if int(d.get("pending_quests", 0)) > 0:
		requests_box.add_child(_hint("%d idea(s) waiting on the Quest board." % int(d["pending_quests"])))
	if reqs.is_empty():
		requests_box.add_child(_hint("Nothing else waiting."))
	for e in reqs:
		var t := _title(str(e.get("title", "")))
		requests_box.add_child(t)
		requests_box.add_child(_hint(str(e.get("text", ""))))
		var row := HBoxContainer.new()
		for o in e.get("options", []):
			var b := Button.new()
			b.text = str(o.get("label", ""))
			var eid := str(e["id"])
			var oid := str(o["id"])
			b.pressed.connect(func():
				VaultAPI.request_json(HTTPClient.METHOD_POST, "/api/god/decide/" + eid, func(c3, d3):
					_ok(c3, str(d3.get("result", "Done.")) if d3 is Dictionary else "Done.", d3); refresh(),
					JSON.stringify({"option": oid})))
			row.add_child(b)
		requests_box.add_child(row)
	# tools
	var ts: Dictionary = d.get("tools", {})
	web_chk.button_pressed = bool(ts.get("web", true))
	workshop_chk.button_pressed = bool(ts.get("workshop", true))
	img_chk.button_pressed = bool(ts.get("image_gen", true))
	allow_edit.text = ", ".join(ts.get("allowlist", []))
	var lines := "[b]Recent tool use[/b]\n"
	for e in d.get("tool_log", []):
		lines += "%s  %s: %s %s → %s\n" % [str(e.get("at", "")).substr(11, 5), str(e.get("who", "")), str(e.get("tool", "")),
			JSON.stringify(e.get("args", {})), str(e.get("result", ""))]
	tools_info.text = lines
	night_text.text = str(d.get("night_report", "")) if str(d.get("night_report", "")) != "" else "No night report yet (the first one is written tonight)."
