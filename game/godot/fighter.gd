extends Node3D
## The 3D karateka. Give it a pose with `show_pose`.

const Poses := preload("res://poses.gd")

const PARENT := {"spine": "hips", "chest": "spine", "neck": "chest", "head": "neck",
	"shoulder_L": "chest", "upperarm_L": "shoulder_L", "forearm_L": "upperarm_L", "wrist_L": "forearm_L", "hand_L": "wrist_L",
	"shoulder_R": "chest", "upperarm_R": "shoulder_R", "forearm_R": "upperarm_R", "wrist_R": "forearm_R", "hand_R": "wrist_R",
	"thigh_L": "hips", "shin_L": "thigh_L", "foot_L": "shin_L", "thigh_R": "hips", "shin_R": "thigh_R", "foot_R": "shin_R"}

const LEAD := 0.8
const THICKER := {"gi": 0.014, "trousers": 0.004, "mask": 0.006, "belt": 0.026}   # so no skin comes through, in metres
const TWIST := 11.0             # the most a limb turns about its own length, in radians a second
const CLIP_FASTEST := 130.0     # pictures a second; the moves are made for 60
const CLIP_PART := {"upperarm_L": 2, "forearm_L": 3, "upperarm_R": 4, "forearm_R": 5,
	"thigh_L": 6, "shin_L": 7, "thigh_R": 8, "shin_R": 9, "foot_L": 10, "foot_R": 11}

static var _clip := {}

static var _scene: PackedScene
static var weave: NoiseTexture2D

var pose := Poses.make({}, {})
var skeleton: Skeleton3D
var mesh: MeshInstance3D
var materials := {}
var rest := {}          # bone -> where it sits in the model
var rest_way := {}      # limb -> the way it points in the model
var feet := {}          # foot -> where the ankle is now, seen from the hips
var roll := {"L": 0.0, "R": 0.0}
# For following a tracked body:
var before := {}
var goal := {}
var since := 0.0
var gap := 0.033
var stands := {"L": true, "R": true}
var spots := {}         # foot -> its place on the floor while it stands
var soles := {}         # foot -> where its ankle is drawn
# For the animated moves:
var clip_goal := -1.0   # the moment Python asks for, in pictures
var clip_at := -1.0     # the moment shown now
var clip_shown := 0.0   # the same, with the snap put into each move
var hits: Array = []    # the pictures in which the moves land
var clip_speed := 0.0
var clip_since := 0.0
var clip_mix: Array = []
var last_mix := PackedFloat32Array([0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0])
var clip_room := Vector3.ZERO   # where the animation's room lies in this one
var on_clip := false
var just_on := false
var breath := 0.0
var home := 0.0         # 1 while a step carries the fighter back to the middle
var slips := {}         # part -> how far it still is from where it belongs
var carried := Vector3.ZERO    # where the standing feet put the hips
var stood := ""         # the feet that stood in the last frame
var speeds := {}        # part -> how fast it moves now
var hip_height := 0.0
var hurt_way := Vector3.ZERO
var hurt_time := 9.0
var turned := {}        # limb -> how it was turned in the last picture
var knees := {}         # leg -> where its knee points
var toes := {}          # foot -> where it points
var lifts := {}         # foot -> how far it has left the floor, 0 to 1
var knee_time := 0.0    # over 0: knees turn calmly
var thigh_long := 0.4
var shin_long := 0.4


static func _load() -> PackedScene:
	if _scene == null:
		var state := GLTFState.new()
		var document := GLTFDocument.new()
		document.append_from_file(ProjectSettings.globalize_path("res://fighter.glb"), state)
		var node := document.generate_scene(state)
		_scene = PackedScene.new()
		_scene.pack(node)
		node.free()
	return _scene


