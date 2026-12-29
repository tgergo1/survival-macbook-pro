/* Firmware of the dock board's microcontroller (STM32G0B1, sheet 6 of hardware/dock). First version, run only on the
 * emulated chip in emulator/, never on hardware.
 *
 * Every 5 ms: read the switches, voltages and temperatures; ask the three USB PD controllers what is plugged in; let logic.c
 * decide; set the load switches, the Mac's supply, the blowers and the fast shut-off; talk to the Mac over a serial line.
 *
 * Things that must happen in this order when a charger is pulled (hardware/dock/README.md): the Mac's supply and the big loads
 * are asked off first, and only then is the fast shut-off disarmed, or they would come back on without a charger.
 *
 * What protects the Mac does not depend on this program: the PD controller's own outputs set the highest voltage its port can
 * reach, and a second barrier keeps a charger's voltage out of both ports (sheet 9). This program only looks whether all of that is still
 * whole, and takes the charger or the Mac's supply away if it is not. */
#include <string.h>
#include "logic.h"
#include "stm32g0b1.h"

#define TICK_US 5000
#define MIN_CHARGER_W 27                 /* a weaker source than this is no help beside the Mac's two ports */
#define LINUX_OFF_TICKS 6000             /* 30 s for the Linux computer to shut down when the user switches it off */
#define GRANT_TICKS 2000                 /* transmit permissions lapse 10 s after the Mac last asked */
#define RAISE_TICKS 10                   /* 50 ms from a higher contract to the higher voltage: the port's own limit has moved up by then */
#define TRIP_TICKS 2000                  /* 10 s with the least load after the 5 V were bad or the board too hot, twice as long each time it happens again */
#define TRIP_MOST 6                      /* ... but at most 2^6 times 10 s */
#define QUIET_TICKS 120000               /* 10 min without a trip and the count starts again */
#define FAULT_TICKS 200                  /* a gate that reports a fault for 1 s keeps the charger out until it is pulled */
#define LOOK_TICKS 4                     /* 20 ms for the space between two MOSFETs to empty */
#define LOOK_AGAIN 720000                /* the ways back are looked at when the sled starts and every hour while it runs from the Mac */
#define LOOK_LOAD_UW 10000000            /* ... with no more load than one of the Mac's ports carries alone */
#define LOOK_WAIT 400                    /* at start, boards wait up to 2 s for the first look */
#define OPEN_TICKS 20                    /* 100 ms from the converter's start to the opening of the Mac's gate: time to look between its MOSFETs */
#define STEP_TICKS 200                   /* 1 s: the PD controller's voltage step and the contract may differ no longer */
#define ROLE_TICKS 200                   /* the Mac is asked once a second to be the USB host */
#define AWAY_TICKS 1000                  /* 5 s without a USB host on the charging port, and the HackRF moves to the hub on the data port */
#define SET_ONE(port, n) ((port)->BSRR = 1u << (n))
#define SET_(port, n, v) ((port)->BSRR = 1u << ((n) + ((v) ? 0 : 16)))
#define SET(pin, v) SET_(pin, v)
#define GET_(port, n) (((port)->IDR >> (n)) & 1u)
#define GET(pin) GET_(pin)
#define MODE_(port, n, m) ((port)->MODER = ((port)->MODER & ~(3u << 2 * (n))) | (uint32_t)(m) << 2 * (n))
#define MODE(pin, m) MODE_(pin, m)       /* 0 input, 1 output, 2 alternate, 3 analog */
#define AF_(port, n, f) (*((n) < 8 ? &(port)->AFRL : &(port)->AFRH) |= (uint32_t)(f) << 4 * ((n) & 7))
#define AF(pin, f) AF_(pin, f)
#define OD_(port, n) ((port)->OTYPER |= 1u << (n))
#define OD(pin) OD_(pin)

static dock_t dock;
static uint32_t errors, now;                /* failed bus transfers; ticks since start */
static set_t want = (1u << N_BOARDS) - 1, tx_requests;
static bool exposed = true, to_linux = true;
static uint32_t asked_at, linux_off_at, path_at;
static uint8_t path;                                     /* the HackRF's way: 0 straight, 1 the 1090 MHz filter, 2 the high-pass */
static bool linux_stopping, hackrf_on_hub;
static uint32_t trips;                      /* how often the 5 V were bad or the board too hot */
/* What is no longer whole, as the Mac is told: a gate's own fault line, the first barrier of the charging and of the data port, the MOSFET that
 * feeds the Mac, the PD controller's step above or below the contract */
enum { WEAK_LINE = 1, WEAK_GB = 2, WEAK_GD = 4, WEAK_GS = 8, WEAK_HIGH = 16, WEAK_LOW = 32 };
static uint8_t weak;

/* ------------------------------------------------------------------ I2C */
/* A chip that was answering when this one restarted, or that a disturbance threw out of step, can hold the data line low for ever: it still waits for the
 * clocks of its byte. No transfer can start then, not even one that would reset it. Up to nine clocks by hand let it finish, and a stop condition ends it. */
