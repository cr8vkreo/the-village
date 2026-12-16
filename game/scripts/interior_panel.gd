extends PanelContainer
## Looking inside a building: a cut-away room with the people in it (asleep in bed, at a desk, two heads
## together on a visit) and what each one is doing right now. Updates live while it's open.

var building: Dictionary = {}
var view: Control
var list: VBoxContainer
var title: Label
var people: Array = []        # [{cid, name, activity, state, tex}]
var _t := 0.0


func _ready() -> void:
	anchor_left = 1.0
	anchor_right = 1.0
	offset_left = -440
	offset_right = -12
	offset_top = 58
	custom_minimum_size = Vector2(428, 360)
	visible = false
	var vb := VBoxContainer.new()
	add_child(vb)
	var top := HBoxContainer.new()
	vb.add_child(top)
	title = Label.new()
	title.add_theme_font_size_override("font_size", 16)
	title.add_theme_color_override("font_color", Color("#ffd35a"))
	title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	top.add_child(title)
	var close := Button.new()
	close.text = "Close ✕"
	close.pressed.connect(func(): visible = false)
	top.add_child(close)
	view = Control.new()
	view.custom_minimum_size = Vector2(404, 200)
	view.draw.connect(_draw_room)
	vb.add_child(view)
	list = VBoxContainer.new()
	vb.add_child(list)


func open(b: Dictionary) -> void:
	building = b
	title.text = "Inside: " + str(b.get("name", "a building"))
	visible = true


func is_home() -> bool:
	var id := str(building.get("id", ""))
	return id.begins_with("cottage") or str(building.get("name", "")).contains("Home")


func update_people(rows: Array) -> void:
	people = rows
	for c in list.get_children():
		c.queue_free()
	if rows.is_empty():
		var l := Label.new()
		l.text = "Nobody inside right now."
		l.add_theme_color_override("font_color", Color("#9c917a"))
		list.add_child(l)
	for p in rows:
		var l := Label.new()
		l.text = "• %s: %s" % [str(p["name"]), str(p["activity"])]
		l.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		list.add_child(l)
	view.queue_redraw()


func _process(delta: float) -> void:
	if visible:
		_t += delta
		view.queue_redraw()


func _draw_room() -> void:
	var w := view.size.x
	var h := view.size.y
	var home := is_home()
	# walls and floor
	view.draw_rect(Rect2(0, 0, w, h * 0.42), Color("#c9b48a") if home else Color("#9fb0c0"))
	view.draw_rect(Rect2(0, h * 0.42, w, h * 0.58), Color("#8a6a4a") if home else Color("#6a6e78"))
	for x in range(0, int(w), 24):
		view.draw_line(Vector2(x, h * 0.42), Vector2(x - 30, h), Color(0, 0, 0, 0.12), 1.0)
	view.draw_rect(Rect2(0, h * 0.42 - 3, w, 3), Color(0, 0, 0, 0.25))
	# a window (night: dark blue with a moon; day: sky)
	view.draw_rect(Rect2(w * 0.42, h * 0.08, 56, 40), Color("#2b2030"))
	view.draw_rect(Rect2(w * 0.42 + 3, h * 0.08 + 3, 50, 34), Color("#9fd8ff"))
	var n := people.size()
	var slots: int = max(n, 1)
	for i in n:
		var p: Dictionary = people[i]
		var x := w * (i + 0.5) / slots
		var asleep := str(p["activity"]).to_lower().contains("sleep")
		if asleep:                      # a bed with someone in it, and some Zzz
			view.draw_rect(Rect2(x - 26, h * 0.62, 52, 34), Color("#5a3a2a"))
			view.draw_rect(Rect2(x - 24, h * 0.62 + 2, 48, 28), Color("#e8e2d8"))
			view.draw_rect(Rect2(x - 24, h * 0.62 + 12, 48, 18), Color("#6a8fd8"))
			_draw_person(p, Vector2(x - 12, h * 0.62 + 6), 0.9, true)
			var z := fmod(_t * 0.8 + i * 0.3, 1.0)
			view.draw_string(ThemeDB.fallback_font, Vector2(x + 8, h * 0.6 - z * 20), "z", HORIZONTAL_ALIGNMENT_LEFT, -1, 10 + int(z * 6), Color(1, 1, 1, 1.0 - z))
		else:                           # at a desk
			view.draw_rect(Rect2(x - 28, h * 0.66, 56, 8), Color("#7a5a3a"))
			view.draw_rect(Rect2(x - 26, h * 0.66 + 8, 4, 24), Color("#5a3a2a"))
			view.draw_rect(Rect2(x + 22, h * 0.66 + 8, 4, 24), Color("#5a3a2a"))
			view.draw_rect(Rect2(x - 10, h * 0.66 - 14, 20, 14), Color("#2b2030"))       # a screen or a book
			view.draw_rect(Rect2(x - 8, h * 0.66 - 12, 16, 10), Color("#4fd8e8") if not home else Color("#f2e8c8"))
			_draw_person(p, Vector2(x, h * 0.66 + 10 + sin(_t * 3.0 + i) * 0.6), 1.6, false)
		view.draw_string(ThemeDB.fallback_font, Vector2(x - 40, h - 6), str(p["name"]).get_slice(" ", 0), HORIZONTAL_ALIGNMENT_CENTER, 80, 11, Color.WHITE)


func _draw_person(p: Dictionary, at: Vector2, scale_: float, lying: bool) -> void:
	var tex: Texture2D = p.get("tex")
	if tex == null:
		view.draw_circle(at, 6 * scale_, Color("#f2c9a0"))
		return
	var fw := tex.get_width() / 4.0
	var fh := tex.get_height() / 4.0
	var src := Rect2(0, 0, fw, fh)               # first frame: facing the viewer
	var size := Vector2(fw, fh) * scale_
	if lying:
		size = Vector2(fw, fh * 0.55) * scale_
	view.draw_texture_rect_region(tex, Rect2(at - Vector2(size.x / 2, size.y), size), src)