func _init() -> void:
	var body := _load().instantiate()
	add_child(body)
	skeleton = body.find_children("*", "Skeleton3D", true, false)[0]
	mesh = body.find_children("*", "MeshInstance3D", true, false)[0]
	mesh.extra_cull_margin = 2.0
	for i in skeleton.get_bone_count():
		rest[skeleton.get_bone_name(i)] = skeleton.get_bone_global_rest(i).origin
	thigh_long = (rest.shin_L - rest.thigh_L).length()
	shin_long = (rest.foot_L - rest.shin_L).length()
	for s in ["L", "R"]:
		rest_way["upperarm_" + s] = (rest["forearm_" + s] - rest["upperarm_" + s]).normalized()
		rest_way["forearm_" + s] = (rest["hand_" + s] - rest["forearm_" + s]).normalized()
		rest_way["thigh_" + s] = (rest["shin_" + s] - rest["thigh_" + s]).normalized()
		rest_way["shin_" + s] = (rest["foot_" + s] - rest["shin_" + s]).normalized()


## colors: material name -> Color, or null to hide that part.
func dress(colors: Dictionary) -> void:
	if weave == null:       # made once; a new enemy must not hold up the picture
		weave = NoiseTexture2D.new()
		weave.noise = FastNoiseLite.new()
		weave.noise.frequency = 0.02
		weave.noise.fractal_octaves = 4
		weave.as_normal_map = true
		weave.bump_strength = 5.0
		weave.seamless = true
	for i in mesh.mesh.get_surface_count():
		var part: String = mesh.mesh.surface_get_material(i).resource_name
		var m := StandardMaterial3D.new()
		m.cull_mode = BaseMaterial3D.CULL_DISABLED
		m.vertex_color_use_as_albedo = true
		m.roughness = 0.9
		if part == "skin":
			m.roughness = 0.62
			m.rim_enabled = true
			m.rim = 0.25
		elif part == "eyes":
			m.roughness = 0.15
		elif part in ["gi", "trousers", "belt"]:
			m.normal_enabled = true
			m.normal_texture = weave
			m.normal_scale = 0.55
			m.uv1_triplanar = true
			m.uv1_scale = Vector3.ONE * 2.6
		if THICKER.has(part):
			m.grow = true
			m.grow_amount = THICKER[part]
		var color: Variant = colors.get(part, Color.WHITE)
		if color == null:
			m.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA_SCISSOR
			m.alpha_scissor_threshold = 0.5
			m.albedo_color = Color(1, 1, 1, 0)
		else:
			m.albedo_color = color
		materials[part] = m
		mesh.set_surface_override_material(i, m)


## A glowing, see-through teacher.
func dress_as_ghost(color: Color) -> void:
	for i in mesh.mesh.get_surface_count():
		var part: String = mesh.mesh.surface_get_material(i).resource_name
		var m := StandardMaterial3D.new()
		m.shading_mode = BaseMaterial3D.SHADING_MODE_PER_PIXEL
		m.albedo_color = color if part not in ["mask", "headband"] else Color(0, 0, 0, 0)
		m.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA_DEPTH_PRE_PASS
		m.emission_enabled = true
		m.emission = color * (0.6 if part == "belt" else 0.16)
		m.rim_enabled = true
		m.rim = 1.0
		mesh.set_surface_override_material(i, m)
	mesh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF


func fade(amount: float) -> void:
	for m: StandardMaterial3D in materials.values():
		if m.transparency != BaseMaterial3D.TRANSPARENCY_ALPHA_SCISSOR:
			m.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA_DEPTH_PRE_PASS
			m.albedo_color.a = 1.0 - amount


func flash(color: Color, amount: float) -> void:
	for part in ["gi", "trousers", "skin", "mask"]:
		if materials.has(part):
			materials[part].emission_enabled = amount > 0.01
			materials[part].emission = color * amount


## A new tracked body. planted: which feet stand still, [left, right].
func track(target: Dictionary, planted: Array) -> void:
	if goal:
		gap = lerpf(gap, clampf(since, 0.012, 0.1), 0.2)
	before = goal if goal else target
	goal = target
	since = 0.0
	for i in 2:
		stands["LR"[i]] = bool(planted[i])


