extends Node3D
## Draws the fight. What happens is decided in Python (sensei_fight/fight.py).

const Poses := preload("res://poses.gd")
const Fighter := preload("res://fighter.gd")
const Enemy := preload("res://enemy.gd")
const Dojo := preload("res://dojo.gd")
const Hud := preload("res://hud.gd")
const Link := preload("res://link.gd")

const Effects := preload("res://effects.gd")

const SOUNDS := ["hit", "finish", "block", "whoosh", "struck", "drum", "gong", "chime", "wrong", "fall", "step", "boom", "snap", "swell"]
# Who comes in how: the name shown, the colour worn, and how the camera sees it.
# yaw: degrees off the line between the two fighters; far, high: metres from the
# enemy's middle; light: how bright the room is meanwhile.
const FOES := {
	"shadow": {"name": "KAGE", "says": "The Shadow", "color": Color(0.62, 0.04, 0.03), "gi": Color(0.085, 0.085, 0.10),
		"yaw": 40.0, "far": 3.5, "high": -0.75, "fov": 40.0, "light": 0.35},
	"wheel": {"name": "KURUMA", "says": "The Wheel", "color": Color(0.80, 0.42, 0.05), "gi": Color(0.10, 0.075, 0.06),
		"yaw": 66.0, "far": 3.8, "high": -0.35, "fov": 46.0, "light": 0.75},
	"leaper": {"name": "TOBI", "says": "The Leaper", "color": Color(0.10, 0.30, 0.75), "gi": Color(0.06, 0.075, 0.12),
		"yaw": 56.0, "far": 4.0, "high": -0.80, "fov": 48.0, "light": 0.7},
	"tiger": {"name": "TORA", "says": "The Tiger", "color": Color(0.85, 0.62, 0.10), "gi": Color(0.13, 0.09, 0.05),
		"yaw": 62.0, "far": 3.8, "high": -0.45, "fov": 48.0, "light": 0.75},
	"spider": {"name": "KUMO", "says": "The Spider", "color": Color(0.42, 0.10, 0.58), "gi": Color(0.09, 0.07, 0.11),
		"yaw": 60.0, "far": 3.9, "high": -0.75, "fov": 52.0, "light": 0.5}}
const ATTACKS := {"low": ["kick", "punch", "round", "side"], "middle": ["punch", "round"], "high": ["punch"]}      # by how high they come
const WIND_UP := {"block": 40.0, "strike": 34.0}   # pictures before contact in which the enemy starts to answer

var link := Link.new()
var hud := Hud.new()
var dojo := Dojo.new()
var effects := Effects.new()
var player := Fighter.new()
var ghost := Fighter.new()
var enemy: Enemy
var camera := Camera3D.new()
var arrow := MeshInstance3D.new()
var arrow_paint := StandardMaterial3D.new()
var sounds := {}

var moves: Array = []
var state := {"phase": "ready"}
var body := {}
var view_yaw := 0.0
var look := Vector3(0, 1.1, 0)
var shake := 0.0
var arrow_red := 0.0
var mood := 1.0
var clip: Array = []
var clip_clock := 0.0
var time := 0.0
var freeze_until := 0.0
var slow_until := 0.0
var slow_pace := 1.0
var pace := 1.0           # how fast time runs in the picture
var push := 0.0           # the camera leaps toward a hit
var tilt := 0.0
var shot := "wide"        # wide, clash (from the side), fall (low, after the last blow) or entry (a new enemy)
var bags := {}            # what is still to come before anything repeats
var forced := {}          # --entry= --attack= --stance= --fall= of the command line, for tests and films
var shot_at := -9.0
var faller: Enemy
var beside_until := 0.0
var met := -1             # the move whose blow has already landed
var lifted := {"L": false, "R": false}
var swish := {"L": 0.0, "R": 0.0}
var hands := {}
var linger_until := 0.0
var linger_degrees := 0.0
var rim := OmniLight3D.new()       # behind a new enemy, in its colour
var key := OmniLight3D.new()       # on its face
var lit := 0.0


