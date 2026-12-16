/*
 * Snowflake ornament firmware for the PY32F002BF15U6. Bare metal, no vendor
 * libraries. This file is the hardware side; the audio filters and the
 * mapping from sound to LEDs are in app.c. It started as a copy of the tree
 * badge firmware in ../firmware, which it shares no files with.
 *
 * There is no off state in the firmware: the slide switch disconnects the
 * cell. While the switch is on, the system clock is the 24 MHz oscillator
 * divided by 8, and three things run from that one 3 MHz clock:
 *
 *   - TIM1 and TIM14 make the LED PWM, 384 counts long: 7812.5 Hz;
 *   - SysTick, also 384 counts long, interrupts once per PWM period and
 *     starts one ADC conversion of the microphone amplifier on PA6;
 *   - every 244th sample is a frame (32 Hz): the main loop then works out
 *     the new LED brightnesses.
 *
 * The LEDs pull the cell's voltage down, and the cell is also the ADC's
 * reference, so the sample is taken at the same point of every PWM period,
 * in the gap where no LED switches (see DUTY_MAX in app.h). What the LEDs
 * add to a sample is then the same every period, which the filters remove
 * as a resting level. The CPU sleeps between samples.
 */
#include <stdbool.h>
#include <stdint.h>

#include "app.h"
#include "py32f002b.h"

/* Pins. The LED alternate functions are the same as on the tree badge,
 * where they were confirmed on the prototype. */
#define MIC_PIN 6     /* PA6, ADC_IN3: the amplifier's output */
#define MIC_CHANNEL 3

#define LEDS_A_MODER_MSK ((3u << 0) | (3u << 2) | (3u << 10) | (3u << 14))
#define LEDS_A_MODER_AF  ((2u << 0) | (2u << 2) | (2u << 10) | (2u << 14))
#define LEDS_B_MODER_MSK ((3u << 2) | (3u << 4))
#define LEDS_B_MODER_AF  ((2u << 2) | (2u << 4))
#define LEDS_A_MODER_OUT ((1u << 0) | (1u << 2) | (1u << 10) | (1u << 14))
#define LEDS_B_MODER_OUT ((1u << 2) | (1u << 4))
#define LEDS_A_PINS ((1u << 0) | (1u << 1) | (1u << 5) | (1u << 7))
#define LEDS_B_PINS ((1u << 1) | (1u << 2))

/* Where in the PWM period the sample interrupt fires. The conversion starts
 * about 35 counts later (interrupt entry) and takes 26, so it runs from
 * about count 175 to 201, inside the gap from DUTY_MAX to PWM_PERIOD -
 * DUTY_MAX with some 15 counts to spare either side. */
#define SAMPLE_AT 140
/* Clock cycles between starting SysTick and starting TIM1 in start(). */
#define START_SKEW 10

static volatile bool frame_due;

/* ---- LEDs ------------------------------------------------------------- */

/* The LEDs are active high (pin, resistor, LED, ground), so every channel is
 * active-high PWM. Half of the channels use PWM mode 1 (on at the start of
 * the period) and half mode 2 (on at the end). With the on-time capped at
 * DUTY_MAX the two halves never overlap, so at most three arms (nine LEDs)
 * draw current at once, and none switches in the middle of the period. */
static void leds_write(void)
{
    TIM_CCR1(TIM1) = app_duty(CH_LOWER_RIGHT);
    TIM_CCR2(TIM1) = app_duty(CH_BOTTOM);
    TIM_CCR3(TIM1) = app_duty(CH_TOP);
    TIM_CCR4(TIM1) = PWM_PERIOD - app_duty(CH_UPPER);
    TIM_CCR1(TIM14) = PWM_PERIOD - app_duty(CH_LOWER_LEFT);
}

/* ---- Set-up ------------------------------------------------------------ */

