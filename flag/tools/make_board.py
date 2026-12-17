"""Generate flag.kicad_pcb.

    ~/.local/share/appimages/KiCad.AppImage python3.11 tools/make_board.py

The board is drawn from the numbers in this file: outline, placement, every
track and both ground pours. Nets, values and part fields come from
flag.kicad_sch (through a netlist export), so the board always matches the
schematic; run tools/make_sch.py first if tools/design.py changed. Board
setup (layers, rules, stack-up) is taken from hardware-v2/tree.kicad_pcb,
which is only read.

Running this again overwrites flag.kicad_pcb, including any edits made in
KiCad since. Check the result with tools/check.sh.

The board is a bar, 70 x 27 mm, with the colours of the flag of Portugal,
seen from the front with the centre of the board at (CX, CY). The front
carries the LEDs and nothing else, no silkscreen and no print: the board is
white and the LEDs alone draw the flag.

  - the LEDs are ordinary 1206 parts on the front, soldered by hand, in
    three rows of ten: four green columns, six red, and the two LEDs either
    side of the line between them in the middle row yellow. Every cathode
    goes straight into the front ground pour; every anode goes through a
    via to its resistor on the back;
  - everything else is on the back. The coin cell clip fills the right-hand
    end, its tabs above and below, so the cell slides in from the right;
  - the hole for the key ring, plated, stands where the middle LED of the
    left-hand end would be.

Routing. Each column's pin runs to a line up the back beside the column,
and the column's resistors hang off that line, each with its via beside its
LED's anode. The lines stand like the teeth of two combs: U1 sits between
the fourth and the fifth, at S, its tracks leave that strip through the gaps
at its top and bottom, and run along the top and bottom edges to the other
lines. No resistor or via may stand under the cell, so the three columns
over it have their lines, resistors and vias further left, in the strips
between other columns, and their anodes are reached along the front, in the
bands between the rows. The programming pads J1, the tilt switch SW1 and
its pull-up are two strips left of U1. SWCLK hops over on the front, and so
does the pull-up's VCC.
"""
import json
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
import design as D  # noqa: E402

TEMPLATE = os.path.join(os.path.dirname(PROJ), 'hardware-v2', 'tree.kicad_pcb')
SCH = os.path.join(PROJ, 'flag.kicad_sch')
OUT = os.path.join(PROJ, 'flag.kicad_pcb')
PRETTY = os.path.join(PROJ, 'tree.pretty')
HOLE_FP = 'ToolingHole_JLCPCB_1.152mm'

MM = pcbnew.FromMM
F, B = pcbnew.F_Cu, pcbnew.B_Cu
CX, CY = 100.0, 100.0

# ---- the bar ---------------------------------------------------------------
WIDTH, HEIGHT, CORNER = 70.0, 27.0, 4.0
SX, SY = -12.2, 1.2                          # S: where U1 sits
PAD = 1.4875                                 # an LED's pads, this far either side of its middle
KEYRING, KEYRING_FP = (-31.0, 0.0), 'KeyringHole_4.5mm_Plated'   # 0.5 mm right of the column, for the edge
THICKNESS = 2.0                              # thicker than the usual 1.6 mm: it lives on a key ring
TOOLING = ((-28.0, -11.8), (12.0, 3.0))

COLUMNS = [7.0 * (k - 4.5) for k in range(D.COLUMNS)]
ROWS = [9.0 * (k - 1) for k in range(D.ROWS)]
CELL = (23.4, 0.0)
CELL_R, R_VCC, R_KEEP = 10.0, 10.8, 10.5     # the cell, the VCC arc round it, no pour under it
TAB = 11.45                                  # the clip's tabs, above and below the cell

TRACK, VCC_W, GND_W = 0.2, 0.4, 0.3
VIA, DRILL = 0.6, 0.3


def V(x, y):
    return pcbnew.VECTOR2I(MM(CX + x), MM(CY + y))


def s(x, y):
    """A point given from the sphere's centre."""
    return SX + x, SY + y


def gap(deg, u, v=0.0):
    """A point u mm from S in direction deg and v mm across it, clockwise."""
    c, sn = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return SX + u * c - v * sn, SY + u * sn + v * c


# --------------------------------------------------------------------------
# Netlist
# --------------------------------------------------------------------------

