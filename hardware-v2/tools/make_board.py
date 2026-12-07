"""Derive hardware-v2/tree.kicad_pcb from hardware/tree.kicad_pcb.

    ~/.local/share/appimages/KiCad.AppImage python3.11 tools/make_board.py

What changes from v1:
  - the six LEDs become reverse-mount 1206 parts on the BACK, each shining
    through a slot with a 5 mm ring of bare FR4 on the front;
  - every part except the button SW2 is on the back;
  - all silkscreen is removed;
  - everything is re-placed and re-routed, back layer preferred.

The outline is v1's, enlarged by SCALE about v1's battery centre. The LEDs
keep v1's order (star, D2/D3, centre, D4/D5); the battery clip and the pogo
pads sit 2.8 mm lower than in v1 to make room, and the button stays put.
Running this again overwrites tree.kicad_pcb, including any edits made in
KiCad since. Check the result with tools/check.sh.
"""
import heapq
import math
import os
import sys

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
V2 = os.path.dirname(HERE)
SRC = os.path.join(os.path.dirname(V2), 'hardware', 'tree.kicad_pcb')
OUT = os.path.join(V2, 'tree.kicad_pcb')
LED_FP = 'LED_1206_ReverseMount_Hole1.8x2.4mm_Ring5mm'

MM = pcbnew.FromMM
F, B = pcbnew.F_Cu, pcbnew.B_Cu

TRACK, VIA, DRILL = 0.2, 0.6, 0.3
CLEAR, EDGE, HOLE = 0.2, 0.5, 0.25
RING = 2.7          # copper keep-out radius around each LED slot
RING_FRONT = 3.8    # front tracks stay this far from a slot, for looks
EPS = 0.005
SCALE, CX, CY = 1.15, 100.0, 111.0   # outline growth over v1, about the battery

# ref: (x, y, where pad 1 must sit relative to the part centre)
PLACE = {
    'C1': (102.0, 88.8, 'down'),    # VCC down, GND up: SWDIO runs between the pads
    'C2': (94.9, 102.6, 'up'),
    # pad 1 of each resistor is VCC, pad 2 the LED anode
    'R1': (99.2, 80.3, 'left'),
    'R6': (96.4, 100.0, 'down'),
    'R2': (92.15, 97.5, 'down'),
    'R3': (105.8, 97.5, 'down'),
    'R4': (84.65, 114.5, 'up'),
    'R5': (115.35, 114.5, 'up'),
}
U1_AT = (99.0, 88.0)
# Parts that move from their v1 spot without being re-oriented. The battery
# and pogo pads drop 2.8 mm to clear the middle LED; the tooling holes step
# out of the way of the lower pair.
MOVE = {'BT1': (100.0, 113.8), 'J1': (97.46, 128.6),
        'TH1': (81.0, 119.5), 'TH2': (119.0, 119.5)}
# LED pad 1 is the anode. Same order as v1: star, D2/D3, centre, D4/D5.
LEDS = {
    'D1': (100.0, 77.0, 'right'),
    'D2': (93.0, 94.5, 'left'),
    'D3': (107.0, 94.5, 'left'),
    'D6': (100.0, 99.0, 'left'),
    'D4': (86.5, 117.5, 'left'),
    'D5': (113.5, 117.5, 'right'),
}
DIRS = {'left': (-1, 0), 'right': (1, 0), 'up': (0, -1), 'down': (0, 1)}


def V(x, y):
    return pcbnew.VECTOR2I(MM(x), MM(y))


def mm(v):
    return pcbnew.ToMM(v)


# --------------------------------------------------------------------------
# Board edits
# --------------------------------------------------------------------------

board = pcbnew.LoadBoard(SRC)

SILK = (pcbnew.F_SilkS, pcbnew.B_SilkS)
# KiCad's Python bindings stop working once the wrapper of a removed item is
# garbage collected, so every removed item is kept alive here until exit.
removed = []


def remove(parent, item):
    parent.Remove(item)
    removed.append(item)


for g in [g for g in board.Groups() if g.GetName() in ('garland', 'decorations')]:
    remove(board, g)
for t in list(board.GetTracks()):
    remove(board, t)
for d in list(board.GetDrawings()):
    if d.GetLayer() in SILK:
        remove(board, d)


