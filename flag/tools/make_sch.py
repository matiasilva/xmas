"""Generate flag.kicad_sch and tree.kicad_sym from tools/design.py.

    python3 tools/make_sch.py

Any Python 3 will do. Running this again overwrites flag.kicad_sch,
including any edits made in KiCad since. Library symbols are copied out of
../snowflake (its schematic's symbol cache and tree.kicad_sym), which is
only read; the tilt switch symbol is defined here.

Every connection is made by a net label sitting on a pin's end, or by two
pin ends sharing a point; there are next to no wires. Check the result with
KiCad's ERC (tools/check.sh runs it).
"""
import os
import re
import sys
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(HERE)
SNOW = os.path.join(os.path.dirname(PROJ), 'snowflake')
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(PROJ, 'checks'))
import design as D  # noqa: E402
from kicad_pcb import parse  # noqa: E402

NS = uuid.UUID('6f0f5f4e-51a3-4d0e-9a53-0d7b1f1a9c10')
ROOT = str(uuid.uuid5(NS, 'root'))
USED = ['tree:LED_ReversePolarity', 'tree:PY32F002BF15U', 'Device:R', 'Device:C',
        'Device:Battery_Cell', 'power:PWR_FLAG', 'Connector_Generic:Conn_01x05']

SW_BODY = '''(exclude_from_sim no) (in_bom yes) (on_board yes)
		(property "Reference" "SW" (at 0 3.81 0) (effects (font (size 1.27 1.27))))
		(property "Value" "SW_Tilt" (at 0 -3.81 0) (effects (font (size 1.27 1.27))))
		(property "Footprint" "" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))
		(property "Datasheet" "" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))
		(property "Description" "Tilt or vibration switch, two terminals, no polarity" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))
		(symbol "SW_Tilt_0_1"
			(circle (center -2.032 0) (radius 0.508) (stroke (width 0) (type default)) (fill (type none)))
			(circle (center 2.032 0) (radius 0.508) (stroke (width 0) (type default)) (fill (type none)))
			(polyline (pts (xy -1.524 0.254) (xy 1.524 1.778)) (stroke (width 0) (type default)) (fill (type none)))
			(circle (center 0 -1.27) (radius 0.762) (stroke (width 0) (type default)) (fill (type outline)))
		)
		(symbol "SW_Tilt_1_1"
			(pin passive line (at -5.08 0 0) (length 2.54) (name "1" (effects (font (size 1.27 1.27)))) (number "1" (effects (font (size 1.27 1.27)))))
			(pin passive line (at 5.08 0 180) (length 2.54) (name "2" (effects (font (size 1.27 1.27)))) (number "2" (effects (font (size 1.27 1.27)))))
		)
		(embedded_fonts no)'''


def block(text, start):
    """The parenthesised block that opens at text[start]."""
    depth, quoted, i = 0, False, start
    while True:
        c = text[i]
        if quoted:
            if c == '\\':
                i += 1
            elif c == '"':
                quoted = False
        elif c == '"':
            quoted = True
        elif c == '(':
            depth += 1
        elif c == ')':
            depth -= 1
            if depth == 0:
                return text[start:i + 1]
        i += 1


def kids(node, name):
    return [c for c in node if isinstance(c, list) and c and c[0] == name]


# ---- library symbols -------------------------------------------------------
with open(os.path.join(SNOW, 'snowflake.kicad_sch'), encoding='utf-8') as f:
    snow = f.read()
lib_text, pins = [], {}
for name in USED:
    lib_text.append(block(snow, snow.index('(symbol "%s"' % name)))
lib_text.append('(symbol "tree:SW_Tilt"\n\t\t%s\n\t)' % SW_BODY)
for text in lib_text:
    node = parse(text)
    pins[node[1]] = {kids(p, 'number')[0][1]: (float(kids(p, 'at')[0][1]), float(kids(p, 'at')[0][2]))
                     for unit in kids(node, 'symbol') for p in kids(unit, 'pin')}

with open(os.path.join(SNOW, 'tree.kicad_sym'), encoding='utf-8') as f:
    sym = f.read().rstrip()
assert sym.endswith(')')
with open(os.path.join(PROJ, 'tree.kicad_sym'), 'w', encoding='utf-8') as f:
    f.write(sym[:-1].rstrip() + '\n\t(symbol "SW_Tilt"\n\t\t%s\n\t)\n)\n' % SW_BODY)

# ---- drawing ---------------------------------------------------------------
out = []
count = [0]


def uid(what):
    count[0] += 1
    return str(uuid.uuid5(NS, '%s %d' % (what, count[0])))


def q(s):
    return '"%s"' % str(s).replace('\\', '\\\\').replace('"', '\\"')


def n(v):
    return ('%.4f' % v).rstrip('0').rstrip('.')


FONT = '(effects (font (size 1.27 1.27))%s)'


