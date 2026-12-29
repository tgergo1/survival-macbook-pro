"""Circuit diagram of the dock board, written as a KiCad 9 project.

    python hardware/dock/build_schematic.py        writes dock.kicad_sch, its sheets, dock.kicad_sym, dock.kicad_pro and bom.csv

First draft. Every connection is listed here once, as part -> {pin: net}; the program draws the sheets from that list and
checks it: flex contacts against scripts/wiring.py, no net with a single end, no part on a net above its voltage rating.
Then run the electrical rules check:  kicad-cli sch erc hardware/dock/dock.kicad_sch
"""
import csv
import json
import math
import re
import sys
import textwrap
import uuid
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "scripts"))
from sled_config import FFC, FFC_PEAK_A, FFC_ROUTES, POWER, POWER_W, ffc_ways  # noqa: E402
from wiring import pinout  # noqa: E402

NS = uuid.UUID("5d0c5a52-7b7e-4c0e-9a55-5e1ed0c40001")
RIM = True                                  # the milled wall of a pocket touches this board
PROJECT, BOARD = "dock", "Dock board"       # hardware/boards/build_boards.py draws the other boards with this program and sets these
OVERVIEW = """Power:  charger (J1) -> gate GC -> VSYS.  Mac data port (J3) -> gate GD -> VSYS.  Mac charging port (J2) -> gate GB -> VSYS.
VSYS -> 5.2 V converter -> load switches -> the four flexes.  VSYS -> Mac converter -> gate GS -> J2.
Data:  J3 -> USB 2.0 hub -> KrakenSDR, Linux computer, hub board, dock's serial line.  J2 -> HackRF alone.
Nets with a boxed label run between sheets. A plain label stays on its sheet."""
CAP_SIZE = {"1u 10V": "0402_1005", "2u2 10V": "0402_1005", "4u7 10V": "0402_1005", "10u 10V": "0603_1608", "22u 10V": "0805_2012", "2u2 100V": "1206_3216", "6n8 100V": "0603_1608", "4n7 50V": "0603_1608"}       # capacitors of more than 0.1 uF; any other is 1210


# Footprints of the dock's parts where the symbol has none or the part on the shopping list comes in another package. "dock:" is dock.pretty.
# The other boards have their own list, BOARD_FOOT, filled in hardware/boards/build_boards.py.
FOOT = {"USB_C": "dock:USB_C_GCT_USB4500-03", "NMOS": "dock:TI_Q3A_NexFET", "PMOS": "dock:Vishay_PowerPAK_SO-8", "TPS25947": "dock:TI_RPW0010A", "SW_SLIDE": "dock:CK_PCM12", "SWD": "dock:SWD_5pads",
        "L": "Inductor_SMD:L_Vishay_IHLP-5050", "24LC512": "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", "TPD4S480": "Package_DFN_QFN:Texas_RUK0020B_WQFN-20-1EP_3x3mm_P0.4mm_EP1.7x1.7mm",
        "22u 63V": "Capacitor_Tantalum_SMD:CP_EIA-7343-43_Kemet-X", "NMOS 100V 3mohm": "dock:Infineon_TDSON-8", **{v: "Resistor_SMD:R_1206_3216Metric" for v in ("8m 1W small", "3m 1W", "5m 1W", "8m 1W", "17m 1W")}, "TVS5200": "dock:TI_VEB0006A", "TVS3300": "dock:TI_YZF_WLCSP-4",
        "330u 6.3V": "Capacitor_Tantalum_SMD:CP_EIA-7343-31_Kemet-D", "330p 100V": "Capacitor_SMD:C_0603_1608Metric", "3R3 0.75W": "Resistor_SMD:R_1206_3216Metric", "0R68": "Resistor_SMD:R_0603_1608Metric", "4u7 2A 4x4x1.8": "Inductor_SMD:L_Sunlord_SWPA4018S", "SMBJ5.0A": "Diode_SMD:D_SMB"}
BOARD_FOOT = {}


def footprint(p):
    """Footprint of a part, as library:name."""
    kind, value = p["kind"], p["value"].split("x ")[-1]
    if PROJECT == "dock" and (kind in FOOT or value in FOOT or kind.startswith("FH34SRJ")):
        return FOOT.get(value) or FOOT.get(kind) or f"dock:Hirose_{kind}-0.5SH"
    if PROJECT != "dock" and (kind in BOARD_FOOT or (kind, value) in BOARD_FOOT or kind.startswith("FH34SRJ")):
        return BOARD_FOOT.get((kind, value)) or BOARD_FOOT.get(kind) or f"boards:Hirose_{kind}-0.5SH"
    if kind == "C" and (re.search(r"\d+u", value) or value in CAP_SIZE):
        return f"Capacitor_SMD:C_{CAP_SIZE.get(value, '1210_3225')}Metric"
    return TWO[kind] if kind in TWO else SYM.get(kind, {}).get("footprint", "")


def uid(*k):
    return str(uuid.uuid5(NS, "/".join(map(str, k))))


# ------------------------------------------------------------------ symbols: pins as (number, name, type), left and right side
I, O, B, P, PI, PO, OC, NC = "input", "output", "bidirectional", "passive", "power_in", "power_out", "open_collector", "no_connect"
SYM = {}


def sym(name, left, right, footprint="", source="", block=False):
    SYM[name] = dict(left=left, right=right, footprint=footprint, source=source, block=block)


USBC_L = [("A4", "VBUS", P), ("A9", "VBUS", P), ("B4", "VBUS", P), ("B9", "VBUS", P), ("A5", "CC1", B), ("B5", "CC2", B), ("A8", "SBU1", B), ("B8", "SBU2", B),
          ("A6", "D+", B), ("B6", "D+", B), ("A7", "D-", B), ("B7", "D-", B)]
USBC_R = [("A2", "TX1+", B), ("A3", "TX1-", B), ("B11", "RX1+", B), ("B10", "RX1-", B), ("B2", "TX2+", B), ("B3", "TX2-", B), ("A11", "RX2+", B), ("A10", "RX2-", B),
          ("A1", "GND", P), ("A12", "GND", P), ("B1", "GND", P), ("B12", "GND", P), ("SH", "SHIELD", P)]
sym("USB_C", USBC_L, USBC_R, "", "USB Type-C specification")
sym("TPS26750", [("26", "VBUS", B), ("27", "VBUS", B), ("28", "PP5V", PI), ("29", "PP5V", PI), ("32", "VIN_3V3", PI), ("1", "LDO_3V3", PO), ("4", "LDO_1V5", PO),
                 ("2", "ADCIN1", I), ("3", "ADCIN2", I), ("24", "CC1", B), ("25", "CC2", B), ("22", "GPIO4/USB_P", B), ("23", "GPIO5/USB_N", B),
                 ("19", "VSYS", I), ("20", "POWER_PATH_EN", O), ("21", "NC", NC)],
    [("8", "I2Ct_SDA", B), ("9", "I2Ct_SCL", I), ("10", "I2Ct_IRQ", OC), ("15", "I2Cc_SDA", B), ("16", "I2Cc_SCL", B), ("17", "I2Cc_IRQ", I), ("5", "GPIO0", B),
     ("6", "GPIO1", B), ("7", "GPIO2", B), ("18", "GPIO3", B), ("31", "GPIO6", B), ("30", "GPIO7", B), ("13", "GPIO11", B), ("11", "GND", PI), ("12", "GND", PI),
     ("14", "GND", PI), ("33", "PAD", PI)], "Package_DFN_QFN:VQFN-32-1EP_4x4mm_P0.4mm_EP2.8x2.8mm", "TI SLVSH67, table 4-1")
sym("TPD4S480", [("20", "VBUS", PI), ("17", "EPR_BLK_G", O), ("19", "VBUS_LV", P), ("4", "C_CC1", B), ("5", "C_CC2", B), ("7", "RPD_G1", B), ("6", "RPD_G2", B),
                 ("1", "C_SBU1", B), ("2", "C_SBU2", B), ("3", "VBIAS", P)],
    [("12", "CC1", B), ("11", "CC2", B), ("15", "SBU1", B), ("14", "SBU2", B), ("10", "VPWR", PI), ("16", "EPR_EN", I), ("9", "FLT", OC), ("8", "GND", PI),
     ("13", "GND", PI), ("18", "GND", PI), ("21", "PAD", PI)], "Package_DFN_QFN:WQFN-20-1EP_3x3mm_P0.4mm_EP1.7x1.7mm", "TI SLVSH00, pin table")
sym("LTC4364IDE", [("6", "VCC", PI), ("8", "UV", I), ("9", "OV", I), ("7", "~{SHDN}", I), ("13", "TMR", P), ("14", "FB", I), ("10", "GND", PI), ("15", "PAD", PI)],
    [("5", "HGATE", O), ("4", "SOURCE", I), ("3", "DGATE", O), ("2", "SENSE", I), ("1", "OUT", I), ("11", "~{FLT}", OC), ("12", "ENOUT", OC)],
    "Package_DFN_QFN:DFN-14-1EP_3x4mm_P0.5mm_EP1.7x3.3mm", "KiCad library / Analog Devices LTC4364")
sym("LM5177", [("3", "VIN", PI), ("1", "BIAS", PI), ("4", "EN/UVLO", I), ("12", "MODE", I), ("11", "SYNC", I), ("10", "DTRK", I), ("13", "CFG", P), ("14", "SLOPE", P), ("15", "RT", P),
               ("16", "SS/ATRK", P), ("18", "COMP", P), ("19", "FB", I), ("6", "IMONOUT", P), ("7", "nFLT", OC), ("8", "HO1_LL", O), ("9", "HO2_LL", O), ("17", "AGND", PI), ("39", "PAD", PI)],
    [("31", "VCC", PO), ("35", "HB1", P), ("34", "HO1", O), ("36", "SW1", P), ("32", "LO1", O), ("37", "CSA", I), ("38", "CSB", I), ("26", "HB2", P), ("27", "HO2", O), ("25", "SW2", P),
     ("29", "LO2", O), ("20", "VOUT", I), ("23", "ISNSP", I), ("22", "ISNSN", I), ("30", "PGND", PI), ("2", "NC", NC), ("5", "NC", NC), ("21", "NC", NC), ("24", "NC", NC),
     ("28", "NC", NC), ("33", "NC", NC)], "Package_SO:HTSSOP-38-1EP_4.4x9.7mm_P0.5mm_EP2.74x4.75mm_ThermalVias", "TI SNVSBU4, table 4-1")
sym("TPS25947", [("5", "IN", PI), ("1", "EN/UVLO", I), ("2", "OVLO", I), ("10", "ITIMER", P), ("9", "ILM", P)],
    [("6", "OUT", PO), ("3", "AUXOFF", OC), ("4", "~{FLT}", OC), ("7", "DVDT", P), ("8", "GND", PI)], "", "TI SLVSFC9, pin table, column TPS259470x")
sym("TVS5200", [("4", "IN", P), ("5", "IN", P), ("6", "IN", P)], [("1", "GND", P), ("2", "GND", P), ("3", "GND", P)], "", "TI TVS5200, table 5-1")
sym("TVS3300", [("B1", "IN", P), ("B2", "IN", P)], [("A1", "GND", P), ("A2", "GND", P)], "Package_CSP:WLCSP-4_0.89x0.89mm_Layout2x2_P0.5mm", "TI TVS3300, table 5-1, column YZF")
sym("2N7002K", [("1", "G", I)], [("3", "D", P), ("2", "S", P)], "Package_TO_SOT_SMD:SOT-23", "KiCad library")
sym("2N7002KDW", [("2", "G1", I), ("5", "G2", I)], [("6", "D1", P), ("1", "S1", P), ("3", "D2", P), ("4", "S2", P)], "Package_TO_SOT_SMD:SOT-363_SC-70-6", "KiCad library: two 2N7002K")
sym("BC857B", [("1", "B", I)], [("3", "C", P), ("2", "E", P)], "Package_TO_SOT_SMD:SOT-23", "KiCad library")
sym("TL431", [("2", "REF", I)], [("1", "K", P), ("3", "A", P)], "Package_TO_SOT_SMD:SOT-23", "TI TL431, DBZ package: 1 cathode, 2 reference, 3 anode")
sym("BC846B", [("1", "B", I)], [("3", "C", P), ("2", "E", P)], "Package_TO_SOT_SMD:SOT-23", "KiCad library")
sym("TMP390", [("1", "SETA", P), ("2", "SETB", P)], [("6", "OUTA", OC), ("4", "OUTB", OC), ("5", "VDD", PI), ("3", "GND", PI)], "Package_TO_SOT_SMD:SOT-563", "TI TMP390, pin table")
sym("TPS62933", [("3", "VIN", PI), ("2", "EN", I), ("1", "RT", P), ("7", "SS", P), ("4", "GND", PI)], [("6", "BST", P), ("5", "SW", O), ("8", "FB", I)], "Package_TO_SOT_SMD:SOT-583-8", "TI TPS62933, pin table")
sym("FSUSB42MUX", [("3", "D+", B), ("4", "D-", B), ("2", "SEL", I), ("10", "~{OE}", I)],
    [("7", "HSD1+", B), ("6", "HSD1-", B), ("9", "HSD2+", B), ("8", "HSD2-", B), ("1", "VCC", PI), ("5", "GND", PI)], "Package_SO:MSOP-10_3x3mm_P0.5mm", "KiCad library")
