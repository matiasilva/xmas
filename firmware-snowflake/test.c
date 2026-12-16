/* Host test for app.c: feeds it microphone samples the way main.c does, one
 * per PWM period, and checks what the LEDs do. Run with make test. */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>

#include "app.h"

#define SAMPLE_RATE 7812.5
#define REST 1000.0 /* the amplifier's resting level, in ADC counts */
#define QUIET_DUTY 18 /* the brightest PWM on-time in a quiet room */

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
static unsigned peak_brightness, least_brightness;
static unsigned pulses;                  /* times the brightness jumped up */
static unsigned last_brightness;
static unsigned long frame_number;
static unsigned long peak_at[CH_COUNT];  /* the frame of a channel's last rise to its peak */

static void reset_peaks(void)
{
    for (unsigned c = 0; c < CH_COUNT; c++)
        peak_duty[c] = 0;
    peak_brightness = pulses = 0;
    least_brightness = 32;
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
        frame_number++;
        for (unsigned c = 0; c < CH_COUNT; c++) {
            CHECK(app_duty(c) <= DUTY_MAX);
            if (app_duty(c) > peak_duty[c]) {
                peak_duty[c] = app_duty(c);
                peak_at[c] = frame_number;
            }
        }
        CHECK(app_brightness() >= QUIET_BRIGHTNESS && app_brightness() <= 32);
        if (app_brightness() > peak_brightness)
            peak_brightness = app_brightness();
        if (app_brightness() < least_brightness)
            least_brightness = app_brightness();
        if (app_brightness() >= last_brightness + 6)
            pulses++;
        last_brightness = app_brightness();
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
    /* Power-on, in a quiet room: the first flake falls at full brightness,
     * whatever the microphone says, and lights every arm fully on its way
     * down. */
    silence(BOOT_FRAMES);
    for (unsigned c = 0; c < CH_COUNT; c++)
        CHECK(peak_duty[c] == DUTY_MAX);
    CHECK(peak_at[CH_TOP] < peak_at[CH_UPPER]);
    CHECK(peak_at[CH_UPPER] < peak_at[CH_LOWER_LEFT]);
    CHECK(peak_at[CH_UPPER] < peak_at[CH_LOWER_RIGHT]);
    CHECK(peak_at[CH_LOWER_LEFT] < peak_at[CH_BOTTOM]);
    CHECK(peak_at[CH_LOWER_RIGHT] < peak_at[CH_BOTTOM]);

    /* Quiet: nothing counts as sound, and the snow keeps falling, dimly, on
     * every arm. */
    silence(FRAMES_PER_SECOND);
    reset_peaks();
    silence(60 * FRAMES_PER_SECOND);
    for (unsigned b = 0; b < BAND_COUNT; b++)
        CHECK(peak_loudness[b] == 0);
    CHECK(peak_brightness == QUIET_BRIGHTNESS);
    for (unsigned c = 0; c < CH_COUNT; c++)
        CHECK(peak_duty[c] == QUIET_DUTY);

    /* There is always some light: a new flake starts before the last one's
     * trail has gone. */
    for (unsigned n = 0; n < 20 * FRAMES_PER_SECOND; n++) {
        reset_peaks();
        silence(1);
        CHECK(brightest() > 0);
    }

    /* A flake goes down the arms in order, half a second or so apart; the
     * two lower arms are a quarter of a second apart, either one first. */
    for (unsigned n = 0; n < 10; n++) {
        long apart;

        do {
            reset_peaks();
            silence(1);
        } while (peak_duty[CH_TOP] != QUIET_DUTY);
        silence(3 * FRAMES_PER_SECOND / 2 + 4);
        CHECK(peak_at[CH_TOP] < peak_at[CH_UPPER]);
        CHECK(peak_at[CH_UPPER] < peak_at[CH_LOWER_LEFT]);
        CHECK(peak_at[CH_UPPER] < peak_at[CH_LOWER_RIGHT]);
        CHECK(peak_at[CH_LOWER_LEFT] < peak_at[CH_BOTTOM]);
        CHECK(peak_at[CH_LOWER_RIGHT] < peak_at[CH_BOTTOM]);
        apart = (long)peak_at[CH_LOWER_LEFT] - (long)peak_at[CH_LOWER_RIGHT];
        CHECK(apart == 8 || apart == -8);
    }

    /* A burst of sound in any band takes the snow to full brightness, and
     * it is back to its quiet level a third of a second after the sound
     * stops. */
    for (unsigned hz = 150; hz <= 3000; hz += 950) {
        reset_peaks();
        play(8, hz, 100);
        CHECK(peak_brightness == 32);
        silence(FRAMES_PER_SECOND / 3);
        reset_peaks();
        silence(FRAMES_PER_SECOND);
        CHECK(peak_brightness == QUIET_BRIGHTNESS);
        silence(15 * FRAMES_PER_SECOND);
    }

    /* Brightness is relative: once the loud tone is 15 s past, one a tenth
     * as loud does nearly as much (it is close enough to the noise not to
     * be given everything). */
    reset_peaks();
    play(8, 500, 10);
    CHECK(peak_brightness >= 26);
    /* But straight after a loud sound a quiet one does much less. */
    silence(15 * FRAMES_PER_SECOND);
    play(8, 500, 300);
    silence(FRAMES_PER_SECOND);
    reset_peaks();
    play(8, 500, 30);
    CHECK(peak_brightness > QUIET_BRIGHTNESS && peak_brightness < 24);
    silence(15 * FRAMES_PER_SECOND);

    /* A sound that carries on brightens the snow fully once and then holds
     * it part of the way up. */
    reset_peaks();
    play(8, 500, 100);
    CHECK(peak_brightness == 32);
    play(FRAMES_PER_SECOND, 500, 100);
    reset_peaks();
    play(2 * FRAMES_PER_SECOND, 500, 100);
    CHECK(least_brightness > QUIET_BRIGHTNESS && peak_brightness < 28);
    CHECK(pulses == 0);
    silence(15 * FRAMES_PER_SECOND);

    /* Syllables: five bursts a second for two seconds give ten pulses of
     * brightness. */
    reset_peaks();
    for (unsigned n = 0; n < 10; n++) {
        play(3, 500, 100);
        silence(3);
    }
    CHECK(pulses >= 9 && pulses <= 11);
    silence(15 * FRAMES_PER_SECOND);

    /* The LEDs' own load on the cell must not count as sound: with a shift
     * of 100 counts at full brightness, about twice what a fresh cell should
     * give, the falling snow alone never brightens itself, and a burst of
     * sound is still over a third of a second after it stops. */
    sag = 100;
    reset_peaks();
    silence(30 * FRAMES_PER_SECOND);
    CHECK(peak_brightness == QUIET_BRIGHTNESS);
    for (unsigned hz = 150; hz <= 3000; hz += 950) {
        play(8, hz, 100);
        silence(FRAMES_PER_SECOND / 3);
        reset_peaks();
        silence(5 * FRAMES_PER_SECOND);
        CHECK(peak_brightness == QUIET_BRIGHTNESS);
        silence(10 * FRAMES_PER_SECOND);
    }
    sag = 0;
    sagging = 0;

    /* Background noise like a fan's, which varies a lot from frame to frame,
     * is learnt within 20 s and then hardly brightens the snow; a louder
     * tone on top still does. */
    rumble = 150;
    silence(20 * FRAMES_PER_SECOND);
    reset_peaks();
    silence(60 * FRAMES_PER_SECOND);
    CHECK(peak_brightness <= QUIET_BRIGHTNESS + 6);
    CHECK(pulses == 0);
    reset_peaks();
    play(8, 500, 300);
    CHECK(peak_brightness >= 24);
    rumble = 0;
    silence(15 * FRAMES_PER_SECOND);

    /* A steady tone stops counting altogether as its band's noise floor
     * rises to meet it. */
    play(90 * FRAMES_PER_SECOND, 500, 30);
    reset_peaks();
    play(FRAMES_PER_SECOND, 500, 30);
    CHECK(peak_loudness[BAND_MID] == 0);
    CHECK(peak_brightness == QUIET_BRIGHTNESS);

    /* Far too loud (clipping at both rails) is still within the duty cap:
     * play() checks that on every frame. */
    silence(15 * FRAMES_PER_SECOND);
    reset_peaks();
    play(FRAMES_PER_SECOND, 400, 5000);
    CHECK(peak_brightness == 32);

    printf("ok: %u checks\n", checks);
    return 0;
}