static void quarter(void) { for (volatile uint32_t n = 0; n < 5; n++) {} }          /* some 5 us */

static void unstick(GPIO_t *port, uint32_t scl, uint32_t sda) {
    if (GET_(port, sda)) return;                         /* the usual case */
    SET_(port, scl, 1), SET_(port, sda, 1);              /* open drain: let go */
    MODE_(port, scl, 1), MODE_(port, sda, 1);
    for (uint32_t n = 0; n < 9 && !GET_(port, sda); n++) {
        SET_(port, scl, 0), quarter();
        SET_(port, scl, 1), quarter();
    }
    SET_(port, scl, 0), quarter();                       /* stop: the data line rises while the clock is high */
    SET_(port, sda, 0), quarter();
    SET_(port, scl, 1), quarter();
    SET_(port, sda, 1), quarter();
    MODE_(port, scl, 2), MODE_(port, sda, 2);
}
#define UNSTICK_(port, scl, port2, sda) unstick(port, scl, sda)
#define UNSTICK(...) UNSTICK_(__VA_ARGS__)

static void free_bus(I2C_t *b) {
    if (b == I2C1) UNSTICK(PIN_PD_SCL, PIN_PD_SDA);
    else UNSTICK(PIN_HUB_SCL, PIN_HUB_SDA);
}

static bool wait_isr(I2C_t *b, uint32_t flag) {
    for (uint32_t n = 0; n < 2000; n++) {
        uint32_t s = b->ISR;
        if (s & (I2C_ISR_NACKF | I2C_ISR_BERR | I2C_ISR_ARLO)) break;
        if (s & flag) return true;
    }
    b->ICR = I2C_ICR_NACKCF | I2C_ICR_STOPCF | I2C_ICR_BERRCF | I2C_ICR_ARLOCF;
    b->CR1 &= ~I2C_CR1_PE;                   /* lets go of the bus and clears its state */
    (void)b->CR1, (void)b->CR1, (void)b->CR1;
    free_bus(b);
    b->CR1 |= I2C_CR1_PE;
    errors++;
    return false;
}

static bool i2c_write(I2C_t *b, uint8_t addr, const uint8_t *p, uint8_t n) {
    b->CR2 = (uint32_t)addr << 1 | (uint32_t)n << I2C_CR2_NBYTES_Pos | I2C_CR2_AUTOEND | I2C_CR2_START;
    while (n--) {
        if (!wait_isr(b, I2C_ISR_TXIS)) return false;
        b->TXDR = *p++;
    }
    if (!wait_isr(b, I2C_ISR_STOPF)) return false;
    b->ICR = I2C_ICR_STOPCF;
    return true;
}

static bool i2c_read(I2C_t *b, uint8_t addr, uint8_t reg, uint8_t *p, uint8_t n) {
    b->CR2 = (uint32_t)addr << 1 | 1u << I2C_CR2_NBYTES_Pos | I2C_CR2_START;
    if (!wait_isr(b, I2C_ISR_TXIS)) return false;
    b->TXDR = reg;
    if (!wait_isr(b, I2C_ISR_TC)) return false;
    b->CR2 = (uint32_t)addr << 1 | I2C_CR2_RD_WRN | (uint32_t)n << I2C_CR2_NBYTES_Pos | I2C_CR2_AUTOEND | I2C_CR2_START;
    while (n--) {
        if (!wait_isr(b, I2C_ISR_RXNE)) return false;
        *p++ = (uint8_t)b->RXDR;
    }
    if (!wait_isr(b, I2C_ISR_STOPF)) return false;
    b->ICR = I2C_ICR_STOPCF;
    return true;
}

static bool put2(uint8_t addr, uint8_t reg, uint8_t v) { return i2c_write(I2C2, addr, (uint8_t[]){reg, v}, 2); }

/* ------------------------------------------------------------------ USB PD controllers: TI's host interface (SLVUCR7).
 * Every register is read and written with its byte count in front. */
enum { PD_CMD1 = 0x08, PD_STATUS = 0x1A, PD_TX_SOURCE_CAPS = 0x32, PD_ACTIVE_PDO = 0x34, PD_POWER_STATUS = 0x3F };
typedef struct { bool there, sink, host; contract_t pdo; } port_t;       /* host: we are the USB host there, so the Mac is not */

static port_t pd_port(uint8_t addr) {
    uint8_t s[3], q[7];
    port_t p = {0};
    if (!i2c_read(I2C1, addr, PD_POWER_STATUS, s, 3) || s[0] < 2 || !(s[1] & 1)) return p;
    p.there = true;
    p.sink = s[1] >> 1 & 1;
    if (i2c_read(I2C1, addr, PD_STATUS, q, 6) && q[0] >= 1) p.host = q[1] >> 6 & 1;
    uint8_t current = s[1] >> 2 & 3;                     /* 0 USB default, 1 1.5 A, 2 3 A, 3 a PD contract */
    if (current != 3) {
        p.pdo = (contract_t){5000, current == 2 ? 3000 : current == 1 ? 1500 : 500};
    } else if (i2c_read(I2C1, addr, PD_ACTIVE_PDO, q, 7) && q[0] >= 4 && !(q[4] >> 6)) {      /* fixed supply */
        uint32_t w = q[1] | (uint32_t)q[2] << 8 | (uint32_t)q[3] << 16 | (uint32_t)q[4] << 24;
        p.pdo = (contract_t){(uint16_t)((w >> 10 & 0x3FF) * 50), (uint16_t)((w & 0x3FF) * 10)};
    }
    return p;
}

