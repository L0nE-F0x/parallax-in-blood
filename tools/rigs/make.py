"""Two original characters, modelled, rigged and animated by this script.

    blender --background --factory-startup --python tools/rigs/make.py -- OUT_FOLDER

They stand for the files people really bring, and share nothing with
tools/character.py. tinker.glb is a wind-up robot the way common rigging
services export one: bones in centimetres under a 0.01 armature, prefixed bone
names, clips called "Armature|Walk", three textured materials, one of them with
normal, roughness and metal maps, and a key that is a plain mesh on a bone.
ray.glb is a sea creature with curved (CUBICSPLINE) keys, two clips and no
walk. Same licence as Parallax.
"""
from math import cos, pi, sin
from pathlib import Path
import sys

import bpy
from mathutils import Euler, Matrix, Vector


def image(name, size, paint, data=False):
    img = bpy.data.images.new(name, size, size, alpha=False, is_data=data)
    px = []
    for y in range(size):
        for x in range(size):
            px += [*paint((x + 0.5) / size, (y + 0.5) / size), 1.0]
    img.pixels = px
    img.file_format = "PNG"
    img.pack()
    return img


def material(name, base, normal=None, orm=None, rough=0.6, metal=0.0, glow=None):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    bsdf = next(n for n in nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = metal
    if isinstance(base, bpy.types.Image):
        tex = nodes.new("ShaderNodeTexImage")
        tex.image = base
        links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    else:
        bsdf.inputs["Base Color"].default_value = (*base, 1)
    if normal:
        tex, bump = nodes.new("ShaderNodeTexImage"), nodes.new("ShaderNodeNormalMap")
        tex.image = normal
        links.new(tex.outputs["Color"], bump.inputs["Color"])
        links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    if orm:
        tex, split = nodes.new("ShaderNodeTexImage"), nodes.new("ShaderNodeSeparateColor")
        tex.image = orm
        links.new(tex.outputs["Color"], split.inputs["Color"])
        links.new(split.outputs["Green"], bsdf.inputs["Roughness"])
        links.new(split.outputs["Blue"], bsdf.inputs["Metallic"])
    if glow:
        bsdf.inputs["Emission Color"].default_value = (*glow, 1)
        bsdf.inputs["Emission Strength"].default_value = 1.0
    return mat


class Body:
    """Mesh parts with a weight per bone for every vertex."""

    def __init__(self):
        self.points, self.faces, self.uvs, self.weights, self.slots = [], [], [], [], []

    def grid(self, rows, cols, place, weights, slot, caps=True):
        first = len(self.points)
        for i in range(rows + 1):
            for j in range(cols):
                p = Vector(place(i / rows, j / cols))
                self.points.append(p)
                self.weights.append(weights(p) if callable(weights) else {weights: 1.0})
        for i in range(rows):
            for j in range(cols):
                k = (j + 1) % cols
                self.faces.append([first + i * cols + j, first + i * cols + k, first + (i + 1) * cols + k, first + (i + 1) * cols + j])
                u, v = j / cols, i / rows
                self.uvs.append([(u, v), (u + 1 / cols, v), (u + 1 / cols, v + 1 / rows), (u, v + 1 / rows)])
                self.slots.append(slot)
        for i, flip in ((0, True), (rows, False)) if caps else ():
            ring = [first + i * cols + j for j in range(cols)]
            self.faces.append(ring[::-1] if flip else ring)
            turn = [(0.5 + 0.5 * cos(2 * pi * j / cols), 0.5 + 0.5 * sin(2 * pi * j / cols)) for j in range(cols)]
            self.uvs.append(turn[::-1] if flip else turn)
            self.slots.append(slot)

    def can(self, center, radius, height, weights, slot, cols=20, rows=6, soft=0.12, squash=1.0, turn=None):
        """An upright can with rounded rims. turn is an Euler in degrees."""
        spin = Euler([a * pi / 180 for a in turn]).to_matrix() if turn else Matrix.Identity(3)

        def place(v, u):
            lip = min(v, 1 - v) / 0.17
            r = radius * (1 - soft * (1 - min(1, lip)) ** 2)
            a = 2 * pi * u
            return Vector(center) + spin @ Vector((r * cos(a), r * squash * sin(a), (v - 0.5) * height))

        self.grid(rows, cols, place, weights, slot)

    def ball(self, center, radii, weights, slot, cols=16, rows=10):
        def place(v, u):
            t, a = pi * (0.02 + 0.96 * v), 2 * pi * u
            return (center[0] + radii[0] * sin(t) * cos(a), center[1] + radii[1] * sin(t) * sin(a), center[2] - radii[2] * cos(t))

        self.grid(rows, cols, place, weights, slot)

    def object(self, name, materials):
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata([tuple(p) for p in self.points], [], self.faces)
        layer = mesh.uv_layers.new(name="UVMap")
        for face, uvs, slot in zip(mesh.polygons, self.uvs, self.slots):
            face.material_index, face.use_smooth = slot, True
            for loop, uv in zip(face.loop_indices, uvs):
                layer.data[loop].uv = uv
        for mat in materials:
            mesh.materials.append(mat)
        mesh.set_sharp_from_angle(angle=0.7)
        ob = bpy.data.objects.new(name, mesh)
        bpy.context.collection.objects.link(ob)
        for bone in sorted({b for row in self.weights for b in row}):
            group = ob.vertex_groups.new(name=bone)
            for i, row in enumerate(self.weights):
                if row.get(bone, 0) > 0.001:
                    group.add([i], row[bone], "REPLACE")
        return ob


def skeleton(name, bones):
    data = bpy.data.armatures.new(name)
    rig = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="EDIT")
    for bone, parent, head, tail in bones:
        b = data.edit_bones.new(bone)
        b.head, b.tail = head, tail
        if parent:
            b.parent = data.edit_bones[parent]
    bpy.ops.object.mode_set(mode="POSE")
    for b in rig.pose.bones:
        b.rotation_mode = "QUATERNION"
    return rig


