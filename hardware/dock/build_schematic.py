"""Circuit diagram of the dock board, written as a KiCad 9 project.

    python hardware/dock/build_schematic.py        writes dock.kicad_sch, its sheets, dock.kicad_sym, dock.kicad_pro and bom.csv

First draft. Every connection is listed here once, as part -> {pin: net}; the program draws the sheets from that list and
checks it: flex contacts against scripts/wiring.py, no net with a single end, no part on a net above its voltage rating.
Then run the electrical rules check:  kicad-cli sch erc hardware/dock/dock.kicad_sch
"""
import csv
import re
import sys
import uuid
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "scripts"))
from sled_config import FFC_ROUTES, POWER, ffc_ways  # noqa: E402
from wiring import pinout  # noqa: E402

NS = uuid.UUID("5d0c5a52-7b7e-4c0e-9a55-5e1ed0c40001")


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
     ("6", "GPIO1", B), ("7", "GPIO2", B), ("18", "GPIO3", B), ("31", "GPIO6", B), ("30", "GPIO7", B), ("13", "GPIO11", O), ("11", "GND", PI), ("12", "GND", PI),
     ("14", "GND", PI), ("33", "PAD", PI)], "Package_DFN_QFN:VQFN-32-1EP_4x4mm_P0.4mm_EP2.8x2.8mm", "TI SLVSH67, table 4-1")
sym("TPD4S480", [("20", "VBUS", PI), ("17", "EPR_BLK_G", O), ("19", "VBUS_LV", P), ("4", "C_CC1", B), ("5", "C_CC2", B), ("7", "RPD_G1", B), ("6", "RPD_G2", B),
                 ("1", "C_SBU1", B), ("2", "C_SBU2", B), ("3", "VBIAS", P)],
    [("12", "CC1", B), ("11", "CC2", B), ("15", "SBU1", B), ("14", "SBU2", B), ("10", "VPWR", PI), ("16", "EPR_EN", I), ("9", "FLT", OC), ("8", "GND", PI),
     ("13", "GND", PI), ("18", "GND", PI), ("21", "PAD", PI)], "Package_DFN_QFN:WQFN-20-1EP_3x3mm_P0.4mm_EP1.7x1.7mm", "TI SLVSH00, pin table")
sym("TPS65987DDJ", [("13", "VBUS1", B), ("14", "VBUS1", B), ("3", "VBUS2", B), ("4", "VBUS2", B), ("11", "PP_HV1", B), ("12", "PP_HV1", B), ("1", "PP_HV2", B), ("2", "PP_HV2", B),
                    ("8", "DRAIN1", P), ("15", "DRAIN1", P), ("19", "DRAIN1", P), ("58", "DRAIN1", P), ("7", "DRAIN2", P), ("52", "DRAIN2", P), ("56", "DRAIN2", P), ("57", "DRAIN2", P),
                    ("5", "VIN_3V3", PI), ("9", "LDO_3V3", PO), ("35", "LDO_1V8", PO), ("25", "PP1_CABLE", PI), ("24", "C1_CC1", B), ("26", "C1_CC2", B),
                    ("50", "C1_USB_P", B), ("53", "C1_USB_N", B), ("6", "ADCIN1", I), ("10", "ADCIN2", I), ("44", "HRESET", I)],
    [("27", "I2C1_SCL", B), ("28", "I2C1_SDA", B), ("29", "I2C1_IRQ", OC), ("32", "I2C2_SCL", B), ("33", "I2C2_SDA", B), ("34", "I2C2_IRQ", OC),
     ("21", "I2C3_SCL", B), ("22", "I2C3_SDA", B), ("23", "I2C3_IRQ", B), ("36", "SPI_POCI", B), ("37", "SPI_PICO", B), ("38", "SPI_CLK", B), ("39", "SPI_CS", B),
     ("16", "GPIO0", B), ("17", "GPIO1", B), ("18", "GPIO2", B), ("30", "GPIO3", B), ("31", "GPIO4", B), ("40", "GPIO12", B), ("41", "GPIO13", B), ("42", "GPIO14", B),
     ("43", "GPIO15", B), ("48", "GPIO16", B), ("49", "GPIO17", B), ("54", "GPIO20", B), ("55", "GPIO21", B), ("20", "GND", PI), ("45", "GND", PI), ("46", "GND", PI),
     ("47", "GND", PI), ("51", "GND", PI), ("59", "PAD", PI)], "", "TI TPS65987DDJ data sheet, table 5-1 (its figure 5-1 disagrees on pins 45 to 47)")
sym("LTC4364CDE", [("6", "VCC", PI), ("8", "UV", I), ("9", "OV", I), ("7", "~{SHDN}", I), ("13", "TMR", P), ("14", "FB", I), ("10", "GND", PI), ("15", "PAD", PI)],
    [("5", "HGATE", O), ("4", "SOURCE", I), ("3", "DGATE", O), ("2", "SENSE", I), ("1", "OUT", I), ("11", "~{FLT}", OC), ("12", "ENOUT", OC)],
    "Package_DFN_QFN:DFN-14-1EP_3x4mm_P0.5mm_EP1.7x3.3mm", "KiCad library / Analog Devices LTC4364")
sym("LM5177", [("3", "VIN", PI), ("1", "BIAS", PI), ("4", "EN/UVLO", I), ("12", "MODE", I), ("11", "SYNC", I), ("10", "DTRK", I), ("13", "CFG", P), ("14", "SLOPE", P), ("15", "RT", P),
               ("16", "SS/ATRK", P), ("18", "COMP", P), ("19", "FB", I), ("6", "IMONOUT", P), ("7", "nFLT", OC), ("8", "HO1_LL", O), ("9", "HO2_LL", O), ("17", "AGND", PI), ("39", "PAD", PI)],
    [("31", "VCC", PO), ("35", "HB1", P), ("34", "HO1", O), ("36", "SW1", P), ("32", "LO1", O), ("37", "CSA", I), ("38", "CSB", I), ("26", "HB2", P), ("27", "HO2", O), ("25", "SW2", P),
     ("29", "LO2", O), ("20", "VOUT", I), ("23", "ISNSP", I), ("22", "ISNSN", I), ("30", "PGND", PI), ("2", "NC", NC), ("5", "NC", NC), ("21", "NC", NC), ("24", "NC", NC),
     ("28", "NC", NC), ("33", "NC", NC)], "Package_SO:HTSSOP-38-1EP_4.4x9.7mm_P0.5mm_EP2.74x4.75mm_ThermalVias", "TI SNVSBU4, table 4-1")