def kids(node, name):
    return [c for c in node if isinstance(c, list) and c and c[0] == name]


def read_netlist():
    kicad = os.environ.get('KICAD', os.path.expanduser('~/.local/share/appimages/KiCad.AppImage'))
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'flag.net')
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
# Board: empty the template, then fit every part of the schematic on the back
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
for item in (list(board.GetTracks()) + list(board.Zones()) + list(board.GetDrawings())
             + list(board.GetFootprints())):
    remove(item)


def net(name):
    found = board.FindNet(name)
    if found is None:
        found = pcbnew.NETINFO_ITEM(board, name)
        board.Add(found)
    return found


fps = {}
SILK = (pcbnew.F_SilkS, pcbnew.B_SilkS)
for ref in sorted(comps):
    comp = comps[ref]
    name = comp['footprint'].split(':')[1]
    fp = pcbnew.FootprintLoad(PRETTY, name)
    assert fp is not None, name
    fp.SetFPID(pcbnew.LIB_ID('tree', name))
    fp.SetParent(board)
    fp.SetReference(ref)
    fp.SetPath(pcbnew.KIID_PATH(comp['path']))
    if not ref.startswith('D'):                            # the LEDs stay on the front
        fp.Flip(fp.GetPosition(), pcbnew.FLIP_DIRECTION_TOP_BOTTOM)
    board.Add(fp)
    fps[ref] = fp
    fp.SetValue(comp['value'])
    fp.SetSheetname('/')
    fp.SetSheetfile('flag.kicad_sch')
    for field, text in comp['fields'].items():
        if field in ('Footprint',):
            continue
        fp.SetField(field, text)
        fp.GetField(field).SetVisible(False)
    for field in fp.GetFields():
        if field.GetLayer() in SILK:
            field.SetLayer(pcbnew.B_Fab if fp.IsFlipped() else pcbnew.F_Fab)
    for pad in fp.Pads():
        if pad.GetNumber():
            pad.SetNet(net(pin_net[(ref, pad.GetNumber())]))
fps['J1'].SetAttributes(fps['J1'].GetAttributes() | pcbnew.FP_EXCLUDE_FROM_POS_FILES | pcbnew.FP_DNP)


def pad_xy(ref, number, pick=0):
    pads = sorted((p for p in fps[ref].Pads() if p.GetNumber() == number),
                  key=lambda p: (p.GetPosition().x, p.GetPosition().y))
    p = pads[pick].GetPosition()
    return pcbnew.ToMM(p.x) - CX, pcbnew.ToMM(p.y) - CY


def pad_on(ref, netname):
    """Number of the pad of a two-pin part that carries this net."""
    found = [p.GetNumber() for p in fps[ref].Pads() if p.GetNetname() == netname]
    assert len(found) == 1, (ref, netname, found)
    return found[0]


def other(ref, number):
    return {'1': '2', '2': '1'}[number]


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


def place(ref, xy, pad, toward):
    """Put ref at xy, turned so that `pad` lies in direction `toward`."""
    fp = fps[ref]
    fp.SetPosition(V(*xy))
    fp.SetOrientationDegrees(0)
    want = math.degrees(math.atan2(toward[1], toward[0]))
    fp.SetOrientationDegrees(round(TURN * (want - pad_angle(fp, pad)), 3) % 360)
    err = (pad_angle(fp, pad) - want + 180) % 360 - 180
    assert abs(err) < 0.01, (ref, err)


def near(a, b, tol=0.01):
    return abs(a[0] - b[0]) < tol and abs(a[1] - b[1]) < tol


# --------------------------------------------------------------------------
# Outline
# --------------------------------------------------------------------------

def edge(shape_type, *points):
    shape = pcbnew.PCB_SHAPE(board)
    shape.SetShape(shape_type)
    if shape_type == pcbnew.SHAPE_T_ARC:
        shape.SetArcGeometry(*[V(*p) for p in points])
    elif shape_type == pcbnew.SHAPE_T_CIRCLE:
        shape.SetCenter(V(*points[0]))
        shape.SetEnd(V(*points[1]))
    else:
        shape.SetStart(V(*points[0]))
        shape.SetEnd(V(*points[1]))
    shape.SetLayer(pcbnew.Edge_Cuts)
    shape.SetWidth(MM(0.1))
    board.Add(shape)


