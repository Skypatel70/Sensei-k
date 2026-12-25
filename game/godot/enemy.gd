extends "res://fighter.gd"
## An attacker. The rules live in Python; this only acts them out.

signal contact(kind: String)

const Recorded := preload("res://recorded.gd")

const GUARD_AT := 2.15
const HIT_AT := 0.92          # where the player's fist ends
const DEEP := 0.18            # from the middle of the body to the cloth in front
const STAGGER_S := 0.30
const FAST := ["landed", "approach", "attack", "blocked", "half_blocked", "down", "meet_block", "meet_strike", "deflected", "reel"]
const REACH := {"kick": 1.28, "punch": 1.05, "round": 1.22, "side": 1.30}
const PAST := {"kick": -0.04, "punch": 0.03, "round": -0.04, "side": -0.04}     # how far the foot or fist gets beyond the block
const THICK := {"kick": 0.085, "punch": 0.07, "round": 0.085, "side": 0.085}   # from the middle of one limb to the middle of the other
const COIL := 0.30            # of the attack: the knee comes up, or the fist goes back
const LAUNCH := 0.82          # and here it is let go
const SNAP := 0.78            # of the attack is winding up
const SAFE := {"kick": 0.54, "punch": 0.44, "round": 0.54, "side": 0.56}   # an ankle or fist stays this far from the middle of the body until it is blocked or a hit
const WIND_S := 0.667         # an attack starts this long before it lands
const FALL_PACE := 1.0
const INTO_FIST := 0.10       # seconds to step into a blow the rules saw first
const FLIGHT := {"fall": 0.45, "slip": 0.58, "flip": 0.76, "kneel": 0.74, "spin": 0.74}     # seconds from the blow to the floor
const STANCES := ["karate", "box", "knife"]
# The entrances: the recording, its first and last second, how much higher it
# starts, and what is heard when (second, sound, how hard it shakes the floor).
const ENTRANCES := {
	"shadow": {"clip": "walk", "from": 0.55, "to": 2.95, "drop": 0.0,
		"cues": [[0.25, "step", 0.1], [0.80, "step", 0.1], [1.35, "step", 0.15], [1.90, "step", 0.2], [2.35, "snap", 0.0]]},
	"wheel": {"clip": "cartwheel", "from": 0.10, "to": 2.02, "drop": 0.0,
		"cues": [[0.35, "whoosh", 0.0], [0.75, "step", 0.2], [1.05, "whoosh", 0.0], [1.50, "step", 0.4], [1.90, "snap", 0.0]]},
	"leaper": {"clip": "flying_kick", "from": 0.0, "to": 1.85, "drop": 0.0,
		"cues": [[0.45, "step", 0.2], [0.72, "step", 0.3], [0.90, "whoosh", 0.0], [1.20, "whoosh", 0.0], [1.52, "boom", 1.0]]},
	"tiger": {"clip": "handspring", "from": 0.0, "to": 1.68, "drop": 0.0,
		"cues": [[0.10, "whoosh", 0.0], [0.32, "step", 0.3], [0.55, "whoosh", 0.0], [1.05, "boom", 0.9], [1.62, "snap", 0.0]]},
	"spider": {"clip": "side_flip", "from": -0.30, "to": 0.72, "drop": 4.2, "crouch": 0.36,
		"cues": [[0.0, "whoosh", 0.0], [0.60, "boom", 1.0], [1.50, "snap", 0.0]]}}
const CROUCH := 0.6           # seconds a landing is held, almost still
const RIDE := 0.13            # seconds the block carries the attack along

var degrees := 0.0            # which way from the player: 0 front, 90 left
var mode := "approach"
var clock := 0.0
var length := 2.0             # of the approach
var distance := 6.2
var attack_kind := "kick"
var hand := "R"               # the side that attacks
var next := {"kinds": ["kick"], "blocker": "L", "level": "low"}     # the attack after this one, and the arm that will block it
var again := false            # after a good block it attacks once more
var level := "low"            # how high the attack comes: low, middle or high
var goal_degrees := 0.0       # it circles to here
var stance := "karate"
var fall_kind := "fall"
var entry := ""
var entry_wait := 0.0         # the one before is still falling
var entry_pace := 1.0
var entry_from := 0.0
var entry_cue := 0
var near := 9.0               # after a good block it stands no further away than this
var beckons := 0.9            # seconds until it waves the player nearer; under 0 it does
var spun := 0.0               # turned round by the blow, in radians
var attack_part := 0.0        # as told by the rules
var shown_part := 0.0
var from_pose := {}
var from_distance := 0.0
var power := 1.0
var touched := false
var stride := 0.0
var time := 0.0
var glow := 0.0
var fallen := false
var guarded_by := ""          # the arm the player blocks with, "L" or "R"
var struck_from := {}

var stand := Poses.make({}, {"upperarm_L": Vector3(.2, -1, .05), "upperarm_R": Vector3(-.2, -1, .05),
	"forearm_L": Vector3(.05, -.9, .3), "forearm_R": Vector3(-.05, -.9, .3),
	"thigh_L": Vector3(.1, -1, 0), "thigh_R": Vector3(-.1, -1, 0), "shin_L": Vector3(.04, -1, -.03), "shin_R": Vector3(-.04, -1, -.03)})
