extends PanelContainer
## AI accounts: connect Claude with an API key. The key is typed here, sent only to the Vault backend on
## this PC (127.0.0.1), saved in config/secrets.json, and never shown again in full.

const AMBER := "#ffd35a"
const MUTED := "#9c917a"

var info: RichTextLabel
var key_edit: LineEdit
var cap: SpinBox
var test_model: OptionButton
var result: RichTextLabel
var make_overseer: Button
var remove_btn: Button
var status: Dictionary = {}
var ai_url: LineEdit
var ai_info: RichTextLabel


func _ready() -> void:
	anchor_left = 0.5
	anchor_right = 0.5
	offset_left = -360
	offset_right = 360
	offset_top = 58
	visible = false
	var v := VBoxContainer.new()
	v.add_theme_constant_override("separation", 8)
	add_child(v)
	var top := HBoxContainer.new()
	v.add_child(top)
	var title := Label.new()
	title.text = "AI ACCOUNTS"
	title.add_theme_font_size_override("font_size", 20)
	title.add_theme_color_override("font_color", Color(AMBER))
	title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	top.add_child(title)
	var close := Button.new()
	close.text = "Close ✕"
	close.pressed.connect(func(): visible = false)
	top.add_child(close)

	info = _rich()
	v.add_child(info)
	var how := _rich()
	how.text = ("[b]Connect Claude[/b]\n1. Go to [color=%s]console.anthropic.com[/color] → API Keys → Create key (this is separate from a Claude.ai subscription and billed per use).\n" % AMBER
		+ "2. Recommended: set a monthly spend limit there (Billing → Limits).\n"
		+ "3. Paste the key below and press Save. It stays on this PC.")
	v.add_child(how)
	var row := HBoxContainer.new()
	v.add_child(row)
	key_edit = LineEdit.new()
	key_edit.secret = true
	key_edit.placeholder_text = "sk-ant-…  (hidden while you type)"
	key_edit.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	row.add_child(key_edit)
	var save := Button.new()
	save.text = "Save key"
	save.pressed.connect(_save_key)
	row.add_child(save)
	remove_btn = Button.new()
	remove_btn.text = "Remove key"
	remove_btn.pressed.connect(func(): _put({"remove_key": true}))
	row.add_child(remove_btn)

	var trow := HBoxContainer.new()
	v.add_child(trow)
	var tl := Label.new()
	tl.text = "Test with:"
	trow.add_child(tl)
	test_model = OptionButton.new()
	for m in ["claude-sonnet-5-5", "claude-haiku-5-5", "claude-opus-5-5"]:
		test_model.add_item(m)
	trow.add_child(test_model)
	var test := Button.new()
	test.text = "Test connection"
	test.pressed.connect(_test)
	trow.add_child(test)
	result = _rich()
	v.add_child(result)

	make_overseer = Button.new()
	make_overseer.text = "Make Claude (Sonnet 5.5) the Overseer's brain"
	make_overseer.tooltip_text = "The Overseer reviews ideas, signs off reports and judges work. You can change it any time in Residents."
	make_overseer.pressed.connect(_make_overseer)
	v.add_child(make_overseer)

	var crow := HBoxContainer.new()
	v.add_child(crow)
	var cl := Label.new()
	cl.text = "Daily limit (Claude requests):"
	crow.add_child(cl)
	cap = SpinBox.new()
	cap.min_value = 1
	cap.max_value = 5000
	cap.step = 1
	crow.add_child(cap)
	var csave := Button.new()
	csave.text = "Save limit"
	csave.pressed.connect(func(): _put({"daily_cap": int(cap.value)}))
	crow.add_child(csave)

	var other := _rich()
	other.text = "[color=%s]ChatGPT (OpenAI): not built yet.[/color]" % MUTED
	v.add_child(other)

	v.add_child(HSeparator.new())
	var ah := _rich()
	ah.text = "[b]AI computer (Ollama)[/b]\n[color=%s]Where the local AI runs. Use this computer, or another one on your network that runs Ollama (like a PC with a graphics card: turn on \"Expose Ollama to the network\" in its Ollama settings).[/color]" % MUTED
	v.add_child(ah)
	var arow := HBoxContainer.new()
	v.add_child(arow)
	ai_url = LineEdit.new()
	ai_url.placeholder_text = "http://192.168.1.50:11434"
	ai_url.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	arow.add_child(ai_url)
	var asave := Button.new()
	asave.text = "Connect"
	asave.pressed.connect(func(): _set_ai(ai_url.text))
	arow.add_child(asave)
	var alocal := Button.new()
	alocal.text = "This computer"
	alocal.pressed.connect(func(): _set_ai("http://localhost:11434"))
	arow.add_child(alocal)
	ai_info = _rich()
	v.add_child(ai_info)


func open() -> void:
	visible = true
	refresh()


func refresh() -> void:
	_load_ai()
	VaultAPI.request_json(HTTPClient.METHOD_GET, "/api/providers", func(code, data):
		if code == 200 and data is Dictionary:
			_show(data))


