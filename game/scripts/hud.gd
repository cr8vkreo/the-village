extends CanvasLayer
## On-screen panels (shared by the 2D view): top bar (clock, status, owner controls), info panel, event ticker.

signal pause_pressed
signal stop_confirmed
signal overview_pressed
signal close_info
signal ops_pressed(tab: String)
signal residents_pressed
signal quests_pressed
signal load_pressed
signal accounts_pressed
signal focus_pressed
signal files_pressed
signal god_pressed
signal walk_pressed
signal villages_pressed
signal command_pressed

const AMBER := Color("#ffd35a")
const OK_C := Color("#6fdc7a")
const BAD_C := Color("#ff6a5a")

var clock_label: Label
var conn_label: Label
var ollama_label: Label
var jobs_label: Label
var pause_btn: Button
var info_panel: PanelContainer
var info_text: RichTextLabel
var info_actions: HBoxContainer
var ticker: VBoxContainer
var ticker_panel: PanelContainer
var confirm: ConfirmationDialog
var banner: Label
var quests_btn: Button
var load_btn: Button
var load_banner: PanelContainer
var load_text: Label
var toast_box: VBoxContainer
var god_label: Label
var god_btn: Button
var walk_btn: Button
var owner_name := ""


func _ready() -> void:
	var root := Control.new()
	root.set_anchors_preset(Control.PRESET_FULL_RECT)
	root.mouse_filter = Control.MOUSE_FILTER_IGNORE
	root.theme = _make_theme()
	add_child(root)

	# --- top bar
	var bar := PanelContainer.new()
	bar.set_anchors_preset(Control.PRESET_TOP_WIDE)
	bar.custom_minimum_size.y = 46
	root.add_child(bar)
	var hb := HBoxContainer.new()
	hb.add_theme_constant_override("separation", 14)
	bar.add_child(hb)
	var title := Label.new()
	title.text = "THE VILLAGE"
	title.add_theme_color_override("font_color", AMBER)
	title.add_theme_font_size_override("font_size", 22)
	hb.add_child(title)
	clock_label = _pill(hb, "Day –")
	conn_label = _pill(hb, "Connecting…")
	ollama_label = _pill(hb, "Ollama ?")
	jobs_label = _pill(hb, "Jobs –")
	load_btn = Button.new()
	load_btn.text = "PC load ?"
	load_btn.tooltip_text = "How hard the village is working your PC"
	load_btn.pressed.connect(func(): load_pressed.emit())
	hb.add_child(load_btn)
	var spacer := Control.new()
	spacer.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	hb.add_child(spacer)
	for tab_name in ["Orders", "Comms", "Memory"]:
		var tb := Button.new()
		tb.text = tab_name
		tb.tooltip_text = {"Orders": "Give the Overseer orders and follow missions", "Comms": "Read conversations, also between any two residents", "Memory": "What the village remembers"}[tab_name]
		tb.pressed.connect(func(): ops_pressed.emit(tab_name))
		hb.add_child(tb)
	quests_btn = Button.new()
	quests_btn.text = "Quests"
	quests_btn.tooltip_text = "Ideas the residents agreed on and the Overseer recommends: approve or decline"
	quests_btn.pressed.connect(func(): quests_pressed.emit())
	hb.add_child(quests_btn)
	var rb := Button.new()
	rb.text = "Residents"
	rb.tooltip_text = "Change each resident's AI model, personality and look"
	rb.pressed.connect(func(): residents_pressed.emit())
	hb.add_child(rb)
	var ab := Button.new()
	ab.text = "Accounts"
	ab.tooltip_text = "Connect Claude (API key), limits and usage"
	ab.pressed.connect(func(): accounts_pressed.emit())
	hb.add_child(ab)
	var fb := Button.new()
	fb.text = "Focus"
	fb.tooltip_text = "What residents work on when they have no order, and what you're looking for"
	fb.pressed.connect(func(): focus_pressed.emit())
	hb.add_child(fb)
	var fl := Button.new()
	fl.text = "Files"
	fl.tooltip_text = "Your Village Files: Inbox, Library, businesses, finished work, daily briefs (Home key: whole village)"
	fl.pressed.connect(func(): files_pressed.emit())
	hb.add_child(fl)
	pause_btn = Button.new()
	pause_btn.text = "Pause"
	pause_btn.pressed.connect(func(): pause_pressed.emit())
	hb.add_child(pause_btn)
	var stop := Button.new()
	stop.text = "EMERGENCY STOP"
	stop.add_theme_color_override("font_color", Color.WHITE)
	stop.add_theme_stylebox_override("normal", _box(Color("#7a1f17"), Color("#b0352a")))
	stop.add_theme_stylebox_override("hover", _box(Color("#9a2a1f"), Color("#ff6a5a")))
	stop.pressed.connect(func(): confirm.popup_centered())
	hb.add_child(stop)

	confirm = ConfirmationDialog.new()
	confirm.title = "Emergency stop"
	confirm.dialog_text = "Freeze the simulation and cancel all waiting AI requests?"
	confirm.confirmed.connect(func(): stop_confirmed.emit())
	add_child(confirm)

	# --- info panel (right)
	info_panel = PanelContainer.new()
	info_panel.anchor_left = 1.0
	info_panel.anchor_right = 1.0
	info_panel.anchor_top = 0.0
	info_panel.offset_left = -380
	info_panel.offset_right = -12
	info_panel.offset_top = 58
	info_panel.custom_minimum_size = Vector2(368, 200)
	info_panel.visible = false
	root.add_child(info_panel)
	var vb := VBoxContainer.new()
	info_panel.add_child(vb)
	var close := Button.new()
	close.text = "Close ✕"
	close.size_flags_horizontal = Control.SIZE_SHRINK_END
	close.pressed.connect(func(): close_info.emit())
	vb.add_child(close)
	info_text = RichTextLabel.new()
	info_text.bbcode_enabled = true
	info_text.fit_content = true
	info_text.scroll_active = false
	info_text.custom_minimum_size = Vector2(340, 120)
	vb.add_child(info_text)
	info_actions = HBoxContainer.new()
	vb.add_child(info_actions)

	# --- event ticker (bottom left)
	var tp := PanelContainer.new()
	tp.anchor_top = 1.0
	tp.anchor_bottom = 1.0
	tp.offset_top = -150
	tp.grow_vertical = Control.GROW_DIRECTION_BEGIN
	tp.offset_bottom = -34
	tp.offset_left = 12
	tp.offset_right = 640
	tp.mouse_filter = Control.MOUSE_FILTER_IGNORE
	tp.add_theme_stylebox_override("panel", _box(Color(0.05, 0.04, 0.03, 0.6), Color(0, 0, 0, 0)))
	tp.visible = false
	root.add_child(tp)
	ticker_panel = tp
	ticker = VBoxContainer.new()
	ticker.mouse_filter = Control.MOUSE_FILTER_IGNORE
	tp.add_child(ticker)

	var help := Label.new()
	help.text = "Left-click: inspect   Double-click a resident: edit   Right-drag / WASD: pan   Wheel: zoom   Double-click a place: zoom in   Home: whole village   N: place names   Ctrl +/-: bigger/smaller"
	help.add_theme_font_size_override("font_size", 13)
	help.add_theme_color_override("font_color", Color(1, 1, 1, 0.55))
	help.anchor_top = 1.0
	help.anchor_bottom = 1.0
	help.offset_top = -28
	help.offset_left = 14
	help.mouse_filter = Control.MOUSE_FILTER_IGNORE
	root.add_child(help)

	# --- the GOD's bar (under the top bar, left): village resources and decisions
	var gp := PanelContainer.new()
	gp.offset_left = 12
	gp.offset_top = 52
	gp.add_theme_stylebox_override("panel", _box(Color(0.1, 0.07, 0.05, 0.85), Color("#5a4630")))
	root.add_child(gp)
	var gh := HBoxContainer.new()
	gh.add_theme_constant_override("separation", 10)
	gp.add_child(gh)
	god_label = Label.new()
	god_label.text = "✦ Favor –"
	god_label.tooltip_text = "Favor: earned when villagers get things done. Wood: from the woods, for new buildings. Food: vegetables, berries and fish. Mood: festivals lift it, storms and quarrels lower it."
	god_label.mouse_filter = Control.MOUSE_FILTER_STOP
	gh.add_child(god_label)
	var cmd := Button.new()
	cmd.text = "Command Center"
	cmd.tooltip_text = "Everything in one place: mission, AI brains, coins, requests, tools, the night report, this PC"
	cmd.add_theme_color_override("font_color", AMBER)
	cmd.pressed.connect(func(): command_pressed.emit())
	gh.add_child(cmd)
	god_btn = Button.new()
	god_btn.text = "Gods Desk"
	god_btn.tooltip_text = "Decide what the villagers bring you, announce something to everyone, see their buildings"
	god_btn.pressed.connect(func(): god_pressed.emit())
	gh.add_child(god_btn)
	walk_btn = Button.new()
	walk_btn.text = "Walk"
	walk_btn.tooltip_text = "Walk among the villagers as yourself (WASD / arrows). Press E near someone to talk, F next to a tree to chop it."
	walk_btn.pressed.connect(func(): walk_pressed.emit())
	gh.add_child(walk_btn)
	var vil := Button.new()
	vil.text = "Villages"
	vil.tooltip_text = "Switch village, found a new one, send residents between villages"
	vil.pressed.connect(func(): villages_pressed.emit())
	gh.add_child(vil)
	var ann := Button.new()
	ann.text = "Announce"
	ann.tooltip_text = "Speak to the whole village"
	ann.pressed.connect(func(): god_pressed.emit())
	gh.add_child(ann)

	# "you're pushing it" banner (below the top bar)
	load_banner = PanelContainer.new()
	load_banner.set_anchors_preset(Control.PRESET_CENTER_TOP)
	load_banner.offset_top = 96
	load_banner.grow_horizontal = Control.GROW_DIRECTION_BOTH
	load_banner.visible = false
	root.add_child(load_banner)
	var lb := HBoxContainer.new()
	load_banner.add_child(lb)
	load_text = Label.new()
	load_text.custom_minimum_size.x = 640
	load_text.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	lb.add_child(load_text)
	var lbtn := Button.new()
	lbtn.text = "Details"
	lbtn.pressed.connect(func(): load_pressed.emit())
	lb.add_child(lbtn)
	# notifications (top right, fade out)
	toast_box = VBoxContainer.new()
	toast_box.anchor_left = 1.0
	toast_box.anchor_right = 1.0
	toast_box.offset_left = -400
	toast_box.offset_right = -12
	toast_box.offset_top = 104
	toast_box.mouse_filter = Control.MOUSE_FILTER_IGNORE
	root.add_child(toast_box)

	banner = Label.new()
	banner.add_theme_font_size_override("font_size", 34)
	banner.add_theme_color_override("font_color", AMBER)
	banner.add_theme_constant_override("outline_size", 10)
	banner.add_theme_color_override("font_outline_color", Color.BLACK)
	banner.set_anchors_preset(Control.PRESET_CENTER_TOP)
	banner.offset_top = 70
	banner.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	banner.grow_horizontal = Control.GROW_DIRECTION_BOTH
	banner.mouse_filter = Control.MOUSE_FILTER_IGNORE
	banner.visible = false
	root.add_child(banner)


