extends Node3D
## The dojo, built from simple shapes so there is nothing to license.

const HALF := 6.5
const TALL := 4.2
const SUN := 0.55
const AMBIENT := 0.34
const POOL := 5.0
const LAMP := 1.0

const FLOOR := "
shader_type spatial;
varying vec3 at;
void vertex() { at = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz; }
float hash(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
void fragment() {
	// Tatami: mats of 1.82 x 0.91 m, laid like bricks.
	vec2 p = at.xz + vec2(0.455, 0.455);
	float row = floor(p.y / 0.91);
	p.x += mod(row, 2.0) * 0.91;
	vec2 mat = vec2(floor(p.x / 1.82), row);
	vec2 q = vec2(mod(p.x, 1.82), mod(p.y, 0.91));
	float edge = min(q.y, 0.91 - q.y);
	float seam = min(edge, min(q.x, 1.82 - q.x));
	float dist = length(VERTEX);
	float weave = 0.5 + 0.5 * sin(q.x * 900.0) * sin(q.y * 420.0);
	weave = mix(weave, 0.5, smoothstep(1.0, 3.2, dist));
	vec3 straw = mix(vec3(0.36, 0.33, 0.17), vec3(0.45, 0.40, 0.22), hash(mat));
	straw *= 0.88 + 0.2 * weave;
	float aa = 0.002 + dist * 0.0008;
	float border = 1.0 - smoothstep(0.03 - aa, 0.03 + aa, edge);
	vec3 color = mix(straw, vec3(0.05, 0.075, 0.05), border);
	color *= mix(0.45, 1.0, smoothstep(0.0, 0.004 + aa, seam));
	ALBEDO = color;
	ROUGHNESS = 0.72;
	SPECULAR = 0.3;
}"

const PAPER := "
shader_type spatial;
render_mode cull_disabled;
varying vec2 at;
uniform float glow = 1.0;
void vertex() { at = VERTEX.xy; }
void fragment() {
	// A shoji screen: paper behind thin wooden bars.
	vec2 cell = abs(fract(at / vec2(0.36, 0.30)) - 0.5) * vec2(0.36, 0.30);
	float bar = step(0.166, cell.x) + step(0.138, cell.y);
	vec2 big = abs(fract(at.x / 1.44) - 0.5) * vec2(1.44);
	bar += step(0.68, big.x);
	bar = clamp(bar, 0.0, 1.0);
	float shade = 0.72 + 0.28 * smoothstep(-1.4, 1.4, at.y);
	ALBEDO = mix(vec3(0.42, 0.43, 0.46), vec3(0.075, 0.04, 0.022), bar);
	EMISSION = mix(vec3(0.42, 0.58, 0.95) * 0.17 * shade * glow, vec3(0.0), bar);
	ROUGHNESS = 0.9;
}"

var spot: SpotLight3D
var sun: DirectionalLight3D
var environment: Environment
var paper: ShaderMaterial
var lamps: Array[OmniLight3D] = []


func _init() -> void:
	environment = Environment.new()
	environment.background_mode = Environment.BG_COLOR
	environment.background_color = Color(0.02, 0.015, 0.02)
	environment.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	environment.ambient_light_color = Color(0.46, 0.50, 0.72)
	environment.ambient_light_energy = AMBIENT
	environment.tonemap_mode = Environment.TONE_MAPPER_ACES
	environment.tonemap_exposure = 0.92
	environment.glow_enabled = true
	environment.glow_intensity = 0.7
	environment.glow_bloom = 0.03
	environment.glow_hdr_threshold = 1.05
	environment.fog_enabled = true
	environment.fog_light_color = Color(0.20, 0.20, 0.28)
	environment.fog_density = 0.02
	environment.adjustment_enabled = true
	environment.adjustment_contrast = 1.10
	environment.adjustment_saturation = 0.92
	var world := WorldEnvironment.new()
	world.environment = environment
	add_child(world)

	sun = DirectionalLight3D.new()
	sun.rotation_degrees = Vector3(-54, 34, 0)
	sun.light_color = Color(1.0, 0.86, 0.70)
	sun.light_energy = SUN
	sun.shadow_enabled = true
	sun.shadow_blur = 1.6
	sun.directional_shadow_max_distance = 16.0
	add_child(sun)
	var back := DirectionalLight3D.new()     # a cool edge from behind
	back.rotation_degrees = Vector3(-28, -150, 0)
	back.light_color = Color(0.45, 0.62, 1.0)
	back.light_energy = 0.75
	add_child(back)

	# A pool of warm light where the fight is.
	spot = SpotLight3D.new()
	spot.position = Vector3(0.6, 4.6, 0.8)
	spot.rotation_degrees = Vector3(-90, 0, 0)
	spot.light_color = Color(1.0, 0.80, 0.55)
	spot.light_energy = POOL
	spot.spot_range = 8.0
	spot.spot_angle = 38.0
	spot.spot_angle_attenuation = 1.4
	add_child(spot)

	var ground := MeshInstance3D.new()
	ground.mesh = PlaneMesh.new()
	ground.mesh.size = Vector2.ONE * HALF * 2.0
	ground.material_override = _shader(FLOOR)
	add_child(ground)

	paper = _shader(PAPER)
	var wood := _wood(Color(0.17, 0.085, 0.045))
	var dark := _wood(Color(0.085, 0.043, 0.025))
	for i in 4:
		var wall := Node3D.new()
		wall.rotation.y = i * PI / 2.0
		add_child(wall)
		_box(wall, Vector3(HALF * 2, 0.75, 0.12), Vector3(0, 0.375, -HALF), wood)
		_box(wall, Vector3(HALF * 2, 0.10, 0.2), Vector3(0, 0.78, -HALF + 0.03), dark)
		_box(wall, Vector3(HALF * 2, 0.16, 0.22), Vector3(0, 3.05, -HALF + 0.03), dark)
		_box(wall, Vector3(HALF * 2, TALL - 3.05, 0.12), Vector3(0, (TALL + 3.05) / 2.0, -HALF), _plaster())
		for x in range(-2, 3):
			_box(wall, Vector3(0.2, TALL, 0.24), Vector3(x * HALF / 2.0, TALL / 2.0, -HALF + 0.05), dark)
		var screen := MeshInstance3D.new()
		screen.mesh = QuadMesh.new()
		screen.mesh.size = Vector2(HALF * 2, 2.25)
		screen.position = Vector3(0, 1.92, -HALF + 0.02)
		screen.material_override = paper
		wall.add_child(screen)
	for x in range(-2, 3):
		_box(self, Vector3(0.2, 0.28, HALF * 2), Vector3(x * HALF / 2.0, TALL, 0), dark)
	for z in range(-1, 2):
		_box(self, Vector3(HALF * 2, 0.22, 0.2), Vector3(0, TALL + 0.2, z * HALF / 1.6), dark)
	var roof := _box(self, Vector3(HALF * 2, 0.1, HALF * 2), Vector3(0, TALL + 0.9, 0), _wood(Color(0.05, 0.028, 0.018)))
	roof.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	for child in find_children("*", "MeshInstance3D", true, false):
		if child != ground:
			child.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF

	_front_wall(dark)
	for corner in [Vector2(-1, -1), Vector2(1, -1), Vector2(-1, 1), Vector2(1, 1)]:
		_lantern(Vector3(corner.x * 4.3, 3.0, corner.y * 4.3))
	_dust()


func _front_wall(dark: Material) -> void:
	# The kamiza: a scroll with a red sun, and two staffs on a rack.
	var z := -HALF + 0.2
	_box(self, Vector3(1.5, 2.5, 0.03), Vector3(0, 2.2, z), _flat(Color(0.62, 0.56, 0.45)))
	for y in [0.93, 3.47]:
		var bar := _box(self, Vector3(1.75, 0.08, 0.09), Vector3(0, y, z), dark)
		bar.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var red := MeshInstance3D.new()
	red.mesh = CylinderMesh.new()
	red.mesh.top_radius = 0.46
	red.mesh.bottom_radius = 0.46
	red.mesh.height = 0.01
	red.mesh.radial_segments = 64
	red.rotation.x = PI / 2.0
	red.position = Vector3(0, 2.35, z + 0.022)
	red.material_override = _flat(Color(0.42, 0.03, 0.03))
	add_child(red)
	for side in [-1.0, 1.0]:
		_box(self, Vector3(0.06, 1.0, 0.1), Vector3(side * 2.1 - 0.6, 1.5, z), dark)
		_box(self, Vector3(0.06, 1.0, 0.1), Vector3(side * 2.1 + 0.6, 1.5, z), dark)
		for y in [1.25, 1.5, 1.75]:
			var staff := MeshInstance3D.new()
			staff.mesh = CylinderMesh.new()
			staff.mesh.top_radius = 0.017
			staff.mesh.bottom_radius = 0.017
			staff.mesh.height = 1.6
			staff.rotation.z = PI / 2.0
			staff.position = Vector3(side * 2.1, y, z + 0.08)
			staff.material_override = _wood(Color(0.34, 0.17, 0.07))
			add_child(staff)


func _lantern(at: Vector3) -> void:
	var ball := MeshInstance3D.new()
	ball.mesh = SphereMesh.new()
	ball.mesh.radius = 0.24
	ball.mesh.height = 0.56
	ball.position = at
	var m := StandardMaterial3D.new()
	m.albedo_color = Color(1.0, 0.72, 0.42)
	m.emission_enabled = true
	m.emission = Color(1.0, 0.55, 0.22)
	m.emission_energy_multiplier = 1.7
	ball.material_override = m
	ball.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(ball)
	_box(self, Vector3(0.012, TALL - at.y, 0.012), Vector3(at.x, (TALL + at.y) / 2.0, at.z), _flat(Color(0.03, 0.02, 0.02)))
	var light := OmniLight3D.new()
	light.position = at - Vector3(0, 0.35, 0)
	light.light_color = Color(1.0, 0.62, 0.32)
	light.light_energy = LAMP
	light.omni_range = 6.0
	add_child(light)
	lamps.append(light)


func _dust() -> void:
	var dust := CPUParticles3D.new()
	dust.amount = 70
	dust.lifetime = 9.0
	dust.preprocess = 9.0
	dust.emission_shape = CPUParticles3D.EMISSION_SHAPE_BOX
	dust.emission_box_extents = Vector3(5, 1.6, 5)
	dust.position.y = 1.8
	dust.gravity = Vector3(0, -0.01, 0)
	dust.initial_velocity_max = 0.08
	dust.spread = 180.0
	dust.mesh = QuadMesh.new()
	dust.mesh.size = Vector2.ONE * 0.011
	var m := StandardMaterial3D.new()
	m.billboard_mode = BaseMaterial3D.BILLBOARD_PARTICLES
	m.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	m.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	m.albedo_color = Color(1.0, 0.85, 0.62, 0.42)
	m.distance_fade_mode = BaseMaterial3D.DISTANCE_FADE_PIXEL_ALPHA      # never a big square close to the camera
	m.distance_fade_min_distance = 1.6
	m.distance_fade_max_distance = 2.8
	dust.material_override = m
	add_child(dust)


## 1 is the normal light; lower dims the room while the teacher shows a move.
func set_mood(light: float) -> void:
	sun.light_energy = SUN * light
	spot.light_energy = POOL * light
	environment.ambient_light_energy = AMBIENT * lerpf(0.7, 1.0, light)
	paper.set_shader_parameter("glow", light)
	for lamp in lamps:
		lamp.light_energy = LAMP * light


func _shader(code: String) -> ShaderMaterial:
	var m := ShaderMaterial.new()
	m.shader = Shader.new()
	m.shader.code = code
	return m


func _flat(color: Color) -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	m.albedo_color = color
	m.roughness = 0.95
	return m


func _plaster() -> StandardMaterial3D:
	return _flat(Color(0.36, 0.29, 0.21))


func _wood(color: Color) -> StandardMaterial3D:
	var m := _flat(color)
	var grain := NoiseTexture2D.new()
	grain.noise = FastNoiseLite.new()
	grain.noise.frequency = 0.012
	grain.seamless = true
	var ramp := Gradient.new()
	ramp.set_color(0, Color(0.55, 0.55, 0.55))
	ramp.set_color(1, Color(1.25, 1.25, 1.25))
	grain.color_ramp = ramp
	m.albedo_texture = grain
	m.uv1_triplanar = true
	m.uv1_world_triplanar = true
	m.uv1_scale = Vector3(0.5, 3.0, 0.5)
	m.roughness = 0.55
	return m


func _box(parent: Node3D, size: Vector3, at: Vector3, material: Material) -> MeshInstance3D:
	var box := MeshInstance3D.new()
	box.mesh = BoxMesh.new()
	box.mesh.size = size
	box.position = at
	box.material_override = material
	parent.add_child(box)
	return box
