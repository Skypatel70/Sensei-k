extends RefCounted
## Motion recorded from real people (see tools/recorded.py): attacks, falls,
## entrances and stances. Each can also be seen as in a mirror.

const Poses := preload("res://poses.gd")

static var _clips := {}


static func _load() -> Dictionary:
	if _clips.is_empty():
		var path := ProjectSettings.globalize_path("res://").path_join("../motions/recorded.json")
		_clips = JSON.parse_string(FileAccess.get_file_as_string(path))
	return _clips


## The body `seconds` after the moment the blow lands (before it: negative).
static func pose(clip: String, seconds: float, mirror := false) -> Dictionary:
	var c: Dictionary = _load()[clip]
	var at: float = clampf(c.hit + seconds * c.fps, 0.0, c.height.size() - 1.001)
	var a := _picture(c, int(at))
	var b := _picture(c, int(at) + 1)
	var p := Poses.blend(a, b, at - int(at))
	return Poses.mirrored(p) if mirror else p


## How far the body still has to go until the last picture, in metres: x to its right, y ahead.
static func way_left(clip: String, seconds: float) -> Vector2:
	var c: Dictionary = _load()[clip]
	var at: float = clampf(c.hit + seconds * c.fps, 0.0, c.height.size() - 1.001)
	var i := int(at)
	return Vector2(c.aside[i], c.ahead[i]).lerp(Vector2(c.aside[i + 1], c.ahead[i + 1]), at - i)


## Seconds from the first picture to the one that lands.
static func before(clip: String) -> float:
	var c: Dictionary = _load()[clip]
	return c.hit / c.fps


static func _picture(c: Dictionary, i: int) -> Dictionary:
	var p := {"height": c.height[i]}
	for part: String in ["hips", "chest", "head"]:
		var q: Array = c.parts[part][i]
		p[part] = Quaternion(q[0], q[1], q[2], q[3]).normalized()
	for limb: String in Poses.LIMBS:
		var d: Array = c.parts[limb][i]
		p[limb] = Vector3(d[0], d[1], d[2]).normalized()
	return p


## Read once at the start, so the first enemy does not wait for the disk.
static func warm_up() -> void:
	_load()
