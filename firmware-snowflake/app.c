/*
 * Audio filters and the mapping from sound to LED brightness for the
 * snowflake ornament. No hardware access: see app.h.
 *
 * What the LEDs show is the rhythm of the sound more than its loudness. A
 * voice rises and falls four or five times a second, once per syllable, and
 * music has its beats; an arm flashes when its band of frequencies gets
 * louder and fades in about 0.15 s. A sound that just carries on leaves a
 * low glow. Brightness is relative to the loudest sound of the last few
 * seconds, so a quiet voice lights the arms as fully as loud music does.
 *
 * The CPU has 384 cycles per sample and no fast multiplier, so the per-sample
 * work is shifts and adds only. Everything else runs once per frame, on
 * levels kept in logarithmic units.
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
    int32_t b1, b2;            /* low-pass, two stages, about 1.5 kHz */
    int32_t a1, a2;            /* low-pass, two stages, about 300 Hz */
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
    int32_t y, d, mid, high;

    /* Remove the resting level: a high-pass at about 20 Hz. It also follows
     * the small shifts that come from the LEDs loading the cell. */
    filter.dc += x - (filter.dc >> 6);
    y = x - (filter.dc >> 6);

    /* Every stage is one-pole, and each band edge has two of them: about
     * 12 dB per octave. High is what the upper low-pass removes, mid is
     * what the lower low-pass removes from the rest, low is what is left. */
    high = y - filter.b1;
    filter.b1 += high - (high >> 2);
    d = filter.b1 - filter.b2;
    filter.b2 += d - (d >> 2);
    d = high - filter.high_lp;
    filter.high_lp += d - (d >> 2);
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

/* ---- Per frame: how loud each band is, and whether it just got louder ---- */

/* Loudness in steps of a quarter of a doubling (1.5 dB): 0 for a mean of a
 * quarter of an ADC count or less, 4 more for each doubling above that. */
static unsigned log_level(uint32_t mean)
{
    unsigned octave = 0;

    if (mean < 4)
        return 0;
    while (mean >= 8) {
        mean >>= 1;
        octave++;
    }
    return 4 * octave + (mean & 3u);
}

static struct {
    /* The background: it moves a quarter of the way down to any quieter
     * frame and otherwise creeps up, doubling in 8 s. Moving only part of
     * the way matters: noise such as a fan's varies about threefold from
     * frame to frame, and a floor at the single quietest frame would sit
     * far below most of them. */
    uint8_t floor;
    /* Where the band has been lately. It follows a rise half way per frame
     * and a fall a quarter of the way, so a syllable or a beat stands above
     * it for a frame or two and a steady sound does not. */
    uint8_t recent;
} band[BAND_COUNT];

#define GATE 6u     /* a band counts as sound this far above its floor: 2.8 times */
#define ONSET 3u    /* and as getting louder this far above `recent`: 1.7 times */

/* The loudest any band has been lately, falling 3 dB a second. Brightness is
 * measured down from here: full at the reference, dark 24 dB below it.
 *
 * Voices and most music have far less in the high band than lower down, so
 * before the comparison the high band is counted as TILT louder than it
 * measured; without that the upper arms would rarely light. */
static const uint8_t tilt[BAND_COUNT] = {[BAND_HIGH] = 6}; /* 9 dB */
static uint8_t reference;

static uint8_t shown[BAND_COUNT];   /* brightness for the band's sound, 0..32 */
static bool onset[BAND_COUNT];

static void measure(uint32_t frame)
{
    unsigned loud[BAND_COUNT], above[BAND_COUNT];

    if ((frame & 15u) == 0 && reference > 0)
        reference--;
    for (unsigned b = 0; b < BAND_COUNT; b++) {
        static uint32_t before;
        uint32_t sum = frame_sum[b];
        unsigned now, gate;

        /* The low band has few cycles in a frame, so its level jumps about
         * from one frame to the next even for steady noise: average two. */
        if (b == BAND_LOW) {
            sum = (sum + before) >> 1;
            before = frame_sum[b];
        }
        now = log_level(sum >> 8);

        if (frame == 0)
            band[b].floor = now;
        else if (now < band[b].floor)
            band[b].floor -= (band[b].floor - now + 3) >> 2;
        else if ((frame & 63u) == 0)
            band[b].floor++;
        gate = band[b].floor + GATE;

        onset[b] = now > gate && now >= band[b].recent + ONSET;
        if (now > band[b].recent)
            band[b].recent += (now - band[b].recent + 1) >> 1;
        else
            band[b].recent -= (band[b].recent - now + 3) >> 2;

        above[b] = now > gate ? now - gate : 0;
        loud[b] = above[b] ? now + tilt[b] : 0;
        if (loud[b] > reference)
            reference = loud[b];
    }
    for (unsigned b = 0; b < BAND_COUNT; b++) {
        unsigned below = 2 * (reference - loud[b]);
        unsigned bright = below < LEVEL_MAX ? LEVEL_MAX - below : 0;
        /* Near its floor a band cannot be trusted with full brightness,
         * however quiet everything else is. */
        unsigned trust = 3 * above[b];

        shown[b] = bright < trust ? bright : trust;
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
    if (to > LEVEL_MAX)
        to = LEVEL_MAX;
    if (level[channel] < to)
        level[channel] = to;
}

/* Quiet room: one arm at a time (or the upper pair, which is one channel)
 * glows dimly, about every 1.7 s, so the ornament does not look switched
 * off. */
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

#define FADE 4      /* levels per frame: a flash is down to an eighth in 0.15 s */
#define GLOW 12     /* a sound that carries on shows this far below its flash */
#define POP 4       /* and a flash this far above, if there is room */

void app_frame(void)
{
    static const uint8_t first[BAND_COUNT] = {
        [BAND_LOW] = CH_BOTTOM, [BAND_MID] = CH_LOWER_RIGHT, [BAND_HIGH] = CH_UPPER,
    };
    static uint32_t frame;
    static uint32_t quiet; /* frames since the last sound */
    bool sound = false;

    measure(frame);
    if (frame < BOOT_FRAMES) {
        /* The amplifier is still settling, so what it hears is not shown;
         * the noise floors are already being learnt. */
        show_sweep(frame++);
        return;
    }
    frame++;

    for (unsigned c = 0; c < CH_COUNT; c++)
        level[c] = level[c] > FADE ? level[c] - FADE : 0;
    for (unsigned b = 0; b < BAND_COUNT; b++) {
        unsigned to;

        if (shown[b] == 0)
            continue;
        sound = true;
        to = onset[b] ? shown[b] + POP : shown[b] > GLOW ? shown[b] - GLOW : 0;
        raise(first[b], to);
        if (b == BAND_MID)
            raise(CH_LOWER_LEFT, to);
        /* The top arm follows every syllable and beat, whichever band it
         * is in, and none of the glow. */
        if (onset[b])
            raise(CH_TOP, to);
    }

    if (sound)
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

unsigned app_loudness(unsigned b)
{
    return shown[b];
}
