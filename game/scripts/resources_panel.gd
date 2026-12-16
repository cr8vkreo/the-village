extends PanelContainer
## PC load: what the village is costing your computer right now, and plain warnings when it's too much.

const COLORS := {"ok": "#6fdc7a", "busy": "#ffd35a", "strained": "#ffa24a", "overloaded": "#ff5a4a"}

var bars: Dictionary = {}
var title: Label
var warnings: RichTextLabel
var detail: RichTextLabel


func _ready() -> void:
	anchor_left = 1.0
	anchor_right = 1.0
	offset_left = -420
	offset_right = -12
	offset_top = 58
	visible = false
	var v := VBoxContainer.new()
	add_child(v)
	var top := HBoxContainer.new()
	v.add_child(top)
	title = Label.new()
	title.add_theme_font_size_override("font_size", 18)
	title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	top.add_child(title)
	var close := Button.new()
	close.text = "Close ✕"
	close.pressed.connect(func(): visible = false)
	top.add_child(close)
	for k in [["cpu", "Processor"], ["ram", "Memory (RAM)"], ["gpu", "Graphics card busy"], ["vram", "Graphics memory"],
			["ai", "AI slots in use"]]:
		var row := HBoxContainer.new()
		v.add_child(row)
		var l := Label.new()
		l.text = k[1]
		l.custom_minimum_size.x = 150
		row.add_child(l)
		var bar := ProgressBar.new()
		bar.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		bar.custom_minimum_size.y = 18
		row.add_child(bar)
		bars[k[0]] = bar
	detail = RichTextLabel.new()
	detail.bbcode_enabled = true
	detail.fit_content = true
	detail.scroll_active = false
	v.add_child(detail)
	warnings = RichTextLabel.new()
	warnings.bbcode_enabled = true
	warnings.fit_content = true
	warnings.scroll_active = false
	v.add_child(warnings)


func show_info(info: Dictionary) -> void:
	var m: Dictionary = info.get("metrics", {})
	var level := str(info.get("level", "ok"))
	title.text = "PC LOAD: " + str(info.get("label", "")).to_upper()
	title.add_theme_color_override("font_color", Color(COLORS.get(level, "#ffffff")))
	_bar("cpu", float(m.get("cpu_pct", 0)))
	_bar("ram", float(m.get("ram_pct", 0)))
	_bar("gpu", float(m.get("gpu_util_pct", 0)) if m.get("gpu_util_pct") != null else 0.0)
	var vt = m.get("vram_total_mb")
	_bar("vram", 100.0 * float(m.get("vram_used_mb", 0)) / float(vt) if vt else 0.0)
	_bar("ai", 100.0 * float(m.get("ai_active", 0)) / max(1.0, float(m.get("ai_slots", 2))))
	var t := "[color=#9c917a]"
	t += "Residents: %d (about %d suit this PC)\n" % [int(m.get("residents", 0)), int(m.get("recommended_residents", 0))]
	t += "AI: %d/%d busy, %d waiting, average wait %.0f s, average answer %.0f s\n" % [int(m.get("ai_active", 0)),
		int(m.get("ai_slots", 2)), int(m.get("ai_queued", 0)), float(m.get("ai_avg_wait_s", 0)), float(m.get("ai_avg_run_s", 0))]
	if m.get("gpu_name"):
		t += "Graphics card: %s\n" % m["gpu_name"]
	t += "Models in use: %s[/color]" % ", ".join(PackedStringArray(m.get("models_in_use", [])))
	detail.text = t
	var w := ""
	for x in info.get("warnings", []):
		w += "\n[color=%s][b]%s[/b][/color]\n%s\n[color=#9c917a]What helps: %s[/color]\n" % [
			COLORS.get(x["level"], "#ffffff"), x["title"], x["detail"], x["fix"]]
	warnings.text = w if w != "" else "\n[color=#6fdc7a]Everything is running smoothly.[/color]"


func _bar(k: String, pct: float) -> void:
	var bar: ProgressBar = bars[k]
	bar.value = clamp(pct, 0.0, 100.0)
	var c := Color("#6fdc7a") if pct < 75 else (Color("#ffd35a") if pct < 90 else Color("#ff5a4a"))
	var sb := StyleBoxFlat.new()
	sb.bg_color = c
	bar.add_theme_stylebox_override("fill", sb)
