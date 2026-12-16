extends PanelContainer
## Talking with a villager in person. They stop what they're doing while you talk (and go back to their day a
## few minutes after you leave). Each answer uses that villager's own AI model.

var cid := ""
var title: Label
var log_box: RichTextLabel
var input: LineEdit
var send_btn: Button
var owner_name := "The GOD"


func _ready() -> void:
	anchor_left = 0.5
	anchor_right = 0.5
	anchor_top = 1.0
	anchor_bottom = 1.0
	offset_left = -330
	offset_right = 330
	offset_top = -300
	offset_bottom = -40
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
	close.text = "Leave ✕"
	close.pressed.connect(close_chat)
	top.add_child(close)
	log_box = RichTextLabel.new()
	log_box.bbcode_enabled = true
	log_box.scroll_following = true
	log_box.size_flags_vertical = Control.SIZE_EXPAND_FILL
	vb.add_child(log_box)
	var row := HBoxContainer.new()
	vb.add_child(row)
	input = LineEdit.new()
	input.placeholder_text = "Say something..."
	input.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	input.text_submitted.connect(func(_t): _send())
	row.add_child(input)
	send_btn = Button.new()
	send_btn.text = "Say"
	send_btn.pressed.connect(_send)
	row.add_child(send_btn)


func open_chat(id: String, name_: String) -> void:
	cid = id
	title.text = "Talking with " + name_
	log_box.text = ""
	visible = true
	input.grab_focus()
	VaultAPI.request_json(HTTPClient.METHOD_GET, "/api/chat/" + cid, func(code, data):
		if code == 200 and data is Dictionary:
			_show(data.get("history", []), name_))


func _show(history: Array, name_: String) -> void:
	log_box.text = ""
	for h in history:
		var mine := str(h.get("from")) == "owner"
		log_box.append_text("[color=%s][b]%s:[/b][/color] %s\n" % ["#ffd35a" if mine else "#9fd8ff",
			owner_name if mine else name_, str(h.get("text", ""))])


func _send() -> void:
	var text := input.text.strip_edges()
	if text == "" or cid == "":
		return
	input.text = ""
	send_btn.disabled = true
	log_box.append_text("[color=#ffd35a][b]%s:[/b][/color] %s\n[color=#888888](thinking...)[/color]\n" % [owner_name, text])
	var who := title.text.trim_prefix("Talking with ")
	VaultAPI.request_json(HTTPClient.METHOD_POST, "/api/chat/" + cid, func(code, data):
		send_btn.disabled = false
		if code == 200 and data is Dictionary:
			_show(data.get("history", []), who)
		else:
			log_box.append_text("[color=#ff8a7a]%s[/color]\n" % (str(data.get("error", "No answer.")) if data is Dictionary else "No answer.")),
		JSON.stringify({"text": text}))


func close_chat() -> void:
	if cid != "":
		VaultAPI.request_json(HTTPClient.METHOD_POST, "/api/chat/" + cid, func(_c, _d): pass, JSON.stringify({"end": true}))
	cid = ""
	visible = false
