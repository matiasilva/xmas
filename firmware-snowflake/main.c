/*
 * Snowflake ornament firmware for the PY32F002BF15U6. Bare metal, no vendor
 * libraries. This file is the hardware side; the button handling, on/off
 * states and patterns are in app.c. It started as a copy of the tree badge
 * firmware in ../firmware, which it shares no files with.
 *
 * Off:  LED pins floating, MCU in Stop mode on the low-power regulator,
 *       waiting for a button edge on PA6.
 * On:   system clock is the 32.768 kHz LSI. TIM1 and TIM14 make 128 Hz PWM;
 *       TIM1's update interrupt fires every fourth period (32 Hz) and is
 *       the animation frame tick. The CPU sleeps between frames.
 *
 * A long press turns the ornament on or off, a short press steps to the next
 * pattern. It also turns itself off after AUTO_OFF_FRAMES.
 */
#include <stdbool.h>
#include <stdint.h>

#include "app.h"
#include "py32f002b.h"

/* Pins, the same as on the tree badge, where the LED alternate functions
 * were confirmed on the prototype. */
#define BUTTON_PIN 6 /* PA6, active low, internal pull-up */

#define LEDS_A_MODER_MSK ((3u << 0) | (3u << 2) | (3u << 10) | (3u << 14))
#define LEDS_A_MODER_AF  ((2u << 0) | (2u << 2) | (2u << 10) | (2u << 14))
#define LEDS_B_MODER_MSK ((3u << 2) | (3u << 4))
#define LEDS_B_MODER_AF  ((2u << 2) | (2u << 4))
#define LEDS_A_MODER_OUT ((1u << 0) | (1u << 2) | (1u << 10) | (1u << 14))
#define LEDS_B_MODER_OUT ((1u << 2) | (1u << 4))
#define LEDS_A_PINS ((1u << 0) | (1u << 1) | (1u << 5) | (1u << 7))
#define LEDS_B_PINS ((1u << 1) | (1u << 2))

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

/* The LEDs are active high (pin, resistor, LED, ground), so every channel is
 * active-high PWM. Half of the channels use PWM mode 1 (on at the start of
 * the period) and half mode 2 (on at the end). With duty capped at 50% the
 * two halves never overlap, so at most three LEDs draw current at once. */
static void leds_write(void)
{
    TIM_CCR1(TIM1) = app_duty(CH_LOWER_RIGHT);
    TIM_CCR2(TIM1) = app_duty(CH_BOTTOM);
    TIM_CCR3(TIM1) = app_duty(CH_TOP);
    TIM_CCR4(TIM1) = 256u - app_duty(CH_UPPER);
    TIM_CCR1(TIM14) = 256u - app_duty(CH_LOWER_LEFT);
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

/* Every channel's duty must be zero when this is called, as it is whenever
 * the ornament is off. */
static void timers_start(void)
{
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

/* ---- Power ------------------------------------------------------------ */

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

/* Run frames until the ornament is off again and the button is released. */
static void run(void)
{
    bool lit = false;

    for (;;) {
        wait_frame();
        if (!app_frame(button_down()))
            break;
        leds_write();
        if (app_lit() != lit) {
            lit = !lit;
            leds_connect(lit);
        }
    }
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
    TIM_CCER(TIM1) = TIM_CC_ON_ACTIVE_HIGH * 0x1111u;
    TIM_BDTR(TIM1) = TIM_BDTR_MOE;
    TIM_DIER(TIM1) = TIM_DIER_UIE;
    TIM_CR1(TIM1) = TIM_CR1_ARPE;

    TIM_ARR(TIM14) = 255;
    TIM_CCMR1(TIM14) = TIM_OC_PWM2;
    TIM_CCER(TIM14) = TIM_CC_ON_ACTIVE_HIGH;
    TIM_CR1(TIM14) = TIM_CR1_ARPE;

    NVIC_ISER = (1u << IRQ_TIM1_UP) | (1u << IRQ_EXTI4_15);
}

#ifdef LED_TEST
/* Test build (make ledtest): every LED pin is a plain output held high, so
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
    GPIO_ODR(GPIOA) |= LEDS_A_PINS;
    GPIO_ODR(GPIOB) |= LEDS_B_PINS;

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
    app_start_on();
    run();
#endif

    for (;;) {
        power_down();
        run();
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
