"""Generate snowflake.kicad_pcb.

    ~/.local/share/appimages/KiCad.AppImage python3.11 tools/make_board.py

The board is drawn from the numbers in this file: outline, placement, every
track and both ground pours. Nets, values and part fields come from
snowflake.kicad_sch (through a netlist export), so the board always matches
the schematic. Board setup (layers, rules, stack-up) and the footprint
instances are taken from hardware-v2/tree.kicad_pcb, which is only read.

Running this again overwrites snowflake.kicad_pcb, including any edits made
in KiCad since. Check the result with tools/check.sh.

Layout, seen from the front, centre of the board at (CX, CY):

  - six arms at 60 degree steps, one straight up, each with a prong either
    side. Each arm carries three reverse-mount LEDs, one in each prong and
    one in its tip, on one MCU pin through a resistor each;
  - the coin cell clip sits on the back in the middle, tabs left and right;
  - the MCU sits below the cell and the pogo pads J1 in the bottom arm;
  - the microphone and its amplifier sit on the back in the lower-left lobe
    (seen from the front), the microphone over a sound hole through the
    board; the power switch sits in the lower-right lobe, lever outwards.
    The two upper lobes stay empty: the cell slides in over them;
  - nothing is fitted on the front;
  - the two tooling holes are on the top and bottom arms, just inside the tip
    LEDs. The top one doubles as the hole for the hanging thread.

Routing: each arm has one track from its MCU pin, which splits where the
prongs branch off to three resistors, one per LED anode; the cathodes go to
the ground pours. The tracks leave the MCU left and right and run
round the cell as concentric arcs, the one for the nearest arm outermost, so
none of them cross. VCC is a ring just outside the cell that joins both clip
tabs. The front layer carries only what has to cross that ring or the LED
tracks: the amplifier output to the MCU, the cell's negative contact to the
switch (the switch is in the negative lead, so the VCC ring stays whole), and
the three programming signals that leave the MCU on its cell side (NRST,
SWDIO, and VCC for J1) as short jumpers under the MCU.
"""
import math
import os
import subprocess
import sys
import tempfile

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(PROJ, 'checks'))
from kicad_pcb import parse  # noqa: E402

TEMPLATE = os.path.join(os.path.dirname(PROJ), 'hardware-v2', 'tree.kicad_pcb')
SCH = os.path.join(PROJ, 'snowflake.kicad_sch')
OUT = os.path.join(PROJ, 'snowflake.kicad_pcb')
PRETTY = os.path.join(PROJ, 'tree.pretty')
LED_FP = 'LED_1206_ReverseMount_XL-3216_Slot2.1x3.2mm_Ring5mm'
HOLE_FP = 'ToolingHole_JLCPCB_1.152mm'

MM = pcbnew.FromMM
F, B = pcbnew.F_Cu, pcbnew.B_Cu
CX, CY = 100.0, 100.0

# ---- outline, in mm along (a) and across (l) an arm ------------------------
W = 3.3          # half width of an arm and of a prong
TIP = 41.7       # centre of the round arm tip: the board is 2 * (TIP + W) tall
PRONG_AT = 26.0  # where a prong's centre line leaves the arm axis, at 45 deg
PRONG_LEN = 13.7
BODY = 16.6      # where the arm's straight edge meets the centre body
LOBE = 21.5      # tip of the lobe between two arms
R_LOBE, R_INSIDE, R_CROTCH = 2.0, 1.0, 0.8

# ---- parts along an arm ----------------------------------------------------
R_AT = 26.1      # the tip LED's resistor, on the arm's axis; its pads are 0.825 either side
R_BEFORE = 4.7   # a prong's resistor is this far before its LED: clear of the bare end
# Each LED sits at the centre of its prong's or arm tip's rounded end, and the
# whole of that end, a disc as wide as the prong, is bare laminate on the
# front: no solder mask and no copper, so it glows out to the board's edge.
RING = W
PRONG_LED = PRONG_LEN
TIP_LED = TIP
HOLE_AT = 36.5   # tooling holes, on the axes of the top and bottom arms
HOLE_ARMS = (6, 3)

# ---- arms and which LED net each one carries -------------------------------
# Screen angles: 0 is right, 90 is down. The order round the board follows
# the order of the LED pins round the MCU, which is what lets every LED track
# reach its arm without crossing another. LED4/LED5 share a timer channel and
# are a mirrored pair; LED1/LED2 are the other mirrored pair. Arm n's LEDs
# are D(3n-2) and D(3n) in the prongs and D(3n-1) in the tip, with resistors
# R(3n+6) to R(3n+8) in the same order.
ARMS = {6: -90, 4: -30, 2: 30, 3: 90, 1: 150, 5: 210}

U1_AT = (0.0, 13.2)
J1_ROWS = (18.4, 20.94, 23.48)       # pads 2/1, 4/3, -/5 (left/right)
J1_X = 1.27

TRACK, VCC_W, GND_W = 0.2, 0.4, 0.3
VIA, DRILL = 0.6, 0.3
R_VCC = 11.5                         # the VCC ring
R_KEEP = 11.0                        # no pour under the cell
FILLET = 1.2                         # where an arc turns out along an arm


def V(x, y):
    return pcbnew.VECTOR2I(MM(CX + x), MM(CY + y))


def polar(r, deg):
    return r * math.cos(math.radians(deg)), r * math.sin(math.radians(deg))


def on_arm(deg, a, l=0.0):
    """Point a mm along and l mm across the arm that points at `deg`."""
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return a * c - l * s, a * s + l * c