static void pd_command(uint8_t addr, const char *name) {
    uint8_t m[6] = {PD_CMD1, 4};
    memcpy(m + 2, name, 4);
    i2c_write(I2C1, addr, m, sizeof m);
}

static void pdo_at(uint8_t *caps, uint8_t slot, uint32_t mv, uint32_t ma) {        /* slot 0..: PDO 1.. at byte 3 */
    uint32_t w = mv / 50 << 10 | ma / 10;
    for (uint8_t i = 0; i < 4; i++) caps[3 + 4 * slot + i] = (uint8_t)(w >> 8 * i);
}

/* Each voltage keeps its place in the list, whatever else is offered: the PD controller tells the circuit which place the Mac has taken, and the
 * circuit limits the port to that voltage (sheet 9). A 20 V offer in the second place would be held at 10 V. */
static void offer_to_mac(contract_t c) {
    static const uint16_t places[] = {5000, 9000, 15000, 20000};
    uint8_t m[2 + 3 + 4 * 8] = {PD_TX_SOURCE_CAPS, 3 + 4 * 8};
    uint8_t *caps = m + 2, n = 0;
    uint32_t mw = (uint32_t)c.mv * c.ma / 1000;
    for (; n < 4 && (!n || places[n] <= c.mv); n++) {
        uint32_t most = places[n] < 20000 ? 3000 : 5000, ma = mw * 1000 / places[n];
        pdo_at(caps, n, places[n], !c.mv || ma > most ? most : ma / 10 * 10);
    }
    if (c.mv > 20000) pdo_at(caps, 7, c.mv, c.ma);                           /* extended range: places 8 and up */
    caps[0] = (uint8_t)(n | (c.mv > 20000 ? 1 << 3 : 0));
    i2c_write(I2C1, PD_MCC, m, sizeof m);
    pd_command(PD_MCC, "SSrC");
}

/* ------------------------------------------------------------------ analog */
static uint16_t adc(uint8_t channel) {
    ADC->ISR = ADC_ISR_CCRDY | ADC_ISR_EOC | ADC_ISR_EOS;
    if (ADC->CHSELR != 1u << channel) {
        ADC->CHSELR = 1u << channel;
        while (!(ADC->ISR & ADC_ISR_CCRDY)) {}
    }
    ADC->CR |= ADC_CR_ADSTART;
    while (!(ADC->ISR & ADC_ISR_EOC)) {}
    return (uint16_t)ADC->DR;
}

#define CHANNEL_(port, n) (n)                            /* port A pin n is input n */
#define CHANNEL(pin) CHANNEL_(pin)
static uint32_t behind_divider(uint16_t code) { return (uint32_t)code * 3300u / 4095u * 28u; }        /* 270k over 10k, mV */

static int32_t ntc_cc(uint16_t code) {                   /* 0.01 C; a broken or shorted sensor reads as very hot */
    enum { N = sizeof NTC_CODE / sizeof *NTC_CODE };
    if (code > NTC_CODE[0] + 25 || code < NTC_CODE[N - 1]) return 12000;
    for (uint8_t i = 1; i < N; i++)
        if (code >= NTC_CODE[i]) {
            int32_t step = NTC_CODE[i - 1] - NTC_CODE[i], in = NTC_CODE[i - 1] - code;
            return (NTC_T0 + i - 1) * 100 + (in < 0 ? 0 : in * 100 / step);
        }
    return 12000;
}

/* ------------------------------------------------------------------ serial line to the Mac, 9600 baud: lines "$...*XX" */
static char out[512], line[48];
static uint16_t out_w, out_r;
static uint8_t line_n;

static void put(char c) {
    if ((uint16_t)(out_w - out_r) < sizeof out) out[out_w++ % sizeof out] = c;
}

static uint8_t sum_;
static void say(char c) { sum_ ^= (uint8_t)c; put(c); }
static void num(int32_t v, bool hex) {
    char b[12];
    uint8_t n = 0;
    uint32_t base = hex ? 16 : 10, u = v < 0 && !hex ? (uint32_t)-v : (uint32_t)v;
    if (v < 0 && !hex) say('-');
    do b[n++] = "0123456789abcdef"[u % base]; while (u /= base);
    while (n) say(b[--n]);
}
static void field(int32_t v) { say(','); num(v, false); }
static void field_hex(uint32_t v) { say(','); num((int32_t)v, true); }

static uint8_t digit(char c) { return c >= '0' && c <= '9' ? c - '0' : c >= 'a' && c <= 'f' ? c - 'a' + 10 : c >= 'A' && c <= 'F' ? c - 'A' + 10 : 255; }

