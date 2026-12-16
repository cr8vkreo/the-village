extends PanelContainer
## The GOD's desk: speak to the whole village, make the decisions the villagers bring you,
## and watch the buildings they put up for your approved ideas. Pure game logic on the backend:
## nothing here uses the AI (except a couple of villagers answering your announcement).

const AMBER := "#ffd35a"
const MUTED := "#9c917a"
const GOOD := "#6fdc7a"

var announce_edit: TextEdit
var status: Label
var stats: RichTextLabel
var decisions: VBoxContainer
var buildings: VBoxContainer
var history: VBoxContainer
var honors: VBoxContainer
var voices: VBoxContainer
var friends: VBoxContainer
var finds: VBoxContainer
var econ_box: VBoxContainer
var time_btn: CheckButton
signal changed(info: Dictionary)


func _ready() -> void:
	anchor_left = 0.5
	anchor_right = 0.5
	anchor_bottom = 1.0
	offset_left = -400
	offset_right = 400
	offset_top = 58
	offset_bottom = -40
	visible = false
	var root := VBoxContainer.new()
	root.add_theme_constant_override("separation", 8)
	add_child(root)
	var top := HBoxContainer.new()
	root.add_child(top)
	var header := Label.new()
	header.text = "GODS DESK"
	header.add_theme_font_size_override("font_size", 20)
	header.add_theme_color_override("font_color", Color(AMBER))
	header.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	top.add_child(header)
	var close := Button.new()
	close.text = "Close ✕"
	close.pressed.connect(func(): visible = false)
	top.add_child(close)
	stats = RichTextLabel.new()
	stats.bbcode_enabled = true
	stats.fit_content = true
	stats.scroll_active = false
	root.add_child(stats)

	var scroll := ScrollContainer.new()
	scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	root.add_child(scroll)
	var body := VBoxContainer.new()
	body.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	body.add_theme_constant_override("separation", 10)
	scroll.add_child(body)

	# --- announcement
	body.add_child(_title("Speak to the whole village"))
	body.add_child(_hint("Everyone hears it and follows it in their talks, trips and the evening meeting for the next few village days. A couple of villagers will say what they make of it."))
	announce_edit = TextEdit.new()
	announce_edit.custom_minimum_size = Vector2(0, 64)
	announce_edit.placeholder_text = "e.g. This week, only ideas I can start for under $50. No ads, no cold calls."
	announce_edit.wrap_mode = TextEdit.LINE_WRAPPING_BOUNDARY
	body.add_child(announce_edit)
	var arow := HBoxContainer.new()
	body.add_child(arow)
	var abtn := Button.new()
	abtn.text = "Announce"
	abtn.pressed.connect(_announce)
	arow.add_child(abtn)
	status = Label.new()
	status.add_theme_color_override("font_color", Color(GOOD))
	status.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	status.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	arow.add_child(status)

	# --- decisions
	body.add_child(_title("Requests"))
	body.add_child(_hint("Village life runs itself now (expeditions, building, weddings, festivals). Only things that need you show up here: keeping a creature someone found, moving a file out of the Library, the forbidden fruit."))
	decisions = VBoxContainer.new()
	decisions.add_theme_constant_override("separation", 8)
	body.add_child(decisions)

	# --- buildings
	body.add_child(_title("Economy"))
	body.add_child(_hint("Coins (◎) are earned for ideas (+5), each star the Overseer gives (+4), your approval (+40) and finished work (+80). Every night: rent 5, food 3. Bless = +25 bonus, Rebuke = 25 fine. Bigger AI models cost brain time."))
	econ_box = VBoxContainer.new()
	body.add_child(econ_box)
	body.add_child(_title("Buildings for your ideas"))
	body.add_child(_hint("Every idea you approve gets a building of its own. You pick the spot; the villagers gather wood and build it in their free time."))
	buildings = VBoxContainer.new()
	body.add_child(buildings)

	body.add_child(_title("Most helpful"))
	body.add_child(_hint("Ideas that reached you, ideas you approved, finished work and your blessings. Click a villager on the map to Bless or Rebuke them."))
	honors = VBoxContainer.new()
	body.add_child(honors)
	body.add_child(_title("Creatures and gems"))
	body.add_child(_hint("Found on Library research trips. Kept creatures follow their finder and earn a little Favor each day; a kept gem of insight marks an idea you want explored."))
	finds = VBoxContainer.new()
	body.add_child(finds)
	body.add_child(_title("Friendships and families"))
	body.add_child(_hint("Friendship grows as they talk and give each other gifts (10 hearts is best friends). Close couples ask you for a wedding; married couples build a home and can start a family."))
	friends = VBoxContainer.new()
	body.add_child(friends)
	body.add_child(_title("What they say about you"))
	body.add_child(_hint("Now and then villagers share what they appreciate about you and what they'd change, and what they think of the Forbidden Tree."))
	voices = VBoxContainer.new()
	body.add_child(voices)
	time_btn = CheckButton.new()
	time_btn.text = "Village time follows my real clock (off: a village day lasts 24 minutes)"
	time_btn.toggled.connect(func(on: bool):
		VaultAPI.request_json(HTTPClient.METHOD_PUT, "/api/time_mode", func(_c, _d): pass,
			JSON.stringify({"mode": "real" if on else "fast"})))
	body.add_child(time_btn)

	body.add_child(_title("Recent announcements"))
	history = VBoxContainer.new()
	body.add_child(history)
	VaultAPI.god_changed.connect(func(): if visible: refresh())


