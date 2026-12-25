extends Control
## Everything flat: bars, words, the camera picture. Made to be read from 3 m away.

const GOLD := Color(1.0, 0.80, 0.38)
const RED := Color(0.96, 0.25, 0.20)
const GREEN := Color(0.36, 0.86, 0.50)
const DIM := Color(1, 1, 1, 0.62)

var health := 1.0
var health_slow := 1.0
var enemy_health := 1.0
var enemy_slow := 1.0
var enemy_shown := 0.0
var patience: Variant = null
var danger := 0.0
var hurt := 0.0
var flash := 0.0          # white, for the blow that ends it
var shade := ColorRect.new()
var hold := 0.0
var step := 0
var steps: Array = []
var misses := 0
var recording := false
var checks: Array = []          # [what, whether it is right]: what the move still needs
var check_labels: Array[Label] = []

var move_label := _label(58, Color.WHITE)
var japanese_label := _label(28, GOLD)
var cue_label := _label(40, GOLD)
var big_label := _label(88, Color.WHITE)
var small_label := _label(42, Color.WHITE)
var foe_label := _label(120, RED)
var says_label := _label(34, Color.WHITE)
var foe_at := -9.0        # when the new enemy was named
var you_label := _label(26, Color.WHITE)
var enemy_label := _label(26, Color.WHITE)
var keys_label := _label(20, DIM)
var level_label := _label(26, GOLD)
var camera_label := _label(20, DIM)
var recording_label := _label(28, RED)
var picture := TextureRect.new()
var big_until := 0.0
var now := 0.0


func _label(size_px: int, color: Color) -> Label:
	var label := Label.new()
	var font := FontVariation.new()
	font.base_font = ThemeDB.fallback_font
	font.variation_embolden = 0.9 if size_px > 24 else 0.3
	label.add_theme_font_override("font", font)
	label.add_theme_font_size_override("font_size", size_px)
	label.add_theme_color_override("font_color", color)
	label.add_theme_color_override("font_outline_color", Color(0, 0, 0, 0.85))
	label.add_theme_constant_override("outline_size", maxi(6, size_px / 5))
	label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	return label


func _ready() -> void:
	set_anchors_and_offsets_preset(PRESET_FULL_RECT)
	mouse_filter = MOUSE_FILTER_IGNORE
	# Darker corners pull the eye to the fight.
	shade.set_anchors_and_offsets_preset(PRESET_FULL_RECT)
	shade.mouse_filter = MOUSE_FILTER_IGNORE
	var m := ShaderMaterial.new()
	m.shader = Shader.new()
	m.shader.code = "shader_type canvas_item;
void fragment() {
	vec2 p = (UV - vec2(0.5, 0.52)) * vec2(1.25, 1.1);
	COLOR = vec4(0.015, 0.008, 0.02, 0.78 * smoothstep(0.28, 0.85, length(p)));
}"
	shade.material = m
	shade.show_behind_parent = true
	add_child(shade)
	picture.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	picture.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT
	add_child(picture)
	for label: Label in [move_label, japanese_label, cue_label, big_label, small_label, foe_label, says_label, you_label,
			enemy_label, keys_label, level_label, camera_label, recording_label]:
		add_child(label)
	for i in 5:
		var label := _label(24, Color.WHITE)
		label.horizontal_alignment = HORIZONTAL_ALIGNMENT_LEFT
		check_labels.append(label)
		add_child(label)
	you_label.text = "YOU"
	recording_label.text = "RECORDING YOUR WEBCAM"
	recording_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_LEFT
	enemy_label.text = "ENEMY"
	keys_label.text = "1  2  3  difficulty     R  start again     N  skip move     V  voice     F  full screen     Esc  quit"


