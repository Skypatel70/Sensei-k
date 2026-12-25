extends RefCounted
## A pose is the way each part of the body points. In a fighter's own space
## +x is their right, +y is up and -z is ahead.
##
## Poses written by hand use (left, up, forward), which is easier to read.

const LIMBS := ["upperarm_L", "forearm_L", "upperarm_R", "forearm_R",
	"thigh_L", "shin_L", "foot_L", "thigh_R", "shin_R", "foot_R"]


static func make(turns: Dictionary, limbs: Dictionary, height := -1.0) -> Dictionary:
	var pose := {"height": height}
	for part in ["hips", "chest", "head"]:
		var t: Vector3 = turns.get(part, Vector3.ZERO)   # lean forward, turn left, tilt left
		pose[part] = Basis.from_euler(Vector3(deg_to_rad(-t.x), deg_to_rad(t.y), deg_to_rad(t.z))).get_rotation_quaternion()
	for limb in LIMBS:
		var d: Vector3 = limbs.get(limb, Vector3(0, 0, 1) if limb.begins_with("foot") else Vector3(0, -1, 0))
		pose[limb] = Vector3(-d.x, d.y, -d.z).normalized()
	return pose


## The same for a body that turns over: the back and head go round with the hips.
static func blend_over(a: Dictionary, b: Dictionary, t: float) -> Dictionary:
	var pose := blend(a, b, t)
	t = clampf(t, 0.0, 1.0)
	var on: Quaternion = pose.hips
	for pair: Array in [["hips", "chest"], ["chest", "head"]]:
		var from := (a[pair[0]] as Quaternion).inverse() * (a[pair[1]] as Quaternion)
		on = on * from.slerp((b[pair[0]] as Quaternion).inverse() * (b[pair[1]] as Quaternion), t)
		pose[pair[1]] = on.normalized()
	return pose


static func blend(a: Dictionary, b: Dictionary, t: float) -> Dictionary:
	t = clampf(t, 0.0, 1.0)
	var pose := {}
	for part in ["hips", "chest", "head"]:
		pose[part] = (a[part] as Quaternion).slerp(b[part], t)
	for limb in LIMBS:
		pose[limb] = _toward(a[limb], b[limb], t)
	# Lying down sets the height of the hips; standing lets the feet decide (-1).
	pose.height = -1.0 if a.height < 0 and b.height < 0 else lerpf(
		a.height if a.height >= 0 else 0.9, b.height if b.height >= 0 else 0.9, t)
	return pose


## Left becomes right.
static func mirrored(p: Dictionary) -> Dictionary:
	var out := p.duplicate()
	for part in ["hips", "chest", "head"]:
		var q: Quaternion = p[part]
		out[part] = Quaternion(q.x, -q.y, -q.z, q.w)
	for limb: String in LIMBS:
		var other := limb.trim_suffix("_L") + "_R" if limb.ends_with("_L") else limb.trim_suffix("_R") + "_L"
		out[limb] = (p[other] as Vector3) * Vector3(-1, 1, 1)
	return out


static func _toward(a: Vector3, b: Vector3, t: float) -> Vector3:
	if a.dot(b) < -0.98:
		b = (b + Vector3(0.1, 0.0, -0.2)).normalized()
	if a.normalized().dot(b.normalized()) > 0.9999:      # too close for slerp to find the way round
		return a.lerp(b, t).normalized()
	return a.slerp(b, t).normalized()


## A list of [time from 0 to 1, pose], sampled with a smooth start and stop.
static func sample(keys: Array, t: float) -> Dictionary:
	for i in range(1, keys.size()):
		if t <= keys[i][0]:
			var part := inverse_lerp(keys[i - 1][0], keys[i][0], t)
			return blend(keys[i - 1][1], keys[i][1], smoothstep(0.0, 1.0, part))
	return keys[-1][1]


