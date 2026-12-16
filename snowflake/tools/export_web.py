"""Turn KiCad's GLB of the board into the model the simulator page loads.

    blender -b --python tools/export_web.py -- /tmp/board.glb sim/board.glb

It centres the board, works in millimetres, removes the stand-in LED and pin
header models, and adds for each LED a body and a lens in the slot. The page
finds the LEDs by their lenses and draws their glow itself: three to an arm
(prong, tip, prong), arm by arm clockwise from the top, lens0 to lens17.

After Blender's export the front of the board faces +Y and its top edge -Z.
"""
import math
import sys

import bpy
from mathutils import Vector

ARGS = sys.argv[sys.argv.index('--') + 1:]
GLB, OUT = ARGS[0], ARGS[1]

PRONG_AT, PRONG_LED, TIP_LED = 26.0, 13.7, 41.7     # mm, as in make_board.py
ARMS = (-90, -30, 30, 90, 150, 210)
CENTRE = (100.0, -100.0)        # board centre in KiCad's GLB, mm
LENS = (1.86, 1.6, 0.8)         # along the arm, across it, into the slot
BODY = (3.2, 1.6, 0.3)

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=GLB)
scene = bpy.context.scene

# Millimetres, with the board centre at the origin.
root = bpy.data.objects.new('board', None)
scene.collection.objects.link(root)
for o in list(scene.objects):
    if o.parent is None and o is not root:
        o.parent = root
root.scale = (1000, 1000, 1000)
root.location = (-CENTRE[0], -CENTRE[1], 0)
bpy.context.view_layer.update()


def bounds(o):
    pts = [o.matrix_world @ Vector(c) for c in o.bound_box]
    return (Vector([min(p[i] for p in pts) for i in range(3)]),
            Vector([max(p[i] for p in pts) for i in range(3)]))


def on_arm(deg, a, l=0.0):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return a * c - l * s, -(a * s + l * c)


# Every LED: (x, y, the screen angle it points along).
H = math.sqrt(0.5)
LEDS = []
for deg in ARMS:
    for side in (-1, 0, 1):
        if side:
            LEDS.append(on_arm(deg, PRONG_AT + PRONG_LED * H, side * PRONG_LED * H) + (deg + 45 * side,))
        else:
            LEDS.append(on_arm(deg, TIP_LED) + (deg,))


def plain(name, colour, roughness=0.6):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    bsdf = m.node_tree.nodes['Principled BSDF']
    bsdf.inputs['Base Color'].default_value = (*colour, 1)
    bsdf.inputs['Roughness'].default_value = roughness
    return m


def retint(o, material):
    o.data.materials.clear()
    o.data.materials.append(material)


mask = plain('mask', (0.9, 0.9, 0.88), 0.45)
silk = plain('silk', (0.03, 0.12, 0.6), 0.6)
fr4 = plain('fr4', (0.55, 0.5, 0.25), 0.5)
for o in [o for o in scene.objects if o.type == 'MESH']:
    lo, hi = bounds(o)
    size, mid = hi - lo, (lo + hi) / 2
    if any(math.hypot(mid.x - x, mid.y - y) < 1.5 for x, y, _ in LEDS) and max(size.x, size.y) < 4.2:
        bpy.data.objects.remove(o)                    # stand-in LED model
    elif size.z > 6:
        bpy.data.objects.remove(o)                    # pin header model left on the pogo pads
    elif size.z < 0.005 and size.x > 70:
        retint(o, mask)
        o.name = 'mask'
    elif size.z < 0.005:
        retint(o, silk)
        o.name = 'silk'
    elif size.x > 70 and lo.z > -0.005 and hi.z < 1.54:
        retint(o, fr4)
        o.name = 'fr4'

white = plain('led body', (0.8, 0.8, 0.78))
lens = plain('led lens', (0.85, 0.9, 1.0), 0.2)
for number, (x, y, deg) in enumerate(LEDS):
    turn = -math.radians(deg)
    for name, size, z, material in (('body', BODY, -0.05 - BODY[2] / 2, white),
                                    ('lens', LENS, -0.05 + LENS[2] / 2, lens)):
        bpy.ops.mesh.primitive_cube_add(size=1, location=(x, y, z), rotation=(0, 0, turn))
        o = bpy.context.object
        o.name = '%s%d' % (name, number)
        o.scale = size
        o.data.materials.append(material)

bpy.ops.export_scene.gltf(filepath=OUT, export_format='GLB', export_apply=True)
print('wrote', OUT)
