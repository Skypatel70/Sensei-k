extends Node3D
## Sparks, dust, flashes and the trails behind fast fists and feet.

var soft := _soft()
var trails := {}


## A streak behind something fast. Call `follow` on every picture.
class Trail extends MeshInstance3D:
	const LASTS := 0.13
	const SLOW := 2.6       # metres a second; below this nothing shows
	const FAST := 6.0
	var points: Array = []  # [where, age, strength]
	var wide := 0.05
	var strength := 0.0

	func follow(at: Vector3, eye: Vector3, delta: float) -> void:
		if points and (at - points[-1][0]).length() > 0.6:      # another enemy, not a fast foot
			points.clear()
			strength = 0.0
		for p: Array in points:
			p[1] += delta
		while points and points[0][1] > LASTS:
			points.pop_front()
		if delta > 0.0 and points:
			var speed: float = (at - points[-1][0]).length() / maxf(points[-1][1], 0.001)
			var want := clampf((speed - SLOW) / (FAST - SLOW), 0.0, 1.0) if speed < 25.0 else 0.0
			strength = lerpf(strength, want, 1.0 - exp(-30.0 * delta))
		points.append([at, 0.0, strength])
		var ribbon: ImmediateMesh = mesh
		ribbon.clear_surfaces()
		if points.size() < 3 or strength < 0.02 and points[0][2] < 0.02:
			return
		ribbon.surface_begin(Mesh.PRIMITIVE_TRIANGLE_STRIP)
		for i in points.size():
			var here: Vector3 = points[i][0]
			var along: Vector3 = points[mini(i + 1, points.size() - 1)][0] - points[maxi(i - 1, 0)][0]
			var side := along.cross(eye - here).normalized()
			var young: float = 1.0 - points[i][1] / LASTS
			var tip := smoothstep(0.0, 1.0, minf(1.0, (points.size() - 1 - i) / 3.0))      # it ends in a point, not a box
			var color := Color(1.0, 0.86, 0.66, 0.42 * young * young * points[i][2] * tip)
			for s: float in [-1.0, 1.0]:
				ribbon.surface_set_color(color)
				ribbon.surface_add_vertex(here + side * s * wide * (0.25 + 0.75 * young) * (0.2 + 0.8 * tip))
		ribbon.surface_end()


func trail(name: String, at: Vector3, delta: float, wide := 0.05) -> void:
	if not trails.has(name):
		var t := Trail.new()
		t.mesh = ImmediateMesh.new()
		t.wide = wide
		t.extra_cull_margin = 5.0
		t.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		t.material_override = _paint(Color.WHITE, true)
		t.material_override.vertex_color_use_as_albedo = true
		add_child(t)
		trails[name] = t
	trails[name].follow(at, get_viewport().get_camera_3d().global_position, delta)


## Where something hits: a flash, a ring, streaks that fly on, and a light.
func impact(at: Vector3, way: Vector3, strength: float, color := Color(1.0, 0.72, 0.38)) -> void:
	_grow(at, 0.08, 0.26 + 0.34 * strength, 0.09, Color(1.0, 0.93, 0.8, 0.8))
	_grow(at, 0.15, 0.6 + 0.6 * strength, 0.22, Color(color, 0.18))
	var streaks := _particles(int(10 + 26 * strength), 0.32, at)
	streaks.direction = way
	streaks.spread = 62.0
	streaks.initial_velocity_min = 1.5
	streaks.initial_velocity_max = 4.0 + 5.0 * strength
	streaks.gravity = Vector3(0, -7, 0)
	streaks.particle_flag_align_y = true
	streaks.mesh = BoxMesh.new()
	streaks.mesh.size = Vector3(0.007, 0.10, 0.007)
	streaks.material_override = _paint(color, true)
	_go(streaks)
	var puff := _particles(int(5 + 8 * strength), 0.7, at)     # dust beaten out of the cloth
	puff.direction = way
	puff.spread = 80.0
	puff.initial_velocity_min = 0.3
	puff.initial_velocity_max = 1.3
	puff.damping_min = 2.0
	puff.damping_max = 3.0
	puff.gravity = Vector3(0, 0.1, 0)
	_cloud(puff, 0.34, Color(0.85, 0.78, 0.68, 0.16))
	var light := OmniLight3D.new()
	light.light_color = color
	light.light_energy = 0.7 + 1.4 * strength
	light.omni_range = 2.6
	light.position = at + way * -0.15 + Vector3(0, 0.1, 0)
	add_child(light)
	light.force_update_transform()
	var fade := create_tween()
	fade.tween_property(light, "light_energy", 0.0, 0.16)
	fade.tween_callback(light.queue_free)