def grow(p):
    return pcbnew.VECTOR2I(int(round(MM(CX) + (p.x - MM(CX)) * SCALE)),
                           int(round(MM(CY) + (p.y - MM(CY)) * SCALE)))


for d in board.GetDrawings():
    if d.GetLayer() == pcbnew.Edge_Cuts:
        if d.GetShape() == pcbnew.SHAPE_T_ARC:
            d.SetArcGeometry(grow(d.GetStart()), grow(d.GetArcMid()), grow(d.GetEnd()))
        else:
            start, end = grow(d.GetStart()), grow(d.GetEnd())
            d.SetStart(start)
            d.SetEnd(end)
for z in board.Zones():
    o = z.Outline()
    for i in range(o.TotalVertices()):
        o.SetVertex(i, grow(o.CVertex(i)))
    z.UnFill()
    z.SetNeedRefill(True)


def strip_silk(fp):
    fab = pcbnew.B_Fab if fp.IsFlipped() else pcbnew.F_Fab
    for g in list(fp.GraphicalItems()):
        if g.GetLayer() in SILK:
            remove(fp, g)
    for f in fp.GetFields():
        if f.GetLayer() in SILK:
            f.SetLayer(fab)


def pad_offset(fp, number):
    p = fp.FindPadByNumber(number).GetPosition() - fp.GetPosition()
    return mm(p.x), mm(p.y)


def orient(fp, number, where):
    """Rotate fp in 90 degree steps until the given pad sits on that side."""
    want = DIRS[where]
    for angle in (0, 90, 180, 270):
        fp.SetOrientationDegrees(angle)
        x, y = pad_offset(fp, number)
        if x * want[0] + y * want[1] > 0.3:
            return
    raise SystemExit('cannot orient %s' % fp.GetReference())


fps = {fp.GetReference(): fp for fp in board.GetFootprints()}

for ref, (x, y) in MOVE.items():
    fps[ref].SetPosition(V(x, y))
for ref, (x, y, where) in PLACE.items():
    fps[ref].SetPosition(V(x, y))
    orient(fps[ref], '1', where)

fps['TH3'].SetPosition(grow(fps['TH3'].GetPosition()))   # the hanging hole

# The button's 3D model has its logo upside down; the part is symmetrical.
# (the library copy carries the corrected rotation)
lib_sw = pcbnew.FootprintLoad(os.path.join(V2, 'tree.pretty'), 'SW-SMD_L3.9-W3.0-P4.45')
removed.append(lib_sw)
models = fps['SW2'].Models()
models.clear()
models.push_back(lib_sw.Models()[0])

u1 = fps['U1']
u1.SetPosition(V(*U1_AT))
orient(u1, '18', 'up')

for ref, (x, y, where) in LEDS.items():
    old = fps[ref]
    new = pcbnew.FootprintLoad(os.path.join(V2, 'tree.pretty'), LED_FP)
    new.SetFPID(pcbnew.LIB_ID('tree', LED_FP))
    new.SetParent(board)
    new.SetReference(ref)
    new.SetValue(old.GetValue())
    for name, text in old.GetFieldsText().items():
        if name not in ('Reference', 'Value', 'Footprint', 'KiLib_Generator'):
            new.SetField(name, text)
            new.GetField(name).SetVisible(False)
    new.SetPath(old.GetPath())
    new.SetSheetname(old.GetSheetname())
    new.SetSheetfile(old.GetSheetfile())
    new.SetAttributes(old.GetAttributes())
    for n in ('1', '2'):
        new.FindPadByNumber(n).SetNet(old.FindPadByNumber(n).GetNet())
    new.SetPosition(V(x, y))
    new.Flip(V(x, y), pcbnew.FLIP_DIRECTION_TOP_BOTTOM)
    orient(new, '1', where)
    remove(board, old)
    board.Add(new)
    fps[ref] = new

    for layer in (F, B):
        z = pcbnew.ZONE(board)
        z.SetIsRuleArea(True)
        z.SetLayer(layer)
        z.SetZoneName('%s glow ring' % ref)
        z.SetDoNotAllowZoneFills(True)
        z.SetDoNotAllowTracks(layer == F)
        z.SetDoNotAllowVias(True)
        z.SetDoNotAllowPads(False)
        z.SetDoNotAllowFootprints(False)
        outline = z.Outline()
        outline.NewOutline()
        for i in range(48):
            a = 2 * math.pi * i / 48
            outline.Append(MM(x + RING * math.cos(a)), MM(y + RING * math.sin(a)))
        board.Add(z)

