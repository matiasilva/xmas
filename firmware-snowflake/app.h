/*
 * Snowflake ornament: everything that does not touch the hardware. The audio
 * filters and the mapping from sound to LED brightness live here, so the same
 * code runs on the MCU (main.c) and in the host tests (test.c).
 *
 * The ornament has no button: the slide switch connects the cell, the LEDs
 * show snow falling from the top arm to the bottom one, and the microphone
 * sets how bright it is: dim in a quiet room, brighter with each syllable
 * or beat, relative to the loudest sound of the last few seconds. See app.c.
 */
#ifndef APP_H
#define APP_H

#include <stdbool.h>
#include <stdint.h>

/* One microphone sample is taken per PWM period, so the two rates are the
 * same: 3 MHz / 384 = 7812.5 Hz. */
#define PWM_PERIOD 384
#define SAMPLES_PER_FRAME 244 /* 32.02 frames a second */
#define FRAMES_PER_SECOND 32

/* The longest PWM on-time, out of PWM_PERIOD. Half of the channels are on at
 * the start of the period and half at the end, so with this cap no LED
 * switches during counts 160..224, which is when the microphone is sampled. */
#define DUTY_MAX 160

#define BOOT_FRAMES 64  /* full brightness after power-on, for the first flake: 2 s */

/* PWM channels, top of the snowflake to bottom. A channel lights a whole arm:
 * its three LEDs (two prong ends and the tip) are on one MCU pin. The two
 * upper arms are on two pins of the same timer channel, so they are one
 * channel of six LEDs. */
enum {
    CH_TOP,         /* LED6: D16..D18,         TIM1 CH3 */
    CH_UPPER,       /* LED4, LED5: D10..D15,   TIM1 CH4 */
    CH_LOWER_RIGHT, /* LED2: D4..D6,           TIM1 CH1 */
    CH_LOWER_LEFT,  /* LED1: D1..D3,           TIM14 CH1 */
    CH_BOTTOM,      /* LED3: D7..D9,           TIM1 CH2 */
    CH_COUNT
};

/* Frequency bands, chosen for a voice. Each is listened to for syllables and
 * beats on its own, so a consonant is noticed while a vowel carries on. The
 * split points are approximate: the filters are gentle (12 dB per octave). */
enum {
    BAND_LOW,  /* below about 300 Hz: a voice's pitch */
    BAND_MID,  /* 300 Hz to 1.5 kHz:  its vowels */
    BAND_HIGH, /* above 1.5 kHz:      "s" and "t" */
    BAND_COUNT
};

/* Call for every ADC sample (12 bits, 0..4095), from the sample interrupt.
 * Returns true when that sample completes a frame: app_frame() is then due. */
bool app_sample(uint32_t adc);

/* Call once per frame, outside the interrupt. */
void app_frame(void);

/* A channel's PWM on-time out of PWM_PERIOD. Never more than DUTY_MAX. */
uint32_t app_duty(unsigned channel);

/* How loud a band's sound was in the last frame, 0..32, relative to the
 * loudest sound of the last few seconds; 0 if the band is at its background
 * level. For the tests and the simulator. */
unsigned app_loudness(unsigned band);

/* How bright the snowfall is, QUIET_BRIGHTNESS..32. For the same. */
#define QUIET_BRIGHTNESS 12
unsigned app_brightness(void);

#endif