func _show(st: Dictionary) -> void:
	status = st
	var a: Dictionary = st.get("anthropic", {})
	var u: Dictionary = st.get("usage_today", {})
	var tot: Dictionary = st.get("usage_total", {})
	var t := ""
	if a.get("connected"):
		t += "[color=#6fdc7a][b]Claude: connected ✓[/b][/color]  key %s (saved on %s)\n" % [a.get("key", "?"), a.get("key_source", "this PC")]
	else:
		t += "[color=#ff8a7a][b]Claude: not connected[/b][/color]\n"
	t += "[color=%s]Today: %d of %d Claude requests used (%d failed) · %d tokens in, %d out. All time: %d requests.[/color]" % [MUTED,
		int(u.get("requests", 0)), int(st.get("daily_cap", 0)), int(u.get("failed", 0)), int(u.get("input_tokens", 0)),
		int(u.get("output_tokens", 0)), int(tot.get("requests", 0))]
	info.text = t
	cap.value = int(st.get("daily_cap", 150))
	make_overseer.disabled = not a.get("connected", false)
	remove_btn.disabled = not a.get("connected", false)


func _save_key() -> void:
	var k := key_edit.text.strip_edges()
	if k == "":
		result.text = "[color=#ffb347]Paste the key first.[/color]"
		return
	_put({"api_key": k})
	key_edit.text = ""


func _put(body: Dictionary) -> void:
	VaultAPI.request_json(HTTPClient.METHOD_PUT, "/api/providers/anthropic", func(code, data):
		if code == 200 and data is Dictionary:
			_show(data)
			result.text = "[color=#6fdc7a]Saved.[/color]"
			VaultAPI.fetch_state()
		else:
			result.text = "[color=#ff6a5a]%s[/color]" % (data.get("error", "No answer from the Vault") if data is Dictionary else "No answer from the Vault"),
		JSON.stringify(body))


func _test() -> void:
	result.text = "[color=%s]Asking Claude…[/color]" % MUTED
	VaultAPI.request_json(HTTPClient.METHOD_POST, "/api/providers/anthropic/test", func(code, data):
		if code == 200 and data is Dictionary:
			var u: Dictionary = data.get("usage", {})
			result.text = "[color=#6fdc7a]Claude answered in %.1f s ✓[/color]" % float(u.get("seconds", 0))
			refresh()
		else:
			result.text = "[color=#ff6a5a]%s[/color]" % (data.get("error", "No answer") if data is Dictionary else "No answer (timed out)"),
		JSON.stringify({"model": test_model.get_item_text(test_model.selected)}), 90.0)


func _make_overseer() -> void:
	VaultAPI.request_json(HTTPClient.METHOD_PATCH, "/api/characters/overseer", func(code, data):
		if code == 200:
			result.text = "[color=#6fdc7a]The Overseer now thinks with Claude Sonnet 5.5. Ideas the residents agree on go to Claude for review first.[/color]"
			VaultAPI.fetch_state()
		else:
			result.text = "[color=#ff6a5a]%s[/color]" % (data.get("error", "No answer") if data is Dictionary else "No answer"),
		JSON.stringify({"provider": "anthropic", "model": "claude-sonnet-5-5"}))


func _rich() -> RichTextLabel:
	var r := RichTextLabel.new()
	r.bbcode_enabled = true
	r.fit_content = true
	r.scroll_active = false
	r.selection_enabled = true
	return r


func _load_ai() -> void:
	VaultAPI.request_json(HTTPClient.METHOD_GET, "/api/models", func(code, data):
		if code == 200 and data is Dictionary:
			_show_ai(data))
	# the address itself comes from the settings endpoint
	VaultAPI.request_json(HTTPClient.METHOD_GET, "/api/settings/models", func(code, data):
		if code == 200 and data is Dictionary:
			ai_url.text = str(data.get("ollama_url", "")))


func _show_ai(cat: Dictionary) -> void:
	var mode := str(cat.get("ai_mode", ""))
	var where: String = {"gpu": "this computer's graphics card", "cpu": "this computer's processor (no graphics card found: small models work best)",
		"remote": "another computer on your network"}.get(mode, "?")
	var ok := bool(cat.get("ollama_reachable", false))
	ai_info.text = ("[color=#6fdc7a]Connected.[/color] " if ok else "[color=#ff8a7a]Not reachable right now.[/color] ") + "The AI runs on " + where + "."


func _set_ai(url: String) -> void:
	var u := url.strip_edges()
	if u == "":
		return
	if not u.begins_with("http"):
		u = "http://" + u
	if u.count(":") < 2:
		u += ":11434"
	ai_info.text = "Connecting…"
	VaultAPI.request_json(HTTPClient.METHOD_PUT, "/api/settings/models", func(code, data):
		if code == 200:
			ai_url.text = u
			VaultAPI.request_json(HTTPClient.METHOD_GET, "/api/models", func(c2, cat):
				if c2 == 200 and cat is Dictionary:
					_show_ai(cat))
		else:
			ai_info.text = "[color=#ff8a7a]%s[/color]" % (data.get("error", "Couldn't save") if data is Dictionary else "Couldn't save"),
		JSON.stringify({"ollama_url": u}), 20.0)
