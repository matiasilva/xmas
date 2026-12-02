"""Generate jig.kicad_pcb: a hand-held 2x3 spring-pin programming probe.

    <KiCad python> make_jig.py jig.kicad_pcb

A single board shaped like a paddle. Six spring pins (Xinyangze
YZ87615160P-01, LCSC C5157295) stand in a 2x3 grid at 2.54 mm pitch at the
narrow tip; a wide handle runs back from them to a right-angle 1x6 header, so
the wires leave flat along the handle. It is generic: it fits any 2x3,
2.54 mm pad or header footprint. On the tree badge it lands on J1.

The F side faces the target (pins stand on F, tails soldered on B). The B side
faces the user and carries the header and the labels.

Pin numbers follow the target's footprint as seen from the target's own
component side: the tip row is 1, 3, 5 and the row nearer the handle is 2, 4, 6.
The coordinates are the tree badge's J1 pad positions, kept so the two
projects can be overlaid.

Pin drawing: tail 0.8 x 2.5 mm, flange 2.0 mm, barrel 1.5 x 10 mm,
plunger 0.9 mm; tip 13.5 mm above the board, 11.5 mm when pressed.
"""
import sys
import pcbnew

M = pcbnew.FromMM
T = pcbnew.ToMM
OUT = sys.argv[1]
KLIB = '/Applications/KiCad/KiCad.app/Contents/SharedSupport/footprints/'

HOLE, PAD = 1.0, 1.8
PINS = {  # number: (x, y)
    1: (97.46, 125.80), 3: (100.00, 125.80), 5: (102.54, 125.80),
    2: (97.46, 128.34), 4: (100.00, 128.34), 6: (102.54, 128.34),
}
# On the tree badge: 1 GND, 2 VCC, 3 SWDIO, 4 SWCLK, 5 NRST, 6 unused.
HDR_Y = 176.5
HDR_X = {n: 93.65 + 2.54 * (n - 1) for n in range(1, 7)}
# paddle: tip 10 mm wide, handle 18 mm wide
OUTLINE = [(95.0, 123.0), (105.0, 123.0), (105.0, 132.0), (109.0, 136.0), (109.0, 178.0),
           (91.0, 178.0), (91.0, 136.0), (95.0, 132.0)]

b = pcbnew.BOARD()
nets = {}
for n in range(1, 7):
    net = pcbnew.NETINFO_ITEM(b, 'PIN%d' % n)
    b.Add(net)
    nets[n] = net


def V(x, y):
    return pcbnew.VECTOR2I(M(x), M(y))


def shape_line(parent, layer, x1, y1, x2, y2, w=0.15):
    s = pcbnew.PCB_SHAPE(parent)
    s.SetShape(pcbnew.SHAPE_T_SEGMENT)
    s.SetStart(V(x1, y1)); s.SetEnd(V(x2, y2))
    s.SetLayer(layer); s.SetWidth(M(w))
    parent.Add(s)
    return s


def shape_circle(parent, layer, x, y, r, w=0.12):
    s = pcbnew.PCB_SHAPE(parent)
    s.SetShape(pcbnew.SHAPE_T_CIRCLE)
    s.SetCenter(V(x, y)); s.SetEnd(V(x + r, y))
    s.SetLayer(layer); s.SetWidth(M(w))
    parent.Add(s)
    return s


def text(layer, x, y, s, size=1.0, thick=0.15, angle=0):
    t = pcbnew.PCB_TEXT(b)
    t.SetText(s); t.SetLayer(layer); t.SetPosition(V(x, y))
    t.SetTextSize(pcbnew.VECTOR2I(M(size), M(size))); t.SetTextThickness(M(thick))
    if angle:
        t.SetTextAngleDegrees(angle)
    if layer == pcbnew.B_SilkS:
        t.SetMirrored(True)   # reads correctly from the user's side
    b.Add(t)
    return t