var on_guard := Poses.guard()
var wide := Poses.open_wide()
var hurt := Poses.hit()
var folded := Poses.hit_low()
# Meeting the player's own move:
var reached := 0.0            # the same as shown: when the player already stands in the move, the enemy still takes its time
var beaten := false           # goes down as soon as it can
var haste := 4.0              # how much of its part it catches up with in a second
var gave_up := -1.0           # how far the player's move was when the enemy stopped waiting for it
var meet_part := 0.0          # 1 when the player's fist arrives
var fist := Vector3.ZERO      # where that fist is
var low := false              # it lands on the body, not the head
var thrown := Poses.thrown()
var clubbed := Poses.hit_high()
var landed := false           # the rules say the move was good
var elbow := Vector3.ZERO     # and the elbow behind it
var arm := ""                 # which arm of the player this is, "L" or "R"
var touch := Vector3.ZERO     # where the limbs meet
var body := Vector3.ZERO      # the middle of the player's body, for a blow that gets through
var was_ahead := 0.0
var snap_s := 0.07            # the body gives way at once for this long
var lead := 0.0
var kept_off := 0.0           # how far the body is held back so that nothing touches too soon
var side := 0.0               # a step aside, so the blow meets the middle of the body
# Footwork: each foot grips the floor until the body has moved on.
var grips := {}               # foot -> its place on the floor
var steps := {}               # foot -> [where it left, how far through the step]
var tall := 0.0
var was_mode := ""
var holds := {}               # foot -> what decides where it is
var feet_at := {}             # foot -> where it was drawn
var aimed := {}               # the pose before the feet hold on to the floor
var was_at := Vector3.ZERO
var speed := Vector3.ZERO
var going := Vector3.ZERO     # the same, of the last picture alone
var drift := 0.0              # circling, in degrees
var feint_at := 2.2
var stand_at := GUARD_AT     # where the last quick step went
var drift_to := 0.0
var step_at := 0.9
signal stepped(at: Vector3, hard: float)
signal cue(sound: String, hard: float)


func way() -> Vector3:
	return Vector3(-sin(deg_to_rad(degrees + drift)), 0, -cos(deg_to_rad(degrees + drift)))


func limb() -> String:
	return ("hand_" if attack_kind == "punch" else "foot_") + hand


func upper() -> String:
	return ("upperarm_" if attack_kind == "punch" else "thigh_") + hand


func lower() -> String:
	return ("forearm_" if attack_kind == "punch" else "shin_") + hand


## The poses are made for the right side.
func _mine(p: Dictionary) -> Dictionary:
	return Poses.mirrored(p) if hand == "L" else p


## Chooses the next attack. A kick comes from the side the block sweeps to.
func next_attack() -> void:
	var blocker: String = next.blocker
	level = next.level
	attack_kind = next.kinds[0]
	next.kinds = next.kinds.slice(1) + [next.kinds[0]]
	hand = blocker if attack_kind == "punch" else "R" if blocker == "L" else "L"
	guarded_by = blocker
	on_guard = _mine(_guard(0.0))
	wide = _mine(Poses.open_wide())


func _guard(t: float) -> Dictionary:
	if stance == "karate":
		var p := Poses.guard()
		p.chest = p.chest * Quaternion(Vector3.RIGHT, 0.012 * sin(t * 2.2))
		return p
	var p := Recorded.pose(stance, (0.13 if stance == "box" else 0.2) * sin(t * 1.9))      # people never stand quite still
	p.height = -1.0
	return p


## Comes in with `kind`, after `wait` seconds, and stands in guard after `seconds` in all.
func entrance(kind: String, seconds: float, wait: float) -> void:
	entry = kind
	entry_wait = wait
	entry_cue = 0
	var e: Dictionary = ENTRANCES[kind]
	var whole: float = e.to - e.from + (CROUCH if e.has("crouch") else 0.0)
	entry_pace = clampf(whole / maxf(seconds - wait - 0.25, 0.3), 1.0, 1.5)
	entry_from = maxf(0.0, whole - (seconds - wait - 0.25) * entry_pace)      # no time for all of it: skip the start
	enter("entrance")
	_enter_pose(0.0)


func _enter_pose(t: float) -> Dictionary:
	var e: Dictionary = ENTRANCES[entry]
	var at: float = e.from + entry_from + t
	if e.has("crouch") and at > e.crouch:      # lands, waits, and rises
		var held := clampf((at - e.crouch) / (CROUCH + 0.06), 0.0, 1.0)
		at = e.crouch + 0.06 * held + maxf(0.0, at - e.crouch - CROUCH - 0.06)
	var before := Recorded.before(e.clip)
	var left := Recorded.way_left(e.clip, at - before) - Recorded.way_left(e.clip, e.to - before)
	distance = GUARD_AT + left.y
	side = -left.x
	var p := Recorded.pose(e.clip, at - before)
	if e.drop:
		var above := maxf(0.0, before - at)
		p.height += e.drop * above
	return p


## Stands on the floor from here on.
func _plant() -> void:
	grips.clear()
	steps.clear()
	for s: String in ["L", "R"]:
		var at := bone_at("foot_" + s)
		grips[s] = Vector3(at.x, maxf(at.y, rest.foot_L.y), at.z)
		feet_at[s] = grips[s]
		holds[s] = "floor"
	tall = pose.height if pose.height > 0.0 else bone_at("hips").y
	speeds.erase("tall")
	was_at = position
	speed = Vector3.ZERO