## A tracked body (33 points of x, y, z, visibility) as a pose, plus how sure
## the camera is about each limb.
static func from_body(body: Array) -> Dictionary:
	var at := func(i: int) -> Vector3: return Vector3(-body[i * 4], -body[i * 4 + 1], body[i * 4 + 2])
	var seen := func(i: int) -> float: return body[i * 4 + 3]
	var shoulders: Vector3 = (at.call(11) + at.call(12)) / 2.0
	var hips: Vector3 = (at.call(23) + at.call(24)) / 2.0
	var spine: Vector3 = (shoulders - hips).normalized()
	var pose := {"height": -1.0, "sure": {}}
	pose.hips = _facing(at.call(24) - at.call(23), (spine + Vector3.UP).normalized())
	pose.chest = _facing(at.call(12) - at.call(11), spine)
	var nose: Vector3 = at.call(0) - (at.call(7) + at.call(8)) / 2.0
	nose.y = clampf(nose.y, -0.04, 0.04)
	var side := nose.cross(Vector3.UP)
	pose.head = _facing(side, Vector3.UP) if side.length() > 0.01 else pose.chest
	var ends := {"upperarm_L": [11, 13], "forearm_L": [13, 15], "upperarm_R": [12, 14], "forearm_R": [14, 16],
		"thigh_L": [23, 25], "shin_L": [25, 27], "foot_L": [29, 31],
		"thigh_R": [24, 26], "shin_R": [26, 28], "foot_R": [30, 32]}
	for limb in ends:
		var a: int = ends[limb][0]
		var b: int = ends[limb][1]
		pose[limb] = (at.call(b) - at.call(a)).normalized()
		pose.sure[limb] = minf(seen.call(a), seen.call(b))
	for s in ["L", "R"]:
		_straighten(pose, "thigh_" + s, "shin_" + s)
		_straighten(pose, "upperarm_" + s, "forearm_" + s)
	return pose


## The tracker reads a straight leg or arm as bent by 15 to 25 degrees. Take
## that off a small bend, and leave a real one alone. The hand or foot stays
## in the same direction from the shoulder or hip.
static func _straighten(pose: Dictionary, upper: String, lower: String) -> void:
	var a: Vector3 = pose[upper]
	var b: Vector3 = pose[lower]
	var bend := rad_to_deg(a.angle_to(b))
	var less := minf(bend, 18.0 * (1.0 - clampf((bend - 25.0) / 35.0, 0.0, 1.0)))
	var axis := a.cross(b)
	if less < 0.1 or axis.length() < 0.001:
		return
	axis = axis.normalized()
	pose[upper] = a.rotated(axis, deg_to_rad(less / 2.0))
	pose[lower] = b.rotated(axis, -deg_to_rad(less / 2.0))


static func _facing(right: Vector3, up: Vector3) -> Quaternion:
	right = right.normalized()
	var back := right.cross(up).normalized()
	return Basis(right, back.cross(right), back).orthonormalized().get_rotation_quaternion()


## A list of [when it starts, how long it takes, pose]. Every move is quick and
## stops dead: it leaves at full speed or arrives at full speed, and then holds.
static func strike(first: Dictionary, keys: Array, t: float) -> Dictionary:
	var p := first
	for key: Array in keys:
		if t <= key[0]:
			break
		var part := clampf((t - key[0]) / key[1], 0.0, 1.0)
		p = blend(p, key[2], 1.0 - pow(1.0 - part, 3.0))
	return p


# Enemy poses ------------------------------------------------------------------

static func guard() -> Dictionary:
	return make({"hips": Vector3(4, -32, 0), "chest": Vector3(8, -30, 0), "head": Vector3(4, 0, 0)}, {
		"upperarm_L": Vector3(.12, -.72, .62), "forearm_L": Vector3(-.12, .62, .78),
		"upperarm_R": Vector3(-.30, -.92, .12), "forearm_R": Vector3(.42, .55, .72),
		"thigh_L": Vector3(.06, -.80, .58), "shin_L": Vector3(.02, -.96, -.20),
		"thigh_R": Vector3(-.26, -.86, -.30), "shin_R": Vector3(-.08, -.84, -.50),
		"foot_R": Vector3(-.55, 0, .8)})


