extends "res://main.gd"
## For checking pictures without a camera or a fast computer. Plays a file of
## recorded messages at 30 steps a second and draws only the asked frames.
## godot --path godot --fixed-fps 30 res://replay.tscn -- --file=x.jsonl --out=folder --frames=10,20

var lines: PackedStringArray
var out := ""
var frames: Array = []
var frame := 0
var at_line := 0
var measure := false          # prints how far the attack is from the block and the body
var trace: FileAccess        # where every joint of both fighters is, picture by picture
var until := 0                 # stop after this picture; needs no --frames, so nothing is drawn
var slow := 1                  # pictures to each recorded step; raise --fixed-fps to match
var close_up: Variant = null    # degrees round the fight, or null for the game's own view


func _ready() -> void:
	seed(1)                 # the same fight every time
	super()
	RenderingServer.render_loop_enabled = false
	hud.big_until = 1e9
	for a in OS.get_cmdline_user_args():
		if a.begins_with("--file="):
			lines = FileAccess.get_file_as_string(a.trim_prefix("--file=")).split("\n", false)
		elif a.begins_with("--out="):
			out = a.trim_prefix("--out=")
		elif a.begins_with("--trace="):
			trace = FileAccess.open(a.trim_prefix("--trace="), FileAccess.WRITE)
		elif a == "--measure":
			measure = true
		elif a.begins_with("--until="):
			until = int(a.trim_prefix("--until="))
		elif a.begins_with("--slow="):
			slow = int(a.trim_prefix("--slow="))
		elif a.begins_with("--close="):
			close_up = float(a.trim_prefix("--close="))
			hud.visible = false
		elif a.begins_with("--frames="):
			frames = Array(a.trim_prefix("--frames=").split(",")).map(func(f: String) -> int: return int(f))


func _process(delta: float) -> void:
	while at_line < lines.size():
		var message: Dictionary = JSON.parse_string(lines[at_line])
		if message.frame > frame / slow:
			break
		_received(message)
		at_line += 1
	super(delta)
	if measure and enemy and enemy.mode in ["attack", "meet_block", "deflected", "landed", "blocked", "half_blocked", "guard", "hurt"]:
		var tip: Vector3 = enemy.bone_at(enemy.limb())
		var root: Vector3 = enemy.bone_at(enemy.lower())
		var block := Geometry3D.get_closest_points_between_segments(root, tip, enemy.fist, enemy.elbow)
		print("GAP %d %s body %.2f block %.2f arm %.2f done %.2f feet %.2f %.2f" % [frame, enemy.mode, (tip - player.bone_at("hips")).dot(enemy.way()),
			block[0].distance_to(block[1]), (block[1] - player.bone_at("hips")).dot(enemy.way()), enemy.shown_part,
			enemy.bone_at("foot_L").y - enemy.rest.foot_L.y, enemy.bone_at("foot_R").y - enemy.rest.foot_R.y])
	if trace:
		_trace()
	if close_up != null:       # for looking at how two bodies meet
		var other: Vector3 = player.position
		var way := Vector3.FORWARD
		for child in get_children():
			if child is Enemy and (other == player.position or child.distance < 2.5):
				other = child.position
				way = child.way()
		var middle := (player.position + other) / 2.0 + Vector3(0, 0.85, 0)
		camera.fov = 40
		camera.position = middle + way.rotated(Vector3.UP, deg_to_rad(close_up)) * 2.3 + Vector3(0, 0.15, 0)
		camera.look_at(middle)
	if frame in frames:
		_draw_one.call_deferred(frame)
	frame += 1
	if frame > (until if frames.is_empty() else frames.max() + 1):
		get_tree().quit()


func _draw_one(number: int) -> void:
	RenderingServer.force_draw()
	get_viewport().get_texture().get_image().save_jpg("%s/%04d.jpg" % [out, number], 0.88)
	print("frame ", number, " ", state.phase, " ", enemy.mode if enemy else "-")


## So that a film of the fight can be given its sound.
func _sound(name: String, louder := 0.0) -> void:
	super(name, louder)
	print("SOUND ", frame, " ", name, " ", louder)


func _trace() -> void:
	var line := {"frame": frame, "pace": pace, "shot": shot}
	for child in get_children():
		if child is Fighter and child.visible and child != ghost:
			var bones := {}
			for i in child.skeleton.get_bone_count():
				var t: Transform3D = child.skeleton.global_transform * child.skeleton.get_bone_global_pose(i)
				var q := t.basis.get_rotation_quaternion()
				bones[child.skeleton.get_bone_name(i)] = [t.origin.x, t.origin.y, t.origin.z, q.x, q.y, q.z, q.w]
			var name := "player" if child == player else "enemy %.0f" % child.degrees
			line[name] = {"mode": child.mode if child is Enemy else "clip %.1f" % child.clip_at, "bones": bones}
	line.camera = [camera.position.x, camera.position.y, camera.position.z, camera.fov]
	trace.store_line(JSON.stringify(line))