STM_L = [("4", "VBAT", PI), ("6", "VDD", PI), ("5", "VREF+", I), ("7", "VSS", PI), ("10", "PF2/NRST", B), ("35", "PA13/SWDIO", B), ("36", "PA14/SWCLK", B), ("11", "PA0", B), ("12", "PA1", B),
         ("13", "PA2", B), ("14", "PA3", B), ("15", "PA4/DAC1", B), ("16", "PA5", B), ("17", "PA6/TIM3", B), ("18", "PA7", B), ("28", "PA8", B), ("29", "PA9", B), ("32", "PA10", B),
         ("33", "PA11", B), ("34", "PA12", B), ("37", "PA15", B), ("1", "PC13", B), ("2", "PC14", B), ("3", "PC15", B)]
STM_R = [("47", "PB8/I2C1_SCL", B), ("48", "PB9/I2C1_SDA", B), ("22", "PB10/I2C2_SCL", B), ("23", "PB11/I2C2_SDA", B), ("19", "PB0", B), ("20", "PB1", B), ("21", "PB2", B), ("42", "PB3", B),
         ("43", "PB4", B), ("44", "PB5", B), ("45", "PB6", B), ("46", "PB7", B), ("24", "PB12", B), ("25", "PB13", B), ("26", "PB14", B), ("27", "PB15", B), ("30", "PC6", B), ("31", "PC7", B),
         ("38", "PD0", B), ("39", "PD1", B), ("40", "PD2", B), ("41", "PD3", B), ("8", "PF0", B), ("9", "PF1", B)]
sym("STM32G0B1CBT", STM_L, STM_R, "Package_QFP:LQFP-48_7x7mm_P0.5mm", "KiCad library")
sym("AP2112K-3.3", [("1", "VIN", PI), ("3", "EN", I), ("4", "NC", NC)], [("5", "VOUT", PO), ("2", "GND", PI)], "Package_TO_SOT_SMD:SOT-23-5", "KiCad library")
sym("74LVC1G08", [("1", "A", I), ("2", "B", I)], [("4", "A AND B", O), ("5", "VCC", PI), ("3", "GND", PI)], "Package_TO_SOT_SMD:SOT-353_SC-70-5", "KiCad library")
sym("74LVC1G11", [("1", "A", I), ("3", "B", I), ("6", "C", I)], [("4", "A AND B AND C", O), ("5", "VCC", PI), ("2", "GND", PI)], "Package_TO_SOT_SMD:SOT-363_SC-70-6", "KiCad library")
sym("74LVC1G00", [("1", "A", I), ("2", "B", I)], [("4", "NOT (A AND B)", O), ("5", "VCC", PI), ("3", "GND", PI)], "Package_TO_SOT_SMD:SOT-353_SC-70-5", "KiCad library")
sym("LMV331", [("1", "IN+", I), ("3", "IN-", I)], [("4", "OUT", OC), ("5", "VCC", PI), ("2", "GND", PI)], "Package_TO_SOT_SMD:SOT-23-5", "TI LMV331")
sym("24LC512", [("1", "A0", I), ("2", "A1", I), ("3", "A2", I), ("7", "WP", I)], [("5", "SDA", B), ("6", "SCL", I), ("8", "VCC", PI), ("4", "GND", PI)], "Package_SO:TSSOP-8_4.4x3mm_P0.65mm", "KiCad library")
sym("USB2514B", [("31", "USBDP_UP", B), ("30", "USBDM_UP", B), ("27", "VBUS_DET", I), ("26", "RESET_N", I), ("33", "XTALIN", I), ("32", "XTALOUT", O), ("35", "RBIAS", I), ("14", "CRFILT", P), ("34", "PLLFILT", P),
                 ("24", "SCL/CFG_SEL0", B), ("25", "HS_IND/CFG_SEL1", B), ("22", "SDA/NON_REM1", B), ("28", "SUSP_IND/NON_REM0", B), ("11", "TEST", I),
                 ("5", "VDDA33", PI), ("10", "VDDA33", PI), ("29", "VDDA33", PI), ("36", "VDDA33", PI), ("15", "VDD33", PI), ("23", "VDD33", PI), ("37", "VSS", PI)],
    [("2", "USBDP_DN1", B), ("1", "USBDM_DN1", B), ("4", "USBDP_DN2", B), ("3", "USBDM_DN2", B), ("7", "USBDP_DN3", B), ("6", "USBDM_DN3", B), ("9", "USBDP_DN4", B), ("8", "USBDM_DN4", B),
     ("12", "PRTPWR1/BC_EN1", B), ("16", "PRTPWR2/BC_EN2", B), ("18", "PRTPWR3/BC_EN3", B), ("20", "PRTPWR4/BC_EN4", B), ("13", "OCS_N1", I), ("17", "OCS_N2", I), ("19", "OCS_N3", I), ("21", "OCS_N4", I)],
    "Package_DFN_QFN:QFN-36-1EP_6x6mm_P0.5mm_EP3.7x3.7mm", "KiCad library / Microchip USB2514B")
sym("XTAL", [("1", "XIN", P)], [("3", "XOUT", P), ("2", "GND", P), ("4", "GND", P)], "Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm", "24 MHz, 3.2 x 2.5 mm, four pads")
sym("FT230XS", [("12", "VCC", PI), ("3", "VCCIO", PI), ("10", "3V3OUT", PO), ("11", "~{RESET}", I), ("8", "USBDP", B), ("9", "USBDM", B), ("5", "GND", PI), ("13", "GND", PI)],
    [("1", "TXD", O), ("4", "RXD", I), ("2", "~{RTS}", O), ("6", "~{CTS}", I), ("15", "CBUS0", B), ("14", "CBUS1", B), ("7", "CBUS2", B), ("16", "CBUS3", B)],
    "Package_SO:SSOP-16_3.9x4.9mm_P0.635mm", "KiCad library / FTDI FT230X")
sym("SW_SLIDE", [("1", "A", P)], [("2", "COMMON", P), ("3", "B", P), ("MP", "FEET", P)], "", "C&K PCM12SMTR")
sym("SWD", [("1", "VCC", P), ("2", "SWDIO", P), ("3", "SWCLK", P)], [("4", "NRST", P), ("5", "GND", P)], "Connector_PinHeader_1.27mm:PinHeader_1x05_P1.27mm_Vertical", "")
for n_ in sorted({ffc_ways(r[2], r[0]) for r in FFC_ROUTES if r[0].startswith("Dock")}):
    h = (n_ + 1) // 2
    sym(f"FH34SRJ-{n_}S", [(str(k + 1), f"{k + 1}", P) for k in range(h)], [(str(k + 1), f"{k + 1}", P) for k in range(h, n_)] + [("MP", "TABS", P)],
        "", "Hirose FH34SRJ")
# two-pin parts and MOSFET, drawn as such
TWO = {"R": "Resistor_SMD:R_0402_1005Metric", "C": "Capacitor_SMD:C_0402_1005Metric", "L": "", "LED": "LED_SMD:LED_0603_1608Metric", "D": "Diode_SMD:D_SOD-323", "NTC": "Resistor_SMD:R_0402_1005Metric",
       "RS": "Resistor_SMD:R_2512_6332Metric"}

# ------------------------------------------------------------------ the circuit
SHEETS = []           # (file, title, [(group title, [part, ...])])
_ref = defaultdict(int)


def part(kind, value, nets, ref=None, note=""):
    if ref is None:
        pre = {"RS": "R", "NTC": "TH", "LED": "D", "NMOS": "Q", "PMOS": "Q"}.get(kind, kind if kind in TWO else "U")
        _ref[pre] += 1
        ref = f"{pre}{_ref[pre]}"
    return dict(kind=kind, value=value, nets=nets, ref=ref, note=note)


def R_(v, a, b, note=""):
    return part("R", v, {"1": a, "2": b}, note=note)


def C_(v, a, b="GND", note=""):
    return part("C", v, {"1": a, "2": b}, note=note)


def Q_(d, g, s, note="80 V", value="NMOS 80V 7mohm"):
    return part("NMOS", value, {"D": d, "G": g, "S": s}, note=note)


def ic(kind, nets, value=None, ref=None):
    """nets: by pin number or by name (then every pin of that name)."""
    s = SYM[kind]
    pins = s["left"] + s["right"]
    out = {}
    for key, net in nets.items():
        hit = [n for n, name, _ in pins if n == key] or [n for n, name, _ in pins if name == key]
        assert hit, f"{kind}: no pin {key}"
        for n in hit:
            out[n] = net
    return part(kind, value or kind, out, ref)


def flex(ref, name):
    n5 = next(r[2] for r in FFC_ROUTES if r[0] == name)
    rename = {"5V": {"Dock -> KrakenSDR": "5V_KRAKEN", "Dock -> HackRF": "5V_HACKRF", "Dock -> Linux": "5V_LINUX", "Dock -> USB hub": "5V_HUB"}[name], "I2C_SDA": "HUB_SDA", "I2C_SCL": "HUB_SCL"}
    pins = {str(k + 1): rename.get(s, s) for k, s in enumerate(pinout(name, n5))}
    return part(f"FH34SRJ-{len(pins)}S", f"to {name.split(' -> ')[1]}", pins | {"MP": "GND"}, ref)


def gate(vin, vout, tag, shdn, uv, ov, sense, note, clamp=False, linear=False, back=False):
    """Power gate: current limit, reverse block, over- and undervoltage lockout. Both comparators switch at 1.25 V. The OV pin only keeps a gate that
    is off from starting; it does not open one that is on. clamp: FB holds the output at the OV voltage until the timer opens the gate (not
    where the output may be higher than the input: FB stands 5.5 V). 6.8 nF on HGATE steady the current limit and slow the start;
    10 nF on TMR end a short circuit before the MOSFETs overheat. The Zener is asked for from 24 V up. linear: the first MOSFET is one that is made
    to carry current with voltage across it. clamp may be the two resistors of its divider. back: this gate lets a Mac's port feed VSYS. Then its
    second MOSFET is not the only thing between VSYS and the Mac: barrier() puts another one behind the shunt, at the net ..._MID. No pin of this chip
    lies beyond that one, so a chip that burns through cannot join VSYS to the port (single_faults.py)."""
    top, low = clamp if isinstance(clamp, tuple) else (ov, "10k")
    if back:
        vout = f"{tag}_MID"
    parts_ = [ic("LTC4364IDE", {"VCC": f"{tag}_VCC", "UV": f"{tag}_UV", "OV": f"{tag}_OV", "~{SHDN}": shdn, "TMR": f"{tag}_TMR", "FB": f"{tag}_FB" if clamp else "GND", "GND": "GND", "PAD": "GND", "HGATE": f"{tag}_HG",
                                "SOURCE": f"{tag}_SRC", "DGATE": f"{tag}_DG", "SENSE": f"{tag}_SNS", "OUT": vout, "~{FLT}": "GATE_FLT_N"}),
              Q_(vin, f"{tag}_HG", f"{tag}_SRC", **(dict(value="NMOS 100V 3mohm", note="100 V, for linear use") if linear else {})), Q_(f"{tag}_SNS", f"{tag}_DG", f"{tag}_SRC"), part("RS", sense, {"1": f"{tag}_SNS", "2": vout}),
              R_("100", vin, f"{tag}_VCC"), C_("100n 100V", f"{tag}_VCC"), C_("10n 50V", f"{tag}_TMR"), C_("6n8 100V", f"{tag}_HG"), R_(uv, vin, f"{tag}_UV"), R_("10k", f"{tag}_UV", "GND"),
              R_(ov, vin, f"{tag}_OV"), R_("10k", f"{tag}_OV", "GND")]
    if clamp:
        parts_ += [R_(top, vout, f"{tag}_FB"), R_(low, f"{tag}_FB", "GND"), part("D", "BZT52C15S", {"1": f"{tag}_HG", "2": f"{tag}_SRC"})]
    return (note, parts_)


# Start-up straps of the three PD controllers (TPS26750 data sheet, tables 7-2 and 7-6): each its own I2C address, all "always enable sink", so
# a flat sled wakes from any port. A strap is a wire to the 3.3 V or 1.5 V output, or a divider (upper and lower resistor).
PDO_PINS = {"MCC": {"GPIO2": "MCC_9V", "GPIO3": "MCC_15V", "GPIO6": "MCC_20V"}}      # high while the Mac's contract is the second, third or fourth offer: events 8, 9 and 10 of the PD controller's settings
STRAPS = {"CHG": ("LDO", "1V5"), "MCC": ("1V5", "1V5"), "MCD": (("200k", "10k"), "LDO")}      # addresses 0x20, 0x21, 0x23