def symbol(lib, ref, value, x, y, fields=(), footprint='', rot=0, ref_at=None, val_at=None,
           justify='left', dnp=False, board=True):
    def prop(name, text, at, hide, just=''):
        return '\t\t(property %s %s (at %s %s 0)%s %s)' % (
            q(name), q(text), n(at[0]), n(at[1]), ' (hide yes)' if hide else '',
            FONT % (' (justify %s)' % just if just else ''))
    rows = ['\t(symbol (lib_id %s) (at %s %s %d) (unit 1) (body_style 1) (exclude_from_sim no) '
            '(in_bom %s) (on_board %s) (in_pos_files %s) (dnp %s) (uuid %s)' % (
                q(lib), n(x), n(y), rot, 'yes' if board else 'no', 'yes' if board else 'no',
                'no' if dnp else 'yes', 'yes' if dnp else 'no', uid(ref))]
    rows.append(prop('Reference', ref, ref_at or (x + 2.54, y - 1.27), ref.startswith('#'), justify))
    rows.append(prop('Value', value, val_at or (x + 2.54, y + 1.27), False, justify))
    rows.append(prop('Footprint', footprint, (x, y), True))
    rows.append(prop('Datasheet', '', (x, y), True))
    for name, text in fields:
        rows.append(prop(name, text, (x, y), True))
    for number in pins[lib]:
        rows.append('\t\t(pin %s (uuid %s))' % (q(number), uid(ref + number)))
    rows.append('\t\t(instances (project "flag" (path "/%s" (reference %s) (unit 1))))\n\t)' % (ROOT, q(ref)))
    out.append('\n'.join(rows))


def pin(lib, x, y, number):
    """Where a pin of an unrotated symbol at (x, y) ends. Symbol y points up."""
    px, py = pins[lib][str(number)]
    return x + px, y - py


def label(name, at, side='right'):
    """A net label at a point. `side` is where its text goes."""
    angle, just = {'right': (0, 'left bottom'), 'left': (180, 'right bottom'),
                   'up': (90, 'left bottom'), 'down': (270, 'right bottom')}[side]
    out.append('\t(label %s (at %s %s %d) (effects (font (size 1.27 1.27)) (justify %s)) (uuid %s))' % (
        q(name), n(at[0]), n(at[1]), angle, just, uid('label')))


def wire(a, b):
    out.append('\t(wire (pts (xy %s %s) (xy %s %s)) (stroke (width 0) (type default)) (uuid %s))' % (
        n(a[0]), n(a[1]), n(b[0]), n(b[1]), uid('wire')))


def note(text, x, y):
    out.append('\t(text %s (exclude_from_sim no) (at %s %s 0) (effects (font (size 1.27 1.27)) '
               '(justify left bottom)) (uuid %s))' % (q(text).replace('\n', '\\n'), n(x), n(y), uid('text')))


# ---- power -----------------------------------------------------------------
BT, U1, J1 = (50.8, 76.2), (101.6, 76.2), (152.4, 76.2)
symbol('Device:Battery_Cell', 'BT1', 'CR2032', *BT, footprint=D.FP_BT,
       fields=[('Description', 'CR2032 clip, MYOUNG MY-2032-16'), ('LCSC', 'C2902340')],
       ref_at=(BT[0] + 3.81, BT[1] - 3.81), val_at=(BT[0] + 3.81, BT[1] - 1.27))
for k, (number, name, dy, rot) in enumerate(((1, 'VCC', -5.08, 0), (2, 'GND', 5.08, 180)), 1):
    p = pin('Device:Battery_Cell', *BT, number)
    far = (p[0], p[1] + dy)
    wire(p, far)
    wire(far, (far[0] - 5.08, far[1]))
    label(name, far, 'right')
    symbol('power:PWR_FLAG', '#FLG0%d' % k, 'PWR_FLAG', far[0] - 5.08, far[1], rot=rot, board=False,
           ref_at=(far[0] - 5.08, far[1] - 5.08), val_at=(far[0] - 5.08, far[1] + (5.08 if rot else -5.08)),
           justify='')
for ref, value, lcsc, text, x in (
        ('C1', '100nF', 'C14663', 'U1 decoupling capacitor, X7R, beside U1 pin 6 (VCC)', 66.04),
        ('C2', '4.7uF', 'C19666', 'Bulk capacitor on VCC, X5R 16V, per the PY32F002B datasheet '
                                  'power supply scheme (100 nF + 4.7 uF)', 78.74)):
    symbol('Device:C', ref, value, x, 76.2, footprint=D.FP_C, fields=[('Description', text), ('LCSC', lcsc)])
    label('VCC', pin('Device:C', x, 76.2, 1), 'up')
    label('GND', pin('Device:C', x, 76.2, 2), 'down')

# ---- MCU -------------------------------------------------------------------
symbol('tree:PY32F002BF15U', 'U1', 'PY32F002BF15U6TR', *U1, footprint=D.FP_U1,
       fields=[('Description', 'Puya PY32F002B, Cortex-M0+, 24KB flash, 3KB RAM, 18 GPIO, QFN-20 3x3mm'),
               ('LCSC', 'C7469099')],
       ref_at=(U1[0] - 10.16, U1[1] - 16.51), val_at=(U1[0] + 10.16, U1[1] - 16.51), justify='')
