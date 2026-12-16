extends PanelContainer
## Left-side panel with two tabs:
##   Orders - give the Overseer an order, follow each mission's tasks and read the final report.
##   Comms  - every conversation in the Vault, live, with full transcripts and what came out of them.

var profiles: Dictionary = {}        # filled by main.gd (id -> profile)

var tabs: TabContainer
var order_box: TextEdit
var send_btn: Button
var order_status: Label
var mission_list: VBoxContainer
var mission_view: RichTextLabel
var conv_list: VBoxContainer
var conv_view: RichTextLabel

var _open_mission := ""
var _open_conv := ""
var _refresh_orders_at := 0.0
var _refresh_comms_at := 0.0

const AMBER := "#ffd35a"
const MUTED := "#9c917a"
const STATUS_COLOR := {"planning": "#8fd3ff", "in_progress": "#ffd35a", "reporting": "#ffd35a", "completed": "#6fdc7a",
	"failed": "#ff6a5a", "assigned": "#c9c2ae", "under_review": "#e0a8ff", "revision_requested": "#ffb347",
	"blocked": "#ff6a5a", "active": "#6fdc7a", "ended": "#c9c2ae", "interrupted": "#ffb347"}


func _ready() -> void:
	anchor_top = 0.0
	anchor_bottom = 1.0
	offset_left = 12
	offset_right = 492
	offset_top = 58
	offset_bottom = -160
	visible = false
	tabs = TabContainer.new()
	tabs.size_flags_vertical = Control.SIZE_EXPAND_FILL
	add_child(tabs)
	_build_orders()
	_build_comms()
	tabs.tab_changed.connect(func(_i): _refresh_now())


func _build_orders() -> void:
	var box := VBoxContainer.new()
	box.name = "Orders"
	tabs.add_child(box)
	var hint := Label.new()
	hint.text = "Give the Overseer an order:"
	box.add_child(hint)
	order_box = TextEdit.new()
	order_box.custom_minimum_size = Vector2(0, 80)
	order_box.wrap_mode = TextEdit.LINE_WRAPPING_BOUNDARY
	order_box.placeholder_text = "e.g. Put together a one-page guide to storing potatoes for the winter."
	box.add_child(order_box)
	var row := HBoxContainer.new()
	box.add_child(row)
	send_btn = Button.new()
	send_btn.text = "Send order"
	send_btn.pressed.connect(_send_order)
	row.add_child(send_btn)
	order_status = Label.new()
	order_status.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	order_status.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	row.add_child(order_status)
	var split := VSplitContainer.new()
	split.size_flags_vertical = Control.SIZE_EXPAND_FILL
	box.add_child(split)
	var scroll := ScrollContainer.new()
	scroll.custom_minimum_size = Vector2(0, 90)
	split.add_child(scroll)
	split.split_offset = -200
	mission_list = VBoxContainer.new()
	mission_list.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	scroll.add_child(mission_list)
	mission_view = _rich()
	split.add_child(mission_view)


func _build_comms() -> void:
	var box := VSplitContainer.new()
	box.name = "Comms"
	tabs.add_child(box)
	var scroll := ScrollContainer.new()
	scroll.custom_minimum_size = Vector2(0, 160)
	box.add_child(scroll)
	conv_list = VBoxContainer.new()
	conv_list.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	scroll.add_child(conv_list)
	conv_view = _rich()
	box.add_child(conv_view)


func _rich() -> RichTextLabel:
	var r := RichTextLabel.new()
	r.bbcode_enabled = true
	r.scroll_following = false
	r.size_flags_vertical = Control.SIZE_EXPAND_FILL
	r.custom_minimum_size = Vector2(0, 200)
	r.selection_enabled = true
	return r


func show_tab(name_: String) -> void:
	if visible and tabs.get_current_tab_control().name == name_:
		visible = false
		return
	visible = true
	tabs.current_tab = 0 if name_ == "Orders" else 1
	_refresh_now()


# ---------------------------------------------------------------- orders
func _send_order() -> void:
	var text := order_box.text.strip_edges()
	if text.length() < 3:
		order_status.text = "Type an order first."
		return
	send_btn.disabled = true
	order_status.text = "Sending…"
	VaultAPI.request_json(HTTPClient.METHOD_POST, "/api/missions", _on_sent, JSON.stringify({"instruction": text}))


