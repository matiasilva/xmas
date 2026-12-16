/*
 * Audio filters and the mapping from sound to LED brightness for the
 * snowflake ornament. No hardware access: see app.h.
 *
 * The CPU has 384 cycles per sample and no fast multiplier, so the per-sample
 * work is shifts and adds only. Everything else runs once per frame.
 */
#include "app.h"

/* Brightness level 0..LEVEL_MAX to PWM on-time out of PWM_PERIOD, gamma 2.2.
 * The top is DUTY_MAX. */
#define LEVEL_MAX 32
static const uint8_t gamma_table[LEVEL_MAX + 1] = {
    0,  1,  1,  1,  2,  3,  4,  6,  8,   10,  12,  15,  18,  22,  26,  30, 35,
    40, 45, 51, 57, 63, 70, 77, 85, 93,  101, 110, 119, 129, 139, 149, 160,
};

static uint8_t level[CH_COUNT];

/* ---- Per sample: split into three bands ---------------------------------- */

/* Samples are kept with 4 fraction bits, so the filters still move for
 * signals of a fraction of an ADC count. */
#define FRACTION 4

static struct {
    int32_t dc;                /* running mean, times 64 */
    int32_t b1, b2;            /* low-pass, two stages, about 1 kHz */
    int32_t a1, a2;            /* low-pass, two stages, about 250 Hz */
    int32_t mid_lp, high_lp;   /* second stages of the two high-passes */
    uint32_t sum[BAND_COUNT];  /* sum of each band's magnitude this frame */
    uint32_t count;
} filter;

/* The last complete frame's sums, written by app_sample(), read by
 * app_frame(). */
static uint32_t frame_sum[BAND_COUNT];

static uint32_t magnitude(int32_t v)
{
    return v < 0 ? -v : v;
}

bool app_sample(uint32_t adc)
{
    int32_t x = (int32_t)(adc << FRACTION);
    int32_t y, mid, high;

    /* Remove the resting level: a high-pass at about 20 Hz. It also follows
     * the small shifts that come from the LEDs loading the cell. */
    filter.dc += x - (filter.dc >> 6);
    y = x - (filter.dc >> 6);

    /* Every stage is one-pole, and each band edge has two of them: about
     * 12 dB per octave. High is what the 1 kHz low-pass removes, mid is
     * what the 250 Hz low-pass removes from the rest, low is what is left. */
    high = y - filter.b1;
    filter.b1 += high >> 1;
    filter.b2 += (filter.b1 - filter.b2) >> 1;
    filter.high_lp += (high - filter.high_lp) >> 1;
    high -= filter.high_lp;

    mid = filter.b2 - filter.a1;
    filter.a1 += mid >> 2;
    filter.a2 += (filter.a1 - filter.a2) >> 2;
    filter.mid_lp += (mid - filter.mid_lp) >> 2;
    mid -= filter.mid_lp;

    filter.sum[BAND_LOW] += magnitude(filter.a2);
    filter.sum[BAND_MID] += magnitude(mid);
    filter.sum[BAND_HIGH] += magnitude(high);

    if (++filter.count < SAMPLES_PER_FRAME)
        return false;
    for (unsigned b = 0; b < BAND_COUNT; b++) {
        frame_sum[b] = filter.sum[b];
        filter.sum[b] = 0;
    }
    filter.count = 0;
    return true;
}

/* ---- Per frame: loudness of each band ------------------------------------ */

/* A band's mean magnitude this frame is in units of 1/16 ADC count. Its
 * noise floor follows the quiet frames: it moves a quarter of the way down
 * to any quieter frame, and otherwise creeps up, doubling in about 11 s.
 * Moving only part of the way matters: background noise such as a fan
 * varies about threefold from frame to frame, and a floor that jumped to
 * the single quietest frame would sit far below most of them.
 *
 * A band only counts as sound when it is more than 2.5 times its floor.
 * So steady noise stays dark, and a steady tone fades out after a while. */
static uint32_t floor_level[BAND_COUNT];
static uint8_t loudness[BAND_COUNT];

/* Four levels per doubling: level 1 at 2 ADC counts above the gate, level 32
 * at about 450. */
