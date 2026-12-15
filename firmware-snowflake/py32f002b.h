/*
 * The PY32F002B registers this firmware uses. Addresses and bit positions
 * are from the vendor's py32f002bx5.h (Puya.PY32F0xx_DFP 1.2.8).
 */
#ifndef PY32F002B_H
#define PY32F002B_H

#include <stdint.h>

#define REG(addr) (*(volatile uint32_t *)(addr))

/* Cortex-M0+ core */
#define NVIC_ISER REG(0xE000E100u)
#define SCB_AIRCR REG(0xE000ED0Cu)
#define SCB_AIRCR_SYSRESETREQ 0x05FA0004u
#define SCB_SCR   REG(0xE000ED10u)
#define SCB_SCR_SLEEPDEEP (1u << 2)

#define IRQ_EXTI4_15 7
#define IRQ_TIM1_UP  13
#define IRQ_COUNT    28

/* RCC */
#define RCC_CR      REG(0x40021000u)
#define RCC_CR_HSION  (1u << 8)
#define RCC_CR_HSIRDY (1u << 10)
#define RCC_ICSCR   REG(0x40021004u)
#define RCC_ICSCR_LSI_TRIM_POS 16
#define RCC_ICSCR_LSI_TRIM_MSK (0x1FFu << 16)
#define RCC_CFGR    REG(0x40021008u)
#define RCC_CFGR_SW_MSK  (7u << 0)
#define RCC_CFGR_SWS_POS 3
#define RCC_SYSCLK_HSI 0u
#define RCC_SYSCLK_LSI 3u
#define RCC_IOPENR  REG(0x40021034u)
#define RCC_IOPENR_GPIOAEN (1u << 0)
#define RCC_IOPENR_GPIOBEN (1u << 1)
#define RCC_APBENR1 REG(0x4002103Cu)
#define RCC_APBENR1_PWREN (1u << 28)
#define RCC_APBENR2 REG(0x40021040u)
#define RCC_APBENR2_TIM1EN  (1u << 11)
#define RCC_APBENR2_TIM14EN (1u << 15)
#define RCC_CSR     REG(0x40021060u)
#define RCC_CSR_LSION  (1u << 0)
#define RCC_CSR_LSIRDY (1u << 1)

/* Factory LSI trim for 32.768 kHz, as loaded by the vendor's SystemInit. */
#define FACTORY_LSI_TRIM (REG(0x1FFF0144u) & 0x1FFu)

/* PWR */
#define PWR_CR1 REG(0x40007000u)
#define PWR_CR1_LPR_MSK (3u << 14)
#define PWR_CR1_LPR_LOW_POWER (1u << 14) /* low-power regulator in Stop */

/* EXTI */
#define EXTI_FTSR REG(0x40021804u)
#define EXTI_PR   REG(0x4002180Cu)
#define EXTI_IMR  REG(0x40021880u)

/* GPIO */
#define GPIOA 0x50000000u
#define GPIOB 0x50000400u
#define GPIO_MODER(port) REG((port) + 0x00u)
#define GPIO_PUPDR(port) REG((port) + 0x0Cu)
#define GPIO_IDR(port)   REG((port) + 0x10u)
#define GPIO_ODR(port)   REG((port) + 0x14u)
#define GPIO_AFRL(port)  REG((port) + 0x20u)

/* Timers (TIM1 and TIM14 share this layout) */
#define TIM1  0x40012C00u
#define TIM14 0x40002000u
#define TIM_CR1(tim)   REG((tim) + 0x00u)
#define TIM_CR1_CEN  (1u << 0)
#define TIM_CR1_ARPE (1u << 7)
#define TIM_DIER(tim)  REG((tim) + 0x0Cu)
#define TIM_DIER_UIE (1u << 0)
#define TIM_SR(tim)    REG((tim) + 0x10u)
#define TIM_SR_UIF   (1u << 0)
#define TIM_EGR(tim)   REG((tim) + 0x14u)
#define TIM_EGR_UG   (1u << 0)
#define TIM_CCMR1(tim) REG((tim) + 0x18u)
#define TIM_CCMR2(tim) REG((tim) + 0x1Cu)
#define TIM_CCER(tim)  REG((tim) + 0x20u)
#define TIM_PSC(tim)   REG((tim) + 0x28u)
#define TIM_ARR(tim)   REG((tim) + 0x2Cu)
#define TIM_RCR(tim)   REG((tim) + 0x30u)
#define TIM_CCR1(tim)  REG((tim) + 0x34u)
#define TIM_CCR2(tim)  REG((tim) + 0x38u)
#define TIM_CCR3(tim)  REG((tim) + 0x3Cu)
#define TIM_CCR4(tim)  REG((tim) + 0x40u)
#define TIM_BDTR(tim)  REG((tim) + 0x44u)
#define TIM_BDTR_MOE (1u << 15)

/* One output-compare channel's byte in CCMRx: preload on, PWM mode 1 or 2. */
#define TIM_OC_PWM1 0x68u /* active while CNT < CCR */
#define TIM_OC_PWM2 0x78u /* active while CNT >= CCR */
/* One channel's nibble in CCER: output enabled, active low. */
#define TIM_CC_ON_ACTIVE_LOW 0x3u
/* The same, active high. */
#define TIM_CC_ON_ACTIVE_HIGH 0x1u

#endif