static func kick_load() -> Dictionary:     # weight onto the front leg, shoulders wound up
	return make({"hips": Vector3(12, -30, 0), "chest": Vector3(20, -40, 0), "head": Vector3(6, -4, 0)}, {
		"upperarm_L": Vector3(.10, -.66, .70), "forearm_L": Vector3(-.20, .60, .75),
		"upperarm_R": Vector3(-.30, -.88, -.20), "forearm_R": Vector3(.30, .45, .80),
		"thigh_L": Vector3(.06, -.76, .64), "shin_L": Vector3(.02, -.90, -.42),
		"thigh_R": Vector3(-.16, -.86, -.34), "shin_R": Vector3(-.06, -.66, -.74), "foot_R": Vector3(-.3, 0, .95)})


static func kick_ready() -> Dictionary:     # the knee comes up first, tight and high
	return make({"hips": Vector3(-6, 6, 0), "chest": Vector3(10, -14, 0), "head": Vector3(4, 0, 0)}, {
		"upperarm_L": Vector3(.2, -.72, .55), "forearm_L": Vector3(-.2, .7, .65),
		"upperarm_R": Vector3(-.32, -.9, .1), "forearm_R": Vector3(.2, .55, .8),
		"thigh_L": Vector3(.03, -.95, .28), "shin_L": Vector3(.0, -.94, -.32),
		"thigh_R": Vector3(-.03, .38, .92), "shin_R": Vector3(-.02, -.95, -.32), "foot_R": Vector3(0, -.2, 1)})


static func kick_out() -> Dictionary:     # the hips drive the foot through; the guard stays shut
	return make({"hips": Vector3(-15, 30, 0), "chest": Vector3(3, 16, 0), "head": Vector3(6, 0, 0)}, {
		"upperarm_L": Vector3(.16, -.74, .60), "forearm_L": Vector3(-.14, .66, .74),
		"upperarm_R": Vector3(-.36, -.92, -.16), "forearm_R": Vector3(.10, .40, .90),
		"thigh_L": Vector3(.03, -.98, -.18), "shin_L": Vector3(.0, -.96, -.28),
		"thigh_R": Vector3(-.02, -.10, 1), "shin_R": Vector3(-.02, -.06, 1), "foot_R": Vector3(0, .85, .5)})


static func kick_blocked() -> Dictionary:     # the leg swept out to his right, and he turns after it
	return make({"hips": Vector3(14, -46, -6), "chest": Vector3(26, -40, -12), "head": Vector3(16, 4, -6)}, {
		"upperarm_L": Vector3(.30, -.70, .55), "forearm_L": Vector3(-.05, .35, .92),
		"upperarm_R": Vector3(-.62, -.70, -.30), "forearm_R": Vector3(-.10, .10, .98),
		"thigh_L": Vector3(.08, -.86, .45), "shin_L": Vector3(.02, -.80, -.60),
		"thigh_R": Vector3(-.66, -.62, .42), "shin_R": Vector3(-.50, -.86, -.05), "foot_R": Vector3(-.7, -.2, .6)})


static func open_wide() -> Dictionary:   # knocked back onto a low stance, fists half up
	return make({"hips": Vector3(12, -30, 2), "chest": Vector3(30, -44, 8), "head": Vector3(8, -6, 2)}, {
		"upperarm_L": Vector3(.26, -.86, .42), "forearm_L": Vector3(-.10, .22, .97),
		"upperarm_R": Vector3(-.44, -.86, -.24), "forearm_R": Vector3(.16, .06, .98),
		"thigh_L": Vector3(.10, -.62, .78), "shin_L": Vector3(.02, -.98, -.18),
		"thigh_R": Vector3(-.30, -.72, -.52), "shin_R": Vector3(-.10, -.70, -.70), "foot_R": Vector3(-.6, 0, .8)})


