extends CanvasLayer
## On-screen panels: top bar (clock, status, owner controls), info panel, event ticker.

signal pause_pressed
signal stop_confirmed
signal overview_pressed
signal close_info
signal ops_pressed(tab: String)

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
var ticker: VBoxContainer
var ticker_panel: PanelContainer
var confirm: ConfirmationDialog
var banner: Label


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
	title.text = "THE VAULT"
	title.add_theme_color_override("font_color", AMBER)
	title.add_theme_font_size_override("font_size", 22)
	hb.add_child(title)
	clock_label = _pill(hb, "Day –")
	conn_label = _pill(hb, "Connecting…")
	ollama_label = _pill(hb, "Ollama ?")
	jobs_label = _pill(hb, "AI jobs –")
	var spacer := Control.new()
	spacer.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	hb.add_child(spacer)
	for tab_name in ["Orders", "Comms"]:
		var tb := Button.new()
		tb.text = tab_name
		tb.tooltip_text = "Give the Overseer orders and follow missions" if tab_name == "Orders" else "Read the residents' conversations"
		tb.pressed.connect(func(): ops_pressed.emit(tab_name))
		hb.add_child(tb)
	var ov := Button.new()
	ov.text = "Overview"
	ov.pressed.connect(func(): overview_pressed.emit())
	hb.add_child(ov)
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
	help.text = "Left-click: inspect   Right-drag / WASD: pan   Wheel: zoom   Double-click a room: zoom in   Home: overview"
	help.add_theme_font_size_override("font_size", 13)
	help.add_theme_color_override("font_color", Color(1, 1, 1, 0.55))
	help.anchor_top = 1.0
	help.anchor_bottom = 1.0
	help.offset_top = -28
	help.offset_left = 14
	help.mouse_filter = Control.MOUSE_FILTER_IGNORE
	root.add_child(help)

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
	ollama_label.text = "Ollama online" if reach == true else ("Ollama offline" if reach == false else "Ollama ?")
	ollama_label.add_theme_color_override("font_color", OK_C if reach == true else (BAD_C if reach == false else Color.WHITE))
	var inf: Dictionary = info.get("inference", {})
	if inf:
		jobs_label.text = "AI jobs %d/%d%s%s" % [(inf.get("active", []) as Array).size(), int(inf.get("max_concurrent", 2)),
			(" · %d waiting" % int(inf["queued"])) if int(inf.get("queued", 0)) > 0 else "",
			" · paused" if inf.get("paused", false) else ""]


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


func show_info(bbcode: String) -> void:
	info_text.text = bbcode
	info_panel.visible = true


func hide_info() -> void:
	info_panel.visible = false