## Glide toward the newest body, and stand on the floor. Every part has its own
## speed and never changes it at once, which is what makes motion look smooth.
## real: the same time on the clock, when the game runs in slow motion.
func follow(delta: float, real := -1.0) -> void:
	if not goal or delta <= 0.0:
		return
	real = delta if real < 0.0 else real
	since += real
	clip_since += real
	var target := Poses.blend(before, goal, since / gap)
	for part in ["hips", "chest", "head"]:
		var now: Quaternion = pose[part]
		var to: Quaternion = target[part]
		if now.dot(to) < 0.0:
			to = -to
		var pace := _pace(now.angle_to(to)) * (0.6 if part == "head" else 1.0)
		var next := _glide(part, Vector4(now.x, now.y, now.z, now.w),
			Vector4(to.x, to.y, to.z, to.w) + _lead(goal[part], before[part], pace), pace, delta)
		pose[part] = Quaternion(next.x, next.y, next.z, next.w).normalized()
	for limb in Poses.LIMBS:
		var now: Vector3 = pose[limb]
		var to: Vector3 = target[limb]
		var sure := clampf((goal.sure[limb] - 0.1) / 0.4, 0.45, 1.0)
		var pace := _pace(now.angle_to(to)) * sure
		var ahead: Vector3 = (goal[limb] - before[limb]) * (LEAD * 2.0 / pace / gap) if since < gap * 1.5 else Vector3.ZERO
		to += ahead.limit_length(0.5)
		var next := _glide(limb, Vector4(now.x, now.y, now.z, 0), Vector4(to.x, to.y, to.z, 0), pace, delta)
		var way := Vector3(next.x, next.y, next.z)
		# Halfway to the opposite side the way is lost: go round instead.
		pose[limb] = way.normalized() if way.length() > 0.3 else Poses._toward(now, to, 0.2)
	pose.height = -1.0
	var shown := _with_clip(pose, delta)
	if on_clip:
		shown = _stand_on_clip(shown, delta)
	else:
		shown = _stand(shown, target, delta)
	var tracked := pose
	_give_way(shown, real)
	show_pose(shown, delta)
	pose = tracked


## A blow gets through: the body folds away from it for a moment.
func flinch(way: Vector3) -> void:
	hurt_way = way
	hurt_time = 0.0


func _give_way(p: Dictionary, delta: float) -> void:
	hurt_time += delta
	if hurt_time > 0.7:
		return
	var much := smoothstep(0.0, 0.06, hurt_time) * (1.0 - smoothstep(0.15, 0.7, hurt_time))
	var axis := hurt_way.cross(Vector3.UP).normalized()       # fold over the blow
	p.chest = Quaternion(axis, 0.42 * much) * (p.chest as Quaternion)
	p.head = Quaternion(axis, 0.65 * much) * (p.head as Quaternion)
	for limb: String in ["upperarm_L", "upperarm_R", "forearm_L", "forearm_R"]:
		p[limb] = Poses._toward(p[limb], (Vector3.DOWN - hurt_way * 0.6).normalized(), 0.45 * much)


# Animated moves ---------------------------------------------------------------

## The key-framed moves made by tools/animate.py, sampled 60 times a second.
static func _load_clip() -> Dictionary:
	if _clip.is_empty():
		var path := ProjectSettings.globalize_path("res://").path_join("../motions/heian_shodan_moves.json")
		var data: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(path))
		_clip.fps = float(data.fps)
		for key: String in ["ways", "hips", "feet"]:
			_clip[key] = []
			for row: Array in data[key]:
				var points := PackedVector3Array()
				for i in range(0, row.size(), 3):
					points.append(Vector3(row[i], row[i + 1], row[i + 2]))
				_clip[key].append(points)
	return _clip


static func _between(rows: Array, at: float) -> PackedVector3Array:
	var i := clampi(int(at), 0, rows.size() - 1)
	var a: PackedVector3Array = rows[i]
	var b: PackedVector3Array = rows[mini(i + 1, rows.size() - 1)]
	var out := PackedVector3Array()
	for n in a.size():
		out.append(a[n].lerp(b[n], at - i))
	return out