func _pill(parent: Control, text: String) -> Label:
	var l := Label.new()
	l.text = text
	l.add_theme_font_size_override("font_size", 15)
	parent.add_child(l)
	return l


func _box(bg: Color, border: Color) -> StyleBoxFlat:
	var sb := StyleBoxFlat.new()
	sb.bg_color = bg
	sb.border_color = border
	sb.set_border_width_all(1 if border.a > 0 else 0)
	sb.set_corner_radius_all(6)
	sb.content_margin_left = 10
	sb.content_margin_right = 10
	sb.content_margin_top = 6
	sb.content_margin_bottom = 6
	return sb


func _make_theme() -> Theme:
	var t := Theme.new()
	t.default_font_size = 15
	t.set_stylebox("panel", "PanelContainer", _box(Color(0.07, 0.06, 0.05, 0.92), Color("#3a3328")))
	t.set_stylebox("normal", "Button", _box(Color("#24201a"), Color("#3a3328")))
	t.set_stylebox("hover", "Button", _box(Color("#332c22"), AMBER))
	t.set_stylebox("pressed", "Button", _box(Color("#5a4a1a"), AMBER))
	t.set_color("font_color", "Label", Color("#ece3cc"))
	t.set_color("font_color", "Button", Color("#ece3cc"))
	t.set_color("default_color", "RichTextLabel", Color("#ece3cc"))
	return t


