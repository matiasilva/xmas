"""Render the finished keychain: board, parts, coin cell, key ring and a clear
film wrapped round it. Run it through tools/render.sh, which makes the board
file:

    blender -b --python tools/render.py -- board.glb renders [--samples 160] [--width 1600] [--only front,lit,back,edge]

The board (copper, white solder mask, the parts KiCad has models for) comes
from KiCad as a GLB. Added here: the LEDs, the MCU and the cell, as plain
blocks; the key ring; the film.

The film is a guess at a thick clear sleeve shrunk onto the board: pulled
tight over the LEDs on the front and the parts on the back like a tent, the two
sides meeting in a 3 mm seam all round, drawn as one solid clear skin. Its shape is worked out here and has
nothing to do with how a real film would settle. The lit view shows which
LED is which colour, not how bright they are.
"""
import json
import math
import os
import sys

import bpy
import numpy as np
from mathutils import Quaternion, Vector
from mathutils.bvhtree import BVHTree

ARGS = sys.argv[sys.argv.index('--') + 1:]
GLB, OUT = ARGS[0], ARGS[1]


def option(name, default, kind=str):
    return kind(ARGS[ARGS.index(name) + 1]) if name in ARGS else default


SAMPLES = option('--samples', 160, int)
WIDTH = option('--width', 1600, int)
ONLY = option('--only', 'front,lit,back,edge').split(',')

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
with open(os.path.join(PROJ, 'art', 'holes.json')) as f:
    H = json.load(f)
W, HT = H['size']
CENTRE = (100.0, -100.0)                  # board centre in KiCad's GLB, mm
FLANGE, FILM, GRID = 3.0, 0.3, 0.3        # the film's seam, its thickness, mesh step
COLOURS = {'yellow': (1.0, 0.62, 0.0), 'green': (0.35, 1.0, 0.0), 'red': (1.0, 0.02, 0.0)}


def xy(at):
    """holes.json measures from the top left corner, y down; here y is up."""
    return at[0] - W / 2, HT / 2 - at[1]


bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=GLB)
scene = bpy.context.scene
root = bpy.data.objects.new('board', None)
scene.collection.objects.link(root)
for o in list(scene.objects):
    if o.parent is None and o is not root:
        o.parent = root
root.scale = (1000, 1000, 1000)
root.location = (-CENTRE[0], -CENTRE[1], 0)
bpy.context.view_layer.update()
meshes = [o for o in scene.objects if o.type == 'MESH']
for o in list(meshes):                    # the pin header KiCad stands in for J1's bare pads
    zs = [(o.matrix_world @ Vector(c)).z for c in o.bound_box]
    if max(zs) - min(zs) > 6:
        meshes.remove(o)
        bpy.data.objects.remove(o)
top = max((o.matrix_world @ Vector(c)).z for o in meshes for c in o.bound_box)
bottom = top - H['thickness'] - 0.1       # the back of the board, copper and mask included


