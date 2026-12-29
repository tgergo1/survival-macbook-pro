/* The STM32G0B1 registers this firmware uses. Offsets, bits and addresses were taken by a script from the crate stm32g0 0.15.1
 * (MIT or Apache-2.0), which is generated from ST's own description of the chip (SVD). Fields with more than one bit: _Pos only. */
#pragma once
#include <stdint.h>
typedef struct {
    uint32_t _0[13];
    volatile uint32_t IOPENR;   /* 0x34 */
    uint32_t _1[1];
    volatile uint32_t APBENR1;   /* 0x3c */
    volatile uint32_t APBENR2;   /* 0x40 */
    uint32_t _2[7];
    volatile uint32_t CSR;   /* 0x60 */
} RCC_t;
#define RCC_IOPENR_GPIOAEN (1u << 0)
#define RCC_IOPENR_GPIOBEN (1u << 1)
#define RCC_IOPENR_GPIOCEN (1u << 2)
#define RCC_IOPENR_GPIODEN (1u << 3)
#define RCC_IOPENR_GPIOEEN (1u << 4)
#define RCC_IOPENR_GPIOFEN (1u << 5)
#define RCC_APBENR1_TIM2EN (1u << 0)
#define RCC_APBENR1_TIM3EN (1u << 1)
#define RCC_APBENR1_TIM4EN (1u << 2)
#define RCC_APBENR1_TIM6EN (1u << 4)
#define RCC_APBENR1_TIM7EN (1u << 5)
#define RCC_APBENR1_LPUART2EN (1u << 7)
#define RCC_APBENR1_USART5EN (1u << 8)
#define RCC_APBENR1_USART6EN (1u << 9)
#define RCC_APBENR1_RTCAPBEN (1u << 10)
#define RCC_APBENR1_WWDGEN (1u << 11)
#define RCC_APBENR1_FDCANEN (1u << 12)
#define RCC_APBENR1_USBEN (1u << 13)
#define RCC_APBENR1_SPI2EN (1u << 14)
#define RCC_APBENR1_SPI3EN (1u << 15)
#define RCC_APBENR1_CRSEN (1u << 16)
#define RCC_APBENR1_USART2EN (1u << 17)
#define RCC_APBENR1_USART3EN (1u << 18)
#define RCC_APBENR1_USART4EN (1u << 19)
#define RCC_APBENR1_LPUART1EN (1u << 20)
#define RCC_APBENR1_I2C1EN (1u << 21)
#define RCC_APBENR1_I2C2EN (1u << 22)
#define RCC_APBENR1_I2C3EN (1u << 23)
#define RCC_APBENR1_CECEN (1u << 24)
#define RCC_APBENR1_UCPD1EN (1u << 25)
#define RCC_APBENR1_UCPD2EN (1u << 26)
#define RCC_APBENR1_DBGEN (1u << 27)
#define RCC_APBENR1_PWREN (1u << 28)
#define RCC_APBENR1_DAC1EN (1u << 29)
#define RCC_APBENR1_LPTIM2EN (1u << 30)
#define RCC_APBENR1_LPTIM1EN (1u << 31)
#define RCC_APBENR2_SYSCFGEN (1u << 0)
#define RCC_APBENR2_TIM1EN (1u << 11)
#define RCC_APBENR2_SPI1EN (1u << 12)
#define RCC_APBENR2_USART1EN (1u << 14)
#define RCC_APBENR2_TIM14EN (1u << 15)
#define RCC_APBENR2_TIM15EN (1u << 16)
#define RCC_APBENR2_TIM16EN (1u << 17)
#define RCC_APBENR2_TIM17EN (1u << 18)
#define RCC_APBENR2_ADCEN (1u << 20)
#define RCC_CSR_LSION (1u << 0)
#define RCC_CSR_LSIRDY (1u << 1)
#define RCC_CSR_RMVF (1u << 23)
#define RCC_CSR_OBLRSTF (1u << 25)
#define RCC_CSR_PINRSTF (1u << 26)
#define RCC_CSR_PWRRSTF (1u << 27)
#define RCC_CSR_SFTRSTF (1u << 28)
#define RCC_CSR_IWDGRSTF (1u << 29)
#define RCC_CSR_WWDGRSTF (1u << 30)
#define RCC_CSR_LPWRRSTF (1u << 31)
typedef struct {
    volatile uint32_t MODER;   /* 0x00 */
    volatile uint32_t OTYPER;   /* 0x04 */
    volatile uint32_t OSPEEDR;   /* 0x08 */
    volatile uint32_t PUPDR;   /* 0x0c */
    volatile uint32_t IDR;   /* 0x10 */
    volatile uint32_t ODR;   /* 0x14 */
    volatile uint32_t BSRR;   /* 0x18 */
    volatile uint32_t LCKR;   /* 0x1c */
    volatile uint32_t AFRL;   /* 0x20 */
    volatile uint32_t AFRH;   /* 0x24 */
} GPIO_t;
typedef struct {
    volatile uint32_t CR1;   /* 0x00 */
    volatile uint32_t CR2;   /* 0x04 */
    volatile uint32_t OAR1;   /* 0x08 */
    volatile uint32_t OAR2;   /* 0x0c */
    volatile uint32_t TIMINGR;   /* 0x10 */
    volatile uint32_t TIMEOUTR;   /* 0x14 */
    volatile uint32_t ISR;   /* 0x18 */
    volatile uint32_t ICR;   /* 0x1c */
    volatile uint32_t PECR;   /* 0x20 */
    volatile uint32_t RXDR;   /* 0x24 */
    volatile uint32_t TXDR;   /* 0x28 */
} I2C_t;
#define I2C_CR1_PE (1u << 0)
#define I2C_CR1_TXIE (1u << 1)
#define I2C_CR1_RXIE (1u << 2)
#define I2C_CR1_ADDRIE (1u << 3)
#define I2C_CR1_NACKIE (1u << 4)
#define I2C_CR1_STOPIE (1u << 5)
#define I2C_CR1_TCIE (1u << 6)
#define I2C_CR1_ERRIE (1u << 7)
#define I2C_CR1_ANFOFF (1u << 12)
#define I2C_CR1_TXDMAEN (1u << 14)
#define I2C_CR1_RXDMAEN (1u << 15)
#define I2C_CR1_SBC (1u << 16)
#define I2C_CR1_NOSTRETCH (1u << 17)
#define I2C_CR1_WUPEN (1u << 18)
#define I2C_CR1_GCEN (1u << 19)
#define I2C_CR1_SMBHEN (1u << 20)
#define I2C_CR1_SMBDEN (1u << 21)
#define I2C_CR1_ALERTEN (1u << 22)
#define I2C_CR1_PECEN (1u << 23)
#define I2C_CR2_RD_WRN (1u << 10)
#define I2C_CR2_ADD10 (1u << 11)
#define I2C_CR2_HEAD10R (1u << 12)
#define I2C_CR2_START (1u << 13)
#define I2C_CR2_STOP (1u << 14)
#define I2C_CR2_NACK (1u << 15)
#define I2C_CR2_NBYTES_Pos 16
#define I2C_CR2_RELOAD (1u << 24)
#define I2C_CR2_AUTOEND (1u << 25)
#define I2C_CR2_PECBYTE (1u << 26)
#define I2C_OAR1_OA1MODE (1u << 10)
#define I2C_OAR1_OA1EN (1u << 15)
#define I2C_OAR2_OA2_Pos 1
#define I2C_OAR2_OA2MSK_Pos 8
#define I2C_OAR2_OA2EN (1u << 15)
#define I2C_TIMINGR_SCLL_Pos 0
#define I2C_TIMINGR_SCLH_Pos 8
#define I2C_TIMINGR_SDADEL_Pos 16
#define I2C_TIMINGR_SCLDEL_Pos 20
#define I2C_TIMINGR_PRESC_Pos 28
#define I2C_TIMEOUTR_TIMEOUTA_Pos 0
#define I2C_TIMEOUTR_TIDLE (1u << 12)
#define I2C_TIMEOUTR_TIMOUTEN (1u << 15)
#define I2C_TIMEOUTR_TIMEOUTB_Pos 16
#define I2C_TIMEOUTR_TEXTEN (1u << 31)
#define I2C_ISR_ADDCODE_Pos 17
#define I2C_ISR_DIR (1u << 16)
#define I2C_ISR_BUSY (1u << 15)
#define I2C_ISR_ALERT (1u << 13)
#define I2C_ISR_TIMEOUT (1u << 12)
#define I2C_ISR_PECERR (1u << 11)
#define I2C_ISR_OVR (1u << 10)
#define I2C_ISR_ARLO (1u << 9)
#define I2C_ISR_BERR (1u << 8)
#define I2C_ISR_TCR (1u << 7)
#define I2C_ISR_TC (1u << 6)
#define I2C_ISR_STOPF (1u << 5)
#define I2C_ISR_NACKF (1u << 4)
#define I2C_ISR_ADDR (1u << 3)
#define I2C_ISR_RXNE (1u << 2)
#define I2C_ISR_TXIS (1u << 1)
#define I2C_ISR_TXE (1u << 0)
#define I2C_ICR_ALERTCF (1u << 13)
#define I2C_ICR_TIMOUTCF (1u << 12)
#define I2C_ICR_PECCF (1u << 11)
#define I2C_ICR_OVRCF (1u << 10)
#define I2C_ICR_ARLOCF (1u << 9)
#define I2C_ICR_BERRCF (1u << 8)
#define I2C_ICR_STOPCF (1u << 5)
#define I2C_ICR_NACKCF (1u << 4)
#define I2C_ICR_ADDRCF (1u << 3)
#define I2C_PECR_PEC_Pos 0
#define I2C_RXDR_RXDATA_Pos 0
#define I2C_TXDR_TXDATA_Pos 0
typedef struct {
    volatile uint32_t ISR;   /* 0x00 */
    uint32_t _0[1];
    volatile uint32_t CR;   /* 0x08 */
    volatile uint32_t CFGR1;   /* 0x0c */
    volatile uint32_t CFGR2;   /* 0x10 */
    volatile uint32_t SMPR;   /* 0x14 */
    uint32_t _1[4];
    volatile uint32_t CHSELR;   /* 0x28 */
    uint32_t _2[5];
    volatile uint32_t DR;   /* 0x40 */
} ADC_t;
#define ADC_ISR_ADRDY (1u << 0)
#define ADC_ISR_EOSMP (1u << 1)
#define ADC_ISR_EOC (1u << 2)
#define ADC_ISR_EOS (1u << 3)
#define ADC_ISR_OVR (1u << 4)
#define ADC_ISR_AWD1 (1u << 7)
#define ADC_ISR_AWD2 (1u << 8)
#define ADC_ISR_AWD3 (1u << 9)
#define ADC_ISR_EOCAL (1u << 11)
#define ADC_ISR_CCRDY (1u << 13)
#define ADC_CR_ADEN (1u << 0)
#define ADC_CR_ADDIS (1u << 1)
#define ADC_CR_ADSTART (1u << 2)
#define ADC_CR_ADSTP (1u << 4)
#define ADC_CR_ADVREGEN (1u << 28)
#define ADC_CR_ADCAL (1u << 31)
#define ADC_CFGR1_DMAEN (1u << 0)
#define ADC_CFGR1_DMACFG (1u << 1)
#define ADC_CFGR1_SCANDIR (1u << 2)
#define ADC_CFGR1_RES_Pos 3
#define ADC_CFGR1_ALIGN (1u << 5)
#define ADC_CFGR1_EXTSEL_Pos 6
#define ADC_CFGR1_EXTEN_Pos 10
#define ADC_CFGR1_OVRMOD (1u << 12)
#define ADC_CFGR1_CONT (1u << 13)
#define ADC_CFGR1_WAIT (1u << 14)
#define ADC_CFGR1_AUTOFF (1u << 15)
#define ADC_CFGR1_DISCEN (1u << 16)
#define ADC_CFGR1_CHSELRMOD (1u << 21)
#define ADC_CFGR1_AWD1EN (1u << 23)
#define ADC_CFGR2_OVSE (1u << 0)
#define ADC_CFGR2_OVSR_Pos 2
#define ADC_CFGR2_OVSS_Pos 5
#define ADC_CFGR2_TOVS (1u << 9)
#define ADC_CFGR2_LFTRIG (1u << 29)
#define ADC_CFGR2_CKMODE_Pos 30
#define ADC_SMPR_SMP1_Pos 0
#define ADC_SMPR_SMP2_Pos 4
#define ADC_SMPR_SMPSEL0 (1u << 8)
#define ADC_SMPR_SMPSEL1 (1u << 9)
#define ADC_SMPR_SMPSEL2 (1u << 10)
#define ADC_SMPR_SMPSEL3 (1u << 11)
#define ADC_SMPR_SMPSEL4 (1u << 12)
#define ADC_SMPR_SMPSEL5 (1u << 13)
#define ADC_SMPR_SMPSEL6 (1u << 14)
#define ADC_SMPR_SMPSEL7 (1u << 15)
#define ADC_SMPR_SMPSEL8 (1u << 16)
#define ADC_SMPR_SMPSEL9 (1u << 17)
#define ADC_SMPR_SMPSEL10 (1u << 18)
#define ADC_SMPR_SMPSEL11 (1u << 19)
#define ADC_SMPR_SMPSEL12 (1u << 20)
#define ADC_SMPR_SMPSEL13 (1u << 21)
#define ADC_SMPR_SMPSEL14 (1u << 22)
#define ADC_SMPR_SMPSEL15 (1u << 23)
#define ADC_SMPR_SMPSEL16 (1u << 24)
#define ADC_SMPR_SMPSEL17 (1u << 25)
#define ADC_SMPR_SMPSEL18 (1u << 26)
#define ADC_CHSELR_CHSEL0 (1u << 0)
#define ADC_CHSELR_CHSEL1 (1u << 1)
#define ADC_CHSELR_CHSEL2 (1u << 2)
#define ADC_CHSELR_CHSEL3 (1u << 3)
#define ADC_CHSELR_CHSEL4 (1u << 4)
#define ADC_CHSELR_CHSEL5 (1u << 5)
#define ADC_CHSELR_CHSEL6 (1u << 6)
#define ADC_CHSELR_CHSEL7 (1u << 7)
#define ADC_CHSELR_CHSEL8 (1u << 8)
#define ADC_CHSELR_CHSEL9 (1u << 9)
#define ADC_CHSELR_CHSEL10 (1u << 10)
#define ADC_CHSELR_CHSEL11 (1u << 11)
#define ADC_CHSELR_CHSEL12 (1u << 12)
#define ADC_CHSELR_CHSEL13 (1u << 13)
#define ADC_CHSELR_CHSEL14 (1u << 14)
#define ADC_CHSELR_CHSEL15 (1u << 15)
#define ADC_CHSELR_CHSEL16 (1u << 16)
#define ADC_CHSELR_CHSEL17 (1u << 17)
#define ADC_CHSELR_CHSEL18 (1u << 18)
typedef struct {
    volatile uint32_t CR;   /* 0x00 */
    uint32_t _0[1];
    volatile uint32_t DHR12R1;   /* 0x08 */
    uint32_t _1[12];
    volatile uint32_t MCR;   /* 0x3c */
} DAC_t;
#define DAC_CR_EN1 (1u << 0)
#define DAC_CR_TEN1 (1u << 1)
#define DAC_CR_TSEL1_Pos 2
#define DAC_CR_WAVE1_Pos 6
#define DAC_CR_DMAEN1 (1u << 12)
#define DAC_CR_DMAUDRIE1 (1u << 13)
#define DAC_CR_CEN1 (1u << 14)
#define DAC_CR_EN2 (1u << 16)
#define DAC_CR_TEN2 (1u << 17)
#define DAC_CR_TSEL2_Pos 18
#define DAC_CR_WAVE2_Pos 22
#define DAC_CR_DMAEN2 (1u << 28)
#define DAC_CR_DMAUDRIE2 (1u << 29)
#define DAC_CR_CEN2 (1u << 30)
#define DAC_DHR12R1_DACC1DHR_Pos 0
#define DAC_MCR_MODE1_Pos 0
#define DAC_MCR_MODE2_Pos 16
typedef struct {
    volatile uint32_t CR1;   /* 0x00 */
    uint32_t _0[2];
    volatile uint32_t DIER;   /* 0x0c */
    volatile uint32_t SR;   /* 0x10 */
    volatile uint32_t EGR;   /* 0x14 */
    volatile uint32_t CCMR1;   /* 0x18 */
    uint32_t _1[1];
    volatile uint32_t CCER;   /* 0x20 */
    volatile uint32_t CNT;   /* 0x24 */
    volatile uint32_t PSC;   /* 0x28 */
    volatile uint32_t ARR;   /* 0x2c */
    uint32_t _2[1];
    volatile uint32_t CCR1;   /* 0x34 */
} TIM_t;
#define TIM_CR1_CEN (1u << 0)
#define TIM_CR1_UDIS (1u << 1)
#define TIM_CR1_URS (1u << 2)
#define TIM_CR1_OPM (1u << 3)
#define TIM_CR1_DIR (1u << 4)
#define TIM_CR1_CMS_Pos 5
#define TIM_CR1_ARPE (1u << 7)
#define TIM_CR1_CKD_Pos 8
#define TIM_CR1_UIFREMAP (1u << 11)
#define TIM_DIER_UIE (1u << 0)
#define TIM_DIER_CC1IE (1u << 1)
#define TIM_DIER_CC2IE (1u << 2)
#define TIM_DIER_CC3IE (1u << 3)
#define TIM_DIER_CC4IE (1u << 4)
#define TIM_DIER_TIE (1u << 6)
#define TIM_DIER_UDE (1u << 8)
#define TIM_DIER_CC1DE (1u << 9)
#define TIM_DIER_CC2DE (1u << 10)
#define TIM_DIER_CC3DE (1u << 11)
#define TIM_DIER_CC4DE (1u << 12)
#define TIM_DIER_TDE (1u << 14)
#define TIM_SR_UIF (1u << 0)
#define TIM_SR_CC1IF (1u << 1)
#define TIM_SR_CC2IF (1u << 2)
#define TIM_SR_CC3IF (1u << 3)
#define TIM_SR_CC4IF (1u << 4)
#define TIM_SR_TIF (1u << 6)
#define TIM_SR_CC1OF (1u << 9)
#define TIM_SR_CC2OF (1u << 10)
#define TIM_SR_CC3OF (1u << 11)
#define TIM_SR_CC4OF (1u << 12)
#define TIM_EGR_UG (1u << 0)
#define TIM_EGR_CC1G (1u << 1)
#define TIM_EGR_CC2G (1u << 2)
#define TIM_EGR_CC3G (1u << 3)
#define TIM_EGR_CC4G (1u << 4)
#define TIM_EGR_TG (1u << 6)
#define TIM_CCMR1_OC2M_3 (1u << 24)
#define TIM_CCMR1_OC1M_3 (1u << 16)
#define TIM_CCMR1_OC2CE (1u << 15)
#define TIM_CCMR1_OC2M_Pos 12
#define TIM_CCMR1_OC2PE (1u << 11)
#define TIM_CCMR1_OC2FE (1u << 10)
#define TIM_CCMR1_CC2S_Pos 8
#define TIM_CCMR1_OC1CE (1u << 7)
#define TIM_CCMR1_OC1PE (1u << 3)
#define TIM_CCMR1_OC1FE (1u << 2)
#define TIM_CCMR1_CC1S_Pos 0
#define TIM_CCER_CC1E (1u << 0)
#define TIM_CCER_CC1P (1u << 1)
#define TIM_CCER_CC1NP (1u << 3)
#define TIM_CCER_CC2E (1u << 4)
#define TIM_CCER_CC2P (1u << 5)
#define TIM_CCER_CC2NP (1u << 7)
#define TIM_CCER_CC3E (1u << 8)
#define TIM_CCER_CC3P (1u << 9)
#define TIM_CCER_CC3NP (1u << 11)
#define TIM_CCER_CC4E (1u << 12)
#define TIM_CCER_CC4P (1u << 13)
#define TIM_CCER_CC4NP (1u << 15)
#define TIM_CNT_CNT_H_Pos 16
#define TIM_CNT_CNT_L_Pos 0
#define TIM_PSC_PSC_Pos 0
#define TIM_ARR_ARR_Pos 0
#define TIM_CCR1_CCR1_Pos 0
typedef struct {
    volatile uint32_t KR;   /* 0x00 */
    volatile uint32_t PR;   /* 0x04 */
    volatile uint32_t RLR;   /* 0x08 */
    volatile uint32_t SR;   /* 0x0c */
    volatile uint32_t WINR;   /* 0x10 */
} IWDG_t;
#define IWDG_KR_KEY_Pos 0
#define IWDG_PR_PR_Pos 0
#define IWDG_RLR_RL_Pos 0
#define IWDG_SR_PVU (1u << 0)
#define IWDG_SR_RVU (1u << 1)
#define IWDG_SR_WVU (1u << 2)
#define IWDG_WINR_WIN_Pos 0
typedef struct {
    volatile uint32_t CR1;   /* 0x00 */
    volatile uint32_t CR2;   /* 0x04 */
    volatile uint32_t CR3;   /* 0x08 */
    volatile uint32_t BRR;   /* 0x0c */
    uint32_t _0[3];
    volatile uint32_t ISR;   /* 0x1c */
    volatile uint32_t ICR;   /* 0x20 */
    volatile uint32_t RDR;   /* 0x24 */
    volatile uint32_t TDR;   /* 0x28 */
} USART_t;
#define USART_CR1_UE (1u << 0)
#define USART_CR1_UESM (1u << 1)
#define USART_CR1_RE (1u << 2)
#define USART_CR1_TE (1u << 3)
#define USART_CR1_IDLEIE (1u << 4)
#define USART_CR1_RXFNEIE (1u << 5)
#define USART_CR1_TCIE (1u << 6)
#define USART_CR1_TXFNFIE (1u << 7)
#define USART_CR1_PEIE (1u << 8)
#define USART_CR1_PS (1u << 9)
#define USART_CR1_PCE (1u << 10)
#define USART_CR1_WAKE (1u << 11)
#define USART_CR1_M0 (1u << 12)
#define USART_CR1_MME (1u << 13)
#define USART_CR1_CMIE (1u << 14)
#define USART_CR1_OVER8 (1u << 15)
#define USART_CR1_DEDT_Pos 16
#define USART_CR1_DEAT_Pos 21
#define USART_CR1_RTOIE (1u << 26)
#define USART_CR1_EOBIE (1u << 27)
#define USART_CR1_FIFOEN (1u << 29)
#define USART_CR1_TXFEIE (1u << 30)
#define USART_CR1_RXFFIE (1u << 31)
#define USART_CR2_SLVEN (1u << 0)
#define USART_CR2_DIS_NSS (1u << 3)
#define USART_CR2_LBDL (1u << 5)
#define USART_CR2_LBDIE (1u << 6)
#define USART_CR2_LBCL (1u << 8)
#define USART_CR2_CPHA (1u << 9)
#define USART_CR2_CPOL (1u << 10)
#define USART_CR2_CLKEN (1u << 11)
#define USART_CR2_STOP_Pos 12
#define USART_CR2_LINEN (1u << 14)
#define USART_CR2_SWAP (1u << 15)
#define USART_CR2_RXINV (1u << 16)
#define USART_CR2_TXINV (1u << 17)
#define USART_CR2_DATAINV (1u << 18)
#define USART_CR2_MSBFIRST (1u << 19)
#define USART_CR2_ABREN (1u << 20)
#define USART_CR2_ABRMOD_Pos 21
#define USART_CR2_RTOEN (1u << 23)
#define USART_CR3_EIE (1u << 0)
#define USART_CR3_IREN (1u << 1)
#define USART_CR3_IRLP (1u << 2)
#define USART_CR3_HDSEL (1u << 3)
#define USART_CR3_NACK (1u << 4)
#define USART_CR3_SCEN (1u << 5)
#define USART_CR3_DMAR (1u << 6)
#define USART_CR3_DMAT (1u << 7)
#define USART_CR3_RTSE (1u << 8)
#define USART_CR3_CTSE (1u << 9)
#define USART_CR3_CTSIE (1u << 10)
#define USART_CR3_ONEBIT (1u << 11)
#define USART_CR3_OVRDIS (1u << 12)
#define USART_CR3_DDRE (1u << 13)
#define USART_CR3_DEM (1u << 14)
#define USART_CR3_DEP (1u << 15)
#define USART_CR3_SCARCNT_Pos 17
#define USART_CR3_WUS_Pos 20
#define USART_CR3_WUFIE (1u << 22)
#define USART_CR3_TXFTIE (1u << 23)
#define USART_CR3_TCBGTIE (1u << 24)
#define USART_CR3_RXFTCFG_Pos 25
#define USART_CR3_RXFTIE (1u << 28)
#define USART_CR3_TXFTCFG_Pos 29
#define USART_BRR_BRR_Pos 0
#define USART_ISR_PE (1u << 0)
#define USART_ISR_FE (1u << 1)
#define USART_ISR_NE (1u << 2)
#define USART_ISR_ORE (1u << 3)
#define USART_ISR_IDLE (1u << 4)
#define USART_ISR_RXFNE (1u << 5)
#define USART_ISR_TC (1u << 6)
#define USART_ISR_TXFNF (1u << 7)
#define USART_ISR_LBDF (1u << 8)
#define USART_ISR_CTSIF (1u << 9)
#define USART_ISR_CTS (1u << 10)
#define USART_ISR_RTOF (1u << 11)
#define USART_ISR_EOBF (1u << 12)
#define USART_ISR_UDR (1u << 13)
#define USART_ISR_ABRE (1u << 14)
#define USART_ISR_ABRF (1u << 15)
#define USART_ISR_BUSY (1u << 16)
#define USART_ISR_SBKF (1u << 18)
#define USART_ISR_RWU (1u << 19)
#define USART_ISR_WUF (1u << 20)
#define USART_ISR_TEACK (1u << 21)
#define USART_ISR_REACK (1u << 22)
#define USART_ISR_TXFE (1u << 23)
#define USART_ISR_RXFF (1u << 24)
#define USART_ISR_TCBGT (1u << 25)
#define USART_ISR_RXFT (1u << 26)
#define USART_ISR_TXFT (1u << 27)
#define USART_ICR_PECF (1u << 0)
#define USART_ICR_FECF (1u << 1)
#define USART_ICR_NECF (1u << 2)
#define USART_ICR_ORECF (1u << 3)
#define USART_ICR_IDLECF (1u << 4)
#define USART_ICR_TXFECF (1u << 5)
#define USART_ICR_TCCF (1u << 6)
#define USART_ICR_TCBGTCF (1u << 7)
#define USART_ICR_LBDCF (1u << 8)
#define USART_ICR_CTSCF (1u << 9)
#define USART_ICR_RTOCF (1u << 11)
#define USART_ICR_EOBCF (1u << 12)
#define USART_ICR_UDRCF (1u << 13)
#define USART_ICR_CMCF (1u << 17)
#define USART_ICR_WUCF (1u << 20)
#define USART_RDR_RDR_Pos 0
#define USART_TDR_TDR_Pos 0
typedef struct {
    uint32_t _0[1];
    volatile uint32_t FTSR1;   /* 0x4 */
    uint32_t _1[2];
    volatile uint32_t FPR1;   /* 0x10 */
    uint32_t _2[19];
    volatile uint32_t EXTICR1;   /* 0x60 */
    uint32_t _3[7];
    volatile uint32_t IMR1;   /* 0x80 */
} EXTI_t;

