extends PanelContainer
## Village Files: where your files, businesses, objectives, finished work and declined quests live.
## Buttons open the real folders on this computer. Summaries were written by the receptionist (AI).

const AMBER := "#ffd35a"
const MUTED := "#9c917a"

var info_label: RichTextLabel
var docs_box: VBoxContainer
var briefs_box: VBoxContainer
var status_label: RichTextLabel
var root_path := ""


func _ready() -> void:
	anchor_left = 0.5
	anchor_right = 0.5
	anchor_bottom = 1.0
	offset_left = -400
	offset_right = 400
	offset_top = 58
	offset_bottom = -40
	visible = false
	var v := VBoxContainer.new()
	v.add_theme_constant_override("separation", 6)
	add_child(v)
	var top := HBoxContainer.new()
	v.add_child(top)
	var title := Label.new()
	title.text = "VILLAGE FILES"
	title.add_theme_font_size_override("font_size", 20)
	title.add_theme_color_override("font_color", Color(AMBER))
	title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	top.add_child(title)
	var close := Button.new()
	close.text = "Close ✕"
	close.pressed.connect(func(): visible = false)
	top.add_child(close)
	info_label = _rich()
	v.add_child(info_label)

	var row := HFlowContainer.new()
	v.add_child(row)
	for pair in [["Open Village Files", ""], ["Inbox", "Inbox"], ["Library", "Library"],
			["My Businesses", "My Businesses"], ["Objectives", "Objectives.md"], ["Finished Work", "Finished Work"],
			["Archive", "Archive"]]:
		var b := Button.new()
		b.text = pair[0]
		b.tooltip_text = "Open it on this computer"
		b.pressed.connect(_open.bind(pair[1]))
		row.add_child(b)
	var row2 := HBoxContainer.new()
	v.add_child(row2)
	var scan := Button.new()
	scan.text = "Look for new files now"
	scan.pressed.connect(func():
		VaultAPI.request_json(HTTPClient.METHOD_POST, "/api/files/scan", func(_c, _d): refresh()))
	row2.add_child(scan)
	var meet := Button.new()
	meet.text = "Hold the evening meeting now"
	meet.tooltip_text = "June collects today's ideas and the Overseer writes his brief (his big model will work for a few minutes)"
	meet.pressed.connect(func():
		VaultAPI.request_json(HTTPClient.METHOD_POST, "/api/meeting", func(code, data):
			status_label.text = "[color=#6fdc7a]The meeting is starting in the Town Square.[/color]" if code == 200 \
				else "[color=#ff8a7a]%s[/color]" % (data.get("error", "Couldn't start it") if data is Dictionary else "?")))
	row2.add_child(meet)
	status_label = _rich()
	v.add_child(status_label)

	var scroll := ScrollContainer.new()
	scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	v.add_child(scroll)
	var inner := VBoxContainer.new()
	inner.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	inner.add_theme_constant_override("separation", 6)
	scroll.add_child(inner)
	var bh := Label.new()
	bh.text = "THE OVERSEER'S DAILY BRIEFS"
	bh.add_theme_color_override("font_color", Color(AMBER))
	inner.add_child(bh)
	briefs_box = VBoxContainer.new()
	inner.add_child(briefs_box)
	var dh := Label.new()
	dh.text = "WHAT'S IN THE LIBRARY"
	dh.add_theme_color_override("font_color", Color(AMBER))
	inner.add_child(dh)
	docs_box = VBoxContainer.new()
	docs_box.add_theme_constant_override("separation", 4)
	inner.add_child(docs_box)
	VaultAPI.files_changed.connect(func():
		if visible:
			refresh())


func _rich() -> RichTextLabel:
	var r := RichTextLabel.new()
	r.bbcode_enabled = true
	r.fit_content = true
	r.scroll_active = false
	return r


func open() -> void:
	visible = true
	refresh()


