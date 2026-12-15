/*
 * Snowflake ornament: everything that does not touch the hardware. The button
 * handling, the on/off states and the patterns live here, so the same code
 * runs on the MCU (main.c), in the host tests (test.c) and, built as
 * WebAssembly, in the simulator page (snowflake/sim).
 */
#ifndef APP_H
#define APP_H

#include <stdbool.h>
#include <stdint.h>

#define FRAMES_PER_SECOND 32
#define LONG_PRESS_FRAMES 38 /* 1.2 s */
#ifndef AUTO_OFF_FRAMES
#define AUTO_OFF_FRAMES (4u * 60 * 60 * FRAMES_PER_SECOND) /* 4 h */
#endif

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

/* Call once per frame with the debounced button state. Returns false when
 * there is nothing to do until the button is next pressed: the caller should
 * then stop, and call again on the first frame after the press. */
bool app_frame(bool button_down);

/* True while patterns are playing, which is when the LED pins are driven. */
bool app_lit(void);

/* A channel's PWM on-time out of 256. Never more than 128: 50% duty. */
uint32_t app_duty(unsigned channel);

/* Index of the selected pattern. */
unsigned app_pattern(void);

/* Bring-up: start playing without the long press. */
void app_start_on(void);

#endif