static void hardware_init(void)
{
    /* 24 MHz / 8 = 3 MHz. The ADC needs at least 1 MHz. */
    RCC_CR = (RCC_CR & ~RCC_CR_HSIDIV_MSK) | RCC_CR_HSIDIV_8;

    RCC_IOPENR |= RCC_IOPENR_GPIOAEN | RCC_IOPENR_GPIOBEN;
    RCC_APBENR2 |= RCC_APBENR2_TIM1EN | RCC_APBENR2_TIM14EN | RCC_APBENR2_ADCEN;

    /* Microphone amplifier: analog input, no pull. */
    GPIO_PUPDR(GPIOA) &= ~(3u << (MIC_PIN * 2));
    GPIO_MODER(GPIOA) |= 3u << (MIC_PIN * 2);

    /* ADC: 12 bits, one conversion per software start, referenced to the
     * supply, clocked at 3 MHz. Calibrate before enabling; give up on the
     * calibration rather than hang if it never finishes. */
    ADC_CFGR2 = ADC_CFGR2_CKMODE_PCLK;
    ADC_CFGR1 = ADC_CFGR1_OVRMOD;
    ADC_SMPR = ADC_SMPR_13_5;
    ADC_CHSELR = 1u << MIC_CHANNEL;
    ADC_CR = ADC_CR_ADCAL;
    for (uint32_t i = 0; i < 20000u && (ADC_CR & ADC_CR_ADCAL); i++) {
    }
    for (uint32_t i = 0; i < 100u; i++)
        __asm__ volatile("nop");
    ADC_CR = ADC_CR_ADEN;

    /* LED alternate functions: PA0, PA1, PA7 = AF2 (TIM1 CH1, CH2, CH4),
     * PA5 = AF5 (TIM14 CH1), PB1, PB2 = AF3 (TIM1 CH4, CH3). */
    GPIO_AFRL(GPIOA) |= (2u << 0) | (2u << 4) | (5u << 20) | (2u << 28);
    GPIO_AFRL(GPIOB) |= (3u << 4) | (3u << 8);

    TIM_ARR(TIM1) = PWM_PERIOD - 1;
    TIM_CCMR1(TIM1) = TIM_OC_PWM1 | (TIM_OC_PWM1 << 8);
    TIM_CCMR2(TIM1) = TIM_OC_PWM1 | (TIM_OC_PWM2 << 8);
    TIM_CCER(TIM1) = TIM_CC_ON_ACTIVE_HIGH * 0x1111u;
    TIM_BDTR(TIM1) = TIM_BDTR_MOE;
    TIM_CR1(TIM1) = TIM_CR1_ARPE;

    TIM_ARR(TIM14) = PWM_PERIOD - 1;
    TIM_CCMR1(TIM14) = TIM_OC_PWM2;
    TIM_CCER(TIM14) = TIM_CC_ON_ACTIVE_HIGH;
    TIM_CR1(TIM14) = TIM_CR1_ARPE;
}

/* Start the PWM and the sample interrupt, a fixed number of counts apart.
 * Every channel's duty is zero at this point. */
static void start(void)
{
    leds_write();
    /* Load the preloaded registers; this also zeroes the counters. */
    TIM_EGR(TIM1) = TIM_EGR_UG;
    TIM_EGR(TIM14) = TIM_EGR_UG;
    /* SysTick first reaches zero PWM_PERIOD cycles after it is enabled. The
     * timers start START_SKEW cycles later, so they are given that head
     * start plus the count at which the interrupt should fire. */
    TIM_CNT(TIM1) = SAMPLE_AT + START_SKEW;
    TIM_CNT(TIM14) = SAMPLE_AT + START_SKEW;
    SYST_RVR = PWM_PERIOD - 1;
    SYST_CVR = 0;
    SYST_CSR = SYST_CSR_CLKSOURCE | SYST_CSR_TICKINT | SYST_CSR_ENABLE;
    TIM_CR1(TIM1) |= TIM_CR1_CEN;
    TIM_CR1(TIM14) |= TIM_CR1_CEN;

    /* Connect the LED pins to the timers. */
    GPIO_MODER(GPIOA) = (GPIO_MODER(GPIOA) & ~LEDS_A_MODER_MSK) | LEDS_A_MODER_AF;
    GPIO_MODER(GPIOB) = (GPIO_MODER(GPIOB) & ~LEDS_B_MODER_MSK) | LEDS_B_MODER_AF;
}

#ifdef LED_TEST
/* Test build (make ledtest): every LED pin is a plain output held high, so
 * all 18 LEDs are on continuously at full current, with no timers, no
 * interrupts and no sleep. The MCU stays awake on the fast clock, so a probe
 * can always attach. Draws about 10 mA for the LEDs plus the running MCU: do
 * not leave a coin cell in a board that has this loaded. */
static void led_test(void)
{
    RCC_IOPENR |= RCC_IOPENR_GPIOAEN | RCC_IOPENR_GPIOBEN;
    GPIO_ODR(GPIOA) |= LEDS_A_PINS;
    GPIO_ODR(GPIOB) |= LEDS_B_PINS;
    GPIO_MODER(GPIOA) = (GPIO_MODER(GPIOA) & ~LEDS_A_MODER_MSK) | LEDS_A_MODER_OUT;
    GPIO_MODER(GPIOB) = (GPIO_MODER(GPIOB) & ~LEDS_B_MODER_MSK) | LEDS_B_MODER_OUT;
    for (;;) {
    }
}
#endif

int main(void)
{
#ifdef LED_TEST
    led_test();
#endif

    hardware_init();
    start();

    for (;;) {
        __asm__ volatile("wfi");
        if (frame_due) {
            frame_due = false;
            app_frame();
            leds_write();
        }
    }
}

/* ---- Interrupts and startup ------------------------------------------- */

/* Once per PWM period: collect the conversion started last time and start
 * the next one straight away, as the start is what must land in the gap
 * between LED edges. */
static void systick_handler(void)
{
    uint32_t sample = ADC_DR;

    ADC_CR = ADC_CR_ADSTART;
    if (app_sample(sample))
        frame_due = true;
}

/* Any fault or unexpected interrupt resets the MCU, which starts again with
 * the power-on sweep. */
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
    [EXC_SYSTICK] = systick_handler,
};
