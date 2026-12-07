/*
 * Christmas tree badge firmware for the PY32F002BF15U6. Bare metal, no
 * vendor libraries. Requirements are in TODO.md.
 *
 * Off:  LED pins floating, MCU in Stop mode on the low-power regulator,
 *       waiting for a button edge on PA6.
 * On:   system clock is the 32.768 kHz LSI. TIM1 and TIM14 make 128 Hz PWM;
 *       TIM1's update interrupt fires every fourth period (32 Hz) and is
 *       the animation frame tick. The CPU sleeps between frames.
 *
 * A long press turns the badge on or off, a short press steps to the next
 * pattern. It also turns itself off after AUTO_OFF_FRAMES.
 *
 * The CPU has about 1000 cycles per frame, so everything done per frame is
 * small integer work: no division, no multiplication, no loops over time.
 */
#include <stdbool.h>
#include <stdint.h>

#include "py32f002b.h"

#define FRAMES_PER_SECOND 32
#define LONG_PRESS_FRAMES 38 /* 1.2 s */
#ifndef AUTO_OFF_FRAMES
#define AUTO_OFF_FRAMES (4u * 60 * 60 * FRAMES_PER_SECOND) /* 4 h */
#endif

/* Pins. The LED alternate functions were confirmed on the prototype. */
#define BUTTON_PIN 6 /* PA6, active low, internal pull-up */

#define LEDS_A_MODER_MSK ((3u << 0) | (3u << 2) | (3u << 10) | (3u << 14))
#define LEDS_A_MODER_AF  ((2u << 0) | (2u << 2) | (2u << 10) | (2u << 14))
#define LEDS_B_MODER_MSK ((3u << 2) | (3u << 4))
#define LEDS_B_MODER_AF  ((2u << 2) | (2u << 4))
#define LEDS_A_MODER_OUT ((1u << 0) | (1u << 2) | (1u << 10) | (1u << 14))
#define LEDS_B_MODER_OUT ((1u << 2) | (1u << 4))
#define LEDS_A_PINS ((1u << 0) | (1u << 1) | (1u << 5) | (1u << 7))
#define LEDS_B_PINS ((1u << 1) | (1u << 2))

/* Brightness groups. D2/D3 are separate channels but always written
 * together; D4/D5 share one channel in hardware. */
enum {
    G_STAR,   /* D1,     TIM14 CH1 */
    G_UPPER,  /* D2, D3, TIM1 CH1 and CH2 */
    G_CENTRE, /* D6,     TIM1 CH3 */
    G_LOWER,  /* D4, D5, TIM1 CH4 */
    G_COUNT
};

/* Brightness level 0..LEVEL_MAX to PWM on-time out of 256, gamma 2.2.
 * The top is 128, so peak duty is capped at 50%. */
#define LEVEL_MAX 32
#define LEVEL_HALF 24 /* looks half as bright as LEVEL_MAX: 25% duty */
static const uint8_t gamma_table[LEVEL_MAX + 1] = {
    0,  1,  1,  1,  1,  2,  3,  5,  6,  8,  10,  12,  15,  18,  21,  24, 28,
    32, 36, 41, 46, 51, 56, 62, 68, 74, 81, 88,  95,  103, 111, 119, 128,
};

static uint8_t level[G_COUNT];
static volatile bool frame_tick;

/* ---- Clock ------------------------------------------------------------ */

static void clock_switch(uint32_t source)
{
    RCC_CFGR = (RCC_CFGR & ~RCC_CFGR_SW_MSK) | source;
    while (((RCC_CFGR >> RCC_CFGR_SWS_POS) & 7u) != source) {
    }
}

static void clock_use_lsi(void)
{
    RCC_CSR |= RCC_CSR_LSION;
    while (!(RCC_CSR & RCC_CSR_LSIRDY)) {
    }
    clock_switch(RCC_SYSCLK_LSI);
    RCC_CR &= ~RCC_CR_HSION;
}

static void clock_use_hsi(void)
{
    RCC_CR |= RCC_CR_HSION;
    while (!(RCC_CR & RCC_CR_HSIRDY)) {
    }
    clock_switch(RCC_SYSCLK_HSI);
    RCC_CSR &= ~RCC_CSR_LSION;
}

/* ---- LEDs ------------------------------------------------------------- */