sym("TPS25947", [("5", "IN", PI), ("1", "EN/UVLO", I), ("2", "OVLO", I), ("10", "ITIMER", P), ("9", "ILM", P)],
    [("6", "OUT", PO), ("3", "PG", OC), ("4", "PGTH", I), ("7", "DVDT", P), ("8", "GND", PI)], "", "TI SLVSFC9, pin table")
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
sym("74LVC1G00", [("1", "A", I), ("2", "B", I)], [("4", "NOT (A AND B)", O), ("5", "VCC", PI), ("3", "GND", PI)], "Package_TO_SOT_SMD:SOT-353_SC-70-5", "KiCad library")
sym("LMV331", [("1", "IN+", I), ("3", "IN-", I)], [("4", "OUT", OC), ("5", "VCC", PI), ("2", "GND", PI)], "Package_TO_SOT_SMD:SOT-23-5", "TI LMV331")
sym("24LC512", [("1", "A0", I), ("2", "A1", I), ("3", "A2", I), ("7", "WP", I)], [("5", "SDA", B), ("6", "SCL", I), ("8", "VCC", PI), ("4", "GND", PI)], "Package_SO:TSSOP-8_4.4x3mm_P0.65mm", "KiCad library")
sym("SPI_FLASH", [("1", "~{CS}", I), ("6", "CLK", I), ("5", "DI", I), ("2", "DO", O)], [("8", "VCC", PI), ("3", "~{WP}", I), ("7", "~{HOLD}", I), ("4", "GND", PI)],
    "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", "standard 8-pin SPI flash")
sym("FT230XS", [("12", "VCC", PI), ("3", "VCCIO", PI), ("10", "3V3OUT", PO), ("11", "~{RESET}", I), ("8", "USBDP", B), ("9", "USBDM", B), ("5", "GND", PI), ("13", "GND", PI)],
    [("1", "TXD", O), ("4", "RXD", I), ("2", "~{RTS}", O), ("6", "~{CTS}", I), ("15", "CBUS0", B), ("14", "CBUS1", B), ("7", "CBUS2", B), ("16", "CBUS3", B)],
    "Package_SO:SSOP-16_3.9x4.9mm_P0.635mm", "KiCad library / FTDI FT230X")
sym("SW_SLIDE", [("1", "A", P)], [("2", "COMMON", P), ("3", "B", P)], "", "C&K OS102011MA1 class")
sym("SWD", [("1", "VCC", P), ("2", "SWDIO", P), ("3", "SWCLK", P)], [("4", "NRST", P), ("5", "GND", P)], "Connector_PinHeader_1.27mm:PinHeader_1x05_P1.27mm_Vertical", "")
for n_ in sorted({ffc_ways(r[2], r[0]) for r in FFC_ROUTES if r[0].startswith("Dock")}):
    h = (n_ + 1) // 2
    sym(f"FH34SRJ-{n_}S", [(str(k + 1), f"{k + 1}", P) for k in range(h)], [(str(k + 1), f"{k + 1}", P) for k in range(h, n_)] + [("MP", "TABS", P)],
        "", "Hirose FH34SRJ")
# Functional blocks: what must connect, without pin numbers, because the maker's pinout is not public or the part is not chosen.
_n = iter(range(1, 999))
blk = lambda names: [(f"X{next(_n)}", q, t) for q, t in names]
PCIE = [("PCIE_TXP", O), ("PCIE_TXN", O), ("PCIE_RXP", I), ("PCIE_RXN", I), ("REFCLK_P", B), ("REFCLK_N", B), ("PERST_N", B), ("CLKREQ_N", B)]
sym("BLOCK_JHL7440", blk([(f"TB_{q}", B) for q in ("TX1+", "TX1-", "RX1+", "RX1-", "TX2+", "TX2-", "RX2+", "RX2-", "SBU1", "SBU2")] + [("PD_SCL", B), ("PD_SDA", B), ("PD_IRQ_N", I)]
                         + [("FLASH_CS", O), ("FLASH_CLK", O), ("FLASH_DI", O), ("FLASH_DO", I), ("POWER_EN", I)]),
    blk([(f"A_{q}", t) for q, t in PCIE] + [(f"B_{q}", t) for q, t in PCIE] + [("USB2_DP", B), ("USB2_DM", B), ("VCC3V3", PI), ("GND", PI)]), "", "functional block: Intel's pinout is not public", True)
_x = [(q.replace("TX", "tx").replace("RX", "TX").replace("tx", "RX"), t) for q, t in [("PCIE_TXP", I), ("PCIE_TXN", I), ("PCIE_RXP", O), ("PCIE_RXN", O)]] + [(q, B) for q in ("REFCLK_P", "REFCLK_N", "PERST_N", "CLKREQ_N")]
sym("BLOCK_XHCI", blk(_x), blk([("USB1_DP", B), ("USB1_DM", B), ("USB2_DP", B), ("USB2_DM", B), ("VCC3V3", PI), ("GND", PI)]), "", "functional block: controller not chosen", True)
# two-pin parts and MOSFET, drawn as such
TWO = {"R": "Resistor_SMD:R_0402_1005Metric", "C": "Capacitor_SMD:C_0402_1005Metric", "L": "", "LED": "LED_SMD:LED_0603_1608Metric", "NTC": "Resistor_SMD:R_0402_1005Metric",
       "RS": "Resistor_SMD:R_2512_6332Metric"}

# ------------------------------------------------------------------ the circuit
SHEETS = []           # (file, title, [(group title, [part, ...])])
_ref = defaultdict(int)


def part(kind, value, nets, ref=None, note=""):
    if ref is None:
        pre = {"RS": "R", "NTC": "TH", "LED": "D", "NMOS": "Q"}.get(kind, kind if kind in TWO else "U")
        _ref[pre] += 1
        ref = f"{pre}{_ref[pre]}"
    return dict(kind=kind, value=value, nets=nets, ref=ref, note=note)


def R_(v, a, b, note=""):
    return part("R", v, {"1": a, "2": b}, note=note)


def C_(v, a, b="GND", note=""):
    return part("C", v, {"1": a, "2": b}, note=note)


def Q_(d, g, s, note="60 V"):
    return part("NMOS", "NMOS 60V 8mohm", {"D": d, "G": g, "S": s}, note=note)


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


