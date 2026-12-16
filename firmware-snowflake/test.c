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
/* The LEDs pull the cell's voltage down, and with it the ADC's reference, so
 * the resting level reads higher while they are lit: by this many counts
 * with every LED at full brightness. */
static double sag;
static double sagging;     /* the shift right now */
static unsigned peak_duty[CH_COUNT];     /* since the last reset_peaks() */
static unsigned peak_loudness[BAND_COUNT];
static unsigned flashes[CH_COUNT];       /* times a channel's duty jumped up */
static unsigned last_duty[CH_COUNT];

static void reset_peaks(void)
{
    for (unsigned c = 0; c < CH_COUNT; c++)
        peak_duty[c] = flashes[c] = 0;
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
        v = rest + sagging + noise() + rumble * low +
                   amplitude * sin(2 * M_PI * hz * (double)sample_number++ / SAMPLE_RATE);
        uint32_t adc = v < 0 ? 0 : v > 4095 ? 4095 : (uint32_t)v;

        if (!app_sample(adc))
            continue;
        app_frame();
        for (unsigned c = 0; c < CH_COUNT; c++) {
            CHECK(app_duty(c) <= DUTY_MAX);
            if (app_duty(c) > peak_duty[c])
                peak_duty[c] = app_duty(c);
            if (app_duty(c) > last_duty[c] + 40)
                flashes[c]++;
            last_duty[c] = app_duty(c);
        }
        {
            static const unsigned leds[CH_COUNT] = {[CH_UPPER] = 6, 3, 3, 3};
            double load = 0;

            for (unsigned c = 0; c < CH_COUNT; c++)
                load += (leds[c] ? leds[c] : 3) * app_duty(c);
            sagging = sag * load / (18.0 * DUTY_MAX);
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
    unsigned glow;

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

    /* A low tone flashes the bottom arm and the top one, which follows every
     * onset, and leaves the upper pair dark. */
    reset_peaks();
    play(8, 150, 100);
    CHECK(peak_duty[CH_BOTTOM] == DUTY_MAX);
    CHECK(peak_duty[CH_TOP] == DUTY_MAX);
    CHECK(peak_duty[CH_UPPER] < DUTY_MAX / 4);

    /* When the sound stops the arms are dark within a third of a second. */
    silence(FRAMES_PER_SECOND / 3);
    reset_peaks();
    silence(FRAMES_PER_SECOND);
    CHECK(brightest() == 0);
    silence(10 * FRAMES_PER_SECOND);

    /* A high tone flashes the upper pair and not the bottom arm. */
    reset_peaks();
    play(8, 3000, 100);
    CHECK(peak_duty[CH_UPPER] == DUTY_MAX);
    CHECK(peak_duty[CH_BOTTOM] < DUTY_MAX / 4);
    silence(10 * FRAMES_PER_SECOND);

    /* A tone in between flashes the lower pair, both sides alike. */
    reset_peaks();
    play(8, 500, 100);
    CHECK(peak_duty[CH_LOWER_LEFT] == DUTY_MAX);
    CHECK(peak_duty[CH_LOWER_LEFT] == peak_duty[CH_LOWER_RIGHT]);
    CHECK(peak_duty[CH_LOWER_LEFT] > peak_duty[CH_BOTTOM]);
    CHECK(peak_duty[CH_LOWER_LEFT] > peak_duty[CH_UPPER]);
    silence(15 * FRAMES_PER_SECOND);

    /* Brightness is relative: once the loud tone is 15 s past, one a tenth
     * as loud flashes the arm nearly as fully (it is close enough to the
     * noise not to be given everything). */
    reset_peaks();
    play(8, 500, 10);
    CHECK(peak_duty[CH_LOWER_LEFT] >= DUTY_MAX / 2);
    /* But straight after a loud sound a quiet one is dimmer than it. */
    silence(15 * FRAMES_PER_SECOND);
    play(8, 500, 300);
    silence(FRAMES_PER_SECOND);
    reset_peaks();
    play(8, 500, 30);
    CHECK(peak_duty[CH_LOWER_LEFT] > 0 && peak_duty[CH_LOWER_LEFT] < DUTY_MAX / 2);
    silence(15 * FRAMES_PER_SECOND);

    /* A sound that carries on flashes once and then only glows. */
    reset_peaks();
    play(8, 500, 100);
    CHECK(peak_duty[CH_LOWER_LEFT] == DUTY_MAX);
    play(FRAMES_PER_SECOND, 500, 100);
    reset_peaks();
    play(2 * FRAMES_PER_SECOND, 500, 100);
    glow = peak_duty[CH_LOWER_LEFT];
    CHECK(glow > 0 && glow < DUTY_MAX / 2);
    CHECK(flashes[CH_LOWER_LEFT] == 0);
    CHECK(peak_duty[CH_TOP] == 0);          /* the top arm shows onsets only */
    silence(15 * FRAMES_PER_SECOND);

    /* Syllables: five bursts a second for two seconds give ten flashes on
     * the arm and on the top. */
    reset_peaks();
    for (unsigned n = 0; n < 10; n++) {
        play(3, 500, 100);
        silence(3);
    }
    CHECK(flashes[CH_LOWER_LEFT] >= 9 && flashes[CH_LOWER_LEFT] <= 11);
    CHECK(flashes[CH_TOP] >= 9 && flashes[CH_TOP] <= 11);
    silence(15 * FRAMES_PER_SECOND);

    /* The LEDs' own load on the cell must not keep them lit: with a shift
     * of 100 counts at full brightness, about twice what a fresh cell should
     * give, a burst of sound is still over a third of a second after it
     * stops. */
    sag = 100;
    for (unsigned hz = 150; hz <= 3000; hz += 950) {
        play(8, hz, 100);
        silence(FRAMES_PER_SECOND / 3);
        reset_peaks();
        silence(2 * FRAMES_PER_SECOND);     /* the quiet-room glow starts after 3 s */
        CHECK(brightest() == 0);
        silence(13 * FRAMES_PER_SECOND);
    }
    sag = 0;
    sagging = 0;

    /* Background noise like a fan's, which varies a lot from frame to frame,
     * is learnt within 20 s and then stays dark apart from the quiet-room glow;
     * a louder tone on top still shows. */
    rumble = 150;
    silence(20 * FRAMES_PER_SECOND);
    reset_peaks();
    silence(60 * FRAMES_PER_SECOND);
    CHECK(brightest() <= DUTY_MAX / 4);
    for (unsigned c = 0; c < CH_COUNT; c++)
        CHECK(flashes[c] <= 3);
    reset_peaks();
    play(8, 500, 300);
    CHECK(peak_duty[CH_LOWER_LEFT] >= DUTY_MAX / 2);
    rumble = 0;
    silence(15 * FRAMES_PER_SECOND);

    /* A steady tone fades out altogether as its band's noise floor rises to
     * meet it. */
    play(90 * FRAMES_PER_SECOND, 500, 30);
    reset_peaks();
    play(FRAMES_PER_SECOND, 500, 30);
    CHECK(peak_loudness[BAND_MID] == 0);

    /* Far too loud (clipping at both rails) is still within the duty cap:
     * play() checks that on every frame. */
    silence(15 * FRAMES_PER_SECOND);
    reset_peaks();
    play(FRAMES_PER_SECOND, 400, 5000);
    CHECK(brightest() == DUTY_MAX);

    printf("ok: %u checks\n", checks);
    return 0;
}