# ---------------------------------------------------------------- updates
func set_clock(label: String, paused: bool) -> void:
	clock_label.text = label
	pause_btn.text = "Resume" if paused else "Pause"
	banner.text = "SIMULATION PAUSED"
	banner.visible = paused


func set_connection(ok: bool) -> void:
	conn_label.text = "● Live" if ok else "● Reconnecting to the Vault…"
	conn_label.add_theme_color_override("font_color", OK_C if ok else BAD_C)


func set_system(info: Dictionary) -> void:
	var o: Dictionary = info.get("ollama", {})
	var reach = o.get("reachable")
	ollama_label.text = "AI online" if reach == true else ("AI offline" if reach == false else "AI ?")
	ollama_label.tooltip_text = "Ollama (the local AI) is %s" % ("running" if reach == true else "not reachable")
	ollama_label.add_theme_color_override("font_color", OK_C if reach == true else (BAD_C if reach == false else Color.WHITE))
	var inf: Dictionary = info.get("inference", {})
	if inf:
		jobs_label.text = "Jobs %d/%d%s%s" % [(inf.get("active", []) as Array).size(), int(inf.get("max_concurrent", 2)),
			(" +%d" % int(inf["queued"])) if int(inf.get("queued", 0)) > 0 else "",
			" ⏸" if inf.get("paused", false) else ""]
		jobs_label.tooltip_text = "AI requests running / slots (hard limit 2); +N = waiting in line"