## Beaten. A body that only just began to stagger has a foot in the air: it finishes that step first.
func go_down() -> void:
	if mode == "reel" and clock < STAGGER_S:
		beaten = true
	else:
		enter("down")


func enter(new_mode: String) -> void:
	beaten = false
	if mode == "entrance" and new_mode != "entrance" and new_mode != "down" and clock > entry_wait:
		_plant()
	if (new_mode == "guard" or new_mode == "open" and again) and mode in ["landed", "deflected", "half_blocked", "blocked"] and guarded_by:
		next_attack()
	snap_s = maxf(0.0, 0.07 - clock) if mode == "reel" and new_mode == "down" else 0.07
	mode = new_mode
	if mode not in ["guard", "attack"]:
		gave_up = -1.0
	clock = 0.0
	if mode == "down" and aimed:      # the feet let go of the floor: from where they are
		aimed = pose.duplicate()
		for limb: String in ["thigh_L", "shin_L", "foot_L", "thigh_R", "shin_R", "foot_R"]:
			speeds.erase(limb)
	from_pose = (aimed if aimed else pose).duplicate()
	from_distance = distance
	touched = false


## The player's move is under way and lands when `part` reaches 1. The enemy
## times the attack to that, so blow and block always come together.
func meet(kind: String, part: float) -> void:
	if mode not in ["meet_block", "meet_strike"]:      # calmer when the player's move is well under way already
		haste = lerpf(4.0, 2.7, clampf(part, 0.0, 1.0))
	if gave_up >= 0.0:
		if absf(part - gave_up) < 0.08 and part < 0.97:
			return
		gave_up = -1.0
	if mode in ["guard", "open", "attack", "entrance"]:
		meet_part = attack_part if mode == "attack" else 0.0
		if mode != "attack":
			shown_part = 0.0
		reached = meet_part
		landed = false
		enter("meet_block" if kind == "block" else "meet_strike")
	meet_part = maxf(meet_part, part)


## The body gives way at once, even while time stands still, so the frozen
## moment shows the blow going in.
func snaps() -> bool:
	return mode in ["reel", "down"] and clock < snap_s or mode == "deflected" and clock < 0.05


## Where the player's arm is now.
func watch(player: Node3D) -> void:
	body = player.bone_at("hips") + way() * 0.13 + Vector3(0, 0.12, 0)
	if arm:
		fist = player.bone_at("hand_" + arm)
		elbow = player.bone_at("forearm_" + arm)


func can_meet() -> bool:
	return mode in ["guard", "open", "attack", "meet_block", "meet_strike"] or mode == "entrance" and clock > entry_wait + 0.3


func _fist_distance(center: Vector3) -> float:
	return clampf((fist - center).dot(way()), 0.35, 1.1)


func approach(seconds: float) -> void:
	length = seconds
	enter("approach")