# --------------------------------------------------------------------------
# Netlist
# --------------------------------------------------------------------------

def kids(node, name):
    return [c for c in node if isinstance(c, list) and c and c[0] == name]


def read_netlist():
    kicad = os.environ.get('KICAD', os.path.expanduser('~/.local/share/appimages/KiCad.AppImage'))
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'snowflake.net')
        subprocess.run([kicad, 'kicad-cli', 'sch', 'export', 'netlist', '--format', 'kicadsexpr',
                        '-o', path, SCH], check=True, capture_output=True)
        with open(path, encoding='utf-8') as f:
            tree = parse(f.read())
    comps = {}
    for comp in kids(kids(tree, 'components')[0], 'comp'):
        fields = {kids(f, 'name')[0][1]: (f[2] if len(f) > 2 else '')
                  for f in kids(kids(comp, 'fields')[0], 'field')}
        comps[kids(comp, 'ref')[0][1]] = {
            'value': kids(comp, 'value')[0][1],
            'footprint': kids(comp, 'footprint')[0][1],
            'fields': fields,
            'path': '/' + kids(comp, 'tstamps')[0][1],
        }
    pins = {}
    for net in kids(kids(tree, 'nets')[0], 'net'):
        name = kids(net, 'name')[0][1]
        for node in kids(net, 'node'):
            pins[(kids(node, 'ref')[0][1], kids(node, 'pin')[0][1])] = name
    return comps, pins


# --------------------------------------------------------------------------
# Board: clear the template, bring parts and nets in line with the schematic
# --------------------------------------------------------------------------

comps, pin_net = read_netlist()
board = pcbnew.LoadBoard(TEMPLATE)
# KiCad's Python bindings stop working once the wrapper of a removed item is
# garbage collected, so every removed item is kept alive here until exit.
removed = []


def remove(item):
    board.Remove(item)
    removed.append(item)


for group in list(board.Groups()):
    remove(group)
for item in list(board.GetTracks()) + list(board.Zones()) + list(board.GetDrawings()):
    remove(item)

fps = {fp.GetReference(): fp for fp in board.GetFootprints()}
for ref in [r for r in fps if r.startswith('TH')]:
    remove(fps.pop(ref))


def net(name):
    found = board.FindNet(name)
    if found is None:
        found = pcbnew.NETINFO_ITEM(board, name)
        board.Add(found)
    return found


for ref in sorted(r for r in fps if r in comps and comps[r]['footprint'].endswith(LED_FP)):
    # the template's LEDs: a different footprint
    old = fps[ref]
    new = pcbnew.FootprintLoad(PRETTY, LED_FP)
    new.SetFPID(pcbnew.LIB_ID('tree', LED_FP))
    new.SetParent(board)
    new.SetReference(ref)
    new.SetPath(old.GetPath())
    new.SetAttributes(old.GetAttributes())
    new.Flip(new.GetPosition(), pcbnew.FLIP_DIRECTION_TOP_BOTTOM)
    remove(old)
    board.Add(new)
    fps[ref] = new

for ref in sorted(set(fps) - set(comps)):      # template parts this board does not have
    remove(fps.pop(ref))
for ref in sorted(set(comps) - set(fps)):      # parts the template does not have: all on the back
    name = comps[ref]['footprint'].split(':')[1]
    new = pcbnew.FootprintLoad(PRETTY, name)
    new.SetFPID(pcbnew.LIB_ID('tree', name))
    new.SetParent(board)
    new.SetReference(ref)
    new.SetPath(pcbnew.KIID_PATH(comps[ref]['path']))
    new.Flip(new.GetPosition(), pcbnew.FLIP_DIRECTION_TOP_BOTTOM)
    board.Add(new)
    fps[ref] = new

assert set(fps) == set(comps), 'board and schematic disagree: %s' % sorted(set(fps) ^ set(comps))
SILK = (pcbnew.F_SilkS, pcbnew.B_SilkS)
for ref, fp in fps.items():
    comp = comps[ref]
    assert fp.GetFPID().GetUniStringLibItemName() == comp['footprint'].split(':')[1], ref
    fp.SetValue(comp['value'])
    fp.SetSheetname('/')
    fp.SetSheetfile('snowflake.kicad_sch')
    for name, text in comp['fields'].items():
        if name in ('Footprint',):
            continue
        fp.SetField(name, text)
        fp.GetField(name).SetVisible(False)
    fab = pcbnew.B_Fab if fp.IsFlipped() else pcbnew.F_Fab
    for field in fp.GetFields():
        if field.GetLayer() in SILK:
            field.SetLayer(fab)
    for pad in fp.Pads():
        if pad.GetNumber():
            pad.SetNet(net(pin_net[(ref, pad.GetNumber())]))


def pad_xy(ref, number, pick=0):
    pads = sorted((p for p in fps[ref].Pads() if p.GetNumber() == number),
                  key=lambda p: p.GetPosition().x)
    p = pads[pick].GetPosition()
    return pcbnew.ToMM(p.x) - CX, pcbnew.ToMM(p.y) - CY


def pads_xy(ref, number):
    return [(pcbnew.ToMM(p.GetPosition().x) - CX, pcbnew.ToMM(p.GetPosition().y) - CY)
            for p in fps[ref].Pads() if p.GetNumber() == number]


def pad_on(ref, netname):
    """Number of the pad of a two-pin part that carries this net."""
    found = [p.GetNumber() for p in fps[ref].Pads() if p.GetNetname() == netname]
    assert len(found) == 1, (ref, netname, found)
    return found[0]


