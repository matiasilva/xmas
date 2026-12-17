"""What the flag board is made of: the one table both generators read.

make_sch.py draws flag.kicad_sch from it and make_board.py checks the board
against the netlist of that schematic, so a change here reaches both.

The board is a bar with three rows of ten LEDs, less the middle one at the
left-hand end, where the hole for the key ring is. The first four columns are
green and the last six red, so the line between them is 2/5 of the way
along, as on the flag. The two LEDs either side of that line in the middle
row are yellow.

A wave can run along the bar from left to right: every column has a pin of
its own (GRN1-GRN4, RED1-RED6), and each yellow LED has one too.

The MCU pin given to each net is chosen for the routing, not the other way
round. Seen from the front U1's pins run clockwise: 1-5 along the top, 6-10
down the right, 11-15 along the bottom, 16-20 up the left.
"""

# U1 pin -> net. Pins 1, 4, 5, 6 and 15 are fixed by the part. None: not used.
U1_NETS = {
    1: 'NRST', 2: None, 3: 'YEL1', 4: 'GND', 5: 'SWDIO',
    6: 'VCC', 7: 'RED4', 8: 'RED1', 9: None, 10: 'YEL2',
    11: 'RED6', 12: 'RED2', 13: 'RED5', 14: 'RED3', 15: 'SWCLK',
    16: 'GRN1', 17: 'GRN2', 18: 'GRN3', 19: 'GRN4', 20: 'WAKE',
    21: 'GND',
}

# LED number -> (net, colour). LED n has series resistor R n. All LEDs are on
# the front, numbered column by column from the left, top to bottom in each.
# GRID gives each one's (column, row).
COLUMNS, ROWS = 10, 3
GRID, LEDS = {}, {}
_yellow = {(3, 1): 'YEL1', (4, 1): 'YEL2'}
_column = ('GRN1', 'GRN2', 'GRN3', 'GRN4', 'RED1', 'RED2', 'RED3', 'RED4', 'RED5', 'RED6')
for _col in range(COLUMNS):
    for _row in range(ROWS):
        if (_col, _row) == (0, 1):                 # the key ring's hole
            continue
        _n = len(LEDS) + 1
        GRID[_n] = (_col, _row)
        if (_col, _row) in _yellow:
            LEDS[_n] = (_yellow[(_col, _row)], 'yellow')
        else:
            LEDS[_n] = (_column[_col], 'green' if _col < 4 else 'red')

# colour -> (part, LCSC number). Ordinary top-emitting 1206 parts, hand
# soldered on the front.
LED_PARTS = {
    'yellow': ('XL-3216UYC', 'C965824'),
    'green': ('XL-3216SYGC', 'C965826'),         # yellow-green, 570 nm: lights down to about 2 V
    'red': ('XL-3216SURC', 'C965822'),
}
LED_RESISTOR = ('220', 'C22962')
PULLUP_REF = 'R%d' % (len(LEDS) + 1)
PULLUP = ('10M', '')                              # no LCSC part chosen yet

J1_NETS = {1: 'GND', 2: 'VCC', 3: 'SWDIO', 4: 'SWCLK', 5: 'NRST'}

FP_LED = 'tree:LED_1206_HandSolder_AnodePad1'
FP_R = 'tree:R_0603_1608Metric'
FP_C = 'tree:C_0603_1608Metric'
FP_U1 = 'tree:UQFN-20-1EP_3x3mm_P0.4mm_EP1.7x1.7mm'
FP_BT = 'tree:BatteryClip_MYOUNG_MY-2032-16'
FP_J1 = 'tree:PogoPads_2x03_P2.54mm_NoPin6'
FP_SW = 'tree:SW_Tilt_HX-1210-C30_UNVERIFIED'