/* Not from that crate, whose G0B1 part lacks it: address and bits of the STM32G071 in the same crate; both chips share the manual RM0444. */
typedef struct {
    volatile uint32_t CFGR1;   /* 0x00 */
} SYSCFG_t;
#define SYSCFG_CFGR1_UCPD1_STROBE (1u << 9)
#define SYSCFG_CFGR1_UCPD2_STROBE (1u << 10)
#define SYSCFG ((SYSCFG_t *)0x40010000)
#define RCC ((RCC_t *)0x40021000)
#define EXTI ((EXTI_t *)0x40021800)
#define GPIOA ((GPIO_t *)0x50000000)
#define GPIOB ((GPIO_t *)0x50000400)
#define GPIOC ((GPIO_t *)0x50000800)
#define GPIOD ((GPIO_t *)0x50000c00)
#define GPIOF ((GPIO_t *)0x50001400)
#define I2C1 ((I2C_t *)0x40005400)
#define I2C2 ((I2C_t *)0x40005800)
#define ADC ((ADC_t *)0x40012400)
#define DAC ((DAC_t *)0x40007400)
#define TIM3 ((TIM_t *)0x40000400)
#define TIM6 ((TIM_t *)0x40001000)
#define IWDG ((IWDG_t *)0x40003000)
#define USART1 ((USART_t *)0x40013800)
#define IRQ_TIM6 17