def pad_angle(fp, pad):
    p = fp.FindPadByNumber(pad).GetPosition() - fp.GetPosition()
    assert abs(p.x) + abs(p.y) > MM(0.05), '%s pad %s is at the origin' % (fp.GetReference(), pad)
    return math.degrees(math.atan2(p.y, p.x))


# Which way a positive footprint angle turns on screen, found on a scratch
# part. (Turning a real part to try an angle is not harmless: a rectangle
# that has once been at an odd angle is saved as a polygon.)
_probe = pcbnew.FootprintLoad(PRETTY, 'R_0603_1608Metric')
_probe.SetOrientationDegrees(0)
_a0 = pad_angle(_probe, '1')
_probe.SetOrientationDegrees(90)
TURN = 1 if abs((pad_angle(_probe, '1') - _a0 - 90 + 180) % 360 - 180) < 1 else -1


def place(ref, x, y, pad, toward):
    """Put ref at (x, y), turned so that `pad` lies in direction `toward`."""
    fp = fps[ref]
    fp.SetPosition(V(x, y))
    fp.SetOrientationDegrees(0)
    want = math.degrees(math.atan2(toward[1], toward[0]))
    fp.SetOrientationDegrees(round(TURN * (want - pad_angle(fp, pad)), 3) % 360)
    err = (pad_angle(fp, pad) - want + 180) % 360 - 180
    assert abs(err) < 0.01, (ref, err)


# --------------------------------------------------------------------------
# Outline
# --------------------------------------------------------------------------

def outline_vertices():
    """Corner points of the outline with the radius each one is rounded to."""
    s = math.sqrt(2)
    ta, tl = PRONG_AT + PRONG_LEN / s, PRONG_LEN / s       # centre of a prong tip
    half = [                                               # one side of an arm, going out
        (BODY, W, R_INSIDE),                               # body meets arm
        (PRONG_AT + W - W * s, W, R_INSIDE),               # arm meets prong
        (ta, tl + W * s, W), (ta + W * s, tl, W),          # prong tip
        (PRONG_AT + W + W * s, W, R_CROTCH),               # prong meets arm again
        (TIP + W, W, W),                                   # arm tip
    ]
    pts = []
    for k in range(6):
        deg = -90 + 60 * k
        for a, l, r in half:
            pts.append(on_arm(deg, a, -l) + (r,))
        for a, l, r in reversed(half):
            pts.append(on_arm(deg, a, l) + (r,))
        pts.append(polar(LOBE, deg + 30) + (R_LOBE,))
    return pts


def edge(shape_type, *points):
    s = pcbnew.PCB_SHAPE(board)
    s.SetShape(shape_type)
    if shape_type == pcbnew.SHAPE_T_ARC:
        s.SetArcGeometry(*[V(*p) for p in points])
    else:
        s.SetStart(V(*points[0]))
        s.SetEnd(V(*points[1]))
    s.SetLayer(pcbnew.Edge_Cuts)
    s.SetWidth(MM(0.1))
    board.Add(s)


def draw_outline():
    pts = outline_vertices()
    n = len(pts)
    corners = []
    for i, (x, y, r) in enumerate(pts):
        px, py, _ = pts[i - 1]
        nx, ny, _ = pts[(i + 1) % n]
        u1 = ((px - x) / math.hypot(px - x, py - y), (py - y) / math.hypot(px - x, py - y))
        u2 = ((nx - x) / math.hypot(nx - x, ny - y), (ny - y) / math.hypot(nx - x, ny - y))
        half = math.acos(max(-1, min(1, u1[0] * u2[0] + u1[1] * u2[1]))) / 2
        t = r / math.tan(half)
        bx, by = u1[0] + u2[0], u1[1] + u2[1]
        bl = math.hypot(bx, by)
        reach = r / math.sin(half) - r                     # corner to the middle of its arc
        corners.append(((x + u1[0] * t, y + u1[1] * t),
                        (x + bx / bl * reach, y + by / bl * reach),
                        (x + u2[0] * t, y + u2[1] * t)))
    for i, (start, mid, end) in enumerate(corners):
        before = corners[i - 1][2]
        if math.hypot(start[0] - before[0], start[1] - before[1]) > 1e-4:
            edge(pcbnew.SHAPE_T_SEGMENT, before, start)
        else:
            start = before
        edge(pcbnew.SHAPE_T_ARC, start, mid, end)


draw_outline()

# --------------------------------------------------------------------------
# Placement
# --------------------------------------------------------------------------

bt = fps['BT1']
bt.SetPosition(V(0, 0))
for angle in (0, 90, 180, 270):                # wide tab to the right
    bt.SetOrientationDegrees(angle)
    wide = max(bt.Pads(), key=lambda p: p.GetBoundingBox().GetHeight() * (p.GetNumber() == '1'))
    if pcbnew.ToMM(wide.GetPosition().x) - CX > 5:
        break
else:
    raise SystemExit('cannot orient BT1')

place('U1', U1_AT[0], U1_AT[1], '11', (0.8, 1.45))        # pins 11-15 face J1
j1 = fps['J1']
for angle in (0, 90, 180, 270):
    j1.SetOrientationDegrees(angle)
    j1.SetPosition(V(0, 0))
    p1, p2, p5 = pad_xy('J1', '1'), pad_xy('J1', '2'), pad_xy('J1', '5')
    if p5[1] - p1[1] > 5 and p2[0] - p1[0] < -2:          # 5 below 1, 2 left of 1
        j1.SetPosition(V(J1_X - p1[0], J1_ROWS[0] - p1[1]))
        break