func _ready() -> void:
	var port := 0
	for a in OS.get_cmdline_user_args():
		if a.begins_with("--port="):
			port = int(a.trim_prefix("--port="))
		elif a.begins_with("--check="):
			_check(a.trim_prefix("--check="))
		for what: String in ["entry", "attack", "stance", "fall"]:
			if a.begins_with("--%s=" % what):
				forced[what] = Array(a.get_slice("=", 1).split(","))
	add_child(dojo)
	add_child(effects)
	player.dress({"gi": Color(0.74, 0.73, 0.70), "trousers": Color(0.70, 0.69, 0.66), "belt": Color(0.05, 0.05, 0.06),
		"hair": Color(0.045, 0.035, 0.03), "mask": null, "headband": null})
	add_child(player)
	ghost.dress_as_ghost(Color(0.85, 0.55, 0.20, 0.62))
	ghost.visible = false
	add_child(ghost)
	for light: OmniLight3D in [rim, key]:
		light.omni_range = 5.0
		light.light_energy = 0.0
		add_child(light)
	key.light_color = Color(1.0, 0.86, 0.70)
	camera.fov = 52
	add_child(camera)
	_make_arrow()
	var layer := CanvasLayer.new()
	layer.add_child(hud)
	add_child(layer)
	for name in SOUNDS:
		var s := AudioStreamPlayer.new()
		s.stream = AudioStreamWAV.load_from_file(ProjectSettings.globalize_path("res://sounds/%s.wav" % name))
		add_child(s)
		sounds[name] = s
	# Drawn once now, so the first blow does not wait for the graphics card.
	effects.impact(Vector3(0, 1, -2), Vector3.UP, 0.0)
	effects.dust(Vector3(0, 0, -2), 0.0)
	Enemy.Recorded.warm_up()
	_ready_screen()
	add_child(link)
	link.received.connect(_received)
	link.closed.connect(func() -> void: get_tree().quit())
	if port:
		link.open(port)
	else:
		hud.say_big("SENSEI-K", "Start the game with play.bat", Hud.GOLD, 1e9)


func _ready_screen() -> void:
	hud.say_big("SENSEI-K", "Step back until your whole body shows, then take the ready stance", Hud.GOLD, 1e9)
	hud.move_label.text = "Ready stance"
	hud.japanese_label.text = "yoi"


# What Python tells us ---------------------------------------------------------

func _received(message: Dictionary) -> void:
	match message.t:
		"hello":
			moves = message.moves
			player.hits = moves.map(func(move: Dictionary) -> float: return float(move.hit))
			hud.steps = moves
			hud.level_label.text = message.difficulty
		"state":
			_new_state(message)
		"event":
			_happened(message)
		"recording":
			hud.recording = message.on
		"preview":
			hud.show_picture(message.jpg)
		"problem":
			hud.say_big("NO CAMERA" if "webcam" in message.text else "STOPPED", message.text, Hud.RED, 1e9)


func _new_state(message: Dictionary) -> void:
	state = message
	if message.body != null:
		body = Poses.from_body(message.body)
		player.track(body, message.feet)
		if message.get("clip") != null:
			player.play(message.clip.at, message.clip.mix)
	hud.health = message.health / 100.0
	hud.patience = message.patience if message.attack == null else null
	hud.hold = message.get("hold", 0.0)
	hud.misses = int(message.misses)
	hud.step = int(message.move)
	hud.checks = message.get("checks", []) if message.phase == "fight" else []
	hud.cue_label.text = message.cue if hud.big_until < hud.now else ""
	if enemy and message.phase == "fight":
		enemy.told(message.attack)
	hud.danger = 0.0 if message.attack == null or message.phase != "fight" else sin(PI * minf(message.attack * 0.6, 0.5))


