/* Host test for app.c: feeds it microphone samples the way main.c does, one
 * per PWM period, and checks what the LEDs do. Run with make test. */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>

#include "app.h"

#define SAMPLE_RATE 7812.5
#define REST 1000.0 /* the amplifier's resting level, in ADC counts */
#define IDLE_DUTY 26 /* the PWM on-time of the quiet-room glow */

static unsigned checks;

#define CHECK(what) \
    do { \
        checks++; \
        if (!(what)) { \
            printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #what); \
            exit(1); \
        } \
    } while (0)

static unsigned long sample_number;
static double rest = REST;
static double rumble;      /* amplitude of fan-like background noise, in ADC counts */
static unsigned peak_duty[CH_COUNT];     /* since the last reset_peaks() */
static unsigned peak_loudness[BAND_COUNT];

static void reset_peaks(void)
{
    for (unsigned c = 0; c < CH_COUNT; c++)
        peak_duty[c] = 0;
    for (unsigned b = 0; b < BAND_COUNT; b++)
        peak_loudness[b] = 0;
}

/* Background noise of about one ADC count, the same on every run. */
static double noise(void)
{
    static uint32_t seed = 12345;

    seed = seed * 1664525u + 1013904223u;
    return ((seed >> 16) & 0xFF) / 128.0 - 1.0;
}

/* Play `frames` frames of a sine wave of `amplitude` ADC counts. */
static void play(unsigned frames, double hz, double amplitude)
{
    for (unsigned long n = (unsigned long)frames * SAMPLES_PER_FRAME; n > 0; n--) {
        static double low;
        double v;

        low += 0.2 * (noise() - low); /* noise below about 300 Hz */
        v = rest + noise() + rumble * low +
                   amplitude * sin(2 * M_PI * hz * (double)sample_number++ / SAMPLE_RATE);
        uint32_t adc = v < 0 ? 0 : v > 4095 ? 4095 : (uint32_t)v;

        if (!app_sample(adc))
            continue;
        app_frame();
        for (unsigned c = 0; c < CH_COUNT; c++) {
            CHECK(app_duty(c) <= DUTY_MAX);
            if (app_duty(c) > peak_duty[c])
                peak_duty[c] = app_duty(c);
        }
        for (unsigned b = 0; b < BAND_COUNT; b++)
            if (app_loudness(b) > peak_loudness[b])
                peak_loudness[b] = app_loudness(b);
    }
}

static void silence(unsigned frames)
{
    play(frames, 0, 0);
}

static unsigned brightest(void)
{
    unsigned most = 0;

    for (unsigned c = 0; c < CH_COUNT; c++)
        if (peak_duty[c] > most)
            most = peak_duty[c];
    return most;
}