#define QUIETEST 32u
static unsigned to_level(uint32_t above)
{
    unsigned octave = 0;
    unsigned value;

    if (above < QUIETEST)
        return 0;
    while (above >= 8) {
        above >>= 1;
        octave++;
    }
    /* `above` is now 4..7: the top bit and two bits of fraction. */
    value = 4 * octave + (above & 3u) - 11;
    return value > LEVEL_MAX ? LEVEL_MAX : value;
}

static void measure(uint32_t frame)
{
    for (unsigned b = 0; b < BAND_COUNT; b++) {
        uint32_t mean = frame_sum[b] >> 8;
        uint32_t gate;

        if (frame == 0)
            floor_level[b] = mean;
        else if (mean < floor_level[b])
            floor_level[b] -= (floor_level[b] - mean + 3) >> 2;
        else if ((frame & 7u) == 0)
            floor_level[b] += (floor_level[b] >> 6) + 1;
        gate = (5 * floor_level[b]) >> 1;
        loudness[b] = mean > gate ? to_level(mean - gate) : 0;
    }
}

/* ---- Per frame: LEDs ------------------------------------------------------ */

/* Rises 0..peak..0 over `period` frames; period is a power of two and
 * peak = period / 2. */
static uint32_t triangle(uint32_t t, uint32_t period)
{
    t &= period - 1;
    return t > period / 2 ? period - t : t;
}

/* Power-on: a light runs down the snowflake once, top to bottom. */
static void show_sweep(uint32_t t)
{
    static const uint8_t delay[CH_COUNT] = {
        [CH_TOP] = 0,          [CH_UPPER] = 12,  [CH_LOWER_RIGHT] = 24,
        [CH_LOWER_LEFT] = 24,  [CH_BOTTOM] = 36,
    };

    for (unsigned c = 0; c < CH_COUNT; c++) {
        /* Frames since or until this channel's peak, 0..32 */
        uint32_t d = 32u - triangle(t - delay[c], 64);
        uint32_t fall = d + d + d;

        level[c] = fall < LEVEL_MAX ? LEVEL_MAX - fall : 0;
    }
}

static void raise(unsigned channel, unsigned to)
{
    if (level[channel] < to)
        level[channel] = to;
}

/* Quiet room: one arm at a time glows dimly, about every 1.7 s, so the
 * ornament does not look switched off. */
#define IDLE_LEVEL 14
static void show_idle(void)
{
    static uint16_t lfsr = 0xACE1u;

    lfsr = (lfsr >> 1) ^ (-(lfsr & 1u) & 0xB400u);
    /* One frame in 32 draws a channel number 0..7, and five of those eight
     * are channels. */
    if ((lfsr & 0x1Fu) == 0) {
        unsigned c = (lfsr >> 8) & 7u;

        if (c < CH_COUNT)
            raise(c, IDLE_LEVEL);
    }
}

void app_frame(void)
{
    static uint32_t frame;
    static uint32_t quiet; /* frames since the last sound */
    unsigned loudest = 0;

    measure(frame);
    if (frame < BOOT_FRAMES) {
        /* The amplifier is still settling, so what it hears is not shown;
         * the noise floors are already being learnt. */
        show_sweep(frame++);
        return;
    }
    frame++;

    /* Each arm jumps up with its band and fades out over half a second. */
    for (unsigned c = 0; c < CH_COUNT; c++)
        level[c] = level[c] > 2 ? level[c] - 2 : 0;
    for (unsigned b = 0; b < BAND_COUNT; b++)
        if (loudness[b] > loudest)
            loudest = loudness[b];
    raise(CH_BOTTOM, loudness[BAND_LOW]);
    raise(CH_LOWER_LEFT, loudness[BAND_MID]);
    raise(CH_LOWER_RIGHT, loudness[BAND_MID]);
    raise(CH_UPPER, loudness[BAND_HIGH]);
    raise(CH_TOP, loudest);

    if (loudest > 0)
        quiet = 0;
    else if (quiet < IDLE_FRAMES)
        quiet++;
    else
        show_idle();
}

uint32_t app_duty(unsigned channel)
{
    return gamma_table[level[channel]];
}

unsigned app_loudness(unsigned band)
{
    return loudness[band];
}