/* The LEDs are active low, so every channel is active-low PWM. Half of the
 * channels use PWM mode 1 (on at the start of the period) and half mode 2
 * (on at the end). With duty capped at 50% the two halves never overlap, so
 * at most three LEDs draw current at once. */
static void leds_write(void)
{
    uint32_t upper = gamma_table[level[G_UPPER]];

    TIM_CCR1(TIM1) = upper;
    TIM_CCR2(TIM1) = upper;
    TIM_CCR3(TIM1) = gamma_table[level[G_CENTRE]];
    TIM_CCR4(TIM1) = 256u - gamma_table[level[G_LOWER]];
    TIM_CCR1(TIM14) = 256u - gamma_table[level[G_STAR]];
}

static void leds_set_all(uint8_t value)
{
    for (unsigned g = 0; g < G_COUNT; g++)
        level[g] = value;
}

/* Connect the LED pins to the timers, or float them (analog mode). */
static void leds_connect(bool on)
{
    uint32_t a = GPIO_MODER(GPIOA) | LEDS_A_MODER_MSK;
    uint32_t b = GPIO_MODER(GPIOB) | LEDS_B_MODER_MSK;

    if (on) {
        a ^= LEDS_A_MODER_MSK ^ LEDS_A_MODER_AF;
        b ^= LEDS_B_MODER_MSK ^ LEDS_B_MODER_AF;
    }
    GPIO_MODER(GPIOA) = a;
    GPIO_MODER(GPIOB) = b;
}

static void timers_start(void)
{
    leds_set_all(0);
    leds_write();
    /* Restart both counters together and load the preloaded registers. */
    TIM_EGR(TIM1) = TIM_EGR_UG;
    TIM_EGR(TIM14) = TIM_EGR_UG;
    TIM_SR(TIM1) = ~TIM_SR_UIF;
    frame_tick = false;
    TIM_CR1(TIM1) |= TIM_CR1_CEN;
    TIM_CR1(TIM14) |= TIM_CR1_CEN;
}