hw, hh, r = WIDTH / 2, HEIGHT / 2, CORNER
k = r * (1 - math.sqrt(0.5))
edge(pcbnew.SHAPE_T_SEGMENT, (-hw + r, -hh), (hw - r, -hh))
edge(pcbnew.SHAPE_T_SEGMENT, (hw, -hh + r), (hw, hh - r))
edge(pcbnew.SHAPE_T_SEGMENT, (hw - r, hh), (-hw + r, hh))
edge(pcbnew.SHAPE_T_SEGMENT, (-hw, hh - r), (-hw, -hh + r))
edge(pcbnew.SHAPE_T_ARC, (hw - r, -hh), (hw - k, -hh + k), (hw, -hh + r))
edge(pcbnew.SHAPE_T_ARC, (hw, hh - r), (hw - k, hh - k), (hw - r, hh))
edge(pcbnew.SHAPE_T_ARC, (-hw + r, hh), (-hw + k, hh - k), (-hw, hh - r))
edge(pcbnew.SHAPE_T_ARC, (-hw, -hh + r), (-hw + k, -hh + k), (-hw + r, -hh))

# --------------------------------------------------------------------------
# Placement
# --------------------------------------------------------------------------

place('U1', s(0, 0), '3', (0, -1))                         # pins 1-5 along the top
u = {str(n): pad_xy('U1', str(n)) for n in range(1, 21)}
for number, want in (('1', (-0.8, -1.45)), ('5', (0.8, -1.45)), ('6', (1.45, -0.8)),
                     ('11', (0.8, 1.45)), ('16', (-1.45, 0.8)), ('20', (-1.45, -0.8))):
    assert near(u[number], s(*want)), ('U1 pin', number, u[number])

# LED number: (which side its anode is on, the pin end of its resistor, which
# way the resistor lies from there, its via, points on the front between the
# via and the anode).
FEED = {}


def led(column, row):
    return [n for n, v in D.GRID.items() if v == (column, row)][0]


def feed(column, row, side, pin_end, lies, at, front=()):
    FEED[led(column, row)] = (side, pin_end, lies, at, list(front))


def line_x(column):
    """Where the line of a column that is clear of the cell runs."""
    return -33.1 if column == 0 else COLUMNS[column] - 5.2


for row in (0, 2):                                         # the first column: no room on its left
    y = ROWS[row] + 1.5
    feed(0, row, 1, (line_x(0), y), (1, 0), (-30.6, y))
X1 = -26.6                                                 # the second column's line: right of the hole
for row, (dr, dv) in enumerate(((1.7, 3.3), (1.7, 3.3), (-1.7, -3.3))):
    y = ROWS[row]
    feed(1, row, -1, (X1, y + dr), (1, 0), (X1 + 1.65, y + dv), [(COLUMNS[1] - PAD, y + dv - math.copysign(1.04, dv))])
for column in range(2, 7):                                 # resistor and via on the anode's left
    for row in range(3):
        if D.LEDS[led(column, row)][1] != 'yellow':
            feed(column, row, -1, (line_x(column), ROWS[row]), (1, 0), (COLUMNS[column] - 2.75, ROWS[row]))
feed(3, 1, -1, s(0, -3.2), (0, -1), s(0, -5.9))            # YEL1: straight above U1
feed(4, 1, -1, (-9.6, 3.6), (0, 1), (-9.6, 6.2), [(-5.0, 1.6)])   # YEL2: below its right-hand pins
# The columns over the cell. column: (the column its line stands beside, how
# far up or down the board each row's track runs along the front).
OVER = {7: (6, (-7.6, -1.4, 7.5)), 8: (5, (-6.5, -2.4, 6.3)), 9: (4, (-5.4, -3.2, 5.1))}
for column, (beside, levels) in OVER.items():
    x = COLUMNS[beside] - 0.9
    for row, level in enumerate(levels):
        y = level + (0.875 if row < 2 else -0.875)         # the via between the resistor and the row
        feed(column, row, -1, (x, y), (1, 0), (x + 1.65, level), [(COLUMNS[column] - PAD, level)])

for n, (column, row) in D.GRID.items():
    side, pin_end, lies, _, _ = FEED[n]
    place('D%d' % n, (COLUMNS[column], ROWS[row]), '1', (side, 0))
    place('R%d' % n, (pin_end[0] + 0.825 * lies[0], pin_end[1] + 0.825 * lies[1]),
          pad_on('R%d' % n, '/' + D.LEDS[n][0]), (-lies[0], -lies[1]))