def pd26750(tag, vbus, c1, c2, usb=None):
    """TPS26750 with its EPR companion. Nets of one port start with tag. usb: this port's data pair. It runs through the companion's two SBU switches, which open
    above 4.2 V and take electrostatic shocks: data contacts stand between VBUS contacts, and the hub and the USB switch behind them stand 5 V at most.
    TI's data sheet (SLVSH00) names this use."""
    data = {"C_SBU1": f"{usb}_C_P", "SBU1": f"{usb}_P", "C_SBU2": f"{usb}_C_N", "SBU2": f"{usb}_N"} if usb else {}
    cfg, straps = [], []
    for k, q in enumerate(STRAPS[tag], 1):
        cfg.append(f"{tag}_CFG{k}" if isinstance(q, tuple) else f"{tag}_{q}")
        if isinstance(q, tuple):
            straps += [R_(q[0], f"{tag}_LDO", cfg[-1]), R_(q[1], cfg[-1], "GND")]
    return [ic("TPD4S480", {"VBUS": vbus, "EPR_BLK_G": f"{tag}_BLK", "VBUS_LV": f"{tag}_VLV", "C_CC1": c1, "C_CC2": c2, "RPD_G1": c1, "RPD_G2": c2, "VBIAS": f"{tag}_VBIAS",
                            "CC1": f"{tag}_CC1", "CC2": f"{tag}_CC2", "VPWR": f"{tag}_LDO", "EPR_EN": f"{tag}_EPR_EN", "FLT": f"{tag}_OVP_N", "GND": "GND", "PAD": "GND"} | data),
            Q_(vbus, f"{tag}_BLK", f"{tag}_VLV"),
            ic("TPS26750", {"VBUS": f"{tag}_VLV", "PP5V": "+5V2", "VIN_3V3": "+3V3", "LDO_3V3": f"{tag}_LDO", "LDO_1V5": f"{tag}_1V5", "ADCIN1": cfg[0], "ADCIN2": cfg[1],
                            "CC1": f"{tag}_CC1", "CC2": f"{tag}_CC2", "VSYS": "GND", "I2Ct_SDA": "PD_SDA", "I2Ct_SCL": "PD_SCL", "I2Ct_IRQ": "PD_IRQ_N",
                            "I2Cc_SDA": f"{tag}_ROM_SDA", "I2Cc_SCL": f"{tag}_ROM_SCL", "I2Cc_IRQ": f"{tag}_LDO", "GPIO0": f"{tag}_EPR_EN", "GPIO1": f"{tag}_OVP_N",
                            "GPIO2": "GND", "GPIO3": "GND", "GPIO11": "GND", "GPIO6": "GND", "GPIO7": "GND", "GPIO4/USB_P": "GND", "GPIO5/USB_N": "GND", "GND": "GND", "PAD": "GND"} | PDO_PINS.get(tag, {})),
            ic("24LC512", {"A0": "GND", "A1": "GND", "A2": "GND", "WP": "ROM_LOCK", "SDA": f"{tag}_ROM_SDA", "SCL": f"{tag}_ROM_SCL", "VCC": f"{tag}_LDO", "GND": "GND"}),
            C_("100n 100V", f"{tag}_VBIAS"), C_("100n 100V", f"{tag}_VLV"), C_("10u 10V", f"{tag}_LDO"), C_("10u 10V", f"{tag}_1V5"),
            C_("220p 50V", f"{tag}_CC1"), C_("220p 50V", f"{tag}_CC2"),
            C_("2u2 100V", vbus, note="1 to 10 uF at the port"), C_("10u 10V", "+3V3", note="at VIN_3V3"), C_("22u 10V", "+5V2", note="at PP5V"),
            *straps,
            R_("3k3", f"{tag}_LDO", f"{tag}_ROM_SDA"), R_("3k3", f"{tag}_LDO", f"{tag}_ROM_SCL"), R_("10k", f"{tag}_LDO", f"{tag}_OVP_N"), R_("100k", f"{tag}_EPR_EN", "GND")]


def converter(tag, vout, inductor, shunt, cout, fb_top, fb_bot, en, dtrk, imon, bias, comp, slope):
    """LM5177 four-switch buck-boost from VSYS. The slope resistor follows TI's typical application, in proportion to inductor / shunt
    (69.8 kohm for 1.8 uH and 1 mohm there). Coil, output capacitors and the parts at COMP come from converters.py, which simulates the loop."""
    t = tag
    v = f"{t}_VCC"
    isns = {"ISNSP": f"{t}_OUT", "ISNSN": vout, "IMONOUT": imon} if imon else {"ISNSP": "GND", "ISNSN": "GND", "IMONOUT": v}
    out = f"{t}_OUT" if imon else vout
    pg = "POWER_OK" if t == "C5" else f"{t}_PG"
    p = [ic("LM5177", {"VIN": "VSYS", "BIAS": bias, "EN/UVLO": en, "MODE": v, "SYNC": v, "DTRK": dtrk or v, "CFG": f"{t}_CFG", "SLOPE": f"{t}_SLP", "RT": f"{t}_RT", "SS/ATRK": f"{t}_SS",
                       "COMP": f"{t}_COMP", "FB": f"{t}_FB", "nFLT": pg, "AGND": "GND", "PAD": "GND", "PGND": "GND", "VCC": v, "HB1": f"{t}_HB1", "HO1": f"{t}_HO1", "SW1": f"{t}_SW1",
                       "LO1": f"{t}_LO1", "CSA": f"{t}_CSA", "CSB": f"{t}_CSB", "HB2": f"{t}_HB2", "HO2": f"{t}_HO2", "SW2": f"{t}_SW2", "LO2": f"{t}_LO2", "VOUT": out, **isns}),
         Q_("VSYS", f"{t}_HO1", f"{t}_SW1"), Q_(f"{t}_SW1", f"{t}_LO1", "GND"), Q_(out, f"{t}_HO2", f"{t}_SW2"), Q_(f"{t}_SW2", f"{t}_LO2", "GND"),
         part("RS", shunt, {"1": f"{t}_SW1", "2": f"{t}_L"}), part("L", inductor, {"1": f"{t}_L", "2": f"{t}_SW2"}),
         R_("10", f"{t}_SW1", f"{t}_CSA"), R_("10", f"{t}_L", f"{t}_CSB"), C_("180p 50V", f"{t}_CSA", f"{t}_CSB", "only the shunt's 0.1 V stands across it"), C_("100n 50V", f"{t}_HB1", f"{t}_SW1"), C_("100n 50V", f"{t}_HB2", f"{t}_SW2"),
         C_("2x 22u 10V", v, note="10 uF must be left at 5 V"), C_("4x 10u 100V", "VSYS", note="input"), C_(cout, out, note="output"), R_("78k7", f"{t}_RT", "GND", "400 kHz"), R_(slope, f"{t}_SLP", "GND"), R_("13k3", f"{t}_CFG", "GND"),
         C_("18n 50V", f"{t}_SS"), R_(comp[0], f"{t}_COMP", f"{t}_CZ"), C_(comp[1], f"{t}_CZ"), C_(comp[2], f"{t}_COMP"), R_(fb_top, out, f"{t}_FB"), R_(fb_bot, f"{t}_FB", "GND"), R_("10k", "+3V3", pg)]
    if imon:
        p += [part("RS", "5m 1W", {"1": out, "2": vout}), R_("82k", imon, "GND")]
    return p


def esw(vout, en, ilim, note, timer=False):
    """Load switch for one flex: 5 V in, current limit, soft start. timer: its capacitor (layout_capacitors) lets short peaks of up to twice the limit through."""
    t = vout
    return (note, [ic("TPS25947", {"IN": "+5V2", "EN/UVLO": en, "OVLO": "V5_HIGH", "ILM": f"{t}_ILM", "OUT": vout, "DVDT": f"{t}_SS", "GND": "GND"} | ({"ITIMER": f"{t}_TMR"} if timer else {})),
                   R_(ilim, f"{t}_ILM", "GND"), C_("3n3 50V", f"{t}_SS"), C_("10u 10V", vout)])