## The animated body at one moment, as a pose.
static func clip_pose(at: float) -> Dictionary:
	var w := _between(_load_clip().ways, at)
	var p := {"height": -1.0, "sure": {}}
	p.hips = Poses._facing(-w[0], (w[12] + Vector3.UP).normalized())
	p.chest = Poses._facing(-w[1], w[12])
	p.head = Poses._facing(w[13].cross(Vector3.UP), Vector3.UP)
	for limb: String in CLIP_PART:
		p[limb] = w[CLIP_PART[limb]].normalized()
		p.sure[limb] = 1.0
	return p


## Told by Python: how far along the moves the player is, and how much of each
## part to take from them (0 shows the player's own limb).
func play(at: float, mix: Array) -> void:
	var speed := clampf((at - clip_goal) / maxf(clip_since, 0.012), 0.0, CLIP_FASTEST) if clip_goal >= 0.0 else 0.0
	clip_speed = lerpf(clip_speed, speed, 0.35)
	clip_goal = at
	clip_since = 0.0
	clip_mix = mix


## The player's pose with the animated parts blended in.
func _with_clip(tracked: Dictionary, delta: float) -> Dictionary:
	if clip_goal < 0.0:
		return tracked.duplicate()
	if clip_at < 0.0 or clip_goal < clip_at - 45.0:     # a new start
		clip_at = clip_goal
		speeds.erase("clip")
		last_mix.fill(0.0)
		on_clip = false
	# Run after the player like a heavy thing would: speed up, never leap.
	var ahead := clip_speed * 0.06 if clip_since < 0.1 else 0.0
	clip_at = _glide("clip", Vector4(clip_at, 0, 0, 0), Vector4(clip_goal + ahead, 0, 0, 0), 22.0, delta).x
	var run: Vector4 = speeds.clip
	if run.x > CLIP_FASTEST:
		clip_at -= (run.x - CLIP_FASTEST) * delta
		speeds.clip = Vector4(CLIP_FASTEST, 0, 0, 0)
	clip_at = maxf(0.0, clip_at)
	for i in 14:
		last_mix[i] = _glide("mix%d" % i, Vector4(last_mix[i], 0, 0, 0), Vector4(clip_mix[i], 0, 0, 0), 14.0, delta).x
	var p := tracked.duplicate()
	clip_shown = _snapped(clip_at)
	var c := clip_pose(clip_shown)
	p.hips = (tracked.hips as Quaternion).slerp(c.hips, clampf(last_mix[0], 0, 1))
	p.chest = (tracked.chest as Quaternion).slerp(c.chest, clampf(last_mix[1], 0, 1))
	p.head = (tracked.head as Quaternion).slerp(c.head, clampf(last_mix[13], 0, 1))
	for limb: String in CLIP_PART:
		p[limb] = Poses._toward(tracked[limb], c[limb], clampf(last_mix[CLIP_PART[limb]], 0, 1))
	# A held pose still breathes.
	breath += delta
	var air := sin(breath * 1.7) * clampf(last_mix[1], 0, 1)
	p.chest = p.chest * Quaternion(Vector3.RIGHT, 0.010 * air)
	for s: String in ["L", "R"]:
		p["upperarm_" + s] = (p["upperarm_" + s] as Vector3).rotated((p.chest as Quaternion) * Vector3.RIGHT, 0.012 * air)
	var legs := minf(minf(last_mix[0], last_mix[6]), last_mix[8])
	var was := on_clip
	on_clip = legs > (0.6 if was else 0.8)
	if on_clip and not was:
		just_on = true
	return p


## Each move waits a little longer in the wind-up and then goes twice as fast,
## arriving at the same moment as before.
func _snapped(at: float) -> float:
	for hit: float in hits:
		if at > hit - 26.0 and at < hit:
			return hit - 26.0 + 26.0 * pow((at - hit + 26.0) / 26.0, 1.9)
	return at