func _happened(e: Dictionary) -> void:
	match e.name:
		"reset":
			if enemy:
				enemy.queue_free()
				enemy = null
			met = -1
			_ready_screen()
		"enemy":
			_spawn(int(e.index), e.seconds, e.get("linger", 0.0))
		"resume":
			hud.big_until = 0.0
			_name_move(int(state.get("move", 0)))
			if enemy:
				enemy.approach(1.5)
		"land":
			_land(e)
		"weak":
			hud.say_big("WEAK", e.fix, Hud.GOLD, 2.4)
			if enemy:
				if moves[int(e.move)].kind == "block":
					if met != int(e.move):
						enemy.shown_part = enemy.shown_part if enemy.mode in ["attack", "meet_block"] else 0.36
						enemy.arm = "R" if moves[int(e.move)].limb == "right" else "L"
						enemy.watch(player)
						enemy.enter("half_blocked")
				elif met != int(e.move):
					enemy.enter("hurt")
				hud.enemy_health = maxf(0.08, hud.enemy_health - 0.06)
		"turn":
			hud.say_big("WRONG WAY", e.say, Hud.RED, 2.2)
			_sound("wrong")
			arrow_red = 1.0
		"struck":
			hud.say_big("TOO SLOW", "The enemy steps back. Same move again", Hud.RED, 2.0)
			if enemy:
				enemy.enter("landed")
		"teach":
			clip = e.clip.filter(func(p: Variant) -> bool: return p != null).map(func(p: Array) -> Dictionary: return Poses.from_body(p))
			clip_clock = 0.0
			ghost.visible = true
			hud.say_big("WATCH THE TEACHER", moves[int(e.move)].name, Hud.GOLD, 3.0)
			_sound("gong")
			if enemy and enemy.mode == "attack":
				enemy.enter("guard")
		"continue":
			ghost.visible = false
			hud.say_big("YOUR TURN", "Take your time. The enemy waits for you", Hud.GREEN, 2.5)
			_sound("chime")
		"pause":
			ghost.visible = false
			hud.say_big("PAUSED", "Step back until your whole body shows, then take the ready stance" if e.reason == "hidden"
				else "Move, then take the ready stance to go on", Color.WHITE, 1e9)
		"won":
			_finish("VICTORY", "Average form %d%%     Hits taken %d     Teacher's help %d" % [e.form, e.hits, e.shown], Hud.GOLD)
		"lost":
			_finish("DEFEATED", "Take the ready stance to try again", Hud.RED)


func _finish(big: String, small: String, color: Color) -> void:
	hud.move_label.text = ""
	hud.japanese_label.text = ""
	await get_tree().create_timer(1.6, true, false, true).timeout
	if state.phase in ["won", "lost"]:
		_sound("gong")
		hud.say_big(big, small, color, 1e9)
		hud.move_label.text = "Ready stance to fight again"


func _name_move(index: int) -> void:
	if index < moves.size():
		hud.move_label.text = moves[index].name
		hud.japanese_label.text = moves[index].japanese


## The next of these, in a random order in which all come before one comes again.
func _draw(what: String, all: Array) -> String:
	var list: Array = forced.get(what.get_slice(" ", 0), []).filter(func(k: String) -> bool: return k in all)
	if list:
		forced[what.get_slice(" ", 0)] = list      # keeps what it turns round
		list.push_back(list.pop_front())
		return list[-1]
	if bags.get(what, []).is_empty():
		var bag := all.duplicate()
		bag.shuffle()
		if bag.size() > 1 and bag[-1] == bags.get(what + " last"):
			bag.reverse()
		bags[what] = bag
	bags[what + " last"] = bags[what].pop_back()
	return bags[what + " last"]


