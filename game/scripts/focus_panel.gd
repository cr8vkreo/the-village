extends PanelContainer
## Village focus: what residents think about when nobody gave them a task, what you're looking for,
## and which problems they must not get stuck on. Ideas they agree on still go through the Overseer
## and the quest board.

const AMBER := "#ffd35a"
const MUTED := "#9c917a"

var preset: OptionButton
var topic: TextEdit
var brief: TextEdit
var ignore: TextEdit
var auto_start: CheckBox
var owner_edit: LineEdit
var style_opt: OptionButton
var talks_spin: SpinBox
var length_spin: SpinBox
var ask_owner: CheckBox
var review_opt: OptionButton
var meeting_spin: SpinBox
var trips_check: CheckBox
var result: RichTextLabel
var presets: Array = []
var defaults: Dictionary = {}
var current: Dictionary = {}


func _ready() -> void:
	anchor_left = 0.5
	anchor_right = 0.5
	offset_left = -380
	offset_right = 380
	offset_top = 58
	visible = false
	var v := VBoxContainer.new()
	v.add_theme_constant_override("separation", 6)
	add_child(v)
	var top := HBoxContainer.new()
	v.add_child(top)
	var title := Label.new()
	title.text = "VILLAGE FOCUS"
	title.add_theme_font_size_override("font_size", 20)
	title.add_theme_color_override("font_color", Color(AMBER))
	title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	top.add_child(title)
	var close := Button.new()
	close.text = "Close ✕"
	close.pressed.connect(func(): visible = false)
	top.add_child(close)
	var hint := _rich()
	hint.text = "[color=%s]What residents do when they have no order. Ideas two of them agree on go to the Overseer, and the good ones reach your quest board.[/color]" % MUTED
	v.add_child(hint)

	var prow := HBoxContainer.new()
	v.add_child(prow)
	var pl := Label.new()
	pl.text = "Focus:"
	prow.add_child(pl)
	preset = OptionButton.new()
	preset.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	preset.item_selected.connect(_on_preset)
	prow.add_child(preset)
	var ol := Label.new()
	ol.text = "  They call you:"
	prow.add_child(ol)
	owner_edit = LineEdit.new()
	owner_edit.placeholder_text = "the owner"
	owner_edit.custom_minimum_size.x = 150
	prow.add_child(owner_edit)

	topic = _field(v, "When they have no order, they think about:", 60,
		"e.g. YouTube video scripts about fixing slow PCs")
	brief = _field(v, "What I'm looking for (they read this every time):", 92,
		"Your goals, your business, what you'd actually use or sell, what you don't want")
	ignore = _field(v, "Don't get stuck on (you handle these):", 84,
		"e.g. payments, accounts, needing an app or wrapper first")

	var trow := HBoxContainer.new()
	v.add_child(trow)
	var sl := Label.new()
	sl.text = "Talks:"
	trow.add_child(sl)
	style_opt = OptionButton.new()
	style_opt.add_item("Short brainstorms (end in something to make)")
	style_opt.add_item("Long expert conversations (ideas only)")
	style_opt.tooltip_text = "Expert conversations: one resident picks an angle and asks the other what they're expert at; they ask follow-up questions and collect ideas for you. Nothing gets carried out."
	trow.add_child(style_opt)
	var al := Label.new()
	al.text = "  At once:"
	trow.add_child(al)
	talks_spin = SpinBox.new()
	talks_spin.min_value = 1
	talks_spin.max_value = 4
	talks_spin.tooltip_text = "How many pairs may talk at the same time. Always 2 people per talk; their AI requests take turns (2 at a time), so more talks means each one is slower."
	trow.add_child(talks_spin)
	var ll := Label.new()
	ll.text = "  Lines:"
	trow.add_child(ll)
	length_spin = SpinBox.new()
	length_spin.min_value = 4
	length_spin.max_value = 20
	length_spin.tooltip_text = "How long each talk is"
	trow.add_child(length_spin)

	var mrow := HBoxContainer.new()
	v.add_child(mrow)
	var rl := Label.new()
	rl.text = "Overseer looks at ideas:"
	mrow.add_child(rl)
	review_opt = OptionButton.new()
	review_opt.add_item("At the evening meeting (once a day)")
	review_opt.add_item("Right away (each idea)")
	review_opt.tooltip_text = "Once a day keeps the PC calm: the Overseer's big model only works after the meeting."
	mrow.add_child(review_opt)
	var ml := Label.new()
	ml.text = "  Meeting at:"
	mrow.add_child(ml)
	meeting_spin = SpinBox.new()
	meeting_spin.min_value = 8
	meeting_spin.max_value = 21
	meeting_spin.suffix = ":00"
	mrow.add_child(meeting_spin)
	trips_check = CheckBox.new()
	trips_check.text = "Library trips"
	trips_check.tooltip_text = "Residents with free time go to the Library alone, read your files, and bring ideas back"
	mrow.add_child(trips_check)

	ask_owner = CheckBox.new()
	ask_owner.text = "Residents may send me questions (they appear on the quest board)"
	v.add_child(ask_owner)

	auto_start = CheckBox.new()
	auto_start.text = "Let the village start a first version of 4-5 star ideas without waiting for me"
	auto_start.tooltip_text = "Uses your PC's AI time. They only write files inside the village; nothing is published, sent or paid."
	v.add_child(auto_start)

	var brow := HBoxContainer.new()
	v.add_child(brow)
	var save := Button.new()
	save.text = "Save focus"
	save.pressed.connect(_save)
	brow.add_child(save)
	var ex := Button.new()
	ex.text = "Fill in examples"
	ex.tooltip_text = "Put the example brief and 'don't get stuck on' list back"
	ex.pressed.connect(func():
		brief.text = str(defaults.get("brief", ""))
		ignore.text = str(defaults.get("ignore", "")))
	brow.add_child(ex)
	var reset := Button.new()
	reset.text = "Back to default"
	reset.pressed.connect(func(): _put({"reset": true}))
	brow.add_child(reset)
	result = _rich()
	v.add_child(result)


