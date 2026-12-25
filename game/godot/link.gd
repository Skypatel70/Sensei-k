extends Node
## The connection to the Python side: one line of JSON per message.

signal received(message: Dictionary)
signal closed

var peer := StreamPeerTCP.new()
var waiting := PackedByteArray()
var was_open := false


func open(port: int) -> void:
	peer.connect_to_host("127.0.0.1", port)


func send(message: Dictionary) -> void:
	if peer.get_status() == StreamPeerTCP.STATUS_CONNECTED:
		peer.put_data((JSON.stringify(message) + "\n").to_utf8_buffer())


func _process(_delta: float) -> void:
	peer.poll()
	if peer.get_status() != StreamPeerTCP.STATUS_CONNECTED:
		if was_open:
			was_open = false
			closed.emit()
		return
	if not was_open:
		was_open = true
		peer.set_no_delay(true)
	var count := peer.get_available_bytes()
	if count <= 0:
		return
	waiting.append_array(peer.get_data(count)[1])
	var end := waiting.rfind(10)
	if end < 0:
		return
	var lines := waiting.slice(0, end).get_string_from_utf8().split("\n")
	waiting = waiting.slice(end + 1)
	# Only the newest body matters if several arrived in one frame.
	var state := {}
	for line in lines:
		var message: Variant = JSON.parse_string(line)
		if message is not Dictionary:
			continue
		if message.t == "state":
			state = message
		else:
			received.emit(message)
	if state:
		received.emit(state)