# Silk-free copies of the stock footprints live in tree.pretty, so the board
# still matches its libraries with the silkscreen gone.
STOCK = os.path.normpath(os.path.join(os.path.dirname(pcbnew.__file__), *['..'] * 4, 'share', 'kicad', 'footprints'))
PRETTY = os.path.join(V2, 'tree.pretty')
saved = set()
for fp in board.GetFootprints():
    strip_silk(fp)
    lib = fp.GetFPID().GetUniStringLibNickname()
    name = fp.GetFPID().GetUniStringLibItemName()
    if name == LED_FP or name in saved:
        continue
    src = PRETTY if lib == 'tree' else os.path.join(STOCK, lib + '.pretty')
    if any(g.GetLayer() in SILK for g in pcbnew.FootprintLoad(src, name).GraphicalItems()) \
            or lib != 'tree':
        copy = pcbnew.FootprintLoad(src, name)
        strip_silk(copy)
        pcbnew.FootprintSave(PRETTY, copy)
        removed.append(copy)
    saved.add(name)
for fp in board.GetFootprints():
    name = fp.GetFPID().GetUniStringLibItemName()
    fp.SetFPID(pcbnew.LIB_ID('tree', name))
for name in ('C1', 'C2'):
    fps[name].FindPadByNumber('2').SetLocalZoneConnection(pcbnew.ZONE_CONNECTION_FULL)

# --------------------------------------------------------------------------
# Geometry for the router
# --------------------------------------------------------------------------

G = 0.1
X0, Y0 = 74.0, 62.0
W, H = 520, 720
N = W * H


def cell(x, y):
    return int(round((y - Y0) / G)) * W + int(round((x - X0) / G))


def xy(c):
    return X0 + (c % W) * G, Y0 + (c // W) * G


net_ids = {}


def nid(name):
    return net_ids.setdefault(name, len(net_ids) + 1)


# Clearance maps. 0 free, -1 blocked for everyone, n blocked for all but net n.
T = {F: [0] * N, B: [0] * N}    # for a track centre line
VV = {F: [0] * N, B: [0] * N}   # for a via centre


def put(grid, c, net):
    cur = grid[c]
    if cur == 0:
        grid[c] = net
    elif cur != net:
        grid[c] = -1


def seg_dist(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    L = dx * dx + dy * dy
    t = 0.0 if L == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L))
    return math.hypot(px - ax - t * dx, py - ay - t * dy)


def raster(grid, net, dist, bbox, reach):
    """Mark every cell whose centre is closer than `reach` to the shape."""
    x1, y1, x2, y2 = bbox
    for iy in range(max(0, int((y1 - reach - Y0) / G)), min(H, int((y2 + reach - Y0) / G) + 2)):
        y = Y0 + iy * G
        for ix in range(max(0, int((x1 - reach - X0) / G)), min(W, int((x2 + reach - X0) / G) + 2)):
            if dist(X0 + ix * G, y) < reach:
                put(grid, iy * W + ix, net)


def rect_dist(cx, cy, hw, hh):
    return lambda x, y: math.hypot(max(abs(x - cx) - hw, 0), max(abs(y - cy) - hh, 0))


def add_capsule(layers, net, ax, ay, bx, by, radius, via_net=None):
    box = (min(ax, bx), min(ay, by), max(ax, bx), max(ay, by))
    d = lambda x, y: seg_dist(x, y, ax, ay, bx, by)
    for layer in layers:
        raster(T[layer], net, d, box, radius + CLEAR + TRACK / 2 + EPS)
        raster(VV[layer], net if via_net is None else via_net, d, box,
               radius + CLEAR + VIA / 2 + EPS)


