// Demo sounds for the simulator, and a model of what the firmware's ADC sees
// of them: microphone, amplifier, then one 12-bit sample per PWM period.
//
// Every sound is made here from sine waves and noise, so the page needs no
// audio files. Each is a loop at RATE samples a second with its peak at 1.
//
// Nothing in the microphone model has been measured on the board. The
// sensitivity is the microphone's datasheet figure, the gain and corner are
// from the schematic, and the resting level is a guess.

export const RATE = 48000;          // of the demo sounds, Hz
export const ADC_RATE = 7812.5;     // firmware: 3 MHz / 384
export const REST = 1365;           // ADC counts at rest: about 1.0 V of 3.0 V (assumed)

// ADC counts of peak signal for a sound whose peak is `db` dB SPL.
// LMA2718B381: -38 dBV for 94 dB SPL, so 12.6 mV rms; times the amplifier's
// 148; 4096 counts for 3.0 V.
const COUNTS_AT_94_DB = 0.0126 * Math.SQRT2 * 148 * 4096 / 3.0;
export function countsFor(db) {
  return COUNTS_AT_94_DB * Math.pow(10, (db - 94) / 20);
}

// ---- building blocks -------------------------------------------------------
function noiseSource(seed) {
  let s = seed >>> 0;
  return () => {
    s = (Math.imul(s, 1664525) + 1013904223) >>> 0;
    return s / 2147483648 - 1;
  };
}

function buffer(seconds) {
  return new Float32Array(Math.round(seconds * RATE));
}

// Add fn(t) to out from `at` seconds for `seconds`; t counts from the start
// of the note. Notes that run past the end wrap round, as the sound loops.
function add(out, at, seconds, fn) {
  const first = Math.round(at * RATE), count = Math.round(seconds * RATE);
  for (let k = 0; k < count; k++) out[(first + k) % out.length] += fn(k / RATE);
}

const TAU = 2 * Math.PI;
const fade = (t, length, edge) => Math.min(1, t / edge, (length - t) / edge);

function tone(out, at, seconds, hz, level = 1) {
  add(out, at, seconds, t => level * fade(t, seconds, 0.01) * Math.sin(TAU * hz * t));
}

// Noise with the low end removed, twice: hiss.
function hiss(out, at, seconds, level, decay, random) {
  let a = 0, b = 0;
  add(out, at, seconds, t => {
    const n = random(), d = n - a, e = d - b;
    a = n; b = d;
    return level * 0.5 * e * Math.exp(-t / decay) * Math.min(1, t / 0.002);
  });
}

function normalise(out, peakLevel = 1) {
  let peak = 0;
  for (const v of out) peak = Math.max(peak, Math.abs(v));
  if (peak > 0) for (let i = 0; i < out.length; i++) out[i] *= peakLevel / peak;
  return out;
}

// ---- the sounds ------------------------------------------------------------
function sweep() {
  const out = buffer(9), seconds = 8, from = 80, to = 3500;
  let phase = 0;
  add(out, 0, seconds, t => {
    phase += TAU * from * Math.pow(to / from, t / seconds) / RATE;
    return fade(t, seconds, 0.02) * Math.sin(phase);
  });
  return out;
}

function threeTones() {
  const out = buffer(6);
  tone(out, 0, 1, 150);
  tone(out, 2, 1, 500);
  tone(out, 4, 1, 3000);
  return out;
}

function drums() {
  const beat = 0.5, out = buffer(8 * beat), random = noiseSource(7);
  for (let b = 0; b < 8; b++) {
    const at = b * beat;
    if (b % 2 === 0 || b === 5) {                     // kick: a sine falling from 110 to 45 Hz
      let phase = 0;
      add(out, b === 5 ? at + beat / 2 : at, 0.4, t => {
        phase += TAU * (45 + 65 * Math.exp(-t / 0.05)) / RATE;
        return Math.sin(phase) * Math.exp(-t / 0.12);
      });
    } else {                                          // snare: a thud and a burst of noise
      add(out, at, 0.3, t => 0.5 * Math.sin(TAU * 190 * t) * Math.exp(-t / 0.05)
        + 0.5 * random() * Math.exp(-t / 0.06));
    }
    hiss(out, at, 0.1, 0.9, 0.03, random);           // hi-hat on every half beat
    hiss(out, at + beat / 2, 0.1, 0.6, 0.03, random);
  }
  return out;
}