for number, name in D.U1_NETS.items():
    p = pin('tree:PY32F002BF15U', *U1, number)
    side = 'left' if p[0] < U1[0] - 5 else 'right' if p[0] > U1[0] + 5 else 'up' if p[1] < U1[1] else 'down'
    if name is None:
        out.append('\t(no_connect (at %s %s) (uuid %s))' % (n(p[0]), n(p[1]), uid('nc')))
    else:
        label(name, p, side)

# ---- programming pads ------------------------------------------------------
symbol('Connector_Generic:Conn_01x05', 'J1', 'SWD', *J1, footprint=D.FP_J1, dnp=True,
       fields=[('Description', 'SWD programming pads on the back: five surface pads on a 2x03 2.54 mm grid '
                               'with position 6 left out, for a spring-pin (pogo) clip. No holes, nothing '
                               'fitted. 1 GND, 2 VTref, 3 SWDIO, 4 SWCLK, 5 NRST')],
       ref_at=(J1[0], J1[1] - 8.89), val_at=(J1[0], J1[1] + 8.89), justify='')
for number, name in D.J1_NETS.items():
    label(name, pin('Connector_Generic:Conn_01x05', *J1, number), 'left')

# ---- wake switch -----------------------------------------------------------
SW = (152.4, 106.68)
symbol('tree:SW_Tilt', 'SW1', 'HX 1210-C30', *SW, footprint=D.FP_SW,
       fields=[('Description', 'SMD tilt switch, open when level, closes when tilted. Its land pattern '
                               'has not been checked against a datasheet'), ('LCSC', 'C52268871')],
       ref_at=(SW[0], SW[1] + 3.81), val_at=(SW[0], SW[1] + 6.35), justify='')
p1, p2 = pin('tree:SW_Tilt', *SW, 1), pin('tree:SW_Tilt', *SW, 2)
label('GND', p2, 'right')
RP = (p1[0], p1[1] - 3.81)                    # its lower pin lands on the switch's pin
symbol('Device:R', D.PULLUP_REF, D.PULLUP[0], *RP, footprint=D.FP_R,
       fields=[('Description', 'Pull-up for the wake switch. 10 Mohm so that a switch resting closed '
                               'costs 0.3 uA; the MCU pull-up (tens of kohm) stays off'),
               ('LCSC', D.PULLUP[1])])
assert pin('Device:R', *RP, 2) == p1
label('WAKE', p1, 'left')
label('VCC', pin('Device:R', *RP, 1), 'up')
note('Wake: SW1 pulls WAKE low when the keychain is tilted.\n'
     'The firmware wakes from Stop on either edge.', 139.7, 119.38)

# ---- LEDs ------------------------------------------------------------------
note('LEDs are active high: pin - 220 ohm - anode, cathode to ground. All are 1206 parts on the front, soldered by hand.\n'
     'They stand in ten columns and three rows, numbered column by column. Each column has a pin; the two yellow ones have a pin each.\n'
     'The firmware must limit how many are lit at once: the cell sags above about 10 mA.',
     40.64, 132.08)
for i, number in enumerate(sorted(D.LEDS)):
    name, colour = D.LEDS[number]
    part, lcsc = D.LED_PARTS[colour]
    x, y = 45.72 + 25.4 * (i % 10), 147.32 + 22.86 * (i // 10)
    symbol('Device:R', 'R%d' % number, D.LED_RESISTOR[0], x, y, footprint=D.FP_R,
           fields=[('Description', 'LED series resistor'), ('LCSC', D.LED_RESISTOR[1])])
    label(name, pin('Device:R', x, y, 1), 'up')
    led = (x - 3.81, y + 3.81)
    assert pin('tree:LED_ReversePolarity', *led, 1) == pin('Device:R', x, y, 2)
    symbol('tree:LED_ReversePolarity', 'D%d' % number, part, *led, footprint=D.FP_LED,
           fields=[('Description', '1206 LED, %s, hand soldered on the front. Symbol pin 1 and '
                                   'footprint pad 1 are the anode. Find the cathode mark on the part before '
                                   'soldering: its datasheet has not been read' % colour),
                   ('LCSC', lcsc), ('Color', colour.capitalize())],
           ref_at=(led[0], led[1] + 3.81), val_at=(led[0], led[1] + 6.35), justify='')
    label('GND', pin('tree:LED_ReversePolarity', *led, 2), 'left')

text = '''(kicad_sch
	(version 20260306)
	(generator "eeschema")
	(generator_version "10.0")
	(uuid %s)
	(paper "A4")
	(title_block
		(title "Portugal flag keychain")
		(comment 1 "Generated by tools/make_sch.py from tools/design.py")
	)
	(lib_symbols
		%s
	)
%s
	(sheet_instances
		(path "/"
			(page "1")
		)
	)
	(embedded_fonts no)
)
''' % (ROOT, '\n\t\t'.join(lib_text), '\n'.join(out))
path = os.path.join(PROJ, 'flag.kicad_sch')
with open(path, 'w', encoding='utf-8') as f:
    f.write(text)
print('wrote', path)