class Pad:
    def __init__(self, fp, pad):
        self.ref, self.num = fp.GetReference(), pad.GetNumber()
        self.net = pad.GetNetname()
        self.x, self.y = mm(pad.GetPosition().x), mm(pad.GetPosition().y)
        box = pad.GetBoundingBox()
        self.hw, self.hh = mm(box.GetWidth()) / 2, mm(box.GetHeight()) / 2
        self.round = pad.GetShape(F if pad.IsOnLayer(F) else B) == pcbnew.PAD_SHAPE_CIRCLE
        self.layer = F if pad.IsOnLayer(F) else B

    def dist(self, x, y):
        if self.round:
            return max(math.hypot(x - self.x, y - self.y) - self.hw, 0)
        return math.hypot(max(abs(x - self.x) - self.hw, 0), max(abs(y - self.y) - self.hh, 0))

    def cells(self):
        """Grid cells a track may end on: inside the pad, 0.1 mm from its edge."""
        inset = min(0.1, self.hw - 0.01, self.hh - 0.01)
        out = set()
        for iy in range(int((self.y - self.hh - Y0) / G), int((self.y + self.hh - Y0) / G) + 2):
            for ix in range(int((self.x - self.hw - X0) / G), int((self.x + self.hw - X0) / G) + 2):
                x, y = X0 + ix * G, Y0 + iy * G
                if self.round:
                    ok = math.hypot(x - self.x, y - self.y) <= self.hw - inset + 1e-6
                else:
                    ok = (abs(x - self.x) <= self.hw - inset + 1e-6 and
                          abs(y - self.y) <= self.hh - inset + 1e-6)
                if ok:
                    out.add(iy * W + ix)
        return out


pads = {}
for fp in board.GetFootprints():
    for pad in fp.Pads():
        if pad.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH:
            x, y = mm(pad.GetPosition().x), mm(pad.GetPosition().y)
            dx, dy = mm(pad.GetDrillSize().x), mm(pad.GetDrillSize().y)
            r = min(dx, dy) / 2
            ex, ey = max(dx / 2 - r, 0), max(dy / 2 - r, 0)
            box = (x - ex, y - ey, x + ex, y + ey)
            d = lambda px, py, a=(x - ex, y - ey, x + ex, y + ey): seg_dist(px, py, *a)
            for layer in (F, B):
                gap = EDGE if dx != dy else HOLE     # KiCad treats a slot as board edge
                raster(T[layer], -1, d, box, r + gap + TRACK / 2 + EPS)
                raster(VV[layer], -1, d, box, r + gap + VIA / 2 + EPS)
            continue
        p = Pad(fp, pad)
        pads.setdefault((p.ref, p.num), []).append(p)
        box = (p.x - p.hw, p.y - p.hh, p.x + p.hw, p.y + p.hh)
        raster(T[p.layer], nid(p.net), p.dist, box, CLEAR + TRACK / 2 + EPS)
        raster(VV[p.layer], -1, p.dist, box, CLEAR + VIA / 2 + EPS)

for ref, (x, y, _) in LEDS.items():
    d = lambda px, py, c=(x, y): math.hypot(px - c[0], py - c[1])
    box = (x, y, x, y)
    raster(T[F], -1, d, box, RING_FRONT + TRACK / 2 + EPS)
    raster(VV[F], -1, d, box, RING + VIA / 2 + EPS)

# Board outline: block near the edge and everything outside it.
poly = pcbnew.SHAPE_POLY_SET()
board.GetBoardPolygonOutlines(poly, True)
chain = poly.Outline(0)
pts = [(mm(chain.CPoint(i).x), mm(chain.CPoint(i).y)) for i in range(chain.PointCount())]
edges = list(zip(pts, pts[1:] + pts[:1]))
for (ax, ay), (bx, by) in edges:
    box = (min(ax, bx), min(ay, by), max(ax, bx), max(ay, by))
    d = lambda x, y, a=(ax, ay, bx, by): seg_dist(x, y, *a)
    for layer in (F, B):
        raster(T[layer], -1, d, box, EDGE + TRACK / 2 + EPS)
        raster(VV[layer], -1, d, box, EDGE + VIA / 2 + EPS)
for iy in range(H):
    y = Y0 + iy * G + 1e-7
    xs = sorted(ax + (y - ay) * (bx - ax) / (by - ay)
                for (ax, ay), (bx, by) in edges if (ay > y) != (by > y))
    inside = [False] * W
    for a, b in zip(xs[::2], xs[1::2]):
        for ix in range(max(0, int(math.ceil((a - X0) / G))), min(W, int((b - X0) / G) + 1)):
            inside[ix] = True
    for ix in range(W):
        if not inside[ix]:
            for layer in (F, B):
                T[layer][iy * W + ix] = -1
                VV[layer][iy * W + ix] = -1