def third(line):
    """glTF curves have handles a third of the way to the next key. Keep the
    slopes Blender chose and move the handles there, so the export is exact."""
    line.update()
    keys = line.keyframe_points
    slopes = [((k.handle_right.y - k.co.y) / (k.handle_right.x - k.co.x)) for k in keys]
    for i, k in enumerate(keys):
        k.handle_left_type = k.handle_right_type = "FREE"
        for handle, other in ((k.handle_left, i - 1), (k.handle_right, i + 1)):
            step = (keys[other].co.x - k.co.x) / 3 if 0 <= other < len(keys) else (1 if other > i else -1)
            handle.x, handle.y = k.co.x + step, k.co.y + slopes[i] * step


def clip(rig, name, keys, curve="LINEAR"):
    """keys: frame -> {bone: (rotation about armature axes in degrees, offset)}."""
    rig.animation_data_create()
    action = bpy.data.actions.new(name)
    rig.animation_data.action = action
    named = sorted({b for row in keys.values() for b in row})
    for frame, row in keys.items():
        for bone in named:
            turn, move = row.get(bone, ((0, 0, 0), (0, 0, 0)))
            p, rest = rig.pose.bones[bone], rig.data.bones[bone].matrix_local.to_3x3()
            spin = Euler([a * pi / 180 for a in turn]).to_matrix()
            p.rotation_quaternion = (rest.inverted() @ spin @ rest).to_quaternion()
            p.location = rest.inverted() @ Vector(move)
            p.keyframe_insert("rotation_quaternion", frame=frame)
            p.keyframe_insert("location", frame=frame)
    for layer in action.layers:
        for strip in layer.strips:
            for bag in strip.channelbags:
                for line in bag.fcurves:
                    for key in line.keyframe_points:
                        key.interpolation = curve
                    if curve == "BEZIER":
                        third(line)
    track = rig.animation_data.nla_tracks.new()
    track.name = name
    track.strips.new(name, min(keys), action).name = name
    rig.animation_data.action = None
    for p in rig.pose.bones:
        p.rotation_quaternion, p.location = (1, 0, 0, 0), (0, 0, 0)


