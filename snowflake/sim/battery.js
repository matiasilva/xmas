// Battery life estimate for the snowflake: a CR2032 feeding 18 blue LEDs,
// each through 220 ohm from an MCU pin, the MCU, the microphone and its
// amplifier.
//
// Nothing here has been measured on the board. The LED curve is fitted to the
// XL-3216UBC-FB datasheet and the cell to typical CR2032 discharge curves;
// expect the hours to be right to within a factor of about 1.5 for a given
// LED forward voltage. That forward voltage matters more than anything else:
// the part is sold in bins from 2.6 to 3.4 V (at 20 mA) and the cell is 3 V.

export const SERIES = 220;          // R1..R6, ohms
export const PIN = 40;              // MCU pin driving high, ohms (assumed)
export const PER_PIN = 3;           // LEDs on each pin: an arm's three light together
// Everything but the LEDs, mA, whenever the switch is on. A guess: the MCU
// at 3 MHz, asleep between samples, with its ADC (0.3 to 0.5; the datasheet
// gives no figure for 3 MHz), plus 0.165 for the microphone and amplifier.
export const BASE_MA = 0.6;
export const PWM_PERIOD = 384;      // app.h
export const CAPACITY_MAH = 225;    // CR2032 to 2.0 V at a light load

// PWM channels in firmware order: how many LEDs each drives, and whether it
// is on at the start of the PWM period or at the end (main.c, leds_write).
// Peak duty is 160 of 384, so the two halves never overlap.
const CHANNEL_LEDS = [3, 6, 3, 3, 3];
const AT_START = [true, false, true, false, true];

// Forward voltage classes, as volts at 20 mA.
export const VF_TYPICAL = 3.0, VF_LOW = 2.8, VF_HIGH = 3.2;

// LED: V = V20 - Rs*20mA + n*Vt*ln(I/20mA) + Rs*I. Slope and series
// resistance read off the datasheet's volt-ampere curve.
const NVT = 0.078, RS = 8;
function ledVolts(ma, vf20) {
  return vf20 - RS * 0.02 + NVT * Math.log(ma / 20) + RS * ma / 1000;
}

// Cell: open-circuit voltage and internal resistance against the fraction
// of its capacity already used.
const CELL = [   // used, volts, ohms
  [0.00, 3.00, 15], [0.05, 2.95, 15], [0.50, 2.90, 20], [0.80, 2.80, 35],
  [0.90, 2.60, 50], [1.00, 2.00, 80],
];
export function cell(used) {
  const u = Math.min(1, Math.max(0, used));
  let i = 1;
  while (i < CELL.length - 1 && CELL[i][0] < u) i++;
  const [u0, v0, r0] = CELL[i - 1], [u1, v1, r1] = CELL[i];
  const f = (u - u0) / (u1 - u0);
  return { volts: v0 + f * (v1 - v0), ohms: r0 + f * (r1 - r0) };
}

// Current in each of n LEDs lit together, mA. They share the cell's
// resistance, so each one gets less the more are lit.
function ledCurrent(n, { volts, ohms }, vf20) {
  if (n === 0) return 0;
  const rail = volts - ohms * BASE_MA / 1000;
  const drop = ma => ledVolts(ma, vf20) + ma / 1000 * (SERIES + PER_PIN * PIN + n * ohms);
  if (drop(1e-6) >= rail) return 0;
  let lo = 1e-6, hi = 20;
  for (let k = 0; k < 40; k++) {
    const mid = Math.sqrt(lo * hi);
    if (drop(mid) < rail) lo = mid; else hi = mid;
  }
  return lo;
}

// Table of ledCurrent for 0..9 LEDs lit (the most in either half of the
// PWM period), for one state of the cell.
function table(state, vf20) {
  return Array.from({ length: 10 }, (_, n) => ledCurrent(n, state, vf20));
}

// Average LED current over one PWM period, mA, summed over all LEDs, for
// the firmware's five duties (each out of PWM_PERIOD).
function ledAverage(duties, each) {
  let total = 0;
  for (const start of [true, false]) {
    const on = [];
    duties.forEach((duty, channel) => {
      if (AT_START[channel] === start) for (let k = 0; k < CHANNEL_LEDS[channel]; k++) on.push(duty);
    });
    on.sort((a, b) => a - b);
    // while the shortest is still on all are lit, then one fewer, and so on
    let before = 0;
    on.forEach((duty, index) => {
      const lit = on.length - index;
      total += (duty - before) / PWM_PERIOD * lit * each[lit];
      before = duty;
    });
  }
  return total;
}

// What the cell supplies right now, mA.
export function drawNow(duties, used = 0, vf20 = VF_TYPICAL) {
  return BASE_MA + ledAverage(duties, table(cell(used), vf20));
}

// frames: a stretch of a pattern, as arrays of five duties.
// Returns the average current from a fresh cell, and the hours of light a
// cell gives: until the LEDs are down to half their fresh current (which
// looks clearly dimmer but still lit), and until they have all but gone out.
export function estimate(frames, vf20 = VF_TYPICAL) {
  const average = used => {
    const each = table(cell(used), vf20);
    let sum = 0;
    for (const duties of frames) sum += ledAverage(duties, each);
    return sum / frames.length;
  };
  const fresh = average(0);
  if (fresh < 1e-4) return { ma: BASE_MA + fresh, toHalf: 0, toDark: 0, lights: false };
  const STEPS = 200;
  let hours = 0, toHalf = null, toDark = null;
  for (let step = 0; step < STEPS && toDark === null; step++) {
    const leds = average((step + 0.5) / STEPS);
    if (toHalf === null && leds < fresh / 2) toHalf = hours;
    if (leds < fresh / 10) { toDark = hours; break; }
    hours += CAPACITY_MAH / STEPS / (BASE_MA + leds);
  }
  return { ma: BASE_MA + fresh, toHalf: toHalf ?? hours, toDark: toDark ?? hours, lights: true };
}