static func punch_load() -> Dictionary:     # sinks onto the back leg, fist to the hip
	return make({"hips": Vector3(8, -40, 0), "chest": Vector3(14, -56, 0), "head": Vector3(6, -4, 0)}, {
		"upperarm_L": Vector3(.10, -.50, .85), "forearm_L": Vector3(-.10, .15, 1),
		"upperarm_R": Vector3(-.35, -.60, -.75), "forearm_R": Vector3(.05, .05, 1),
		"thigh_L": Vector3(.06, -.74, .62), "shin_L": Vector3(.02, -.95, -.30),
		"thigh_R": Vector3(-.18, -.82, -.10), "shin_R": Vector3(-.06, -.80, -.56), "foot_R": Vector3(-.5, 0, .8)})


static func punch_ready() -> Dictionary:     # the step: shoulders still behind, all wound up
	return make({"hips": Vector3(14, -30, 0), "chest": Vector3(20, -52, 0), "head": Vector3(8, -2, 0)}, {
		"upperarm_L": Vector3(.12, -.55, .80), "forearm_L": Vector3(-.12, .05, 1),
		"upperarm_R": Vector3(-.30, -.50, -.85), "forearm_R": Vector3(.08, -.05, 1),
		"thigh_L": Vector3(.05, -.90, .30), "shin_L": Vector3(.0, -.76, -.62),
		"thigh_R": Vector3(-.12, -.72, .55), "shin_R": Vector3(-.04, -.90, -.35)})


static func punch_out() -> Dictionary:
	return make({"hips": Vector3(2, 12, 0), "chest": Vector3(4, 18, 0)}, {
		"upperarm_L": Vector3(.22, -.55, -.8), "forearm_L": Vector3(-.05, .15, 1),
		"upperarm_R": Vector3(.05, .06, 1), "forearm_R": Vector3(.12, .08, 1),
		"thigh_L": Vector3(.12, -.72, -.66), "shin_L": Vector3(.04, -.66, -.74), "foot_L": Vector3(.4, 0, .9),
		"thigh_R": Vector3(-.06, -.52, .85), "shin_R": Vector3(-.0, -1, -.02)})


static func braced() -> Dictionary:     # the front leg pulled in, out of the way of the one who steps in
	return make({"hips": Vector3(4, -12, 0)}, {
		"thigh_L": Vector3(.13, -.98, .10), "shin_L": Vector3(.03, -.97, -.22),
		"thigh_R": Vector3(-.20, -.88, -.36), "shin_R": Vector3(-.10, -.82, -.56), "foot_R": Vector3(-.5, 0, .85)})


static func hit() -> Dictionary:
	return make({"hips": Vector3(8, -8, 0), "chest": Vector3(-26, -22, 4), "head": Vector3(-46, -26, 0)}, {
		"upperarm_L": Vector3(.55, -.35, .75), "forearm_L": Vector3(.2, .1, .95),
		"upperarm_R": Vector3(-.6, -.35, .7), "forearm_R": Vector3(-.2, .05, .95),
		"thigh_L": Vector3(.10, -.86, .48), "shin_L": Vector3(.03, -.98, .02),
		"thigh_R": Vector3(-.14, -.93, -.12), "shin_R": Vector3(-.04, -.84, -.52)})


static func hit_low() -> Dictionary:     # folded hard over a fist in the body
	return make({"hips": Vector3(26, -8, 0), "chest": Vector3(44, -16, 0), "head": Vector3(44, -8, 0)}, {
		"upperarm_L": Vector3(.40, -.86, .30), "forearm_L": Vector3(-.88, -.05, .48),
		"upperarm_R": Vector3(-.42, -.86, .26), "forearm_R": Vector3(.86, -.20, .48),
		"thigh_L": Vector3(.14, -.78, .52), "shin_L": Vector3(.03, -.94, -.34),
		"thigh_R": Vector3(-.18, -.82, .30), "shin_R": Vector3(-.04, -.84, -.54)})


