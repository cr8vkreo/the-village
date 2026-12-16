extends PanelContainer
## Quest board: ideas the residents agreed on during their idle talks, plus questions they want to
## ask you (answer them and every resident uses your answers from then on).
## Approve one and it becomes a real order for the village; decline it (optionally saying why)
## and they remember your answer for next time.

const AMBER := "#ffd35a"
const MUTED := "#9c917a"

var profiles: Dictionary = {}
var list: VBoxContainer
var header: Label
var pending_count := 0
var open_questions := 0
var questions_box: VBoxContainer
var owner_name := "you"
signal count_changed(n: int)
signal questions_count_changed(n: int)
signal focus_pressed


func _ready() -> void:
	anchor_left = 0.5
	anchor_right = 0.5
	anchor_bottom = 1.0
	offset_left = -380
	offset_right = 380
	offset_top = 58
	offset_bottom = -40
	visible = false
	var root := VBoxContainer.new()
	add_child(root)
	var top := HBoxContainer.new()
	root.add_child(top)
	header = Label.new()
	header.text = "QUEST BOARD"
	header.add_theme_font_size_override("font_size", 20)
	header.add_theme_color_override("font_color", Color(AMBER))
	header.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	top.add_child(header)
	var fbtn := Button.new()
	fbtn.text = "Village focus…"
	fbtn.tooltip_text = "Change what residents brainstorm about when they have no order"
	fbtn.pressed.connect(func(): focus_pressed.emit())
	top.add_child(fbtn)
	var close := Button.new()
	close.text = "Close ✕"
	close.pressed.connect(func(): visible = false)
	top.add_child(close)
	var hint := Label.new()
	hint.text = "When two residents agree on an idea (see Village focus), the Overseer reviews it first. Ideas the Overseer recommends land here: approve one to make it a real job, or decline it. Everyone learns from the answers."
	hint.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	hint.add_theme_color_override("font_color", Color(MUTED))
	hint.add_theme_font_size_override("font_size", 13)
	root.add_child(hint)
	var scroll := ScrollContainer.new()
	scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	root.add_child(scroll)
	var both := VBoxContainer.new()
	both.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	both.add_theme_constant_override("separation", 10)
	scroll.add_child(both)
	questions_box = VBoxContainer.new()
	questions_box.add_theme_constant_override("separation", 8)
	both.add_child(questions_box)
	list = VBoxContainer.new()
	list.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	list.add_theme_constant_override("separation", 10)
	both.add_child(list)
	VaultAPI.quests_changed.connect(refresh)
	VaultAPI.questions_changed.connect(refresh_questions)
	refresh()


func open() -> void:
	visible = true
	refresh()


func refresh() -> void:
	VaultAPI.request_json(HTTPClient.METHOD_GET, "/api/quests", func(code, data):
		if code == 200 and data is Array:
			_show(data))
	refresh_questions()


# ---------------------------------------------------------------- questions for the owner
func refresh_questions() -> void:
	VaultAPI.request_json(HTTPClient.METHOD_GET, "/api/focus", func(code, data):
		if code == 200 and data is Dictionary:
			var n := str(data.get("focus", {}).get("owner_name", ""))
			owner_name = "you" if n == "" or n == "the owner" else n)
	VaultAPI.request_json(HTTPClient.METHOD_GET, "/api/questions", func(code, data):
		if code == 200 and data is Array:
			_show_questions(data))


func _show_questions(qs: Array) -> void:
	for c in questions_box.get_children():
		c.queue_free()
	var open: Array = qs.filter(func(q): return q["status"] == "open")
	var answered: Array = qs.filter(func(q): return q["status"] == "answered")
	open_questions = open.size()
	questions_count_changed.emit(open_questions)
	if open.is_empty() and answered.is_empty():
		return
	var h := Label.new()
	h.text = "QUESTIONS FOR %s" % owner_name.to_upper() if not open.is_empty() else "ANSWERED QUESTIONS"
	h.add_theme_color_override("font_color", Color(AMBER))
	questions_box.add_child(h)
	for q in open:
		questions_box.add_child(_question_card(q))
	if not answered.is_empty():
		var t := RichTextLabel.new()
		t.bbcode_enabled = true
		t.fit_content = true
		t.scroll_active = false
		var txt := "[color=%s]Your answers (every resident uses these in their talks):[/color]\n" % MUTED
		for q in answered.slice(0, 6):
			txt += "[color=%s]Q: %s[/color]\nA: %s\n" % [MUTED, _esc(q["question"]), _esc(q["answer"])]
		t.text = txt
		questions_box.add_child(t)
	questions_box.add_child(HSeparator.new())