## Feet, hips and floor straight from the animation: the feet cannot slide.
func _stand_on_clip(p: Dictionary, delta: float) -> Dictionary:
	var hips := _between(_load_clip().hips, clip_shown)[0]
	var both := _between(_load_clip().feet, clip_shown)
	var flat := Vector3(hips.x, 0, hips.z)
	if just_on:
		clip_room = position - flat
		spots.clear()
		stood = "clip"
	# Steps add up; go back toward the middle of the room during a step only.
	var step: float = maxf(both[0].y, both[1].y) - rest.foot_L.y
	var away: Vector3 = clip_room + flat
	clip_room -= (away - away.limit_length(2.0)) * (1.0 - exp(-60.0 * maxf(step, 0.0) * delta))
	hip_height = _settle("height", Vector3(0, hip_height, 0), Vector3(0, hips.y + 0.003 * sin(breath * 1.7), 0), just_on, 10.0, delta).y
	position = _settle("place", position, clip_room + flat, just_on, 10.0, delta)
	for i in 2:
		var s: String = "LR"[i]
		var now: Vector3 = soles.get(s, position + feet[s] + Vector3(0, hip_height, 0))
		soles[s] = _settle("sole" + s, now, clip_room + both[i], just_on, 10.0, delta)
		_reach(p, s, soles[s] - position - Vector3(0, hip_height, 0))
	just_on = false
	carried = position
	p.height = hip_height
	p.standing = true
	return p


## Calm for small differences, quick for big ones.
func _pace(off: float) -> float:
	return lerpf(16.0, 45.0, smoothstep(0.03, 0.5, off))


## A spring that never overshoots. Its speed carries over from frame to frame.
func _glide(what: String, now: Vector4, to: Vector4, pace: float, delta: float) -> Vector4:
	var speed: Vector4 = speeds.get(what, Vector4.ZERO)
	var off := now - to
	var push := speed + off * pace
	var fade := exp(-pace * delta)
	speeds[what] = (speed - push * (pace * delta)) * fade
	return to + (off + push * delta) * fade


## A spring trails a moving target. Aiming this far ahead cancels most of that.
func _lead(new: Quaternion, old: Quaternion, pace: float) -> Vector4:
	if since > gap * 1.5:
		return Vector4.ZERO
	if new.dot(old) < 0.0:
		old = -old
	var d := new - old
	return Vector4(d.x, d.y, d.z, d.w) * (LEAD * 2.0 / pace / gap)


## `to`, but when it has just jumped (`jumped`), get there gradually from `now`.
func _settle(what: String, now: Vector3, to: Vector3, jumped: bool, pace: float, delta: float) -> Vector3:
	if jumped:
		slips[what] = now - to
		speeds[what] = Vector4.ZERO
	slips[what] = _glide3(what, slips.get(what, Vector3.ZERO), Vector3.ZERO, pace, delta)
	return to + slips[what]


func _glide3(what: String, now: Vector3, to: Vector3, pace: float, delta: float) -> Vector3:
	var v := _glide(what, Vector4(now.x, now.y, now.z, 0), Vector4(to.x, to.y, to.z, 0), pace, delta)
	return Vector3(v.x, v.y, v.z)


func _foot(p: Dictionary, s: String) -> Vector3:
	return _hip(p, s) + p["thigh_" + s] * thigh_long + p["shin_" + s] * shin_long


