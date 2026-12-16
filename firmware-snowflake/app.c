/*
 * Audio filters and the mapping from sound to LED brightness for the
 * snowflake ornament. No hardware access: see app.h.
 *
 * The LEDs always show the same pattern, snow falling from the top arm to
 * the bottom one, dimly. Sound makes it brighter, and what counts is the
 * rhythm of the sound more than its loudness: a voice rises and falls four
 * or five times a second, once per syllable, and music has its beats, and
 * the snow brightens each time a band of frequencies gets louder and dims
 * again in a quarter of a second. A sound that just carries on adds a little.
 * How much brighter is relative to the loudest sound of the last few
 * seconds, so a quiet voice does as much as loud music.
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

/* The loudest any band has been lately, falling 3 dB a second. A band's
 * sound is measured down from here: 32 at the reference, 0 at 24 dB below.
 *
 * Voices and most music have far less in the high band than lower down, so
 * before the comparison the high band is counted as louder than it
 * measured; without that consonants would hardly show. */
static const uint8_t tilt[BAND_COUNT] = {[BAND_HIGH] = 6}; /* 9 dB */
static uint8_t reference;

static uint8_t shown[BAND_COUNT];   /* how loud the band's sound is, 0..32 */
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

/* The pattern is snow falling, and it runs whether or not there is sound: a
 * light comes in at the top arm and drifts down through the upper pair and
 * the lower pair to the bottom arm, leaving a trail that fades behind it.
 * Sound does not change the pattern, only how bright it is.
 *
 * Positions are in sixteenths of the distance from one row of arms to the
 * next, and a flake falls one of those per frame: half a second per row. */
#define ROW 16
#define RISE 8          /* an arm brightens over this distance as a flake arrives */
#define TRAIL 64        /* and fades over this distance behind it: 2 s */
#define DRIFT 4         /* one side of the lower pair leads the other by twice this */
#define END (3 * ROW + TRAIL)   /* where the bottom arm's trail has gone */

static struct {
    int8_t at;          /* -RISE..END; at END the flake is gone */
    bool left;          /* the lower left arm lights before the lower right */
} flake[2] = {{-RISE, false}, {END, false}};

/* A flake's light on an arm whose row is at `row`, 0..LEVEL_MAX. */
static unsigned flake_light(int at, int row)
{
    int d = at - row;

    if (d < -RISE || d >= TRAIL)
        return 0;
    return d < 0 ? LEVEL_MAX + 4 * d : LEVEL_MAX - d / 2;
}

static void snowfall(uint8_t pattern[CH_COUNT])
{
    static uint16_t lfsr = 0xACE1u;
    static uint8_t wait = 2 * ROW + 12;     /* frames until the next flake starts */

    lfsr = (lfsr >> 1) ^ (-(lfsr & 1u) & 0xB400u);
    /* A new flake every 2 to 3 s. One takes 3.75 s to fall and fade, so
     * there are one or two at a time and two slots are enough. */
    if (--wait == 0) {
        unsigned f = flake[0].at >= END ? 0 : 1;

        flake[f].at = -RISE;
        flake[f].left = lfsr & 0x100u;
        wait = 4 * ROW + (lfsr & 31u);
    }

    for (unsigned c = 0; c < CH_COUNT; c++)
        pattern[c] = 0;
    for (unsigned f = 0; f < 2; f++) {
        int at = flake[f].at;
        int drift = flake[f].left ? DRIFT : -DRIFT;
        const int row[CH_COUNT] = {
            [CH_TOP] = 0,
            [CH_UPPER] = ROW,
            [CH_LOWER_RIGHT] = 2 * ROW + drift,
            [CH_LOWER_LEFT] = 2 * ROW - drift,
            [CH_BOTTOM] = 3 * ROW,
        };

        if (at >= END)
            continue;
        for (unsigned c = 0; c < CH_COUNT; c++) {
            unsigned light = flake_light(at, row[c]);

            if (light > pattern[c])
                pattern[c] = light;
        }
        flake[f].at = at + 1;
    }
}

/* How bright the snowfall is, 0..LEVEL_MAX. In a quiet room it stays at
 * QUIET. Each syllable or beat (a band getting louder) takes it up, as far
 * as that sound is loud compared with the loudest of the last few seconds,
 * and it falls back in about a quarter of a second, so the snow pulses with
 * the rhythm of the voice. A sound that carries on holds it part of the way
 * up. */
#define QUIET QUIET_BRIGHTNESS
#define FADE 4      /* levels of `heard` per frame */
#define GLOW 20     /* a sound that carries on counts this far below its onset */
#define POP 4       /* and an onset this far above, if there is room */

static uint8_t heard;       /* the sound's share of the brightness, 0..32 */
static uint8_t brightness = LEVEL_MAX;

void app_frame(void)
{
    static uint32_t frame;
    uint8_t pattern[CH_COUNT];

    measure(frame);
    heard = heard > FADE ? heard - FADE : 0;
    for (unsigned b = 0; b < BAND_COUNT; b++) {
        unsigned to = !shown[b] ? 0 :
                      onset[b] ? shown[b] + POP :
                      shown[b] > GLOW ? shown[b] - GLOW : 0;

        if (to > LEVEL_MAX)
            to = LEVEL_MAX;
        if (to > heard)
            heard = to;
    }

    if (frame < BOOT_FRAMES) {
        /* Power-on: the first flake falls at full brightness, to show the
         * ornament is on. The amplifier is still settling, so what it hears
         * is not shown; the noise floors are already being learnt. */
        heard = LEVEL_MAX;
    }
    frame++;
    brightness = QUIET + ((LEVEL_MAX - QUIET) * heard + 16) / 32;

    snowfall(pattern);
    for (unsigned c = 0; c < CH_COUNT; c++)
        level[c] = (pattern[c] * brightness + 16) >> 5;
}

uint32_t app_duty(unsigned channel)
{
    return gamma_table[level[channel]];
}

unsigned app_loudness(unsigned b)
{
    return shown[b];
}

unsigned app_brightness(void)
{
    return brightness;
}