func _on_sent(code: int, data) -> void:
	send_btn.disabled = false
	if code == 201:
		order_box.text = ""
		order_status.text = "Sent. The Overseer is planning it."
		_open_mission = str(data["id"])
		_refresh_now()
	else:
		order_status.text = "Could not send: %s" % (data.get("error", "no connection") if data is Dictionary else "no connection")


func _load_missions() -> void:
	VaultAPI.request_json(HTTPClient.METHOD_GET, "/api/missions", _on_missions)


func _on_missions(code: int, data) -> void:
	if code != 200 or not (data is Array):
		return
	for c in mission_list.get_children():
		c.queue_free()
	if data.is_empty():
		var l := Label.new()
		l.text = "No orders yet."
		mission_list.add_child(l)
	for m in data:
		var b := Button.new()
		var counts: Dictionary = m.get("task_counts", {})
		var total := 0
		for k in counts:
			total += int(counts[k])
		b.text = "[%s] %s  (%d/%d tasks done)" % [str(m["status"]).replace("_", " "), str(m["instruction"]).left(60),
			int(counts.get("completed", 0)), total]
		b.alignment = HORIZONTAL_ALIGNMENT_LEFT
		b.clip_text = true
		b.pressed.connect(_select_mission.bind(str(m["id"])))
		mission_list.add_child(b)
	if _open_mission == "" and not data.is_empty():
		_open_mission = str(data[0]["id"])
	if _open_mission != "":
		VaultAPI.request_json(HTTPClient.METHOD_GET, "/api/missions/" + _open_mission, _on_mission)


func _on_mission(code: int, m) -> void:
	if code != 200 or not (m is Dictionary):
		return
	var t := "[font_size=18][color=%s][b]%s[/b][/color][/font_size]\n" % [AMBER, _esc(m["instruction"])]
	t += "Status: [color=%s]%s[/color]\n" % [STATUS_COLOR.get(m["status"], "#ffffff"), str(m["status"]).replace("_", " ")]
	if m.get("error"):
		t += "[color=#ff6a5a]%s[/color]\n" % _esc(m["error"])
	var plan = m.get("plan")
	if plan is Dictionary:
		t += "\n[b]Overseer's understanding:[/b] %s\n" % _esc(plan.get("understanding", ""))
	if not (m["tasks"] as Array).is_empty():
		t += "\n[b]Tasks[/b]\n"
	for task in m["tasks"]:
		var who := _name(task.get("assigned_to"))
		t += "• [color=%s]%s[/color]  %s — %s" % [STATUS_COLOR.get(task["status"], "#ffffff"),
			str(task["status"]).replace("_", " "), _esc(task["title"]), who]
		if task.get("collaborate_with", "none") != "none":
			t += " [color=%s](brainstorms with the %s)[/color]" % [MUTED, task["collaborate_with"]]
		if int(task.get("revision_count", 0)) > 0:
			t += " [color=#ffb347](revised %d×)[/color]" % int(task["revision_count"])
		t += "\n"
		var out = task.get("actual_output")
		if out is Dictionary and task["status"] == "completed":
			t += "[color=#d8cfb8][i]%s[/i][/color]\n" % _esc(str(out.get("result", "")).left(500))
		if task.get("review_notes"):
			t += "[color=%s]Overseer: %s[/color]\n" % [MUTED, _esc(str(task["review_notes"]).left(200))]
		if task.get("errors") and task["status"] in ["failed", "blocked"]:
			t += "[color=#ff6a5a]%s[/color]\n" % _esc(str(task["errors"]).left(200))
	var rep = m.get("report")
	if rep is Dictionary:
		t += "\n[font_size=17][color=%s][b]Final report[/b][/color][/font_size]\n%s\n" % [AMBER, _esc(rep.get("summary", ""))]
		if str(rep.get("deliverable", "")) != "":
			t += "\n[font_size=17][color=%s][b]The deliverable[/b][/color][/font_size]\n[color=%s]%s[/color]\n%s\n" % [
				AMBER, MUTED, _esc(rep.get("deliverable_source", "")), _esc(rep["deliverable"])]
		for section in [["Highlights", "highlights"], ["Caveats", "caveats"], ["Next steps", "next_steps"]]:
			var items: Array = rep.get(section[1], [])
			if not items.is_empty():
				t += "\n[b]%s[/b]\n" % section[0]
				for it in items:
					t += "• %s\n" % _esc(str(it))
	mission_view.text = t