func _spawn(number: int, seconds: float, linger: float) -> void:
	enemy = Enemy.new()
	var entry := _draw("entry", FOES.keys())
	var foe: Dictionary = FOES[entry]
	enemy.dress({"gi": foe.gi, "trousers": foe.gi.darkened(0.15), "belt": foe.color.darkened(0.1),
		"hair": Color(0.03, 0.025, 0.025), "mask": foe.gi.lightened(0.03), "headband": foe.color})
	for i in moves.size():
		if int(moves[i].enemy) == number:
			enemy.degrees = moves[i].degrees
			_name_move(i)
			_prepare(i)
			break
	enemy.show_pose(enemy.stand)
	enemy.stance = _draw("stance", Enemy.STANCES)
	enemy.next_attack()
	enemy.entrance(entry, seconds + linger, linger)
	linger_until = minf(linger_until, time + linger)
	enemy.cue.connect(_entry_cue.bind(enemy))
	enemy.contact.connect(_contact.bind(enemy))
	enemy.stepped.connect(_enemy_stepped)
	enemy.position = player.position + enemy.way() * enemy.distance
	enemy.visible = false      # until it stands where it belongs
	add_child(enemy)
	hud.enemy_health = 1.0
	hud.enemy_slow = 1.0
	if number == 0:
		hud.big_until = 0.0
	if linger > 0.0:      # let the last blow ring out first
		await get_tree().create_timer(linger, true, false, true).timeout
	if is_instance_valid(enemy) and enemy.mode == "entrance":
		_sound("swell", -4.0)
		_sound("drum", -2.0)
		hud.introduce(foe.name, foe.says, foe.color.lightened(0.35))


## What the enemy does until this move answers it: the attack, and from where.
func _prepare(index: int) -> void:
	var move: Dictionary = moves[index]
	var kinds: Array = ATTACKS[move.meets]
	enemy.goal_degrees = move.degrees
	enemy.again = move.kind == "block"
	if index > 0 and moves[index - 1].kind == "strike" and not enemy.again:
		enemy.near = 1.6       # shaken by the last blow, it does not get far
	if enemy.again:
		enemy.next = {"level": move.meets, "blocker": "R" if move.limb == "right" else "L",
			"kinds": range(3).map(func(_n: int) -> String: return _draw("attack " + move.meets, kinds))}


func _entry_cue(sound: String, hard: float, who: Enemy) -> void:
	_sound(sound, 0.0 if sound in ["boom", "snap"] else lerpf(-12.0, 0.0, hard) if sound == "step" else -5.0)
	shake = maxf(shake, 0.9 * hard)
	if sound == "snap":      # the stance: the camera leaps in
		push = 0.8
	if hard > 0.15:
		effects.dust(Vector3(who.position.x, 0, who.position.z), hard)


func _land(e: Dictionary) -> void:
	var move: Dictionary = moves[int(e.move)]
	ghost.visible = false
	var perfect: bool = e.power > 0.75
	var words := ("PERFECT BLOCK" if perfect else "BLOCKED") if move.kind == "block" else ("PERFECT HIT" if perfect else "GOOD HIT")
	hud.say_big("SKIPPED" if e.score == null else words, "" if e.score == null else "Form %d%%" % e.score,
		Hud.GOLD if perfect else Color.WHITE, 1.5)
	var all := moves.filter(func(m: Dictionary) -> bool: return m.enemy == move.enemy)
	hud.enemy_health = 1.0 - float(all.find(move) + 1) / all.size()
	if not e.ko:
		_name_move(int(e.move) + 1)
	if enemy and not e.ko:
		_prepare(int(e.move) + 1)
		if enemy.again and enemy.mode in ["guard", "open"]:
			enemy.next_attack()
	if enemy == null:
		return
	enemy.power = e.power
	if e.ko:
		enemy.fall_kind = _draw("fall low", ["fall", "slip", "flip"]) if not move.high else _draw("fall high", ["kneel", "spin"])
	enemy.landed = met == int(e.move) and enemy.mode not in ["meet_block", "meet_strike", "guard" if e.ko else ""]      # the blow itself was already seen
	if e.ko:
		linger_until = time + 1.7
		linger_degrees = move.degrees
		enemy.go_down()
		if enemy.landed:
			_finisher(enemy)
		enemy = null
	elif not enemy.landed:
		if enemy.mode not in ["attack", "meet_block"]:
			enemy.shown_part = 0.36
		enemy.arm = "R" if move.limb == "right" else "L"
		enemy.watch(player)
		enemy.enter("blocked" if move.kind == "block" else "hurt")


