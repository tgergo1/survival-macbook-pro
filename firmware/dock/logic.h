/* The dock's decisions, free of hardware: a port of scripts/dock_logic.py and scripts/power_plan.py in whole numbers.
 * The same source runs on the microcontroller and, compiled for a PC, against the Python original (emulator/test_firmware.py). */
#pragma once
#include <stdbool.h>
#include <stdint.h>
#include "config.h"

typedef uint16_t set_t;                                   /* one bit per board, config.h B_... */
typedef struct { uint16_t mv, ma; } contract_t;           /* mv 0: none */

typedef struct {
    set_t on, hot, cold, tx_ok;                           /* cold: boards that wait for a warmer plate */
    contract_t offer;
    int32_t charger_w;                                    /* -1 before the first tick */
    int32_t port_uw[2];
    int32_t integ;                                        /* fan integral, 1e-9 of full speed */
    uint16_t fan_pm;                                      /* per mille */
    uint16_t settle, wait, trim_wait;
    uint8_t trim;
    bool amplifier, still;                                /* still: blowers at rest in the cold */
} dock_t;

typedef struct {
    int32_t charger_w;                                    /* 0 if none */
    contract_t accepted;                                  /* what the Mac obeys now */
    set_t want, tx_requests;
    int32_t plate_cc;                                     /* 0.01 C */
    int32_t port_uw[2];                                   /* what the data port and the charging port offer now, uW */
    bool hackrf_exposed, silent;
} input_t;

void dock_init(dock_t *d);
void dock_step(dock_t *d, const input_t *in);
void dock_target(int32_t charger_w, set_t want, const int32_t port_uw[2], int32_t mac_cap_uw, set_t *on, contract_t *c);