func _question_card(q: Dictionary) -> Control:
	var card := PanelContainer.new()
	var sb := StyleBoxFlat.new()
	sb.bg_color = Color("#22261c")
	sb.border_color = Color("#8fd16a")
	sb.set_border_width_all(1)
	sb.set_corner_radius_all(6)
	sb.content_margin_left = 12
	sb.content_margin_right = 12
	sb.content_margin_top = 8
	sb.content_margin_bottom = 8
	card.add_theme_stylebox_override("panel", sb)
	var v := VBoxContainer.new()
	card.add_child(v)
	var t := RichTextLabel.new()
	t.bbcode_enabled = true
	t.fit_content = true
	t.scroll_active = false
	var who := " and ".join(PackedStringArray(q.get("asked_by_names", [])))
	t.text = "[color=#8fd16a]%s asks:[/color] [b]%s[/b]" % [_esc(who if who != "" else "The residents"), _esc(q["question"])]
	if str(q.get("why", "")) != "":
		t.text += "\n[color=%s]Why: %s[/color]" % [MUTED, _esc(q["why"])]
	v.add_child(t)
	var row := HBoxContainer.new()
	v.add_child(row)
	var ans := LineEdit.new()
	ans.placeholder_text = "Your answer"
	ans.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	ans.text_submitted.connect(func(_t): _answer(str(q["id"]), "answer", ans))
	row.add_child(ans)
	var send := Button.new()
	send.text = "Answer"
	send.pressed.connect(_answer.bind(str(q["id"]), "answer", ans))
	row.add_child(send)
	var skip := Button.new()
	skip.text = "Dismiss"
	skip.tooltip_text = "Don't answer this one"
	skip.pressed.connect(_answer.bind(str(q["id"]), "dismiss", ans))
	row.add_child(skip)
	return card


func _answer(qid: String, action: String, ans: LineEdit) -> void:
	if action == "answer" and ans.text.strip_edges() == "":
		ans.placeholder_text = "Type an answer first (or Dismiss)"
		return
	VaultAPI.request_json(HTTPClient.METHOD_POST, "/api/questions/%s/%s" % [qid, action],
		func(_c, _d): refresh_questions(), JSON.stringify({"answer": ans.text}))


func _name(id) -> String:
	return str(profiles.get(str(id), {}).get("name", str(id)))


func _show(quests: Array) -> void:
	for c in list.get_children():
		c.queue_free()
	pending_count = 0
	for q in quests:
		if q["status"] == "pending":
			pending_count += 1
	count_changed.emit(pending_count)
	if quests.is_empty():
		var l := Label.new()
		l.text = "No ideas yet. Residents talk ideas over when they have no order (see Village focus); the ones the Overseer recommends appear here."
		l.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		list.add_child(l)
		return
	var order := {"pending": 0, "reviewing": 1, "collected": 1, "approved": 2, "done": 3, "declined": 4, "turned_down": 5, "failed": 6}
	var sorted_q := quests.duplicate()
	sorted_q.sort_custom(func(a, b): return int(order.get(a["status"], 9)) < int(order.get(b["status"], 9)))
	for q in sorted_q:
		list.add_child(_card(q))