func add_event(ev: Dictionary) -> void:
	var l := Label.new()
	var m := int(float(ev.get("vault_time", 0))) % 1440
	l.text = "%02d:%02d  %s" % [m / 60, m % 60, str(ev.get("summary", ""))]
	l.add_theme_font_size_override("font_size", 14)
	var imp := int(ev.get("importance", 1))
	l.add_theme_color_override("font_color", BAD_C if imp >= 5 else (Color("#ffe9a8") if imp >= 3 else Color("#d8cfb8")))
	l.clip_text = true
	l.custom_minimum_size.x = 600
	ticker_panel.visible = true
	ticker.add_child(l)
	ticker.move_child(l, 0)
	while ticker.get_child_count() > 4:
		var last := ticker.get_child(ticker.get_child_count() - 1)
		ticker.remove_child(last)
		last.queue_free()


var _quest_n := 0
var _question_n := 0


var _title_label: Label = null


func set_village(name_: String) -> void:
	if _title_label == null:
		for c in get_child(0).find_children("*", "Label", true, false):
			if c.text == "THE VILLAGE" or c.text.begins_with("THE "):
				_title_label = c
				break
	if _title_label:
		_title_label.text = name_.to_upper()


func set_walking(on: bool) -> void:
	walk_btn.text = "Stop walking" if on else "Walk"
	walk_btn.add_theme_color_override("font_color", AMBER if on else Color.WHITE)