func _field(parent: Control, label: String, h: int, placeholder: String) -> TextEdit:
	var l := Label.new()
	l.text = label
	l.add_theme_font_size_override("font_size", 14)
	parent.add_child(l)
	var t := TextEdit.new()
	t.custom_minimum_size = Vector2(0, h)
	t.wrap_mode = TextEdit.LINE_WRAPPING_BOUNDARY
	t.placeholder_text = placeholder
	parent.add_child(t)
	return t


func _rich() -> RichTextLabel:
	var r := RichTextLabel.new()
	r.bbcode_enabled = true
	r.fit_content = true
	r.scroll_active = false
	return r


func open() -> void:
	visible = true
	result.text = ""
	VaultAPI.request_json(HTTPClient.METHOD_GET, "/api/focus", func(code, data):
		if code == 200 and data is Dictionary:
			_show(data))


func _show(d: Dictionary) -> void:
	presets = d.get("presets", [])
	defaults = d.get("defaults", {})
	current = d.get("focus", {})
	preset.clear()
	var sel := 0
	for i in presets.size():
		preset.add_item(str(presets[i]["label"]))
		if presets[i]["id"] == current.get("preset", ""):
			sel = i
	preset.select(sel)
	topic.text = str(current.get("topic", ""))
	brief.text = str(current.get("brief", ""))
	ignore.text = str(current.get("ignore", ""))
	auto_start.button_pressed = bool(current.get("auto_start", false))
	ask_owner.button_pressed = bool(current.get("ask_owner", true))
	review_opt.select(1 if str(current.get("overseer_review", "daily")) == "each" else 0)
	meeting_spin.value = float(current.get("meeting_hour", 18))
	trips_check.button_pressed = bool(current.get("library_trips", true))
	var on := str(current.get("owner_name", "the owner"))
	owner_edit.text = "" if on == "the owner" else on
	style_opt.select(1 if str(current.get("style", "brainstorm")) == "experts" else 0)
	talks_spin.value = float(current.get("talks_at_once", 1))
	length_spin.value = float(current.get("talk_length", 6))


func _on_preset(i: int) -> void:
	var p: Dictionary = presets[i]
	if str(p["id"]) == "custom":
		topic.grab_focus()
	else:
		topic.text = str(p["topic"])
		style_opt.select(1 if str(p.get("style", "brainstorm")) == "experts" else 0)
		length_spin.value = float(p.get("talk_length", 6))


func _save() -> void:
	var p: Dictionary = presets[preset.selected] if preset.selected >= 0 and preset.selected < presets.size() else {"id": "custom"}
	var pid := str(p["id"])
	# an edited topic is a custom focus
	if pid != "custom" and topic.text.strip_edges() != str(p["topic"]):
		pid = "custom"
	_put({"preset": pid, "topic": topic.text, "brief": brief.text, "ignore": ignore.text,
		"auto_start": auto_start.button_pressed, "ask_owner": ask_owner.button_pressed,
		"owner_name": owner_edit.text if owner_edit.text.strip_edges() != "" else "the owner",
		"style": "experts" if style_opt.selected == 1 else "brainstorm",
		"talks_at_once": int(talks_spin.value), "talk_length": int(length_spin.value),
		"overseer_review": "each" if review_opt.selected == 1 else "daily", "meeting_hour": int(meeting_spin.value),
		"library_trips": trips_check.button_pressed})


func _put(body: Dictionary) -> void:
	result.text = "Saving…"
	VaultAPI.request_json(HTTPClient.METHOD_PUT, "/api/focus", func(code, data):
		if code == 200 and data is Dictionary:
			_show(data)
			result.text = "[color=#6fdc7a]Saved. Residents will think about this from their next brainstorm.[/color]"
		else:
			var msg := "Couldn't save."
			if data is Dictionary and data.has("error"):
				msg = str(data["error"])
			result.text = "[color=#ff8a7a]%s[/color]" % msg, JSON.stringify(body))