func say_big(big: String, small: String, color: Color, seconds: float) -> void:
	big_label.text = big
	big_label.add_theme_color_override("font_color", color)
	small_label.text = small
	big_until = now + seconds
	big_label.pivot_offset = Vector2(size.x / 2.0, 70)
	big_label.scale = Vector2.ONE * 1.35
	create_tween().tween_property(big_label, "scale", Vector2.ONE, 0.18).set_trans(Tween.TRANS_BACK).set_ease(Tween.EASE_OUT)


## A new enemy's name, large at the left, sliding on slowly.
func introduce(name: String, says: String, color: Color) -> void:
	foe_label.text = name
	foe_label.add_theme_color_override("font_color", color)
	says_label.text = says.to_upper()
	foe_at = now


func show_picture(jpg: String) -> void:
	var image := Image.new()
	if image.load_jpg_from_buffer(Marshalls.base64_to_raw(jpg)) == OK:
		picture.texture = ImageTexture.create_from_image(image)


func _place(label: Label, y: float, x := 0.0, width := -1.0) -> void:
	label.position = Vector2(x, y)
	label.size = Vector2(size.x if width < 0 else width, 0)


func _process(delta: float) -> void:
	delta /= maxf(Engine.time_scale, 0.01)
	now += delta
	health_slow = move_toward(maxf(health_slow, health), health, delta * 0.35)
	enemy_slow = move_toward(maxf(enemy_slow, enemy_health), enemy_health, delta * 0.8)
	hurt = maxf(0.0, hurt - delta * 1.6)
	flash = maxf(0.0, flash - delta * 3.5)
	var fade := clampf((big_until - now) / 0.25, 0.0, 1.0)
	big_label.modulate.a = fade
	small_label.modulate.a = fade
	var named := now - foe_at
	var slide := 26.0 * named - 260.0 * exp(-9.0 * named)
	for label: Label in [foe_label, says_label]:
		label.horizontal_alignment = HORIZONTAL_ALIGNMENT_LEFT
		label.visible = named < 2.1
		label.modulate.a = clampf(named / 0.12, 0, 1) * clampf((2.1 - named) / 0.3, 0, 1)
	_place(foe_label, size.y * 0.36, size.x * 0.06 + slide, 900)
	_place(says_label, size.y * 0.36 + 142, size.x * 0.065 + slide * 0.6, 900)
	_place(big_label, size.y * 0.105)
	_place(small_label, size.y * 0.105 + 112)
	_place(cue_label, size.y - 252)
	_place(move_label, size.y - 192)
	_place(japanese_label, size.y - 118)
	_place(keys_label, size.y - 40)
	_place(you_label, 62, 44, 90)
	you_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_LEFT
	_place(enemy_label, 82, size.x - 244, 200)
	enemy_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	enemy_label.modulate.a = enemy_shown
	_place(level_label, 26, size.x / 2.0 - 200, 400)
	_place(recording_label, 104, 72, 460)
	recording_label.visible = recording
	picture.visible = picture.texture != null
	if picture.visible:
		var wide := 384.0
		var tall := wide * picture.texture.get_height() / picture.texture.get_width()
		picture.size = Vector2(wide, tall)
		picture.position = Vector2(28, size.y - tall - 64)   # the right side is where the arrow goes
	# What the game sees of the move, over the camera picture.
	for i in check_labels.size():
		var label := check_labels[i]
		label.visible = i < checks.size() and picture.visible
		if label.visible:
			label.text = checks[i][0]
			label.modulate = GREEN if checks[i][1] else Color.WHITE
			_place(label, picture.position.y - (checks.size() - i) * 34.0 - 12.0, 62, 420)
	queue_redraw()


func _bar(at: Vector2, wide: float, part: float, slow: float, color: Color, right: bool, alpha := 1.0) -> void:
	draw_rect(Rect2(at - Vector2(4, 4), Vector2(wide + 8, 30)), Color(0, 0, 0, 0.62 * alpha))
	var from := func(p: float) -> float: return at.x + (wide * (1.0 - p) if right else 0.0)
	draw_rect(Rect2(from.call(slow), at.y, wide * slow, 22), Color(1, 1, 1, 0.75 * alpha))
	draw_rect(Rect2(from.call(part), at.y, wide * part, 22), Color(color, alpha))
	draw_rect(Rect2(from.call(part), at.y, wide * part, 8), Color(1, 1, 1, 0.18 * alpha))