## Planted feet stay on their spot on the floor; the body moves over them.
func _stand(p: Dictionary, target: Dictionary, delta: float) -> Dictionary:
	var shown := p.duplicate()
	var ankle: float = rest.foot_L.y
	var drop := {}
	var there := {}
	for s: String in ["L", "R"]:
		feet[s] = _foot(p, s)
		drop[s] = ankle - feet[s].y
		# The drawn body runs a little behind: let a stepping foot arrive first.
		there[s] = stands[s] and (spots.has(s) or (_foot(target, s) - feet[s]).length() < 0.06)
	var low := "L" if drop.L > drop.R else "R"
	var other := "R" if low == "L" else "L"
	var down := {low: true, other: there[other] and drop[low] - drop[other] < 0.16}
	if not there[low] and down[other]:
		down[low] = false
	# How high the hips are: over both feet when both stand.
	var tall: float = drop[low]
	if down.L and down.R:
		# The straighter leg sets the height, so a straight back leg stays straight.
		var w_l := exp(-(p.thigh_L as Vector3).angle_to(p.shin_L) / 0.15)
		var w_r := exp(-(p.thigh_R as Vector3).angle_to(p.shin_R) / 0.15)
		tall = (drop.L * w_l + drop.R * w_r) / (w_l + w_r)
	if hip_height <= 0.0:
		hip_height = tall
	var stand_now := ("L" if down.L else "") + ("R" if down.R else "")
	var changed := stand_now != stood
	var from_clip := stood == "clip"
	stood = stand_now
	# In kata the hips travel level: rise and sink calmly, and let the knees give.
	hip_height = _glide("height", Vector4(hip_height, 0, 0, 0), Vector4(tall, 0, 0, 0), 13.0, delta).x
	# A foot that comes down stays where it is seen to land.
	var swaps := {}
	for s: String in ["L", "R"]:
		swaps[s] = down[s] != spots.has(s) or from_clip
		if not down[s]:
			spots.erase(s)
		elif not spots.has(s):
			var at: Vector3 = soles.get(s, position + feet[s])
			spots[s] = Vector3(at.x, 0, at.z)
	# Where the hips are: held by the standing feet.
	var goal_at := Vector3.ZERO
	for s: String in spots:
		goal_at += (spots[s] - Vector3(feet[s].x, 0, feet[s].z)) / spots.size()
	if soles.is_empty():
		position = goal_at
		carried = goal_at
	carried = _settle("place", carried, goal_at, changed, 12.0, delta)
	position = _glide3("body", position, carried, 40.0, delta)
	# Steps add up; far from the middle of the room, drift back toward it, but
	# only during a step, so standing feet never slide.
	home = _glide("home", Vector4(home, 0, 0, 0), Vector4(0.0 if down.L and down.R else 1.0, 0, 0, 0), 12.0, delta).x
	var back := (position.limit_length(2.0) - position) * (1.0 - exp(-2.5 * home * delta))
	position += back
	carried += back
	for s: String in ["L", "R"]:
		var at: Vector3 = position + feet[s] + Vector3(0, hip_height, 0)
		at.y = maxf(at.y, ankle)
		if spots.has(s):
			spots[s] += back
			# Settle a stance that is too wide or narrow, slower than one can see.
			var off := Vector3(at.x - spots[s].x, 0, at.z - spots[s].z)
			spots[s] += off.limit_length(off.length() * (1.0 - exp(-3.0 * delta))).limit_length(0.35 * delta)
			at = Vector3(spots[s].x, ankle, spots[s].z)
		if soles.has(s):
			at = _settle("sole" + s, soles[s] + back, at, swaps[s], 14.0, delta)
		soles[s] = at
		_reach(shown, s, at - position - Vector3(0, hip_height, 0))
	shown.height = hip_height
	shown.standing = true
	return shown


## Start again in the middle of the room.
func go_home() -> void:
	position = Vector3.ZERO
	spots.clear()
	soles.clear()
	slips.clear()
	speeds.clear()
	clip_goal = -1.0
	clip_at = -1.0
	on_clip = false


func _hip(p: Dictionary, s: String) -> Vector3:
	return (p.hips as Quaternion) * (rest["thigh_" + s] - rest.hips)


## Bend the leg so the ankle is at `at` (seen from the hips), knee the same way.
func _reach(p: Dictionary, s: String, at: Vector3) -> void:
	var hip := _hip(p, s)
	var way := at - hip
	var far := clampf(way.length(), 0.2, (thigh_long + shin_long) * 0.998)
	way = way.normalized()
	var knee: Vector3 = p["thigh_" + s] - p["shin_" + s] + (p["foot_" + s] as Vector3) * 0.12
	knee = (knee - way * knee.dot(way)).normalized()
	if knee_time > 0.0:       # an almost straight leg must not swap the side its knee is on
		var was: Vector3 = knees.get(s, knee)
		was = was - way * was.dot(way)
		if was.length() > 0.2:
			knee = Poses._toward(was.normalized(), knee, 1.0 - exp(-20.0 * knee_time))
			knee = (knee - way * knee.dot(way)).normalized()
		knees[s] = knee
	var along := (thigh_long * thigh_long - shin_long * shin_long + far * far) / (2.0 * far)
	var out := sqrt(maxf(0.0, thigh_long * thigh_long - along * along))
	p["thigh_" + s] = (way * along + knee * out).normalized()
	p["shin_" + s] = (way * (far - along) - knee * out).normalized()


