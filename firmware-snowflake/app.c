/*
 * Button handling, on/off states and patterns for the snowflake ornament.
 * No hardware access: see app.h.
 *
 * The CPU has about 1000 cycles per frame, so everything done per frame is
 * small integer work: no division, no multiplication, no loops over time.
 */
#include "app.h"

/* Brightness level 0..LEVEL_MAX to PWM on-time out of 256, gamma 2.2.
 * The top is 128, so peak duty is capped at 50%. */
#define LEVEL_MAX 32
#define LEVEL_HALF 24 /* looks half as bright as LEVEL_MAX: 25% duty */
static const uint8_t gamma_table[LEVEL_MAX + 1] = {
    0,  1,  1,  1,  1,  2,  3,  5,  6,  8,  10,  12,  15,  18,  21,  24, 28,
    32, 36, 41, 46, 51, 56, 62, 68, 74, 81, 88,  95,  103, 111, 119, 128,
};

static uint8_t level[CH_COUNT];

static void set_all(uint8_t value)
{
    for (unsigned c = 0; c < CH_COUNT; c++)
        level[c] = value;
}

/* ---- Patterns --------------------------------------------------------- */

/* Each pattern sets level[] for frame number t. t wraps at 65536, so
 * pattern periods are powers of two. */

/* Rises 0..peak..0 over `period` frames; period is a power of two and
 * peak = period / 2. */
static uint32_t triangle(uint32_t t, uint32_t period)
{
    t &= period - 1;
    return t > period / 2 ? period - t : t;
}

/* Channels flash at random and fade out; mostly dark. */
static void pattern_twinkle(uint32_t t)
{
    static uint16_t lfsr = 0xACE1u;
    (void)t;

    for (unsigned c = 0; c < CH_COUNT; c++)
        level[c] = level[c] > 3 ? level[c] - 3 : 0;

    lfsr = (lfsr >> 1) ^ (-(lfsr & 1u) & 0xB400u);
    /* One frame in four draws a channel number 0..7, and five of those eight
     * are channels: a flash every 6 frames on average. */
    if ((lfsr & 0x3u) == 0) {
        unsigned c = (lfsr >> 8) & 7u;

        if (c < CH_COUNT)
            level[c] = LEVEL_MAX;
    }
}

/* A light runs down the snowflake: top, upper pair, lower pair, bottom. */
static void pattern_cascade(uint32_t t)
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

/* All fade up and down together, 4 s per breath. */
static void pattern_breathing(uint32_t t)
{
    set_all(triangle(t, 128) >> 1);
}

/* The upright arm (top and bottom) and the four slanted arms fade in turn. */
static void pattern_alternate(uint32_t t)
{
    uint8_t upright = triangle(t, 128) >> 1;

    set_all(LEVEL_MAX - upright);
    level[CH_TOP] = upright;
    level[CH_BOTTOM] = upright;
}

/* All on at half perceived brightness. */
static void pattern_steady(uint32_t t)
{
    (void)t;
    set_all(LEVEL_HALF);
}

static void (*const patterns[])(uint32_t t) = {
    pattern_twinkle,   pattern_cascade, pattern_breathing,
    pattern_alternate, pattern_steady,
};
#define PATTERN_COUNT (sizeof patterns / sizeof patterns[0])

/* ---- States ----------------------------------------------------------- */

/* Off: woken by a press, waiting to see whether it is a long one.
 * Playing: patterns run; a short press steps the pattern, a long press or
 *          the auto-off timeout turns off.
 * Releasing: turned off, waiting for the button to be let go. */
static enum { OFF, PLAYING, RELEASING } state;

/* The selected pattern survives turning off, as RAM is kept in Stop mode. */
static uint8_t pattern;
static uint32_t age;      /* frames since the last press, for auto-off */
static uint32_t t;        /* the pattern's frame number */
static uint32_t held;     /* frames the button has been down */
static bool ignore_press; /* still down from the long press that turned on */
static uint8_t released;

static void start_playing(void)
{
    state = PLAYING;
    age = 0;
    t = 0;
    held = 0;
    ignore_press = true;
    set_all(0);
}

bool app_frame(bool button_down)
{
    switch (state) {
    case OFF:
        if (!button_down) {
            held = 0;
            return false;
        }
        if (++held >= LONG_PRESS_FRAMES)
            start_playing();
        return true;

    case PLAYING:
        if (button_down) {
            if (!ignore_press && ++held >= LONG_PRESS_FRAMES)
                break;
        } else {
            if (held > 0) {
                if (++pattern >= PATTERN_COUNT)
                    pattern = 0;
                set_all(0);
                t = 0;
                age = 0;
            }
            held = 0;
            ignore_press = false;
        }
        if (age++ >= AUTO_OFF_FRAMES)
            break;
        patterns[pattern](t++ & 0xFFFFu);
        return true;

    case RELEASING:
        released = button_down ? 0 : released + 1;
        if (released < 2)
            return true;
        state = OFF;
        held = 0;
        return false;
    }

    /* Turning off. */
    set_all(0);
    state = RELEASING;
    released = 0;
    return true;
}

bool app_lit(void)
{
    return state == PLAYING;
}

uint32_t app_duty(unsigned channel)
{
    return gamma_table[level[channel]];
}

unsigned app_pattern(void)
{
    return pattern;
}

void app_start_on(void)
{
    start_playing();
}
