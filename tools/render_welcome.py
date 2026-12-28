"""Optional offline art source. Run blender -b --factory-startup -t 6 -P tools/render_welcome.py -- shaders/welcome.png."""
from math import pi, cos, sin
from pathlib import Path
import sys
import bpy
from mathutils import Vector

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.engine = 'CYCLES'
scene.cycles.samples = 20
scene.cycles.use_denoising = True
scene.cycles.max_bounces = 4
scene.render.film_transparent = True
scene.render.resolution_x = 1440
scene.render.resolution_y = 1280
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = 'PNG'
scene.render.image_settings.color_mode = 'RGBA'
scene.view_settings.view_transform = 'Khronos PBR Neutral'


def material(label, color, rough=.62, metal=0):
    m = bpy.data.materials.new(label)
    m.use_nodes = True
    tree = m.node_tree
    bsdf = tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*color, 1)
    bsdf.inputs["Metallic"].default_value = metal
    bsdf.inputs["Roughness"].default_value = rough
    noise = tree.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 92
    bump = tree.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = .23
    bump.inputs["Distance"].default_value = .035
    tree.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    tree.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return m


bone = material("Alabaster", (.76, .72, .67))
chalk = material("Chalk", (.99, .94, .86))
basalt = material("Basalt", (.065, .062, .07))
graphite = material("Graphite", (.16, .15, .15))
scarlet = material("Vermilion", (.76, .003, .026), .4)
steel = material("Steel", (.42, .4, .38), .29, .75)


def finish(obj, mat, radius):
    obj.data.materials.append(mat)
    edge = obj.modifiers.new("Edge", "BEVEL")
    edge.width, edge.segments = radius, 3
    obj.modifiers.new("Normals", "WEIGHTED_NORMAL")


def slab(x, y, z, w, d, h, mat=bone, bevel=.033):
    bpy.ops.mesh.primitive_cube_add(size=1, location=(x, y, z+h/2))
    o = bpy.context.object
    o.scale = (w, d, h)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    finish(o, mat, bevel)
    return o


def arch(x, y, z, span, thickness, rise, depth, mat):
    # A continuous arch with vertical jambs and a semicircular crown.
    ring = []
    for i in range(-1, 66):
        a = min(64, max(0, i))*pi/64
        for dy, r in [(0, span), (0, span+thickness), (depth, span+thickness), (depth, span)]:
            ring.append((x+r*cos(a), y+dy, z+(rise+r*sin(a) if 0 <= i <= 64 else 0)))
    faces = [(0, 3, 2, 1)]
    for i in range(66):
        for j in range(4):
            a, b = 4*i+j, 4*i+(j+1)%4
            faces.append((a, b, b+4, a+4))
    faces.append((264, 265, 266, 267))
    mesh = bpy.data.meshes.new("Arc")
    mesh.from_pydata(ring, [], faces)
    o = bpy.data.objects.new("Arc", mesh)
    bpy.context.collection.objects.link(o)
    finish(o, mat, .04)


# Terraced foundations and two independent flights of stairs.
slab(0, .15, -.48, 9.8, 8.2, .48, basalt)
slab(0, .15, -.08, 9.86, 8.25, .07, scarlet, .009)
for i in range(5):
    for j in range(4):
        slab((i-2)*1.96, .15+(j-1.5)*2.05, 0, 1.94, 2.03, .23, graphite if j < 2 else basalt, .012)
slab(-.4, 1.92, .23, 6.4, 4.6, 2.09, bone)
slab(-.4, 1.92, 2.32, 6.42, 4.62, .09, chalk, .015)
for step in range(11):
    slab(.15, -3.69+step*.316, .23, 2.62, .327, (step+1)*.198, chalk, .012)
slab(-2.64, -1.32, .23, 2.55, 1.9, .89)
slab(-2.64, -.67, 1.12, 2.55, .6, 1.26, chalk)
slab(2.22, -1.3, .23, 1.52, 1.86, .94, scarlet)
slab(2.22, -.7, 1.17, 1.52, .66, 1.22, scarlet)
arch(.15, .12, 2.41, 1.53, .79, 2.05, 1.42, scarlet)
arch(.15, 2.2, 2.41, 1.53, .41, 2.05, .77, chalk)
slab(-3.62, 2.17, .23, 1.55, 2.2, 5.08, bone)
slab(-3.65, 3.22, 5.31, 1.5, .09, .53, scarlet)
for i in range(3):
    slab(-4.18+i*.4, 1.048, 3.11, .09, .04, 1.84, basalt, .008)
for i in range(8):
    slab(3.66, -1.88+i*.35, .23, 1.29, .36, (i+1)*.262, bone, .015)
slab(3.66, 1.99, .23, 1.3, 2.6, 2.1, chalk)
for i in range(3):
    slab(3.65, 1.1+i*.86, 2.33, 1.28, .48, 1.43+i*.75, chalk)
for x, y, h, mat in [(-4.05, -2.93, .62, scarlet), (-3.2, -3.09, .46, bone),
                     (3.82, -3.27, .43, chalk), (2.98, -3.27, .82, graphite)]:
    slab(x, y, .23, .56, .56, h, mat)
for i in range(7):
    slab(-2.12, -3.9+i*.22, .22, .45, .11, .03, steel, .003)

scene.world = bpy.data.worlds.new('Studio')
scene.world.color = (.42, .38, .36)
for location, power, size, color in [((-6,-9,14), 2700, 4.2, (1,.90,.82)),
                                     ((5,4,11), 1900, 5, (1,.94,.87)),
                                     ((7,-4,5), 310, 6, (.71,.79,1))]:
    bpy.ops.object.light_add(type='AREA', location=location)
    lamp = bpy.context.object
    lamp.rotation_euler = (Vector((0,0,2)) - lamp.location).to_track_quat('-Z','Y').to_euler()
    lamp.data.energy, lamp.data.size, lamp.data.color = power, size, color
bpy.ops.object.camera_add(location=(13,-19,14))
cam = bpy.context.object
cam.rotation_euler = (Vector((0,0,2.05))-cam.location).to_track_quat('-Z','Y').to_euler()
cam.data.type, cam.data.ortho_scale = 'ORTHO', 14
scene.camera = cam
scene.render.filepath = str(Path(sys.argv[sys.argv.index('--')+1]).resolve())
bpy.ops.render.render(write_still=True)