int main(void)
{
    unsigned quiet_tone, loud_tone;

    /* Power-on, in a quiet room: the sweep takes every arm to full
     * brightness once, whatever the microphone says. */
    silence(BOOT_FRAMES);
    for (unsigned c = 0; c < CH_COUNT; c++)
        CHECK(peak_duty[c] == DUTY_MAX);

    /* Quiet: nothing counts as sound, and the only light is the dim glow,
     * which shows up within a minute on every arm. */
    silence(FRAMES_PER_SECOND);
    reset_peaks();
    silence(60 * FRAMES_PER_SECOND);
    for (unsigned b = 0; b < BAND_COUNT; b++)
        CHECK(peak_loudness[b] == 0);
    for (unsigned c = 0; c < CH_COUNT; c++)
        CHECK(peak_duty[c] == IDLE_DUTY);

    /* A low tone lights the bottom arm more than the upper pair. */
    reset_peaks();
    play(8, 150, 100);
    CHECK(peak_loudness[BAND_LOW] >= 12);
    CHECK(peak_loudness[BAND_LOW] > peak_loudness[BAND_HIGH] + 8);
    CHECK(peak_duty[CH_BOTTOM] > peak_duty[CH_UPPER]);
    CHECK(peak_duty[CH_TOP] == peak_duty[CH_BOTTOM]); /* the top follows the loudest band */

    /* When the sound stops the arms fade out within half a second. */
    silence(FRAMES_PER_SECOND / 2 + 2);
    reset_peaks();
    silence(FRAMES_PER_SECOND);
    CHECK(brightest() == 0);

    /* A high tone lights the upper pair and not the bottom arm. */
    reset_peaks();
    play(8, 3000, 100);
    CHECK(peak_loudness[BAND_HIGH] >= 12);
    CHECK(peak_loudness[BAND_HIGH] > peak_loudness[BAND_LOW] + 8);
    CHECK(peak_duty[CH_UPPER] > peak_duty[CH_BOTTOM]);
    silence(2 * FRAMES_PER_SECOND);

    /* A tone in between lights the lower pair most, both sides alike. */
    reset_peaks();
    play(8, 500, 100);
    CHECK(peak_loudness[BAND_MID] > peak_loudness[BAND_LOW]);
    CHECK(peak_loudness[BAND_MID] > peak_loudness[BAND_HIGH]);
    CHECK(peak_duty[CH_LOWER_LEFT] == peak_duty[CH_LOWER_RIGHT]);
    CHECK(peak_duty[CH_LOWER_LEFT] > 0);
    silence(2 * FRAMES_PER_SECOND);

    /* Louder is brighter: ten times the amplitude is about 13 levels. */
    reset_peaks();
    play(8, 500, 10);
    quiet_tone = peak_loudness[BAND_MID];
    silence(2 * FRAMES_PER_SECOND);
    reset_peaks();
    play(8, 500, 100);
    loud_tone = peak_loudness[BAND_MID];
    CHECK(quiet_tone > 0 && loud_tone >= quiet_tone + 10);
    silence(2 * FRAMES_PER_SECOND);

    /* The LEDs loading the cell shifts the resting level by a few counts
     * from one frame to the next. That must not count as sound, or the
     * LEDs would keep themselves lit. */
    reset_peaks();
    for (unsigned n = 0; n < 40; n++) {
        rest = REST + (n & 1 ? 6 : 0);
        silence(3);
    }
    rest = REST;
    for (unsigned b = 0; b < BAND_COUNT; b++)
        CHECK(peak_loudness[b] == 0);
    silence(2 * FRAMES_PER_SECOND);

    /* Background noise like a fan's, which varies a lot from frame to frame,
     * is learnt within 20 s and then stays all but dark; a tone on top still shows. */
    rumble = 150;
    silence(20 * FRAMES_PER_SECOND);
    reset_peaks();
    silence(60 * FRAMES_PER_SECOND);
    for (unsigned b = 0; b < BAND_COUNT; b++)
        CHECK(peak_loudness[b] <= 2); /* the odd faint flicker, at most */
    reset_peaks();
    play(8, 500, 100);
    CHECK(peak_loudness[BAND_MID] >= 8);
    rumble = 0;
    silence(2 * FRAMES_PER_SECOND);

    /* A steady tone fades out as its band's noise floor rises to meet it,
     * and a louder sound on top of it still shows. */
    reset_peaks();
    play(8, 500, 30);
    loud_tone = peak_loudness[BAND_MID];
    play(90 * FRAMES_PER_SECOND, 500, 30);
    reset_peaks();
    play(FRAMES_PER_SECOND, 500, 30);
    CHECK(loud_tone > 0 && peak_loudness[BAND_MID] == 0);
    reset_peaks();
    play(8, 500, 300);
    CHECK(peak_loudness[BAND_MID] >= 12);

    /* Far too loud (clipping at both rails) is still within the duty cap:
     * play() checks that on every frame. */
    silence(2 * FRAMES_PER_SECOND);
    reset_peaks();
    play(FRAMES_PER_SECOND, 400, 5000);
    CHECK(brightest() == DUTY_MAX);

    printf("ok: %u checks\n", checks);
    return 0;
}