C1_X = -10.75                                              # above U1, beside VCC's track
place('C1', (C1_X, -6.475), '1', (0, -1))

bt = fps['BT1']
bt.SetPosition(V(*CELL))
for angle in (0, 90, 180, 270):                            # wide tab at the bottom
    bt.SetOrientationDegrees(angle)
    wide = max(bt.Pads(), key=lambda p: p.GetBoundingBox().GetWidth() * (p.GetNumber() == '1'))
    if pcbnew.ToMM(wide.GetPosition().y) - CY > 5:
        break
else:
    raise SystemExit('cannot orient BT1')
VCC_Y = -12.1                                              # VCC runs along the top edge
C2_X = 12.3
place('C2', (C2_X, VCC_Y + 0.825), '1', (0, -1))           # on it, left of the cell

J1_AT = (-18.6, -4.5)                                      # pad 3
J1_PADS = {'3': J1_AT, '1': (J1_AT[0], J1_AT[1] - 2.54), '5': (J1_AT[0], J1_AT[1] + 2.54),
           '2': (J1_AT[0] - 2.54, J1_AT[1] - 2.54), '4': (J1_AT[0] - 2.54, J1_AT[1])}
j1 = fps['J1']
for angle in (0, 90, 180, 270):
    j1.SetOrientationDegrees(angle)
    j1.SetPosition(V(0, 0))
    p1 = pad_xy('J1', '1')
    j1.SetPosition(V(J1_PADS['1'][0] - p1[0], J1_PADS['1'][1] - p1[1]))
    if all(near(pad_xy('J1', number), xy) for number, xy in J1_PADS.items()):
        break
else:
    raise SystemExit('cannot orient J1')

place('SW1', (-19.2, 5.2), '1', (1, 0))
place(D.PULLUP_REF, (-19.375, 2.0), pad_on(D.PULLUP_REF, '/VCC'), (-1, 0))

# The key ring's hole is plated, with a copper ring on both sides, tied to
# ground: the ring wears on metal, and a static spark from the keys lands on
# ground and not on a signal.
hole = pcbnew.FootprintLoad(PRETTY, KEYRING_FP)
hole.SetFPID(pcbnew.LIB_ID('tree', KEYRING_FP))
hole.SetParent(board)
hole.SetReference('H1')
hole.SetPosition(V(*KEYRING))
for p in hole.Pads():
    p.SetNet(net('/GND'))
    p.SetLocalZoneConnection(pcbnew.ZONE_CONNECTION_FULL)
board.Add(hole)

for i, xy in enumerate(TOOLING, 1):
    th = pcbnew.FootprintLoad(PRETTY, HOLE_FP)
    th.SetFPID(pcbnew.LIB_ID('tree', HOLE_FP))
    th.SetParent(board)
    th.SetReference('TH%d' % i)
    th.SetPosition(V(*xy))
    board.Add(th)

# Where the holes and the LEDs are, for the renders: mm from the
# board's top left corner, seen from the front.
def from_corner(xy):
    return [round(xy[0] + WIDTH / 2, 4), round(xy[1] + HEIGHT / 2, 4)]


holes = {'size': [WIDTH, HEIGHT], 'corner': CORNER, 'thickness': THICKNESS,
         'sphere': from_corner((SX, SY)),
         'keyring': from_corner(KEYRING) + [4.5, 6.5],
         'tooling': [from_corner(xy) + [1.152] for xy in TOOLING],
         'cell': from_corner(CELL) + [CELL_R],
         'leds': []}
for ref in sorted((r for r in fps if r.startswith('D')), key=lambda r: int(r[1:])):
    a, c = pad_xy(ref, '1'), pad_xy(ref, '2')
    mid = ((a[0] + c[0]) / 2, (a[1] + c[1]) / 2)
    holes['leds'].append({'ref': ref, 'at': from_corner(mid),
                          'angle': round(math.degrees(math.atan2(a[1] - c[1], a[0] - c[0])), 3),
                          'colour': comps[ref]['fields']['Color'].lower()})
with open(os.path.join(PROJ, 'art', 'holes.json'), 'w') as f:
    json.dump(holes, f, indent=1)
    f.write('\n')