func _enemy_stepped(at: Vector3, hard: float) -> void:
	_sound("step", lerpf(-16.0, -6.0, hard))
	if hard > 0.4:
		effects.dust(at, 0.15 * hard)


## A blow lands.
func _contact(kind: String, who: Enemy) -> void:
	match kind:
		"block", "weak_block":
			var strong := kind == "block"
			var at := who.touch if strong else who.bone_at(who.limb())
			_sound("block", 0.0 if strong else -8.0)
			effects.impact(at, who.way(), 0.45 if strong else 0.1)
			if strong:
				_hit_stop(0.10, 0.60, 0.03)
				push = 0.5
			shake = 0.5 if strong else 0.2
		"through":
			_sound("struck")
			effects.impact(who.body, -who.way(), 0.6, Color(1.0, 0.3, 0.2))
			player.flinch(-who.way())
			hud.hurt = 1.0
			_hit_stop(0.09, 0.35, 0.16)
			shake = 1.0
			push = 0.7
		"weak_hit":
			_sound("block", -6.0)
			effects.impact(who.bone_at("chest"), who.way(), 0.1)
			shake = 0.15
		"hit":
			var at := who.bone_at("chest" if who.low else "head") - who.way() * 0.13
			_sound("hit")
			who.glow = 0.7
			effects.impact(at, who.way(), 0.75)
			# Slow until the rules have judged the blow and the enemy falls.
			_hit_stop(0.14, 0.16, 0.22)
			push = 1.0
			shake = 0.9
			if not who.landed and who.mode == "down":      # the rules were first
				_finisher(who)
		"fall":
			_sound("fall")
			effects.dust(who.bone_at("chest"), 1.0)
			shake = maxf(shake, 0.6)


## The blow that ends it.
func _finisher(who: Enemy) -> void:
	_sound("finish")
	_hit_stop(0.0, 0.32, 0.16 + 0.16 * who.power)
	faller = who
	hud.flash = 0.35
	tilt = 1.0
	shake = maxf(shake, 0.5)


## Time stands still at the moment of contact, then crawls, then runs again.
func _hit_stop(still: float, slow: float, seconds: float) -> void:
	freeze_until = time + still
	slow_until = freeze_until + seconds
	slow_pace = slow


func _sound(name: String, louder := 0.0) -> void:
	sounds[name].pitch_scale = randf_range(0.94, 1.06)
	sounds[name].volume_db = louder
	sounds[name].play()


# Every frame ------------------------------------------------------------------

func _process(delta: float) -> void:
	var real := delta / maxf(Engine.time_scale, 0.01)
	time += real
	pace = 0.02 if time < freeze_until else slow_pace if time < slow_until else move_toward(maxf(pace, 0.2), 1.0, real * 12.0)
	_set_pace.call_deferred(pace)      # not halfway through a picture
	player.follow(delta, real)
	_meet()
	var frozen: bool = state.phase in ["teach", "paused"]
	for child in get_children():
		if child is Enemy and not (frozen and child == enemy):
			child.watch(player)
			child.visible = child.clock > child.entry_wait if child.mode == "entrance" else child.clock > 0.0 or child.mode != "approach"
			child.act(real if child.mode in ["approach", "entrance"] or child.snaps() else delta, player.position)
	_teach(real)
	var coming := shot == "entry" and is_instance_valid(enemy) and enemy.mode == "entrance"
	mood = move_toward(mood, FOES[enemy.entry].light if coming else 0.35 if state.phase == "teach" else 0.6 if state.phase == "paused" else 1.0, real * (5.0 if not coming and mood < 0.99 and state.phase == "fight" else 1.8))
	dojo.set_mood(mood)
	_light_up(real, coming)
	hud.enemy_shown = move_toward(hud.enemy_shown, 1.0 if enemy else 0.0, real * (3.0 if enemy else 0.9))
	_streaks(delta)
	_aim(real)
	_point(real)