# ---- materials -------------------------------------------------------------
def material(name, colour, rough=0.5, metal=0.0, emit=None, strength=0.0, alpha=1.0, transmit=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes['Principled BSDF']
    b.inputs['Base Color'].default_value = (*colour, 1)
    b.inputs['Roughness'].default_value = rough
    b.inputs['Metallic'].default_value = metal
    b.inputs['Alpha'].default_value = alpha
    b.inputs['Transmission Weight'].default_value = transmit
    if emit:
        b.inputs['Emission Color'].default_value = (*emit, 1)
        b.inputs['Emission Strength'].default_value = strength
    return m


def box(name, size, at, turn, mat):
    bpy.ops.mesh.primitive_cube_add(size=1, location=at)
    o = bpy.context.object
    o.name = name
    o.scale = size
    o.rotation_euler.z = turn
    o.data.materials.append(mat)
    return o


steel = material('steel', (0.75, 0.75, 0.77), 0.28, 1.0)
gold = material('plating', (0.83, 0.68, 0.36), 0.3, 1.0)
black = material('package', (0.02, 0.02, 0.02), 0.5)
body = material('led body', (0.9, 0.9, 0.86), 0.6)

# ---- parts KiCad has no model for -------------------------------------------
lenses = []
for led in H['leds']:                     # 1206 on the front: end caps, a white base, a clear lens
    x, y = xy(led['at'])
    turn = -math.radians(led['angle'])
    along = Vector((math.cos(turn), math.sin(turn), 0))
    box(led['ref'] + ' base', (3.2, 1.6, 0.3), (x, y, top + 0.17), turn, body)
    for end in (-1, 1):
        at = Vector((x, y, top + 0.2)) + along * end * 1.4
        box(led['ref'] + ' cap', (0.45, 1.64, 0.4), at, turn, steel)
    lens = box(led['ref'] + ' lens', (2.2, 1.5, 0.5), (x, y, top + 0.55), turn,
               material(led['ref'], (0.92, 0.92, 0.88), 0.25, emit=COLOURS[led['colour']]))
    lenses.append(lens)
sx, sy = xy(H['sphere'])
box('U1', (3, 3, 0.55), (sx, sy, bottom - 0.275), 0, black)
cx, cy = xy(H['cell'])
bpy.ops.mesh.primitive_cylinder_add(radius=H['cell'][2], depth=3.2, vertices=96, location=(cx, cy, bottom - 1.65))
bpy.context.object.data.materials.append(steel)
bpy.ops.object.shade_smooth()

# ---- key ring: a split ring through the plated hole --------------------------
kx, ky = xy(H['keyring'])
RING_R = 11.0
away = Vector((-1, 0, 0))                                 # out past the left-hand end
bpy.ops.mesh.primitive_torus_add(major_radius=RING_R, minor_radius=0.75, major_segments=128, minor_segments=24)
ring = bpy.context.object
ring.data.materials.append(steel)
bpy.ops.object.shade_smooth()
lean = math.radians(25)                                   # tipped back from upright
up = (Vector((0, 0, 1)) * math.cos(lean) + away * math.sin(lean)).normalized()
side = Vector((0, 1, 0))
out_dir = up.cross(side).normalized()
if out_dir.dot(away) < 0:
    out_dir = -out_dir
normal = out_dir.cross(up).normalized()
ring.rotation_euler = Vector((0, 0, 1)).rotation_difference(normal).to_euler()
ring.location = Vector((kx, ky, top - H['thickness'] / 2)) + out_dir * RING_R

# ---- the film ----------------------------------------------------------------
bpy.context.view_layer.update()
dg = bpy.context.evaluated_depsgraph_get()
verts, polys = [], []
for o in [m for m in scene.objects if m.type == 'MESH' and m is not ring]:
    me = o.evaluated_get(dg).to_mesh()
    base = len(verts)
    verts += [o.matrix_world @ v.co for v in me.vertices]
    polys += [[base + i for i in p.vertices] for p in me.polygons]
    o.to_mesh_clear()
tree = BVHTree.FromPolygons(verts, polys)

nx, ny = int((W + 2 * FLANGE) / GRID) + 1, int((HT + 2 * FLANGE) / GRID) + 1
xs = np.linspace(-W / 2 - FLANGE, W / 2 + FLANGE, nx)
ys = np.linspace(-HT / 2 - FLANGE, HT / 2 + FLANGE, ny)
gx, gy = np.meshgrid(xs, ys, indexing='ij')
c = H['corner']
qx, qy = np.abs(gx) - (W / 2 - c), np.abs(gy) - (HT / 2 - c)
outside = np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0) - c
mid = top - H['thickness'] / 2                            # the seam's height
fall = np.clip(1 - outside / 1.6, 0, 1)
fall = fall * fall * (3 - 2 * fall)                       # 1 over the board, 0 out at the seam

def drape(start, direction, surface):
    """How far the film stands off one face of the board: over every part,
    pulled tight between them."""
    depth = np.zeros((nx, ny))
    for i in range(nx):
        for j in range(ny):
            if outside[i, j] < 0.3:
                hit = tree.ray_cast(Vector((xs[i], ys[j], start)), Vector((0, 0, direction)))
                if hit[0] is not None:
                    depth[i, j] = max(0.0, (surface - hit[0].z) * direction)
    for _ in range(60):                                   # never inside a part, no dips between
        blur = depth.copy()
        for axis in (0, 1):
            blur = (np.roll(blur, 1, axis) + blur + np.roll(blur, -1, axis)) / 3
        depth = np.maximum(depth, blur)
    for _ in range(3):
        for axis in (0, 1):
            depth = (np.roll(depth, 1, axis) + depth + np.roll(depth, -1, axis)) / 3
    return depth


front_z = mid + (top + 0.06 - mid + drape(top + 30, -1, top)) * fall
back_z = mid - (mid - (bottom - 0.06) + drape(bottom - 30, 1, bottom)) * fall
hole = np.hypot(gx - kx, gy - ky) < H['keyring'][2] / 2 + 0.2
glass = bpy.data.materials.new('film')
glass.use_nodes = True
nt = glass.node_tree
g = nt.nodes['Principled BSDF']
g.inputs['Base Color'].default_value = (1, 1, 1, 1)
g.inputs['Roughness'].default_value = 0.06
g.inputs['IOR'].default_value = 1.49
g.inputs['Transmission Weight'].default_value = 1.0
# let light through to what is underneath instead of casting a glass shadow
mix = nt.nodes.new('ShaderNodeMixShader')
clear = nt.nodes.new('ShaderNodeBsdfTransparent')
path = nt.nodes.new('ShaderNodeLightPath')
nt.links.new(path.outputs['Is Shadow Ray'], mix.inputs['Fac'])
nt.links.new(g.outputs['BSDF'], mix.inputs[1])
nt.links.new(clear.outputs['BSDF'], mix.inputs[2])
nt.links.new(mix.outputs['Shader'], nt.nodes['Material Output'].inputs['Surface'])