// The chorus of Jingle Bells (James Pierpont, 1857): bells for the tune, a
// bass note twice a bar and sleigh bells on the beat.
function jingleBells() {
  const C5 = 523.25, D5 = 587.33, E5 = 659.26, F5 = 698.46, G5 = 783.99;
  const C3 = 130.81, D3 = 146.83, F3 = 174.61, G2 = 98.0;
  const tune = [
    [E5, 1], [E5, 1], [E5, 2], [E5, 1], [E5, 1], [E5, 2],
    [E5, 1], [G5, 1], [C5, 1.5], [D5, 0.5], [E5, 4],
    [F5, 1], [F5, 1], [F5, 1.5], [F5, 0.5], [F5, 1], [E5, 1], [E5, 1], [E5, 0.5], [E5, 0.5],
    [E5, 1], [D5, 1], [D5, 1], [E5, 1], [D5, 2], [G5, 2],
  ];
  const bass = [C3, C3, C3, C3, F3, C3, D3, G2];
  const beat = 0.36, out = buffer(32 * beat), random = noiseSource(3);
  let at = 0;
  for (const [hz, beats] of tune) {
    add(out, at, 1.2, t => Math.min(1, t / 0.004) * Math.exp(-t / 0.3)
      * (Math.sin(TAU * hz * t) + 0.4 * Math.sin(TAU * 2 * hz * t) + 0.2 * Math.sin(TAU * 3 * hz * t)));
    at += beats * beat;
  }
  bass.forEach((hz, bar) => {
    for (const half of [0, 2])
      add(out, (bar * 4 + half) * beat, 0.7, t => 0.9 * Math.min(1, t / 0.01) * Math.exp(-t / 0.3)
        * (Math.sin(TAU * hz * t) + 0.3 * Math.sin(TAU * 2 * hz * t)));
  });
  for (let b = 0; b < 32; b++) hiss(out, b * beat, 0.12, 0.3, 0.03, random);
  return out;
}

// Something with the rhythm and spectrum of speech: a buzz at the voice's
// pitch through three resonances per vowel, in syllables, with the odd "s".
function speech() {
  const VOWELS = {
    a: [730, 1090, 2440], i: [270, 2290, 3010], u: [300, 870, 2240],
    e: [530, 1840, 2480], o: [570, 840, 2410],
  };
  // vowel, seconds, pitch, pause after, "s" before
  const words = [
    ['e', 0.16, 125, 0.03], ['o', 0.22, 118, 0.10], ['i', 0.14, 135, 0.02, true],
    ['a', 0.26, 122, 0.05], ['u', 0.18, 110, 0.45], ['a', 0.20, 130, 0.03],
    ['i', 0.15, 140, 0.03, true], ['o', 0.24, 120, 0.04], ['e', 0.18, 114, 0.02],
    ['a', 0.30, 105, 0.80], ['o', 0.20, 128, 0.04], ['e', 0.16, 134, 0.03, true],
    ['u', 0.22, 116, 0.03], ['a', 0.28, 108, 0.90],
  ];
  const total = words.reduce((sum, w) => sum + w[1] + w[3] + (w[4] ? 0.09 : 0), 0);
  const out = buffer(total), random = noiseSource(11);
  let at = 0;
  for (const [vowel, seconds, pitch, pause, s] of words) {
    if (s) { hiss(out, at, 0.09, 0.25, 0.05, random); at += 0.09; }
    const resonators = VOWELS[vowel].map((hz, k) => {
      const r = Math.exp(-Math.PI * (70 + 40 * k) / RATE);
      return { b1: 2 * r * Math.cos(TAU * hz / RATE), b2: -r * r, y1: 0, y2: 0, gain: [1, 0.5, 0.25][k] };
    });
    let next = 0;
    add(out, at, seconds + 0.05, t => {
      let x = 0;
      if (t < seconds && t >= next) {              // one pulse of the buzz; pitch falls a little
        x = fade(t, seconds, 0.03);
        next += 1 / (pitch * (1 - 0.15 * t / seconds));
      }
      let sum = 0;
      for (const f of resonators) {
        const y = x + f.b1 * f.y1 + f.b2 * f.y2;
        f.y2 = f.y1; f.y1 = y;
        sum += f.gain * y;
      }
      return sum;
    });
    at += seconds + pause;
  }
  return out;
}