else:
    raise SystemExit('cannot orient J1')

C1_DEG, C2_DEG = 36.0, 25.0                                # clear of the switch's lobe
for ref, deg in ('C1', C1_DEG), ('C2', C2_DEG):            # spokes from the VCC ring
    axis = polar(1, deg)
    place(ref, *polar(R_VCC + 0.775, deg), '1', (-axis[0], -axis[1]))
    fps[ref].FindPadByNumber('2').SetLocalZoneConnection(pcbnew.ZONE_CONNECTION_FULL)

for i, y in enumerate((-HOLE_AT, HOLE_AT), 1):
    th = pcbnew.FootprintLoad(PRETTY, HOLE_FP)
    th.SetFPID(pcbnew.LIB_ID('tree', HOLE_FP))
    th.SetParent(board)
    th.SetReference('TH%d' % i)
    th.SetPosition(V(0, y))
    board.Add(th)

# --------------------------------------------------------------------------
# Copper
# --------------------------------------------------------------------------

def line(netname, layer, pts, width=TRACK):
    for a, b in zip(pts, pts[1:]):
        t = pcbnew.PCB_TRACK(board)
        t.SetStart(V(*a))
        t.SetEnd(V(*b))
        t.SetWidth(MM(width))
        t.SetLayer(layer)
        t.SetNet(net(netname))
        board.Add(t)


def arc_through(netname, layer, start, mid, end, width=TRACK):
    t = pcbnew.PCB_ARC(board)
    t.SetStart(V(*start))
    t.SetMid(V(*mid))
    t.SetEnd(V(*end))
    t.SetWidth(MM(width))
    t.SetLayer(layer)
    t.SetNet(net(netname))
    board.Add(t)


def arc(netname, r, deg1, deg2, width=TRACK, layer=B):
    """Arc about the board centre. Split so no piece is near a half circle."""
    pieces = max(1, int(math.ceil(abs(deg2 - deg1) / 120.0)))
    for i in range(pieces):
        a = deg1 + (deg2 - deg1) * i / pieces
        b = deg1 + (deg2 - deg1) * (i + 1) / pieces
        arc_through(netname, layer, polar(r, a), polar(r, (a + b) / 2), polar(r, b), width)


def via(netname, x, y):
    v = pcbnew.PCB_VIA(board)
    v.SetPosition(V(x, y))
    v.SetWidth(F, MM(VIA))
    v.SetDrill(MM(DRILL))
    v.SetLayerPair(F, B)
    v.SetNet(net(netname))
    board.Add(v)


def arc_to_arm(netname, r, start_deg, arm_deg, to_a, layer=B):
    """Run round the centre at radius r from start_deg, then turn out along
    the arm at arm_deg and go straight to `to_a` mm along it. On the front
    layer the track comes back through a via where it reaches the arm."""
    side = 1 if start_deg > arm_deg else -1               # which side we arrive from
    delta = math.degrees(math.asin(FILLET / (r + FILLET)))
    leave = arm_deg + side * delta                         # where the track leaves the arc
    arc(netname, r, start_deg, leave, layer=layer)
    centre = polar(r + FILLET, leave)
    on_axis = math.sqrt((r + FILLET) ** 2 - FILLET ** 2)
    a1 = math.atan2(-centre[1] + polar(r, leave)[1], -centre[0] + polar(r, leave)[0])
    end = on_arm(arm_deg, on_axis)
    a2 = math.atan2(end[1] - centre[1], end[0] - centre[0])
    d = (a2 - a1 + math.pi) % (2 * math.pi) - math.pi
    mid = (centre[0] + FILLET * math.cos(a1 + d / 2), centre[1] + FILLET * math.sin(a1 + d / 2))
    arc_through(netname, layer, polar(r, leave), mid, end)
    if layer != B:
        via(netname, *end)
    line(netname, B, [end, on_arm(arm_deg, to_a)])


def angle_at(r, x=None, y=None):
    """Screen angle of the point on the circle of radius r with this x or y,
    in the lower half of the board (where the MCU is)."""
    if x is not None:
        return math.degrees(math.atan2(math.sqrt(r * r - x * x), x))
    return math.degrees(math.atan2(y, math.copysign(math.sqrt(r * r - y * y), 1)))


ux, uy = U1_AT
R_PAD1 = R_AT - 0.825
led_net = {n: '/LED%d' % n for n in ARMS}

# ---- right-hand side: VCC ring, then D6 (top), D4, D2 from the inside out ---
p6 = pad_xy('U1', '6')
x0 = p6[0] + 0.85
b_ = (x0 - p6[1])
tt = (-(b_) - math.sqrt(b_ * b_ - 2 * (x0 * x0 + p6[1] * p6[1] - R_VCC ** 2))) / 2
join = (x0 + tt, p6[1] - tt)
assert abs(math.hypot(*join) - R_VCC) < 1e-6
line('/VCC', B, [p6, (x0, p6[1])])
line('/VCC', B, [(x0, p6[1]), join], VCC_W)
VCC_END = 105.0                                            # ring ends above-left of the MCU
arc('/VCC', R_VCC, math.degrees(math.atan2(join[1], join[0])), 12, VCC_W)
arc('/VCC', R_VCC, -12, -172, VCC_W)
arc('/VCC', R_VCC, -188, -360 + VCC_END, VCC_W)