func act(delta: float, center: Vector3) -> void:
	clock += delta
	time += delta
	if beaten and clock >= STAGGER_S:
		enter("down")
	reached = move_toward(reached, meet_part, haste * delta)
	if mode not in ["down", "entrance"]:
		degrees = move_toward(degrees, goal_degrees, 55.0 * delta)
	var p := pose
	var hold := 0.0           # how firmly the attacking limb is on the block
	match mode:
		"approach":
			var t := clampf(clock / length, 0.0, 1.0)
			distance = lerpf(from_distance, GUARD_AT, t)
			stride += delta * 7.5
			p = Poses.blend(from_pose, _stroll(), clampf(clock / 0.25, 0, 1))
			p = Poses.blend(p, on_guard, smoothstep(0.72, 1.0, t))
			if t >= 1.0:
				enter("guard")
		"entrance":
			knee_time = delta
			var t := (clock - entry_wait) * entry_pace
			var e: Dictionary = ENTRANCES[entry]
			var last: float = e.to - e.from - entry_from + (CROUCH if e.has("crouch") else 0.0)
			p = _enter_pose(clampf(t, 0.0, last))
			while entry_cue < e.cues.size() and t >= e.cues[entry_cue][0] - entry_from:
				if e.cues[entry_cue][0] >= entry_from:
					cue.emit(e.cues[entry_cue][1], e.cues[entry_cue][2])
				entry_cue += 1
			if t >= last:
				enter("guard")
		"guard":
			# Still, then a quick half step, then still again. Never floating.
			step_at -= delta
			if step_at < 0.0:
				match stance:
					"box":        # light on the feet: short, quick, in and out
						step_at = randf_range(0.32, 0.7)
						stand_at = GUARD_AT + (0.14 if stand_at < GUARD_AT else -0.12)
						drift_to = clampf(drift_to + randf_range(-6.0, 6.0), -10.0, 10.0)
					"knife":      # low, circling
						step_at = randf_range(0.7, 1.2)
						stand_at = GUARD_AT + randf_range(0.0, 0.15)
						drift_to = -signf(drift_to + 0.01) * randf_range(8.0, 15.0)
					_:
						step_at = randf_range(0.8, 1.7)
						stand_at = GUARD_AT + randf_range(-0.10, 0.16)
						drift_to = randf_range(-9.0, 9.0)
			distance = lerpf(distance, minf(stand_at, near), 1.0 - exp(-13.0 * delta))
			var still := _mine(_guard(time))
			beckons -= delta
			if beckons < 0.0 and beckons > -1.1 and entry:      # "come on"
				var wave := _mine(Poses.beckon(0.5 - 0.5 * cos((beckons + 0.15) * TAU / 0.42)))
				still = Poses.blend(still, _above(wave, still), smoothstep(0.0, 0.18, -beckons) * smoothstep(-1.1, -0.92, beckons))
			elif beckons < -1.1:
				beckons = randf_range(5.0, 9.0)
			feint_at -= delta
			if feint_at < 0.0:
				feint_at = randf_range(1.8, 3.4)
			elif feint_at < 0.20:      # a twitch of the shoulders
				still = Poses.blend(still, _mine(Poses.punch_ready() if attack_kind == "punch" else Poses.kick_load()), 0.4 * sin(PI * clampf(feint_at / 0.20, 0.0, 1.0)))
			p = Poses.strike(from_pose, [[0.0, 0.22, still]], clock)
		"attack":
			shown_part = lerpf(shown_part, attack_part, 1.0 - exp(-14.0 * delta))
			p = _attack_pose(shown_part)
			distance = _closing(from_distance, REACH[attack_kind])
		"meet_block":
			shown_part = maxf(shown_part, reached)
			p = _attack_pose(shown_part)
			distance = _closing(from_distance, _distance_to(_blocking_point(), PAST[attack_kind], center))
			hold = smoothstep(0.86, 1.0, shown_part)
			if reached >= 1.0:
				enter("deflected")
				contact.emit("block")
			elif clock > 2.0:      # the player has stopped halfway: wait until the move goes on
				gave_up = meet_part
				enter("guard")
		"meet_strike":    # sees it coming too late: braces, and is hit
			var legs := _mine(Poses.braced())
			# Rises for a blow to the body: bent low, the fist would come out of the back.
			p = Poses.strike(from_pose, [[0.0, 0.16, _above(Poses.blend(from_pose, on_guard, 0.85), legs)] if low
				else [0.0, 0.10, _above(Poses.blend(from_pose, wide, 0.6), legs)]], clock)
			distance = lerpf(from_distance, _fist_distance(center) + (DEEP + 0.08 if low else DEEP), smoothstep(0.0, 1.0, reached))
			distance = maxf(distance, _fist_distance(center) + DEEP + 0.6 * (1.0 - reached))      # the fist has to come the last bit
			if reached >= 1.0:
				enter("reel")
				contact.emit("hit")
			elif clock > 2.0:      # the player has stopped halfway: wait until the move goes on
				gave_up = meet_part
				enter("guard")
		"deflected":      # the block knocks the attack off its line, and the body goes after it
			var after := clock - RIDE
			p = Poses.blend(from_pose, _swept(maxf(0.0, clock - RIDE * 0.5)), clampf(clock / (RIDE * 0.5), 0.0, 1.0))
			distance = from_distance if after < 0.0 else lerpf(from_distance, 1.80, smoothstep(0.0, 0.32, after))
			hold = 1.0 - smoothstep(0.0, 0.05, clock - RIDE * 0.5)
			if clock > RIDE + 0.62:
				enter("open" if landed else "guard")
		"reel":           # hit; the rules decide in a moment how badly
			var struck := folded if low else clubbed
			struck = _above(struck, Poses.blend(_mine(Poses.braced()), struck, 0.2))      # the feet stay where they are
			p = Poses.strike(from_pose, [[0.0, 0.045, struck], [0.42, 0.20, on_guard]], clock)
			distance = maxf(from_distance, _fist_distance(center) + (DEEP + 0.08 if low else DEEP)) + 0.45 * (1.0 - exp(-9.0 * maxf(0.0, clock - 0.07)))
			if clock > 0.8:
				enter("guard")
		"landed":     # the player was too slow
			if not touched:           # the last of the snap, into the body
				shown_part = maxf(shown_part, SNAP) + delta * (1.0 - SNAP) / 0.17
				p = _attack_pose(minf(shown_part, 1.0))
				hold = smoothstep(0.80, 1.0, shown_part)
				distance = lerpf(from_distance, _distance_to(body, 0.0, center), smoothstep(SNAP, 1.0, shown_part))
				if shown_part >= 1.0:
					touched = true
					from_pose = p
					contact.emit("through")
					from_distance = distance
					clock = 0.0
			else:
				p = Poses.strike(from_pose, [[0.20, 0.22, on_guard]], clock)
				hold = 1.0 - smoothstep(0.08, 0.20, clock)
				# The blow drives through before the enemy pulls back.
				distance = lerpf(from_distance - 0.02 * smoothstep(0.0, 0.08, clock), GUARD_AT + 0.1, 1.0 - pow(1.0 - clampf((clock - 0.20) / 0.45, 0, 1), 3.0))
				if clock > 1.1:
					enter("guard")
		"blocked":        # the rules saw the block first: strike into it now
			shown_part = minf(1.0, maxf(shown_part, 0.36) + delta * 2.6)
			p = _attack_pose(shown_part)
			distance = _closing(from_distance, _distance_to(_blocking_point(), PAST[attack_kind], center))
			hold = smoothstep(0.86, 1.0, shown_part)
			if shown_part >= 1.0:
				enter("deflected")
				landed = true
				contact.emit("block")
		"half_blocked":   # the same, but the block only slows it down
			if not touched:
				shown_part = minf(1.0, maxf(shown_part, 0.36) + delta * 2.6)
				p = _attack_pose(shown_part)
				distance = _closing(from_distance, _distance_to(_blocking_point(), PAST[attack_kind], center))
				hold = smoothstep(0.86, 1.0, shown_part)
				if shown_part >= 1.0:
					touched = true
					clock = 0.0
					from_pose = p
					from_distance = distance
					contact.emit("weak_block")
			else:
				hold = 1.0 - smoothstep(0.05, 0.25, clock)
				p = Poses.strike(from_pose, [[0.06, 0.09, Poses.blend(from_pose, _knocked(), 0.45)], [0.34, 0.18, on_guard]], clock)
				distance = lerpf(from_distance, GUARD_AT, 1.0 - pow(1.0 - clampf((clock - 0.30) / 0.35, 0, 1), 3.0))
				if clock > 0.8:
					enter("guard")
		"open":      # knocked back, and holds there: the player's turn
			p = from_pose
			if clock > (0.5 if again else 1.6):
				near = 1.85
				enter("guard")
		"hurt":      # hit, but not hard enough
			if not touched:
				touched = true
				contact.emit("weak_hit")
			p = Poses.strike(from_pose, [[0.0, 0.06, Poses.blend(on_guard, hurt, 0.45)], [0.30, 0.18, on_guard]], clock)
			distance = lerpf(from_distance, GUARD_AT, 1.0 - pow(1.0 - clampf(clock / 0.35, 0, 1), 3.0))
			if clock > 0.8:
				enter("guard")
		"down":
			var start: float = 0.0 if landed else INTO_FIST
			if not landed and fall_kind in ["kneel", "spin"]:
				fall_kind = "fall"
			if not landed and clock < start:      # step into the fist
				p = Poses.strike(from_pose, [[0.0, INTO_FIST, hurt]], clock)
				distance = lerpf(from_distance, HIT_AT, clock / start)
			else:
				if not landed and from_pose != struck_from:      # go on from the step into the fist
					from_pose = aimed.duplicate()
					struck_from = from_pose
				var t := clock - start
				var begin := from_distance if landed else HIT_AT
				if low or not landed:
					# Off the feet and onto the back, as fast as a real body falls.
					var flight: float = FLIGHT[fall_kind]
					var u := clampf(t / flight, 0.0, 1.0)
					p = Poses.blend_over(Poses.strike(from_pose, [[0.0, 0.05, folded]], t),
						Recorded.pose(fall_kind, (t - flight) * FALL_PACE, hand == "L"), smoothstep(0.02, 0.24, t))
					if fall_kind == "slip":      # the legs come down last
						p = Poses.blend_over(p, Recorded.pose("fall", 1.0, hand == "L"), smoothstep(0.12, 0.62, t - flight))
					p.height += (0.22 if fall_kind == "fall" else 0.10) * u * (1.0 - u)
					var slid := maxf(0.0, t - flight)
					distance = begin + (1.2 + 0.5 * power) * u + 0.32 * (1.0 - exp(-8.0 * slid))
				else:
					# Clubbed down: the knees hit, a beat, and then the rest.
					var knees := Poses.kneeling()
					var drop := clampf(t / 0.24, 0.0, 1.0)
					var topple := clampf((t - 0.46) / 0.30, 0.0, 1.0)
					p = Poses.blend(Poses.blend(from_pose, knees, drop * drop), Poses.face_down(), pow(topple, 2.2))
					distance = begin + 0.35 * (1.0 - exp(-9.0 * t))
					if fall_kind == "spin":      # whirled round by it, and goes down facing away
						var round := clampf(t / 0.62, 0.0, 1.0)
						spun = (PI if arm == "R" else -PI) * 0.92 * round * (2.0 - round)
						distance += 0.25 * round
				if t > FLIGHT[fall_kind] and not fallen:
					fallen = true
					contact.emit("fall")
			if clock > 2.0:
				fade(clampf((clock - 2.0) / 0.7, 0, 1))
			if clock > 2.8:
				queue_free()
	if glow > 0.0:
		glow = maxf(0.0, glow - delta * 4.0)
		flash(Color(0.34, 0.19, 0.10), glow)
	var calm := mode in ["guard", "open", "landed"]
	drift = lerpf(drift, drift_to if mode == "guard" else 0.0, 1.0 - exp(-((5.0 if stance == "knife" else 9.0) if mode == "guard" else 4.0 if calm else 9.0) * delta))
	rotation.y = deg_to_rad(degrees + drift + 180.0) + spun
	var right := way().cross(Vector3.UP)
	var aside := (fist - center).dot(right) if mode in ["meet_strike", "reel"] else 0.0
	if mode in ["meet_block", "deflected"] and attack_kind == "punch":     # off the line, so the front legs pass each other
		aside = 0.40 if arm == "R" else -0.40
	if mode != "entrance":
		side = lerpf(side, clampf(aside, -0.40, 0.40) * (reached if mode in ["meet_strike", "meet_block"] else 1.0), 1.0 - exp(-20.0 * delta))
	if mode in ["attack", "meet_block", "deflected", "blocked", "half_blocked"]:
		# Nothing touches the body before the block does. The attack closes the last
		# half metre only as the block comes down to meet it.
		var safe: float = SAFE[attack_kind]
		if mode == "deflected":
			safe -= 0.05
		elif mode == "half_blocked":    # the arm is not as far out, so the attack comes nearer
			safe = clampf((_blocking_point() - center).dot(way()) + THICK[attack_kind], 0.32, safe)
		if mode != "deflected":
			safe += 1.7 * maxf(0.0, 1.0 - shown_part)
		var ahead := (position - bone_at(limb())).dot(way())
		lead = lerpf(lead, clampf(ahead - was_ahead, 0.0, 0.08), 1.0 - exp(-60.0 * delta))
		var more := maxf(0.0, safe + ahead + lead - distance)
		var before := mode in ["attack", "meet_block", "blocked"] or not touched and mode == "half_blocked"
		if before:      # at once, but never in one leap
			more = minf(more, kept_off + maxf(7.0 * delta, 0.3 * (more - kept_off)))
		kept_off = more if before and (more < kept_off or mode != "half_blocked") else lerpf(kept_off, more, 1.0 - exp(-45.0 * delta))
		was_ahead = ahead
	else:
		kept_off = lerpf(kept_off, 0.0, 1.0 - exp(-14.0 * delta))
	var goal := center + way() * (distance + kept_off) + right * side
	# Exactly there when it counts, but never there in one leap.
	if mode == "entrance":      # exactly as it was recorded
		position = goal
		was_mode = mode
	elif delta > 0.0:
		var came_from := position
		var fast := mode in FAST
		var leap := fast and mode != was_mode
		was_mode = mode
		if leap:      # what the body was doing dies away; it does not stop dead
			slips["place"] = position - goal
			speeds["place"] = Vector4(speed.x, speed.y, speed.z, 0) * (0.0 if mode in ["reel", "deflected", "down"] else 1.0)
		position = _settle("place", position, goal, false, 45.0 if mode in ["deflected", "reel", "down", "landed"] else 20.0, delta) if fast else position + ((goal - position) * (1.0 - exp(-18.0 * delta))).limit_length(3.6 * delta)
		# A body has weight: before the blocks meet, it cannot turn back in a single picture.
		var now := (position - came_from) / delta
		if mode in ["attack", "meet_block"] and not leap:
			now = going + (now - going).limit_length(230.0 * delta)
			position = came_from + now * delta
		going = now
	var quick := mode in ["reel", "deflected", "meet_strike", "meet_block", "attack", "landed", "blocked", "half_blocked", "down", "open"]
	var shown := _eased(p, delta, 150.0 if quick else 70.0)
	aimed = shown.duplicate()
	if mode not in ["down", "entrance"]:
		_grip(shown, delta)
	show_pose(shown, delta)
	if hold > 0.0:
		if mode == "landed":
			_aim_limb(shown, body, 0.0, hold)
		else:
			_press(shown, hold)
	if mode == "down" and clock >= INTO_FIST and not touched and not landed:
		touched = true
		contact.emit("hit")