# --------------------------------------------------------------------------
# Copper
# --------------------------------------------------------------------------

def line(netname, layer, pts, width=TRACK):
    for a, b in zip(pts, pts[1:]):
        if near(a, b, 1e-6):
            continue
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


def via(netname, xy):
    v = pcbnew.PCB_VIA(board)
    v.SetPosition(V(*xy))
    v.SetWidth(F, MM(VIA))
    v.SetDrill(MM(DRILL))
    v.SetLayerPair(F, B)
    v.SetNet(net(netname))
    board.Add(v)


def pad(ref, netname):
    return pad_xy(ref, pad_on(ref, netname))


def to_led(n, at, width=0.25):
    """A via at `at`, joined to LED n's resistor on the back; returns the net."""
    anode = 'Net-(D%d-A)' % n
    line(anode, B, [pad('R%d' % n, anode), at], width)
    via(anode, at)
    return anode


def pins(column):
    """The pin ends of a column's resistors, top to bottom."""
    name = D.LEDS[led(column, 0)][0]
    return sorted((FEED[n][1] for n in FEED if D.LEDS[n][0] == name), key=lambda p: p[1])


for column in range(1, D.COLUMNS):                         # each column's line
    line('/' + D.LEDS[led(column, 0)][0], B, pins(column))
a, b = pins(0)                                             # the first column's goes round the hole
line('/GRN1', B, [a, (a[0], -6.3), (a[0] + 0.3, -6.0), (-29.5, -6.0), (-27.4, -3.9), (-27.4, 3.9), (-29.5, 6.0),
                  (b[0] + 0.3, 6.0), (b[0], 6.3), b])
for n, (_, _, _, at, front) in FEED.items():
    line(to_led(n, at), F, [at] + front + [pad_xy('D%d' % n, '1')], 0.25)

# ---- out of U1's strip at the bottom, and along the bottom edge --------------
# pin: (where its track runs down beside U1, where it starts to slant, where
# it passes the bottom row, how far down it turns along the edge, the column).
DOWN = {18: (-15.2, 5.8, -12.6, 10.6, 2), 17: (-14.8, 5.6, -12.2, 11.1, 1), 16: (-14.4, 5.4, -11.8, 11.6, 0),
        14: (None, 6.6, -11.4, 12.1, 6), 13: (None, 6.4, -11.0, 11.6, 8), 12: (None, 6.2, -10.6, 11.1, 5),
        11: (None, 6.0, -10.2, 10.6, 9)}
for pin, (x, slant, gate, lane, column) in DOWN.items():
    start = u[str(pin)]
    x = start[0] if x is None else x
    end = pins(column)[-1]
    way = 1 if end[0] > gate else -1
    line('/' + D.LEDS[led(column, 0)][0], B,
         [start, (x, start[1]), (x, slant), (gate, slant + abs(gate - x)), (gate, lane - 0.3), (gate + 0.3 * way, lane),
          (end[0] - 0.3 * way, lane), (end[0], lane - 0.3), end])

line('/GRN4', B, [u['19'], (pins(3)[0][0], u['19'][1])])   # the lines either side of U1: straight out
line('/RED1', B, [u['8'], (pins(4)[0][0], u['8'][1])])
line('/YEL1', B, [u['3'], FEED[led(3, 1)][1]])
yel2 = FEED[led(4, 1)][1]
line('/YEL2', B, [u['10'], (yel2[0], u['10'][1]), yel2])

# ---- out of the strip at the top, and along the top edge ---------------------
RED4_X, RED4_Y = -9.42, -10.1                              # to the line of the nearest column over the cell
top = pins(7)[0]
line('/RED4', B, [u['7'], (RED4_X, u['7'][1]), (RED4_X, RED4_Y + 0.3), (RED4_X + 0.3, RED4_Y),
                  (top[0] - 0.3, RED4_Y), (top[0], RED4_Y + 0.3), top])