## A new enemy steps into its own light.
func _light_up(delta: float, coming: bool) -> void:
	lit = move_toward(lit, 1.0 if coming else 0.0, delta * (4.0 if coming else 1.6))
	if coming:
		rim.light_color = FOES[enemy.entry].color.lightened(0.45)
		var middle := enemy.position + Vector3(0, 1.5, 0)
		var view := (camera.position - middle) * Vector3(1, 0, 1)
		rim.position = middle - view.normalized().rotated(Vector3.UP, 0.5) * 1.5 + Vector3(0, 0.9, 0)
		key.position = middle + view.normalized().rotated(Vector3.UP, 0.9) * 2.2 + Vector3(0, 0.7, 0)
	rim.light_energy = 7.0 * lit
	key.light_energy = 2.4 * lit
	rim.visible = lit > 0.0
	key.visible = lit > 0.0


func _set_pace(to: float) -> void:
	Engine.time_scale = to


## The enemy answers the player's own move, so that the blow is seen and heard
## when the fist arrives and not when the rules have finished judging it.
func _meet() -> void:
	var index := int(state.get("move", 0))
	if enemy == null or state.phase != "fight" or index >= moves.size() or player.clip_at < 0.0 or not enemy.can_meet():
		return
	var move: Dictionary = moves[index]
	var part: float = 1.0 - (move.hit - player.clip_at) / WIND_UP[move.kind]
	if part <= 0.0:
		met = -1 if met == index else met       # the player starts the move again
		return
	# The arm that strikes must be the one on the screen.
	if met == index or player.last_mix[5 if move.limb == "right" else 3] < 0.5:
		return
	enemy.goal_degrees = move.degrees
	enemy.low = not move.high
	enemy.arm = "R" if move.limb == "right" else "L"
	enemy.watch(player)
	enemy.meet(move.kind, part)
	beside_until = maxf(beside_until, time + 0.3)
	if part >= 1.0:
		met = index
		beside_until = time + (3.5 if move.kind == "block" else 1.5)      # stay for the answer to a block


## Trails and the rush of air behind fast hands, and dust under a landing foot.
func _streaks(delta: float) -> void:
	for s: String in ["L", "R"]:
		var hand := player.bone_at("hand_" + s)
		effects.trail("hand" + s, hand, delta, 0.05)
		if hands.has(s) and delta > 0.004:
			var speed: float = (hand - hands[s]).length() / delta
			swish[s] = maxf(0.0, swish[s] - delta)
			if speed > 4.2 and speed < 25.0 and swish[s] == 0.0 and time > 1.0:
				swish[s] = 0.45
				_sound("whoosh", -7.0)
		hands[s] = hand
		var sole: Vector3 = player.soles.get(s, Vector3.ZERO)
		var up: float = sole.y - player.rest.foot_L.y
		if up > 0.035:
			lifted[s] = true
		elif up < 0.012 and lifted[s]:
			lifted[s] = false
			effects.dust(sole, 0.25)
			_sound("step", -4.0)
			shake = maxf(shake, 0.22)
	if enemy:
		effects.trail("kick", enemy.bone_at(enemy.limb()), delta, 0.07)