SS = ["TX1+", "TX1-", "RX1+", "RX1-", "TX2+", "TX2-", "RX2+", "RX2-"]
SHEETS.append(("1_charger.kicad_sch", "1  Charger input: USB-C PD 3.1, up to 48 V 5 A", [
    ("Charger port and PD controller (sink)", [ic("USB_C", {"VBUS": "VCHG", "CC1": "CHG_C1", "CC2": "CHG_C2", "GND": "GND", "SHIELD": "GND"}, "USB-C PD in", "J1"), *pd26750("CHG", "VCHG", "CHG_C1", "CHG_C2")]),
    gate("VCHG", "VSYS", "GC", "CHG_ON", "24k", "430k", "8m 1W small", "Gate: charger to VSYS. On by itself, so a flat sled starts on 5 V. Locks out below 4.3 V, holds VSYS below 55 V; 6.2 A limit", clamp=True, linear=True),
    ("VSYS bulk (128 uF after bias derating, carries the big loads for 0.25 ms)", [C_("6x 10u 100V", "VSYS"), C_("3x 22u 63V", "VSYS", note="polymer tantalum")]),
]))
SHEETS.append(("2_mac_charge.kicad_sch", "2  Mac's charging port: up to 28 V 5 A out, 5 V 3 A back", [
    ("Port and PD controller (source and sink)", [ic("USB_C", {"VBUS": "VMACC", "CC1": "MCC_C1", "CC2": "MCC_C2", "D+": "USB_MCC_C_P", "D-": "USB_MCC_C_N", "GND": "GND", "SHIELD": "GND"}, "power to the Mac, HackRF's USB", "J2"), *pd26750("MCC", "VMACC", "MCC_C1", "MCC_C2", "USB_MCC")]),
    gate("VMAC", "VMACC", "GS", "MACC_SRC_ON", "24k", "232k", "8m 1W", "Gate: Mac converter to the port. Off until the dock switches it on; holds the port just above the voltage the Mac's contract says (sheet 9); 6.2 A limit", clamp=("47k5", "12k7"), linear=True),
    gate("VMACC", "VSYS", "GB", "GB_EN", "24k", "37k4", "17m 1W", "Gate: 5 V from the Mac to VSYS. Does not start above 5.9 V; 2.9 A limit", back=True),
    ("The way back is shut by wire while the way out is open: the power going out can never come back in", [
        R_("10k", "MACC_BACK_ON", "GB_EN"), ic("2N7002K", {"G": "MACC_SRC_ON", "D": "GB_EN", "S": "GND"})]),
]))
SHEETS.append(("3_mac_data.kicad_sch", "3  Mac's data port: USB 2.0, 5 V 3 A in, never charges the Mac", [
    ("Port and PD controller (sink, USB device)", [
        ic("USB_C", {"VBUS": "VMACD", "CC1": "MCD_C1", "CC2": "MCD_C2", "D+": "USB_UP_C_P", "D-": "USB_UP_C_N", "GND": "GND", "SHIELD": "GND"}, "data to the Mac", "J3"), *pd26750("MCD", "VMACD", "MCD_C1", "MCD_C2", "USB_UP")]),
    gate("VMACD", "VSYS", "GD", "MACD_ON", "24k", "37k4", "17m 1W", "Gate: 5 V from the Mac to VSYS. On by itself, so the sled carries on when the charger is pulled; 2.9 A limit", back=True),
]))
SHEETS.append(("4_converter_5v.kicad_sch", "4  5.12 V converter: feeds every board in the sled", [
    ("LM5177 buck-boost, 4.5 to 48 V in, 5.12 V 11 A out (all fuses together: 10.8 A), so that no board sees more than 5.25 V. Reference 1.0 V", converter("C5", "+5V2", "2u2 29A 8mohm", "2m5 3W", "6x 100u 10V", "41k2", "10k", "C5_EN", None, None, "+5V2", ("12k", "6n8 100V", "150p 50V"), "34k")),
    ("Starts above 4.2 V", [R_("47k5", "VSYS", "C5_EN"), R_("20k", "C5_EN", "GND")]),
    ("3.3 V for the logic. Stands 30 V at its input, so a broken 5 V converter does not take the logic with it", [ic("TPS62933", {"VIN": "+5V2", "EN": "V3_EN", "SS": "V3_SS", "GND": "GND", "BST": "V3_BST", "SW": "V3_SW", "FB": "V3_FB"}), C_("22u 10V", "+5V2"), C_("22u 10V", "+3V3")]),
]))
SHEETS.append(("5_converter_mac.kicad_sch", "5  Mac converter: 5 to 28 V, set by the dock's microcontroller", [
    ("LM5177 buck-boost. DTRK (PWM) scales the output from 28 V down", converter("CM", "VMAC", "4u7 24A 15mohm", "3m 1W", "6x 10u 50V", "270k", "10k", "MAC_CONV_ON", "MAC_VSET", "MAC_IMON", "+5V2", ("8k2", "6n8 100V", "150p 50V"), "60k4")),
    ("Converter and port gate run only while the dock asks AND the charger is there: SHED_N stops both without software, and so does POWER_OK (5 V too low, or the board too hot)", [
        ic("74LVC1G11", {"A": "MAC_CONV_REQ", "B": "SHED_N", "C": "POWER_OK", "4": "MAC_CONV_ON", "VCC": "+3V3", "GND": "GND"}), ic("74LVC1G11", {"A": "MACC_SRC_REQ", "B": "SHED_N", "C": "POWER_OK", "4": "MACC_SRC_ON", "VCC": "+3V3", "GND": "GND"}),
        R_("100k", "MAC_CONV_REQ", "GND"), R_("100k", "MACC_SRC_REQ", "GND"), R_("100k", "MAC_CONV_ON", "GND"), R_("100k", "MACC_SRC_ON", "GND"), R_("100k", "MAC_VSET", "GND"), C_("100n 50V", "+3V3")]),
]))
SHEETS.append(("6_control.kicad_sch", "6  Control: microcontroller, fast shut-off, radio silence", [
    ("Microcontroller: runs firmware/dock", [
        ic("STM32G0B1CBT", {"VBAT": "+3V3", "VDD": "+3V3", "VREF+": "+3V3", "VSS": "GND", "PF2/NRST": "MCU_RST", "PA13/SWDIO": "SWDIO", "PA14/SWCLK": "SWCLK", "PA0": "VSYS_MON", "PA1": "5V_MON", "PA2": "MAC_IMON",
                            "PA3": "NTC_FRONT", "PA4/DAC1": "SHED_REF", "PA5": "NTC_REAR", "PA6/TIM3": "MAC_VSET", "PA7": "VCHG_DIV", "PA8": "PD_IRQ_N", "PA9": "HOST_TX", "PA10": "HOST_RX", "PA15": "GATE_FLT_N", "PB8/I2C1_SCL": "PD_SCL", "PB9/I2C1_SDA": "PD_SDA",
                            "PB10/I2C2_SCL": "HUB_SCL", "PB11/I2C2_SDA": "HUB_SDA", "PB0": "POWER_OK", "PB1": "SEE_EPR", "PC13": "GB_SEE", "PC14": "GD_SEE", "PC15": "GS_SEE", "PF0": "SEE_9V", "PF1": "SEE_15V", "PA12": "SEE_20V", "PB2": "SHED_ARM", "PB3": "KRAKEN_REQ", "PB4": "HACKRF_REQ", "PB5": "LINUX_REQ",
                            "PB6": "USB_KRAKEN_SEL", "PB7": "USB_KRAKEN_OFF", "PB12": "CHG_REQ", "PB13": "MACD_ON", "PB14": "MACC_BACK_ON", "PB15": "MACC_SRC_REQ", "PC6": "MAC_CONV_REQ", "PC7": "SILENCE_N",
                            "PD0": "HACKRF_TX_REQ", "PD1": "LINUX_OFF_N", "PD2": "USB_HUB_RUN", "PD3": "USB_HACKRF_SEL", "PA11": "ROM_LOCK"}),
        ic("SWD", {"VCC": "+3V3", "SWDIO": "SWDIO", "SWCLK": "SWCLK", "NRST": "MCU_RST", "GND": "GND"}, "programming", "J8"),
        C_("100n 50V", "+3V3"), C_("4u7 10V", "+3V3"), C_("100n 50V", "MCU_RST"), R_("270k", "VSYS", "VSYS_MON"), R_("10k", "VSYS_MON", "GND"), R_("10k", "+5V2", "5V_MON"), R_("10k", "5V_MON", "GND"),
        R_("2k2", "+3V3", "PD_SCL"), R_("2k2", "+3V3", "PD_SDA"), R_("2k2", "+3V3", "HUB_SCL"), R_("2k2", "+3V3", "HUB_SDA"), R_("10k", "+3V3", "PD_IRQ_N"), R_("10k", "+3V3", "GATE_FLT_N")]),
    ("Serial line to the Mac: state, wishes, permission to transmit", [
        ic("FT230XS", {"VCC": "+3V3", "VCCIO": "+3V3", "3V3OUT": "+3V3", "~{RESET}": "+3V3", "USBDP": "USB_DOCK_FP", "USBDM": "USB_DOCK_FN", "GND": "GND", "TXD": "HOST_RX", "RXD": "HOST_TX", "~{CTS}": "GND"}),
        R_("27", "USB_DOCK_P", "USB_DOCK_FP"), R_("27", "USB_DOCK_N", "USB_DOCK_FN"), C_("47p 50V", "USB_DOCK_FP"), C_("47p 50V", "USB_DOCK_FN"), C_("100n 50V", "+3V3"), C_("4u7 10V", "+3V3"), R_("10k", "+3V3", "HOST_RX")]),
    ("Plate temperature: beside two of the board's screws, which carry the plate's heat", [
        part("NTC", "10k NTC", {"1": "NTC_FRONT", "2": "GND"}), R_("10k", "+3V3", "NTC_FRONT"), part("NTC", "10k NTC", {"1": "NTC_REAR", "2": "GND"}), R_("10k", "+3V3", "NTC_REAR")]),
    ("Fast shut-off, no software: armed and charger below SHED_REF pulls SHED_N low", [
        ic("LMV331", {"IN+": "SHED_REF", "IN-": "VCHG_DIV", "OUT": "CHG_LOW", "VCC": "+3V3", "GND": "GND"}), ic("74LVC1G00", {"A": "CHG_LOW", "B": "SHED_ARM", "4": "SHED_N", "VCC": "+3V3", "GND": "GND"}),
        R_("270k", "VCHG", "VCHG_DIV"), R_("10k", "VCHG_DIV", "GND"), C_("1n 50V", "VCHG_DIV"), R_("10k", "+3V3", "CHG_LOW"), R_("100k", "SHED_ARM", "GND")]),
    ("Radio silence: the switch pulls SILENCE_N low; the HackRF may transmit only if the dock asks AND the switch is off", [
        ic("SW_SLIDE", {"COMMON": "SILENCE_N", "B": "GND", "FEET": "GND"}, "radio silence", "SW1"), ic("74LVC1G08", {"A": "HACKRF_TX_REQ", "B": "SILENCE_N", "4": "HACKRF_TX_EN", "VCC": "+3V3", "GND": "GND"}),
        R_("10k", "+3V3", "SILENCE_N"), R_("100k", "HACKRF_TX_REQ", "GND"), R_("1k", "+3V3", "SIL_LED"), part("LED", "amber", {"1": "SILENCE_N", "2": "SIL_LED"})]),
]))
SHEETS.append(("7_outputs.kicad_sch", "7  Load switches and the four flex connectors", [
    ("KrakenSDR and HackRF go off at once when SHED_N or POWER_OK falls", [
        ic("74LVC1G11", {"A": "KRAKEN_REQ", "B": "SHED_N", "C": "POWER_OK", "4": "KRAKEN_ON", "VCC": "+3V3", "GND": "GND"}), ic("74LVC1G11", {"A": "HACKRF_REQ", "B": "SHED_N", "C": "POWER_OK", "4": "HACKRF_ON", "VCC": "+3V3", "GND": "GND"}),
        R_("100k", "KRAKEN_REQ", "GND"), R_("100k", "HACKRF_REQ", "GND"), R_("100k", "LINUX_HOLD", "GND"), R_("100k", "+5V2", "HUB_ON")]),
    esw("5V_KRAKEN", "KRAKEN_ON", "1k1", "KrakenSDR, 3.0 A limit"), esw("5V_HACKRF", "HACKRF_ON", "3k32", "HackRF, 1.0 A limit"),
    esw("5V_LINUX", "LINUX_HOLD", "1k82", "Linux computer, 1.8 A limit"), esw("5V_HUB", "HUB_ON", "665", "USB hub and everything behind it, 5.0 A limit, always on. The timer lets the modem's 0.6 ms bursts pass", timer=True),
    ("KrakenSDR's USB: to the Mac (SEL low) or to the Linux computer", [
        ic("FSUSB42MUX", {"D+": "USB_KRAKEN_P", "D-": "USB_KRAKEN_N", "HSD1+": "USB_KRAKEN_MAC_P", "HSD1-": "USB_KRAKEN_MAC_N", "HSD2+": "USB_KRAKEN_LX_P", "HSD2-": "USB_KRAKEN_LX_N", "SEL": "USB_KRAKEN_SEL", "~{OE}": "USB_KRAKEN_OFF",
                          "VCC": "+3V3", "GND": "GND"}), R_("100k", "USB_KRAKEN_SEL", "GND"), R_("100k", "USB_KRAKEN_OFF", "GND"), C_("100n 50V", "+3V3")]),
    ("Flex connectors. Contacts as in docs/wiring_plan.md; numbers run the other way at the far end", [flex("J4", "Dock -> KrakenSDR"), flex("J5", "Dock -> HackRF"), flex("J6", "Dock -> Linux"), flex("J7", "Dock -> USB hub")]),
]))
SHEETS.append(("8_usb_hub.kicad_sch", "8  USB 2.0 hub on the Mac's data port", [
    ("Four ports: KrakenSDR, Linux computer, hub board, dock's serial line. The HackRF has the Mac's other port to itself. Straps: self powered, ports 1 to 3 cannot be unplugged", [
        ic("USB2514B", {"USBDP_UP": "USB_UP_P", "USBDM_UP": "USB_UP_N", "VBUS_DET": "HUB_VDET", "RESET_N": "USB_HUB_RUN", "XTALIN": "HUB_X1", "XTALOUT": "HUB_X2", "RBIAS": "HUB_RBIAS", "CRFILT": "HUB_CR", "PLLFILT": "HUB_PLL",
                        "SCL/CFG_SEL0": "HUB_CFG0", "HS_IND/CFG_SEL1": "HUB_CFG1", "SDA/NON_REM1": "HUB_NR1", "SUSP_IND/NON_REM0": "HUB_NR0", "TEST": "GND", "VDDA33": "+3V3", "VDD33": "+3V3", "VSS": "GND",
                        "USBDP_DN1": "USB_KRAKEN_MAC_P", "USBDM_DN1": "USB_KRAKEN_MAC_N", "USBDP_DN2": "USB_LINUX_P", "USBDM_DN2": "USB_LINUX_N", "USBDP_DN3": "USB_HUB_P", "USBDM_DN3": "USB_HUB_N",
                        "USBDP_DN4": "USB_DOCK_P", "USBDM_DN4": "USB_DOCK_N"}, "USB2514BI-AEZG"),
        ic("XTAL", {"XIN": "HUB_X1", "XOUT": "HUB_X2", "GND": "GND"}, "24 MHz", "Y1"),
        C_("18p 50V", "HUB_X1"), C_("18p 50V", "HUB_X2"), R_("1M", "HUB_X1", "HUB_X2"), R_("12k", "HUB_RBIAS", "GND", "1 %"), C_("1u 10V", "HUB_CR"), C_("1u 10V", "HUB_PLL"),
        R_("100k", "VMACD", "HUB_VDET"), R_("100k", "HUB_VDET", "GND"), R_("100k", "USB_HUB_RUN", "GND"), R_("100k", "HUB_CFG0", "GND"), R_("100k", "HUB_CFG1", "GND"), R_("10k", "+3V3", "HUB_NR0"), R_("10k", "+3V3", "HUB_NR1"),
        *[C_("100n 50V", "+3V3") for _ in range(6)], C_("4u7 10V", "+3V3")]),
]))



GUARD = "9_mac_guard.kicad_sch"
SHEETS.append((GUARD, "9  Protects the Mac without software", []))


def single_capacitors():
    """The groups above say "6x 10u 100V" for six capacitors side by side. On the board each needs its own number: the first keeps the
    group's, the others count on after the last one."""
    for _, _, groups in SHEETS:
        for k, (title, ps) in enumerate(groups):
            out = []
            for p in ps:
                m = re.fullmatch(r"(\d+)x (.+)", p["value"]) if p["kind"] == "C" else None
                out.append(p | {"value": m[2]} if m else p)
                out += [part("C", m[2], dict(p["nets"]), note=p["note"]) for _ in range(int(m[1]) - 1)] if m else []
            groups[k] = (title, out)


def layout_capacitors():
    """Capacitors the board layout showed to be missing: chips that shared one with a chip on the other side of the board."""
    at = lambda ref: next(ps for _, _, groups in SHEETS for _, ps in groups if any(p["ref"] == ref for p in ps))
    for ref, value, net, note in (("U27", "100n 50V", "+5V2", "at IN of U27"), ("U28", "100n 50V", "+5V2", "at IN of U28"), ("U29", "100n 50V", "+5V2", "at IN of U29"), ("U30", "100n 50V", "+5V2", "at IN of U30"),
                                  ("U22", "100n 50V", "+3V3", "at U22"), ("U23", "100n 50V", "+3V3", "at U23"), ("U24", "100n 50V", "+3V3", "at U24"), ("U25", "100n 50V", "+3V3", "at U25, U26"),
                                  ("U15", "100n 100V", "VSYS", "at VIN of U15"), ("U17", "100n 100V", "VSYS", "at VIN of U17"), ("U15", "1u 10V", "+5V2", "at BIAS of U15"), ("U17", "1u 10V", "+5V2", "at BIAS of U17"), ("U30", "3n3 50V", "5V_HUB_TMR", "timer of U30: 1.7 to 4.8 ms")):
        at(ref).append(C_(value, net, note=note))


def group(title, near):
    """A new group of parts on the sheet that holds the part "near", or on the sheet of that file name."""
    ps = []
    next(groups for file, _, groups in SHEETS if file == near or any(p["ref"] == near for _, q in groups for p in q)).append((title, ps))
    return ps