def gate(vin, vout, tag, shdn, uv, ov, sense, note):
    """Power gate: current limit, reverse block, over- and undervoltage lockout. Both comparators switch at 1.25 V."""
    parts_ = [ic("LTC4364CDE", {"VCC": f"{tag}_VCC", "UV": f"{tag}_UV", "OV": f"{tag}_OV", "~{SHDN}": shdn, "TMR": f"{tag}_TMR", "FB": "GND", "GND": "GND", "PAD": "GND", "HGATE": f"{tag}_HG",
                                "SOURCE": f"{tag}_SRC", "DGATE": f"{tag}_DG", "SENSE": f"{tag}_SNS", "OUT": vout, "~{FLT}": "GATE_FLT_N"}),
              Q_(vin, f"{tag}_HG", f"{tag}_SRC"), Q_(f"{tag}_SNS", f"{tag}_DG", f"{tag}_SRC"), part("RS", sense, {"1": f"{tag}_SNS", "2": vout}),
              R_("100", vin, f"{tag}_VCC"), C_("100n 100V", f"{tag}_VCC"), C_("100n 100V", f"{tag}_TMR"), R_(uv, vin, f"{tag}_UV"), R_("10k", f"{tag}_UV", "GND"),
              R_(ov, vin, f"{tag}_OV"), R_("10k", f"{tag}_OV", "GND")]
    return (note, parts_)


def pd26750(tag, vbus, c1, c2):
    """TPS26750 with its EPR companion. Nets of one port start with tag."""
    return [ic("TPD4S480", {"VBUS": vbus, "EPR_BLK_G": f"{tag}_BLK", "VBUS_LV": f"{tag}_VLV", "C_CC1": c1, "C_CC2": c2, "RPD_G1": c1, "RPD_G2": c2, "VBIAS": f"{tag}_VBIAS",
                            "CC1": f"{tag}_CC1", "CC2": f"{tag}_CC2", "VPWR": f"{tag}_LDO", "EPR_EN": f"{tag}_EPR_EN", "FLT": f"{tag}_OVP_N", "GND": "GND", "PAD": "GND"}),
            Q_(vbus, f"{tag}_BLK", f"{tag}_VLV"),
            ic("TPS26750", {"VBUS": f"{tag}_VLV", "PP5V": "+5V2", "VIN_3V3": "+3V3", "LDO_3V3": f"{tag}_LDO", "LDO_1V5": f"{tag}_1V5", "ADCIN1": f"{tag}_CFG1", "ADCIN2": f"{tag}_CFG2",
                            "CC1": f"{tag}_CC1", "CC2": f"{tag}_CC2", "VSYS": "GND", "I2Ct_SDA": "PD_SDA", "I2Ct_SCL": "PD_SCL", "I2Ct_IRQ": "PD_IRQ_N",
                            "I2Cc_SDA": f"{tag}_ROM_SDA", "I2Cc_SCL": f"{tag}_ROM_SCL", "I2Cc_IRQ": f"{tag}_LDO", "GPIO0": f"{tag}_EPR_EN", "GPIO1": f"{tag}_OVP_N",
                            "GPIO2": "GND", "GPIO3": "GND", "GPIO6": "GND", "GPIO7": "GND", "GPIO4/USB_P": "GND", "GPIO5/USB_N": "GND", "GND": "GND", "PAD": "GND"}),
            ic("24LC512", {"A0": "GND", "A1": "GND", "A2": "GND", "WP": "GND", "SDA": f"{tag}_ROM_SDA", "SCL": f"{tag}_ROM_SCL", "VCC": f"{tag}_LDO", "GND": "GND"}),
            C_("100n 100V", f"{tag}_VBIAS"), C_("100n 100V", f"{tag}_VLV"), C_("10u 10V", f"{tag}_LDO"), C_("10u 10V", f"{tag}_1V5"),
            C_("220p 50V", f"{tag}_CC1"), C_("220p 50V", f"{tag}_CC2"),
            R_("TBD", f"{tag}_LDO", f"{tag}_CFG1"), R_("TBD", f"{tag}_CFG1", "GND"), R_("TBD", f"{tag}_LDO", f"{tag}_CFG2"), R_("TBD", f"{tag}_CFG2", "GND"),
            R_("3k3", f"{tag}_LDO", f"{tag}_ROM_SDA"), R_("3k3", f"{tag}_LDO", f"{tag}_ROM_SCL"), R_("10k", f"{tag}_LDO", f"{tag}_OVP_N"), R_("100k", f"{tag}_EPR_EN", "GND")]


def converter(tag, vout, inductor, cout, fb_top, fb_bot, en, dtrk, imon, bias, comp):
    """LM5177 four-switch buck-boost from VSYS. Parts around it after TI's typical application."""
    t = tag
    v = f"{t}_VCC"
    isns = {"ISNSP": f"{t}_OUT", "ISNSN": vout, "IMONOUT": imon} if imon else {"ISNSP": "GND", "ISNSN": "GND", "IMONOUT": v}
    out = f"{t}_OUT" if imon else vout
    p = [ic("LM5177", {"VIN": "VSYS", "BIAS": bias, "EN/UVLO": en, "MODE": v, "SYNC": v, "DTRK": dtrk or v, "CFG": f"{t}_CFG", "SLOPE": f"{t}_SLP", "RT": f"{t}_RT", "SS/ATRK": f"{t}_SS",
                       "COMP": f"{t}_COMP", "FB": f"{t}_FB", "nFLT": f"{t}_PG", "AGND": "GND", "PAD": "GND", "PGND": "GND", "VCC": v, "HB1": f"{t}_HB1", "HO1": f"{t}_HO1", "SW1": f"{t}_SW1",
                       "LO1": f"{t}_LO1", "CSA": f"{t}_CSA", "CSB": f"{t}_CSB", "HB2": f"{t}_HB2", "HO2": f"{t}_HO2", "SW2": f"{t}_SW2", "LO2": f"{t}_LO2", "VOUT": out, **isns}),
         Q_("VSYS", f"{t}_HO1", f"{t}_SW1"), Q_(f"{t}_SW1", f"{t}_LO1", "GND"), Q_(out, f"{t}_HO2", f"{t}_SW2"), Q_(f"{t}_SW2", f"{t}_LO2", "GND"),
         part("RS", "3m 1W", {"1": f"{t}_SW1", "2": f"{t}_L"}), part("L", inductor, {"1": f"{t}_L", "2": f"{t}_SW2"}),
         R_("10", f"{t}_SW1", f"{t}_CSA"), R_("10", f"{t}_L", f"{t}_CSB"), C_("180p 100V", f"{t}_CSA", f"{t}_CSB"), C_("100n 50V", f"{t}_HB1", f"{t}_SW1"), C_("100n 50V", f"{t}_HB2", f"{t}_SW2"),
         C_("22u 10V", v), C_("4x 10u 100V", "VSYS", note="input"), C_(cout, out, note="output"), R_("78k7", f"{t}_RT", "GND", "400 kHz"), R_("69k8", f"{t}_SLP", "GND"), R_("13k3", f"{t}_CFG", "GND"),
         C_("18n 50V", f"{t}_SS"), R_(comp[0], f"{t}_COMP", f"{t}_CZ"), C_(comp[1], f"{t}_CZ"), C_(comp[2], f"{t}_COMP"), R_(fb_top, out, f"{t}_FB"), R_(fb_bot, f"{t}_FB", "GND"), R_("10k", "+3V3", f"{t}_PG")]
    if imon:
        p += [part("RS", "5m 1W", {"1": out, "2": vout}), R_("82k", imon, "GND")]
    return p