VCC_X = -9.9
line('/VCC', B, [u['6'], (VCC_X, u['6'][1]), (VCC_X, SY - 2.5)])
line('/VCC', B, [(VCC_X, SY - 2.5), (VCC_X, VCC_Y)], 0.3)
line('/VCC', B, [(VCC_X, pad_xy('C1', '1')[1]), pad_xy('C1', '1')], 0.3)
c1_gnd = (C1_X, -4.6)
line('/GND', B, [pad_xy('C1', '2'), c1_gnd], GND_W)
via('/GND', c1_gnd)
tab = (CELL[0], -TAB)
line('/VCC', B, [(VCC_X, VCC_Y), (tab[0] - (tab[1] - VCC_Y), VCC_Y), tab], 0.3)
END = math.degrees(math.acos(1.2 / R_VCC))                 # the arc ends inside both tab lands


def round_cell(deg):
    return CELL[0] + R_VCC * math.cos(math.radians(deg)), CELL[1] + R_VCC * math.sin(math.radians(deg))


for a, b in ((-END, 0.0), (0.0, END)):                     # joins the two tabs, right of the cell
    arc_through('/VCC', B, round_cell(a), round_cell((a + b) / 2), round_cell(b), VCC_W)
c2_gnd = (13.6, -9.4)
line('/GND', B, [pad_xy('C2', '2'), c2_gnd], GND_W)
via('/GND', c2_gnd)

# To J1, SW1 and the pull-up, two strips to the left: along the top edge, then
# down beside J1. The track that leaves U1's strip furthest left turns down
# furthest right.
J1_VCC_X, PULL_X = -19.55, -21.1
line('/VCC', B, [(VCC_X, VCC_Y), (PULL_X, VCC_Y)], 0.3)
line('/VCC', B, [(J1_VCC_X, VCC_Y), (J1_VCC_X, -8.2), (J1_PADS['2'][0], -8.2), J1_PADS['2']])   # round pad 1's corner
pull_vcc, pull_wake = pad(D.PULLUP_REF, '/VCC'), pad(D.PULLUP_REF, '/WAKE')
via('/VCC', (PULL_X, VCC_Y))                               # the pull-up's VCC: down the front
line('/VCC', F, [(PULL_X, VCC_Y), (PULL_X, pull_vcc[1])], 0.25)
via('/VCC', (PULL_X, pull_vcc[1]))
line('/VCC', B, [(PULL_X, pull_vcc[1]), pull_vcc], 0.25)

sw_wake, sw_gnd = pad('SW1', '/WAKE'), pad('SW1', '/GND')
WAKE_X = -16.5
line('/WAKE', B, [u['20'], (-14.6, u['20'][1]), (-14.6, -5.6), (-12.6, -7.6), (-12.6, -10.3), (-12.9, -10.6),
                  (WAKE_X + 0.3, -10.6), (WAKE_X, -10.3), (WAKE_X, sw_wake[1]), sw_wake])
line('/WAKE', B, [(WAKE_X, pull_wake[1]), pull_wake])
line('/NRST', B, [u['1'], (u['1'][0], -5.4), (-12.2, -6.2), (-12.2, -10.8), (-12.5, -11.1),
                  (-16.6, -11.1), (-16.9, -10.8), (-16.9, J1_PADS['5'][1]), J1_PADS['5']])
line('/SWDIO', B, [u['5'], (u['5'][0], -5.0), (-11.8, -5.4), (-11.8, -11.3), (-12.1, -11.6),
                   (-17.0, -11.6), (-17.3, -11.3), (-17.3, J1_PADS['3'][1]), J1_PADS['3']])
swclk_a = s(-1.5, 2.9)                                     # SWCLK: over GRN4's line on the front
swclk_b = (J1_AT[0] - 1.27, J1_AT[1] + 1.27)               # the far end: between J1's pads
line('/SWCLK', B, [u['15'], (u['15'][0], swclk_a[1] - 0.7), swclk_a])
via('/SWCLK', swclk_a)
line('/SWCLK', F, [swclk_a, (-14.0, swclk_a[1] - 0.3), (-14.0, swclk_b[1]), swclk_b])
via('/SWCLK', swclk_b)
line('/SWCLK', B, [swclk_b, J1_PADS['4']])

# ---- ground -----------------------------------------------------------------
line('/GND', B, [u['4'], (u['4'][0], SY - 0.6)])
via('/GND', s(0, 0.4))                                     # under U1's exposed pad, clear of the LED above it
j1_gnd = (J1_AT[0] - 1.27, J1_AT[1] - 1.27)
line('/GND', B, [J1_PADS['1'], j1_gnd], GND_W)
via('/GND', j1_gnd)
sw_via = (-21.8, sw_gnd[1])
line('/GND', B, [sw_gnd, sw_via], GND_W)
via('/GND', sw_via)
for y in (-4.3, 3.0):                                      # the cell's negative contact
    via('/GND', (CELL[0], y))
