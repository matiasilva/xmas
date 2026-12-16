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
- `snowflake/` - snowflake ornament, 79 x 90 mm: six blue reverse-mount LEDs (XL-3216UBC-FB), one per arm, a MEMS microphone (LMA2718B381-OA7, sound hole through the board) with an LMV321 amplifier into the MCU's ADC (PA6), and a slide switch in the cell's negative lead in place of the button. Every part is on the back. Datasheets are in `datasheets/`. Open `snowflake/snowflake.kicad_pro`.
  - `tools/make_board.py` - regenerates `snowflake.kicad_pcb` (overwrites manual board edits), using `hardware-v2/tree.kicad_pcb` as its template; run with KiCad's Python
  - `tools/check.sh` - KiCad DRC with schematic parity, plus copper plots
  - `checks/pad_check.py` - checks pad nets against the datasheets
  - `tools/render_glow.py` - Blender render of the lit LEDs through the board; usage is at the top of the file. The FR4 optics in it are estimates.
  - `tools/render_blink.py` - animates a demo blink program on that render and saves a GIF
  - `sim/` - simulator page: a 3D model of the board you can turn, with the LEDs lit by the snowflake firmware's own code, built as WebAssembly. Pick a demo sound (tone sweep, three tones, drum beat, Jingle Bells, speech-like babble, claps, fan noise, or this computer's microphone) and set its level in dB SPL; `sounds.js` makes the sounds and models the microphone, amplifier and ADC from their datasheets, unmeasured. The page shows what the ADC read, how loud the firmware found each band, and each LED's duty. Serve it with `python3 -m http.server --directory snowflake/sim` and open http://localhost:8000. The glow is worked out live on the GPU (`glow.js`: photons random-walk through the laminate round one LED, and a shader looks through the result along each view ray), with sliders for the FR4's scattering, its absorption and the ring size. Under the controls it gives a battery life estimate for the sound playing (`battery.js`: LED curve from the datasheet and a typical CR2032, not measured on the board). three.js r187 is copied into `sim/vendor/`.
  - `tools/build_sim.sh` - rebuilds the simulator's 3D model after a board change. After changing `firmware-snowflake/app.c`, run `make sim` there instead.
  - LEDs are active high (pin - resistor - anode, cathode on the ground pour), the opposite of the tree boards, and sit on different arms: D6 top, D4 upper right, D2 lower right, D3 bottom, D1 lower left, D5 upper left. Its firmware is `firmware-snowflake/`; the tree firmware does not fit it.
  - The hole in the top arm takes the hanging thread.
- `firmware/` - bare-metal firmware for the tree badge. `make` builds it and `make flash` programs the board over SWD; the tools needed are listed at the top of `firmware/Makefile`. Requirements and status are in `firmware/TODO.md`.
- `firmware-snowflake/` - firmware for the snowflake, separate from `firmware/` and sharing no files with it. The ornament follows sound: switching it on runs one sweep down the arms, then the bottom arm lights with low sounds (below about 300 Hz), the lower pair with the middle (300 to 900 Hz), the upper pair with high sounds, and the top arm with whichever is loudest. In a quiet room one arm at a time glows dimly. There is no button; the slide switch is the only control. The microphone is sampled 7812 times a second, once per LED PWM period and in the gap where no LED switches, so the LEDs' load on the cell does not read as sound. Same `make` targets as the tree, plus `make test` (feeds `app.c` test tones on this computer and checks the LEDs). Not yet run on a board: the sensitivity, the band edges and whether the LEDs disturb the microphone all need checking on hardware.