static bool parse(const char **p, bool hex, uint32_t *v) {
    if (**p != ',') return false;
    (*p)++;
    *v = 0;
    uint8_t n = 0;
    for (;; n++, (*p)++) {
        uint8_t d = digit(**p);
        if (d >= (hex ? 16 : 10) || n > 8) break;
        *v = *v * (hex ? 16 : 10) + d;
    }
    return n > 0 && n <= 8;
}

static void obey(void) {                                 /* $W,boards  $T,boards,exposed  $L,linux  $P,path: numbers of boards in hex */
    uint8_t k = 0, n = 0;
    while (n < line_n && line[n] != '*') k ^= (uint8_t)line[n++];
    if (n + 2 != line_n - 1) return;
    line[n] = 0;
    if (digit(line[n + 1]) != k >> 4 || digit(line[n + 2]) != (k & 15)) return;
    const char *p = line + 1;
    uint32_t a, b;
    if (line[0] == 'W' && parse(&p, true, &a)) {
        set_t w = (set_t)(a & ((1u << N_BOARDS) - 1));
        /* the wish is repeated every second: only the first one that leaves Linux out starts its time to shut down */
        if (w >> B_LINUX_COMPUTER & 1) linux_stopping = false;
        else if (want >> B_LINUX_COMPUTER & 1 && dock.on >> B_LINUX_COMPUTER & 1) linux_stopping = true, linux_off_at = now + LINUX_OFF_TICKS;
        want = w;
    } else if (line[0] == 'T' && parse(&p, true, &a) && parse(&p, false, &b)) {
        tx_requests = (set_t)(a & M_TX_RISK), exposed = b != 0, asked_at = now;
    } else if (line[0] == 'L' && parse(&p, false, &a)) to_linux = a != 0;
    else if (line[0] == 'P' && parse(&p, false, &a) && a < 3) path = (uint8_t)a, path_at = now;
}

static void serial(void) {
    while (USART1->ISR & USART_ISR_RXFNE) {
        char c = (char)USART1->RDR;
        if (c == '$') line_n = 1, line[0] = 0;
        else if (c == '\n' && line_n) {
            memmove(line, line + 1, line_n - 1u);
            line_n--;
            if (line_n && line[line_n - 1] == '\r') line_n--;
            obey();
            line_n = 0;
        } else if (line_n && line_n < sizeof line - 1) line[line_n++] = c;
        else line_n = 0;
    }
    if (USART1->ISR & USART_ISR_ORE) USART1->ICR = USART_ICR_ORECF;
    while (out_r != out_w && USART1->ISR & USART_ISR_TXFNF) USART1->TDR = (uint8_t)out[out_r++ % sizeof out];
}

/* ------------------------------------------------------------------ start */
#define WATCH_(port, n) (EXTI->EXTICR1 = ((uint32_t)(port) >> 10 & 7) << 8 * (n), EXTI->FTSR1 = EXTI->IMR1 = 1u << (n))        /* pins 0 to 3 */
#define WATCH(pin) WATCH_(pin)
#define FELL_(port, n) (EXTI->FPR1 >> (n) & 1u)
#define FELL(pin) FELL_(pin)
#define SEEN_(port, n) (EXTI->FPR1 = 1u << (n))
#define SEEN(pin) SEEN_(pin)

static bool same_or_less(contract_t a, contract_t b) { return a.mv && (uint32_t)a.mv * a.ma <= (uint32_t)b.mv * b.ma; }

/* What a restart by the watchdog must not lose: that the Linux computer was on. The memory keeps it, and 100 nF at its switch hold its supply for the
 * 10 ms in which this pin floats. Without that it would lose its power in the middle of writing. */
#define KEPT_MAGIC 0x4C696E78u
static struct { uint32_t magic, linux_on; } kept __attribute__((section(".noinit")));

static bool resumed(void) {
    bool dog = RCC->CSR & RCC_CSR_IWDGRSTF;
    RCC->CSR |= RCC_CSR_RMVF;
    return dog && kept.magic == KEPT_MAGIC && kept.linux_on == 1;
}