func refresh() -> void:
	VaultAPI.request_json(HTTPClient.METHOD_GET, "/api/files", func(code, data):
		if code == 200 and data is Dictionary:
			_show(data))
	VaultAPI.request_json(HTTPClient.METHOD_GET, "/api/briefs", func(code, data):
		if code == 200 and data is Array:
			_show_briefs(data))


func _open(rel: String) -> void:
	if root_path == "":
		return
	var p := root_path if rel == "" else root_path.path_join(rel)
	OS.shell_open(p)


func _show(d: Dictionary) -> void:
	root_path = str(d.get("root", ""))
	var f: Dictionary = d.get("folders", {})
	var inbox := int(d.get("inbox", 0))
	var rec := str(d.get("receptionist", "")) if d.get("receptionist") else "nobody (add a receptionist in Residents)"
	info_label.text = ("[color=%s]Folder on this computer:[/color] %s\n" % [MUTED, root_path]
		+ "Drop files in the [b]Inbox[/b]: %s reads them, writes a short summary and shelves them in the Library. " % rec
		+ "Write your goals in [b]Objectives.md[/b] and one note per business in [b]My Businesses[/b]. "
		+ "Finished work and the daily briefs land in [b]Finished Work[/b]; declined quests go to the [b]Archive[/b].\n"
		+ "[color=%s]Inbox: %d waiting · Library: %d · My Businesses: %d · Finished Work: %d · waiting for a summary: %d%s[/color]" % [
			AMBER if inbox > 0 else MUTED, inbox, int(f.get("Library", 0)), int(f.get("My Businesses", 0)),
			int(f.get("Finished Work", 0)), int(d.get("waiting_summary", 0)),
			(" · can't read: %d" % int(d.get("unreadable", 0))) if int(d.get("unreadable", 0)) > 0 else ""])
	for c in docs_box.get_children():
		c.queue_free()
	var docs: Array = d.get("documents", [])
	if docs.is_empty():
		var l := Label.new()
		l.text = "Nothing yet. Drop a file in the Inbox to start the Library."
		docs_box.add_child(l)
		return
	for doc in docs.slice(0, 60):
		var t := _rich()
		var where := str(doc["folder"]) + ((" / " + str(doc["category"])) if doc.get("category") and doc["folder"] == "Library" else "")
		var txt := "[b]%s[/b]  [color=%s]%s · %s[/color]" % [_esc(doc["title"]), MUTED, _esc(where), str(doc["kind"])]
		if doc.get("summary"):
			txt += "\n[color=#cfc6ae]%s[/color] [color=%s](summary by the receptionist, AI)[/color]" % [_esc(doc["summary"]), MUTED]
		elif str(doc.get("status")) == "unreadable":
			txt += "\n[color=#ffb347]%s[/color]" % _esc(doc.get("note", "Can't be read yet."))
		elif str(doc.get("status")) == "new":
			txt += "\n[color=%s]Waiting for the receptionist to read it.[/color]" % MUTED
		t.text = txt
		var row := HBoxContainer.new()
		t.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		row.add_child(t)
		var ob := Button.new()
		ob.text = "Open"
		ob.pressed.connect(_open.bind(str(doc["path"])))
		row.add_child(ob)
		docs_box.add_child(row)


func _show_briefs(briefs: Array) -> void:
	for c in briefs_box.get_children():
		c.queue_free()
	if briefs.is_empty():
		var l := Label.new()
		l.text = "None yet. Every evening June collects the day's ideas and the Overseer writes one."
		l.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		briefs_box.add_child(l)
		return
	for b in briefs.slice(0, 8):
		var row := HBoxContainer.new()
		var t := _rich()
		t.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		t.text = "[b]Day %d[/b]  %s" % [int(b["day"]), _esc(b["title"])]
		row.add_child(t)
		if b.get("file"):
			var ob := Button.new()
			ob.text = "Open"
			ob.pressed.connect(_open.bind(str(b["file"])))
			row.add_child(ob)
		briefs_box.add_child(row)


static func _esc(s) -> String:
	return str(s).replace("[", "(").replace("]", ")")