def protections():
    """Added after the engineer's questions were written (hardware/review_pack): these keep the numbers of all other parts as they were."""
    at = lambda ref: next(ps for _, _, groups in SHEETS for _, ps in groups if any(p["ref"] == ref for p in ps))
    # a surge diode on each port's supply contacts: 60 V at most at the charger, what the MOSFETs behind it stand; 40 V at most at the Mac's ports
    for socket, net, kind in (("J1", "VCHG", "TVS5200"), ("J2", "VMACC", "TVS3300"), ("J3", "VMACD", "TVS3300")):
        at(socket).append(ic(kind, {"IN": net, "GND": "GND"}))
    clamp_steps(at)
    at("C13").extend(C_("10u 100V", "VSYS") for _ in range(5))
    for chip, t in (("U15", "C5"), ("U17", "CM")):                                                    # the two switches whose edges make the noise (ringing.py)
        next(p for p in at(chip) if p["kind"] == "C" and p["nets"]["1"] == f"{t}_HB1")["nets"]["1"] = f"{t}_BT1"
        at(chip).append(R_("4R7", f"{t}_HB1", f"{t}_BT1", "slows the closing edge, not the opening one: the driver waits only 20 ns between the two MOSFETs"))
        next(p for p in at(chip) if p["kind"] == "NMOS" and p["nets"]["G"] == f"{t}_LO2")["nets"]["G"] = f"{t}_LO2G"
        at(chip).append(R_("1R", f"{t}_LO2", f"{t}_LO2G", "slows the edge"))
    for chip, net in (("U15", "VSYS"), ("U17", "VSYS"), ("U17", "CM_OUT")):
        at(chip).append(C_("100n 100V", net, note="right beside the switches: keeps the fast part of their current in a small loop"))
    # ---- second round: the thirteen questions of 28 December 2026
    for chip, t in (("U15", "C5"), ("U17", "CM")):
        for sw in ("SW1", "SW2"):
            r, c = ("0R68", "4n7 50V") if (t, sw) == ("C5", "SW2") else ("3R3 0.75W", "330p 100V")
            at(chip).extend([R_(r, f"{t}_{sw}", f"{t}_{sw}_SN", "swallows the ringing after each edge"), C_(c, f"{t}_{sw}_SN")])
    at("U15").extend(C_("330u 6.3V", "+5V2", note="output, polymer: a load that goes or comes moves the 5 V by 4 % at most") for _ in range(2))
    at("U17").extend(C_("22u 63V", "CM_OUT", note="output, polymer") for _ in range(2))
    at("U16").extend([part("L", "4u7 2A 4x4x1.8", {"1": "V3_SW", "2": "+3V3"}), C_("100n 50V", "V3_BST", "V3_SW"), C_("10n 50V", "V3_SS"), C_("100n 50V", "+5V2", note="at VIN of U16"), C_("22u 10V", "+3V3"),
                      R_("100k", "+5V2", "V3_EN"), R_("31k6", "+3V3", "V3_FB"), R_("10k", "V3_FB", "GND")])
    for tag, port in (("GB", "charging"), ("GD", "data")):
        group(f"Second barrier behind the Mac's {port} port: closed above 9.5 V on VSYS at the latest, open below 6. It needs no supply, no software and nothing of the gate before it", GUARD).extend(barrier(tag))
    at("U27").extend([R_("39k", "+5V2", "V5_HIGH", "every load switch opens above 5.9 V"), R_("10k", "V5_HIGH", "GND"), C_("1n 50V", "V5_HIGH")])
    group("Too hot: opens POWER_OK at 100 degC beside the converters, lets go at 90. Works without software", "U20").extend([
        ic("TMP390", {"SETA": "HOT_A", "SETB": "HOT_B", "OUTA": "POWER_OK", "VDD": "+3V3", "GND": "GND"}), R_("162k", "HOT_A", "GND", "100 degC"), R_("10k", "HOT_B", "GND", "hysteresis 10 degC, cold alarm not used"), C_("100n 50V", "+3V3", note="at the temperature switch")])
    group("HackRF's USB: straight to the Mac's charging port (SEL low), or to the hub on the data port if the Mac is not the USB host there. The hub's first port then belongs to the HackRF, and the KrakenSDR to the Linux computer", "U31").extend([
        ic("FSUSB42MUX", {"D+": "USB_HACKRF_P", "D-": "USB_HACKRF_N", "HSD1+": "USB_MCC_P", "HSD1-": "USB_MCC_N", "HSD2+": "USB_KRAKEN_MAC_P", "HSD2-": "USB_KRAKEN_MAC_N", "SEL": "USB_HACKRF_SEL", "~{OE}": "GND", "VCC": "+3V3", "GND": "GND"}),
        R_("100k", "USB_HACKRF_SEL", "GND"), C_("100n 50V", "+3V3", note="at the HackRF's USB switch")])
    at("U3").append(R_("100k", "+3V3", "ROM_LOCK", "the three PD controllers' settings cannot be overwritten unless the microcontroller pulls this low"))
    # ---- third round: what single_faults.py and the last open questions asked for
    group("5 V too high (a burnt MOSFET or a broken feedback in U15): above 6.5 V the charger's gate and the converter go off for a second or two, whatever the microcontroller says. The surge diode holds the rail meanwhile", "U15").extend([
        ic("TL431", {"REF": "OV5_REF", "K": "OV5_K", "A": "GND"}), R_("39k", "+5V2", "OV5_REF", "opens above 6.5 V"), R_("24k", "OV5_REF", "GND"), C_("1n 50V", "OV5_REF"),
        ic("BC857B", {"B": "OV5_B", "E": "+5V2", "C": "OV5"}), R_("470", "+5V2", "OV5_B", "a TL431 already draws some current below its threshold: up to 1 mA must not open the transistor"), R_("1k", "OV5_B", "OV5_K"),
        R_("100", "OV5", "OV5_HOLD"), C_("1u 10V", "OV5_HOLD"), R_("1M", "OV5_HOLD", "GND", "holds for a second or two"),
        ic("2N7002KDW", {"G1": "OV5", "D1": "CHG_ON", "S1": "GND", "G2": "OV5", "D2": "C5_EN", "S2": "GND"}), R_("10k", "CHG_REQ", "CHG_ON"),
        part("D", "SMBJ5.0A", {"1": "+5V2", "2": "GND"}, note="holds the 5 V rail below 12 V until the charger is off")])
    group("The microcontroller looks between the two MOSFETs of each gate: with the gate off there must be no voltage. So a burnt MOSFET is found before the barrier behind it is ever needed", GUARD).extend([
        R_("270k", "GB_SRC", "GB_SEE"), R_("300k", "GB_SEE", "GND"), R_("270k", "GD_SRC", "GD_SEE"), R_("300k", "GD_SEE", "GND"),
        R_("270k", "GS_SRC", "GS_SEE"), R_("1M", "GS_SEE", "GND"), part("D", "BZT52C4V7S", {"1": "GS_SEE", "2": "GND"}, note="28 V stand on the other side")])
    group("... and at the port's voltage step. 1 Mohm each: a microcontroller that has gone mad cannot move the step through them", GUARD).extend(
        R_("1M", net, see) for net, see in (("MCC_9V", "SEE_9V"), ("MCC_15V", "SEE_15V"), ("MCC_20V", "SEE_20V"), ("MCC_EPR_EN", "SEE_EPR")))
    # ---- fourth: a restart of the microcontroller must not cut the Linux computer's power in the middle of writing
    at("U29").extend([C_("100n 50V", "LINUX_HOLD", note="keeps the supply on for 10 ms while the microcontroller restarts"), R_("1k", "LINUX_REQ", "LINUX_HOLD", "so that the pin never charges it with more than 4 mA")])
    # ---- fifth: the review of 29 December 2026
    for chip, tag in (("U4", "GC"), ("U8", "GS"), ("U9", "GB"), ("U14", "GD")):
        next(p for p in at(chip) if p["kind"] == "NMOS" and p["nets"]["G"] == f"{tag}_HG")["nets"]["G"] = f"{tag}_HGR"
        at(chip).append(R_("10", f"{tag}_HG", f"{tag}_HGR", "at the MOSFET's gate: one that carries current with voltage across it, its gate held by a bare capacitor, may oscillate at some 10 MHz"))
    for chip, tag in (("U1", "CHG"), ("U5", "MCC"), ("U11", "MCD")):
        at(chip).append(C_("1u 10V", f"{tag}_LDO", note=f"at VPWR of {chip}"))
    for chip, tag in (("U3", "CHG"), ("U7", "MCC"), ("U13", "MCD")):
        at(chip).append(C_("100n 50V", f"{tag}_LDO", note=f"at the settings' memory {chip}"))


def barrier(tag):
    """What lies between a Mac's port and VSYS besides the gate: a P-channel MOSFET that conducts only while VSYS is low.
    BC846B: its base sees VSYS / 13, so it conducts from 6.3 V (hot) to 9.5 V (cold) and up. Then the first half of the 2N7002K pair lets go, and
    the MOSFET's gate goes to its source. When VSYS falls, the gate is pulled down within about 15 us. The second half reports a broken barrier:
    with VSYS at a charger's voltage nothing may be left in the middle (..._MID)."""
    return [part("PMOS", "PMOS 80V 25mohm", {"D": f"{tag}_MID", "G": f"{tag}_BG", "S": "VSYS"}, note="second barrier"),
            ic("BC846B", {"B": f"{tag}_BB", "C": f"{tag}_BK", "E": "GND"}),
            ic("2N7002KDW", {"G1": f"{tag}_BK", "D1": f"{tag}_BD", "S1": "GND", "G2": f"{tag}_BM", "D2": "GATE_FLT_N", "S2": "GND"}),
            R_("120k", "VSYS", f"{tag}_BB"), R_("10k", f"{tag}_BB", "GND"), R_("100k", "VSYS", f"{tag}_BK"), R_("47k5", "VSYS", f"{tag}_BG"), R_("2k2", f"{tag}_BG", f"{tag}_BD"),
            R_("100k", f"{tag}_MID", f"{tag}_BM"), R_("10k", f"{tag}_BM", "GND")]


# the clamp's steps: contract, net that is high then, resistor that it adds to the divider's lower half
STEPS = {9: ("MCC_9V", "14k"), 15: ("MCC_15V", "5k62"), 20: ("MCC_20V", "3k74"), 28: ("MCC_EPR_EN", "2k43")}


def clamp_steps(at):
    """The highest voltage the Mac can get follows its contract, set by the PD controller's own outputs, not by the firmware: 5.9, 10.2, 16.5, 21.8 or
    30.4 V. Each step closes about 20 ms after the contract, while the converter still waits, and opens 36 ms after it, when the converter is down.
    The three lower steps hang on a common MOSFET that opens in extended range, where a 20 V contract may stand beside MCC_EPR_EN."""
    ps = at("U8")
    ps.append(ic("2N7002KDW", {"G1": "GS_G28", "D1": "GS_R28", "S1": "GND", "G2": "GS_G28", "D2": "GS_SPR", "S2": "GND"}))
    ps.append(R_(STEPS[28][1], "GS_FB", "GS_R28", "28 V contract: clamp at 30.4 V"))
    more = group("The charging port's highest voltage follows the contract, without software. MCC_9V, MCC_15V, MCC_20V: outputs of the PD controller, high while that offer is the Mac's contract", GUARD)
    ps[-2]["nets"] |= {"3": "GS_SPR_N"}                    # D2 pulls the gate of the common MOSFET down in extended range
    gates = {9: ("1", "2", "6"), 15: ("4", "5", "3")}
    more.append(ic("2N7002KDW", {**{gates[9][0]: "GS_SPR", gates[9][1]: "GS_G9", gates[9][2]: "GS_R9"}, **{gates[15][0]: "GS_SPR", gates[15][1]: "GS_G15", gates[15][2]: "GS_R15"}}))
    more.append(ic("2N7002KDW", {"S1": "GS_SPR", "G1": "GS_G20", "D1": "GS_R20", "S2": "GND", "G2": "GS_SPR_N", "D2": "GS_SPR"}))
    more.append(R_("100k", "+3V3", "GS_SPR_N"))
    for volts, (net, r) in STEPS.items():
        if volts < 28:
            more += [R_(r, "GS_FB", f"GS_R{volts}", f"{volts} V contract"), R_("100k", net, "GND")]
        more += [R_("300k", net, f"GS_G{volts}"), C_("100n 50V", f"GS_G{volts}")]
    more.append(part("D", "BZT52C4V7S", {"1": "GS_FB", "2": "GND"}, note="FB stands 5.5 V"))


single_capacitors()
if PROJECT == "dock":
    layout_capacitors()
    protections()

FLAGS = ["GND", "VCHG", "VSYS", "VMACC", "VMACD", "VMAC", "+5V2", *[f"{t}_VCC" for t in ("GC", "GS", "GB", "GD")]]     # rails that no "power output" pin drives; +3V3 has one, at the FT230X, which is fed there