def esw(vout, en, ilim, note):
    """Load switch for one flex: 5 V in, current limit, soft start."""
    t = vout
    return (note, [ic("TPS25947", {"IN": "+5V2", "EN/UVLO": en, "OVLO": "GND", "ILM": f"{t}_ILM", "OUT": vout, "PGTH": vout, "DVDT": f"{t}_SS", "GND": "GND"}),
                   R_(ilim, f"{t}_ILM", "GND"), C_("3n3 50V", f"{t}_SS"), C_("10u 10V", vout)])


SS = ["TX1+", "TX1-", "RX1+", "RX1-", "TX2+", "TX2-", "RX2+", "RX2-"]
SHEETS.append(("1_charger.kicad_sch", "1  Charger input: USB-C PD 3.1, up to 48 V 5 A", [
    ("Charger port and PD controller (sink)", [ic("USB_C", {"VBUS": "VCHG", "CC1": "CHG_C1", "CC2": "CHG_C2", "GND": "GND", "SHIELD": "GND"}, "USB-C PD in", "J1"), *pd26750("CHG", "VCHG", "CHG_C1", "CHG_C2")]),
    gate("VCHG", "VSYS", "GC", "CHG_ON", "24k", "430k", "8m 1W", "Gate: charger to VSYS. On by itself, so a flat sled starts on 5 V. Locks out below 4.3 V and above 55 V; 6.2 A limit"),
    ("VSYS bulk (100 uF after bias derating, carries the big loads for 0.2 ms)", [C_("6x 10u 100V", "VSYS"), C_("68u 63V", "VSYS")]),
]))
SHEETS.append(("2_mac_charge.kicad_sch", "2  Mac's charging port: up to 28 V 5 A out, 5 V 3 A back", [
    ("Port and PD controller (source and sink)", [ic("USB_C", {"VBUS": "VMACC", "CC1": "MCC_C1", "CC2": "MCC_C2", "GND": "GND", "SHIELD": "GND"}, "power to the Mac", "J2"), *pd26750("MCC", "VMACC", "MCC_C1", "MCC_C2")]),
    gate("VMAC", "VMACC", "GS", "MACC_SRC_ON", "24k", "232k", "8m 1W", "Gate: Mac converter to the port. Off until the dock switches it on; locks out above 30 V; 6.2 A limit"),
    gate("VMACC", "VSYS", "GB", "MACC_BACK_ON", "24k", "37k4", "17m 1W", "Gate: 5 V from the Mac to VSYS. Locks itself out above 5.9 V, so the 28 V going out never comes back in; 2.9 A limit"),
]))
SHEETS.append(("3_mac_data.kicad_sch", "3  Mac's data port: Thunderbolt, 5 V 3 A in, never charges the Mac", [
    ("Port and PD controller. It must be one that can start Thunderbolt: the TPS26750 cannot", [
        ic("USB_C", {"VBUS": "VMACD", "CC1": "MCD_CC1", "CC2": "MCD_CC2", "SBU1": "TB_SBU1", "SBU2": "TB_SBU2", **{q: f"TB_{q}" for q in SS}, "GND": "GND", "SHIELD": "GND"}, "Thunderbolt to the Mac", "J3"),
        ic("TPS65987DDJ", {"VBUS1": "VMACD", "VBUS2": "VMACD", "PP_HV1": "GND", "PP_HV2": "GND", "DRAIN1": "MCD_DR1", "DRAIN2": "MCD_DR2", "VIN_3V3": "+3V3", "LDO_3V3": "MCD_LDO",
                           "LDO_1V8": "MCD_1V8", "PP1_CABLE": "+5V2", "C1_CC1": "MCD_CC1", "C1_CC2": "MCD_CC2", "ADCIN1": "MCD_CFG1", "ADCIN2": "MCD_CFG2", "HRESET": "MCD_RST",
                           "I2C1_SCL": "PD_SCL", "I2C1_SDA": "PD_SDA", "I2C1_IRQ": "PD_IRQ_N", "I2C2_SCL": "TB_SCL", "I2C2_SDA": "TB_SDA", "I2C2_IRQ": "TB_IRQ_N",
                           "I2C3_SCL": "MCD_I3C", "I2C3_SDA": "MCD_I3D", "I2C3_IRQ": "MCD_I3Q", "SPI_POCI": "MCD_DO", "SPI_PICO": "MCD_DI", "SPI_CLK": "MCD_CLK", "SPI_CS": "MCD_CS", "GND": "GND", "PAD": "GND"}),
        ic("SPI_FLASH", {"~{CS}": "MCD_CS", "CLK": "MCD_CLK", "DI": "MCD_DI", "DO": "MCD_DO", "VCC": "MCD_LDO", "~{WP}": "MCD_LDO", "~{HOLD}": "MCD_LDO", "GND": "GND"}, "W25X05CL"),
        C_("10u 10V", "MCD_LDO"), C_("4u7 10V", "MCD_1V8"), C_("220p 50V", "MCD_CC1"), C_("220p 50V", "MCD_CC2"), C_("1u 50V", "VMACD"), R_("TBD", "MCD_LDO", "MCD_CFG1"), R_("TBD", "MCD_CFG1", "GND"),
        R_("TBD", "MCD_LDO", "MCD_CFG2"), R_("TBD", "MCD_CFG2", "GND"), R_("100k", "MCD_RST", "GND"), R_("3k3", "MCD_LDO", "MCD_CS"), R_("10k", "MCD_LDO", "MCD_I3C"), R_("10k", "MCD_LDO", "MCD_I3D"),
        R_("10k", "MCD_LDO", "MCD_I3Q"), C_("10n 50V", "MCD_DR1", note="heat pads: copper areas of their own"), C_("10n 50V", "MCD_DR2")]),
    gate("VMACD", "VSYS", "GD", "MACD_ON", "24k", "37k4", "17m 1W", "Gate: 5 V from the Mac to VSYS. On by itself, so the sled carries on when the charger is pulled; 2.9 A limit"),
]))
SHEETS.append(("4_converter_5v.kicad_sch", "4  5.2 V converter: feeds every board in the sled", [
    ("LM5177 buck-boost, 4.5 to 48 V in, 5.2 V 8 A out. Reference 1.0 V", converter("C5", "+5V2", "4u7 12A 12mohm", "6x 100u 10V", "42k2", "10k", "C5_EN", None, None, "+5V2", ("1k91", "47n 50V", "1n8 50V"))),
    ("Starts above 4.2 V", [R_("47k5", "VSYS", "C5_EN"), R_("20k", "C5_EN", "GND")]),
    ("3.3 V for the logic", [ic("AP2112K-3.3", {"VIN": "+5V2", "EN": "+5V2", "VOUT": "+3V3", "GND": "GND"}), C_("1u 10V", "+5V2"), C_("10u 10V", "+3V3")]),
]))
SHEETS.append(("5_converter_mac.kicad_sch", "5  Mac converter: 5 to 28 V, set by the dock's microcontroller", [
    ("LM5177 buck-boost. DTRK (PWM) scales the output from 28 V down", converter("CM", "VMAC", "6u8 10A 18mohm", "6x 10u 50V", "270k", "10k", "MAC_CONV_ON", "MAC_VSET", "MAC_IMON", "+5V2", ("1k91", "47n 50V", "1n8 50V"))),
    ("Converter and port gate run only while the dock asks AND the charger is there: SHED_N stops both without software", [
        ic("74LVC1G08", {"A": "MAC_CONV_REQ", "B": "SHED_N", "4": "MAC_CONV_ON", "VCC": "+3V3", "GND": "GND"}), ic("74LVC1G08", {"A": "MACC_SRC_REQ", "B": "SHED_N", "4": "MACC_SRC_ON", "VCC": "+3V3", "GND": "GND"}),
        R_("100k", "MAC_CONV_REQ", "GND"), R_("100k", "MACC_SRC_REQ", "GND"), R_("100k", "MAC_CONV_ON", "GND"), R_("100k", "MACC_SRC_ON", "GND"), R_("100k", "MAC_VSET", "GND"), C_("100n 50V", "+3V3")]),
]))
SHEETS.append(("6_control.kicad_sch", "6  Control: microcontroller, fast shut-off, radio silence", [
    ("Microcontroller: runs scripts/dock_logic.py", [
        ic("STM32G0B1CBT", {"VBAT": "+3V3", "VDD": "+3V3", "VREF+": "+3V3", "VSS": "GND", "PF2/NRST": "MCU_RST", "PA13/SWDIO": "SWDIO", "PA14/SWCLK": "SWCLK", "PA0": "VSYS_MON", "PA1": "5V_MON", "PA2": "MAC_IMON",
                            "PA3": "NTC_FRONT", "PA4/DAC1": "SHED_REF", "PA5": "NTC_REAR", "PA6/TIM3": "MAC_VSET", "PA7": "VCHG_DIV", "PA8": "PD_IRQ_N", "PA9": "HOST_TX", "PA10": "HOST_RX", "PA15": "GATE_FLT_N", "PB8/I2C1_SCL": "PD_SCL", "PB9/I2C1_SDA": "PD_SDA",
                            "PB10/I2C2_SCL": "HUB_SCL", "PB11/I2C2_SDA": "HUB_SDA", "PB0": "C5_PG", "PB1": "CM_PG", "PB2": "SHED_ARM", "PB3": "KRAKEN_REQ", "PB4": "HACKRF_REQ", "PB5": "LINUX_REQ",
                            "PB6": "USB_KRAKEN_SEL", "PB7": "USB_KRAKEN_OFF", "PB12": "CHG_ON", "PB13": "MACD_ON", "PB14": "MACC_BACK_ON", "PB15": "MACC_SRC_REQ", "PC6": "MAC_CONV_REQ", "PC7": "SILENCE_N",
                            "PD0": "HACKRF_TX_REQ", "PD1": "LINUX_OFF_N", "PD2": "TB_POWER_EN"}),
        ic("SWD", {"VCC": "+3V3", "SWDIO": "SWDIO", "SWCLK": "SWCLK", "NRST": "MCU_RST", "GND": "GND"}, "programming", "J8"),
        C_("100n 50V", "+3V3"), C_("4u7 10V", "+3V3"), C_("100n 50V", "MCU_RST"), R_("270k", "VSYS", "VSYS_MON"), R_("10k", "VSYS_MON", "GND"), R_("10k", "+5V2", "5V_MON"), R_("10k", "5V_MON", "GND"),
        R_("2k2", "+3V3", "PD_SCL"), R_("2k2", "+3V3", "PD_SDA"), R_("2k2", "+3V3", "HUB_SCL"), R_("2k2", "+3V3", "HUB_SDA"), R_("10k", "+3V3", "PD_IRQ_N"), R_("10k", "+3V3", "GATE_FLT_N"), R_("10k", "+3V3", "LINUX_OFF_N")]),
    ("Serial line to the Mac: what is on, what the user wants, who asks to transmit. Without it no program could reach the dock", [
        ic("FT230XS", {"VCC": "+5V2", "VCCIO": "+3V3", "3V3OUT": "FT_3V3", "~{RESET}": "FT_3V3", "USBDP": "USB_DOCK_FP", "USBDM": "USB_DOCK_FN", "GND": "GND", "TXD": "HOST_RX", "RXD": "HOST_TX", "~{CTS}": "GND"}),
        R_("27", "USB_DOCK_P", "USB_DOCK_FP"), R_("27", "USB_DOCK_N", "USB_DOCK_FN"), C_("47p 50V", "USB_DOCK_FP"), C_("47p 50V", "USB_DOCK_FN"), C_("100n 50V", "FT_3V3"), C_("4u7 10V", "+5V2"), R_("10k", "+3V3", "HOST_RX")]),
    ("Plate temperature: beside two of the board's screws, which carry the plate's heat", [
        part("NTC", "10k NTC", {"1": "NTC_FRONT", "2": "GND"}), R_("10k", "+3V3", "NTC_FRONT"), part("NTC", "10k NTC", {"1": "NTC_REAR", "2": "GND"}), R_("10k", "+3V3", "NTC_REAR")]),
    ("Fast shut-off, no software: armed and charger below SHED_REF pulls SHED_N low", [
        ic("LMV331", {"IN+": "SHED_REF", "IN-": "VCHG_DIV", "OUT": "CHG_LOW", "VCC": "+3V3", "GND": "GND"}), ic("74LVC1G00", {"A": "CHG_LOW", "B": "SHED_ARM", "4": "SHED_N", "VCC": "+3V3", "GND": "GND"}),
        R_("270k", "VCHG", "VCHG_DIV"), R_("10k", "VCHG_DIV", "GND"), C_("1n 50V", "VCHG_DIV"), R_("10k", "+3V3", "CHG_LOW"), R_("100k", "SHED_ARM", "GND")]),
    ("Radio silence: the switch pulls SILENCE_N low; the HackRF may transmit only if the dock asks AND the switch is off", [
        ic("SW_SLIDE", {"COMMON": "SILENCE_N", "B": "GND"}, "radio silence", "SW1"), ic("74LVC1G08", {"A": "HACKRF_TX_REQ", "B": "SILENCE_N", "4": "HACKRF_TX_EN", "VCC": "+3V3", "GND": "GND"}),
        R_("10k", "+3V3", "SILENCE_N"), R_("100k", "HACKRF_TX_REQ", "GND"), R_("1k", "+3V3", "SIL_LED"), part("LED", "amber", {"1": "SILENCE_N", "2": "SIL_LED"})]),
]))
SHEETS.append(("7_outputs.kicad_sch", "7  Load switches and the four flex connectors", [
    ("KrakenSDR and HackRF go off at once when SHED_N falls", [
        ic("74LVC1G08", {"A": "KRAKEN_REQ", "B": "SHED_N", "4": "KRAKEN_ON", "VCC": "+3V3", "GND": "GND"}), ic("74LVC1G08", {"A": "HACKRF_REQ", "B": "SHED_N", "4": "HACKRF_ON", "VCC": "+3V3", "GND": "GND"}),
        R_("100k", "KRAKEN_REQ", "GND"), R_("100k", "HACKRF_REQ", "GND"), R_("100k", "LINUX_REQ", "GND"), R_("100k", "+5V2", "HUB_ON")]),
    esw("5V_KRAKEN", "KRAKEN_ON", "1k1", "KrakenSDR, 3.0 A limit"), esw("5V_HACKRF", "HACKRF_ON", "3k32", "HackRF, 1.0 A limit"),
    esw("5V_LINUX", "LINUX_REQ", "1k65", "Linux computer, 2.0 A limit"), esw("5V_HUB", "HUB_ON", "953", "USB hub and everything behind it, 3.5 A limit, always on"),
    ("KrakenSDR's USB: to the Mac (SEL low) or to the Linux computer", [
        ic("FSUSB42MUX", {"D+": "USB_KRAKEN_P", "D-": "USB_KRAKEN_N", "HSD1+": "XB_P", "HSD1-": "XB_N", "HSD2+": "USB_KRAKEN_LX_P", "HSD2-": "USB_KRAKEN_LX_N", "SEL": "USB_KRAKEN_SEL", "~{OE}": "USB_KRAKEN_OFF",
                          "VCC": "+3V3", "GND": "GND"}), R_("100k", "USB_KRAKEN_SEL", "GND"), R_("100k", "USB_KRAKEN_OFF", "GND"), C_("100n 50V", "+3V3")]),
    ("Flex connectors. Contacts as in docs/wiring_plan.md; numbers run the other way at the far end", [flex("J4", "Dock -> KrakenSDR"), flex("J5", "Dock -> HackRF"), flex("J6", "Dock -> Linux"), flex("J7", "Dock -> USB hub")]),
]))
pc = lambda x: {f"{x}_PCIE_TXP": f"{x}_DN_P", f"{x}_PCIE_TXN": f"{x}_DN_N", f"{x}_PCIE_RXP": f"{x}_UP_P", f"{x}_PCIE_RXN": f"{x}_UP_N", **{f"{x}_{q}": f"{x}_{q}" for q in ("REFCLK_P", "REFCLK_N", "PERST_N", "CLKREQ_N")}}
xh = lambda x: {"PCIE_RXP": f"{x}_DN_P", "PCIE_RXN": f"{x}_DN_N", "PCIE_TXP": f"{x}_UP_P", "PCIE_TXN": f"{x}_UP_N", **{q: f"{x}_{q}" for q in ("REFCLK_P", "REFCLK_N", "PERST_N", "CLKREQ_N")}, "VCC3V3": "+3V3_TB", "GND": "GND"}
SHEETS.append(("8_thunderbolt.kicad_sch", "8  Thunderbolt and USB controllers: BLOCKS ONLY", [
    ("The JHL7440's pinout is not public and the xHCI controllers are not chosen. This sheet fixes what connects to what, nothing more", [
        ic("BLOCK_JHL7440", {**{f"TB_{q}": f"TB_{q}" for q in SS + ["SBU1", "SBU2"]}, "PD_SCL": "TB_SCL", "PD_SDA": "TB_SDA", "PD_IRQ_N": "TB_IRQ_N", "FLASH_CS": "TBF_CS", "FLASH_CLK": "TBF_CLK",
                             "FLASH_DI": "TBF_DI", "FLASH_DO": "TBF_DO", "POWER_EN": "TB_POWER_EN", **pc("A"), **pc("B"), "USB2_DP": "USB_HUB_P", "USB2_DM": "USB_HUB_N", "VCC3V3": "+3V3_TB", "GND": "GND"}, "JHL7440 (block)"),
        ic("BLOCK_XHCI", {**xh("A"), "USB1_DP": "USB_HACKRF_P", "USB1_DM": "USB_HACKRF_N", "USB2_DP": "USB_LINUX_P", "USB2_DM": "USB_LINUX_N"}, "xHCI A: HackRF, Linux computer (block)"),
        ic("BLOCK_XHCI", {**xh("B"), "USB1_DP": "XB_P", "USB1_DM": "XB_N", "USB2_DP": "USB_DOCK_P", "USB2_DM": "USB_DOCK_N"}, "xHCI B: KrakenSDR, dock's serial line (block)"),
        ic("SPI_FLASH", {"~{CS}": "TBF_CS", "CLK": "TBF_CLK", "DI": "TBF_DI", "DO": "TBF_DO", "VCC": "+3V3_TB", "~{WP}": "+3V3_TB", "~{HOLD}": "+3V3_TB", "GND": "GND"}, "8 Mbit"),
        R_("2k2", "+3V3_TB", "TB_SCL"), R_("2k2", "+3V3_TB", "TB_SDA"), R_("10k", "+3V3_TB", "TB_IRQ_N"), R_("100k", "TB_POWER_EN", "GND")]),
    ("3.3 V for these controllers: about 1 A, needs a switching regulator of its own (not chosen). The link stands in for it", [R_("0 (TBD)", "+3V3", "+3V3_TB")]),
]))