func _card(q: Dictionary) -> Control:
	var card := PanelContainer.new()
	var sb := StyleBoxFlat.new()
	sb.bg_color = Color("#2a241c") if q["status"] == "pending" else Color("#1c1915")
	sb.border_color = Color(AMBER) if q["status"] == "pending" else Color("#3a3328")
	sb.set_border_width_all(1)
	sb.set_corner_radius_all(6)
	sb.content_margin_left = 12
	sb.content_margin_right = 12
	sb.content_margin_top = 8
	sb.content_margin_bottom = 8
	card.add_theme_stylebox_override("panel", sb)
	var v := VBoxContainer.new()
	card.add_child(v)
	var t := RichTextLabel.new()
	t.bbcode_enabled = true
	t.fit_content = true
	t.scroll_active = false
	var who := " & ".join(PackedStringArray(q.get("proposed_by", []).map(func(i): return _name(i))))
	var status: String = {"pending": "[color=#ffd35a]RECOMMENDED[/color]", "approved": "[color=#6fdc7a]APPROVED[/color]",
		"declined": "[color=#ff8a7a]YOU DECLINED[/color]", "done": "[color=#6fdc7a]DONE[/color]",
		"failed": "[color=#ff6a5a]FAILED[/color]", "reviewing": "[color=#8fd3ff]WITH THE OVERSEER[/color]",
		"collected": "[color=#8fd3ff]FOR TONIGHT'S MEETING[/color]",
		"turned_down": "[color=#9c917a]TURNED DOWN BY THE OVERSEER[/color]"}.get(q["status"], q["status"])
	if q["status"] == "approved" and str(q.get("owner_note", "")).begins_with("Started automatically"):
		status = "[color=#6fdc7a]STARTED BY THE OVERSEER[/color]"
	var txt := "%s  [font_size=18][b]%s[/b][/font_size]\n[color=%s]Proposed by %s · %s[/color]\n\n%s\n" % [
		status, _esc(q["title"]), MUTED, who, str(q["created_at"]).left(16).replace("T", " "), _esc(q["idea"])]
	if str(q.get("why", "")) != "":
		txt += "\n[b]Why it could work:[/b] %s\n" % _esc(q["why"])
	if q.get("reviewed_by"):
		var stars := "★".repeat(int(q.get("overseer_score", 0))) + "☆".repeat(5 - int(q.get("overseer_score", 0)))
		txt += "\n[color=#8fd3ff][b]Overseer %s[/b] %s[/color]\n" % [stars, _esc(q.get("overseer_notes", ""))]
		if q["status"] == "turned_down" and q.get("team_feedback"):
			txt += "[color=%s]Told the team: %s[/color]\n" % [MUTED, _esc(q["team_feedback"])]
		txt += "[color=%s]Reviewed by %s[/color]\n" % [MUTED, _esc(q["reviewed_by"])]
	if not (q.get("first_steps", []) as Array).is_empty():
		txt += "\n[b]The village will do:[/b]\n"
		for i in (q["first_steps"] as Array).size():
			txt += "  %d. %s\n" % [i + 1, _esc(q["first_steps"][i])]
	if not (q.get("needs", []) as Array).is_empty():
		txt += "\n[b]You'd do:[/b]\n"
		for x in q["needs"]:
			txt += "  • %s\n" % _esc(x)
	if q.get("owner_note"):
		var auto := str(q["owner_note"]).begins_with("Started automatically")
		txt += "\n[color=%s]%s%s[/color]\n" % [MUTED, "" if auto else "Your note: ", _esc(q["owner_note"])]
	if q.get("archived_file"):
		txt += "\n[color=%s]Filed in Village Files/%s[/color]\n" % [MUTED, _esc(q["archived_file"])]
	if q.get("mission_id"):
		txt += "\n[color=%s]Running as order %s (see Orders).[/color]\n" % [MUTED, q["mission_id"]]
	t.text = txt
	v.add_child(t)
	if q["status"] == "pending":
		var note := LineEdit.new()
		note.placeholder_text = "Optional note for them (e.g. 'no cold calls', 'focus on local shops')"
		v.add_child(note)
		var row := HBoxContainer.new()
		v.add_child(row)
		var ok := Button.new()
		ok.text = "✓ Approve: make it a job"
		ok.pressed.connect(_decide.bind(str(q["id"]), "approve", note))
		row.add_child(ok)
		var no := Button.new()
		no.text = "✕ Decline"
		no.pressed.connect(_decide.bind(str(q["id"]), "decline", note))
		row.add_child(no)
	return card


func _decide(qid: String, action: String, note: LineEdit) -> void:
	VaultAPI.request_json(HTTPClient.METHOD_POST, "/api/quests/%s/%s" % [qid, action], func(_c, _d): refresh(),
		JSON.stringify({"note": note.text}))


static func _esc(s) -> String:
	return str(s).replace("[", "(").replace("]", ")")