static void setup(bool linux_on) {
    RCC->IOPENR = 0x2F;                                  /* ports A to D and F */
    SET(PIN_LINUX_REQ, linux_on), MODE(PIN_LINUX_REQ, 1);          /* first of all: its supply hangs on a capacitor now */
    RCC->APBENR1 = RCC_APBENR1_I2C1EN | RCC_APBENR1_I2C2EN | RCC_APBENR1_TIM3EN | RCC_APBENR1_TIM6EN | RCC_APBENR1_DAC1EN;
    RCC->APBENR2 = RCC_APBENR2_ADCEN | RCC_APBENR2_USART1EN | RCC_APBENR2_SYSCFGEN;
    /* after a reset PA8, PB15, PD0 and PD2 can have 5.1 kohm to ground, meant for a USB-C port with an empty battery: against that the 10 kohm at
     * the PD controllers' interrupt line would read as low */
    SYSCFG->CFGR1 |= SYSCFG_CFGR1_UCPD1_STROBE | SYSCFG_CFGR1_UCPD2_STROBE;
    /* levels first, then direction, so nothing blinks. The two gates that are "on by itself" stay on */
    SET(PIN_CHG_REQ, 1), SET(PIN_MACD_ON, 1), SET(PIN_LINUX_OFF_N, 1), SET(PIN_USB_KRAKEN_OFF, 1), SET(PIN_ROM_LOCK, 1);
    MODE(PIN_KRAKEN_REQ, 1), MODE(PIN_HACKRF_REQ, 1), MODE(PIN_USB_KRAKEN_SEL, 1), MODE(PIN_USB_KRAKEN_OFF, 1), MODE(PIN_USB_HACKRF_SEL, 1);
    MODE(PIN_CHG_REQ, 1), MODE(PIN_MACD_ON, 1), MODE(PIN_MACC_BACK_ON, 1), MODE(PIN_MACC_SRC_REQ, 1), MODE(PIN_MAC_CONV_REQ, 1);
    MODE(PIN_SHED_ARM, 1), MODE(PIN_HACKRF_TX_REQ, 1), OD(PIN_LINUX_OFF_N), MODE(PIN_LINUX_OFF_N, 1), MODE(PIN_USB_HUB_RUN, 1);
    OD(PIN_ROM_LOCK), MODE(PIN_ROM_LOCK, 1);             /* let go: the PD controllers' settings are write protected, and nothing here ever changes that */
    MODE(PIN_SILENCE_N, 0), MODE(PIN_PD_IRQ_N, 0), MODE(PIN_GATE_FLT_N, 0), MODE(PIN_POWER_OK, 0);
    MODE(PIN_GB_SEE, 0), MODE(PIN_GD_SEE, 0), MODE(PIN_GS_SEE, 0), MODE(PIN_SEE_9V, 0), MODE(PIN_SEE_15V, 0), MODE(PIN_SEE_20V, 0), MODE(PIN_SEE_EPR, 0);
    OD(PIN_PD_SCL), OD(PIN_PD_SDA), OD(PIN_HUB_SCL), OD(PIN_HUB_SDA);
    AF(PIN_PD_SCL, 6), AF(PIN_PD_SDA, 6), AF(PIN_HUB_SCL, 6), AF(PIN_HUB_SDA, 6), AF(PIN_MAC_VSET, 1), AF(PIN_HOST_TX, 1), AF(PIN_HOST_RX, 1);
    MODE(PIN_PD_SCL, 2), MODE(PIN_PD_SDA, 2), MODE(PIN_HUB_SCL, 2), MODE(PIN_HUB_SDA, 2), MODE(PIN_MAC_VSET, 2), MODE(PIN_HOST_TX, 2), MODE(PIN_HOST_RX, 2);
    I2C1->TIMINGR = I2C2->TIMINGR = 1u << I2C_TIMINGR_SCLDEL_Pos | 15u << I2C_TIMINGR_SCLH_Pos | 21u << I2C_TIMINGR_SCLL_Pos;      /* about 400 kHz from 16 MHz */
    free_bus(I2C1), free_bus(I2C2);
    I2C1->CR1 = I2C2->CR1 = I2C_CR1_PE;
    WATCH(PIN_POWER_OK);                                 /* its falls are remembered, however short: a tick would miss them. No interrupt is taken */
    ADC->CFGR2 = 1u << ADC_CFGR2_CKMODE_Pos;             /* 8 MHz */
    ADC->CR = ADC_CR_ADVREGEN;
    for (volatile uint32_t n = 0; n < 200; n++) {}
    ADC->CR |= ADC_CR_ADCAL;
    while (ADC->CR & ADC_CR_ADCAL) {}
    ADC->CR |= ADC_CR_ADEN;
    while (!(ADC->ISR & ADC_ISR_ADRDY)) {}
    ADC->SMPR = 7u << ADC_SMPR_SMP1_Pos;                 /* 160 cycles: the dividers are 10 kohm */
    DAC->CR = DAC_CR_EN1;
    TIM3->ARR = 99;                                      /* 160 kHz, 0.28 V a step. The LM5177 takes 150 to 500 kHz on DTRK */
    TIM3->CCMR1 = 6u << 4 | TIM_CCMR1_OC1PE;             /* OC1M = PWM mode 1 */
    TIM3->CCER = TIM_CCER_CC1E;
    TIM3->CR1 = TIM_CR1_CEN | TIM_CR1_ARPE;
    USART1->BRR = 1667;
    USART1->CR1 = USART_CR1_FIFOEN | USART_CR1_TE | USART_CR1_RE | USART_CR1_UE;
    TIM6->PSC = 15, TIM6->ARR = TICK_US - 1, TIM6->EGR = TIM_EGR_UG, TIM6->SR = 0;
    TIM6->DIER = TIM_DIER_UIE;
    TIM6->CR1 = TIM_CR1_CEN;
    IWDG->KR = 0xCCCC, IWDG->KR = 0x5555, IWDG->PR = 4, IWDG->RLR = 50, IWDG->KR = 0xAAAA;         /* 32 kHz / 64: a stuck program restarts after 100 ms */
}