FLAGS = ["GND", "VCHG", "VSYS", "VMACC", "VMACD", "VMAC", "+5V2", "+3V3_TB", *[f"{t}_VCC" for t in ("GC", "GS", "GB", "GD")]]     # rails that no "power output" pin drives

# ------------------------------------------------------------------ checks on the list itself
# highest voltage each rail can reach, with 5 % on top of the contract; the rest of the nets are 5.5 V or below, or float with a MOSFET
VMAX = {"VCHG": 50.4, "VSYS": 50.4, "VMAC": 29.4, "VMACC": 29.4, "CM_OUT": 29.4, "VMACD": 21.0, "+5V2": 5.5, "+3V3": 3.6, "+3V3_TB": 3.6}
RATING = {"LTC4364CDE": 80, "LM5177": 60, "TPD4S480": 51, "TPS26750": 24, "TPS65987DDJ": 22, "TPS25947": 23, "NMOS": 60, "AP2112K-3.3": 6, "STM32G0B1CBT": 3.6, "FSUSB42MUX": 5.5,
          "LMV331": 5.5, "FT230XS": 5.5, "74LVC1G08": 5.5, "74LVC1G00": 5.5, "24LC512": 5.5, "SPI_FLASH": 3.6}


def all_parts():
    return [p for _, _, groups in SHEETS for _, ps in groups for p in ps]


