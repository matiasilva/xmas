"""Ray-trace how the lit reverse-mount LEDs look from the front of the board.

The board comes from KiCad as a GLB; this script swaps the board body for a
scattering volume, puts a blue emitter at the bottom of each LED slot and
renders with Cycles.

    KICAD=~/.local/share/appimages/KiCad.AppImage
    $KICAD kicad-cli pcb export glb -f --subst-models --include-tracks \
        --include-pads --include-zones --include-silkscreen \
        --include-soldermask --cut-vias-in-body -o /tmp/board.glb snowflake.kicad_pcb
    blender -b --python tools/render_glow.py -- /tmp/board.glb renders/glow.png

An output path ending in .exr is saved in linear light instead.

Options after the two paths:
    --fr4 low|nominal|high   how strongly the laminate scatters and absorbs
    --view front|close|angle
    --at -30,0,0             close view: arm angle, mm along and across from its LED
    --ambient 0.0            room light; 0 is a dark room
    --lit all|none|0,3       which LEDs are on, numbered in ARMS order
    --glare 0.0              bloom round the LEDs, as an eye or camera adds; try 0.5
    --power 300 --exposure 0 LED strength and camera exposure, both arbitrary
    --samples 256 --width 1000

The FR4 numbers are estimates. No measured scattering or absorption
coefficients for FR4 in visible light have been published that I could find;
the three presets bracket what hobbyist reports describe (light fading within
about 15 mm sideways in a 1.6 mm board, a yellowish tint). Treat the renders
as a guide to the look, not to the brightness.
"""
import math
import sys

import bpy
from mathutils import Vector

# Laminate optics per mm: reduced scattering, and absorption for R, G, B.
# Epoxy is yellowish, so blue is absorbed most.
FR4 = {
    'low':     (0.8, (0.02, 0.03, 0.06)),
    'nominal': (1.5, (0.04, 0.05, 0.12)),
    'high':    (3.0, (0.08, 0.10, 0.25)),
}
BLUE = (0.02, 0.18, 1.0)        # about 470 nm
LED_AT = 30.1                   # mm from the board centre, as in make_board.py
ARMS = (-90, -30, 30, 90, 150, 210)
CENTRE = (100.0, -100.0)        # board centre in the GLB, mm
CHIP = 0.35                     # emitting die, mm square
LENS = (1.86, 1.6, 0.8)         # along the arm, across it, into the slot
BODY = (3.2, 1.6, 0.3)          # the LED's own little PCB, on the back


def option(name, default, kind=str):
    return kind(ARGS[ARGS.index(name) + 1]) if name in ARGS else default


ARGS = sys.argv[sys.argv.index('--') + 1:]
GLB, OUT = ARGS[0], ARGS[1]
PRESET = option('--fr4', 'nominal')
VIEW = option('--view', 'front')
AMBIENT = option('--ambient', 0.0, float)
SAMPLES = option('--samples', 256, int)
WIDTH = option('--width', 1000, int)
POWER = option('--power', 300.0, float)
EXPOSURE = option('--exposure', 0.0, float)
GLARE = option('--glare', 0.0, float)
LIT = option('--lit', 'all')            # all, none, or arm numbers 0-5 in ARMS order, e.g. 0,3
LIT = range(6) if LIT == 'all' else [] if LIT == 'none' else [int(v) for v in LIT.split(',')]
AT = [float(v) for v in option('--at', '-30,0,0').split(',')]   # arm angle, mm along, mm across

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=GLB)
scene = bpy.context.scene

# Work in millimetres: scale the whole import by 1000.
root = bpy.data.objects.new('board', None)
scene.collection.objects.link(root)
for o in list(scene.objects):
    if o.parent is None and o is not root:
        o.parent = root
root.scale = (1000, 1000, 1000)
bpy.context.view_layer.update()


def bounds(o):
    pts = [o.matrix_world @ Vector(c) for c in o.bound_box]
    return (Vector([min(p[i] for p in pts) for i in range(3)]),
            Vector([max(p[i] for p in pts) for i in range(3)]))


def led_xy(deg, along=0.0, across=0.0):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    x = (LED_AT + along) * c - across * s
    y = (LED_AT + along) * s + across * c
    return CENTRE[0] + x, CENTRE[1] - y