func _teach(delta: float) -> void:
	if not ghost.visible or clip.is_empty():
		return
	# Play the move, hold it for a second, and play it again.
	clip_clock += delta
	var frame := fmod(clip_clock, clip.size() / 15.0 + 1.0) * 15.0
	var i := mini(int(frame), clip.size() - 1)
	ghost.show_pose(Poses.blend(clip[i], clip[mini(i + 1, clip.size() - 1)], clampf(frame - i, 0, 1)), delta)
	ghost.position = player.position + Basis(Vector3.UP, view_yaw) * Vector3(1.45, 0, -0.35)


func _facing() -> float:
	if time < linger_until:       # watch the enemy fall before turning to the next
		return linger_degrees
	var index := int(state.get("move", 0))
	if moves.is_empty() or state.phase == "ready":
		return 0.0
	return moves[mini(index, moves.size() - 1)].degrees


## Four shots with clean cuts between them. In all of them the camera stays on
## your side, so left on screen is your left.
func _aim(delta: float) -> void:
	var degrees := _facing()
	var toward := Vector3(-sin(deg_to_rad(degrees)), 0, -cos(deg_to_rad(degrees)))
	var playing: bool = state.phase in ["fight", "won"]
	var want := "wide"
	if playing and time < linger_until and is_instance_valid(faller):
		want = "fall"
	elif playing and time < maxf(beside_until, linger_until):
		want = "clash"
	elif playing and is_instance_valid(enemy) and enemy.entry and (enemy.mode == "entrance" and enemy.clock >= enemy.entry_wait
			or enemy.mode == "guard" and enemy.clock < 0.6 and shot == "entry"):
		want = "entry"
	var cut := want != shot and (want in ["fall", "entry"] or shot == "entry" or time - shot_at > 0.6)
	if cut:
		shot = want
		shot_at = time
	var behind := clampf(degrees * 0.36, -50, 50)
	if degrees > 135.0:      # over the other shoulder, or the enemy's back would hide you
		behind = 148.0
	var square := degrees - 90.0 if degrees > 0.0 else degrees + 90.0
	var side := behind + clampf(square - behind, -45.0, 45.0)
	var yaw := behind
	var focus := player.position + Vector3(0, 0.90, 0)
	var far := 3.45
	var high := 0.72
	var fov := 52.0
	match shot:
		"wide":
			if state.phase in ["fight", "teach", "paused"]:
				focus += toward * 0.95
		"entry":       # near the new enemy, going along with it
			var foe: Dictionary = FOES[enemy.entry]
			var on: float = time - shot_at
			yaw = degrees + (-1.0 if degrees > 0.0 else 1.0) * (foe.yaw - 5.0 * on)
			focus = Vector3(enemy.position.x, lerpf(1.12, enemy.bone_at("hips").y + 0.15, 0.4), enemy.position.z)
			far = foe.far - 0.18 * on
			high = foe.high
			fov = foe.fov
		"clash":       # low and still, creeping in
			yaw = side
			focus += toward * 0.68 + Vector3(0, 0.02, 0)
			far = 3.15 - 0.10 * minf(time - shot_at, 2.0)
			high = 0.10
			fov = 45.0
		"fall":        # from the floor, a little behind the one who struck
			yaw = lerpf(side, behind, 0.75)
			var there := faller.position if is_instance_valid(faller) else player.position + toward * 2.0
			focus = player.position.lerp(there, 0.62) + Vector3(0, 1.02, 0)
			far = 3.3
			high = -0.60
			fov = 50.0
	if cut:
		view_yaw = deg_to_rad(yaw)
		look = focus
	else:
		view_yaw = lerp_angle(view_yaw, deg_to_rad(yaw), 1.0 - exp(-2.2 * delta))
		look = look.lerp(focus, 1.0 - exp(-(7.0 if shot == "fall" else 14.0 if shot == "entry" else 3.0) * delta))
	var turn := Basis(Vector3.UP, view_yaw)
	shake = maxf(0.0, shake - delta * 3.6)
	push = push * exp(-5.0 * delta)
	tilt = move_toward(tilt, 0.0, delta * 0.7)
	var hard := 0.045 * shake * shake
	var jolt := Vector3(_wobble(0.0), _wobble(7.0), 0) * hard
	var at := look + turn * Vector3(0.0, high, far)
	at.x = clampf(at.x, -6.0, 6.0)
	at.z = clampf(at.z, -6.0, 6.0)
	camera.position = at + turn * jolt
	camera.fov = fov - 9.0 * push
	camera.look_at(look + turn * jolt * 0.5)
	camera.rotate_object_local(Vector3.BACK, _wobble(3.0) * hard * 0.3 + 0.06 * tilt * float(shot == "fall"))