def check():
    bad, ends, refs = [], defaultdict(list), set()
    for p in all_parts():
        if p["ref"] in refs:
            bad.append(f"{p['ref']} is used twice")
        refs.add(p["ref"])
        for pin, net in p["nets"].items():
            ends[net].append(f"{p['ref']}.{pin}")
        rated = RATING.get(p["kind"])
        if p["kind"] == "C":
            m = re.search(r"(\d+)V", p["value"])
            rated = int(m.group(1)) if m else None
            if rated is None:
                bad.append(f"{p['ref']}: capacitor without a voltage rating")
        for net in p["nets"].values():
            if rated and VMAX.get(net, 0) > rated:
                bad.append(f"{p['ref']} ({p['value']}) is rated {rated} V but {net} reaches {VMAX[net]} V")
    bad += [f"net {n} has one end only: {e[0]}" for n, e in ends.items() if len(e) < 2]
    # what the control logic counts on
    if VMAX["VSYS"] > POWER["vin_max"]:
        bad.append("VSYS above the converters' range")
    for a, b in (("+5V2", 1.0 * (1 + 42.2 / 10)), ("VMAC", 1.0 * (1 + 270 / 10))):
        if not 0.97 <= b / {"+5V2": 5.2, "VMAC": POWER["mac_voltages"][0]}[a] <= 1.03:
            bad.append(f"feedback divider gives {b:.2f} V on {a}")
    if not 0.95 <= 0.050 / 0.017 / POWER["port_limit_a"] <= 1.05:
        bad.append("the Mac ports' sense resistor does not give the planned current limit")
    # a pulled charger must stop the Mac's supply and the big loads without waiting for software
    fast = {p["nets"]["4"] for p in all_parts() if p["kind"] == "74LVC1G08" and "SHED_N" in p["nets"].values()}
    bad += [f"{n} does not go off with SHED_N" for n in ("MAC_CONV_ON", "MACC_SRC_ON", "KRAKEN_ON", "HACKRF_ON") if n not in fast]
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
    if kind == "NMOS":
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
    pre = {"NMOS": "Q", "NTC": "TH", "LED": "D", "RS": "R"}.get(kind, kind if kind in TWO else "U")
    o = [f'(symbol {q(prefix + kind)} (pin_names (offset 1.016){" (hide yes)" if kind in TWO or kind == "NMOS" else ""})' + (" (pin_numbers (hide yes))" if kind in TWO or kind == "NMOS" else "")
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
    elif kind == "LED":
        g += [line((-1.27, 1.27), (-1.27, -1.27)), line((1.27, 1.27), (1.27, -1.27), (-1.27, 0), (1.27, 1.27)), line((-2.54, 0), (-1.27, 0)), line((1.27, 0), (2.54, 0)), line((0, 1.6), (-0.9, 2.5))]
    elif kind == "NMOS":
        g += [line((-2.54, 0), (-1.5, 0), (-1.5, -1.6)), line((2.54, 0), (1.5, 0), (1.5, -1.6)), line((-2.1, -1.6), (-0.9, -1.6)), line((-0.6, -1.6), (0.6, -1.6)), line((0.9, -1.6), (2.1, -1.6)),
              line((-2.1, -2.3), (2.1, -2.3)), line((-2.54, -3.81), (0, -3.81), (0, -2.3)), line((-1.0, 0), (1.0, 0)), line((-0.6, 0.6), (-0.6, -0.6)), line((0.5, 0.6), (0.5, -0.6), (-0.6, 0), (0.5, 0.6))]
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
    text = lambda s, x, y, size=1.8, bold=False: body.append(
        f"(text {q(s)} (exclude_from_sim no) (at {f3(x)} {f3(y)} 0) (effects (font (size {size} {size}){' (bold yes)' if bold else ''}) (justify left bottom)) (uuid {q(uid(file, s, x, y))}))")

    def label(net, x, y, right):
        kind = "global_label" if net in shared else "label"
        shape = " (shape passive)" if kind == "global_label" else ""
        body.append(f"({kind} {q(net)}{shape} (at {f3(x)} {f3(y)} {0 if right else 180}) {fx(1.27, 'left' if right else 'right')} (uuid {q(uid(file, net, x, y))}))")

    def place(p, x, y):
        kind = p["kind"]
        used.add(kind)
        pins, w, top, bot = geometry(kind)
        small = kind in TWO or kind == "NMOS"
        foot = TWO.get(kind, "") if kind in TWO else SYM.get(kind, {}).get("footprint", "")
        if kind == "C" and "x " in p["value"] or "u " in p["value"]:
            foot = "Capacitor_SMD:C_1210_3225Metric"
        props = [("Reference", p["ref"], -2.54 if small else -w, -top - (1.7 if small else 3.2), False), ("Value", p["value"] + (f" ({p['note']})" if p["note"] and p["note"] != "60 V" else ""), 3.6 if small else -w, -top - (1.7 if small else 0.8), False),
                 ("Footprint", foot, 0, 0, True), ("Datasheet", "", 0, 0, True), ("Description", SYM.get(kind, {}).get("source", ""), 0, 0, True)]
        s = [f"(symbol (lib_id {q('dock:' + kind)}) (at {f3(x)} {f3(y)} 0) (unit 1) (exclude_from_sim no) (in_bom yes) (on_board yes) (dnp no) (uuid {q(uid(p['ref']))})"]
        for n, v, dx, dy, hide in props:
            s.append(f"(property {q(n)} {q(v)} (at {f3(x + dx)} {f3(y + dy)} 0) {fx(1.27, 'left' if n in ('Reference', 'Value') else None, hide)})")
        s += [f"(pin {q(n)} (uuid {q(uid(p['ref'], n))}))" for n in pins]
        s.append(f"(instances (project \"dock\" (path {q(path)} (reference {q(p['ref'])}) (unit 1)))))")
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
        width = max(width, 1.75 * len(name) + 8)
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
        x0, lane_h = x + 5.08, max(lane_h, height)
    if y0 + lane_h > ph - 34:
        if paper == "A3":
            return draw(file, title, groups, shared, flags, "A2")
        print(f"note: {file} runs to y = {y0 + lane_h:.0f} mm on a {ph:.0f} mm sheet")
    for k, net in enumerate(flags):                  # PWR_FLAG on the rails
        x, y = snap(20.32 + 45.72 * (k % 6)), snap(ph - 33 + 12.7 * (k // 6))
        used.add("PWR_FLAG")
        r = f"#FLG{k + 1:02d}"
        body.append(f'(symbol (lib_id "dock:FLAG") (at {f3(x)} {f3(y)} 0) (unit 1) (exclude_from_sim no) (in_bom no) (on_board no) (dnp no) (uuid {q(uid(r))}) (property "Reference" {q(r)} (at {f3(x)} {f3(y)} 0) {fx(hide=True)}) '
                    f'(property "Value" "PWR_FLAG" (at {f3(x)} {f3(y - 3.8)} 0) {fx()}) (pin "1" (uuid {q(uid(r, 1))})) (instances (project "dock" (path {q(path)} (reference {q(r)}) (unit 1)))))')
        body.append(f"(wire (pts (xy {f3(x)} {f3(y)}) (xy {f3(x + STUB)} {f3(y)})) (stroke (width 0) (type default)) (uuid {q(uid(r, 'w'))}))")
        label(net, x + STUB, y, True)
    libs = "\n".join(POWER_LIB.format(n='"dock:FLAG"') if k == "PWR_FLAG" else lib_symbol(k, "dock:") for k in sorted(used))
    (HERE / file).write_text(f'(kicad_sch (version 20250114) (generator "build_schematic.py") (generator_version "9.0") (uuid {q(uid(file))}) (paper {q(paper)}) '
                             f'(title_block (title {q(title)}) (rev "draft 1") (company "Survival MacBook Pro: dock board") (comment 1 "First draft. Not reviewed, not simulated as drawn, not built."))\n'
                             f"(lib_symbols {libs})\n" + "\n".join(body) + "\n)\n")


def root(shared):
    """Top sheet: the eight sheets as boxes, and how power flows."""
    body = []
    t = lambda s, x, y, size=2.0: body.append(f"(text {q(s)} (exclude_from_sim no) (at {x} {y} 0) (effects (font (size {size} {size})) (justify left top)) (uuid {q(uid('root', s))}))")
    t("Dock board: overview", 15.24, 12.7, 4)
    t("Power:  charger (J1) -> gate GC -> VSYS.  Mac data port (J3) -> gate GD -> VSYS.  Mac charging port (J2) -> gate GB -> VSYS.\n"
      "VSYS -> 5.2 V converter -> load switches -> the four flexes.  VSYS -> Mac converter -> gate GS -> J2.\n"
      "Data:  J3 -> Thunderbolt controller -> xHCI A (HackRF, Linux computer), xHCI B (KrakenSDR), its own USB 2.0 port (hub).\n"
      "Nets with a boxed label run between sheets. A plain label stays on its sheet.", 15.24, 22.86, 2.2)
    for k, (file, title, _) in enumerate(SHEETS):
        x, y = 15.24 + 96.52 * (k % 4), 58.42 + 50.8 * (k // 4)
        body.append(f'(sheet (at {f3(x)} {f3(y)}) (size 86.36 30.48) (exclude_from_sim no) (in_bom yes) (on_board yes) (dnp no) (stroke (width 0.2) (type solid)) (fill (color 0 0 0 0)) (uuid {q(uid(file, "sheet"))}) '
                    f'(property "Sheetname" {q(title)} (at {f3(x)} {f3(y - 0.8)} 0) {fx(1.27, "left bottom")}) (property "Sheetfile" {q(file)} (at {f3(x)} {f3(y + 31.2)} 0) {fx(1.27, "left top")}) '
                    f'(instances (project "dock" (path {q("/" + uid("root"))} (page "{k + 2}")))))')
    (HERE / "dock.kicad_sch").write_text(f'(kicad_sch (version 20250114) (generator "build_schematic.py") (generator_version "9.0") (uuid {q(uid("root"))}) (paper "A3") '
                                         f'(title_block (title "Dock board") (rev "draft 1") (company "Survival MacBook Pro") (comment 1 "First draft. Not reviewed, not simulated as drawn, not built."))\n(lib_symbols)\n'
                                         + "\n".join(body) + '\n(sheet_instances (path "/" (page "1")))\n)\n')


def main():
    bad = check()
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
    (HERE / "dock.kicad_sym").write_text('(kicad_symbol_lib (version 20241209) (generator "build_schematic.py") (generator_version "9.0")\n' + POWER_LIB.format(n='"FLAG"') + "\n"
                                         + "\n".join(lib_symbol(k) for k in kinds) + "\n)\n")
    (HERE / "sym-lib-table").write_text('(sym_lib_table (version 7)\n  (lib (name "dock")(type "KiCad")(uri "${KIPRJMOD}/dock.kicad_sym")(options "")(descr "Dock board symbols, generated"))\n)\n')
    (HERE / "dock.kicad_pro").write_text('{\n  "meta": {"filename": "dock.kicad_pro", "version": 3},\n  "schematic": {"legacy_lib_dir": "", "legacy_lib_list": []}\n}\n')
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
