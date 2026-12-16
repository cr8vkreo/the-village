extends Node
## Connection to the Vault backend (shared by every view).
## - Normal HTTP requests for the full state, system info and owner controls.
## - A live Server-Sent Events stream (/api/stream) for positions and events.
## The game never changes the simulation itself; it only shows it and sends owner commands.

signal state_loaded(state: Dictionary)
signal tick(snapshot: Dictionary)
signal vault_event(ev: Dictionary)
signal connection_changed(connected: bool)
signal system_updated(info: Dictionary)
signal download_progress(status: Dictionary)
signal world_changed
signal quests_changed
signal questions_changed
signal files_changed
signal resources_updated(info: Dictionary)
signal god_changed
signal map_changed

const DEFAULT_URL := "http://127.0.0.1:8420"

var base_url := DEFAULT_URL
var connected := false

var _host := "127.0.0.1"
var _port := 8420
var _sse: HTTPClient
var _sse_state := 0          # 0 waiting, 1 connecting, 2 requesting, 3 streaming
var _bytes := PackedByteArray()
var _retry_at := 0.0
var _sys_timer := 0.0
var _state_pending := false


func _ready() -> void:
	var from_args := false
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--vault="):
			base_url = arg.substr(8)
			from_args = true
	if not from_args:
		var cfg := ConfigFile.new()
		if cfg.load("user://settings.cfg") == OK:
			base_url = str(cfg.get_value("vault", "url", DEFAULT_URL))
	base_url = base_url.strip_edges().trim_suffix("/")
	var hostport := base_url.replace("http://", "").split("/")[0]
	var parts := hostport.split(":")
	_host = parts[0]
	_port = int(parts[1]) if parts.size() > 1 else 80
	fetch_state()


func save_url(url: String) -> void:
	var cfg := ConfigFile.new()
	cfg.set_value("vault", "url", url)
	cfg.save("user://settings.cfg")


# ---------------------------------------------------------------- HTTP helpers
func request_json(method: int, path: String, callback: Callable, body: String = "", timeout: float = 15.0) -> void:
	var req := HTTPRequest.new()
	req.timeout = timeout
	add_child(req)
	req.request_completed.connect(_on_request_done.bind(req, callback))
	var headers := PackedStringArray(["Content-Type: application/json"])
	var err := req.request(base_url + path, headers, method, body)
	if err != OK:
		req.queue_free()
		callback.call(0, null)


func _on_request_done(result: int, code: int, _headers: PackedStringArray, data: PackedByteArray,
		req: HTTPRequest, callback: Callable) -> void:
	req.queue_free()
	if result != HTTPRequest.RESULT_SUCCESS:
		callback.call(0, null)
		return
	callback.call(code, JSON.parse_string(data.get_string_from_utf8()))


## Load a PNG from the backend as a texture. callback(texture or null)
func fetch_texture(path: String, callback: Callable, method: int = HTTPClient.METHOD_GET, body: String = "") -> void:
	var req := HTTPRequest.new()
	req.timeout = 60.0
	add_child(req)
	req.request_completed.connect(func(result: int, code: int, _h, data: PackedByteArray):
		req.queue_free()
		if result != HTTPRequest.RESULT_SUCCESS or code != 200:
			callback.call(null)
			return
		var img := Image.new()
		if img.load_png_from_buffer(data) != OK:
			callback.call(null)
			return
		callback.call(ImageTexture.create_from_image(img)))
	if req.request(base_url + path, PackedStringArray(["Content-Type: application/json"]), method, body) != OK:
		req.queue_free()
		callback.call(null)


func fetch_state() -> void:
	if _state_pending:
		return
	_state_pending = true
	request_json(HTTPClient.METHOD_GET, "/api/state", _on_state)


func _on_state(code: int, data) -> void:
	_state_pending = false
	if code == 200 and data is Dictionary:
		state_loaded.emit(data)
	else:
		get_tree().create_timer(2.0).timeout.connect(fetch_state)


func control(action: String, callback: Callable = Callable()) -> void:
	request_json(HTTPClient.METHOD_POST, "/api/control/" + action,
		callback if callback.is_valid() else func(_c, _d): pass, "{}")


func _on_system(code: int, data) -> void:
	if code == 200 and data is Dictionary:
		system_updated.emit(data)


# ---------------------------------------------------------------- live stream
func _process(delta: float) -> void:
	_sys_timer -= delta
	if _sys_timer <= 0.0:
		_sys_timer = 4.0
		request_json(HTTPClient.METHOD_GET, "/api/system", _on_system)
	_poll_stream()


func _now() -> float:
	return Time.get_ticks_msec() / 1000.0


func _poll_stream() -> void:
	match _sse_state:
		0:
			if _now() >= _retry_at:
				_sse = HTTPClient.new()
				if _sse.connect_to_host(_host, _port) == OK:
					_sse_state = 1
				else:
					_stream_failed()
		1:
			_sse.poll()
			var st := _sse.get_status()
			if st == HTTPClient.STATUS_CONNECTED:
				_sse.request(HTTPClient.METHOD_GET, "/api/stream", PackedStringArray(["Accept: text/event-stream"]))
				_sse_state = 2
			elif st != HTTPClient.STATUS_CONNECTING and st != HTTPClient.STATUS_RESOLVING:
				_stream_failed()
		2:
			_sse.poll()
			var st2 := _sse.get_status()
			if st2 == HTTPClient.STATUS_BODY:
				_sse_state = 3
				_bytes = PackedByteArray()
				_set_connected(true)
				fetch_state()
			elif st2 != HTTPClient.STATUS_REQUESTING:
				_stream_failed()
		3:
			_sse.poll()
			if _sse.get_status() != HTTPClient.STATUS_BODY:
				_stream_failed()
				return
			var chunk := _sse.read_response_body_chunk()
			while chunk.size() > 0:
				_bytes.append_array(chunk)
				chunk = _sse.read_response_body_chunk()
			_drain_blocks()


func _drain_blocks() -> void:
	var i := _bytes.find(10)
	while i != -1 and i + 1 < _bytes.size():
		if _bytes[i + 1] == 10:
			var block := _bytes.slice(0, i).get_string_from_utf8()
			_bytes = _bytes.slice(i + 2)
			_handle_block(block)
			i = _bytes.find(10)
		else:
			i = _bytes.find(10, i + 1)


func _handle_block(block: String) -> void:
	for line in block.split("\n"):
		if not line.begins_with("data: "):
			continue
		var msg = JSON.parse_string(line.substr(6))
		if not (msg is Dictionary):
			continue
		match str(msg.get("kind", "")):
			"hello", "tick":
				tick.emit(msg)
			"event":
				vault_event.emit(msg.get("event", {}))
			"characters_changed", "resync":
				fetch_state()
			"download":
				download_progress.emit(msg.get("status", {}))
			"world_changed":
				world_changed.emit()
			"quests_changed":
				quests_changed.emit()
			"questions_changed":
				questions_changed.emit()
			"files_changed", "briefs_changed":
				files_changed.emit()
			"resources":
				resources_updated.emit(msg)
			"god_changed":
				god_changed.emit()
			"map_changed":
				map_changed.emit()


func _stream_failed() -> void:
	if _sse:
		_sse.close()
	_sse_state = 0
	_retry_at = _now() + 2.0
	_set_connected(false)


func _set_connected(value: bool) -> void:
	if value != connected:
		connected = value
		connection_changed.emit(value)