func _draw() -> void:
	# Red edges when hit; a warmer frame while an attack is on its way.
	var edge := maxf(hurt, danger * 0.45)
	if edge > 0.01:
		var c := Color(0.75, 0.04, 0.02, edge * 0.75)
		var none := Color(c, 0.0)
		var d := size.y * 0.24
		var quad := func(a: Vector2, b: Vector2, e: Vector2, f: Vector2) -> void:
			draw_polygon(PackedVector2Array([a, b, e, f]), PackedColorArray([c, c, none, none]))
		quad.call(Vector2.ZERO, Vector2(size.x, 0), Vector2(size.x, d), Vector2(0, d))
		quad.call(Vector2(0, size.y), size, Vector2(size.x, size.y - d), Vector2(0, size.y - d))
		quad.call(Vector2.ZERO, Vector2(0, size.y), Vector2(d, size.y), Vector2(d, 0))
		quad.call(Vector2(size.x, 0), size, Vector2(size.x - d, size.y), Vector2(size.x - d, 0))
	if flash > 0.0:
		draw_rect(Rect2(Vector2.ZERO, size), Color(1.0, 0.95, 0.85, flash))
	var wide := size.x * 0.34
	_bar(Vector2(40, 36), wide, health, health_slow, GREEN if health > 0.35 else RED, false)
	if enemy_shown > 0.0:
		_bar(Vector2(size.x - 40 - wide, 36), wide, enemy_health, enemy_slow, RED, true, enemy_shown)
	# How far you are in the kata.
	var middle := size.x / 2.0
	var foes: int = int(steps[-1].enemy) if steps else 0
	for i in steps.size():      # one group of dots for every enemy
		var at := Vector2(middle + (i - (steps.size() - 1) / 2.0) * 20.0 + (int(steps[i].enemy) - foes / 2.0) * 14.0, 88)
		draw_circle(at, 9, Color(0, 0, 0, 0.6))
		draw_circle(at, 6, GOLD if i < step else Color.WHITE if i == step else Color(1, 1, 1, 0.28))
	# The enemy's patience, or the hold on the ready stance.
	if patience != null:
		var at := Vector2(size.x - 40 - wide, 68)      # under the enemy's health
		draw_rect(Rect2(at - Vector2(4, 0), Vector2(wide + 8, 14)), Color(0, 0, 0, 0.62))
		draw_rect(Rect2(at.x + wide * (1.0 - patience), at.y + 2, wide * patience, 8), RED.lerp(GOLD, patience))
	elif hold > 0.0:
		draw_arc(Vector2(middle, size.y * 0.56), 46, -PI / 2, -PI / 2 + TAU * hold, 48, GREEN, 12, true)
	if recording:
		draw_circle(Vector2(54, 124), 10, Color(RED, 0.65 + 0.35 * sin(now * 4.0)))
	for i in misses:
		var at := Vector2(30 + wide - i * 34.0, 86)
		draw_line(at - Vector2(8, 8), at + Vector2(8, 8), RED, 5, true)
		draw_line(at - Vector2(8, -8), at + Vector2(8, -8), RED, 5, true)
	if picture.visible:
		for i in checks.size():
			var at := Vector2(42, picture.position.y - (checks.size() - i) * 34.0 + 5.0)
			draw_circle(at, 11, Color(0, 0, 0, 0.7))
			draw_circle(at, 8, GREEN if checks[i][1] else RED)
		draw_rect(Rect2(picture.position - Vector2(3, 3), picture.size + Vector2(6, 6)), Color(0, 0, 0, 0.7))