# --------------------------------------------------------------------------
# Copper output
# --------------------------------------------------------------------------

tree = {}      # net name -> {layer: set of cells already connected}
n_track = n_via = 0
front_mm = 0.0


def joined(net):
    return tree.setdefault(net, {F: set(), B: set()})


def add_track(net, layer, ax, ay, bx, by):
    global n_track, front_mm
    t = pcbnew.PCB_TRACK(board)
    t.SetStart(V(ax, ay))
    t.SetEnd(V(bx, by))
    t.SetWidth(MM(TRACK))
    t.SetLayer(layer)
    t.SetNet(board.FindNet(net))
    board.Add(t)
    n_track += 1
    if layer == F:
        front_mm += math.hypot(bx - ax, by - ay)
    add_capsule((layer,), nid(net), ax, ay, bx, by, TRACK / 2)
    steps = int(round(max(abs(bx - ax), abs(by - ay)) / G))
    for i in range(steps + 1):
        f = i / steps if steps else 0
        joined(net)[layer].add(cell(ax + (bx - ax) * f, ay + (by - ay) * f))


def add_via(net, x, y):
    global n_via
    v = pcbnew.PCB_VIA(board)
    v.SetPosition(V(x, y))
    v.SetWidth(F, MM(VIA))
    v.SetDrill(MM(DRILL))
    v.SetLayerPair(F, B)
    v.SetNet(board.FindNet(net))
    board.Add(v)
    n_via += 1
    add_capsule((F, B), nid(net), x, y, x, y, VIA / 2)
    for layer in (F, B):
        joined(net)[layer].add(cell(x, y))


def pad_of(name):
    """'R1.2', or 'BT1.1/top' to pick between pads that share a number."""
    name, _, pick = name.partition('/')
    ref, num = name.split('.')
    found = sorted(pads[(ref, num)], key=lambda p: p.y)
    return found[{'': 0, 'top': 0, 'bottom': -1}[pick]]


# ---- U1 fan-out, drawn by hand because the pads sit at exactly the minimum
# clearance from each other, closer than the router's grid can judge. --------

stub_end = {}   # U1 pad number -> cell where the router takes over


def fan(num, reach, side=None):
    p = pad_of('U1.' + num)
    ox, oy = p.x - U1_AT[0], p.y - U1_AT[1]
    ux, uy = (math.copysign(1, ox), 0) if abs(ox) > abs(oy) else (0, math.copysign(1, oy))
    if ux:
        sx, sy = U1_AT[0] + ux * reach, p.y
    else:
        sx, sy = p.x, U1_AT[1] + uy * reach
    add_track(p.net, B, p.x, p.y, sx, sy)
    if side:
        ex, ey = sx + 0.5 * (ux + side[0]), sy + 0.5 * (uy + side[1])
        add_track(p.net, B, sx, sy, ex, ey)
        sx, sy = ex, ey
    stub_end[num] = cell(sx, sy)
    tree[p.net] = {F: set(), B: {stub_end[num]}}
    return sx, sy


fan('15', 2.0, (0, -1))
fan('14', 2.6)
fan('13', 2.0, (0, 1))
fan('11', 2.0, (0, 1))
fan('1', 2.0, (0, -1))
fan('18', 2.0, (-1, 0))
fan('19', 2.6)
fan('20', 2.0, (1, 0))
fan('6', 2.4)
fan('10', 2.4)
# SWDIO straight out between the pads of C1; ground straight into C1's pad
# and inwards to the exposed pad.
p5, p4, c1 = pad_of('U1.5'), pad_of('U1.4'), pad_of('C1.2')
add_track(p5.net, B, p5.x, p5.y, PLACE['C1'][0] + 1.1, p5.y)
stub_end['5'] = cell(PLACE['C1'][0] + 1.1, p5.y)
tree[p5.net] = {F: set(), B: {stub_end['5']}}
add_track(p4.net, B, p4.x, p4.y, c1.x - 0.2, p4.y)
add_track(p4.net, B, p4.x, p4.y, U1_AT[0] + 0.5, p4.y)
add_track(p4.net, B, c1.x, c1.y, c1.x + 1.4, c1.y)
add_via(p4.net, c1.x + 1.4, c1.y)
# U1.4, the exposed pad and C1.2 are an island between NRST and SWDIO. It
# joins the rest of ground later, through this via.
island = {F: {cell(c1.x + 1.4, c1.y)}, B: c1.cells()}
tree[p4.net] = {F: set(), B: set()}
# The button's ground pad drops straight into the battery's ground land.
sw = pad_of('SW2.2')
add_track(sw.net, F, sw.x, sw.y, 103.5, sw.y)
add_via(sw.net, 103.5, sw.y)
joined(sw.net)[B] |= pad_of('BT1.2').cells()
joined(sw.net)[F] |= sw.cells()

