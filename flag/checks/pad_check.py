#!/usr/bin/env python3
"""Datasheet-to-pad check for the flag board.

Compares what the datasheets and tools/design.py say with the net each pad
carries in flag.kicad_pcb.

    python3 checks/pad_check.py [path/to/flag.kicad_pcb]

Exit status is 1 if any check fails. Items that are only correct under a
stated assembly condition, or that rest on something nobody has checked, are
printed as CONDITION and do not fail the run.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'tools'))
from kicad_pcb import Board  # noqa: E402
import design as D  # noqa: E402

GND, VCC = '/GND', '/VCC'

# Puya PY32F002B datasheet V1.8, table 3-2, QFN20 column (PY32F002BF15U).
U1_PINS = {
    '1': 'PC0/NRST', '2': 'PC1/OSCIN', '3': 'PB7/OSCOUT', '4': 'VSS',
    '5': 'PB6/SWDIO', '6': 'VCC', '7': 'PB5', '8': 'PB4', '9': 'PB3',
    '10': 'PB2', '11': 'PB1', '12': 'PB0', '13': 'PA0', '14': 'PA1',
    '15': 'PA2/SWCLK', '16': 'PA3', '17': 'PA4', '18': 'PA5', '19': 'PA6',
    '20': 'PA7',
}
U1_FIXED = {'VSS': GND, 'VCC': VCC, 'PB6/SWDIO': '/SWDIO', 'PA2/SWCLK': '/SWCLK', 'PC0/NRST': '/NRST'}

board = Board(sys.argv[1] if len(sys.argv) > 1 else
              os.path.join(os.path.dirname(HERE), 'flag.kicad_pcb'))
failed = 0


def check(ok, text):
    global failed
    print('%-9s %s' % ('ok' if ok else 'FAIL', text))
    failed += not ok


def condition(text):
    print('%-9s %s' % ('CONDITION', text))


u1 = board['U1']
for pin, function in U1_PINS.items():
    name = D.U1_NETS[int(pin)]
    if name is None and function not in U1_FIXED:
        check(u1.net(pin).startswith('unconnected'), 'U1 pin %s (%s) is not used' % (pin, function))
        continue
    want = U1_FIXED.get(function, '/%s' % name)
    check(u1.net(pin) == want, 'U1 pin %s (%s) is on %s' % (pin, function, want))
check(u1.net('21') == GND, 'U1 exposed pad is on GND')
check(sorted(n for n in D.U1_NETS.values() if n and n[:3] in ('YEL', 'GRN', 'RED')) ==
      sorted(set(net for net, _ in D.LEDS.values())), 'every LED net has one U1 pin')

for number, (name, colour) in sorted(D.LEDS.items()):
    led, res = board['D%d' % number], board['R%d' % number]
    part, lcsc = D.LED_PARTS[colour]
    anode = led.net('1')
    check(led.net('2') == GND and anode not in (GND, VCC),
          'D%d: pad 2 (cathode) on GND, pad 1 (anode) driven' % number)
    check(sorted([res.net('1'), res.net('2')]) == sorted(['/' + name, anode]),
          'D%d: R%d sits between %s and its anode' % (number, number, name))
    check(led.value == part and led.props.get('LCSC') == lcsc, 'D%d is the %s part %s' % (number, colour, part))
condition('LED polarity: pad 1 of every LED footprint is the anode. It is on the left or the '
          'right, differing from column to column. Which end of each part is '
          'marked is not known here: read it off the part or its datasheet when soldering.')

j1 = board['J1']
for pin, name in D.J1_NETS.items():
    check(j1.net(pin) == '/' + name, 'J1 pad %d is %s' % (pin, name))

sw, pull = board['SW1'], board[D.PULLUP_REF]
check(sorted([sw.net('1'), sw.net('2')]) == sorted(['/WAKE', GND]), 'SW1 is between WAKE and GND')
check(sorted([pull.net('1'), pull.net('2')]) == sorted(['/WAKE', VCC]), '%s pulls WAKE up to VCC' % D.PULLUP_REF)
check(board['BT1'].net('1') == VCC and board['BT1'].net('2') == GND, 'BT1: clip on VCC, contact on GND')
for ref in ('C1', 'C2'):
    check(sorted([board[ref].net('1'), board[ref].net('2')]) == sorted([VCC, GND]), '%s is across the supply' % ref)
condition('SW1 land pattern: a guess for the HX 1210-C30 (two pads, 1.0 x 2.2 mm, 2.5 mm apart). '
          'Replace it from the datasheet before ordering.')
condition('%s (10 Mohm) has no LCSC part number yet.' % D.PULLUP_REF)
condition('BT1: the cell is meant to slide in from the right-hand edge of the front. Which side of the '
          'MY-2032-16 clip is open has not been checked against its drawing.')

print('\n%s' % ('FAILED: %d' % failed if failed else 'all checks passed'))
sys.exit(1 if failed else 0)