func _title(t: String) -> Label:
	var l := Label.new()
	l.text = t
	l.add_theme_font_size_override("font_size", 16)
	l.add_theme_color_override("font_color", Color(AMBER))
	return l


func _hint(t: String) -> Label:
	var l := Label.new()
	l.text = t
	l.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	l.add_theme_color_override("font_color", Color(MUTED))
	l.add_theme_font_size_override("font_size", 13)
	return l


func open() -> void:
	visible = true
	refresh()


func refresh() -> void:
	VaultAPI.request_json(HTTPClient.METHOD_GET, "/api/god", func(code, data):
		if code == 200 and data is Dictionary:
			_show(data))
	VaultAPI.request_json(HTTPClient.METHOD_GET, "/api/relationships", func(code, data):
		if code == 200 and data is Dictionary:
			_show_friends(data.get("relationships", [])))


func _show_friends(rel: Array) -> void:
	for c in friends.get_children():
		c.queue_free()
	if rel.is_empty():
		friends.add_child(_hint("Nobody is close yet."))
	for r in rel.slice(0, 10):
		var h := float(r.get("hearts", 0))
		var l := Label.new()
		l.text = "%s %s & %s  %s %.1f" % ["♥♥" if r.get("married", false) else "•", str(r.get("a_name", "")).get_slice(" ", 0),
			str(r.get("b_name", "")).get_slice(" ", 0), "♥".repeat(int(round(h / 2.0))), h]
		if r.get("married", false):
			l.add_theme_color_override("font_color", Color("#ff9ac0"))
		friends.add_child(l)


func _show(d: Dictionary) -> void:
	changed.emit(d)
	stats.text = "[color=%s]Treasury %d ◎    ♥ Mood %d    ☺ Villagers %d/%d%s[/color]" % [
		AMBER, int(d.get("economy", {}).get("treasury", 0)), int(d.get("mood", 0)),
		int(d.get("population", 0)), int(d.get("max_population", 12)),
		("  (%d children)" % int(d.get("children", 0))) if int(d.get("children", 0)) > 0 else ""]
	if bool(d.get("festival", false)):
		stats.text += "\n[color=#ff8fb0]Festival in the Town Square! Idle AI talk is paused, the PC rests.[/color]"
	for e in d.get("expeditions", []):
		stats.text += "\n[color=%s]Explorers are out in the %s.[/color]" % [GOOD, str(e.get("region", ""))]
	for c in decisions.get_children():
		c.queue_free()
	var open_n := 0
	for e in d.get("decisions", []):
		if str(e.get("status")) == "open":
			open_n += 1
			decisions.add_child(_card(e))
	if open_n == 0:
		decisions.add_child(_hint("Nothing to decide right now."))
	for e in d.get("decisions", []):
		if str(e.get("status")) != "open":
			var l := _hint("• %s → %s" % [str(e.get("title", "")), str(e.get("result", ""))])
			decisions.add_child(l)
	for c in buildings.get_children():
		c.queue_free()
	if d.get("buildings", []).is_empty():
		buildings.add_child(_hint("None yet. Approve an idea on the Quest board."))
	for b in d.get("buildings", []):
		var st := str(b.get("status"))
		var txt: String = {"planned": "waiting for a spot", "building": "being built %d/%d" % [int(b.get("progress", 0)), int(b.get("needed", 6))], "done": "finished"}.get(st, st)
		var l := Label.new()
		l.text = "%s %s: %s" % ["✓" if st == "done" else "•", str(b.get("name", "")), txt]
		l.add_theme_color_override("font_color", Color(GOOD) if st == "done" else Color.WHITE)
		buildings.add_child(l)
	for c in econ_box.get_children():
		c.queue_free()
	var eco: Dictionary = d.get("economy", {})
	var head := Label.new()
	head.text = "Treasury %d ◎ · %d ◎ in villagers' pockets" % [int(eco.get("treasury", 0)), int(eco.get("total", 0))]
	econ_box.add_child(head)
	for w in eco.get("wallets", []).slice(0, 12):
		var l := Label.new()
		l.text = "  %s: %d ◎" % [str(w.get("name", "")), int(w.get("coins", 0))]
		if int(w.get("coins", 0)) < 0:
			l.add_theme_color_override("font_color", Color("#ff8a7a"))
		econ_box.add_child(l)
	for c in finds.get_children():
		c.queue_free()
	var names := {}
	for h in d.get("honors", []):
		names[str(h.get("id"))] = str(h.get("name", "")).get_slice(" ", 0)
	for cr in d.get("creatures", []):
		var l := Label.new()
		l.text = "• %s (%s %s), found by %s: from the idea \"%s\"" % [str(cr.get("species")), str(cr.get("rarity")),
			str(cr.get("element")), names.get(str(cr.get("finder")), "?"), str(cr.get("idea"))]
		finds.add_child(l)
	for g in d.get("insight_gems", []):
		var l := Label.new()
		l.text = "◆ %s of insight: \"%s\"" % [str(g.get("gem")).capitalize(), str(g.get("idea"))]
		l.add_theme_color_override("font_color", Color("#9fd8ff"))
		finds.add_child(l)
	if d.get("creatures", []).is_empty() and d.get("insight_gems", []).is_empty():
		finds.add_child(_hint("Nothing found yet."))
	for c in honors.get_children():
		c.queue_free()
	var rank := 0
	for h in d.get("honors", []).slice(0, 6):
		rank += 1
		var l := Label.new()
		var mark: String = {"blessed": " ✦", "penance": " (penance)", "forbidden": " ◉ forbidden knowledge"}.get(str(h.get("badge", "")), "")
		l.text = "%d. %s: %d ideas, %d approved, %d done%s" % [rank, str(h.get("name", "")), int(h.get("ideas", 0)),
			int(h.get("approved", 0)), int(h.get("done", 0)), mark]
		if rank == 1:
			l.add_theme_color_override("font_color", Color(AMBER))
		honors.add_child(l)
	for c in voices.get_children():
		c.queue_free()
	if d.get("opinions", []).is_empty():
		voices.add_child(_hint("Nobody has spoken up yet."))
	for o in d.get("opinions", []).slice(0, 8):
		var about: String = {"god": "about you", "tree": "about the Forbidden Tree", "fruit": "after the forbidden fruit"}.get(str(o.get("kind")), "")
		var t := "%s (%s): “%s”" % [str(o.get("name", "")), about, str(o.get("text", ""))]
		if str(o.get("appreciate", "")) != "":
			t += "\n   + appreciates: " + str(o.get("appreciate"))
		if str(o.get("complain", "")) != "":
			t += "\n   − wishes: " + str(o.get("complain"))
		var l := Label.new()
		l.text = t
		l.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		voices.add_child(l)
	time_btn.set_pressed_no_signal(str(d.get("sky", {}).get("time_mode", "real")) == "real")
	for c in history.get_children():
		c.queue_free()
	for a in d.get("announcements", []).slice(0, 5):
		history.add_child(_hint("“%s”" % str(a.get("text", ""))))


