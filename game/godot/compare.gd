extends "res://main.gd"
## Checks how well the fighter follows tracked bodies. Shows only the fighter,
## seen from where the camera stood, and writes where its joints ended up.
## godot --path godot --fixed-fps 30 res://compare.tscn -- --file=bodies.jsonl --out=folder --frames=10,20
## With --fixed-fps 120 and --draws=4 it moves as on a fast screen: four pictures to each tracked body.

var bodies: PackedStringArray
var out := ""
var frames: Array = []
var frame := 0
var draws := 1
var drawn := 0
var joints: FileAccess


func _ready() -> void:
	super()
	RenderingServer.render_loop_enabled = false
	hud.visible = false
	for a in OS.get_cmdline_user_args():
		if a.begins_with("--file="):
			bodies = FileAccess.get_file_as_string(a.trim_prefix("--file=")).split("\n", false)
		elif a.begins_with("--out="):
			out = a.trim_prefix("--out=")
		elif a.begins_with("--frames="):
			frames = Array(a.trim_prefix("--frames=").split(",")).map(func(f: String) -> int: return int(f))
		elif a.begins_with("--draws="):
			draws = int(a.trim_prefix("--draws="))
	joints = FileAccess.open(out + "/joints.jsonl", FileAccess.WRITE)


func _process(delta: float) -> void:
	if frame >= bodies.size():
		joints.close()
		get_tree().quit()
		return
	if drawn == 0:
		var points: Variant = JSON.parse_string(bodies[frame])
		if points != null:
			player.track(Poses.from_body(points.body), points.feet)
			if points.get("clip") != null:
				player.play(points.clip.at, points.clip.mix)
	player.follow(delta)
	var row := {}
	for bone in ["hips", "chest", "head", "upperarm_L", "forearm_L", "hand_L", "upperarm_R", "forearm_R", "hand_R",
			"thigh_L", "shin_L", "foot_L", "thigh_R", "shin_R", "foot_R"]:
		var p := player.bone_at(bone)
		row[bone] = [p.x, p.y, p.z]
	joints.store_line(JSON.stringify(row))
	drawn = (drawn + 1) % draws
	if drawn:
		return
	if frame in frames:
		# The kata's front faces the camera, so look back at the fighter.
		camera.fov = 34
		camera.position = player.position + Vector3(0, 1.0, -4.2)
		camera.look_at(player.position + Vector3(0, 0.85, 0))
		_draw_one.call_deferred(frame)
	frame += 1


func _draw_one(number: int) -> void:
	RenderingServer.force_draw()
	get_viewport().get_texture().get_image().save_jpg("%s/%04d.jpg" % [out, number], 0.88)