static void timers_stop(void)
{
    TIM_CR1(TIM1) &= ~TIM_CR1_CEN;
    TIM_CR1(TIM14) &= ~TIM_CR1_CEN;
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

/* Groups flash at random and fade out; mostly dark. */
static void pattern_twinkle(uint32_t t)
{
    static uint16_t lfsr = 0xACE1u;
    (void)t;

    for (unsigned g = 0; g < G_COUNT; g++)
        level[g] = level[g] > 3 ? level[g] - 3 : 0;

    lfsr = (lfsr >> 1) ^ (-(lfsr & 1u) & 0xB400u);
    if ((lfsr & 0x7u) == 0) /* one flash every 8 frames on average */
        level[(lfsr >> 8) & 3u] = LEVEL_MAX;
}

/* A light runs down the tree: star, upper, centre, lower. */
static void pattern_cascade(uint32_t t)
{
    for (unsigned g = 0; g < G_COUNT; g++) {
        /* Frames since or until this group's peak, 0..32 */
        uint32_t d = 32u - triangle(t - g * 12u, 64);
        uint32_t fall = d + d + d;

        level[g] = fall < LEVEL_MAX ? LEVEL_MAX - fall : 0;
    }
}

/* All fade up and down together, 4 s per breath. */
static void pattern_breathing(uint32_t t)
{
    leds_set_all(triangle(t, 128) >> 1);
}

/* Only the star pulses. */
static void pattern_star(uint32_t t)
{
    leds_set_all(0);
    level[G_STAR] = triangle(t, 128) >> 1;
}

/* All on at half perceived brightness. */
static void pattern_steady(uint32_t t)
{
    (void)t;
    leds_set_all(LEVEL_HALF);
}

static void (*const patterns[])(uint32_t t) = {
    pattern_twinkle, pattern_cascade, pattern_breathing,
    pattern_star,    pattern_steady,
};
#define PATTERN_COUNT (sizeof patterns / sizeof patterns[0])

/* ---- Button and timing ------------------------------------------------ */

/* All button handling goes through this one function, so a different
 * sensor (for example an active-high touch IC) only changes this. Sampling
 * it once per frame (31 ms) is the debounce. */
static bool button_down(void)
{
    return !(GPIO_IDR(GPIOA) & (1u << BUTTON_PIN));
}

/* Sleep until the next frame tick. */
static void wait_frame(void)
{
    while (!frame_tick)
        __asm__ volatile("wfi");
    frame_tick = false;
}

static bool button_held_for(unsigned frames)
{
    while (frames--) {
        wait_frame();
        if (!button_down())
            return false;
    }
    return true;
}

static void wait_button_released(void)
{
    for (unsigned released = 0; released < 2;) {
        wait_frame();
        released = button_down() ? 0 : released + 1;
    }
}

/* ---- States ----------------------------------------------------------- */

/* Stop mode until the button is pressed. Returns with the frame tick
 * running and the LEDs disconnected. */
static void power_down(void)
{
    leds_connect(false);
    timers_stop();

    /* Stop with LSI off draws the least. Waking on HSI also means the clock
     * state after Stop does not depend on how the MCU restores it. */
    clock_use_hsi();
    /* The MCU clears the regulator selection on every wake-up, so select
     * the low-power regulator each time. */
    PWR_CR1 = (PWR_CR1 & ~PWR_CR1_LPR_MSK) | PWR_CR1_LPR_LOW_POWER;
    SCB_SCR |= SCB_SCR_SLEEPDEEP;
    __asm__ volatile("wfi");
    SCB_SCR &= ~SCB_SCR_SLEEPDEEP;

    clock_use_lsi();
    timers_start();
}

/* Play patterns until a long press or the auto-off timeout. The selected
 * pattern is kept in RAM, which Stop mode retains. */
static void run(void)
{
    static uint8_t pattern;
    uint32_t age = 0;
    uint32_t t = 0;
    /* The button is still down from the long press that turned us on. */
    bool ignore_press = true;
    unsigned held = 0;

    leds_set_all(0);
    leds_connect(true);

    while (age++ < AUTO_OFF_FRAMES) {
        wait_frame();

        if (button_down()) {
            if (!ignore_press && ++held >= LONG_PRESS_FRAMES)
                break;
        } else {
            if (held > 0) {
                if (++pattern >= PATTERN_COUNT)
                    pattern = 0;
                leds_set_all(0);
                t = 0;
                age = 0;
            }
            held = 0;
            ignore_press = false;
        }

        patterns[pattern](t++ & 0xFFFFu);
        leds_write();
    }

    leds_set_all(0);
    leds_write();
}

static void hardware_init(void)
{
    RCC_IOPENR |= RCC_IOPENR_GPIOAEN | RCC_IOPENR_GPIOBEN;
    RCC_APBENR1 |= RCC_APBENR1_PWREN;
    RCC_APBENR2 |= RCC_APBENR2_TIM1EN | RCC_APBENR2_TIM14EN;

    RCC_ICSCR = (RCC_ICSCR & ~RCC_ICSCR_LSI_TRIM_MSK) |
                (FACTORY_LSI_TRIM << RCC_ICSCR_LSI_TRIM_POS);

    /* Button: input with pull-up, falling edge wakes from Stop. EXTI line 6
     * is on port A by default. */
    GPIO_PUPDR(GPIOA) |= 1u << (BUTTON_PIN * 2);
    GPIO_MODER(GPIOA) &= ~(3u << (BUTTON_PIN * 2));
    EXTI_FTSR |= 1u << BUTTON_PIN;
    EXTI_IMR |= 1u << BUTTON_PIN;

    /* LED alternate functions: PA0, PA1, PA7 = AF2 (TIM1 CH1, CH2, CH4),
     * PA5 = AF5 (TIM14 CH1), PB1, PB2 = AF3 (TIM1 CH4, CH3). The pins stay
     * in analog mode until leds_connect(). */
    GPIO_AFRL(GPIOA) |= (2u << 0) | (2u << 4) | (5u << 20) | (2u << 28);
    GPIO_AFRL(GPIOB) |= (3u << 4) | (3u << 8);

    /* 256 counts of the 32.768 kHz clock: 128 Hz PWM. */
    TIM_ARR(TIM1) = 255;
    TIM_RCR(TIM1) = 128 / FRAMES_PER_SECOND - 1;
    TIM_CCMR1(TIM1) = TIM_OC_PWM1 | (TIM_OC_PWM1 << 8);
    TIM_CCMR2(TIM1) = TIM_OC_PWM1 | (TIM_OC_PWM2 << 8);
    TIM_CCER(TIM1) = TIM_CC_ON_ACTIVE_LOW * 0x1111u;
    TIM_BDTR(TIM1) = TIM_BDTR_MOE;
    TIM_DIER(TIM1) = TIM_DIER_UIE;
    TIM_CR1(TIM1) = TIM_CR1_ARPE;

    TIM_ARR(TIM14) = 255;
    TIM_CCMR1(TIM14) = TIM_OC_PWM2;
    TIM_CCER(TIM14) = TIM_CC_ON_ACTIVE_LOW;
    TIM_CR1(TIM14) = TIM_CR1_ARPE;

    NVIC_ISER = (1u << IRQ_TIM1_UP) | (1u << IRQ_EXTI4_15);
}

#ifdef LED_TEST
/* Test build (make ledtest): every LED pin is a plain output held low, so
 * all six LEDs are on continuously at full current, with no timers, no
 * interrupts and no sleep. Holding the button turns them off, which tests
 * the button. The MCU stays awake on the fast clock, so a probe can always
 * attach. Draws about 6 mA for the LEDs plus the running MCU: do not leave
 * a coin cell in a board that has this loaded. */
static void led_test(void)
{
    RCC_IOPENR |= RCC_IOPENR_GPIOAEN | RCC_IOPENR_GPIOBEN;
    GPIO_PUPDR(GPIOA) |= 1u << (BUTTON_PIN * 2);
    GPIO_MODER(GPIOA) &= ~(3u << (BUTTON_PIN * 2));
    GPIO_ODR(GPIOA) &= ~LEDS_A_PINS;
    GPIO_ODR(GPIOB) &= ~LEDS_B_PINS;

    for (;;) {
        uint32_t a = GPIO_MODER(GPIOA) | LEDS_A_MODER_MSK;
        uint32_t b = GPIO_MODER(GPIOB) | LEDS_B_MODER_MSK;

        if (!button_down()) {
            a ^= LEDS_A_MODER_MSK ^ LEDS_A_MODER_OUT;
            b ^= LEDS_B_MODER_MSK ^ LEDS_B_MODER_OUT;
        }
        GPIO_MODER(GPIOA) = a;
        GPIO_MODER(GPIOB) = b;
    }
}
#endif

int main(void)
{
#ifdef LED_TEST
    led_test();
#endif

    /* Stay on the fast clock for about 1.5 s after a reset so a debug probe
     * can attach before the clock drops to 32 kHz or the MCU stops. */
    for (uint32_t i = 0; i < 6000000u; i++)
        __asm__ volatile("nop");

    hardware_init();

#ifdef START_ON
    /* Bring-up build: light up straight after reset, without a press. */
    clock_use_lsi();
    timers_start();
    run();
    wait_button_released();
#endif

    for (;;) {
        power_down();
        if (!button_held_for(LONG_PRESS_FRAMES))
            continue;
        run();
        wait_button_released();
    }
}

/* ---- Interrupts and startup ------------------------------------------- */

static void tim1_update_handler(void)
{
    TIM_SR(TIM1) = ~TIM_SR_UIF;
    frame_tick = true;
}

/* Only there to wake the MCU from Stop. */
static void exti4_15_handler(void)
{
    EXTI_PR = 1u << BUTTON_PIN;
}

/* Nothing can cut power if the firmware hangs with LEDs lit, so any fault
 * or unexpected interrupt resets the MCU, which comes back up switched off. */
static void fault_handler(void)
{
    for (;;)
        SCB_AIRCR = SCB_AIRCR_SYSRESETREQ;
}

extern uint32_t _estack, _sidata, _sdata, _edata, _sbss, _ebss;

void Reset_Handler(void)
{
    uint32_t *src = &_sidata;

    for (uint32_t *dst = &_sdata; dst < &_edata;)
        *dst++ = *src++;
    for (uint32_t *dst = &_sbss; dst < &_ebss;)
        *dst++ = 0;

    main();
    fault_handler();
}

__attribute__((section(".isr_vector"), used))
static void (*const vectors[16 + IRQ_COUNT])(void) = {
    [0] = (void (*)(void))&_estack,
    [1] = Reset_Handler,
    [2 ... 16 + IRQ_COUNT - 1] = fault_handler,
    [16 + IRQ_EXTI4_15] = exti4_15_handler,
    [16 + IRQ_TIM1_UP] = tim1_update_handler,
};