def save(folder, name, sampled):
    bpy.ops.object.mode_set(mode="OBJECT")
    bpy.context.scene.render.fps = 30
    bpy.ops.export_scene.gltf(
        filepath=str(folder / name), export_format="GLB", export_yup=True, export_animations=True,
        export_animation_mode="NLA_TRACKS" if sampled else "ACTIONS", export_force_sampling=sampled, export_optimize_animation_size=False,
        export_image_format="AUTO", export_skins=True, export_all_influences=False)


def tinker(folder):
    """A brass wind-up robot, in centimetres."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    P = "rig:"
    sides = (("Left", 1), ("Right", -1))
    bones = [(P + "Hips", None, (0, 0, 52), (0, 0, 66)), (P + "Spine", P + "Hips", (0, 0, 66), (0, 0, 98)), (P + "Head", P + "Spine", (0, 0, 104), (0, 0, 140))]
    for side, s in sides:
        bones += [(P + side + "Arm", P + "Spine", (s * 27, 0, 92), (s * 41, 0, 76)), (P + side + "ForeArm", P + side + "Arm", (s * 41, 0, 76), (s * 45, -5, 54)),
                  (P + side + "UpLeg", P + "Hips", (s * 12, 0, 52), (s * 12, -1, 30)), (P + side + "Leg", P + side + "UpLeg", (s * 12, -1, 30), (s * 12, 0, 8)),
                  (P + side + "Foot", P + side + "Leg", (s * 12, 0, 8), (s * 12, -14, 3))]
    rig = skeleton("Armature", bones)

    def stripes(u, v):
        edge = min(v, 1 - v) < 0.07
        panel = abs((u * 6) % 1 - 0.5) > 0.47
        return (0.32, 0.16, 0.05) if edge or panel else (0.86, 0.52, 0.16) if int(v * 5) % 2 else (0.93, 0.62, 0.22)

    def rivets(u, v):
        x, y = (u * 12) % 1 - 0.5, (v * 6) % 1 - 0.5
        r = (x * x + y * y) ** 0.5
        k = 0.55 * max(0.0, 1 - abs(r - 0.2) / 0.12)
        return (0.5 + k * x * 2, 0.5 + k * y * 2, 0.98 - k * 0.3) if r > 1e-6 else (0.5, 0.5, 1.0)

    wear = lambda u, v: (1.0, 0.34 + 0.22 * (0.5 + 0.5 * sin(u * 41) * cos(v * 37)), 0.85)
    checks = lambda u, v: (0.05, 0.22, 0.27) if (int(u * 8) + int(v * 8)) % 2 else (0.07, 0.33, 0.38)
    brass = material("Brass", image("brass", 128, stripes), image("rivets", 128, rivets, True), image("wear", 64, wear, True))
    joint = material("Rubber", image("rubber", 32, checks), rough=0.85)
    eyes = material("Eyes", (0.1, 0.9, 1.0), rough=0.3, glow=(0.05, 0.75, 0.9))

    body = Body()
    blend = lambda z: min(1, max(0, (z - 58) / 16))
    body.can((0, 0, 80), 26, 46, lambda p: {P + "Hips": 1 - blend(p.z), P + "Spine": blend(p.z)}, 0, cols=24, rows=9)
    body.can((0, 0, 53), 21, 14, P + "Hips", 1)
    body.can((0, 0, 105), 9, 8, P + "Spine", 1, cols=14, rows=3)
    body.can((0, 0, 124), 24, 32, P + "Head", 0, cols=24, rows=8, soft=0.3)
    body.can((0, 0, 143), 5, 8, P + "Head", 1, cols=12, rows=3)
    for s in (1, -1):
        body.ball((s * 9.5, -21.5, 127), (6.2, 4.5, 6.8), P + "Head", 2)
    body.can((0, -23, 114), 7, 3, P + "Head", 1, cols=14, rows=3, turn=(90, 0, 0), squash=0.4)
    for side, s in sides:
        arm, fore, up, leg, foot = (P + side + n for n in ("Arm", "ForeArm", "UpLeg", "Leg", "Foot"))
        body.ball((s * 28, 0, 92), (9, 9, 9), arm, 0)

        def bend(p, a=arm, b=fore):
            k = min(1, max(0, (82 - p.z) / 12))
            return {a: 1 - k, b: k}

        path = [Vector((s * 29, 0, 90)), Vector((s * 41, 0, 76)), Vector((s * 45, -5, 56))]

        def tube(v, u, path=path):
            t = v * 2
            a, b = (path[0], path[1]) if t < 1 else (path[1], path[2])
            p = a.lerp(b, t % 1 if t < 2 else 1)
            return p + Vector((5.2 * cos(2 * pi * u), 5.2 * sin(2 * pi * u), 0))

        body.grid(10, 12, tube, bend, 1)
        body.ball((s * 45.5, -6, 50), (8.5, 8.5, 9), fore, 0)
        shin = lambda p, a=up, b=leg: {a: min(1, max(0, (p.z - 24) / 12)), b: 1 - min(1, max(0, (p.z - 24) / 12))}
        body.can((s * 12, 0, 30), 6.5, 42, shin, 1, cols=14, rows=10)
        body.can((s * 12, -5, 6), 11, 12, foot, 0, cols=18, rows=4, squash=1.35, soft=0.25)
    ob = body.object("Tinker", [brass, joint, eyes])
    ob.parent = rig
    ob.modifiers.new("Armature", "ARMATURE").object = rig

    # The key has no weights. It hangs on a bone like any prop.
    key = Body()
    key.can((0, 0, 0), 2.2, 16, "x", 0, cols=10, rows=3, turn=(90, 0, 0))
    for s in (1, -1):
        key.can((s * 7.5, 8, 0), 7.5, 3, "x", 0, cols=16, rows=3, turn=(90, 0, 0))
    prop = key.object("Key", [material("Steel", (0.75, 0.78, 0.82), rough=0.3, metal=1.0)])
    prop.vertex_groups.clear()
    prop.parent, prop.parent_type, prop.parent_bone = rig, "BONE", P + "Spine"
    bpy.context.view_layer.update()
    prop.matrix_world = Matrix.Translation((0, 32, 82))

    h, sp, hd = P + "Hips", P + "Spine", P + "Head"
    n = lambda side, part: P + side + part
    clip(rig, "Armature|Idle", {f: {h: ((0, 0, 0), (0, 0, -0.8 * (1 - cos(f / 60 * 2 * pi)))), hd: ((0, 0, 9 * sin(f / 60 * 2 * pi)), (0, 0, 0)),
                                    n("Left", "Arm"): ((0, -3 * (1 - cos(f / 60 * 2 * pi)), 0), (0, 0, 0)), n("Right", "Arm"): ((0, 3 * (1 - cos(f / 60 * 2 * pi)), 0), (0, 0, 0))} for f in range(0, 61, 6)})
    walk = {}
    for f in range(0, 31, 2):
        t, row = f / 30 * 2 * pi, {}
        row[h] = ((0, 5 * sin(t), 0), (0, 0, 1.6 * abs(cos(t)) - 1.6))
        row[sp] = ((3, 0, 6 * sin(t)), (0, 0, 0))
        for side, k in (("Left", 0), ("Right", pi)):
            swing = 27 * sin(t + k)
            lift = max(0, cos(t + k))
            row[n(side, "UpLeg")] = ((-swing, 0, 0), (0, 0, 0))
            row[n(side, "Leg")] = ((34 * lift, 0, 0), (0, 0, 0))
            row[n(side, "Foot")] = ((swing - 34 * lift * 0.8, 0, 0), (0, 0, 0))
            row[n(side, "Arm")] = ((24 * sin(t + k), 0, 0), (0, 0, 0))
        walk[f] = row
    clip(rig, "Armature|Walk", walk)
    rest = {b: ((0, 0, 0), (0, 0, 0)) for b in (h, sp, hd, n("Right", "Arm"), n("Right", "ForeArm"), n("Left", "Arm"))}
    clip(rig, "Armature|Punch", {0: rest, 5: {sp: ((0, 0, -28), (0, 0, 0)), n("Right", "Arm"): ((-35, 0, 0), (0, 0, 0)), n("Right", "ForeArm"): ((-60, 0, 0), (0, 0, 0))},
                                 9: {sp: ((8, 0, 34), (0, 0, 0)), h: ((0, 0, 0), (0, -5, -2)), n("Right", "Arm"): ((-88, 0, 12), (0, 0, 0)), n("Right", "ForeArm"): ((-6, 0, 0), (0, 0, 0))}, 20: rest})
    clip(rig, "Armature|Hit_React", {0: rest, 4: {sp: ((-20, 0, 8), (0, 0, 0)), hd: ((-16, 0, 0), (0, 0, 0)), h: ((0, 0, 0), (0, 5, -2))}, 14: rest})
    clip(rig, "Armature|Victory", {f: {h: ((0, 0, 0), (0, 0, 9 * abs(sin(f / 30 * 2 * pi)))), n("Left", "Arm"): ((0, -105, 0), (0, 0, 0)), n("Right", "Arm"): ((0, 105, 0), (0, 0, 0)), hd: ((0, 10 * sin(f / 30 * 2 * pi), 0), (0, 0, 0))} for f in range(0, 31, 3)})
    clip(rig, "Armature|Death", {0: rest, 8: {sp: ((14, 0, 0), (0, 0, 0)), hd: ((24, 0, 0), (0, 0, 0)), h: ((0, 0, 0), (0, 0, -4))}, 26: {h: ((-88, 0, 0), (0, 10, -29)), hd: ((-8, 0, 14), (0, 0, 0)), n("Left", "Arm"): ((0, -50, 0), (0, 0, 0)), n("Right", "Arm"): ((0, 50, 0), (0, 0, 0))}})
    rig.scale = (0.01, 0.01, 0.01)
    save(folder, "tinker.glb", True)


def ray(folder):
    """A manta that flies by beating its wings. Curved keys, two clips."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bones = [("body", None, (0, -0.2, 0.6), (0, 0.3, 0.6)), ("tail1", "body", (0, 0.45, 0.6), (0, 0.8, 0.6)), ("tail2", "tail1", (0, 0.8, 0.6), (0, 1.15, 0.6))]
    for side, s in (("L", 1), ("R", -1)):
        bones += [("wing1." + side, "body", (s * 0.2, 0, 0.6), (s * 0.55, 0.05, 0.6)), ("wing2." + side, "wing1." + side, (s * 0.55, 0.05, 0.6), (s * 0.95, 0.18, 0.6))]
    rig = skeleton("Manta", bones)

    def spots(u, v):
        for x, y, r in ((0.22, 0.4, 0.06), (0.3, 0.62, 0.045), (0.7, 0.55, 0.05), (0.8, 0.34, 0.04), (0.5, 0.75, 0.035)):
            if (u - x) ** 2 + (v - y) ** 2 < r * r:
                return (0.75, 0.95, 1.0)
        k = v * 0.5
        return (0.05 + 0.1 * k, 0.16 + 0.35 * k, 0.42 + 0.3 * k)

    skin = material("Skin", image("skin", 128, spots), rough=0.55)
    belly = material("Belly", (0.86, 0.92, 0.95), rough=0.6)
    dark = material("Eye", (0.01, 0.01, 0.02), rough=0.15)

    def weigh(p):
        s, x = ("L" if p.x > 0 else "R"), abs(p.x)
        a, b = min(1, max(0, (x - 0.14) / 0.2)), min(1, max(0, (x - 0.45) / 0.22))
        t1, t2 = min(1, max(0, (p.y - 0.38) / 0.2)), min(1, max(0, (p.y - 0.72) / 0.2))
        if x < 0.1:
            return {"body": 1 - t1, "tail1": t1 * (1 - t2), "tail2": t1 * t2}
        return {"body": 1 - a, "wing1." + s: a * (1 - b), "wing2." + s: a * b}

    def surface(top):
        def place(v, u):
            # v runs from wing tip to wing tip, u around the edge profile.
            x = (v * 2 - 1) * 0.98
            k = 1 - abs(x) / 0.98
            chord = 0.06 + 0.52 * k ** 0.75
            middle = 0.05 + 0.16 * (1 - k)
            a = 2 * pi * u
            thick = (0.012 + 0.15 * k ** 2.2) * (1.0 if sin(a) > 0 else 0.55)
            return (x, middle - chord * cos(a), 0.6 + thick * sin(a))
        return place

    body = Body()
    first = len(body.faces)
    body.grid(40, 20, surface(True), weigh, 0)
    for i in range(first, len(body.faces)):
        z = sum(body.points[k].z for k in body.faces[i]) / len(body.faces[i])
        if z < 0.594:
            body.slots[i] = 1
        body.uvs[i] = [(body.points[k].x / 1.96 + 0.5, 0.5 - body.points[k].y / 1.3) for k in body.faces[i]]

    def tail(v, u):
        r = 0.035 * (1 - v * 0.85)
        return (r * cos(2 * pi * u), 0.5 + 0.75 * v, 0.6 + r * sin(2 * pi * u))

    body.grid(14, 8, tail, weigh, 0)
    for s in (1, -1):
        body.ball((s * 0.13, -0.41, 0.66), (0.035, 0.03, 0.035), "body", 2, 12, 8)
        horn = lambda v, u, s=s: (s * (0.1 + 0.03 * sin(v * pi)) + 0.022 * (1 - v * 0.6) * cos(2 * pi * u), -0.46 - 0.16 * v, 0.6 + 0.022 * (1 - v * 0.6) * sin(2 * pi * u))
        body.grid(6, 8, horn, "body", 0)
    ob = body.object("Manta mesh", [skin, belly, dark])
    ob.parent = rig
    ob.modifiers.new("Armature", "ARMATURE").object = rig

    def beat(up, tip, z, pitch, tail_turn):
        row = {"body": ((pitch, 0, 0), (0, 0, z)), "tail1": ((tail_turn, 0, 0), (0, 0, 0)), "tail2": ((tail_turn * 1.4, 0, 0), (0, 0, 0))}
        for side, s in (("L", 1), ("R", -1)):
            row["wing1." + side] = ((0, -s * up, 0), (0, 0, 0))
            row["wing2." + side] = ((0, -s * tip, 0), (0, 0, 0))
        return row

    clip(rig, "Swim", {0: beat(24, 8, -0.05, 0, 6), 15: beat(-20, 14, 0.06, -3, -7), 30: beat(-14, -24, 0.03, 0, -4), 45: beat(24, 8, -0.05, 0, 6)}, "BEZIER")
    clip(rig, "Tail strike", {0: beat(8, 4, 0, 0, 0), 8: beat(20, 10, 0.05, 16, -30), 14: beat(-24, -10, 0, -22, 44), 30: beat(8, 4, 0, 0, 0)}, "BEZIER")
    save(folder, "ray.glb", False)


if __name__ == "__main__":
    target = Path(sys.argv[sys.argv.index("--") + 1]).resolve()
    target.mkdir(parents=True, exist_ok=True)
    tinker(target)
    ray(target)