static func low_punch_out() -> Dictionary:     # at the belt, over a long front leg
	return make({"hips": Vector3(12, 26, 0), "chest": Vector3(24, 46, 0), "head": Vector3(8, 2, 0)}, {
		"upperarm_L": Vector3(.30, -.55, -.80), "forearm_L": Vector3(-.05, .10, 1),
		"upperarm_R": Vector3(.05, -.42, 1), "forearm_R": Vector3(.10, -.30, 1),
		"thigh_L": Vector3(.12, -.72, -.66), "shin_L": Vector3(.04, -.66, -.74), "foot_L": Vector3(.4, 0, .9),
		"thigh_R": Vector3(-.06, -.52, .85), "shin_R": Vector3(-.0, -1, -.02)})


static func punch_blocked() -> Dictionary:     # the arm swept across, the body follows it
	return make({"hips": Vector3(10, 34, 4), "chest": Vector3(24, 52, 8), "head": Vector3(8, 14, 0)}, {
		"upperarm_L": Vector3(.60, -.55, -.35), "forearm_L": Vector3(.45, .15, .75),
		"upperarm_R": Vector3(.62, -.62, .50), "forearm_R": Vector3(.85, -.40, .25),
		"thigh_L": Vector3(.16, -.80, -.50), "shin_L": Vector3(.06, -.74, -.62),
		"thigh_R": Vector3(-.10, -.68, .70), "shin_R": Vector3(-.02, -.99, -.08)})


static func hit_high() -> Dictionary:     # clubbed from above: the head snaps down and away
	return make({"hips": Vector3(12, 14, -5), "chest": Vector3(30, 34, -16), "head": Vector3(48, 46, -24)}, {
		"upperarm_L": Vector3(.60, -.75, -.10), "forearm_L": Vector3(.45, -.55, .60),
		"upperarm_R": Vector3(-.70, -.65, -.25), "forearm_R": Vector3(-.55, -.60, .45),
		"thigh_L": Vector3(.14, -.78, .50), "shin_L": Vector3(.03, -.84, -.48),
		"thigh_R": Vector3(-.16, -.90, -.05), "shin_R": Vector3(-.05, -.76, -.60)})


static func kneeling() -> Dictionary:     # the knees give way
	return make({"hips": Vector3(10, 18, -4), "chest": Vector3(40, 30, -12), "head": Vector3(56, 36, -14)}, {
		"upperarm_L": Vector3(.45, -.85, .10), "forearm_L": Vector3(.30, -.85, .30),
		"upperarm_R": Vector3(-.50, -.85, .05), "forearm_R": Vector3(-.35, -.85, .30),
		"thigh_L": Vector3(.14, -.94, .22), "shin_L": Vector3(.05, -.16, -.98), "foot_L": Vector3(0, -.7, -.6),
		"thigh_R": Vector3(-.16, -.96, .10), "shin_R": Vector3(-.05, -.14, -.98), "foot_R": Vector3(0, -.7, -.6)}, 0.50)


static func beckon(up: float) -> Dictionary:     # "come on": the open hand flicks up
	var p := guard()
	p.upperarm_L = Vector3(-.10, -.45, -.88).normalized()
	p.forearm_L = Vector3(0, lerpf(.05, .85, up), -.9).normalized()
	p.head = Basis.from_euler(Vector3(deg_to_rad(6.0), 0, deg_to_rad(5.0))).get_rotation_quaternion()
	return p


