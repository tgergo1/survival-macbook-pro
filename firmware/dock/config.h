/* Written by gen_config.py. Do not edit. */
#pragma once
#include <stdint.h>
#define N_BOARDS 14
#define PIN_5V_MON GPIOA, 1
#define PIN_CHG_REQ GPIOB, 12
#define PIN_GATE_FLT_N GPIOA, 15
#define PIN_GB_SEE GPIOC, 13
#define PIN_GD_SEE GPIOC, 14
#define PIN_GS_SEE GPIOC, 15
#define PIN_HACKRF_REQ GPIOB, 4
#define PIN_HACKRF_TX_REQ GPIOD, 0
#define PIN_HOST_RX GPIOA, 10
#define PIN_HOST_TX GPIOA, 9
#define PIN_HUB_SCL GPIOB, 10
#define PIN_HUB_SDA GPIOB, 11
#define PIN_KRAKEN_REQ GPIOB, 3
#define PIN_LINUX_OFF_N GPIOD, 1
#define PIN_LINUX_REQ GPIOB, 5
#define PIN_MACC_BACK_ON GPIOB, 14
#define PIN_MACC_SRC_REQ GPIOB, 15
#define PIN_MACD_ON GPIOB, 13
#define PIN_MAC_CONV_REQ GPIOC, 6
#define PIN_MAC_IMON GPIOA, 2
#define PIN_MAC_VSET GPIOA, 6
#define PIN_NTC_FRONT GPIOA, 3
#define PIN_NTC_REAR GPIOA, 5
#define PIN_PD_IRQ_N GPIOA, 8
#define PIN_PD_SCL GPIOB, 8
#define PIN_PD_SDA GPIOB, 9
#define PIN_POWER_OK GPIOB, 0
#define PIN_ROM_LOCK GPIOA, 11
#define PIN_SEE_15V GPIOF, 1
#define PIN_SEE_20V GPIOA, 12
#define PIN_SEE_9V GPIOF, 0
#define PIN_SEE_EPR GPIOB, 1
#define PIN_SHED_ARM GPIOB, 2
#define PIN_SHED_REF GPIOA, 4
#define PIN_SILENCE_N GPIOC, 7
#define PIN_USB_HACKRF_SEL GPIOD, 3
#define PIN_USB_HUB_RUN GPIOD, 2
#define PIN_USB_KRAKEN_OFF GPIOB, 7
#define PIN_USB_KRAKEN_SEL GPIOB, 6
#define PIN_VCHG_DIV GPIOA, 7
#define PIN_VSYS_MON GPIOA, 0
#define B_KRAKENSDR 0   /* KrakenSDR (5 tuners, onboard hub) */
#define B_LINUX_COMPUTER 1   /* Linux computer (CM5, clock capped) */
#define B_LTE 2   /* LTE + GNSS modem (est., LTE active) */
#define B_DOCK_BOARD 3   /* Dock board (controllers, USB 2.0 hub) */
#define B_HACKRF 4   /* HackRF (RX) */
#define B_HACKRF_FRONT_END 5   /* HackRF front end (amplifier, filters) */
#define B_WI_FI_ADAPTER 6   /* Wi-Fi adapter */
#define B_AIRSPY_HF_DISCOVERY 7   /* Airspy HF+ Discovery */
#define B_FANS 8   /* Fans (PWM) */
#define B_PROXMARK3_RDV4 9   /* Proxmark3 RDV4 */
#define B_TRUE_HEADING_UNIT 10   /* True-heading unit (on the array) */
#define B_FLIPPER_ZERO 11   /* Flipper Zero */
#define B_LORA_NODE 12   /* LoRa node (RX) */
#define B_BLE_SNIFFER 13   /* BLE sniffer */
#define M_ALWAYS 0x108
#define M_SILENCED 0x3a44
#define M_VICTIMS 0x10
#define M_TX_RISK 0x1844
#define M_HUB_ORDER 0x2d7   /* boards that may be shed */
static const int32_t LOAD_UW[14] = {11000000, 5000000, 4000000, 2700000, 2500000, 600000, 2000000, 1000000, 3250000, 800000, 700000, 300000, 200000, 100000};
static const uint8_t SHED_ORDER[7] = {2, 4, 6, 9, 0, 1, 7};
static const uint8_t HEAT_ORDER[7] = {0, 2, 4, 6, 9, 1, 7};
static const uint8_t START_ORDER[14] = {13, 12, 11, 5, 10, 9, 7, 6, 4, 3, 8, 2, 1, 0};
static const uint8_t COMPANION[2][2] = {{5, 4}, {10, 0}};
static const uint8_t HUB_SWITCH[9] = {2, 5, 6, 7, 9, 10, 11, 12, 13};
#define HUB_WIFI_SEL 9
static const uint8_t MAC_V[5] = {28, 20, 15, 9, 5};
#define EFF_5V_PM 910
#define EFF_MAC_PM 970
#define EFF_BACK_PM 930
#define HEADROOM_PM 100
#define OVERHEAD_UW 1000000
#define MAC_MAX_UW 140000000
#define TRIM_MAC_UW 60000000
#define SURGE_PM 250
#define RIPPLE_PM 30
#define FAN_BATTERY_PM 690
#define FANS_BATTERY_UW 1067654
#define SHED_DROP_PM 100
#define T_FAN 4000   /* 0.01 C */
#define T_SHED 6200   /* 0.01 C */
#define T_BACK 5200   /* 0.01 C */
#define T_TRIM 4800   /* 0.01 C */
#define T_TRIM_BACK 4500   /* 0.01 C */
#define T_STILL 1000   /* 0.01 C */
#define T_AIR 1500   /* 0.01 C */
#define COLD_GAP 300   /* 0.01 C */
#define PD_CHG 0x20
#define PD_MCC 0x21
#define PD_MCD 0x23
#define HUB_EXPANDER 0x20
#define HUB_FANS 0x2e
#define HUB_FRONT_END 0x38
static const int16_t COLD_MIN[14] = {0, -2000, -3500, -10000, 0, -10000, 0, 0, -10000, 0, -10000, -10000, -10000, -10000};
#define NTC_T0 -45
static const uint16_t NTC_CODE[171] = {4026, 4021, 4015, 4009, 4002, 3996, 3988, 3981, 3972, 3964, 3955, 3945, 3935, 3924, 3912, 3900, 3887, 3874, 3860, 3845, 3830, 3813, 3796, 3778, 3760, 3740, 3720, 3698, 3676, 3653, 3629, 3604, 3578, 3551, 3524, 3495, 3465, 3435, 3403, 3371, 3337, 3303, 3267, 3231, 3194, 3156, 3118, 3078, 3038, 2997, 2955, 2913, 2870, 2826, 2782, 2738, 2693, 2648, 2602, 2556, 2510, 2464, 2417, 2371, 2324, 2278, 2231, 2185, 2139, 2093, 2048, 2002, 1957, 1913, 1868, 1825, 1781, 1739, 1697, 1655, 1614, 1574, 1534, 1495, 1456, 1419, 1382, 1346, 1310, 1275, 1241, 1208, 1175, 1143, 1112, 1081, 1052, 1023, 994, 967, 940, 914, 888, 863, 839, 815, 792, 770, 748, 727, 707, 687, 668, 649, 631, 613, 596, 579, 563, 547, 532, 517, 502, 488, 475, 462, 449, 436, 424, 413, 401, 390, 380, 369, 359, 350, 340, 331, 322, 314, 305, 297, 289, 282, 274, 267, 260, 253, 247, 240, 234, 228, 222, 217, 211, 206, 201, 196, 191, 186, 181, 177, 173, 168, 164, 160, 156, 153, 149, 145, 142};
