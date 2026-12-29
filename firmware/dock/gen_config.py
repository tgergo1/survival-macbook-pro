"""Writes config.h for the dock's firmware: pins from the circuit diagram, limits and boards from scripts/sled_config.py.

    python firmware/dock/gen_config.py        (make runs it)

Nothing in config.h is typed by hand, so the firmware cannot drift from the diagram or from the power plan."""
import math
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "hardware/dock")]
import build_schematic as S  # noqa: E402
import dock_logic as L  # noqa: E402
from sled_config import POWER as P, POWER_W  # noqa: E402

BOARDS = list(POWER_W)
BIT = {n: i for i, n in enumerate(BOARDS)}
SHORT = {n: re.sub(r"\W+", "_", n.split(" (")[0].split(" + ")[0].upper()).strip("_") for n in BOARDS}
mask = lambda names: sum(1 << BIT[n] for n in names)

# I2C addresses on the hub board and the front end. hardware/boards/build_boards.py stops if its diagrams differ from these; the emulator takes them from here:
HUB = dict(expander=0x20, fans=0x2E, front_end=0x38)
# order of the load switches on the hub's port expander (TCA9535 class), port 0 then port 1
HUB_SWITCHES = [n for n in BOARDS if SHORT[n] in ("LTE", "WI_FI_ADAPTER", "PROXMARK3_RDV4", "AIRSPY_HF_DISCOVERY", "TRUE_HEADING_UNIT", "FLIPPER_ZERO", "LORA_NODE", "BLE_SNIFFER", "HACKRF_FRONT_END")]
WIFI_SEL = len(HUB_SWITCHES)          # next bit: the Wi-Fi adapter's USB, 1 = to the Linux computer
# The three PD controllers share one I2C bus. Their addresses are set by the start-up straps in the diagram (STRAPS):
PD = dict(CHG=0x20, MCC=0x21, MCD=0x23)
NTC_B, NTC_R25, NTC_PULL = 3950, 10e3, 10e3
NTC_COLDEST = -45                     # C: a sled left outside in deep frost must not read as a broken sensor, which counts as very hot


def pins():
    """net -> (port, pin) of the microcontroller, from the diagram."""
    mcu = next(p for p in S.all_parts() if p["kind"] == "STM32G0B1CBT")
    names = {n: name for side in ("left", "right") for n, name, _ in S.SYM["STM32G0B1CBT"][side]}
    out = {}
    for n, net in mcu["nets"].items():
        if m := re.match(r"P([A-F])(\d+)", names[n]):
            out[net] = (m[1], int(m[2]))
    return out


def ntc_code(c):
    r = NTC_R25 * math.exp(NTC_B * (1 / (c + 273.15) - 1 / 298.15))
    return round(4095 * r / (r + NTC_PULL))


def main():
    o = ["/* Written by gen_config.py. Do not edit. */", "#pragma once", "#include <stdint.h>", f"#define N_BOARDS {len(BOARDS)}"]
    d = lambda k, v, note="": o.append(f"#define {k} {v}" + (f"   /* {note} */" if note else ""))
    for net, (port, n) in sorted(pins().items()):
        if net not in ("GND", "SWDIO", "SWCLK", "MCU_RST"):
            d(f"PIN_{net}", f"GPIO{port}, {n}")
    for n in BOARDS:
        d(f"B_{SHORT[n]}", BIT[n], n)
    d("M_ALWAYS", hex(mask(L.ALWAYS))), d("M_SILENCED", hex(mask(L.SILENCED))), d("M_VICTIMS", hex(mask(L.VICTIMS))), d("M_TX_RISK", hex(mask(L.TX_RISK)))
    d("M_HUB_ORDER", hex(mask(P["shed_order"])), "boards that may be shed")
    arr = lambda t, k, v: o.append(f"static const {t} {k}[{len(v)}] = {{{', '.join(map(str, v))}}};")
    arr("int32_t", "LOAD_UW", [round(POWER_W[n] * 1e6) for n in BOARDS])
    arr("uint8_t", "SHED_ORDER", [BIT[n] for n in P["shed_order"]])
    arr("uint8_t", "HEAT_ORDER", [BIT[n] for n in L.HEAT_ORDER])
    arr("uint8_t", "START_ORDER", [BIT[n] for n in sorted(BOARDS, key=lambda b: (POWER_W[b], b))])
    o.append(f"static const uint8_t COMPANION[{len(P['companions'])}][2] = {{{', '.join(f'{{{BIT[a]}, {BIT[b]}}}' for a, b in P['companions'].items())}}};")
    arr("uint8_t", "HUB_SWITCH", [BIT[n] for n in HUB_SWITCHES])
    d("HUB_WIFI_SEL", WIFI_SEL)
    arr("uint8_t", "MAC_V", P["mac_voltages"])
    ppm = lambda v: round(v * 1e6)
    d("EFF_5V_PM", round(P["eff_5v"] * 1000)), d("EFF_MAC_PM", round(P["eff_mac"] * 1000)), d("EFF_BACK_PM", round(P["eff_backfeed"] * 1000))
    d("HEADROOM_PM", round(P["headroom"] * 1000)), d("OVERHEAD_UW", ppm(P["overhead_w"])), d("MAC_MAX_UW", ppm(P["mac_max_w"])), d("TRIM_MAC_UW", ppm(P["trim_mac_w"]))
    d("SURGE_PM", round(P["surge"] * 1000)), d("RIPPLE_PM", round(P["ripple"] * 1000)), d("FAN_BATTERY_PM", round(P["fan_battery"] * 1000))
    d("FANS_BATTERY_UW", ppm(POWER_W[L.FANS] * P["fan_battery"] ** 3))
    d("SHED_DROP_PM", round(P["shed_drop"] * 1000))
    for k, v in dict(T_FAN=L.T_FAN, T_SHED=L.T_SHED, T_BACK=L.T_BACK, T_TRIM=L.T_TRIM, T_TRIM_BACK=L.T_TRIM_BACK, T_STILL=L.T_STILL, T_AIR=L.T_AIR, COLD_GAP=L.COLD_GAP).items():
        d(k, round(v * 100), "0.01 C")
    for k, v in PD.items():
        d(f"PD_{k}", hex(v))
    for k, v in HUB.items():
        d(f"HUB_{k.upper()}", hex(v))
    arr("int16_t", "COLD_MIN", [round(L.COLD_MIN.get(n, -100) * 100) for n in BOARDS])
    d("NTC_T0", NTC_COLDEST)
    arr("uint16_t", "NTC_CODE", [ntc_code(c) for c in range(NTC_COLDEST, 126)])
    (HERE / "config.h").write_text("\n".join(o) + "\n")


if __name__ == "__main__":
    main()