# All three cross the power switch's lobe (lower right). D6 goes inside the
# switch's pins, D4 and D2 under its body: those two are finished further
# down, with the switch.
R_D6, R_D4, R_D2 = 14.3, 15.1, 15.9
R_D6_IN = 12.1                                             # between the VCC ring and the switch's pins
SW_IN, SW_OUT = 80.0, 40.0                                 # where the tracks meet the switch's lobe
p10 = pad_xy('U1', '10')
D6_IN = 70.4
line('/LED6', B, [p10, (p10[0] + 0.7, p10[1]), polar(R_D6_IN, D6_IN)])
arc('/LED6', R_D6_IN, D6_IN, SW_OUT + 2)
line('/LED6', B, [polar(R_D6_IN, SW_OUT + 2), polar(R_D6, SW_OUT)])
arc_to_arm('/LED6', R_D6, SW_OUT, ARMS[6], R_PAD1)

p11 = pad_xy('U1', '11')
start = (p11[0] + 0.25, math.sqrt(R_D4 ** 2 - (p11[0] + 0.25) ** 2))
line('/LED4', B, [p11, (p11[0], p11[1] + 0.2), start])
arc('/LED4', R_D4, math.degrees(math.atan2(start[1], start[0])), SW_IN)

p13 = pad_xy('U1', '13')
start = (p13[0] + 0.4, math.sqrt(R_D2 ** 2 - (p13[0] + 0.4) ** 2))
line('/LED2', B, [p13, (p13[0], p13[1] + 0.8), start])
arc('/LED2', R_D2, math.degrees(math.atan2(start[1], start[0])), SW_IN)

# ---- left-hand side: D5 (upper left) inside, D1 (lower left) outside --------
# Both cross the microphone's lobe (lower left) on the front, under the
# amplifier; the amplifier's output runs straight in between their two vias.
R_D5, R_D1 = 13.6, 15.0
R_D5_F, R_D1_F = 12.9, 13.6
D5_BACK = 156.0                                            # D5 returns to the back past C3
p20, p19, p18 = (pad_xy('U1', n) for n in ('20', '19', '18'))
led5_via = (p20[0] - 2.25, p20[1] - 0.35)                  # left of the VCC jumper on the front
line('/LED5', B, [p20, (p20[0] - 1.55, p20[1]), led5_via])
via('/LED5', *led5_via)
line('/LED5', F, [led5_via, polar(R_D5_F, 110)])
arc('/LED5', R_D5_F, 110, D5_BACK, layer=F)
via('/LED5', *polar(R_D5_F, D5_BACK))
line('/LED5', B, [polar(R_D5_F, D5_BACK), polar(R_D5, D5_BACK + 2)])
arc_to_arm('/LED5', R_D5, D5_BACK + 2, ARMS[5], R_PAD1)

led1_via = (p18[0] - 2.25, p18[1] + 0.4)
line('/LED1', B, [p18, (p18[0] - 0.65, p18[1]), (p18[0] - 1.05, p18[1] + 0.4), led1_via])
via('/LED1', *led1_via)
line('/LED1', F, [led1_via, polar(R_D1_F, 109)])
arc_to_arm('/LED1', R_D1_F, 109, ARMS[1], R_PAD1, layer=F)

# ---- bottom arm: D3 down the middle of J1, SWCLK down its left edge -----------
MARGIN = J1_X + 1.18                                       # track between J1 and the arm's edge
LAND_Y = 16.85                                             # vias between the MCU and J1
p14, p15 = pad_xy('U1', '14'), pad_xy('U1', '15')
line('/LED3', B, [p14, (p14[0], 16.3), (0, 16.3 - p14[0]), on_arm(90, R_PAD1)])
j4 = pad_xy('J1', '4')
line('/SWCLK', B, [p15, (p15[0], p15[1] + 0.75), (-MARGIN, p15[1] + 0.75 + MARGIN + p15[0]),
                   (-MARGIN, j4[1]), j4])

# ---- the three front jumpers under the MCU -----------------------------------
p1, p5, p4 = pad_xy('U1', '1'), pad_xy('U1', '5'), pad_xy('U1', '4')
VIA_Y = p1[1] - 1.1
j5, j3, j2, j1p = (pad_xy('J1', n) for n in '5321')

# NRST: J1 pad 5 is the far one, so the jumper runs on under J1 to a via past it
line('/NRST', B, [p1, (p1[0], VIA_Y)])
via('/NRST', p1[0], VIA_Y)
nrst_land = (j5[0] + 0.35, j5[1] + 1.5)
line('/NRST', F, [(p1[0], VIA_Y), (p1[0], 15.2 + p1[0]), (0, 15.2),
                  (0, nrst_land[1] - nrst_land[0]), nrst_land])
via('/NRST', *nrst_land)
line('/NRST', B, [nrst_land, j5])

line('/SWDIO', B, [p5, (p5[0], VIA_Y)])
via('/SWDIO', p5[0], VIA_Y)
swdio_land = (MARGIN, LAND_Y + 0.15)
line('/SWDIO', F, [(p5[0], VIA_Y), (p5[0], swdio_land[1] - (swdio_land[0] - p5[0])), swdio_land])
via('/SWDIO', *swdio_land)
line('/SWDIO', B, [swdio_land, (MARGIN, j3[1]), j3])