static func face_down() -> Dictionary:
	return make({"hips": Vector3(86, 6, 0), "chest": Vector3(88, 10, 0), "head": Vector3(84, 62, 0)}, {
		"upperarm_L": Vector3(.92, -.05, .35), "forearm_L": Vector3(.25, -.03, .95),
		"upperarm_R": Vector3(-.80, -.05, -.50), "forearm_R": Vector3(-.35, -.03, -.90),
		"thigh_L": Vector3(.22, -.02, -.97), "shin_L": Vector3(.14, .0, -.98), "foot_L": Vector3(.3, -.1, -.95),
		"thigh_R": Vector3(-.30, -.06, -.94), "shin_R": Vector3(.10, .05, -.98), "foot_R": Vector3(-.3, -.1, -.95)}, 0.13)


static func thrown() -> Dictionary:     # off the feet, bent round the blow, hips first
	return make({"hips": Vector3(-4, -8, 0), "chest": Vector3(42, -14, 0), "head": Vector3(50, -8, 0)}, {
		"upperarm_L": Vector3(.34, -.84, .42), "forearm_L": Vector3(-.72, -.10, .68),
		"upperarm_R": Vector3(-.36, -.84, .40), "forearm_R": Vector3(.70, -.24, .66),
		"thigh_L": Vector3(.14, -.42, .90), "shin_L": Vector3(.04, -.78, .62), "foot_L": Vector3(0, .5, .8),
		"thigh_R": Vector3(-.18, -.58, .80), "shin_R": Vector3(-.06, -.92, .38), "foot_R": Vector3(0, .2, .9)}, 0.86)


static func falling() -> Dictionary:
	return make({"hips": Vector3(-46, -6, 0), "chest": Vector3(-52, -10, 0), "head": Vector3(-30, -8, 0)}, {
		"upperarm_L": Vector3(.75, .35, .55), "forearm_L": Vector3(.35, .55, .75),
		"upperarm_R": Vector3(-.75, .30, .55), "forearm_R": Vector3(-.35, .5, .8),
		"thigh_L": Vector3(.15, -.20, .96), "shin_L": Vector3(.05, -.55, .8), "foot_L": Vector3(0, .8, .5),
		"thigh_R": Vector3(-.20, -.42, .88), "shin_R": Vector3(-.08, -.85, .5), "foot_R": Vector3(0, .6, .7)}, 0.52)


static func lying() -> Dictionary:
	return make({"hips": Vector3(-88, 0, 0), "chest": Vector3(-86, 0, 0), "head": Vector3(-80, 24, 0)}, {
		"upperarm_L": Vector3(.93, -.10, -.30), "forearm_L": Vector3(.60, -.04, -.80),
		"upperarm_R": Vector3(-.80, -.10, .55), "forearm_R": Vector3(-.55, -.05, .80),
		"thigh_L": Vector3(.16, .42, .88), "shin_L": Vector3(.05, -.62, .78), "foot_L": Vector3(.1, .1, 1),
		"thigh_R": Vector3(-.20, -.03, .97), "shin_R": Vector3(-.12, -.04, .99), "foot_R": Vector3(-.5, .8, .2)}, 0.14)


static func walk(phase: float) -> Dictionary:
	var s := sin(phase)
	var lift_l := maxf(0.0, cos(phase))
	var lift_r := maxf(0.0, -cos(phase))
	return make({"hips": Vector3(3, 8 * s, 0), "chest": Vector3(6, -8 * s, 0)}, {
		"upperarm_L": Vector3(.18, -.9, -.35 * s + .1), "forearm_L": Vector3(-.05, -.55, .8),
		"upperarm_R": Vector3(-.18, -.9, .35 * s + .1), "forearm_R": Vector3(.05, -.55, .8),
		"thigh_L": Vector3(.05, -.9, .45 * s + .3 * lift_l), "shin_L": Vector3(.0, -.9, .3 * s - .55 * lift_l - .1),
		"thigh_R": Vector3(-.05, -.9, -.45 * s + .3 * lift_r), "shin_R": Vector3(.0, -.9, -.3 * s - .55 * lift_r - .1)})