func _knocked() -> Dictionary:
	return _mine(Poses.punch_blocked() if attack_kind == "punch" else Poses.kick_blocked())


## The point of the player's forearm that does the blocking.
func _blocking_point() -> Vector3:
	return fist.lerp(elbow, 0.28)


func _limb_long() -> Vector2:
	if attack_kind != "punch":
		return Vector2(thigh_long, shin_long)
	return Vector2((rest.forearm_R - rest.upperarm_R).length(), (rest.hand_R - rest.forearm_R).length())


## How far away to stand so that the straight limb ends `past` behind a point.
func _distance_to(point: Vector3, past: float, center: Vector3) -> float:
	var long := _limb_long()
	var straight := (long.x + long.y) * 0.97 - past
	var v := point - center - (bone_at(upper()) - position)
	var along := v.dot(way())
	return clampf(along + sqrt(maxf(0.02, straight * straight - (v.length_squared() - along * along))), 0.5, 1.6)


## Puts the attacking shin or forearm against the blocking arm: touching, not
## through it, on the side the block comes from.
func _press(p: Dictionary, part: float) -> void:
	var from := bone_at(upper())
	var block := _blocking_point()
	var line := (block - from).normalized()
	var across := line.cross((fist - elbow).normalized())
	across = across.normalized() if across.length() > 0.2 else Vector3.UP
	# A down block comes from above and inside, a rising one from below, a knife hand
	# from inside; the attack lies on the far side.
	var outward := way().cross(Vector3.UP) * (1.0 if arm == "R" else -1.0)
	var comes: Vector3 = {"low": outward * -0.8 + Vector3.UP * 0.6, "middle": -outward, "high": Vector3.UP}[level]
	if across.dot(comes) < 0.0:
		across = -across
	touch = block - across * (THICK[attack_kind] as float) * 0.5
	_aim_limb(p, block - across * (THICK[attack_kind] as float), PAST[attack_kind], part)