func _card(e: Dictionary) -> Control:
	var p := PanelContainer.new()
	var sb := StyleBoxFlat.new()
	sb.bg_color = Color("#2a2219")
	sb.border_color = Color(AMBER)
	sb.set_border_width_all(1)
	sb.set_corner_radius_all(4)
	sb.set_content_margin_all(8)
	p.add_theme_stylebox_override("panel", sb)
	var vb := VBoxContainer.new()
	p.add_child(vb)
	var t := Label.new()
	t.text = str(e.get("title", ""))
	t.add_theme_font_size_override("font_size", 16)
	t.add_theme_color_override("font_color", Color(AMBER))
	vb.add_child(t)
	var body := Label.new()
	body.text = str(e.get("text", ""))
	body.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	vb.add_child(body)
	var row := HFlowContainer.new()
	row.add_theme_constant_override("h_separation", 6)
	vb.add_child(row)
	for o in e.get("options", []):
		var b := Button.new()
		var cost: Dictionary = o.get("cost", {})
		var price := []
		for k in ["favor", "wood", "food"]:
			if int(cost.get(k, 0)) > 0:
				price.append("%d %s" % [int(cost[k]), k])
		b.text = str(o.get("label", "")) + ((" (−%s)" % ", ".join(price)) if not price.is_empty() else "")
		b.tooltip_text = str(o.get("detail", "")) + ("\n(chosen for you if you don't answer)" if o.get("default", false) else "")
		var eid := str(e["id"])
		var oid := str(o["id"])
		b.pressed.connect(func(): _decide(eid, oid))
		row.add_child(b)
	return p


func _decide(eid: String, oid: String) -> void:
	VaultAPI.request_json(HTTPClient.METHOD_POST, "/api/god/decide/" + eid, func(code, data):
		if code == 200:
			status.text = str(data.get("result", "Done."))
		elif data is Dictionary:
			status.text = str(data.get("error", "Couldn't do that."))
		refresh(), JSON.stringify({"option": oid}))


func _announce() -> void:
	var text := announce_edit.text.strip_edges()
	if text.length() < 3:
		status.text = "Write what you want to say first."
		return
	VaultAPI.request_json(HTTPClient.METHOD_POST, "/api/announce", func(code, data):
		if code == 200:
			announce_edit.text = ""
			status.text = "The whole village heard you."
		else:
			status.text = str(data.get("error", "Couldn't announce.")) if data is Dictionary else "Couldn't announce."
		refresh(), JSON.stringify({"text": text}))