def material(name):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    m.node_tree.nodes.clear()
    return m, m.node_tree.nodes, m.node_tree.links


def diffuse(name, colour, roughness=0.6, metallic=0.0):
    m, nodes, links = material(name)
    out = nodes.new('ShaderNodeOutputMaterial')
    bsdf = nodes.new('ShaderNodeBsdfPrincipled')
    bsdf.inputs['Base Color'].default_value = (*colour, 1)
    bsdf.inputs['Roughness'].default_value = roughness
    bsdf.inputs['Metallic'].default_value = metallic
    links.new(bsdf.outputs[0], out.inputs['Surface'])
    return m


def fr4_material():
    """A scattering, absorbing volume. The surface is left clear so that light
    sampling reaches inside; that ignores the reflection at the surface."""
    scatter, absorb = FR4[PRESET]
    m, nodes, links = material('FR4')
    out = nodes.new('ShaderNodeOutputMaterial')
    surface = nodes.new('ShaderNodeBsdfTransparent')
    links.new(surface.outputs[0], out.inputs['Surface'])
    vs = nodes.new('ShaderNodeVolumeScatter')
    vs.inputs['Density'].default_value = scatter
    vs.inputs['Anisotropy'].default_value = 0.0
    va = nodes.new('ShaderNodeVolumeAbsorption')
    top = max(absorb)
    va.inputs['Density'].default_value = top
    va.inputs['Color'].default_value = (*[1 - a / top for a in absorb], 1)
    add = nodes.new('ShaderNodeAddShader')
    links.new(vs.outputs[0], add.inputs[0])
    links.new(va.outputs[0], add.inputs[1])
    links.new(add.outputs[0], out.inputs['Volume'])
    return m


def emitter():
    m, nodes, links = material('LED die')
    out = nodes.new('ShaderNodeOutputMaterial')
    e = nodes.new('ShaderNodeEmission')
    e.inputs['Color'].default_value = (*BLUE, 1)
    e.inputs['Strength'].default_value = POWER
    links.new(e.outputs[0], out.inputs['Surface'])
    return m


def box(name, centre, size, angle, mat):
    bpy.ops.mesh.primitive_cube_add(size=1, location=centre, rotation=(0, 0, angle))
    o = bpy.context.object
    o.name = name
    o.scale = size
    o.data.materials.append(mat)
    return o


# Sort the imported meshes by what they are.
leds = [led_xy(a) for a in ARMS]
body = None
for o in [o for o in scene.objects if o.type == 'MESH']:
    lo, hi = bounds(o)
    size, mid = hi - lo, (lo + hi) / 2
    if any(math.hypot(mid.x - x, mid.y - y) < 1.5 for x, y in leds) and size.x < 3:
        bpy.data.objects.remove(o)                    # stand-in LED model
    elif size.z > 6:
        bpy.data.objects.remove(o)                    # pin header model left on the pogo pads
    elif size.z < 0.005 and size.x > 70:
        o.data.materials.clear()
        o.data.materials.append(diffuse('mask', (0.85, 0.85, 0.83), 0.5))
    elif size.z < 0.005:
        o.data.materials.clear()
        o.data.materials.append(diffuse('silk', (0.03, 0.12, 0.6), 0.6))
    elif size.x > 70 and lo.z > -0.005 and hi.z < 1.54:
        body = o
assert body is not None, 'board body not found'
body.data.materials.clear()
body.data.materials.append(fr4_material())
front_z = bounds(body)[1].z

# The LEDs: body on the back, lens in the slot, die at the bottom of the lens.
white = diffuse('LED body', (0.8, 0.8, 0.78))
die = emitter()
m, nodes, links = material('lens')
out = nodes.new('ShaderNodeOutputMaterial')
clear = nodes.new('ShaderNodeBsdfTransparent')
clear.inputs['Color'].default_value = (0.95, 0.97, 1.0, 1)
links.new(clear.outputs[0], out.inputs['Surface'])
lens = m
for number, deg in enumerate(ARMS):
    x, y = led_xy(deg)
    turn = -math.radians(deg)
    box('LED body', (x, y, -0.05 - BODY[2] / 2), BODY, turn, white)
    box('LED lens', (x, y, -0.05 + LENS[2] / 2), LENS, turn, lens)
    if number in LIT:
        bpy.ops.mesh.primitive_plane_add(size=CHIP, location=(x, y, 0.06))
        bpy.context.object.data.materials.append(die)