function claps() {
  const out = buffer(4), random = noiseSource(5);
  for (const at of [0.3, 0.9, 1.5, 2.6]) {
    let low = 0;
    add(out, at, 0.25, t => {
      const n = random();
      low += 0.3 * (n - low);                       // most of a clap is around 1 to 3 kHz
      return (n - low) * (Math.exp(-t / 0.012) + 0.2 * Math.exp(-t / 0.08));
    });
  }
  return out;
}

// A fan or a heater: steady noise, strongest at the low end.
function fan() {
  const out = buffer(8), random = noiseSource(9);
  let low = 0, lower = 0;
  for (let i = 0; i < out.length; i++) {
    low += 0.05 * (random() - low);
    lower += 0.005 * (random() - lower);
    out[i] = low + 3 * lower + 0.2 * Math.sin(TAU * 100 * i / RATE);
  }
  // The loop's ends do not meet, so fade across them.
  const edge = RATE / 10;
  for (let i = 0; i < edge; i++) { out[i] *= i / edge; out[out.length - 1 - i] *= i / edge; }
  return out;
}

export const SOUNDS = [
  { id: 'quiet', name: 'Quiet room', about: 'no sound: after 3 s one arm at a time glows dimly' },
  { id: 'sweep', name: 'Tone sweep, 80 Hz to 3.5 kHz', make: sweep,
    about: 'a steady sound only glows: the glow climbs from the bottom arm to the upper pair' },
  { id: 'tones', name: 'Three tones: 150, 500, 3000 Hz', make: threeTones,
    about: 'each tone flashes its arm and the top one as it starts, then glows' },
  { id: 'drums', name: 'Drum beat', make: drums,
    about: 'kick flashes the bottom arm, hi-hat the upper pair, snare everything' },
  { id: 'jingle', name: 'Jingle Bells', make: jingleBells,
    about: 'a flash per note: bass on the bottom arm, tune on the lower pair, sleigh bells on the upper pair' },
  { id: 'speech', name: 'Speech-like babble', make: speech,
    about: 'a flash per syllable, about four a second' },
  { id: 'claps', name: 'Hand claps', make: claps, about: 'short and sharp: the upper pair and the top arm' },
  { id: 'fan', name: 'Fan noise, steady', make: fan,
    about: 'background rumble: learnt in a few seconds, then dark' },
  { id: 'mic', name: 'This computer\'s microphone', about: 'live: talk, clap or play music' },
];

const made = new Map();
export function soundBuffer(id) {
  const sound = SOUNDS.find(s => s.id === id);
  if (!sound || !sound.make) return null;
  if (!made.has(id)) made.set(id, normalise(sound.make()));
  return made.get(id);
}

// ---- microphone, amplifier and ADC ---------------------------------------
// Takes sound at inputRate and hands back ADC samples at ADC_RATE.
//   - amplifier: gain 1 at DC, full gain above 106 Hz (R7 and C6), falling
//     off above about 6.8 kHz (the op-amp's 1 MHz over a gain of 148);
//   - nothing removes what is above half the sample rate, on the board or
//     here, so tones above 3.9 kHz fold back down as they will on the board;
//   - a count or so of noise, and clipping at the supply rails.
// Not modelled: the LEDs pulling the supply, and with it the ADC's
// reference, down while they are lit.
export class Microphone {
  constructor(inputRate) {
    this.step = ADC_RATE / inputRate;
    this.highPass = Math.exp(-TAU * 106 / inputRate);
    this.lowPass = 1 - Math.exp(-TAU * 6800 / inputRate);
    this.random = noiseSource(1);
    this.before = 0; this.high = 0; this.out = 0; this.phase = 0;
  }

  // samples[from..to) are in units where 1 is `counts` ADC counts.
  feed(samples, from, to, counts, onSample) {
    for (let i = from; i < to; i++) {
      const x = samples ? samples[i] : 0;
      this.high = this.highPass * (this.high + x - this.before);
      this.before = x;
      const last = this.out;
      this.out += this.lowPass * (this.high - this.out);
      this.phase += this.step;
      if (this.phase < 1) continue;
      this.phase -= 1;
      // the ADC sampled between this input sample and the one before
      const at = this.out - (this.out - last) * this.phase / this.step;
      const adc = Math.round(REST + counts * at + this.random());
      onSample(adc < 0 ? 0 : adc > 4095 ? 4095 : adc);
    }
  }
}
