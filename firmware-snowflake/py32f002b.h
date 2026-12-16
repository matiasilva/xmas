/*
 * The PY32F002B registers this firmware uses. Addresses and bit positions
 * are from the vendor's py32f002bx5.h (Puya.PY32F0xx_DFP 1.2.8).
 */
#ifndef PY32F002B_H
#define PY32F002B_H

#include <stdint.h>

#define REG(addr) (*(volatile uint32_t *)(addr))

/* Cortex-M0+ core */
#define SYST_CSR  REG(0xE000E010u)
#define SYST_CSR_ENABLE    (1u << 0)
#define SYST_CSR_TICKINT   (1u << 1)
#define SYST_CSR_CLKSOURCE (1u << 2) /* count the processor clock */
#define SYST_RVR  REG(0xE000E014u)
#define SYST_CVR  REG(0xE000E018u)
#define SCB_AIRCR REG(0xE000ED0Cu)
#define SCB_AIRCR_SYSRESETREQ 0x05FA0004u

#define EXC_SYSTICK 15
#define IRQ_COUNT   28

/* RCC */
#define RCC_CR      REG(0x40021000u)
#define RCC_CR_HSIDIV_MSK (7u << 11)
#define RCC_CR_HSIDIV_8   (3u << 11) /* 24 MHz / 8 */
#define RCC_IOPENR  REG(0x40021034u)
#define RCC_IOPENR_GPIOAEN (1u << 0)
#define RCC_IOPENR_GPIOBEN (1u << 1)
#define RCC_APBENR2 REG(0x40021040u)
#define RCC_APBENR2_TIM1EN  (1u << 11)
#define RCC_APBENR2_TIM14EN (1u << 15)
#define RCC_APBENR2_ADCEN   (1u << 20)

/* ADC. Encodings are from the vendor's py32f002b_ll_adc.h. */
#define ADC_CR     REG(0x40012408u)
#define ADC_CR_ADEN    (1u << 0)
#define ADC_CR_ADSTART (1u << 2)
#define ADC_CR_ADCAL   (1u << 31)
#define ADC_CFGR1  REG(0x4001240Cu)
#define ADC_CFGR1_OVRMOD (1u << 12) /* a new result overwrites an unread one */
#define ADC_CFGR2  REG(0x40012410u)
#define ADC_CFGR2_CKMODE_PCLK 0u    /* ADC clock = PCLK, not divided */
#define ADC_SMPR   REG(0x40012414u)
#define ADC_SMPR_13_5 3u            /* sample for 13.5 ADC clock cycles */
#define ADC_CHSELR REG(0x40012428u)
#define ADC_DR     REG(0x40012440u)

/* GPIO */
#define GPIOA 0x50000000u
#define GPIOB 0x50000400u
#define GPIO_MODER(port) REG((port) + 0x00u)
#define GPIO_PUPDR(port) REG((port) + 0x0Cu)
#define GPIO_ODR(port)   REG((port) + 0x14u)
#define GPIO_AFRL(port)  REG((port) + 0x20u)

/* Timers (TIM1 and TIM14 share this layout) */
#define TIM1  0x40012C00u
#define TIM14 0x40002000u
#define TIM_CR1(tim)   REG((tim) + 0x00u)
#define TIM_CR1_CEN  (1u << 0)
#define TIM_CR1_ARPE (1u << 7)
#define TIM_EGR(tim)   REG((tim) + 0x14u)
#define TIM_EGR_UG   (1u << 0)
#define TIM_CCMR1(tim) REG((tim) + 0x18u)
#define TIM_CCMR2(tim) REG((tim) + 0x1Cu)
#define TIM_CCER(tim)  REG((tim) + 0x20u)
#define TIM_CNT(tim)   REG((tim) + 0x24u)
#define TIM_PSC(tim)   REG((tim) + 0x28u)
#define TIM_ARR(tim)   REG((tim) + 0x2Cu)
#define TIM_CCR1(tim)  REG((tim) + 0x34u)
#define TIM_CCR2(tim)  REG((tim) + 0x38u)
#define TIM_CCR3(tim)  REG((tim) + 0x3Cu)
#define TIM_CCR4(tim)  REG((tim) + 0x40u)
#define TIM_BDTR(tim)  REG((tim) + 0x44u)
#define TIM_BDTR_MOE (1u << 15)

/* One output-compare channel's byte in CCMRx: preload on, PWM mode 1 or 2. */
#define TIM_OC_PWM1 0x68u /* active while CNT < CCR */
#define TIM_OC_PWM2 0x78u /* active while CNT >= CCR */
/* One channel's nibble in CCER: output enabled, active high. */
#define TIM_CC_ON_ACTIVE_HIGH 0x1u

#endif