func set_god(d: Dictionary) -> void:
	var eco: Dictionary = d.get("economy", {})
	var top = eco.get("wallets", [{}])
	var rich := ""
	if top is Array and not top.is_empty() and top[0] is Dictionary and top[0].has("name"):
		rich = "   Richest: %s %d ◎" % [str(top[0]["name"]).get_slice(" ", 0), int(top[0]["coins"])]
	god_label.text = "◎ %d treasury · %d in pockets   ♥ %d   ☺ %d" % [int(eco.get("treasury", 0)),
		int(eco.get("total", 0)), int(d.get("mood", 0)), int(d.get("population", 0))]
	god_label.tooltip_text = rich.strip_edges()
	god_label.tooltip_text += "\nThe village economy: villagers earn coins (◎) when their ideas are rated, approved and finished, and pay rent and food every night. 10% of earnings goes to the treasury, which pays for buildings and festivals."
	var n := int(d.get("open_decisions", 0))
	god_btn.text = "Gods Desk (%d)" % n if n > 0 else "Gods Desk"
	god_btn.add_theme_color_override("font_color", AMBER if n > 0 else Color.WHITE)


func set_quest_count(n: int) -> void:
	_quest_n = n
	_update_quests_btn()


func set_question_count(n: int) -> void:
	_question_n = n
	_update_quests_btn()


func _update_quests_btn() -> void:
	var n := _quest_n + _question_n
	quests_btn.text = "Quests (%d)" % n if n > 0 else "Quests"
	quests_btn.tooltip_text = "%d new idea(s) to approve or decline, %d question(s) for you" % [_quest_n, _question_n]
	quests_btn.add_theme_color_override("font_color", AMBER if n > 0 else Color("#ece3cc"))


func set_load(info: Dictionary) -> void:
	var level := str(info.get("level", "ok"))
	var colors := {"ok": OK_C, "busy": AMBER, "strained": Color("#ffa24a"), "overloaded": BAD_C}
	load_btn.text = "PC: " + str(info.get("label", "?"))
	load_btn.add_theme_color_override("font_color", colors.get(level, Color.WHITE))
	var serious: Array = info.get("warnings", []).filter(func(w): return w["level"] in ["strained", "overloaded"])
	load_banner.visible = not serious.is_empty()
	if not serious.is_empty():
		var w: Dictionary = serious[0]
		load_text.text = "⚠ You're pushing it: %s. %s %s" % [str(w["title"]).to_lower(), w["detail"], w["fix"]]
		load_text.add_theme_color_override("font_color", colors.get(level, Color.WHITE))


func toast(text: String, color: Color = AMBER, seconds: float = 8.0) -> void:
	var p := PanelContainer.new()
	p.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var l := Label.new()
	l.text = text
	l.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	l.custom_minimum_size.x = 360
	l.add_theme_color_override("font_color", color)
	p.add_child(l)
	toast_box.add_child(p)
	var tw := p.create_tween()
	tw.tween_interval(seconds)
	tw.tween_property(p, "modulate:a", 0.0, 1.0)
	tw.tween_callback(p.queue_free)
	while toast_box.get_child_count() > 4:
		toast_box.get_child(0).queue_free()
		toast_box.remove_child(toast_box.get_child(0))


func set_info_actions(actions: Array) -> void:
	for c in info_actions.get_children():
		c.queue_free()
	for a in actions:
		var b := Button.new()
		b.text = str(a[0])
		b.pressed.connect(a[1])
		info_actions.add_child(b)


func show_info(bbcode: String) -> void:
	info_text.text = bbcode
	info_panel.visible = true


func hide_info() -> void:
	info_panel.visible = false