## Straightens the attacking limb through a point, `past` beyond it.
func _aim_limb(p: Dictionary, through: Vector3, past: float, part: float) -> void:
	var from := bone_at(upper())
	var long := _limb_long()
	var reach := minf((through - from).length() + past, (long.x + long.y) * 0.985)
	var to := (Basis(Vector3.UP, rotation.y).inverse() * (through - from)).normalized()
	# Bend the knee or elbow as much as the distance asks for.
	var u: Vector3 = p[upper()]
	var l: Vector3 = p[lower()]
	var bend := u - l
	bend = bend - to * bend.dot(to)
	bend = bend.normalized() if bend.length() > 0.05 else (Vector3.UP - to * to.y).normalized()
	var along := (long.x * long.x - long.y * long.y + reach * reach) / (2.0 * reach)
	var out := sqrt(maxf(0.0, long.x * long.x - along * along))
	p[upper()] = Poses._toward(u, (to * along + bend * out).normalized(), part)
	p[lower()] = Poses._toward(l, (to * (reach - along) - bend * out).normalized(), part)
	show_pose(p, 0.0)


## Walking up: the arms swing, the feet are left to `_grip`.
func _stroll() -> Dictionary:
	var p := Poses.walk(stride)
	for limb: String in ["thigh_L", "shin_L", "thigh_R", "shin_R"]:
		p[limb] = stand[limb]
	return p


