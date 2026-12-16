extends RefCounted
## Converts Vault layout coordinates (floor, x) into 3D positions, plus model helpers.

const U := 0.6          # metres per layout unit (layout is 40 units wide)
const FH := 3.3         # floor-to-floor height
const ROOM_H := 2.8     # inside height of a room
const DEPTH := 3.8      # room depth (back wall at z=0, open cutaway front at z=DEPTH)
const WALK_Z := 2.3     # where residents walk
const CHAR_HEIGHT := 1.3


static func floor_y(f: float) -> float:
	return -f * FH


static func pos(f: float, x: float) -> Vector3:
	return Vector3(x * U, floor_y(f), WALK_Z)


static func rel_xform(node: Node, root: Node) -> Transform3D:
	var t := Transform3D.IDENTITY
	var p := node
	while p != null and p != root:
		if p is Node3D:
			t = (p as Node3D).transform * t
		p = p.get_parent()
	return t


static func model_aabb(root: Node3D) -> AABB:
	var box := AABB()
	var first := true
	for n in root.find_children("*", "MeshInstance3D", true, false):
		var mi := n as MeshInstance3D
		if mi.mesh == null:
			continue
		var b := rel_xform(mi, root) * mi.get_aabb()
		if first:
			box = b
			first = false
		else:
			box = box.merge(b)
	return box


## Load a model scene ("space/computer-system") and return an instance, or null if missing.
static func load_model(id: String) -> Node3D:
	var folder := id.get_slice("/", 0)
	var file := id.get_slice("/", 1)
	var path := "res://assets/%s/%s.glb" % [folder, file]
	if not ResourceLoader.exists(path):
		push_warning("Missing model: " + path)
		return null
	var scene := load(path) as PackedScene
	return scene.instantiate() as Node3D if scene else null


## Scale a model uniformly to a target height (or width) and stand it on `base`, centred on x/z.
static func place(model: Node3D, base: Vector3, height: float = 0.0, width: float = 0.0, rot_deg: float = 0.0) -> void:
	model.rotation_degrees.y = rot_deg
	var box := model_aabb(model)
	if box.size.y <= 0.0001:
		model.position = base
		return
	var s := 1.0
	if width > 0.0:
		var horiz := box.size.x if abs(fmod(rot_deg, 180.0)) < 45.0 else box.size.z
		s = width / max(horiz, 0.0001)
	elif height > 0.0:
		s = height / box.size.y
	model.scale = Vector3.ONE * s
	var rbox := Basis.from_euler(Vector3(0, deg_to_rad(rot_deg), 0)) * (box.get_center() * s)
	model.position = Vector3(base.x - rbox.x, base.y - box.position.y * s, base.z - rbox.z)