vcc_tap = polar(R_VCC, VCC_END)
vcc_land = (j2[0], LAND_Y)
via('/VCC', *vcc_tap)
line('/VCC', F, [vcc_tap, (vcc_tap[0], vcc_land[1] - (vcc_land[0] - vcc_tap[0])), vcc_land])
via('/VCC', *vcc_land)
line('/VCC', B, [vcc_land, j2], GND_W)

# ---- ground: MCU, capacitors, J1, cell contact, lobes -------------------------
line('/GND', B, [p4, (p4[0], uy - 0.5)])
via('/GND', ux, uy)                                        # under the MCU's exposed pad
for ref, deg in ('C1', C1_DEG), ('C2', C2_DEG):
    pad = pad_xy(ref, '2')
    spot = polar(math.hypot(*pad), deg - 6.5)
    line('/GND', B, [pad, spot], GND_W)
    via('/GND', *spot)
line('/GND', B, [j1p, (j1p[0], LAND_Y)], GND_W)
via('/GND', j1p[0], LAND_Y)
for k in (0, 1, 3, 4, 5):                                  # the microphone has its own
    via('/GND', *polar(18.6, 60 * k))
via('/GND', *polar((R_VCC + R_D5) / 2, 220))              # pour between the ring and D5's track

# --------------------------------------------------------------------------
# Microphone and amplifier, lower-left lobe. Coordinates here are (a, l):
# a mm out from the board centre along the lobe's axis, l mm across it.
# The MCU is on the -l side, so the amplifier's output faces that way.
# --------------------------------------------------------------------------
MIC_DEG = 120
MIC_PORT = 17.7                        # the sound hole


def frame(deg):
    def at(a, l=0.0):
        return on_arm(deg, a, l)

    def coords(xy):
        c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
        return xy[0] * c + xy[1] * s, -xy[0] * s + xy[1] * c
    return at, coords, polar(1, deg), on_arm(deg, 0, 1)


def no_spokes(ref, number, how):
    for p in fps[ref].Pads():
        if p.GetNumber() == number:
            p.SetLocalZoneConnection(how)


A, in_a, out_a, across_a = frame(MIC_DEG)
inward_a, back_a = (-out_a[0], -out_a[1]), (-across_a[0], -across_a[1])

R_ROW = 12.36                                      # feedback resistors, just outside the VCC ring
place('R8', *A(R_ROW), pad_on('R8', '/AMP_N'), across_a)
place('R7', *A(R_ROW, 3.325), pad_on('R7', '/AMP_N'), back_a)
place('U2', *A(14.85), '2', across_a)              # OUT and V+ on the MCU's side
place('MK1', *A(MIC_PORT + 0.5), '2', out_a)       # sound hole towards the amplifier, pads at the tip
place('C6', *A(14.65, 4.15), pad_on('C6', '/AMP_RC'), inward_a)
C3_DEG = MIC_DEG + 26.0
place('C3', *polar(R_VCC + 0.775, C3_DEG), '1', polar(-1, C3_DEG))
u2 = {n: in_a(pad_xy('U2', n)) for n in '12345'}
mk = {n: in_a(pad_xy('MK1', n)) for n in '123'}
# the layout below relies on which way round the flipped parts come out
assert u2['4'][1] < 0 < u2['3'][1] and u2['4'][0] < u2['5'][0] and u2['3'][0] < u2['1'][0], u2
assert mk['3'][1] < 0 < mk['1'][1] and abs(mk['2'][0] - (MIC_PORT + 1.475)) < 0.01, mk
no_spokes('U2', '2', pcbnew.ZONE_CONNECTION_NONE)
no_spokes('MK1', '2', pcbnew.ZONE_CONNECTION_NONE)
no_spokes('MK1', '4', pcbnew.ZONE_CONNECTION_FULL)
for ref in 'C3', 'C6':
    no_spokes(ref, '2', pcbnew.ZONE_CONNECTION_FULL)

r7n, r7c = (in_a(pad_xy('R7', pad_on('R7', n))) for n in ('/AMP_N', '/AMP_RC'))
r8n, r8o = (in_a(pad_xy('R8', pad_on('R8', n))) for n in ('/AMP_N', '/AUDIO'))
c6c, c6g = (in_a(pad_xy('C6', pad_on('C6', n))) for n in ('/AMP_RC', '/GND'))


def run(netname, pts, width=TRACK, layer=B):
    line(netname, layer, [A(*p) for p in pts], width)


LANE = 1.25                                        # tracks either side of the microphone
# microphone -> +IN, and V+ on to the microphone, down the two sides of its can
run('/MIC_OUT', [mk['1'], (mk['1'][0] - 0.3, LANE), (u2['1'][0] + 0.4, LANE), u2['1']])
run('/VCC', [u2['5'], (u2['5'][0] + 0.4, -LANE), (mk['3'][0] - 0.3, -LANE), mk['3']])
# supply: straight out from the ring, between R8's pads and under the amplifier
run('/VCC', [(R_VCC, 0), (u2['5'][0], 0), u2['5']], 0.25)
# feedback: -IN and OUT meet R8 at the amplifier's inner end; R7 and C6 beyond it
run('/AMP_N', [u2['3'], r8n, r7n])
run('/AUDIO', [u2['4'], r8o])
run('/AMP_RC', [r7c, c6c])
# ground: a via each for the amplifier, the microphone's ring and C6
run('/GND', [u2['2'], (u2['2'][0], 2.45)], GND_W)
via('/GND', *A(u2['2'][0], 2.45))
run('/GND', [mk['2'], (MIC_PORT + 0.65, 0)])
run('/GND', [(MIC_PORT - 0.65, 0), (MIC_PORT - 1.15, 0)], GND_W)
via('/GND', *A(MIC_PORT - 1.15))
run('/GND', [c6g, (c6g[0], 3.15)], GND_W)
via('/GND', *A(c6g[0], 3.15))
c3g = pad_xy('C3', '2')
spot = polar(math.hypot(*c3g) + 1.2, C3_DEG)
line('/GND', B, [c3g, spot], GND_W)
via('/GND', *spot)
# the amplifier's output: straight across from the MCU, between the LED vias
out_end = A(u2['4'][0], -1.6)
line('/AUDIO', B, [p19, (out_end[0] + 0.3, p19[1]), out_end, A(*u2['4'])])