# ------------------------------------------------------------------ checks on the list itself
# highest voltage each rail can reach, with 5 % on top of the contract; the rest of the nets are 5.5 V or below, or float with a MOSFET
VMAX = {"VCHG": 50.4, "VSYS": 50.4, "VMAC": 29.4, "VMACC": 29.4, "CM_OUT": 29.4, "VMACD": 5.5, "+5V2": 5.5, "+3V3": 3.6}
RATING = {"LTC4364IDE": 80, "LM5177": 60, "TPD4S480": 51, "TPS26750": 24, "TPS25947": 23, "NMOS": 80, "PMOS": 80, "AP2112K-3.3": 6, "TPS62933": 30, "BC846B": 65, "2N7002KDW": 60, "TVS3300": 33, "TMP390": 5.5, "74LVC1G11": 5.5, "STM32G0B1CBT": 3.6, "FSUSB42MUX": 5.5,
          "LMV331": 5.5, "TL431": 36, "BC857B": 45, "TVS5200": 52, "2N7002K": 60, "FT230XS": 5.5, "74LVC1G08": 5.5, "74LVC1G00": 5.5, "24LC512": 5.5, "USB2514B": 3.6}


def all_parts():
    return [p for _, _, groups in SHEETS for _, ps in groups for p in ps]


def check_list():
    """What holds for every board."""
    bad, ends, refs = [], defaultdict(list), set()
    for p in all_parts():
        if p["ref"] in refs:
            bad.append(f"{p['ref']} is used twice")
        refs.add(p["ref"])
        for pin, net in p["nets"].items():
            ends[net].append(f"{p['ref']}.{pin}")
        rated = RATING.get(p["kind"])
        if p["kind"] == "C":
            m = re.search(r"([\d.]+)V", p["value"])
            rated = float(m.group(1)) if m else None
            if rated is None:
                bad.append(f"{p['ref']}: capacitor without a voltage rating")
        for net in p["nets"].values():
            if rated and VMAX.get(net, 0) > rated:
                bad.append(f"{p['ref']} ({p['value']}) is rated {rated} V but {net} reaches {VMAX[net]} V")
    bad += [f"net {n} has one end only: {e[0]}" for n, e in ends.items() if len(e) < 2]
    return bad


def review():
    """Faults the review against the data sheets found, so that they do not come back."""
    bad, by = [], defaultdict(list)
    for p in all_parts():
        by[p["kind"]].append(p)
    ohm = lambda s: float(re.sub(r"[kRM]", ".", s)) * (1e3 if "k" in s else 1e6 if "M" in s else 1)
    r_to = lambda net: {n: ohm(p["value"]) for p in by["R"] if net in p["nets"].values() for n in p["nets"].values() if n != net}
    farad = lambda net: sum(float(m[2].replace("u", ".")) * int(m[1] or 1) for p in by["C"] if net in p["nets"].values() and (m := re.match(r"(?:(\d+)x )?(\d+u\d*)", p["value"])))
    for p in by["TPS25947"]:
        if {"3", "4"} & set(p["nets"]):
            bad.append(f"{p['ref']}: AUXOFF and FLT are open-drain outputs of the TPS259470, FLT must not hang on the supply")
    for name, _, n5, loads, _ in FFC_ROUTES if by["TPS25947"] else ():      # each cable's fuse: above what the cable has to carry, below what its contacts stand
        vout = {"KrakenSDR": "5V_KRAKEN", "HackRF": "5V_HACKRF", "Linux": "5V_LINUX", "USB hub": "5V_HUB"}.get(name.split(" -> ")[1])
        if vout:
            amps, need = 3334 / r_to(f"{vout}_ILM")["GND"], FFC_PEAK_A.get(name, sum(POWER_W[k] for k in loads) / 5)
            low, high = amps * 0.888, amps * 1.088                          # tolerance from the data sheet's table, 1.65 kohm and less
            if high > n5 * FFC["contact_a"]:
                bad.append(f"{name}: its fuse lets {high:.2f} A through, the {n5} contacts stand {n5 * FFC['contact_a']:.1f} A")
            if low < need:
                bad.append(f"{name}: its fuse may open at {low:.2f} A, the cable has to carry {need:.2f} A")
    for p in by["TPS26750"]:
        if p["nets"].get("13") != "GND":
            bad.append(f"{p['ref']}: the unused GPIO11 belongs on ground")
    for p in by["TPD4S480"]:
        if not 1 <= farad(p["nets"]["20"]) <= 10:
            bad.append(f"{p['nets']['20']} needs 1 to 10 uF at the port")
    behind = {v for p in by["TPD4S480"] for k, v in p["nets"].items() if k in ("1", "2")}
    for p in by["USB_C"]:
        if {p["nets"].get(k) for k in ("A6", "B6", "A7", "B7")} - {None} - behind:
            bad.append(f"{p['ref']}: the data contacts have no protection against VBUS and electrostatic shocks")
    if by["TL431"] and .5 / r_to("OV5_B")["+5V2"] < 1e-3:                       # 0.5 V opens a hot BC857B, 1 mA is what a TL431 may draw below its threshold
        bad.append("the 5 V latch could trip on the current a TL431 draws below its threshold")
    for p in by["LTC4364IDE"]:
        n = p["nets"]
        gates = [k for k, v in r_to(n["5"]).items() if v == 10]
        if not any(q["nets"]["G"] in gates for q in by["NMOS"]):
            bad.append(f"{p['ref']}: no resistor at the gate of the MOSFET that limits the current")
        if not any(n["5"] in c["nets"].values() for c in by["C"]):
            bad.append(f"{p['ref']}: no capacitor on HGATE")
        if n["14"] != "GND" and n["1"] != "VMACC":
            low, top = r_to(n["14"])["GND"], r_to(n["14"])[n["1"]]
            if VMAX.get(n["1"], 5.5) * low / (low + top) > 1.25:
                bad.append(f"{p['ref']}: the clamp is below the highest normal voltage, {VMAX.get(n['1'], 5.5)} V")
        if n["6"] in ("GC_VCC", "GS_VCC") and not any(q["nets"]["G"] in gates and q["value"] == "NMOS 100V 3mohm" for q in by["NMOS"]):
            bad.append(f"{p['ref']}: this gate needs a MOSFET made for linear use: it carries current with voltage across it, while a charger steps up or while it holds the Mac's voltage down")
        if n["6"] == "GB_VCC" and not any(q["nets"] == {"1": "MACC_SRC_ON", "3": n["7"], "2": "GND"} for q in by["2N7002K"]):
            bad.append("the Mac's 28 V could come back into VSYS")
    bad += mac_guard(by, r_to)
    for port in {p["nets"]["A4"] for p in by["USB_C"]}:
        if not any(port in p["nets"].values() for p in by["TVS5200"] + by["TVS3300"]):
            bad.append(f"{port}: no surge diode at the socket")
    for p in by["LM5177"]:
        t, n = p["nets"]["3"], p["nets"]
        coil = next(float(q["value"].split()[0].replace("u", ".")) for q in by["L"] if n["25"] in q["nets"].values())
        shunt = next(float(q["value"].split()[0].replace("m", ".").rstrip(".")) for q in by["RS"] if n["36"] in q["nets"].values())
        if not .95 <= r_to(n["14"])["GND"] / (69.8e3 * coil / 1.8 / shunt) <= 1.05:
            bad.append(f"{p['ref']}: slope resistor does not suit the inductor and the shunt")
    if by["LM5177"]:
        fuses = sum(3334 / r_to(p["nets"]["9"])["GND"] * 1.088 for p in by["TPS25947"])
        shunt = next(float(q["value"].split()[0].replace("m", ".").rstrip(".")) for q in by["RS"] if "C5_SW1" in q["nets"].values())
        if 38.5 / shunt < fuses + 2.5:                                        # least current limit against all cables at their fuses, the dock's own 0.8 A and half the coil's ripple
            bad.append(f"the 5 V converter may limit at {38.5 / shunt:.1f} A, the fuses behind it let {fuses:.1f} A through")
        for p in by["TPS25947"]:
            low = r_to(p["nets"]["2"]) if p["nets"]["2"] != "GND" else {}
            if not low or not 5.6 <= 1.2 * (1 + low["+5V2"] / low["GND"]) <= 6.0:
                bad.append(f"{p['ref']}: a broken 5 V converter would reach the board behind it")
        for p in by["TPS25947"]:                                              # 1.13 V are the most at which this switch lets go
            en = p["nets"]["1"]
            if p["nets"]["6"] == "5V_LINUX":
                farads = sum(float(m[1]) * {"n": 1e-9, "u": 1e-6}[m[2]] for c in by["C"] if en in c["nets"].values() and (m := re.match(r"(\d+)([nu])", c["value"])))
                pin, series = next(((n, r) for n, r in r_to(en).items() if n != "GND"), (en, 0))
                if .85 * farads * (r_to(en).get("GND") or series + r_to(pin).get("GND", 0)) * math.log(3.2 / 1.13) < 5e-3:
                    bad.append("a restart of the microcontroller would cut the Linux computer's power without a shutdown")
                if farads and not 330 <= series <= 5000:                      # 3.3 V over it: below 10 mA, and the switch still sees nearly all of it
                    bad.append("the microcontroller's pin would charge the capacitor at the Linux computer's switch without a resistor")
        if any(p["nets"]["7"] != "ROM_LOCK" for p in by["24LC512"]):
            bad.append("a PD controller's settings could be overwritten")
        places = [int(v) for v in re.search(r"places\[\] = \{([\d, ]+)\}", (HERE.parents[1] / "firmware/dock/main.c").read_text())[1].split(",")]
        if places != [5000, *(1000 * v for v in STEPS if v < 28)]:                    # MCC_9V to MCC_20V tell the place of the Mac's contract among the offers, not its voltage
            bad.append("the firmware offers the Mac its voltages in another order than the clamp's steps")
    arr = int(re.search(r"TIM3->ARR = (\d+)", (HERE.parents[1] / "firmware/dock/main.c").read_text())[1]) if HERE.name == "dock" else 99
    if not 150e3 <= 16e6 / (arr + 1) <= 500e3:
        bad.append(f"the firmware drives DTRK at {16e3 / (arr + 1):.0f} kHz, the LM5177 takes 150 to 500 kHz")
    return bad


def clamp_volts(by, high):
    """Voltage at which the charging port's gate holds the port while the nets in "high" are high, worked out from the MOSFETs and resistors at FB."""
    fb = next(p["nets"]["14"] for p in by["LTC4364IDE"] if p["nets"]["1"] == "VMACC")
    ohm = lambda s: float(re.sub(r"[kRM]", ".", s)) * (1e3 if "k" in s else 1e6 if "M" in s else 1)
    fets = [(p["nets"]["2"], p["nets"]["6"], p["nets"]["1"]) for p in by["2N7002KDW"]] + [(p["nets"]["5"], p["nets"]["3"], p["nets"]["4"]) for p in by["2N7002KDW"]]
    level = {"+3V3": True, "GND": False, **{net: net in high for net, _ in STEPS.values()}}
    for p in by["R"]:                                                          # a gate follows the output behind its series resistor
        a, b = p["nets"]["1"], p["nets"]["2"]
        if p["value"] == "300k" and a in level:
            level[b] = level[a]
    pulled = {b: True for p in by["R"] for a, b in [(p["nets"]["1"], p["nets"]["2"])] if a == "+3V3"}
    ground = {"GND"}
    for _ in range(4):
        for g, d, src in fets:
            on = level.get(g, pulled.get(g, False))
            if on and src in ground:
                ground.add(d)
                if d in pulled:
                    level[d] = False
        for g, d, src in fets:                                                 # a MOSFET whose gate has been pulled down lets go again
            if level.get(g) is False and d in ground and not any(level.get(g2, pulled.get(g2, False)) and d2 == d and s2 in ground for g2, d2, s2 in fets):
                ground.discard(d)
    low = sum(1 / ohm(p["value"]) for p in by["R"] for a, b in [(p["nets"]["1"], p["nets"]["2"])] if fb in (a, b) and (b if a == fb else a) in ground)
    top = next(ohm(p["value"]) for p in by["R"] if set(p["nets"].values()) == {fb, "VMACC"})
    return 1.25 * (1 + top * low)