func show_pose(p: Dictionary, delta := 1.0) -> void:
	pose = p
	var r := {}
	r.hips = p.hips
	r.spine = (p.hips as Quaternion).slerp(p.chest, 0.5)
	r.chest = p.chest
	r.neck = (p.chest as Quaternion).slerp(p.head, 0.45)
	r.head = p.head
	for s: String in ["L", "R"]:
		_arm(p, r, s, delta)
		_leg(p, r, s, delta)
	# The lower foot stands on the floor.
	for s: String in ["L", "R"]:
		feet[s] = r.hips * (rest["thigh_" + s] - rest.hips) + r["thigh_" + s] * (rest["shin_" + s] - rest["thigh_" + s]) \
			+ r["shin_" + s] * (rest["foot_" + s] - rest["shin_" + s])
	var height: float = p.height
	if height < 0:
		height = rest.foot_L.y - minf(feet.L.y, feet.R.y)
	for bone: String in r:
		var i := skeleton.find_bone(bone)
		var q: Quaternion = r[bone]
		if PARENT.has(bone):
			q = (r[PARENT[bone]] as Quaternion).inverse() * q
		else:
			skeleton.set_bone_pose_position(i, Vector3(0, height, 0))
		skeleton.set_bone_pose_rotation(i, q.normalized())


func _arm(p: Dictionary, r: Dictionary, s: String, delta: float) -> void:
	var upper: Vector3 = p["upperarm_" + s]
	var fore: Vector3 = p["forearm_" + s]
	var rest_upper: Vector3 = rest_way["upperarm_" + s]
	var rest_fore: Vector3 = rest_way["forearm_" + s]
	var lift := _arc(r.chest * rest_upper, upper)
	r["shoulder_" + s] = Quaternion.IDENTITY.slerp(lift, 0.18) * r.chest
	var q: Quaternion = _arc(r["shoulder_" + s] * rest_upper, upper) * r["shoulder_" + s]
	# Turn the upper arm so the elbow bends the way a real one does.
	var hinge := upper.cross(fore)
	var trust := smoothstep(0.25, 0.7, hinge.length())
	if trust > 0.0:
		var angle := _angle_about(q * rest_upper.cross(rest_fore), hinge, upper)
		q = Quaternion(upper, clampf(angle, -1.9, 1.9) * trust * 0.7) * q
	q = _calm("upperarm_" + s, q, rest_upper, upper, delta)
	r["upperarm_" + s] = q
	q = _arc(q * rest_fore, fore) * q
	q = _calm("forearm_" + s, q, rest_fore, fore, delta)
	r["forearm_" + s] = q
	# Fists: palm down in front, palm up when pulled back to the hip.
	var ahead: Vector3 = r.chest * Vector3.FORWARD
	var out: Vector3 = r.chest * (Vector3.LEFT if s == "L" else Vector3.RIGHT)
	var pulled := smoothstep(0.05, -0.45, upper.dot(ahead))
	var back_of_hand: Vector3 = (Vector3.UP + out * 0.35).lerp(Vector3.DOWN + out * 0.2, pulled)
	back_of_hand += out * 1.5 * smoothstep(0.4, 0.8, absf(fore.y))
	var rest_back := Vector3(-0.72 if s == "L" else 0.72, 0.62, -0.1)
	var goal := clampf(_angle_about(q * rest_back, back_of_hand, fore), -2.4, 2.4)
	roll[s] += clampf((goal - roll[s]) * (1.0 - exp(-10.0 * delta)), -TWIST * delta, TWIST * delta)
	r["wrist_" + s] = Quaternion(fore, roll[s] * 0.5) * q
	r["hand_" + s] = Quaternion(fore, roll[s]) * q