#define NVIC_ISER (*(volatile uint32_t *)0xE000E100)
#define NVIC_ICPR (*(volatile uint32_t *)0xE000E280)

static void sleep_until_tick(void) {                     /* interrupts stay masked: the timer only wakes the core */
    while (!(TIM6->SR & TIM_SR_UIF)) __asm volatile("wfi");
    TIM6->SR = 0;
    NVIC_ICPR = 1u << IRQ_TIM6;
}

/* ------------------------------------------------------------------ the 5 ms tick */
static void hub(bool all) {
    uint16_t o = 0;
    static uint16_t was = 0xFFFF;
    for (uint8_t i = 0; i < sizeof HUB_SWITCH; i++) o |= (uint16_t)((dock.on >> HUB_SWITCH[i] & 1) << i);
    if (to_linux && dock.on >> B_LINUX_COMPUTER & 1) o |= 1u << HUB_WIFI_SEL;
    if (o != was || all) {
        bool ok = i2c_write(I2C2, HUB_EXPANDER, (uint8_t[]){0x02, (uint8_t)o, (uint8_t)(o >> 8)}, 3);
        ok = i2c_write(I2C2, HUB_EXPANDER, (uint8_t[]){0x06, 0, 0}, 3) && ok;          /* outputs, again each time: the hub may have restarted */
        was = ok ? o : 0xFFFF;
    }
    if (all) {
        static const uint8_t FRONT_PATH[3] = {0, 1 << 2, 1 << 1};       /* its pins F1 and F2. The transmit path, pin 3, is never asked for */
        static const uint8_t DRIVE[3] = {0x30, 0x40, 0x50};
        put2(HUB_FANS, 0x20, 0x20);                      /* watchdog: full speed if this program falls silent for 4 s */
        for (uint8_t i = 0; i < 3; i++) put2(HUB_FANS, DRIVE[i], (uint8_t)(dock.fan_pm * 255u / 1000u));
        if (dock.on >> B_HACKRF_FRONT_END & 1) put2(HUB_FRONT_END, 0x01, (uint8_t)(dock.amplifier | FRONT_PATH[path])), put2(HUB_FRONT_END, 0x03, 0);      /* levels first: they wake up high */
    }
}

/* The least load for a while after the 5 V were bad, or the board too hot. The circuit has cut the Mac's supply, the KrakenSDR and the HackRF
 * by itself; without this they would all come back at once, and fall again. */
static bool tripped(void) {
    static uint32_t since, length;
    static uint8_t count;
    bool low = !GET(PIN_POWER_OK), fell = FELL(PIN_POWER_OK);
    if (fell) SEEN(PIN_POWER_OK);
    if (now < 200) return false;                         /* the converter is still starting */
    if (length && now - since < length && !low) return true;
    if (fell || low) {
        if (!length || now - since >= length) length = TRIP_TICKS << (count < TRIP_MOST ? count++ : TRIP_MOST), trips++;
        since = now;
        return true;
    }
    if (length && now - since > QUIET_TICKS) count = 0;
    return false;
}

/* A gate that reports a fault for a second, with a charger there: a barrier between 48 V and the Mac may be broken. The other one still holds.
 * The charger stays out until it is pulled; the sled goes on from the Mac's own 5 V. If the first barrier was found broken, it stays out for good. */
static bool locked_out(int32_t vchg) {
    static uint32_t bad;
    if (vchg < 3000) weak &= (uint8_t)~(WEAK_LINE | WEAK_GS | WEAK_HIGH | WEAK_LOW), bad = 0;
    else if (GET(PIN_GATE_FLT_N)) bad = 0;
    else if (++bad >= FAULT_TICKS) weak |= WEAK_LINE;
    return weak & (WEAK_LINE | WEAK_GB | WEAK_GD);
}

/* The first barrier behind each of the Mac's ports cannot be seen while the second one is shut. So it is looked at while the sled runs from the Mac:
 * one gate goes off for 20 ms while the other port carries the sled. If there is voltage left between its MOSFETs, the one towards VSYS conducts for ever. */
static uint8_t look(bool idle, bool *done) {              /* returns the gate that has to be off: WEAK_GB, WEAK_GD or 0 */
    static uint32_t phase, last;
    if (!idle) { phase = 0; return 0; }
    if (!phase && *done && now - last < LOOK_AGAIN) return 0;
    phase++;
    if (phase <= LOOK_TICKS) return WEAK_GB;
    if (phase == LOOK_TICKS + 1 && GET(PIN_GB_SEE)) weak |= WEAK_GB;
    if (phase <= 2 * LOOK_TICKS) return 0;               /* the charging port carries the sled again before the data port lets go */
    if (phase <= 3 * LOOK_TICKS) return WEAK_GD;
    if (GET(PIN_GD_SEE)) weak |= WEAK_GD;
    phase = 0, last = now, *done = true;
    return 0;
}