func _wobble(seed: float) -> float:
	return sin(time * 71.0 + seed) * 0.6 + sin(time * 113.0 + seed * 2.3) * 0.4


func _point(delta: float) -> void:
	arrow.visible = enemy != null and state.phase == "fight"
	arrow_red = maxf(0.0, arrow_red - delta * 0.4)
	if not arrow.visible:
		return
	var wrong: bool = state.get("off") != null and absf(state.off) > 35.0
	if wrong:
		arrow_red = 1.0
	arrow.position = player.position + Vector3(-sin(deg_to_rad(enemy.degrees)), 0, -cos(deg_to_rad(enemy.degrees))) * (0.95 + 0.05 * sin(time * 5.0)) + Vector3(0, 0.015, 0)
	arrow.rotation.y = deg_to_rad(enemy.degrees)
	arrow.scale = Vector3.ONE * (1.0 + 0.6 * arrow_red)
	var color := Hud.GOLD.lerp(Hud.RED, clampf(arrow_red * 2.0, 0, 1))
	arrow_paint.albedo_color = Color(color, 0.42 + 0.5 * arrow_red)


func _make_arrow() -> void:
	var points := PackedVector3Array([Vector3(0, 0, -.32), Vector3(.26, 0, .02), Vector3(-.26, 0, .02),
		Vector3(-.10, 0, .02), Vector3(.10, 0, .02), Vector3(.10, 0, .30), Vector3(-.10, 0, .02), Vector3(.10, 0, .30), Vector3(-.10, 0, .30)])
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = points
	arrow.mesh = ArrayMesh.new()
	arrow.mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	arrow_paint.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	arrow_paint.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	arrow_paint.cull_mode = BaseMaterial3D.CULL_DISABLED
	arrow.material_override = arrow_paint
	arrow.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(arrow)


## Prints the speed and saves the screen every few seconds.
func _check(folder: String) -> void:
	print("graphics: ", RenderingServer.get_video_adapter_name())
	for i in 100:
		await get_tree().create_timer(4.0, true, false, true).timeout
		print("%d frames a second, %s, move %d" % [Engine.get_frames_per_second(), state.phase, state.get("move", 0) + 1])
		await RenderingServer.frame_post_draw
		get_viewport().get_texture().get_image().save_jpg("%s/check_%d.jpg" % [folder, i], 0.85)


func _unhandled_key_input(event: InputEvent) -> void:
	if not event.pressed or event.echo:
		return
	match event.keycode:
		KEY_1, KEY_2, KEY_3:
			var name: String = ["Beginner", "Normal", "Master"][event.keycode - KEY_1]
			hud.level_label.text = name
			link.send({"do": "difficulty", "name": name})
		KEY_R:
			link.send({"do": "restart"})
		KEY_N:
			link.send({"do": "skip"})
		KEY_V:
			link.send({"do": "voice"})
		KEY_F:
			var full := DisplayServer.window_get_mode() == DisplayServer.WINDOW_MODE_FULLSCREEN
			DisplayServer.window_set_mode(DisplayServer.WINDOW_MODE_WINDOWED if full else DisplayServer.WINDOW_MODE_FULLSCREEN)
		KEY_ESCAPE:
			get_tree().quit()