# --------------------------------------------------------------------------
# Router: A* over (layer, cell, heading), 45 degree turns only
# --------------------------------------------------------------------------

STEP = [(1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1)]
COST = {B: 1.0, F: 2.0}
VIA_COST = 150.0
TURN = 0.4


def route(net, targets, vias=True):
    """Connect the cells in `targets` ({layer: cells}) to the net's tree."""
    me = nid(net)
    src = joined(net)
    goal = {(l, c) for l in targets for c in targets[l]}
    if any(c in src[l] for l, c in goal):
        return True
    gx = [c % W for _, c in goal]
    gy = [c // W for _, c in goal]
    bx1, bx2, by1, by2 = min(gx), max(gx), min(gy), max(gy)

    def h(c):
        dx = max(bx1 - c % W, 0, c % W - bx2)
        dy = max(by1 - c // W, 0, c // W - by2)
        return max(dx, dy) + 0.41 * min(dx, dy)

    heap, best, prev = [], {}, {}
    for l in (F, B):
        for c in src[l]:
            s = (l, c, 8)
            best[s] = 0.0
            heapq.heappush(heap, (h(c), 0.0, s))
    end = None
    while heap:
        _, g, s = heapq.heappop(heap)
        if g > best.get(s, 1e18):
            continue
        l, c, d = s
        if (l, c) in goal:
            end = s
            break
        cx, cy = c % W, c // W
        grid = T[l]
        for nd in (range(8) if d == 8 else ((d - 1) % 8, d, (d + 1) % 8)):
            dx, dy = STEP[nd]
            nx, ny = cx + dx, cy + dy
            if not (0 <= nx < W and 0 <= ny < H):
                continue
            nc = ny * W + nx
            if grid[nc] not in (0, me):
                continue
            if dx and dy and (grid[cy * W + nx] not in (0, me) or grid[ny * W + cx] not in (0, me)):
                continue
            ng = g + COST[l] * (1.414 if dx and dy else 1.0) + (TURN if d not in (8, nd) else 0)
            ns = (l, nc, nd)
            if ng < best.get(ns, 1e18):
                best[ns] = ng
                prev[ns] = s
                heapq.heappush(heap, (ng + h(nc), ng, ns))
        if vias and all(VV[x][c] in (0, me) and T[x][c] in (0, me) for x in (F, B)):
            ns = (B if l == F else F, c, 8)
            ng = g + VIA_COST
            if ng < best.get(ns, 1e18):
                best[ns] = ng
                prev[ns] = s
                heapq.heappush(heap, (ng + h(c), ng, ns))
    if end is None:
        return False
    path = [end]
    while path[-1] in prev:
        path.append(prev[path[-1]])
    path.reverse()
    run = [path[0]]
    for s in path[1:]:
        if s[0] != run[-1][0]:                       # layer change
            emit(net, run)
            add_via(net, *xy(s[1]))
            run = [s]
        else:
            run.append(s)
    emit(net, run)
    for l in targets:
        joined(net)[l] |= targets[l]
    return True


def emit(net, run):
    if len(run) < 2:
        return
    layer = run[0][0]
    start = run[0][1]
    for i in range(1, len(run)):
        last = i == len(run) - 1
        if last or run[i + 1][2] != run[i][2]:
            add_track(net, layer, *xy(start), *xy(run[i][1]))
            start = run[i][1]


def terminal(name):
    if name == 'island':
        return island
    if name.startswith('@'):                 # a bare point on the back
        x, y = name[1:].split(',')
        return {B: {cell(float(x), float(y))}}
    if name.startswith('U1.') and name[3:] in stub_end:
        return {B: {stub_end[name[3:]]}}
    p = pad_of(name)
    return {p.layer: p.cells()}


def connect(*names, vias=False):
    """Route the named pads together, in order. Back layer only unless vias."""
    net = pad_of(names[0]).net
    if not any(joined(net)[l] for l in (F, B)):
        first = terminal(names[0])
        for l in first:
            joined(net)[l] |= first[l]
        names = names[1:]
    for name in names:
        special = name == 'island' or name.startswith('@')
        assert special or pad_of(name).net == net, '%s is not on %s' % (name, net)
        before = n_via, front_mm
        ok = route(net, terminal(name), vias)
        print('%-12s %-14s %s  vias %d  front %.1f mm' % (
            net, name, 'ok' if ok else 'FAILED', n_via - before[0], front_mm - before[1]))
        if not ok:
            failed.append((net, name))


failed = []
# Order matters: nothing is ripped up and retried. Short local links first.
for r, d in ('R1', 'D1'), ('R6', 'D6'), ('R2', 'D2'), ('R3', 'D3'), ('R4', 'D4'), ('R5', 'D5'):
    connect(r + '.2', d + '.1')
connect('U1.18', 'D1.2')
# Left side, from the outside in: LED2, LED4, LED6.
connect('U1.13', 'D2.2')
connect('U1.10', 'D6.2')
connect('U1.11', '@96.9,94.5', '@92.3,102.8', 'D4.2')
# Five runs pass between D6 and D3 and three go on round the battery. Their
# jogs are staggered by 0.2 mm a run so that parallel diagonals keep clearance.


def lane(i):
    """Guide points for run i (0 innermost) past the upper pair and D6."""
    x = 102.1 + 0.5 * i
    top, bottom = 92.6 + 0.2 * i, 96.5 - 0.2 * i
    return ['@%.1f,%.1f' % p for p in
            ((x, top), (x, bottom), (x + 0.8, bottom + 0.8), (x + 0.8, 100.0 - 0.2 * i))]


def round_cell(i):
    """Guide points for run i (0 innermost) past the right of the ground land."""
    x = 105.4 + 0.5 * i
    return ['@%.1f,%.1f' % (x, 113.0 - 0.2 * i), '@%.1f,%.1f' % (x, 115.0 + 0.2 * i)]


# Supply: down the right of D6 into the battery's top land, round the right
# of the ground land to the bottom land, and on to the pogo pad.
connect('U1.6', 'C1.1', *lane(0), 'BT1.1/top', 'R6.1', 'C2.1')
connect('BT1.1/top', *round_cell(0), '@101.4,121.5', 'BT1.1/bottom', '@98.7,129.9', 'J1.2')
connect('BT1.2', 'C2.2', 'J1.1')
# The left LEDs' supply comes up from the pogo pad, under the cell and D4 and
# up the left edge, so that LED4 never has to cross it.
connect('J1.2', '@93.6,120.8', '@83.6,120.8', 'R4.1', 'R2.1')
# Right side, inner run first.
connect('U1.5', '@103.5,91.0', *lane(1), *round_cell(1), '@102.3,122.0', '@102.3,127.2', 'J1.3')
connect('U1.1', '@104.1,90.0', *lane(2), *round_cell(2), '@103.0,121.9', 'J1.5')
connect('U1.20', '@104.6,88.6', '@104.6,91.2', *lane(3), *round_cell(3), 'D5.2')
# SWCLK and LED3 leave U1 on the left and loop over the top of D1. SWCLK is
# the inner of the two: it passes inside D3, then outside D5 and along the
# bottom edge into the trunk.
connect('U1.15', '@105.1,88.6', '@105.1,90.6', *lane(4),
        '@117.6,116.0', '@113.5,121.2', '@106.5,122.7', '@103.8,125.5', '@103.8,130.2', 'J1.4')
connect('U1.14', 'D3.2')
connect('SW2.1', 'U1.19', vias=True)
connect('BT1.2', 'island', vias=True)
connect('BT1.1/top', 'R1.1', 'R3.1', 'R5.1', vias=True)

print('%d tracks, %d vias, %.1f mm of front copper' % (n_track, n_via, front_mm))

pcbnew.ZONE_FILLER(board).Fill(board.Zones())
pcbnew.SaveBoard(OUT, board)
print('wrote', OUT)
if failed:
    sys.exit('unrouted: %s' % failed)