# One closed skin round the whole thing: the front and back surfaces over the
# same grid, joined by a wall round the seam's edge and round the key ring's
# hole. Everything inside is treated as film, so there is no air gap to draw.
keep = ~hole & (outside < FLANGE)
quad_ok = keep[:-1, :-1] & keep[1:, :-1] & keep[1:, 1:] & keep[:-1, 1:]
index = np.arange(nx * ny).reshape(nx, ny)
n = nx * ny
points = ([(gx[i, j], gy[i, j], front_z[i, j] + FILM) for i in range(nx) for j in range(ny)]
          + [(gx[i, j], gy[i, j], back_z[i, j] - FILM) for i in range(nx) for j in range(ny)])
faces = []
for i in range(nx - 1):
    for j in range(ny - 1):
        if not quad_ok[i, j]:
            continue
        a, b, c2, d = index[i, j], index[i + 1, j], index[i + 1, j + 1], index[i, j + 1]
        faces.append((a, b, c2, d))
        faces.append((d + n, c2 + n, b + n, a + n))
        for (p, q), (di, dj) in (((a, b), (0, -1)), ((b, c2), (1, 0)), ((c2, d), (0, 1)), ((d, a), (-1, 0))):
            ii, jj = i + di, j + dj
            if not (0 <= ii < nx - 1 and 0 <= jj < ny - 1 and quad_ok[ii, jj]):
                faces.append((q, p, p + n, q + n))
me = bpy.data.meshes.new('film')
me.from_pydata(points, [], faces)
me.polygons.foreach_set('use_smooth', [True] * len(me.polygons))
film = bpy.data.objects.new('film', me)
scene.collection.objects.link(film)
film.data.materials.append(glass)
bpy.context.view_layer.objects.active = film
bpy.ops.object.select_all(action='DESELECT')
film.select_set(True)
bpy.ops.object.mode_set(mode='EDIT')
bpy.ops.mesh.select_all(action='SELECT')
bpy.ops.mesh.delete_loose()
bpy.ops.mesh.select_all(action='SELECT')
bpy.ops.mesh.normals_make_consistent(inside=False)
bpy.ops.object.mode_set(mode='OBJECT')

# ---- light and camera ---------------------------------------------------------
scene.render.engine = 'CYCLES'
scene.cycles.samples = SAMPLES
scene.cycles.use_denoising = True
scene.cycles.max_bounces = 16
scene.cycles.transmission_bounces = 16
scene.cycles.transparent_max_bounces = 24
scene.render.resolution_x = WIDTH
scene.render.resolution_y = int(WIDTH * 0.7)
scene.view_settings.view_transform = 'Standard'
world = bpy.data.worlds.new('world')
world.use_nodes = True
scene.world = world
background = world.node_tree.nodes['Background']

target = bpy.data.objects.new('target', None)
scene.collection.objects.link(target)
cam_data = bpy.data.cameras.new('camera')
cam_data.lens = 85
cam = bpy.data.objects.new('camera', cam_data)
scene.collection.objects.link(cam)
scene.camera = cam
lamps = []
for i in range(3):
    data = bpy.data.lights.new('lamp%d' % i, 'AREA')
    lamp = bpy.data.objects.new('lamp%d' % i, data)
    scene.collection.objects.link(lamp)
    aim = lamp.constraints.new('TRACK_TO')
    aim.target = target
    lamps.append(lamp)


def shot(name, eye, look, lit, room, lights, lens=110, roll=0.0):
    """eye and look in mm; lights: (position, size, watts) for up to three lamps."""
    cam.location, target.location, cam_data.lens = eye, look, lens
    aim = (Vector(look) - Vector(eye)).to_track_quat('-Z', 'Y')
    cam.rotation_mode = 'QUATERNION'
    cam.rotation_quaternion = aim @ Quaternion((0, 0, 1), math.radians(roll))
    background.inputs['Color'].default_value = (room, room, room * 1.03, 1)
    for lamp, spec in zip(lamps, list(lights) + [None] * 3):
        lamp.hide_render = spec is None
        if spec:
            lamp.location, lamp.data.size, lamp.data.energy = spec[0], spec[1], spec[2] * 1e4
    for lens_obj in lenses:
        lens_obj.data.materials[0].node_tree.nodes['Principled BSDF'].inputs['Emission Strength'].default_value = lit
    scene.render.filepath = os.path.join(os.path.abspath(OUT), 'keychain-%s.png' % name)
    bpy.ops.render.render(write_still=True)
    print('wrote', scene.render.filepath)


STUDIO = [((90, -180, 240), 200, 9), ((-220, 60, 130), 160, 4), ((60, 210, 90), 120, 3)]
SHOTS = {
    'front': lambda: shot('front', (70, -190, 215), (-8, 2, 0), 0.0, 0.3, STUDIO),
    'lit': lambda: shot('lit', (-8, -70, 300), (-8, 0, 0), 40.0, 0.01, [((90, -180, 240), 200, 0.35)], lens=120),
    'back': lambda: shot('back', (-80, -190, -210), (-8, 0, -1), 0.0, 0.3,
                         [((-90, -180, -240), 200, 9), ((220, 60, -130), 160, 4), ((-60, 210, -90), 120, 3)], lens=95, roll=180),
    'edge': lambda: shot('edge', (150, -250, 45), (-4, 2, -1), 0.0, 0.3, STUDIO, lens=130),
}
for name in ONLY:
    SHOTS[name]()