def pogo(n, x, y):
    fp = pcbnew.FOOTPRINT(b)
    fp.SetReference('P%d' % n); fp.SetValue('YZ87615160P-01')
    fp.SetFPID(pcbnew.LIB_ID('jig', 'PogoPin_YZ87615160P-01'))
    fp.SetPosition(V(x, y))
    for f in (fp.Reference(), fp.Value()):
        f.SetVisible(False); f.SetLayer(pcbnew.F_Fab)
    pad = pcbnew.PAD(fp)
    pad.SetNumber('1')
    pad.SetAttribute(pcbnew.PAD_ATTRIB_PTH)
    pad.SetShape(pcbnew.F_Cu, pcbnew.PAD_SHAPE_CIRCLE)
    pad.SetSize(pcbnew.F_Cu, pcbnew.VECTOR2I(M(PAD), M(PAD)))
    pad.SetDrillSize(pcbnew.VECTOR2I(M(HOLE), M(HOLE)))
    pad.SetLayerSet(pad.PTHMask())
    pad.SetPosition(V(x, y))
    pad.SetNet(nets[n])
    fp.Add(pad)
    shape_circle(fp, pcbnew.F_Fab, x, y, 1.0)
    fp.SetField('LCSC', 'C5157295')
    for f in fp.GetFields():
        if f.GetName() == 'LCSC':
            f.SetVisible(False); f.SetLayer(pcbnew.F_Fab)
    b.Add(fp)


def track(n, layer, pts, w=0.3):
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        if (x1, y1) == (x2, y2):
            continue
        t = pcbnew.PCB_TRACK(b)
        t.SetStart(V(x1, y1)); t.SetEnd(V(x2, y2))
        t.SetWidth(M(w)); t.SetLayer(layer); t.SetNet(nets[n])
        b.Add(t)


for (x1, y1), (x2, y2) in zip(OUTLINE, OUTLINE[1:] + OUTLINE[:1]):
    shape_line(b, pcbnew.Edge_Cuts, x1, y1, x2, y2, 0.1)

for n, (x, y) in PINS.items():
    pogo(n, x, y)

# right-angle header on the user's side (B), pins pointing back along the handle
hdr = pcbnew.FootprintLoad(KLIB + 'Connector_PinHeader_2.54mm.pretty', 'PinHeader_1x06_P2.54mm_Horizontal')
hdr.SetReference('J1'); hdr.SetValue('1x6 right-angle')
b.Add(hdr)
hdr.SetPosition(V(HDR_X[1], HDR_Y))
hdr.Flip(V(HDR_X[1], HDR_Y), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
want = sorted(round(x, 2) for x in HDR_X.values())
placed = False
for anchor in (HDR_X[1], HDR_X[6]):
    hdr.SetPosition(V(anchor, HDR_Y))
    for deg in (90, 270, 0, 180):
        hdr.SetOrientationDegrees(deg)
        xs = sorted(round(T(p.GetPosition().x), 2) for p in hdr.Pads())
        ys = set(round(T(p.GetPosition().y), 2) for p in hdr.Pads())
        if xs == want and ys == {HDR_Y} and T(hdr.GetBoundingBox(False).GetBottom()) > HDR_Y + 3:
            placed = True
            break
    if placed:
        break
if not placed:
    raise SystemExit('header did not land on its pins')
for pad, n in zip(sorted(hdr.Pads(), key=lambda p: p.GetPosition().x), range(1, 7)):
    pad.SetNet(nets[n])
hdr.Reference().SetVisible(False)
for g in hdr.GraphicalItems():      # the header drawing overhangs the edge; keep it off the silkscreen
    if g.GetLayer() == pcbnew.B_SilkS:
        g.SetLayer(pcbnew.B_Fab)

F, B = pcbnew.F_Cu, pcbnew.B_Cu
FAN = 140.0
# tip row (1, 3, 5) on F: slip between the handle-side pads, then run down the handle
for n in (1, 3, 5):
    x, y = PINS[n]
    xc = x + 1.27
    xh = HDR_X[n]
    track(n, F, [(x, y), (xc, y + 1.27), (xc, FAN), (xh, FAN + abs(xc - xh)), (xh, HDR_Y)])
# handle-side row (2, 4, 6) on B: straight down the handle
for n in (2, 4, 6):
    x, y = PINS[n]
    xh = HDR_X[n]
    track(n, B, [(x, y), (x, FAN), (xh, FAN + abs(x - xh)), (xh, HDR_Y)])

# Silkscreen: the same numbers at the pins and at the header, on both sides.
# B is the user's side, F faces the target.
for layer in (pcbnew.B_SilkS, pcbnew.F_SilkS):
    for n, (x, y) in PINS.items():
        text(layer, x, y - 1.75 if n % 2 else y + 1.75, str(n), 0.9, 0.15)
    for n in range(1, 7):
        text(layer, HDR_X[n], HDR_Y - 2.4, str(n), 1.2, 0.18)
text(pcbnew.B_SilkS, 100.0, 156.0, '2x3 POGO  2.54 mm', 1.2, 0.18, 90)
text(pcbnew.F_SilkS, 100.0, 156.0, 'TARGET SIDE', 1.2, 0.18, 90)

pcbnew.SaveBoard(OUT, b)
print('saved', OUT)