# --------------------------------------------------------------------------
# Power switch, lower-right lobe: between the cell's negative contact and
# ground. Pins towards the cell, lever towards the tip of the lobe.
# --------------------------------------------------------------------------
SW_DEG = 60
SW_AT = 15.1
S, in_s, out_s, across_s = frame(SW_DEG)
sw = fps['SW1']
sw.SetPosition(V(*S(SW_AT)))
for angle in range(0, 360, 30):
    sw.SetOrientationDegrees(angle)
    pins = {n: in_s(pad_xy('SW1', n)) for n in '123'}
    if all(abs(p[0] - (SW_AT - 1.95)) < 0.01 for p in pins.values()):
        break
else:
    raise SystemExit('cannot orient SW1')
row = pins['2'][0]
gap = (pins['1'][1] + pins['2'][1]) / 2                    # the wide gap, between pins 1 and 2
line('/BAT_N', B, [S(row, gap), S(*pins['2'])], GND_W)
via('/BAT_N', *S(row, gap))
line('/BAT_N', F, [S(2.0, gap), S(row, gap)], GND_W)       # from inside the cell's contact pad
for a in (2.0, 4.2):
    via('/BAT_N', *S(a, gap))

# ground: the two inner shell tabs and pin 3 share a track under the body and
# one via; the two outer tabs run to the lobe's own via
shell = [in_s(p) for p in pads_xy('SW1', 'SH')]
inner = sorted(p for p in shell if p[0] < SW_AT)           # -l side first
outer = sorted(p for p in shell if p[0] > SW_AT)
assert len(inner) == 2 and len(outer) == 2 and inner[0][1] < 0 < inner[1][1], shell
TIE = SW_AT - 0.9                                          # between the pins and the two pegs
line('/GND', B, [S(*inner[0]), S(TIE, -2.9), S(TIE, 2.9), S(*inner[1])], GND_W)
line('/GND', B, [S(*pins['3']), S(TIE, pins['3'][1])], GND_W)
line('/GND', B, [S(*inner[0]), S(SW_AT - 2.15, inner[0][1])], GND_W)
via('/GND', *S(SW_AT - 2.15, inner[0][1]))
for tab in outer:
    line('/GND', B, [S(*tab), S(17.4, math.copysign(2.4, tab[1])), S(18.6, 0)], GND_W)

# D4 and D2 pass between the inner and outer shell tabs on each side and go
# round the outside of the two pegs under the body
for name, r, lane, peak, turn in (('/LED4', R_D4, SW_AT - 0.25, SW_AT + 0.85, 1.8),
                                  ('/LED2', R_D2, SW_AT + 0.35, SW_AT + 1.35, 1.9)):
    line(name, B, [polar(r, SW_IN), S(lane, 4.5), S(lane, 2.9), S(peak, turn),
                   S(peak, -turn), S(lane, -2.9), S(lane, -4.5), polar(r, SW_OUT)])
arc_to_arm('/LED4', R_D4, SW_OUT, ARMS[4], R_PAD1)
arc_to_arm('/LED2', R_D2, SW_OUT, ARMS[2], R_PAD1)

# --------------------------------------------------------------------------
# The LEDs: one in each prong and one in each arm tip. An arm's three share
# its MCU pin, each through a resistor of its own. The arm's track ends at
# the tip LED's resistor, on the axis where the prongs branch off, and the
# two prong resistors are fed from that pad.
#
# The bare end is as wide as the prong, so the pour cannot pass it and the far
# pad (the cathode) cannot reach ground that way. Its track comes back past
# the slot instead, inside the bare end but on the back, to a via on the near
# side.
# --------------------------------------------------------------------------
H = math.sqrt(0.5)
RETURN = 2.0                     # the cathode's track, this far off the LED's axis
LEDS = {}                        # ref of each LED: where it is
for n, deg in ARMS.items():
    tip_r = 'R%d' % (3 * n + 7)
    for k, side in enumerate((-1, 0, 1)):                  # prong, tip, prong
        d_ref, r_ref = 'D%d' % (3 * n - 2 + k), 'R%d' % (3 * n + 6 + k)
        if side:
            # mm along the prong, and across it towards the middle of the board
            def at(d, across=0.0, deg=deg, side=side):
                return on_arm(deg, PRONG_AT + (d - across) * H, side * (d + across) * H)
            led_at, r_at = PRONG_LED, PRONG_LED - R_BEFORE
        else:
            def at(d, across=0.0, deg=deg):
                return on_arm(deg, d, across)
            led_at, r_at = TIP_LED, R_AT
        o, e = at(0), at(1)
        inward = (o[0] - e[0], o[1] - e[1])
        place(d_ref, *at(led_at), '1', inward)             # anode towards the middle
        place(r_ref, *at(r_at), '1', inward)               # MCU side towards the middle
        LEDS[d_ref] = at(led_at)
        path = [pad_xy(r_ref, '2'), pad_xy(d_ref, '1')]
        if not side and n in HOLE_ARMS:                    # step round the tooling hole
            path[1:1] = [at(HOLE_AT - 1.7), at(HOLE_AT - 0.4, -1.3),
                         at(HOLE_AT + 0.4, -1.3), at(HOLE_AT + 1.7)]
        line(fps[r_ref].FindPadByNumber('2').GetNetname(), B, path, 0.25)
        back = at(led_at - 3.2, RETURN)
        line('/GND', B, [pad_xy(d_ref, '2'), at(led_at + 1.5, RETURN), back], 0.25)
        via('/GND', *back)
    for k in (0, 2):
        line(led_net[n], B, [pad_xy(tip_r, '1'), pad_xy('R%d' % (3 * n + 6 + k), '1')])