func _leg(p: Dictionary, r: Dictionary, s: String, delta: float) -> void:
	var thigh: Vector3 = p["thigh_" + s]
	var shin: Vector3 = p["shin_" + s]
	var foot: Vector3 = p["foot_" + s]
	var q: Quaternion = _arc(r.hips * rest_way["thigh_" + s], thigh) * r.hips
	# The kneecap points where the leg bends; a straight leg follows the foot.
	var bend := thigh - shin
	var knee: Vector3 = bend * 2.0 + foot * 0.35 + (r.hips * Vector3.FORWARD) * 0.25
	var angle := _angle_about(q * Vector3.FORWARD, knee, thigh)
	q = Quaternion(thigh, clampf(angle, -1.4, 1.4)) * q
	q = _calm("thigh_" + s, q, rest_way["thigh_" + s], thigh, delta)
	r["thigh_" + s] = q
	q = _arc(q * rest_way["shin_" + s], shin) * q
	q = _calm("shin_" + s, q, rest_way["shin_" + s], shin, delta)
	r["shin_" + s] = q
	# A foot on the floor lies flat; a lifted one keeps its own slope.
	var ankle: Vector3 = thigh + shin
	var other: Vector3 = p["thigh_" + ("R" if s == "L" else "L")] + p["shin_" + ("R" if s == "L" else "L")]
	var lifted := clampf((ankle.y - other.y - 0.25) * 2.5, 0.0, 1.0)
	if p.height >= 0 and not p.has("standing"):
		lifted = 1.0
	if knee_time > 0.0:       # one picture never decides this alone
		lifts[s] = lerpf(lifts.get(s, lifted), lifted, 1.0 - exp(-14.0 * delta))
		lifted = lifts[s]
	var flat := Vector3(foot.x, foot.y * lifted, foot.z)
	if flat.length() < 0.2:
		flat = r.hips * Vector3.FORWARD
	flat = flat.normalized()
	if knee_time > 0.0:       # the ankle has some weight too
		var was: Vector3 = toes.get(s, flat)
		toes[s] = Poses._toward(was, flat, minf(1.0 - exp(-32.0 * delta), 9.0 * delta / maxf(was.angle_to(flat), 0.01)))
		flat = toes[s]
	# Up for a standing foot is up; for a lifted one it is along the shin.
	var up := Vector3.UP.lerp((-shin + bend * 0.5).normalized(), lifted)
	var right := flat.cross(up)
	right = right.normalized().lerp(q * Vector3.RIGHT, smoothstep(0.45, 0.1, right.length())).normalized()
	r["foot_" + s] = _calm("foot_" + s, Basis(right, right.cross(flat), -flat).orthonormalized().get_rotation_quaternion(),
		Vector3.FORWARD, flat, delta)


## A limb may point anywhere at once, but it never spins about its own length:
## whatever the sums above say, that turn is spread over a few pictures.
func _calm(limb: String, q: Quaternion, along: Vector3, now: Vector3, delta: float) -> Quaternion:
	if turned.has(limb):
		var was: Quaternion = turned[limb]
		var carried := _arc(was * along, now) * was
		var side := along.cross(Vector3.UP if absf(along.normalized().y) < 0.8 else Vector3.RIGHT).normalized()
		var off := _angle_about(carried * side, q * side, now)
		q = Quaternion(now, clampf(off * (1.0 - exp(-22.0 * delta)), -TWIST * delta, TWIST * delta)) * carried
	turned[limb] = q.normalized()
	return turned[limb]


func _arc(from: Vector3, to: Vector3) -> Quaternion:
	from = from.normalized()
	to = to.normalized()
	if from.dot(to) < -0.9995:
		return Quaternion(Vector3.UP if absf(from.y) < 0.9 else Vector3.RIGHT, PI)
	return Quaternion(from, to)


## How far to turn `from` about `axis` until it lines up with `to`.
func _angle_about(from: Vector3, to: Vector3, axis: Vector3) -> float:
	from -= axis * from.dot(axis)
	to -= axis * to.dot(axis)
	if from.length() < 0.05 or to.length() < 0.05:
		return 0.0
	return from.signed_angle_to(to, axis)


func bone_at(bone: String) -> Vector3:
	return skeleton.global_transform * skeleton.get_bone_global_pose(skeleton.find_bone(bone)).origin