# Room light: even light from all round plus a soft lamp, on a black backdrop.
world = bpy.data.worlds.new('room')
world.use_nodes = True
nodes, links = world.node_tree.nodes, world.node_tree.links
path = nodes.new('ShaderNodeLightPath')
mix = nodes.new('ShaderNodeMixShader')
black = nodes.new('ShaderNodeBackground')
black.inputs['Color'].default_value = (0, 0, 0, 1)
room = nodes['Background']
room.inputs['Color'].default_value = (1, 0.97, 0.92, 1)
room.inputs['Strength'].default_value = AMBIENT
links.new(path.outputs['Is Camera Ray'], mix.inputs[0])
links.new(room.outputs[0], mix.inputs[1])
links.new(black.outputs[0], mix.inputs[2])
links.new(mix.outputs[0], nodes['World Output'].inputs['Surface'])
scene.world = world
if AMBIENT > 0:
    lamp = bpy.data.objects.new('lamp', bpy.data.lights.new('lamp', 'AREA'))
    lamp.data.size = 150
    lamp.data.energy = AMBIENT * 4e5
    lamp.location = (CENTRE[0] - 120, CENTRE[1] + 80, 250)
    lamp.rotation_euler = (Vector((CENTRE[0], CENTRE[1], 0)) - lamp.location).to_track_quat('-Z', 'Y').to_euler()
    scene.collection.objects.link(lamp)

# Camera.
cam = bpy.data.objects.new('camera', bpy.data.cameras.new('camera'))
scene.collection.objects.link(cam)
scene.camera = cam
aspect = 1.1
if VIEW == 'front':
    cam.data.type = 'ORTHO'
    cam.data.ortho_scale = 100
    cam.location = (CENTRE[0], CENTRE[1], 200)
elif VIEW == 'close':
    x, y = led_xy(*AT)
    cam.data.type = 'ORTHO'
    cam.data.ortho_scale = 16
    cam.location = (x, y, 200)
    aspect = 1.0
else:
    cam.data.lens = 70
    cam.location = (CENTRE[0] + 60, CENTRE[1] - 160, 170)
    target = Vector((CENTRE[0], CENTRE[1] - 4, front_z))
    cam.rotation_euler = (target - cam.location).to_track_quat('-Z', 'Y').to_euler()
cam.data.clip_end = 1000

scene.render.engine = 'CYCLES'
scene.cycles.samples = SAMPLES
scene.cycles.use_denoising = True
scene.cycles.max_bounces = 64
scene.cycles.volume_bounces = 64
scene.cycles.transparent_max_bounces = 32
scene.cycles.diffuse_bounces = 8
scene.cycles.volume_step_rate = 1.0
scene.view_settings.exposure = EXPOSURE
scene.render.resolution_x = WIDTH
scene.render.resolution_y = int(WIDTH * aspect)
scene.render.film_transparent = False
scene.render.filepath = OUT
if OUT.endswith('.exr'):                 # linear light, for adding renders together
    scene.render.image_settings.file_format = 'OPEN_EXR'
    scene.render.image_settings.color_depth = '32'

# Bloom, as an eye or a camera lens adds round a bright point.
if GLARE:
    tree = bpy.data.node_groups.new('glare', 'CompositorNodeTree')
    tree.interface.new_socket('Image', in_out='OUTPUT', socket_type='NodeSocketColor')
    layers = tree.nodes.new('CompositorNodeRLayers')
    glare = tree.nodes.new('CompositorNodeGlare')
    glare.inputs['Type'].default_value = 'Bloom'
    glare.inputs['Threshold'].default_value = 1.0
    glare.inputs['Size'].default_value = 0.6
    glare.inputs['Strength'].default_value = GLARE
    done = tree.nodes.new('NodeGroupOutput')
    tree.links.new(layers.outputs['Image'], glare.inputs['Image'])
    tree.links.new(glare.outputs['Image'], done.inputs['Image'])
    scene.compositing_node_group = tree
bpy.ops.render.render(write_still=True)
