/*
 * Snowflake ornament: everything that does not touch the hardware. The audio
 * filters and the mapping from sound to LED brightness live here, so the same
 * code runs on the MCU (main.c) and in the host tests (test.c).
 *
 * The ornament has no button: the slide switch connects the cell, the LEDs
 * sweep once to show it is on, and from then on they follow the microphone.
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

#define BOOT_FRAMES 64  /* the sweep after power-on: 2 s */
#define IDLE_FRAMES 96  /* quiet for 3 s: start the slow twinkle */

/* PWM channels, top of the snowflake to bottom. D4 and D5, the upper pair,
 * share one channel in hardware. */
enum {
    CH_TOP,         /* D6,     TIM1 CH3 */
    CH_UPPER,       /* D4, D5, TIM1 CH4 */
    CH_LOWER_RIGHT, /* D2,     TIM1 CH1 */
    CH_LOWER_LEFT,  /* D1,     TIM14 CH1 */
    CH_BOTTOM,      /* D3,     TIM1 CH2 */
    CH_COUNT
};

/* Frequency bands. The split points are approximate: the filters are gentle
 * (12 dB per octave), so a loud tone also shows dimly in the band next door. */
enum {
    BAND_LOW,  /* below about 300 Hz: lights the bottom arm */
    BAND_MID,  /* 300 to 900 Hz:      lights the lower pair */
    BAND_HIGH, /* above 900 Hz:       lights the upper pair */
    BAND_COUNT
};

/* Call for every ADC sample (12 bits, 0..4095), from the sample interrupt.
 * Returns true when that sample completes a frame: app_frame() is then due. */
bool app_sample(uint32_t adc);

/* Call once per frame, outside the interrupt. */
void app_frame(void);

/* A channel's PWM on-time out of PWM_PERIOD. Never more than DUTY_MAX. */
uint32_t app_duty(unsigned channel);

/* A band's loudness in the last frame, 0..32. For the tests. */
unsigned app_loudness(unsigned band);

#endif
