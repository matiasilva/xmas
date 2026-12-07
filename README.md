# xmas

A wearable Christmas tree badge: six PWM-driven LEDs, a pattern button and a
PY32F002B microcontroller, powered by a CR2032.

## Layout

- `hardware/` - KiCad 10 project. Open `hardware/tree.kicad_pro`.
  - `tree.pretty/`, `tree.3dshapes/`, `tree.kicad_sym` - project footprints, 3D models and symbols
  - `checks/` - board checks; run `python3 hardware/checks/pad_check.py` and `python3 hardware/checks/led_sim.py`
- `hardware-v2/` - reverse-mount LED revision: parts on the back, LEDs shine through slots, no silkscreen. Open `hardware-v2/tree.kicad_pro`.
  - `tools/make_board.py` - regenerates `tree.kicad_pcb` from `hardware/` (overwrites manual board edits); run with KiCad's Python
  - `tools/check.sh` - KiCad DRC with schematic parity, plus copper plots
- `snowflake/` - snowflake ornament, 79 x 90 mm: same circuit with six blue reverse-mount LEDs (XL-3216UBC-FB), one per arm. Only the button is on the front. Open `snowflake/snowflake.kicad_pro`.
  - `tools/make_board.py` - regenerates `snowflake.kicad_pcb` (overwrites manual board edits), using `hardware-v2/tree.kicad_pcb` as its template; run with KiCad's Python
  - `tools/check.sh` - KiCad DRC with schematic parity, plus copper plots
  - `checks/pad_check.py` - checks pad nets against the datasheets
  - LEDs are active high (pin - resistor - anode, cathode on the ground pour), the opposite of the tree boards, and sit on different arms: D6 top, D4 upper right, D2 lower right, D3 bottom, D1 lower left, D5 upper left. The firmware does not support this yet.
  - The hole in the top arm takes the hanging thread.
- `firmware/` - bare-metal firmware. `make` builds it and `make flash` programs the board over SWD; the tools needed are listed at the top of `firmware/Makefile`. Requirements and status are in `firmware/TODO.md`.