## Feet hold their place on the floor and step when the body leaves them
## behind. A shove therefore makes the enemy stagger, without a special pose.
func _grip(p: Dictionary, delta: float) -> void:
	if delta <= 0.0:
		return
	var ankle: float = rest.foot_L.y
	var turn := Basis(Vector3.UP, rotation.y)
	speed = speed.lerp((position - was_at) / delta, 1.0 - exp(-14.0 * delta)) if tall > 0.0 else Vector3.ZERO
	speed = speed.limit_length(4.0)
	was_at = position
	knee_time = delta
	var here := {"L": _foot(p, "L"), "R": _foot(p, "R")}
	var lowest := minf(here.L.y, here.R.y)
	var want := ankle - lowest
	var quick := speed.length()
	var spots := {}
	var holding := {"L": "floor", "R": "floor"}
	# In an attack the right leg goes where the recording puts it, over a left foot that stays.
	var striking := mode in ["attack", "meet_block", "blocked", "half_blocked", "landed", "deflected"]
	for s: String in ["L", "R"]:
		var other := "R" if s == "L" else "L"
		var under: Vector3 = position + turn * Vector3(here[s].x, 0, here[s].z)
		under.y = ankle
		var up: float = here[s].y - lowest
		if up > 0.10 and not striking or striking and s == hand or not grips.has(s) and tall <= 0.0:      # a kicking leg goes its own way
			steps.erase(s)
			grips[s] = under + Vector3(0, up, 0)
			spots[s] = grips[s]
			holding[s] = "free"
			continue
		var aim := under + speed * 0.16
		if not steps.has(s):
			var off := Vector2(grips[s].x - under.x, grips[s].z - under.z).length()
			var allowed := 0.45 if striking else 0.13 + 0.10 * minf(quick, 2.0)
			if grips[s].y > ankle + 0.02 or off > allowed and (not steps.has(other) or off > allowed + 0.25):
				steps[s] = [grips[s], 0.0, aim]
		if steps.has(s):
			aim = (steps[s][2] as Vector3).lerp(aim, 1.0 - exp(-6.0 * delta))      # the pose may change; the foot in the air cannot jump
			steps[s][2] = aim
			steps[s][1] = minf(1.0, steps[s][1] + delta / maxf(lerpf(0.26, 0.17, clampf(quick / 2.5, 0, 1)), (aim - steps[s][0]).length() / 5.0))
			var t: float = steps[s][1]
			var from: Vector3 = steps[s][0]
			var at := from.lerp(aim, smoothstep(0.0, 1.0, t))
			at.y = lerpf(from.y, ankle, t) + (0.05 + 0.03 * minf(quick, 2.0)) * sin(PI * t)
			grips[s] = at
			if t >= 1.0:
				grips[s].y = ankle
				steps.erase(s)
				stepped.emit(grips[s], minf(quick / 3.0, 1.0))
		spots[s] = grips[s]
	# When something else starts to decide where a foot is, it goes there quickly but not at once.
	for s: String in ["L", "R"]:
		if feet_at.has(s):
			spots[s] = _settle("foot" + s, feet_at[s], spots[s], holds[s] != holding[s], 17.0, delta)
		holds[s] = holding[s]
	# Sink as far as the longer leg needs.
	var low_enough := want
	for s: String in ["L", "R"]:
		var hip := _hip(p, s)
		var from: Vector3 = spots[s] - position - turn * Vector3(hip.x, 0, hip.z)
		var leg := (thigh_long + shin_long) * 0.985
		# A foot left too far behind is dragged along instead of pulling the body down.
		var high: float = maxf(want - 0.06, 0.2) + hip.y - spots[s].y
		var most := sqrt(maxf(0.01, leg * leg - high * high))
		var flat := Vector3(from.x, 0, from.z)
		if flat.length() > most and holding[s] == "floor":
			var pull := (flat - flat.limit_length(most)).limit_length(maxf(7.0 * delta, 0.3 * (flat.length() - most)))
			spots[s] -= pull
			grips[s] = spots[s]
			flat -= pull
		low_enough = minf(low_enough, spots[s].y + sqrt(maxf(0.04, leg * leg - flat.length_squared())) - hip.y)
	want = maxf(low_enough, want - 0.18)      # rather a foot off the floor than a body on it
	if tall <= 0.0:
		tall = want
	tall = _glide("tall", Vector4(tall, 0, 0, 0), Vector4(want, 0, 0, 0), 26.0, delta).x
	for s: String in ["L", "R"]:
		feet_at[s] = spots[s]
		_reach(p, s, turn.inverse() * (spots[s] - position) - Vector3(0, tall, 0))
	p.height = tall
	p.standing = true