/* The voltage step that the PD controller has set in the circuit, against the contract it reports. A step too high would leave the Mac with one
 * barrier less: no supply then. A step too low would starve it: then it gets the 5 V that need no step. */
static void watch_step(const port_t *mcc) {
    static uint32_t bad;
    uint32_t seen = GET(PIN_SEE_EPR) ? 28000 : GET(PIN_SEE_20V) ? 20000 : GET(PIN_SEE_15V) ? 15000 : GET(PIN_SEE_9V) ? 9000 : 5000;
    uint32_t agreed = mcc->there && !mcc->sink && mcc->pdo.mv ? mcc->pdo.mv : 5000;
    if (seen == agreed) bad = 0;
    else if (++bad >= STEP_TICKS) weak |= seen > agreed ? WEAK_HIGH : WEAK_LOW, bad = 0;
}

static int32_t load_uw(void) {
    int32_t t = 0;
    for (uint8_t b = 0; b < N_BOARDS; b++) t += dock.on >> b & 1 ? LOAD_UW[b] : 0;
    return t;
}

/* The Mac is asked to be the USB host at the charging port, again and again, as some only agree after a few times. While it is not, the HackRF is
 * moved to the hub on the data port, if the KrakenSDR leaves the place there free. */
static void hosts(const port_t *mcc, const port_t *mcd) {
    static uint32_t away, back;
    if (now % ROLE_TICKS == 0) {
        if (mcc->there && mcc->host) pd_command(PD_MCC, "SWUF");
        else if (mcd->there && mcd->host) pd_command(PD_MCD, "SWUF");
    }
    if (mcc->there && !mcc->host) away = 0, back++;
    else back = 0, away++;
    bool kraken_here = dock.on >> B_KRAKENSDR & 1 && !(to_linux && dock.on >> B_LINUX_COMPUTER & 1);
    if (kraken_here || back > AWAY_TICKS) hackrf_on_hub = false;
    else if (away > AWAY_TICKS && mcd->there && !mcd->host) hackrf_on_hub = true;
    SET(PIN_USB_HACKRF_SEL, hackrf_on_hub);
}