# --------------------------------------------------------------------------
# Zones
# --------------------------------------------------------------------------

def circle(zone, x, y, r, n=64):
    outline = zone.Outline()
    outline.NewOutline()
    for i in range(n):
        px, py = x + r * math.cos(2 * math.pi * i / n), y + r * math.sin(2 * math.pi * i / n)
        outline.Append(MM(CX + px), MM(CY + py))


def keepout(name, layer, x, y, r, tracks, vias=False):
    z = pcbnew.ZONE(board)
    z.SetIsRuleArea(True)
    z.SetLayer(layer)
    z.SetZoneName(name)
    z.SetDoNotAllowZoneFills(True)
    z.SetDoNotAllowTracks(not tracks)
    z.SetDoNotAllowVias(not vias)
    z.SetDoNotAllowPads(False)
    z.SetDoNotAllowFootprints(False)
    circle(z, x, y, r)
    board.Add(z)


for ref, (x, y) in LEDS.items():
    bare = pcbnew.PCB_SHAPE(board)                         # the footprint only opens 5 mm
    bare.SetShape(pcbnew.SHAPE_T_CIRCLE)
    bare.SetCenter(V(x, y))
    bare.SetEnd(V(x + RING, y))
    bare.SetFilled(True)
    bare.SetWidth(0)
    bare.SetLayer(pcbnew.F_Mask)
    board.Add(bare)
    keepout('%s glow ring' % ref, F, x, y, RING, tracks=False)
    keepout('%s glow ring' % ref, B, x, y, RING, tracks=True)
keepout('under the cell', B, 0, 0, R_KEEP, tracks=True, vias=True)

for layer in (F, B):
    z = pcbnew.ZONE(board)
    z.SetLayer(layer)
    z.SetNet(net('/GND'))
    z.SetZoneName('GND pour')
    z.SetLocalClearance(MM(0.3))
    z.SetMinThickness(MM(0.25))
    z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
    z.SetThermalReliefGap(MM(0.3))
    z.SetThermalReliefSpokeWidth(MM(0.3))
    z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
    outline = z.Outline()
    outline.NewOutline()
    for x, y in ((-48, -48), (48, -48), (48, 48), (-48, 48)):
        outline.Append(MM(CX + x), MM(CY + y))
    board.Add(z)

# --------------------------------------------------------------------------
# Silkscreen: nothing on the front, a signature on the back
# --------------------------------------------------------------------------
SIGNATURE = 'Matias 2026'
SIGNATURE_AT = (15.3, 0.0)              # right-hand lobe (seen from the front), reading upwards


sig = pcbnew.PCB_TEXT(board)
sig.SetText(SIGNATURE)
sig.SetLayer(pcbnew.B_SilkS)
sig.SetMirrored(True)
sig.SetPosition(V(*SIGNATURE_AT))
sig.SetTextAngleDegrees(90)
sig.SetTextSize(pcbnew.VECTOR2I(MM(1.2), MM(1.3)))
sig.SetTextThickness(MM(0.2))
sig.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_CENTER)
sig.SetVertJustify(pcbnew.GR_TEXT_V_ALIGN_CENTER)
board.Add(sig)

pcbnew.ZONE_FILLER(board).Fill(board.Zones())
pcbnew.SaveBoard(OUT, board)

# White solder mask and blue silkscreen, both sides. The colours live in the board stackup, which
# pcbnew's Python API cannot edit, so it is written into the saved file.
STACKUP = '''		(stackup
			(layer "F.SilkS" (type "Top Silk Screen") (color "#1E50C8FF"))
			(layer "F.Paste" (type "Top Solder Paste"))
			(layer "F.Mask" (type "Top Solder Mask") (color "White") (thickness 0.01))
			(layer "F.Cu" (type "copper") (thickness 0.035))
			(layer "dielectric 1" (type "core") (thickness 1.51) (material "FR4") (epsilon_r 4.5) (loss_tangent 0.02))
			(layer "B.Cu" (type "copper") (thickness 0.035))
			(layer "B.Mask" (type "Bottom Solder Mask") (color "White") (thickness 0.01))
			(layer "B.Paste" (type "Bottom Solder Paste"))
			(layer "B.SilkS" (type "Bottom Silk Screen") (color "#1E50C8FF"))
			(copper_finish "None")
			(dielectric_constraints no)
		)
'''
with open(OUT) as f:
    text = f.read()
assert '(stackup' not in text and text.count('\t(setup\n') == 1
with open(OUT, 'w') as f:
    f.write(text.replace('\t(setup\n', '\t(setup\n' + STACKUP))
print('wrote', OUT)