## No part changes its speed at once, not even when the enemy changes its mind.
func _eased(p: Dictionary, delta: float, pace: float) -> Dictionary:
	var out := p.duplicate()
	if delta <= 0.0:
		return out
	if aimed.is_empty():
		aimed = pose.duplicate()
	for part: String in ["hips", "chest", "head"]:
		var now: Quaternion = aimed[part]
		var to: Quaternion = p[part]
		if now.dot(to) < 0.0:
			to = -to
		var q := _glide(part, Vector4(now.x, now.y, now.z, now.w), Vector4(to.x, to.y, to.z, to.w), pace, delta)
		out[part] = Quaternion(q.x, q.y, q.z, q.w).normalized()
	for limb: String in Poses.LIMBS:
		var way := _glide3(limb, aimed[limb], p[limb], pace, delta)
		out[limb] = way.normalized() if way.length() > 0.3 else p[limb]
	return out


## The recorded attack; it lands when `t` is 1.
func _attack_pose(t: float) -> Dictionary:
	var p := Recorded.pose(attack_kind, (t - 1.0) * WIND_S)
	p.height = -1.0
	if attack_kind == "punch":      # at the belt: the back bends and the arm slopes down; at the face it rises
		var much := smoothstep(0.75, 1.0, t)
		var slope: Vector2 = {"low": Vector2(-0.45, -0.35), "middle": Vector2(-0.12, -0.05), "high": Vector2(0.20, 0.28)}[level]
		p.chest = (p.chest as Quaternion) * Quaternion(Vector3.RIGHT, (-0.24 if level == "low" else -0.06) * much)
		p.upperarm_R = Poses._toward(p.upperarm_R, Vector3(0, slope.x, -0.93).normalized(), 0.8 * much * much)
		p.forearm_R = Poses._toward(p.forearm_R, Vector3(0, slope.y, -0.95).normalized(), 0.8 * much * much)
	return Poses.blend(from_pose, _mine(p), minf(smoothstep(0.0, 0.22, t), smoothstep(0.0, 0.16, clock)))


## What the body does after its attack is knocked aside: the recorded landing,
## with the limb swept off its line.
func _swept(t: float) -> Dictionary:
	var p := Recorded.pose(attack_kind, t)
	p.height = -1.0
	var much := smoothstep(0.0, 0.10, t) * (1.0 - smoothstep(0.22, 0.45, t))
	if attack_kind != "punch":
		for limb: String in ["thigh_R", "shin_R", "foot_R"]:
			p[limb] = (p[limb] as Vector3).rotated(Vector3.UP, -0.75 * much).rotated(Vector3.RIGHT, -0.35 * much)
		p.hips = Quaternion(Vector3.UP, -0.30 * much) * (p.hips as Quaternion)
		p.chest = Quaternion(Vector3.UP, -0.22 * much) * (p.chest as Quaternion) * Quaternion(Vector3.RIGHT, -0.22 * much)
		return _mine(p)
	# The fist is swept across, or up over the head, and the arm comes back to the guard.
	var tip: float = {"low": -0.55, "middle": -0.10, "high": 0.60}[level]
	var back := smoothstep(0.26, 0.40, t)
	var home := _mine(on_guard)      # back to the right-handed one
	for limb: String in ["upperarm_R", "forearm_R"]:
		p[limb] = (p[limb] as Vector3).rotated(Vector3.RIGHT, tip).rotated(Vector3.UP, (0.30 if level == "high" else 0.70) * smoothstep(0.0, 0.09, t))
		p[limb] = Poses._toward(p[limb], home[limb], back)
	p.chest = Quaternion(Vector3.UP, 0.30 * much) * (p.chest as Quaternion) * Quaternion(Vector3.RIGHT, 0.10 if level == "high" else -0.30)
	return _mine(p)


## Only the back, head and arms of a pose; the legs stay as they are.
func _above(p: Dictionary, legs: Dictionary) -> Dictionary:
	var out := p.duplicate()
	for part: String in ["hips", "thigh_L", "shin_L", "foot_L", "thigh_R", "shin_R", "foot_R"]:
		out[part] = legs[part]
	return out


## Comes nearer with the step, and fastest as the blow goes in.
func _closing(from: float, to: float) -> float:
	return lerpf(from, to, smoothstep(0.22, 1.0, shown_part))


## Called every frame with the rules' clock: null while waiting.
func told(part: Variant) -> void:
	if part == null:
		if mode == "attack":
			enter("guard")        # the player got extra time to turn
	elif mode in ["guard", "open"]:
		attack_part = _threat(part)
		shown_part = 0.0
		enter("attack")
	elif mode == "attack":
		attack_part = _threat(part)


## While the rules still wait for the block, the enemy only winds up. The strike
## itself is shown once it is known to be blocked or a hit, so they never look alike.
func _threat(part: float) -> float:
	# Loads early, and coils only when the strike is near.
	return part / 0.7 * 0.28 if part < 0.7 else lerpf(COIL, SNAP, (part - 0.7) / 0.3)