def mac_guard(by, r_to):
    """What stands between the Mac and a wrong voltage: the clamp for each contract, and two barriers in each way from VSYS to a port."""
    if not by["LTC4364IDE"]:
        return []
    bad = []
    for volts, high in ((5, ()), (9, ("MCC_9V",)), (15, ("MCC_15V",)), (20, ("MCC_20V",)), (28, ("MCC_EPR_EN",)), (20, ("MCC_EPR_EN", "MCC_20V")), (15, ("MCC_EPR_EN", "MCC_15V"))):
        v = clamp_volts(by, high)
        if v * .96 < volts * 1.04:                                             # 1.25 V reference 2.4 %, resistors 1 %; the converter is 1.5 % off and moves by 2.5 % (converters.py), 7.7 % at 5 V
            bad.append(f"the clamp of the charging port, {v:.1f} V, would cut into a contract of {volts} V")
        if v > (31.5 if "MCC_EPR_EN" in high else volts * 1.2):
            bad.append(f"the charging port could rise to {v:.1f} V while the Mac asked for {volts} V")
    controllers = {pin for p in by["LTC4364IDE"] for pin in (p["nets"]["3"], p["nets"]["5"])}
    for p in by["LTC4364IDE"]:
        n = p["nets"]
        if n["4"] not in ("GB_SRC", "GD_SRC"):
            continue
        first = n["1"]
        second = [q for q in by["PMOS"] if q["nets"]["D"] == first and q["nets"]["S"] == "VSYS"]
        if not second or second[0]["nets"]["G"] in controllers:
            bad.append(f"{p['ref']}: one broken MOSFET would put the charger's voltage on the Mac")
            continue
        g = second[0]["nets"]["G"]
        opens = next((q["nets"]["1"] for q in by["BC846B"] if q["nets"]["3"] in [k["nets"]["2"] for k in by["2N7002KDW"] if k["nets"]["6"] in r_to(g)]), None)
        low = r_to(opens) if opens else {}
        if not opens or "VSYS" not in r_to(g) or not (.48 * (1 + low["VSYS"] / low["GND"]) > 5.6 and .73 * (1 + low["VSYS"] / low["GND"]) < 10):
            bad.append(f"{p['ref']}: the second barrier does not open between 5.6 and 10 V")
        if not any(k["nets"]["3"] == "GATE_FLT_N" and k["nets"]["5"] in r_to(first) for k in by["2N7002KDW"]):
            bad.append(f"{p['ref']}: a broken second barrier would stay unnoticed")
    burnt = [p for p in by["LTC4364IDE"] if "VSYS" in p["nets"].values() and {"VMACC", "VMACD"} & {q for r in by["R"] if r["value"] == "100" and p["nets"]["6"] in r["nets"].values() for q in r["nets"].values()}]
    bad += [f"{p['ref']}: this chip has pins on both sides of the barriers: burnt through, it would put the charger's voltage on the Mac" for p in burnt]
    for tag, supply in (("GB", "GB_SRC"), ("GD", "GD_SRC"), ("GS", "GS_SRC")):
        if supply not in r_to(f"{tag}_SEE"):
            bad.append(f"{tag}: a burnt first MOSFET would stay unnoticed")
    for net, _ in STEPS.values():
        if not any(r["value"] == "1M" and net in r["nets"].values() for r in by["R"]):
            bad.append(f"{net}: the microcontroller cannot see this step, or could move it")
    ref = r_to("OV5_REF")
    if not ref or not 6.2 <= 2.495 * (1 + ref["+5V2"] / ref["GND"]) <= 6.8 or not {"CHG_ON", "C5_EN"} <= {q for k in by["2N7002KDW"] if "OV5" in k["nets"].values() for q in k["nets"].values()}:
        bad.append("a 5 V converter that has lost control would not take the charger off")
    return bad


def check():
    bad = check_list()
    # what the control logic counts on
    if VMAX["VSYS"] > POWER["vin_max"]:
        bad.append("VSYS above the converters' range")
    for a, b in (("+5V2", 1.0 * (1 + 41.2 / 10)), ("VMAC", 1.0 * (1 + 270 / 10))):
        if not 0.97 <= b / {"+5V2": 5.2, "VMAC": POWER["mac_voltages"][0]}[a] <= 1.03:
            bad.append(f"feedback divider gives {b:.2f} V on {a}")
    if not 0.95 <= 0.050 / 0.017 / POWER["port_limit_a"] <= 1.05:
        bad.append("the Mac ports' sense resistor does not give the planned current limit")
    bad += review()
    # a pulled charger must stop the Mac's supply and the big loads without waiting for software
    fast = {p["nets"]["4"] for p in all_parts() if p["kind"] == "74LVC1G11" and {"SHED_N", "POWER_OK"} <= set(p["nets"].values())}
    bad += [f"{n} does not go off with SHED_N and POWER_OK" for n in ("MAC_CONV_ON", "MACC_SRC_ON", "KRAKEN_ON", "HACKRF_ON") if n not in fast]
    return bad


# ------------------------------------------------------------------ drawing
G = 1.27
W_BODY, STUB = 15.24, 2.54


def q(s):
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def fx(size=1.27, justify=None, hide=False):
    return f"(effects (font (size {size} {size}))" + (f" (justify {justify})" if justify else "") + (" (hide yes)" if hide else "") + ")"


def f3(x):
    return f"{round(x, 3):g}"


def geometry(kind):
    """Pins of a symbol: number -> (x, y, angle), y up; plus half width and top, bottom."""
    if kind in TWO:
        return {"1": (-5.08, 0, 0), "2": (5.08, 0, 180)}, 2.54, 1.27, -1.27
    if kind in ("NMOS", "PMOS"):
        return {"S": (-5.08, 0, 0), "D": (5.08, 0, 180), "G": (-5.08, -3.81, 0)}, 2.54, 1.27, -3.81
    s = SYM[kind]
    w = 20.32 if max([len(n) for _, n, _ in s["left"] + s["right"]]) > 9 else W_BODY
    pins = {}
    for side, x, ang in (("left", -w - STUB, 0), ("right", w + STUB, 180)):
        for k, (num, _, _) in enumerate(s[side]):
            pins[num] = (x, -2.54 * k, ang)
    return pins, w, 2.54, -2.54 * max(len(s["left"]), len(s["right"]))


def lib_symbol(kind, prefix=""):
    pins, w, top, bot = geometry(kind)
    pre = {"NMOS": "Q", "PMOS": "Q", "NTC": "TH", "LED": "D", "RS": "R"}.get(kind, kind if kind in TWO else "U")
    o = [f'(symbol {q(prefix + kind)} (pin_names (offset 1.016){" (hide yes)" if kind in TWO or kind in ("NMOS", "PMOS") else ""})' + (" (pin_numbers (hide yes))" if kind in TWO or kind in ("NMOS", "PMOS") else "")
         + " (exclude_from_sim no) (in_bom yes) (on_board yes)"]
    foot = TWO.get(kind, "") if kind in TWO else SYM.get(kind, {}).get("footprint", "")
    src = SYM.get(kind, {}).get("source", "")
    for n, v in (("Reference", pre), ("Value", kind), ("Footprint", foot), ("Datasheet", ""), ("Description", src)):
        o.append(f"(property {q(n)} {q(v)} (at 0 {f3(top + 2.54)} 0) {fx(hide=n not in ('Reference', 'Value'))})")
    st = "(stroke (width 0.254) (type default))"
    g = []
    line = lambda *pt: "(polyline (pts " + " ".join(f"(xy {f3(x)} {f3(y)})" for x, y in pt) + f") {st} (fill (type none)))"
    if kind in ("R", "RS", "NTC"):
        g.append(f"(rectangle (start -2.54 1.016) (end 2.54 -1.016) {st} (fill (type none)))")
        if kind == "NTC":
            g.append(line((-2.54, -1.9), (-1.2, -1.9), (2.0, 1.9)))
    elif kind == "C":
        g += [line((-0.4, 1.6), (-0.4, -1.6)), line((0.4, 1.6), (0.4, -1.6)), line((-2.54, 0), (-0.4, 0)), line((0.4, 0), (2.54, 0))]
    elif kind == "L":
        g += [f"(arc (start {f3(x)} 0) (mid {f3(x + 0.635)} 0.635) (end {f3(x + 1.27)} 0) {st} (fill (type none)))" for x in (-2.54, -1.27, 0, 1.27)]
    elif kind in ("LED", "D"):
        g += [line((-1.27, 1.27), (-1.27, -1.27)), line((1.27, 1.27), (1.27, -1.27), (-1.27, 0), (1.27, 1.27)), line((-2.54, 0), (-1.27, 0)), line((1.27, 0), (2.54, 0))] + ([line((0, 1.6), (-0.9, 2.5))] if kind == "LED" else [])
    elif kind in ("NMOS", "PMOS"):
        g += [line((-2.54, 0), (-1.5, 0), (-1.5, -1.6)), line((2.54, 0), (1.5, 0), (1.5, -1.6)), line((-2.1, -1.6), (-0.9, -1.6)), line((-0.6, -1.6), (0.6, -1.6)), line((0.9, -1.6), (2.1, -1.6)),
              line((-2.1, -2.3), (2.1, -2.3)), line((-2.54, -3.81), (0, -3.81), (0, -2.3)), line((-1.0, 0), (1.0, 0)), line((-0.6, 0.6), (-0.6, -0.6)), line(*[(x if kind == "NMOS" else -x, y) for x, y in ((0.5, 0.6), (0.5, -0.6), (-0.6, 0), (0.5, 0.6))])]
    else:
        fill = "background" if not SYM[kind]["block"] else "none"
        g.append(f"(rectangle (start {f3(-w)} {f3(top)}) (end {f3(w)} {f3(bot)}) (stroke (width 0.254) (type {'dash' if SYM[kind]['block'] else 'default'})) (fill (type {fill})))")
    o.append(f"(symbol {q(kind + '_0_1')} " + " ".join(g) + ")")
    names = {n: (nm, t) for n, nm, t in (SYM[kind]["left"] + SYM[kind]["right"])} if kind in SYM else {n: (n, P) for n in pins}
    pl = 2.54
    o.append(f"(symbol {q(kind + '_1_1')} " + " ".join(
        f"(pin {names[n][1]} line (at {f3(x)} {f3(y)} {a}) (length {pl}) (name {q(names[n][0])} {fx(1.0)}) (number {q(n)} {fx(1.0)}))" for n, (x, y, a) in pins.items()) + ")")
    return "\n".join(o) + ")"


POWER_LIB = ('(symbol {n} (power) (pin_names (offset 0) (hide yes)) (pin_numbers (hide yes)) (exclude_from_sim no) (in_bom no) (on_board no) (property "Reference" "#FLG" (at 0 1.9 0) (effects (font (size 1.27 1.27)) (hide yes))) '
             '(property "Value" "PWR_FLAG" (at 0 3.8 0) (effects (font (size 1.27 1.27)))) (property "Footprint" "" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes))) (property "Datasheet" "" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes))) '
             '(property "Description" "" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes))) '
             '(symbol "FLAG_0_1" (polyline (pts (xy 0 0) (xy 0 1.27) (xy -1 1.9) (xy 0 2.54) (xy 1 1.9) (xy 0 1.27)) (stroke (width 0) (type default)) (fill (type none)))) '
             '(symbol "FLAG_1_1" (pin power_out line (at 0 0 90) (length 0) (name "pwr" (effects (font (size 1.27 1.27)))) (number "1" (effects (font (size 1.27 1.27)))))))')