# ---------------------------------------------------------------- comms
func _load_comms() -> void:
	VaultAPI.request_json(HTTPClient.METHOD_GET, "/api/conversations?limit=30", _on_convs)


func _on_convs(code: int, data) -> void:
	if code != 200 or not (data is Array):
		return
	for c in conv_list.get_children():
		c.queue_free()
	if data.is_empty():
		var l := Label.new()
		l.text = "No conversations yet. They start when residents work together, report, or meet on a break."
		l.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		conv_list.add_child(l)
	for c in data:
		var names := []
		for p in c["participants"]:
			names.append(_name(p).get_slice(" ", 0))
		var b := Button.new()
		var live := "● " if c["status"] == "active" else ""
		b.text = "%s[%s] %s: %s (%d lines)" % [live, c["kind"], " & ".join(names), str(c["topic"]).left(48), int(c["lines"])]
		b.alignment = HORIZONTAL_ALIGNMENT_LEFT
		b.clip_text = true
		b.pressed.connect(_select_conv.bind(str(c["id"])))
		conv_list.add_child(b)
	if _open_conv == "" and not data.is_empty():
		_open_conv = str(data[0]["id"])
	if _open_conv != "":
		VaultAPI.request_json(HTTPClient.METHOD_GET, "/api/conversations/" + _open_conv, _on_conv)


func _on_conv(code: int, c) -> void:
	if code != 200 or not (c is Dictionary):
		return
	var names := []
	for p in c["participants"]:
		names.append(_name(p))
	var t := "[font_size=17][color=%s][b]%s[/b][/color][/font_size]\n" % [AMBER, _esc(c["topic"])]
	t += "[color=%s]%s · %s · %s[/color]\n\n" % [MUTED, c["kind"], " & ".join(names), str(c["status"])
		+ (" (" + str(c["end_reason"]) + ")" if c.get("end_reason") else "")]
	for msg in c["messages"]:
		t += "[b][color=%s]%s:[/color][/b] %s\n\n" % [_color_for(msg["speaker_id"]), _name(msg["speaker_id"]).get_slice(" ", 0),
			_esc(msg["text"])]
	var o = c.get("outcome")
	if o is Dictionary:
		t += "[color=%s][b]Outcome:[/b][/color] %s\n" % [AMBER, _esc(o.get("summary", ""))]
		for idea in o.get("ideas", []):
			t += "• %s\n" % _esc(str(idea))
		if str(o.get("agreed_approach", "")) != "":
			t += "[b]Agreed:[/b] %s\n" % _esc(o["agreed_approach"])
	conv_view.text = t


# ---------------------------------------------------------------- live updates
func on_event(ev: Dictionary) -> void:
	var ty := str(ev.get("type", ""))
	var now := Time.get_ticks_msec() / 1000.0
	if ty in ["mission", "task", "review"]:
		_refresh_orders_at = now + 0.4
	if ty in ["message", "conversation", "suggestion"]:
		_refresh_comms_at = now + 0.4
		var data: Dictionary = ev.get("data", {})
		if ty == "conversation" and data.get("event") == "start":
			_open_conv = str(data.get("conversation_id", _open_conv))   # follow the newest conversation


func _process(_d: float) -> void:
	if not visible:
		return
	var now := Time.get_ticks_msec() / 1000.0
	if _refresh_orders_at > 0 and now >= _refresh_orders_at and tabs.current_tab == 0:
		_refresh_orders_at = 0
		_load_missions()
	if _refresh_comms_at > 0 and now >= _refresh_comms_at and tabs.current_tab == 1:
		_refresh_comms_at = 0
		_load_comms()


func _select_mission(id: String) -> void:
	_open_mission = id
	_refresh_now()


func _select_conv(id: String) -> void:
	_open_conv = id
	_refresh_now()


func _refresh_now() -> void:
	if tabs.current_tab == 0:
		_load_missions()
	else:
		_load_comms()


func _name(id) -> String:
	if id == null:
		return "?"
	return str(profiles.get(str(id), {}).get("name", str(id)))


func _color_for(id) -> String:
	var ap: Dictionary = profiles.get(str(id), {}).get("appearance", {})
	var c := Color(str(ap.get("suit", "#8fd3ff"))).lightened(0.35)
	return "#" + c.to_html(false)


static func _esc(s) -> String:
	return str(s).replace("[", "[lb]")