int main(void) {
    uint32_t good_at = 0, last_on = 0, raise_at = 0, feeding = 0;
    bool looked = false;
    uint32_t mac_mv = 5000;
    int32_t shed_mv = 0;
    contract_t sent = {0, 0};
    const bool linux_on = resumed();
    setup(linux_on);
    NVIC_ISER = 1u << IRQ_TIM6;
    dock_init(&dock);
    if (linux_on) dock.on |= 1u << B_LINUX_COMPUTER;
    for (;; now++) {
        sleep_until_tick();
        IWDG->KR = 0xAAAA;
        serial();
        /* ---- what is out there */
        int32_t vchg = (int32_t)behind_divider(adc(CHANNEL(PIN_VCHG_DIV))), v5 = adc(CHANNEL(PIN_5V_MON)) * 6600 / 4095;
        int32_t front = ntc_cc(adc(CHANNEL(PIN_NTC_FRONT))), rear = ntc_cc(adc(CHANNEL(PIN_NTC_REAR)));
        port_t chg = pd_port(PD_CHG), mcc = pd_port(PD_MCC), mcd = pd_port(PD_MCD);
        int32_t w = chg.there && chg.sink ? (int32_t)chg.pdo.mv * chg.pdo.ma / 1000000 : 0;
        if (vchg < chg.pdo.mv - chg.pdo.mv * SHED_DROP_PM / 1000 || w < MIN_CHARGER_W) w = 0;
        bool trip = tripped(), out = locked_out(vchg), from_mac = !w && vchg < 3000 && mcc.there && mcc.sink && mcd.there && mcd.sink;
        watch_step(&mcc);
        uint8_t off = look(from_mac && !feeding && load_uw() < LOOK_LOAD_UW, &looked);
        bool wait = !looked && vchg < 3000 && now < LOOK_WAIT;
        SET(PIN_CHG_REQ, !out);
        if (trip || out) w = 0;
        if (tx_requests && now - asked_at > GRANT_TICKS) tx_requests = 0;
        if (path && now - path_at > GRANT_TICKS) path = 0;    /* nobody wants it any more: a filter would only make the HackRF deaf */
        if (linux_stopping && (int32_t)(now - linux_off_at) >= 0) linux_stopping = false;
        input_t in = {.charger_w = w, .want = (want | (linux_stopping ? 1u << B_LINUX_COMPUTER : 0)) & (wait ? (linux_on ? 1u << B_LINUX_COMPUTER : 0u) : trip ? (set_t)~(1u << B_KRAKENSDR | 1u << B_HACKRF) : (set_t)~0u), .tx_requests = tx_requests, .hackrf_exposed = exposed,
                      .plate_cc = front > rear ? front : rear, .silent = !GET(PIN_SILENCE_N)};
        const port_t *mac[2] = {&mcd, &mcc};
        for (uint8_t i = 0; i < 2; i++)
            if (mac[i]->there && mac[i]->sink) {
                int32_t uw = (int32_t)mac[i]->pdo.mv * mac[i]->pdo.ma;
                in.port_uw[i] = uw > 15000000 ? 15000000 : uw;
            }
        /* a Mac that takes less than it is offered has accepted too, or no board could ever be added */
        if (mcc.there && !mcc.sink && dock.offer.mv && same_or_less(mcc.pdo, dock.offer)) in.accepted = dock.offer;
        else if (mcc.there && !mcc.sink) in.accepted = mcc.pdo;
        if (weak & (WEAK_GS | WEAK_HIGH | WEAK_LOW)) in.accepted = dock.offer;             /* the Mac gets less than planned, or nothing: the boards need not wait for it */
        /* ---- decide */
        dock_step(&dock, &in);
        contract_t give = weak & (WEAK_GS | WEAK_HIGH) ? (contract_t){0, 0} : weak & WEAK_LOW && dock.offer.mv ? (contract_t){5000, 3000} : dock.offer;
        /* ---- act: the Mac's supply */
        bool feed = give.mv != 0;
        feeding = feed ? feeding + 1 : 0;
        if (feeding == OPEN_TICKS && GET(PIN_GS_SEE)) weak |= WEAK_GS, feed = false;       /* voltage behind a MOSFET that is still off: it is burnt */
        uint32_t mv = feed && mcc.there && !mcc.sink && mcc.pdo.mv ? mcc.pdo.mv : 5000;
        if (mv <= mac_mv) mac_mv = mv, raise_at = now + RAISE_TICKS;                     /* down at once, up only after the port's own limit */
        else if ((int32_t)(now - raise_at) >= 0) mac_mv = mv;
        TIM3->CCR1 = (mac_mv * 100u + 14000u) / 28000u;
        if (feed) SET(PIN_MACC_BACK_ON, 0);               /* the way back shuts before the way out opens; the circuit sees to it too */
        SET(PIN_MAC_CONV_REQ, feed), SET(PIN_MACC_SRC_REQ, feed && feeding > OPEN_TICKS && !(mcc.there && mcc.sink));
        SET(PIN_MACC_BACK_ON, !feed && off != WEAK_GB), SET(PIN_MACD_ON, off != WEAK_GD);
        if (feed && (give.mv != sent.mv || give.ma != sent.ma)) offer_to_mac(give);
        if (feed && mcc.there && mcc.sink && now % 40 == 0) pd_command(PD_MCC, "SWSr");      /* the Mac feeds us: ask to swap */
        sent = give;
        /* ---- act: load switches, then the hub's */
        SET(PIN_KRAKEN_REQ, dock.on >> B_KRAKENSDR & 1), SET(PIN_HACKRF_REQ, dock.on >> B_HACKRF & 1), SET(PIN_LINUX_REQ, dock.on >> B_LINUX_COMPUTER & 1);
        kept.magic = KEPT_MAGIC, kept.linux_on = dock.on >> B_LINUX_COMPUTER & 1 && !linux_stopping;
        SET(PIN_LINUX_OFF_N, !linux_stopping), SET(PIN_USB_HUB_RUN, v5 > 4900);
        SET(PIN_USB_KRAKEN_SEL, to_linux && dock.on >> B_LINUX_COMPUTER & 1), SET(PIN_USB_KRAKEN_OFF, !(dock.on >> B_KRAKENSDR & 1));
        hosts(&mcc, &mcd);
        hub(now % 20 == 0 || dock.on != last_on);
        last_on = dock.on;
        /* ---- act: the fast shut-off. Armed only once the charger's voltage has been right for 100 ms, disarmed last */
        if (!w || shed_mv != chg.pdo.mv) {
            SET(PIN_SHED_ARM, 0);
            shed_mv = w ? chg.pdo.mv : 0;
            good_at = now;
            DAC->DHR12R1 = (uint32_t)(shed_mv * (1000 - SHED_DROP_PM) / 1000) * 4095u / 28u / 3300u;
        } else if (now - good_at == 20) SET(PIN_SHED_ARM, 1);
        /* ---- tell the Mac, once a second */
        if (now % 200 == 0) {
            sum_ = 0;
            put('$'), say('D');
            field(w), field(give.mv), field(give.ma), field_hex(dock.on), field_hex(want), field_hex(dock.hot), field(dock.trim), field(in.plate_cc), field(dock.fan_pm);
            field_hex(dock.tx_ok), field(dock.amplifier), field(in.silent), field(in.port_uw[0] / 1000000), field(in.port_uw[1] / 1000000), field((int32_t)errors);
            field((int32_t)trips), field(weak | !GET(PIN_GATE_FLT_N)), field(hackrf_on_hub ? 2 : mcc.there && !mcc.host);        /* the HackRF's USB: 0 no host, 1 direct, 2 by the hub */
            field(path);
            uint8_t k = sum_;
            put('*'), put("0123456789abcdef"[k >> 4]), put("0123456789abcdef"[k & 15]), put('\n');
        }
    }
}