## Dust along the floor, from a foot or a falling body.
func dust(at: Vector3, amount: float) -> void:
	var puff := _particles(int(6 + 16 * amount), 0.6 + 0.6 * amount, Vector3(at.x, 0.06, at.z))
	puff.emission_shape = CPUParticles3D.EMISSION_SHAPE_SPHERE
	puff.emission_sphere_radius = 0.08 + 0.3 * amount
	puff.direction = Vector3.UP
	puff.spread = 90.0
	puff.flatness = 0.75
	puff.initial_velocity_min = 0.3 + 0.4 * amount
	puff.initial_velocity_max = 0.8 + 1.6 * amount
	puff.damping_min = 1.8
	puff.damping_max = 3.0
	puff.gravity = Vector3(0, 0.12, 0)
	_cloud(puff, 0.24 + 0.24 * amount, Color(0.80, 0.70, 0.55, 0.13 + 0.10 * amount))


func _cloud(puff: CPUParticles3D, size: float, color: Color) -> void:
	puff.scale_amount_min = 0.5
	puff.scale_amount_max = 1.2
	puff.scale_amount_curve = _curve([Vector2(0, 0.35), Vector2(1, 1)])
	var ramp := Gradient.new()
	ramp.set_color(0, color)
	ramp.set_color(1, Color(color, 0.0))
	puff.color_ramp = ramp
	puff.mesh = QuadMesh.new()
	puff.mesh.size = Vector2.ONE * size
	var m := _paint(Color.WHITE, false)
	m.albedo_texture = soft
	m.vertex_color_use_as_albedo = true
	m.billboard_mode = BaseMaterial3D.BILLBOARD_PARTICLES
	puff.material_override = m
	_go(puff)


## A round glow that grows and goes.
func _grow(at: Vector3, from: float, to: float, seconds: float, color: Color) -> void:
	var glow := MeshInstance3D.new()
	glow.mesh = QuadMesh.new()
	var m := _paint(color, true)
	m.albedo_texture = soft
	m.billboard_mode = BaseMaterial3D.BILLBOARD_ENABLED
	m.billboard_keep_scale = true
	m.no_depth_test = true
	glow.material_override = m
	glow.position = at
	glow.scale = Vector3.ONE * from
	add_child(glow)
	glow.force_update_transform()
	var t := create_tween().set_parallel()
	t.tween_property(glow, "scale", Vector3.ONE * to, seconds).set_ease(Tween.EASE_OUT).set_trans(Tween.TRANS_CUBIC)
	t.tween_property(m, "albedo_color:a", 0.0, seconds)
	t.chain().tween_callback(glow.queue_free)


func _particles(amount: int, seconds: float, at: Vector3) -> CPUParticles3D:
	var p := CPUParticles3D.new()
	p.emitting = false
	p.one_shot = true
	p.explosiveness = 1.0
	p.amount = amount
	p.lifetime = seconds
	p.lifetime_randomness = 0.4
	p.position = at
	p.scale_amount_curve = _curve([Vector2(0, 1), Vector2(1, 0)])
	p.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	return p


func _go(p: CPUParticles3D) -> void:
	add_child(p)
	p.emitting = true
	p.layers = 0             # its first picture would show every speck at the middle of the room
	get_tree().process_frame.connect(func() -> void: p.layers = 1, CONNECT_ONE_SHOT)
	p.finished.connect(p.queue_free)


static func _curve(points: Array) -> Curve:
	var c := Curve.new()
	for p: Vector2 in points:
		c.add_point(p)
	return c


static func _paint(color: Color, bright: bool) -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	m.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	m.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	m.cull_mode = BaseMaterial3D.CULL_DISABLED
	m.albedo_color = color
	if bright:
		m.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	return m


static func _soft() -> GradientTexture2D:
	var g := Gradient.new()
	g.set_color(0, Color.WHITE)
	g.set_color(1, Color(1, 1, 1, 0))
	g.add_point(0.4, Color(1, 1, 1, 0.45))
	var t := GradientTexture2D.new()
	t.gradient = g
	t.fill = GradientTexture2D.FILL_RADIAL
	t.fill_from = Vector2(0.5, 0.5)
	t.fill_to = Vector2(0.5, 0.0)
	t.width = 64
	t.height = 64
	return t