def draw(file, title, groups, shared, flags, paper="A3"):
    sheet, body, used = uid(file, "sheet"), [], set()
    path = f"/{uid('root')}/{sheet}"
    pw, ph = {"A3": (420.0, 297.0), "A2": (594.0, 420.0)}[paper]
    text = lambda s, x, y, size=1.8, bold=False, up="bottom": body.append(
        f"(text {q(s)} (exclude_from_sim no) (at {f3(x)} {f3(y)} 0) (effects (font (size {size} {size}){' (bold yes)' if bold else ''}) (justify left {up})) (uuid {q(uid(file, s, x, y))}))")

    def label(net, x, y, right):
        kind = "global_label" if net in shared else "label"
        shape = " (shape passive)" if kind == "global_label" else ""
        body.append(f"({kind} {q(net)}{shape} (at {f3(x)} {f3(y)} {0 if right else 180}) {fx(1.27, 'left' if right else 'right')} (uuid {q(uid(file, net, x, y))}))")

    def place(p, x, y):
        kind = p["kind"]
        used.add(kind)
        pins, w, top, bot = geometry(kind)
        small = kind in TWO or kind in ("NMOS", "PMOS")
        foot = footprint(p)
        note = p["note"] if p["note"] != "80 V" else ""
        if small and note and len(p["value"] + note) > 28:            # too long to stand beside the value: under the part
            text("\n".join(textwrap.wrap(note, 62)), x - 2.54, y + (4.6 if "MOS" in kind else 2.2), 1.0, up="top")
            note = ""
        props = [("Reference", p["ref"], -2.54 if small else -w, -top - (1.7 if small else 3.2), False), ("Value", p["value"] + (f" ({note})" if note else ""), 3.6 if small else -w, -top - (1.7 if small else 0.8), False),
                 ("Footprint", foot, 0, 0, True), ("Datasheet", "", 0, 0, True), ("Description", SYM.get(kind, {}).get("source", ""), 0, 0, True)]
        s = [f"(symbol (lib_id {q(f'{PROJECT}:{kind}')}) (at {f3(x)} {f3(y)} 0) (unit 1) (exclude_from_sim no) (in_bom yes) (on_board yes) (dnp no) (uuid {q(uid(p['ref']))})"]
        for n, v, dx, dy, hide in props:
            s.append(f"(property {q(n)} {q(v)} (at {f3(x + dx)} {f3(y + dy)} 0) {fx(1.27, 'left' if n in ('Reference', 'Value') else None, hide)})")
        s += [f"(pin {q(n)} (uuid {q(uid(p['ref'], n))}))" for n in pins]
        s.append(f"(instances (project {q(PROJECT)} (path {q(path)} (reference {q(p['ref'])}) (unit 1)))))")
        body.append(" ".join(s))
        types = {n: t for n, _, t in SYM[kind]["left"] + SYM[kind]["right"]} if kind in SYM else {}
        for n, (px, py, a) in pins.items():
            ax, ay, right = x + px, y - py, a == 180
            if n in p["nets"]:
                ex = ax + (STUB if right else -STUB)
                body.append(f"(wire (pts (xy {f3(ax)} {f3(ay)}) (xy {f3(ex)} {f3(ay)})) (stroke (width 0) (type default)) (uuid {q(uid(file, p['ref'], n, 'w'))}))")
                label(p["nets"][n], ex, ay, right)
            elif types.get(n) != NC:
                body.append(f"(no_connect (at {f3(ax)} {f3(ay)}) (uuid {q(uid(file, p['ref'], n, 'nc'))}))")

    snap = lambda v: round(v / 2.54) * 2.54
    text(title, 15.24, 17.78, 4, True)
    x0, y0, lane_h = 15.24, 27.94, 0.0
    for name, parts_ in groups:
        ics, small = [p for p in parts_ if p["kind"] in SYM], [p for p in parts_ if p["kind"] not in SYM]
        rows = 12 if len(small) > 12 else max(4, len(small) if not ics else 0) if len(small) <= 4 else 8
        cols = [small[i:i + rows] for i in range(0, len(small), rows)]
        widths = [2 * geometry(p["kind"])[1] + 63.5 for p in ics]
        hs = [geometry(p["kind"])[2] - geometry(p["kind"])[3] + 10.16 for p in ics]
        step = 10.16
        # stack short ICs under each other
        stacks, cur = [], []
        for p, w_, h_ in zip(ics, widths, hs):
            if cur and sum(c[2] for c in cur) + h_ <= max(max(hs), 95):
                cur.append((p, w_, h_))
            else:
                cur = [(p, w_, h_)]
                stacks.append(cur)
        height = max([sum(c[2] for c in s_) for s_ in stacks] + [step * len(c) for c in cols] + [10]) + 12.7
        width = sum(max(c[1] for c in s_) for s_ in stacks) + 66.04 * len(cols)
        name = "\n".join(textwrap.wrap(name, max(int(width / 1.7), len(name) // 2 + 8)))           # at most two lines
        broad = max([len(line) for line in name.split("\n")]) * 1.7 if name else 0
        width = max(width, broad)
        if x0 > 20 and x0 + min(width, pw - 40) > pw - 12:
            x0, y0, lane_h = 15.24, y0 + lane_h, 0.0
        if name:
            text(name, snap(x0), snap(y0), 2)
        x = x0
        for s_ in stacks:
            w_ = max(c[1] for c in s_)
            if x + w_ > pw - 10:
                x, y0, height = 15.24, y0 + height, height
            y = y0 + 10.16
            for p, _, h_ in s_:
                place(p, snap(x + w_ / 2), snap(y))
                y += h_
            x += w_
        for c in cols:
            if x + 66.04 > pw - 5:
                x, y0 = 15.24, y0 + height
            for k, p in enumerate(c):
                place(p, snap(x + 30.48), snap(y0 + 10.16 + step * k))
            x += 66.04
        x0, lane_h = max(x, x0 + broad) + 5.08, max(lane_h, height)
    if y0 + lane_h > ph - 34:
        if paper == "A3":
            return draw(file, title, groups, shared, flags, "A2")
        print(f"note: {file} runs to y = {y0 + lane_h:.0f} mm on a {ph:.0f} mm sheet")
    for k, net in enumerate(flags):                  # PWR_FLAG on the rails
        x, y = snap(20.32 + 45.72 * (k % 6)), snap(ph - 33 + 12.7 * (k // 6))
        used.add("PWR_FLAG")
        r = f"#FLG{k + 1:02d}"
        body.append(f'(symbol (lib_id {q(PROJECT + ":FLAG")}) (at {f3(x)} {f3(y)} 0) (unit 1) (exclude_from_sim no) (in_bom no) (on_board no) (dnp no) (uuid {q(uid(r))}) (property "Reference" {q(r)} (at {f3(x)} {f3(y)} 0) {fx(hide=True)}) '
                    f'(property "Value" "PWR_FLAG" (at {f3(x)} {f3(y - 3.8)} 0) {fx()}) (pin "1" (uuid {q(uid(r, 1))})) (instances (project {q(PROJECT)} (path {q(path)} (reference {q(r)}) (unit 1)))))')
        body.append(f"(wire (pts (xy {f3(x)} {f3(y)}) (xy {f3(x + STUB)} {f3(y)})) (stroke (width 0) (type default)) (uuid {q(uid(r, 'w'))}))")
        label(net, x + STUB, y, True)
    libs = "\n".join(POWER_LIB.format(n=q(PROJECT + ':FLAG')) if k == "PWR_FLAG" else lib_symbol(k, PROJECT + ":") for k in sorted(used))
    (HERE / file).write_text(f'(kicad_sch (version 20250114) (generator "build_schematic.py") (generator_version "9.0") (uuid {q(uid(file))}) (paper {q(paper)}) '
                             f'(title_block (title {q(title)}) (rev "draft 2") (company {q("Survival MacBook Pro: " + BOARD[0].lower() + BOARD[1:])}) (comment 1 "Read against the data sheets by Claude, not by an engineer. Not built."))\n'
                             f"(lib_symbols {libs})\n" + "\n".join(body) + "\n)\n")


def root(shared):
    """Top sheet: the eight sheets as boxes, and how power flows."""
    body = []
    t = lambda s, x, y, size=2.0: body.append(f"(text {q(s)} (exclude_from_sim no) (at {x} {y} 0) (effects (font (size {size} {size})) (justify left top)) (uuid {q(uid('root', s))}))")
    t(f"{BOARD}: overview", 15.24, 12.7, 4)
    t(OVERVIEW, 15.24, 22.86, 2.2)
    for k, (file, title, _) in enumerate(SHEETS):
        x, y = 15.24 + 96.52 * (k % 4), 58.42 + 50.8 * (k // 4)
        body.append(f'(sheet (at {f3(x)} {f3(y)}) (size 86.36 30.48) (exclude_from_sim no) (in_bom yes) (on_board yes) (dnp no) (stroke (width 0.2) (type solid)) (fill (color 0 0 0 0)) (uuid {q(uid(file, "sheet"))}) '
                    f'(property "Sheetname" {q(title)} (at {f3(x)} {f3(y - 0.8)} 0) {fx(1.27, "left bottom")}) (property "Sheetfile" {q(file)} (at {f3(x)} {f3(y + 31.2)} 0) {fx(1.27, "left top")}) '
                    f'(instances (project {q(PROJECT)} (path {q("/" + uid("root"))} (page "{k + 2}")))))')
    (HERE / f"{PROJECT}.kicad_sch").write_text(f'(kicad_sch (version 20250114) (generator "build_schematic.py") (generator_version "9.0") (uuid {q(uid("root"))}) (paper "A3") '
                                         f'(title_block (title {q(BOARD)}) (rev "draft 2") (company "Survival MacBook Pro") (comment 1 "Read against the data sheets by Claude, not by an engineer. Not built."))\n(lib_symbols)\n'
                                         + "\n".join(body) + '\n(sheet_instances (path "/" (page "1")))\n)\n')


# Net classes of the board: name: (track, clearance, via, drill, nets). 0.12 mm tracks and gaps with 0.4/0.2 mm vias are ordinary work for eight layers (makers take 0.09).
CLASSES = {
    "Default": (0.12, 0.12, 0.4, 0.2, []),
    "Charger": (0.25, 0.2, 0.5, 0.25, ["VCHG", "VSYS"]),           # up to 48 V: farther from everything than the rules for a board ask
    "Rail": (0.25, 0.14, 0.5, 0.25, ["VMAC", "CM_OUT", "VMACC", "VMACD", "+5V2", "5V_KRAKEN", "5V_HACKRF", "5V_LINUX", "5V_HUB", "V3_SW"]),
    "Gate": (0.15, 0.14, 0.4, 0.2, ["GC_*", "GS_*", "GB_*", "GD_*"]),        # little current, but 48 V
    "Supply": (0.2, 0.12, 0.4, 0.2, ["+3V3", "*_LDO", "*_1V5"]),
    "Switch": (0.3, 0.14, 0.5, 0.25, ["C5_SW?", "CM_SW?", "C5_L", "CM_L", "C5_HO?", "CM_HO?", "C5_LO?", "CM_LO?", "C5_???G", "CM_???G", "C5_HB?", "CM_HB?", "C5_BT?", "CM_BT?", "C5_VCC", "CM_VCC", "*_SN"]),
    "USB": (0.15, 0.12, 0.4, 0.2, ["USB_*_P", "USB_*_N", "USB_*_FP", "USB_*_FN"]),
}


def board_rules():
    """Design rules and net classes for the project file."""
    cls = [dict(name=n, track_width=t, clearance=c, via_diameter=v, via_drill=d, microvia_diameter=0.3, microvia_drill=0.1, diff_pair_width=0.15, diff_pair_gap=0.15, diff_pair_via_gap=0.25,
                bus_width=12, wire_width=6, line_style=0, pcb_color="rgba(0, 0, 0, 0.000)", schematic_color="rgba(0, 0, 0, 0.000)", priority=2147483647 if n == "Default" else k)
           for k, (n, (t, c, v, d, _)) in enumerate(CLASSES.items())]
    rules = dict(min_clearance=0.1, min_track_width=0.12, min_via_diameter=0.4, min_via_annular_width=0.1, min_through_hole_diameter=0.2, min_hole_to_hole=0.25, min_hole_clearance=0.2,
                 min_copper_edge_clearance=0.2, min_connection=0.1, min_resolved_spokes=1, min_silk_clearance=0.0, solder_mask_to_copper_clearance=0.0)
    return {"net_settings": {"classes": cls, "meta": {"version": 4}, "net_colors": None, "netclass_assignments": None, "netclass_patterns": [dict(netclass=n, pattern=q_) for n, v in CLASSES.items() for q_ in v[4]]},
            "board": {"design_settings": {"rules": rules, "defaults": {}, "rule_severities": {"lib_footprint_mismatch": "ignore"}, "meta": {"version": 2}}}}


def main(bad=None):
    bad = check() if bad is None else bad
    for b in bad:
        print("FAIL", b)
    on = defaultdict(set)
    for file, _, groups in SHEETS:
        for _, ps in groups:
            for p in ps:
                for n in p["nets"].values():
                    on[n].add(file)
    shared = {n for n, f in on.items() if len(f) > 1} | {"GND"}
    first = {n: min(on[n]) for n in FLAGS}
    for file, title, groups in SHEETS:
        flags = [n for n in FLAGS if first[n] == file]
        draw(file, title, groups, shared, flags)
    root(shared)
    kinds = sorted({p["kind"] for p in all_parts()})
    (HERE / f"{PROJECT}.kicad_sym").write_text('(kicad_symbol_lib (version 20241209) (generator "build_schematic.py") (generator_version "9.0")\n' + POWER_LIB.format(n='"FLAG"') + "\n"
                                         + "\n".join(lib_symbol(k) for k in kinds) + "\n)\n")
    (HERE / "sym-lib-table").write_text('(sym_lib_table (version 7)\n  (lib (name "%s")(type "KiCad")(uri "${KIPRJMOD}/%s.kicad_sym")(options "")(descr "%s symbols, generated"))\n)\n' % (PROJECT, PROJECT, BOARD))
    pro = {"meta": {"filename": f"{PROJECT}.kicad_pro", "version": 3}, "schematic": {"legacy_lib_dir": "", "legacy_lib_list": []}}
    pro |= board_rules()
    lib, at, what = ("dock", "dock", "Dock board") if PROJECT == "dock" else ("boards", "../boards", "Small boards'")
    (HERE / "fp-lib-table").write_text('(fp_lib_table (version 7)\n  (lib (name "%s")(type "KiCad")(uri "${KIPRJMOD}/%s.pretty")(options "")(descr "%s footprints KiCad does not have"))\n)\n' % (lib, at, what))
    if RIM:
        (HERE / f"{PROJECT}.kicad_dru").write_text('(version 1)\n(rule "metal touches the board here: nothing but ground"\n  (condition "(A.intersectsArea(\'rim*\') || A.intersectsArea(\'screw*\')) && A.NetName != \'GND\'")\n  (constraint disallow track via))\n')
    (HERE / f"{PROJECT}.kicad_pro").write_text(json.dumps(pro, indent=2) + "\n")
    with open(HERE / "bom.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Refs", "Qty", "Value", "Kind", "Pins taken from"])
        rows = defaultdict(list)
        for p in all_parts():
            rows[(p["kind"], p["value"])].append(p["ref"])
        for (kind, value), refs in sorted(rows.items()):
            w.writerow([" ".join(refs), len(refs), value, kind, SYM.get(kind, {}).get("source", "")])
    print(f"{len(all_parts())} parts, {len(on)} nets on {len(SHEETS)} sheets; {len(bad)} problem(s)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