STITCH = []
for xy in STITCH:
    via('/GND', xy)

# --------------------------------------------------------------------------
# Zones
# --------------------------------------------------------------------------

keep = pcbnew.ZONE(board)
keep.SetIsRuleArea(True)
keep.SetLayer(B)
keep.SetZoneName('under the cell')
keep.SetDoNotAllowZoneFills(True)
keep.SetDoNotAllowTracks(False)
keep.SetDoNotAllowVias(False)
keep.SetDoNotAllowPads(False)
keep.SetDoNotAllowFootprints(False)
outline = keep.Outline()
outline.NewOutline()
for i in range(64):
    a = 2 * math.pi * i / 64
    outline.Append(MM(CX + CELL[0] + R_KEEP * math.cos(a)), MM(CY + CELL[1] + R_KEEP * math.sin(a)))
board.Add(keep)

for layer in (F, B):
    z = pcbnew.ZONE(board)
    z.SetLayer(layer)
    z.SetNet(net('/GND'))
    z.SetZoneName('GND pour')
    z.SetLocalClearance(MM(0.3))
    z.SetMinThickness(MM(0.25))
    z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)     # the LEDs' cathodes: easier to solder by hand
    z.SetThermalReliefGap(MM(0.3))
    z.SetThermalReliefSpokeWidth(MM(0.3))
    z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
    outline = z.Outline()
    outline.NewOutline()
    for x, y in ((-hw - 2, -hh - 8), (hw + 2, -hh - 8), (hw + 2, hh + 2), (-hw - 2, hh + 2)):
        outline.Append(MM(CX + x), MM(CY + y))
    board.Add(z)

# --------------------------------------------------------------------------
# Silkscreen: nothing on the front, a signature on the back
# --------------------------------------------------------------------------
SIGNATURE = 'Matias 2026'
SIGNATURE_AT = (-22.0, 12.55)                              # bottom left

sig = pcbnew.PCB_TEXT(board)
sig.SetText(SIGNATURE)
sig.SetLayer(pcbnew.B_SilkS)
sig.SetMirrored(True)
sig.SetPosition(V(*SIGNATURE_AT))
sig.SetTextSize(pcbnew.VECTOR2I(MM(1.0), MM(1.0)))
sig.SetTextThickness(MM(0.2))
sig.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_CENTER)
sig.SetVertJustify(pcbnew.GR_TEXT_V_ALIGN_CENTER)
board.Add(sig)

board.GetDesignSettings().SetBoardThickness(MM(THICKNESS))
pcbnew.ZONE_FILLER(board).Fill(board.Zones())
pcbnew.SaveBoard(OUT, board)

# White solder mask on both sides and nothing printed on the front: a plain
# white face with the LEDs on it. The colours
# live in the board stackup, which pcbnew's Python API cannot edit, so it is
# written into the saved file.
STACKUP = '''		(stackup
			(layer "F.SilkS" (type "Top Silk Screen") (color "Black"))
			(layer "F.Paste" (type "Top Solder Paste"))
			(layer "F.Mask" (type "Top Solder Mask") (color "White") (thickness 0.01))
			(layer "F.Cu" (type "copper") (thickness 0.035))
			(layer "dielectric 1" (type "core") (thickness %.2f) (material "FR4") (epsilon_r 4.5) (loss_tangent 0.02))
			(layer "B.Cu" (type "copper") (thickness 0.035))
			(layer "B.Mask" (type "Bottom Solder Mask") (color "White") (thickness 0.01))
			(layer "B.Paste" (type "Bottom Solder Paste"))
			(layer "B.SilkS" (type "Bottom Silk Screen") (color "Black"))
			(copper_finish "None")
			(dielectric_constraints no)
		)
'''
with open(OUT) as f:
    text = f.read()
assert '(stackup' not in text and text.count('\t(setup\n') == 1
with open(OUT, 'w') as f:
    f.write(text.replace('\t(setup\n', '\t(setup\n' + STACKUP % (THICKNESS - 0.09)))
print('wrote', OUT)
