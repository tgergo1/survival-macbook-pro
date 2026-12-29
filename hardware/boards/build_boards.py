"""Circuit diagrams of the sled's seven other own boards, written as KiCad 9 projects.

    python hardware/boards/build_boards.py        writes one folder per board: KiCad project, sheets, symbols and bom.csv

First drafts. They are drawn by the dock's program (hardware/dock/build_schematic.py): every connection is listed here once, as part ->
{pin: net}. The program stops on a net with one end, a chip pin nobody decided about, a part above its voltage, a flex contact that
differs from scripts/wiring.py, a board whose parts do not fit its area or height, and on the rules in rules().
The dock's part numbers and links are in scripts/bom.py, like these.
"""
import csv
import re
import sys
import uuid
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1] / "scripts"), str(HERE.parent / "dock")]
import build_schematic as D  # noqa: E402
from build_schematic import B, C_, I, NC, O, OC, P, PI, PO, R_, SYM, ic, part, sym  # noqa: E402
from sled_config import BOARDS as PLAN, FFC, FFC_ROUTES, LINUX, RFID, ffc_ways  # noqa: E402
from wiring import pinout  # noqa: E402
import build_coils as K  # noqa: E402

BASE_NS = D.NS
# Net classes: track width, clearance, via, its hole, nets. RF is 50 ohm over ground 0.1 mm below, on the front end over 0.21 mm (0.28 wide); hardware/impedance.py works them out.
CLASSES = {
    "Default": (0.12, 0.12, 0.4, 0.2, []),
    "Rail": (0.3, 0.14, 0.5, 0.25, ["5V", "5V_*", "VBAT", "AIRSPY_RAW"]),
    "Supply": (0.2, 0.12, 0.4, 0.2, ["+3V3", "*_1V8", "*_1V8PLL", "LNA_VDD", "NFC_DR", "NFC_AM", "NFC_A", "NFC_D", "NFC_AG", "SMPS_LX", "SMPS_FB", "GNSS_BIAS"]),
    "RF": (0.15, 0.15, 0.4, 0.2, ["ANT", "ANT_*", "RF_LORA", "SAW_*", "HPF_*", "STRAIGHT", "TX_LINE", "RX_SEL", "LNA_IN", "LNA_OUT", "LIM_IN", "GUARDED", "HMC_RX", "HMC_TX", "HMC_C", "RADIO", "SUB_*", "F315_*", "F433_*", "F868_*"]),
    "RF lid": (0.15, 0.15, 0.4, 0.2, ["PAD_?", "TAP"]),          # the amplified signal's way back: two ground layers lie between it and what comes before the amplifier
    "Switch": (0.4, 0.14, 0.5, 0.25, ["BUCK_SW", "V3_SW"]),
    "Coil": (0.3, 0.15, 0.5, 0.25, ["RFO1", "RFO2", "EMC1", "EMC2", "TUNE_A", "TUNE_B", "HF_*", "LF_A", "LF_B", "LF_DRV", "LF_RAW", "LF_PWR", "LF_S"]),
    "Slow USB": (0.15, 0.12, 0.4, 0.2, ["USB_BLE_?", "USB_FLIPPER_?", "USB_LORA_?", "USB_PM3_?", "USB_SER_?"]),        # 12 Mbit/s: no need to run as a pair
    "USB": (0.15, 0.12, 0.4, 0.2, ["USB_*_P", "USB_*_N"]),
}
RF_WIDE = ("front_end",)
# Footprints where the symbol has none, or the part on the shopping list comes in another package. "boards:" is boards.pretty (footprints.py).
D.BOARD_FOOT |= {("C", "100u 6.3V"): "Capacitor_Tantalum_SMD:CP_EIA-3528-21_Kemet-B", "COAX": "boards:IPEX_MHF4_20449-001E", "PADS4": "boards:Pads_4_wires", "PADS2": "boards:Pads_bridge", "SWD": "boards:SWD_5pads", "FAN4": "Connector_Molex:Molex_Pico-EZmate_78171-0004_1x04-1MP_P1.20mm_Vertical",
                 "EG25-G": "boards:Quectel_EG25-G", "RAK4630": "boards:RAK4630", "SIM": "boards:SIM_nano_ShouHan_7P_H1.37", "MICROSD": "boards:microSD_HYC_TF-01A", "BALUN": "boards:TDK_HHM1591A2", "SKY16602": "boards:Skyworks_SKY16602-632LF",
                 "TSS2-53LNB": "boards:MiniCircuits_MC3007", "SAW": "Filter:Filter_SAW-6_3.8x3.8mm", "LC_FILTER": "Filter:Filter_Mini-Circuits_FV1206",
                 "DF40-100-1": "Connector_Hirose_DF40:Hirose_DF40C-100DS-0.4V_2x50_P0.4mm", "DF40-100-2": "boards:Hirose_DF40C-100DS_101-200", ("XTAL", "32 MHz"): "Crystal:Crystal_SMD_2016-4Pin_2.0x1.6mm",
                 ("L", "3u3 3A 4x4x2"): "Inductor_SMD:L_Sunlord_SWPA4020S", ("L", "4u7 2A 4x4x1.8"): "Inductor_SMD:L_Sunlord_SWPA4018S", ("L", "47n"): "Inductor_SMD:L_0402_1005Metric", ("L", "56n"): "Inductor_SMD:L_0402_1005Metric",
                 ("L", "470n 0.5A"): "Inductor_SMD:L_0603_1608Metric", ("L", "10u 0.25A"): "Inductor_SMD:L_0805_2012Metric", ("D", "BAT15-02EL"): "Diode_SMD:D_SOD-882", ("D", "SMF24CA"): "Diode_SMD:D_SOD-123F", "PADS6": "boards:Pads_6_wires", ("R", "1R5 0.5W"): "Resistor_SMD:R_0805_2012Metric",
                 ("R", "10R 0.75W"): "Resistor_SMD:R_1206_3216Metric", ("R", "3R3 0.75W"): "Resistor_SMD:R_1206_3216Metric"}
HV = ("1n5", "820p", "390p", "39p", "27p", "18p", "10p", "4p7", "2p2")          # pF and nF that stand 100 V: the voltage across a tuned coil
D.CAP_SIZE |= {"6n8 C0G 250V": "0805_2012", **{f"{v} C0G 100V": "0603_1608" for v in HV}}

# ------------------------------------------------------------------ symbols that the dock does not have
for n_ in sorted({ffc_ways(r[2], r[0]) for r in FFC_ROUTES}):
    if f"FH34SRJ-{n_}S" not in SYM:
        h = (n_ + 1) // 2
        sym(f"FH34SRJ-{n_}S", [(str(k + 1), f"{k + 1}", P) for k in range(h)], [(str(k + 1), f"{k + 1}", P) for k in range(h, n_)] + [("MP", "TABS", P)], "", "Hirose FH34SRJ")
sym("COAX", [("1", "RF", P)], [("2", "GND", P)], "", "I-PEX MHF4 or Hirose U.FL jack")
sym("PADS4", [("1", "LF_A", P), ("2", "LF_B", P)], [("3", "HF_A", P), ("4", "HF_B", P)], "", "bare pads for the four coil wires")
sym("PADS6", [("1", "LF_GND", P), ("2", "LF_RAW", P), ("3", "LF_PWR", P)], [("4", "HF_PWR", P), ("5", "HF_RAW", P), ("6", "HF_GND", P)], "", "wires to the six antenna pads of the Proxmark3 RDV4")
sym("LXRW19V330", [("2", "Vt", I), ("1", "GND", P)], [("3", "PORT1", P), ("4", "PORT2", P), ("5", "NC", NC)], "boards:Murata_LXRW19V", "Murata data sheet LXRW19V330-050, section 4-2")
sym("AO3400A", [("1", "G", I)], [("3", "D", P), ("2", "S", P)], "Package_TO_SOT_SMD:SOT-23", "AOS data sheet")
sym("SPRING", [("1", "GND", P)], [], "boards:Harwin_S7101-42R", "Harwin data sheet S7101-42R: 3.5 mm free, 3.0 mm pressed, 1.2 N")
sym("PADS2", [("1", "A", P)], [("2", "B", P)], "", "two bare pads, bridged by hand")
sym("FAN4", [("1", "5V", P), ("2", "GND", P)], [("3", "PWM", P), ("4", "TACH", P)], "", "Molex Pico-EZmate 78171-0004, order as in scripts/sled_config.py LEADS")
sym("USB2517", [("59", "USBUP_DP", B), ("58", "USBUP_DM", B), ("44", "VBUS_DET", I), ("43", "RESET_N", I), ("61", "XTAL1", I), ("60", "XTAL2", O), ("63", "RBIAS", P), ("19", "TEST", I),
                ("41", "SCL/CFG_SEL0", B), ("42", "HS_IND/CFG_SEL1", B), ("13", "CFG_SEL2", I), ("40", "SDA/NON_REM1", B), ("45", "SUSP_IND/NON_REM0", B), ("25", "VDD18", P), ("62", "VDD18PLL", P),
                ("24", "VDD33CR", PI), ("46", "VDD33", PI), ("64", "VDD33PLL", PI), *[(p, "VDDA33", PI) for p in ("5", "10", "52", "57")], ("65", "VSS", PI)],
    [*[(n, f"DN{k}_{s}", B) for k, (m, q) in enumerate((("1", "2"), ("3", "4"), ("6", "7"), ("8", "9"), ("11", "12"), ("53", "54"), ("55", "56")), 1) for n, s in ((q, "DP"), (m, "DM"))],
     *[(p, "PRTPWR", O) for p in ("29", "26", "22", "20", "30", "39", "36")], *[(p, "OCS_N", I) for p in ("28", "27", "21", "23", "35", "38", "37")],
     *[(p, "LED", B) for p in ("14", "15", "16", "17", "18", "31", "32", "33", "34", "47", "48", "49", "50", "51")]],
    "boards:Microchip_USB2517_QFN-64", "Microchip USB2517 data sheet, pin table")
sym("PCA9535PW", [("22", "SCL", I), ("23", "SDA", B), ("1", "~{INT}", OC), ("21", "A0", I), ("2", "A1", I), ("3", "A2", I), ("24", "VCC", PI), ("12", "GND", PI)],
    [(str(4 + k), f"P0{k}", B) for k in range(8)] + [(str(13 + k), f"P1{k}", B) for k in range(8)], "Package_SO:TSSOP-24_4.4x7.8mm_P0.65mm", "NXP PCA9535 data sheet")
sym("TCA9534A", [("14", "SCL", I), ("15", "SDA", B), ("13", "~{INT}", OC), ("1", "A0", I), ("2", "A1", I), ("3", "A2", I), ("16", "VCC", PI), ("8", "GND", PI)],
    [(p, f"P{k}", B) for k, p in enumerate(("4", "5", "6", "7", "9", "10", "11", "12"))], "Package_SO:TSSOP-16_4.4x5mm_P0.65mm", "KiCad library / TI TCA9534A")
sym("TPS25221", [("1", "IN", PI), ("3", "EN", I), ("5", "ILIM", P)], [("6", "OUT", PO), ("4", "~{FAULT}", OC), ("2", "GND", PI)], "Package_TO_SOT_SMD:SOT-23-6", "TI TPS25221 data sheet, DBV package")
sym("TLV803S", [("3", "VDD", PI)], [("2", "~{RESET}", OC), ("1", "GND", PI)], "Package_TO_SOT_SMD:SOT-23", "TI TLV803S data sheet, DBZ package")
sym("TPS2553", [("1", "IN", PI), ("3", "EN", I), ("5", "ILIM", P)], [("6", "OUT", PO), ("4", "~{FAULT}", OC), ("2", "GND", PI)], "Package_TO_SOT_SMD:SOT-23-6", "TI TPS2553, pin table")
sym("EMC2303-1", [("1", "SMDATA", B), ("2", "SMCLK", I), ("4", "ADDR_SEL", I), ("9", "CLK", B), ("10", "~{ALERT}", OC), ("3", "VDD", PI), ("13", "GND", PI)],
    [("5", "PWM1", OC), ("6", "TACH1", I), ("7", "PWM2", OC), ("8", "TACH2", I), ("11", "PWM3", OC), ("12", "TACH3", I)], "Package_DFN_QFN:VQFN-12-1EP_4x4mm_P0.8mm_EP2.1x2.1mm", "KiCad library / Microchip EMC2303, table 5-1")
sym("TLV1117LV33", [("3", "IN", PI)], [("2", "OUT", PO), ("1", "GND", PI)], "Package_TO_SOT_SMD:SOT-223-3_TabPin2", "KiCad library")
for n_, out in (("74LVC1G32", "A OR B"), ("74LVC1G02", "NOT (A OR B)"), ("74AHCT1G08", "A AND B")):
    sym(n_, [("1", "A", I), ("2", "B", I)], [("4", out, O), ("5", "VCC", PI), ("3", "GND", PI)], "Package_TO_SOT_SMD:SOT-353_SC-70-5", "KiCad library")
sym("74LVC1G17", [("2", "A", I), ("1", "NC", NC)], [("4", "Y", O), ("5", "VCC", PI), ("3", "GND", PI)], "Package_TO_SOT_SMD:SOT-353_SC-70-5", "KiCad library")
sym("TPS62933", [("3", "VIN", PI), ("2", "EN", I), ("1", "RT", P), ("7", "SS", P), ("4", "GND", PI)], [("6", "BST", P), ("5", "SW", O), ("8", "FB", I)], "Package_TO_SOT_SMD:SOT-583-8", "KiCad library / TI TPS62933")
sym("EG25-G", [("57", "VBAT_RF", PI), ("58", "VBAT_RF", PI), ("59", "VBAT_BB", PI), ("60", "VBAT_BB", PI), ("21", "PWRKEY", I), ("20", "RESET_N", I), ("71", "USB_VBUS", I), ("69", "USB_DP", B), ("70", "USB_DM", B),
               ("115", "USB_BOOT", I), ("7", "VDD_EXT", PO), ("67", "TXD", O), ("68", "RXD", I)],
    [("14", "USIM_VDD", PO), ("15", "USIM_DATA", B), ("16", "USIM_CLK", O), ("17", "USIM_RST", O), ("10", "USIM_GND", P), ("49", "ANT_MAIN", B), ("47", "ANT_GNSS", I),
     *[(str(p), "GND", PI) for p in (8, 9, 19, 22, 36, 46, 48, *range(50, 55), 56, 72, *range(85, 113))]], "", "Quectel EG25-G hardware design V1.6; every other pin stays open")
sym("SIM", [("C1", "VCC", P), ("C2", "RST", P), ("C3", "CLK", P)], [("C7", "I/O", P), ("C5", "GND", P), ("C6", "VPP", P), ("SH", "SHELL", P)], "", "ISO 7816 contact names")
sym("SRV05-4", [("1", "IO1", P), ("3", "IO2", P), ("4", "IO3", P), ("6", "IO4", P)], [("5", "VP", P), ("2", "VN", P)], "Package_TO_SOT_SMD:SOT-23-6", "KiCad library")
sym("RAK4630", [("1", "VBUS", PI), ("2", "USB-", B), ("3", "USB+", B), ("44", "VBAT_NRF", PI), ("43", "VDD_NRF", PI), ("20", "VBAT_SX", PI), ("21", "VBAT_IO_SX", PI), ("17", "RESET", I)],
    [("37", "RF_LORA", B), ("18", "SWDCLK", I), ("19", "SWDIO", B), *[(p, "GND", PI) for p in ("14", "16", "22", "35", "36", "38", "42")]], "", "RAKwireless RAK4630 data sheet; every other pin stays open")
sym("PE42442", [("22", "RFC", P), ("17", "V1", I), ("18", "V2", I), ("19", "V3", I), ("20", "VSS_EXT", P), ("16", "VDD", PI)],
    [("14", "RF1", P), ("11", "RF2", P), ("8", "RF3", P), ("5", "RF4", P), *[(p, "GND", PI) for p in ("1", "2", "3", "4", "6", "7", "9", "10", "12", "13", "15", "21", "23", "24", "25")]],
    "Package_DFN_QFN:QFN-24-1EP_4x4mm_P0.5mm_EP2.7x2.7mm", "pSemi PE42442 data sheet, pin and truth tables")
sym("LC_FILTER", [("1", "IN", P)], [("3", "OUT", P), ("2", "GND", P), ("4", "GND", P)], "", "Mini-Circuits case FV1206")
sym("SAW", [("2", "IN", P)], [("5", "OUT", P), *[(p, "GND", P) for p in ("1", "3", "4", "6")]], "", "Tai-Saw TA1090EC data sheet revision 3.0: B in, E out, the others ground")
sym("TSS2-53LNB", [("2", "RF-IN", P), ("4", "VEN", I), ("5", "VCTRL", P), ("8", "VDD", PI)], [("7", "RF-OUT", P), *[(p, "GND", PI) for p in ("1", "3", "6", "9")]], "", "Mini-Circuits TSS2-53LNB+ data sheet")
sym("SKY16602", [("1", "IN", P)], [("2", "OUT", P), ("3", "GND", P), ("4", "PAD", NC)], "", "Skyworks SKY16602: the pad must stay apart from ground")
sym("HMC849A", [("3", "RFC", P), ("2", "VCTL", I), ("5", "EN", I), ("1", "VDD", PI)], [("9", "RF1", P), ("12", "RF2", P), *[(p, "GND", PI) for p in ("4", "6", "7", "8", "10", "11", "13", "14", "15", "16", "17")]],
    "Package_CSP:LFCSP-16-1EP_4x4mm_P0.65mm_EP2.4x2.4mm", "KiCad library / Analog Devices HMC849A")
sym("ADL5904", [("1", "RFIN", P), ("16", "VIN-", I), ("15", "RST", I), ("14", "ENBL", I), ("5", "VPOS", PI), ("7", "VPOS", PI), ("4", "DECL", P), ("9", "CRMS", P)],
    [("12", "Q", O), ("13", "~{Q}", O), ("10", "VRMS", O), ("3", "VCAL", O), ("11", "GND", PI), ("17", "GND", PI), *[(p, "DNC", NC) for p in ("2", "6", "8")]], "Package_CSP:LFCSP-16-1EP_3x3mm_P0.5mm_EP1.6x1.6mm", "KiCad library / Analog Devices ADL5904")
WB_L = [("8", "NRST", I), ("5", "PH3/BOOT0", B), ("35", "OSC_IN", P), ("34", "OSC_OUT", P), ("3", "PC14/OSC32_IN", B), ("4", "PC15/OSC32_OUT", B), ("54", "PA13/SWDIO", B), ("56", "PA14/SWCLK", B), ("52", "PA11/USB_DM", B),
        ("53", "PA12/USB_DP", B), ("31", "RF1", P), ("1", "VBAT", PI), ("14", "VDDA", PI), ("13", "VREF+", P), ("30", "VDD", PI), ("45", "VDD", PI), ("68", "VDD", PI), ("33", "VDDRF", PI), ("55", "VDDUSB", PI), ("44", "VDDSMPS", PI),
        ("41", "VFBSMPS", P), ("43", "VLXSMPS", P), ("42", "VSSSMPS", PI), ("32", "VSSRF", PI), ("69", "VSS", PI), ("36", "AT0", NC), ("37", "AT1", NC)]
WB_R = [(n, q, B) for n, q in zip("15 16 17 18 19 20 21 22 23 24 51 57 38 39 27 63 64 65 66 67 6 7 28 29 46 47 48 49 9 10 11 12 25 26 50 58 59 60 2 61 62 40".split(),
                                  "PA0 PA1 PA2 PA3 PA4 PA5 PA6 PA7 PA8 PA9 PA10 PA15 PB0 PB1 PB2 PB3 PB4 PB5 PB6 PB7 PB8 PB9 PB10 PB11 PB12 PB13 PB14 PB15 PC0 PC1 PC2 PC3 PC4 PC5 PC6 PC10 PC11 PC12 PC13 PD0 PD1 PE4".split())]
sym("STM32WB55RG", WB_L, WB_R, "Package_DFN_QFN:QFN-68-1EP_8x8mm_P0.4mm_EP6.4x6.4mm", "KiCad library")
sym("XTAL2", [("1", "A", P)], [("2", "B", P)], "Crystal:Crystal_SMD_3215-2Pin_3.2x1.5mm", "32.768 kHz, two pads")
sym("CC1101", [("1", "SCLK", I), ("20", "SI", I), ("2", "SO/GDO1", "tri_state"), ("7", "~{CS}", I), ("6", "GDO0", B), ("3", "GDO2", O), ("8", "XOSC_Q1", P), ("10", "XOSC_Q2", P), ("17", "RBIAS", P), ("5", "DCOUPL", P)],
    [("12", "RF_P", P), ("13", "RF_N", P), ("4", "DVDD", PI), *[(p, "AVDD", PI) for p in ("9", "11", "14", "15")], ("18", "DGUARD", PI), ("16", "GND", PI), ("19", "GND", PI), ("21", "PAD", PI)],
    "Package_DFN_QFN:QFN-20-1EP_4x4mm_P0.5mm_EP2.5x2.5mm", "TI CC1101 data sheet, table 19")
sym("BALUN", [("1", "UNBAL", P), ("2", "DC/RF GND", P), ("5", "GND", P)], [("3", "BAL1", P), ("4", "BAL2", P), ("6", "NC", NC)], "", "TDK HHM1591A2 data sheet")
sym("ST25R3916B", [("30", "SCLK", I), ("31", "MOSI", I), ("32", "MISO", "tri_state"), ("29", "BSS", I), ("27", "IRQ", O), ("20", "I2C_EN", I), ("5", "XTI", P), ("4", "XTO", P), ("28", "MCU_CLK", O), ("1", "VDD_IO", PI), ("8", "VDD", PI), ("10", "VDD_TX", PI),
                   ("9", "VDD_RF", PO), ("14", "VDD_DR", PI), ("11", "VDD_AM", P), ("7", "VDD_A", P), ("3", "VDD_D", P), ("24", "AGDC", P)],
    [("13", "RFO1", O), ("15", "RFO2", O), ("22", "RFI1", I), ("23", "RFI2", I), ("17", "EXT_LM", O), ("18", "AAT_A", O), ("19", "AAT_B", O), ("2", "TAD1", B), ("25", "TAD2", B),
     ("6", "GND_D", PI), ("12", "GND_DR1", PI), ("16", "GND_DR2", PI), ("21", "VSS", PI), ("26", "GND_A", PI), ("33", "PAD", PI)], "Package_DFN_QFN:QFN-32-1EP_5x5mm_P0.5mm_EP3.45x3.45mm", "ST ST25R3916B data sheet, table 2")
sym("74LVC8T245", [("1", "VCCA", PI), ("2", "DIR", I), ("22", "~{OE}", I), *[(str(3 + k), f"A{k + 1}", B) for k in range(8)]], [("23", "VCCB", PI), ("24", "VCCB", PI), *[(str(21 - k), f"B{k + 1}", B) for k in range(8)], *[(p, "GND", PI) for p in ("11", "12", "13")]],
    "Package_SO:TSSOP-24_4.4x7.8mm_P0.65mm", "TI SN74LVC8T245, pin table")
sym("TLV9002", [("3", "IN1+", I), ("2", "IN1-", I), ("5", "IN2+", I), ("6", "IN2-", I)], [("1", "OUT1", O), ("7", "OUT2", O), ("8", "V+", PI), ("4", "V-", PI)], "Package_SO:VSSOP-8_3x3mm_P0.65mm", "TI TLV9002, dual op-amp pinout")
sym("BAT54S", [("1", "A", P), ("2", "K", P)], [("3", "COM", P)], "Package_TO_SOT_SMD:SOT-23", "KiCad library")
sym("BSS138", [("1", "G", I)], [("3", "D", P), ("2", "S", P)], "Package_TO_SOT_SMD:SOT-23", "KiCad library")
sym("MICROSD", [("2", "DAT3/CD", P), ("3", "CMD", P), ("5", "CLK", P), ("7", "DAT0", P)], [("4", "VDD", P), ("6", "VSS", P), ("1", "DAT2", P), ("8", "DAT1", P), ("9", "SHELL", P)], "", "SD card contact names; shell of TF-01A")
sym("COILS", [("LA", "LF_A", P), ("LB", "LF_B", P)], [("HA", "HF_A", P), ("HB", "HF_B", P)], "", "two coils: LF wound from wire, HF printed")
CM5_GND = (1, 2, 7, 8, 13, 14, 22, 23, 32, 33, 42, 43, 52, 53, 59, 60, 65, 66, 71, 74, 98, 107, 108, 113, 114, 119, 120, 125, 126, 131, 132, 137, 138, 144, 150, 155, 156, 161, 162, 167, 168, 173, 174, 179, 180, 185, 186, 191, 192, 197, 198)
CM5 = {**{p: "GND" for p in CM5_GND}, **{p: "5V" for p in (77, 79, 81, 83, 85, 87)}, 78: "GPIO_VREF", 84: "3V3_OUT", 86: "3V3_OUT", 50: "GPIO17", 51: "GPIO15/RXD", 55: "GPIO14/TXD", 93: "nRPIBOOT",
       103: "USB2_N", 105: "USB2_P", 134: "USB3-0_DP", 136: "USB3-0_DM", 163: "USB3-1_DP", 165: "USB3-1_DM"}
for k_ in (0, 1):
    q_ = [(str(p), CM5.get(p, "open"), PO if CM5.get(p) == "3V3_OUT" and p == 84 else P if p in CM5 else NC) for p in range(100 * k_ + 1, 100 * k_ + 101)]
    sym(f"DF40-100-{k_ + 1}", q_[::2], q_[1::2], "", f"Raspberry Pi CM5 data sheet RP-008180-DS, contacts {100 * k_ + 1} to {100 * k_ + 100}")


# ------------------------------------------------------------------ helpers
OPEN = []          # (board, part, pin name): pins left open on purpose


def u(kind, nets, open_=(), value=None, ref=None):
    """A chip whose every pin is decided: connected, or named in open_."""
    p = ic(kind, nets, value, ref)
    for n, name, t in SYM[kind]["left"] + SYM[kind]["right"]:
        assert n in p["nets"] or t == NC or name in open_ or n in open_, f"{kind} pin {n} ({name}) is undecided"
    return p


def flex(ref, name, end, v5="5V"):
    """end 0: contacts as listed in wiring.py. end 1: the far end of the cable, where the numbers run the other way."""
    sig = pinout(name, next(r[2] for r in FFC_ROUTES if r[0] == name))
    sig = [v5 if s == "5V" else s for s in (sig[::-1] if end else sig)]
    return part(f"FH34SRJ-{len(sig)}S", f"{'from' if end else 'to'} {name.split(' -> ')[1 - end]}", {str(k + 1): s for k, s in enumerate(sig)} | {"MP": "GND"}, ref)


D_ = lambda a, k, v="1N4148WS", note="": part("D", v, {"1": k, "2": a}, note=note)      # pin 1 is the cathode
L_ = lambda v, a, b: part("L", v, {"1": a, "2": b})
BRIDGES = ("NA", "NB", "LT", "HT")            # JP11 is the first bridge of the first bank: NFC coil, its two halves; 125 kHz; the Proxmark3's 13.56 MHz


def trim(steps, a, b, tag):
    """Capacitors from a to b, each behind a bridge of solder. steps: (value, is it closed to begin with)."""
    return [p for k, (v, closed) in enumerate(steps, 1) for p in (C_(v, a, f"{tag}{k}"), ic("PADS2", {"A": f"{tag}{k}", "B": b}, "bridge: closed" if closed else "bridge: open", f"JP{BRIDGES.index(tag) + 1}{k}"))]


gate2 = lambda kind, a, b, y, v="+3V3": u(kind, {"A": a, "B": b, "4": y, "VCC": v, "GND": "GND"})
decouple = lambda n, net="+3V3", v="100n 50V": [C_(v, net) for _ in range(n)]


def ldo(vin="5V", kind="AP2112K-3.3"):
    if kind == "TLV1117LV33":
        return [u(kind, {"IN": vin, "OUT": "+3V3", "GND": "GND"}), C_("10u 10V", vin), C_("22u 10V", "+3V3")]
    return [u("AP2112K-3.3", {"VIN": vin, "EN": vin, "VOUT": "+3V3", "GND": "GND"}), C_("1u 10V", vin), C_("10u 10V", "+3V3")]


def xtal(value, x1, x2, load, ref):
    return [ic("XTAL", {"XIN": x1, "XOUT": x2, "GND": "GND"}, value, ref), C_(load, x1), C_(load, x2)]


# ------------------------------------------------------------------ USB hub board
# Current limit of each cable's switch: resistor at ILIM. Data sheets: TPS2553 33 kohm 0.72 to 0.87 A, 60.4 kohm 0.39 to 0.50 A; TPS25221 24 kohm 2.13 to 2.42 A
LIMIT = {n: "33k" for n in ("FRONT", "WIFI", "AIRSPY", "PM3", "FLIPPER", "LORA", "BLE")} | {"LTE": "24k", "HDG": "60k4"}
PEAK_A = dict(LTE=1.7, WIFI=0.6, PM3=0.35, AIRSPY=0.3, FRONT=0.25, FLIPPER=0.35, LORA=0.15, BLE=0.05, HDG=0.3)          # the most each board takes


def hub_board():
    ports = [("AIRSPY", 1), ("LTE", 2), ("PM3", 3), ("LORA", 4), ("WIFI_HUB", 5), ("FLIPPER", 6), ("BLE", 7)]
    usb = {f"DN{k}_{s}": f"USB_{n}_{q}" for n, k in ports for s, q in (("DP", "P"), ("DM", "N"))}
    hub = [u("USB2517", {"USBUP_DP": "USB_HUB_P", "USBUP_DM": "USB_HUB_N", "VBUS_DET": "HUB_VDET", "RESET_N": "HUB_RST_N", "XTAL1": "HUB_X1", "XTAL2": "HUB_X2", "RBIAS": "HUB_RBIAS", "TEST": "GND", "SCL/CFG_SEL0": "CFG0",
                         "HS_IND/CFG_SEL1": "CFG1", "CFG_SEL2": "+3V3", "SDA/NON_REM1": "NR1", "SUSP_IND/NON_REM0": "NR0", "VDD18": "HUB_1V8", "VDD18PLL": "HUB_1V8PLL", "VDD33CR": "+3V3", "VDD33": "+3V3", "VDD33PLL": "+3V3",
                         "VDDA33": "+3V3", "VSS": "GND", **usb}, ("PRTPWR", "OCS_N", "LED"), "USB2517I-JZX"),
           *xtal("24 MHz", "HUB_X1", "HUB_X2", "18p 50V", "Y1"), R_("1M", "HUB_X1", "HUB_X2"), R_("12k", "HUB_RBIAS", "GND", "1 %"), C_("1u 10V", "HUB_1V8"), C_("1u 10V", "HUB_1V8PLL"), R_("10k", "+3V3", "HUB_VDET"),
           R_("10k", "+3V3", "HUB_RST_N"), R_("100k", "CFG0", "GND"), R_("100k", "+3V3", "CFG1"), R_("100k", "NR1", "GND"), R_("100k", "+3V3", "NR0"), *decouple(8), C_("4u7 10V", "+3V3")]
    mux = [u("FSUSB42MUX", {"D+": "USB_WIFI_P", "D-": "USB_WIFI_N", "HSD1+": "USB_WIFI_HUB_P", "HSD1-": "USB_WIFI_HUB_N", "HSD2+": "USB_WIFI_LX_P", "HSD2-": "USB_WIFI_LX_N", "SEL": "WIFI_SEL", "~{OE}": "GND", "VCC": "+3V3", "GND": "GND"}),
           R_("100k", "WIFI_SEL", "GND"), C_("100n 50V", "+3V3")]
    supply = [u("TPS62933", {"VIN": "5V", "EN": "V3_EN", "SS": "V3_SS", "GND": "GND", "BST": "V3_BST", "SW": "V3_SW", "FB": "V3_FB"}, ("RT",)), C_("22u 10V", "5V"), C_("22u 10V", "+3V3")]
    req = ("LTE", "FRONT", "WIFI", "AIRSPY", "PM3", "HDG", "FLIPPER", "LORA", "BLE")          # bit order of firmware/dock/gen_config.py
    exp = [u("PCA9535PW", {"SCL": "I2C_SCL", "SDA": "I2C_SDA", "A0": "GND", "A1": "GND", "A2": "GND", "VCC": "+3V3", "GND": "GND", **{f"P{k // 8}{k % 8}": f"{n}_REQ" for k, n in enumerate(req)}, "P11": "WIFI_SEL"},
             ("~{INT}", "P12", "P13", "P14", "P15", "P16", "P17")), C_("100n 50V", "+3V3"), *[R_("100k", f"{n}_REQ", "GND") for n in req]]
    gates = [gate2("74LVC1G08", "SHED_N", "SILENCE_N", "BOTH_N"), *[gate2("74LVC1G08", f"{n}_REQ", w, f"{n}_ON") for n, w in
             (("LTE", "BOTH_N"), ("WIFI", "BOTH_N"), ("PM3", "BOTH_N"), ("FRONT", "SHED_N"), ("HDG", "SHED_N"), ("FLIPPER", "SILENCE_N"), ("LORA", "SILENCE_N"), ("BLE", "SILENCE_N"))],
             R_("100k", "SHED_N", "GND"), R_("100k", "SILENCE_N", "GND"), *decouple(5)]
    sw = []
    for n in ("LTE", "FRONT", "WIFI", "AIRSPY", "PM3", "FLIPPER", "LORA", "BLE"):
        out = "AIRSPY_RAW" if n == "AIRSPY" else f"5V_{n}"
        sw += [u("TPS25221" if n == "LTE" else "TPS2553", {"IN": "5V", "EN": "AIRSPY_REQ" if n == "AIRSPY" else f"{n}_ON", "ILIM": f"{n}_ILIM", "OUT": out, "GND": "GND"}, ("~{FAULT}",)),
               R_(LIMIT[n], f"{n}_ILIM", "GND"), C_("1u 10V", "5V"), C_("10u 10V", out)]
    hdg = [u("TPS2553", {"IN": "5V", "EN": "HDG_ON", "ILIM": "HDG_ILIM", "OUT": "5V_HDG", "GND": "GND"}, ("~{FAULT}",)), R_(LIMIT["HDG"], "HDG_ILIM", "GND"), C_("1u 10V", "5V"), C_("10u 10V", "5V_HDG")]
    fans = [u("EMC2303-1", {"SMDATA": "I2C_SDA", "SMCLK": "I2C_SCL", "ADDR_SEL": "FAN_ADDR", "CLK": "FAN_CLK", "~{ALERT}": "FAN_ALERT_N", "VDD": "+3V3", "GND": "GND", **{f"{q}{k}": f"{q}{k}" for q in ("PWM", "TACH") for k in (1, 2, 3)}}),
            R_("4k7", "+3V3", "FAN_ADDR", "address 0x2E"), R_("10k", "FAN_CLK", "GND"), R_("10k", "+3V3", "FAN_ALERT_N"), *[R_("10k", "+3V3", f"{q}{k}") for q in ("PWM", "TACH") for k in (1, 2, 3)], C_("100n 50V", "+3V3"),
            *[ic("FAN4", {"5V": "5V", "GND": "GND", "PWM": f"PWM{k}", "TACH": f"TACH{k}"}, f"{n} blower", f"J{10 + k}") for k, n in ((1, "front"), (2, "rear"), (3, "right"))], *decouple(3, "5V", "10u 10V")]
    names = [("Airspy HF+", "5V_AIRSPY"), ("LTE modem", "5V_LTE"), ("Proxmark3", "5V_PM3"), ("LoRa", "5V_LORA"), ("Wi-Fi", "5V_WIFI"), ("Flipper Zero", "5V_FLIPPER"), ("BLE dongle", "5V_BLE"), ("front end", "5V_FRONT"), ("heading jack", "5V_HDG")]
    hub.append(u("TLV803S", {"VDD": "+3V3", "~{RESET}": "HUB_RST_N", "GND": "GND"}))
    sheets = [("1_hub.kicad_sch", "1  Seven-port USB 2.0 hub and 3.3 V", [("Hub: ports 1 to 7 = Airspy, LTE, Proxmark3, LoRa, Wi-Fi, Flipper Zero, BLE. Default settings, power switches are not the hub's", hub),
                                                                       ("Wi-Fi's USB: to the Mac (SEL low) or to the Linux computer", mux), ("3.3 V. A converter, because a linear regulator would turn 0.8 W into heat", supply)]),
            ("2_switches.kicad_sch", "2  Port expander, wired-in shut-off, load switches", [("Port expander at I2C address 0x20: the dock's wishes", exp),
                ("SHED_N low: charger gone. SILENCE_N low: radio silence. Both act without software", gates), ("Load switches, each with a current limit that its cable's contacts stand: 0.8 A for two contacts, 2.3 A for the modem's six", sw), ("Heading jack: 0.44 A limit, for one contact", hdg),
                ("Filter in the Airspy's 5 V", [L_("4u7 2A 4x4x1.8", "AIRSPY_RAW", "5V_AIRSPY"), C_("22u 10V", "5V_AIRSPY")])]),
            ("3_fans_flexes.kicad_sch", "3  Blowers and flex connectors", [("Blower controller at I2C address 0x2E", fans),
                ("Flex connectors. Contacts as in docs/wiring_plan.md", [flex("J1", "Dock -> USB hub", 1), *[flex(f"J{k + 2}", f"Hub -> {n}", 0, v) for k, (n, v) in enumerate(names)]])])]
    # last, so that all other parts keep their numbers: the jack is in the wall, its cable goes outdoors to the antenna array, and its plug joins neighbouring contacts as it slides in
    hdg.append(u("SRV05-4", {"IO1": "HDG_TX", "IO2": "HDG_RX", "IO3": "5V_HDG", "VP": "5V", "VN": "GND"}, ("IO4",)))
    supply += [L_("4u7 2A 4x4x1.8", "V3_SW", "+3V3"), C_("100n 50V", "V3_BST", "V3_SW"), C_("10n 50V", "V3_SS"), C_("100n 50V", "5V", note="at VIN of the converter"), C_("22u 10V", "+3V3"), R_("100k", "5V", "V3_EN"), R_("31k6", "+3V3", "V3_FB"), R_("10k", "V3_FB", "GND")]
    return sheets


# ------------------------------------------------------------------ modem carrier
def modem_board():
    buck = [u("TPS62933", {"VIN": "5V", "EN": "BUCK_EN", "SS": "BUCK_SS", "GND": "GND", "BST": "BUCK_BST", "SW": "BUCK_SW", "FB": "BUCK_FB"}, ("RT",)), L_("3u3 3A 4x4x2", "BUCK_SW", "VBAT"), C_("100n 50V", "BUCK_BST", "BUCK_SW"),
            C_("10n 50V", "BUCK_SS"), R_("100k", "5V", "BUCK_EN"), R_("37k4", "VBAT", "BUCK_FB"), R_("10k", "BUCK_FB", "GND"), *decouple(2, "5V", "22u 10V"), C_("100n 50V", "5V"), *decouple(2, "VBAT", "22u 10V"), *decouple(2, "VBAT", "100u 6.3V")]
    modem = [u("EG25-G", {"VBAT_RF": "VBAT", "VBAT_BB": "VBAT", "PWRKEY": "PWRKEY", "USB_VBUS": "5V", "USB_DP": "USB_MODEM_P", "USB_DM": "USB_MODEM_N", "VDD_EXT": "MODEM_1V8", "TXD": "MODEM_TX", "RXD": "MODEM_RX", "USIM_VDD": "SIM_VDD",
                          "USIM_DATA": "SIM_DATA_M", "USIM_CLK": "SIM_CLK_M", "USIM_RST": "SIM_RST_M", "USIM_GND": "GND", "ANT_MAIN": "ANT_MAIN", "ANT_GNSS": "ANT_GNSS", "GND": "GND"}, ("RESET_N", "USB_BOOT")),
             R_("10k", "PWRKEY", "GND", "starts by itself with the supply"), *decouple(2, "VBAT"), *decouple(2, "VBAT", "33p 50V"), *decouple(2, "VBAT", "10p 50V"), C_("1u 10V", "MODEM_1V8")]
    sim = [u("SIM", {"VCC": "SIM_VDD", "RST": "SIM_RST", "CLK": "SIM_CLK", "I/O": "SIM_DATA", "GND": "GND", "SHELL": "GND"}, ("VPP",), "NANO SIM 7P H1.37", "J2"), *[R_("22", f"SIM_{q}_M", f"SIM_{q}") for q in ("DATA", "CLK", "RST")],
           *[C_("33p 50V", f"SIM_{q}") for q in ("DATA", "CLK", "RST")], C_("100n 50V", "SIM_VDD"), R_("15k", "SIM_VDD", "SIM_DATA"), u("SRV05-4", {"IO1": "SIM_DATA", "IO2": "SIM_CLK", "IO3": "SIM_RST", "VP": "SIM_VDD", "VN": "GND"}, ("IO4",))]
    rf = [ic("COAX", {"RF": "ANT_LTE", "GND": "GND"}, "LTE", "J3"), R_("0", "ANT_MAIN", "ANT_LTE", "room for a matching part"), ic("COAX", {"RF": "ANT_GNSS_J", "GND": "GND"}, "GNSS", "J4"), C_("100p 50V", "ANT_GNSS_J", "ANT_GNSS"),
          L_("56n", "GNSS_BIAS", "ANT_GNSS_J"), R_("10", "+3V3", "GNSS_BIAS"), C_("100n 50V", "GNSS_BIAS"), C_("100p 50V", "GNSS_BIAS")]
    hub = [u("USB2514B", {"USBDP_UP": "USB_LTE_P", "USBDM_UP": "USB_LTE_N", "VBUS_DET": "VDET", "RESET_N": "RST_N", "XTALIN": "X1", "XTALOUT": "X2", "RBIAS": "RBIAS", "CRFILT": "CR", "PLLFILT": "PLL", "SCL/CFG_SEL0": "CFG0", "HS_IND/CFG_SEL1": "CFG1",
                           "SDA/NON_REM1": "NR1", "SUSP_IND/NON_REM0": "NR0", "TEST": "GND", "VDDA33": "+3V3", "VDD33": "+3V3", "VSS": "GND", "USBDP_DN1": "USB_MODEM_P", "USBDM_DN1": "USB_MODEM_N", "USBDP_DN2": "USB_SER_P", "USBDM_DN2": "USB_SER_N",
                           "USBDP_DN3": "OFF3_P", "USBDM_DN3": "OFF3_N", "USBDP_DN4": "OFF4_P", "USBDM_DN4": "OFF4_N"},
             (*[f"PRTPWR{k}/BC_EN{k}" for k in (1, 2, 3, 4)], *[f"OCS_N{k}" for k in (1, 2, 3, 4)]), "USB2514BI-AEZG"),
           *xtal("24 MHz", "X1", "X2", "18p 50V", "Y1"), R_("1M", "X1", "X2"), R_("12k", "RBIAS", "GND", "1 %"), C_("1u 10V", "CR"), C_("1u 10V", "PLL"), R_("10k", "+3V3", "VDET"), R_("10k", "+3V3", "RST_N"),
           R_("100k", "CFG0", "GND"), R_("100k", "CFG1", "GND"), R_("10k", "+3V3", "NR0"), R_("100k", "NR1", "GND"), *[R_("10k", "+3V3", f"OFF{k}_{q}") for k in (3, 4) for q in "PN"], *decouple(6), C_("4u7 10V", "+3V3")]
    ser = [u("FT230XS", {"VCC": "5V", "VCCIO": "MODEM_1V8", "3V3OUT": "FT_3V3", "~{RESET}": "FT_3V3", "USBDP": "SER_FP", "USBDM": "SER_FN", "GND": "GND", "TXD": "MODEM_RX", "RXD": "MODEM_TX", "~{CTS}": "GND"}, ("~{RTS}", "CBUS0", "CBUS1", "CBUS2", "CBUS3")),
           R_("27", "USB_SER_P", "SER_FP"), R_("27", "USB_SER_N", "SER_FN"), C_("47p 50V", "SER_FP"), C_("47p 50V", "SER_FN"), C_("100n 50V", "FT_3V3"), C_("4u7 10V", "5V")]
    hub.append(u("TLV803S", {"VDD": "+3V3", "~{RESET}": "RST_N", "GND": "GND"}))
    sheets = [("1_modem.kicad_sch", "1  Modem, SIM, antennas, 3.8 V", [("3.8 V for the modem. Reference 0.8 V. 200 uF beside the modem carry its bursts", buck), ("Quectel EG25-G", modem), ("Nano SIM, protected against touch", sim), ("Antenna jacks; the GNSS patch gets 3.3 V over its coax", rf)]),
            ("2_usb.kicad_sch", "2  USB hub, serial bridge, 3.3 V", [("Port 1: modem. Port 2: serial bridge, which macOS has a driver for. Ports 3 and 4 off: data pins pulled to 3.3 V", hub), ("Serial bridge at the modem's 1.8 V", ser), ("3.3 V", ldo()), ("Flex from the hub board", [flex("J1", "Hub -> LTE modem", 1)])])]
    ser.append(C_("100n 50V", "MODEM_1V8", note="at VCCIO of the serial bridge"))          # last, so that all other parts keep their numbers
    return sheets


# ------------------------------------------------------------------ LoRa carrier
def lora_board():
    return [("1_lora.kicad_sch", "1  LoRa node", [("RAK4630: nRF52840 and SX1262", [
        u("RAK4630", {"VBUS": "5V", "USB-": "USB_LORA_N", "USB+": "USB_LORA_P", "VBAT_NRF": "+3V3", "VDD_NRF": "+3V3", "VBAT_SX": "+3V3", "VBAT_IO_SX": "+3V3", "RESET": "RST_N", "RF_LORA": "RF_LORA", "SWDCLK": "SWCLK", "SWDIO": "SWDIO", "GND": "GND"}),
        C_("4u7 10V", "5V"), *decouple(3), C_("10u 10V", "+3V3"), R_("10k", "+3V3", "RST_N"), C_("100n 50V", "RST_N"),
        ic("SWD", {"VCC": "+3V3", "SWDIO": "SWDIO", "SWCLK": "SWCLK", "NRST": "RST_N", "GND": "GND"}, "programming", "J3"), R_("0", "RF_LORA", "ANT_LORA", "room for a matching part"), ic("COAX", {"RF": "ANT_LORA", "GND": "GND"}, "LoRa", "J2")]),
        ("3.3 V", ldo()), ("Flex from the hub board", [flex("J1", "Hub -> LoRa", 1)])])]


# ------------------------------------------------------------------ Linux carrier
def linux_board():
    nets = {"GND": "GND", "5V": "5V", "GPIO_VREF": "+3V3", "3V3_OUT": "+3V3", "GPIO17": "LINUX_OFF_N", "GPIO15/RXD": "HDG_RXD", "GPIO14/TXD": "HDG_RX_M", "nRPIBOOT": "RPIBOOT_N", "USB2_N": "USB_LINUX_N", "USB2_P": "USB_LINUX_P", "USB3-0_DP": "USB_KRAKEN_LX_P",
            "USB3-0_DM": "USB_KRAKEN_LX_N", "USB3-1_DP": "USB_WIFI_LX_P", "USB3-1_DM": "USB_WIFI_LX_N"}
    con = [u(f"DF40-100-{k + 1}", {name: net for name, net in nets.items() if any(CM5.get(p) == name for p in range(100 * k + 1, 100 * k + 101))}, (), "DF40C-100DS", f"J{k + 2}") for k in (0, 1)]
    return [("1_linux.kicad_sch", "1  Carrier of the Raspberry Pi Compute Module 5", [("The two 100-contact connectors. Contacts marked open are not used", con),
        ("Supply, serial line to the heading unit, shut-down request, pads to write the eMMC", [*decouple(6, "5V", "10u 10V"), *decouple(4, "5V"), C_("10u 10V", "+3V3"), C_("100n 50V", "+3V3"), R_("1k", "HDG_RX_M", "HDG_RX"), ic("PADS2", {"A": "RPIBOOT_N", "B": "GND"}, "bridge to write the eMMC", "J4")]),
        ("Nothing may put a voltage on the module while it is off, or it may not start again: its own 3.3 V feeds this buffer and pull-up", [
            u("74LVC1G17", {"A": "HDG_TX", "Y": "HDG_RXD", "VCC": "+3V3", "GND": "GND"}), C_("100n 50V", "+3V3"), R_("10k", "+3V3", "LINUX_OFF_N")]),
        ("Flex from the dock", [flex("J1", "Dock -> Linux", 1)])])]


# ------------------------------------------------------------------ HackRF front end
def front_board():
    def sw4(rfc, a, b, c, d):
        return u("PE42442", {"RFC": rfc, "RF1": a, "RF2": b, "RF3": c, "RF4": d, "V1": "V1", "V2": "V2", "V3": "GND", "VSS_EXT": "GND", "VDD": "+3V3", "GND": "GND"})
    path = [ic("COAX", {"RF": "ANT", "GND": "GND"}, "antenna", "J2"), C_("100p 50V", "ANT", "ANT_AC"), sw4("ANT_AC", "SAW_IN", "HPF_IN", "STRAIGHT", "TX_LINE"), u("SAW", {"IN": "SAW_IN", "OUT": "SAW_OUT", "GND": "GND"}, (), "TA1090EC", "FL1"),
            u("LC_FILTER", {"IN": "HPF_IN", "OUT": "HPF_OUT", "GND": "GND"}, (), "HFCN-440+", "FL2"), sw4("RX_SEL", "SAW_OUT", "HPF_OUT", "STRAIGHT", "RX_TERM"), R_("49R9", "RX_TERM", "GND"), *decouple(2), *decouple(2, "+3V3", "100p 50V")]
    amp = [C_("100p 50V", "RX_SEL", "LNA_IN"), L_("47n", "LNA_IN", "GND"), u("TSS2-53LNB", {"RF-IN": "LNA_IN", "VEN": "LNA_ON", "VCTRL": "LNA_CTL", "VDD": "LNA_VDD", "RF-OUT": "LNA_OUT", "GND": "GND"}, (), "TSS2-53LNB+"), R_("3k92", "LNA_ON", "LNA_CTL"),
           L_("56n", "5V", "LNA_VDD"), C_("100n 50V", "LNA_VDD"), C_("10p 50V", "LNA_VDD"), C_("100n 50V", "5V"), C_("10u 10V", "5V"), C_("100p 50V", "LNA_OUT", "LIM_IN"), u("SKY16602", {"IN": "LIM_IN", "OUT": "GUARDED", "GND": "GND"}, (), "SKY16602-632LF")]
    guard = [R_("100", "GUARDED", "TAP"), C_("100p 50V", "TAP", "DET_IN"), u("ADL5904", {"RFIN": "DET_IN", "VIN-": "TRIP_REF", "RST": "GUARD_RST", "ENBL": "+3V3", "VPOS": "+3V3", "DECL": "DET_DECL", "CRMS": "DET_CRMS", "Q": "TRIPPED", "VRMS": "DET_RMS", "GND": "GND"}, ("~{Q}", "VCAL")),
             R_("10k", "+3V3", "TRIP_REF"), R_("150", "TRIP_REF", "GND", "49 mV"), C_("100n 50V", "TRIP_REF"), R_("4R02", "DET_DECL", "DECL_C"), C_("100n 50V", "DECL_C"), C_("100n 50V", "DET_CRMS", "DET_DECL"), C_("10n 50V", "DET_RMS"), *decouple(2),
             R_("100k", "TRIPPED", "REARM"), C_("10n 50V", "REARM"), u("74LVC1G17", {"A": "REARM", "Y": "GUARD_RST", "VCC": "+3V3", "GND": "GND"}), gate2("74LVC1G32", "TRIPPED", "GUARD_RST", "BLOCK"), gate2("74LVC1G02", "TRIPPED", "GUARD_RST", "BLOCK_N")]
    out = [C_("100p 50V", "PAD_D", "HMC_RX"), C_("100p 50V", "TX_LINE", "HMC_TX"), u("HMC849A", {"RFC": "HMC_C", "VCTL": "TX_ON", "EN": "BLOCK", "VDD": "+3V3", "RF1": "HMC_TX", "RF2": "HMC_RX", "GND": "GND"}), C_("100p 50V", "HMC_C", "RADIO"),
           ic("COAX", {"RF": "RADIO", "GND": "GND"}, "HackRF radio", "J3"), C_("100n 50V", "+3V3")]
    press = [ic("SPRING", {"GND": "GND"}, "S7101-42R", f"E{k + 1}") for k in range(2)]
    logic = [u("TCA9534A", {"SCL": "SCL_FE", "SDA": "SDA_FE", "A0": "GND", "A1": "GND", "A2": "GND", "VCC": "+3V3", "GND": "GND", "P0": "AMP", "P1": "F1", "P2": "F2", "P3": "TX"}, ("~{INT}", "P4", "P5", "P6", "P7")), *[R_("100k", n, "GND") for n in ("AMP", "F1", "F2", "TX")],
             u("74AHCT1G08", {"A": "AMP", "B": "BLOCK_N", "4": "LNA_ON", "VCC": "5V", "GND": "GND"}), gate2("74LVC1G08", "TX", "SILENCE_N", "TX_ON"), gate2("74LVC1G02", "F1", "TX_ON", "V1"), gate2("74LVC1G02", "F2", "TX_ON", "V2"), R_("100k", "SILENCE_N", "GND"), *decouple(3), C_("100n 50V", "5V")]
    iso = [x for q in ("SCL", "SDA") for x in (u("BSS138", {"G": "+3V3", "D": f"I2C_{q}", "S": f"{q}_FE"}), R_("10k", "+3V3", f"{q}_FE"))]
    sheets = [("1_rf.kicad_sch", "1  Signal path", [("Antenna switch, filters, second switch. V2 V1 = 01: 1090 MHz filter, 10: high-pass, 11: straight, 00: transmit line", path), ("Amplifier with bypass, limiter", amp), ("Last switch: receive (VCTL low) or transmit line; EN high opens it", out), ("Springs against the top plate: they hold the board on its pocket, which is its shield", press)]),
            ("2_control.kicad_sch", "2  Guard, logic, supply", [("Guard: trips at about -10 dBm (-7 at worst) on the line, opens the last switch and bypasses the amplifier, arms itself again after about 1 ms", guard),
                ("Port expander at 0x38: P0 amplifier, P1 and P2 path (0 0 = straight), P3 transmit path, which radio silence blocks by wire", logic), ("Lets go of the shared I2C bus while this board is off, or it would hold down the blowers' and the switches' bus", iso), ("3.3 V", ldo()), ("Flex from the hub board", [flex("J1", "Hub -> front end", 1)])])]
    # until the last switch has opened (0.16 us) two pairs of Schottky diodes hold what the limiter lets through; a pad of 3 dB behind each (limiter.py)
    pair = lambda n: [part("D", "BAT15-02EL", {"1": a, "2": b}) for a, b in (("GND", n), (n, "GND"))]
    hold = [*pair("GUARDED"), R_("8R66", "GUARDED", "PAD_A"), R_("143", "PAD_A", "GND"), R_("8R66", "PAD_A", "PAD_B"), *pair("PAD_B"), R_("8R66", "PAD_B", "PAD_C"), R_("143", "PAD_C", "GND"), R_("8R66", "PAD_C", "PAD_D")]
    path.append(R_("100k", "ANT", "GND", "leads away what wind and dry air charge an antenna with: without it the first capacitor would break down"))
    sheets[0][2].insert(2, ("Holds the HackRF near its -5 dBm in the 0.16 us before the last switch opens", hold))          # last, so that all other parts keep their numbers
    return sheets


# ------------------------------------------------------------------ Flipper Zero circuits
def flipper_board():
    used = {"PA1": "CC_G0", "PA2": "NFC_IRQ", "PA5": "R_SCK", "PA15": "RFID_CARRIER", "PB2": "RFID_OE_N", "PB4": "R_MISO", "PB5": "R_MOSI", "PB13": "RFID_OUT", "PB15": "D_MOSI", "PC2": "D_MISO", "PC3": "RFID_MOD", "PC4": "RF_SW_0", "PC5": "RFID_IN",
            "PC10": "SD_CD_N", "PC12": "SD_CS_N", "PD0": "CC_CS_N", "PD1": "D_SCK", "PE4": "NFC_CS_N"}
    v = "+3V3"
    mcu = [u("STM32WB55RG", {"NRST": "RST_N", "PH3/BOOT0": "BOOT0", "OSC_IN": "HSE_I", "OSC_OUT": "HSE_O", "PC14/OSC32_IN": "LSE_I", "PC15/OSC32_OUT": "LSE_O", "PA13/SWDIO": "SWDIO", "PA14/SWCLK": "SWCLK", "PA11/USB_DM": "USB_FLIPPER_N", "PA12/USB_DP": "USB_FLIPPER_P", "RF1": "BLE_TERM",
                                 "VLXSMPS": "SMPS_LX", "VFBSMPS": "SMPS_FB", **{q: v for q in ("VBAT", "VDDA", "VREF+", "VDD", "VDDRF", "VDDUSB", "VDDSMPS")}, **{q: "GND" for q in ("VSSSMPS", "VSSRF", "VSS")}, **used}, [q for _, q, _ in WB_R if q not in used], "STM32WB55RGV6"),
           ic("XTAL", {"XIN": "HSE_I", "XOUT": "HSE_O", "GND": "GND"}, "32 MHz", "Y1"), u("XTAL2", {"A": "LSE_I", "B": "LSE_O"}, (), "32.768 kHz", "Y2"), C_("10p 50V", "LSE_I"), C_("10p 50V", "LSE_O"), R_("49R9", "BLE_TERM", "GND", "Bluetooth is not brought out"), R_("10k", "BOOT0", "GND"), C_("100n 50V", "RST_N"),
           L_("10u 0.25A", "SMPS_LX", "SMPS_FB"), C_("4u7 10V", "SMPS_FB"), *decouple(9), *decouple(2, v, "4u7 10V"), ic("SWD", {"VCC": v, "SWDIO": "SWDIO", "SWCLK": "SWCLK", "NRST": "RST_N", "GND": "GND"}, "programming", "J5")]
    sd = [u("MICROSD", {"DAT3/CD": "SD_CS_N", "CMD": "D_MOSI", "CLK": "D_SCK", "DAT0": "D_MISO", "VDD": v, "VSS": "GND", "DAT2": "SD_D2", "DAT1": "SD_D1", "SHELL": "GND"}, (), "TF-01A", "J4"), *[R_("47k5", v, n) for n in ("SD_CS_N", "SD_D1", "SD_D2", "D_MISO")], R_("10k", "SD_CD_N", "GND", "card always there"),
          C_("100n 50V", v), C_("10u 10V", v)]
    sub = [u("CC1101", {"SCLK": "R_SCK", "SI": "R_MOSI", "SO/GDO1": "R_MISO", "~{CS}": "CC_CS_N", "GDO0": "CC_G0", "GDO2": "RF_SW_1", "XOSC_Q1": "CC_X1", "XOSC_Q2": "CC_X2", "RBIAS": "CC_RB", "DCOUPL": "CC_DC", "RF_P": "CC_P", "RF_N": "CC_N", "DVDD": v, "AVDD": v, "DGUARD": v, "GND": "GND", "PAD": "GND"}),
           *xtal("26 MHz", "CC_X1", "CC_X2", "15p 50V", "Y3"), R_("56k", "CC_RB", "GND"), C_("100n 50V", "CC_DC"), *decouple(4), *decouple(2, v, "220p 50V"), R_("10k", v, "CC_CS_N"), C_("100p 50V", "BAL_DC"),
           u("BALUN", {"UNBAL": "SUB_RF", "DC/RF GND": "BAL_DC", "GND": "GND", "BAL1": "CC_P", "BAL2": "CC_N"}, (), "HHM1591A2", "T1")]
    pe = lambda c, a, b, d, e: u("PE42442", {"RFC": c, "RF1": a, "RF2": b, "RF3": d, "RF4": e, "V1": "RF_SW_0", "V2": "RF_SW_1", "V3": "GND", "VSS_EXT": "GND", "VDD": v, "GND": "GND"})
    filt = [C_("100p 50V", "SUB_RF", "SUB_C"), pe("SUB_C", "F315_I", "F433_I", "F868_I", "SUB_T1"), *[u("LC_FILTER", {"IN": f"F{f}_I", "OUT": f"F{f}_O", "GND": "GND"}, (), n, f"FL{k}") for k, (f, n) in enumerate(((315, "LFCN-320+"), (433, "LFCN-490+"), (868, "LFCN-1000+")), 1)],
            pe("SUB_A", "F315_O", "F433_O", "F868_O", "SUB_T2"), R_("49R9", "SUB_T1", "GND"), R_("49R9", "SUB_T2", "GND"), C_("100p 50V", "SUB_A", "SUB_ANT"), ic("COAX", {"RF": "SUB_ANT", "GND": "GND"}, "Sub-GHz antenna", "J2"), R_("100k", "RF_SW_0", "GND"), *decouple(2)]
    reg = lambda n: [C_("2u2 10V", n), C_("10n 50V", n)]
    nfc = [u("ST25R3916B", {"SCLK": "R_SCK", "MOSI": "R_MOSI", "MISO": "R_MISO", "BSS": "NFC_CS_N", "IRQ": "NFC_IRQ_C", "I2C_EN": "GND", "XTI": "NFC_X1", "XTO": "NFC_X2", "VDD_IO": v, "VDD": v, "VDD_TX": v, "VDD_RF": "NFC_DR", "VDD_DR": "NFC_DR", "VDD_AM": "NFC_AM", "VDD_A": "NFC_A", "VDD_D": "NFC_D",
                            "AGDC": "NFC_AG", "RFO1": "RFO1", "RFO2": "RFO2", "RFI1": "RFI1", "RFI2": "RFI2", **{q: "GND" for q in ("GND_D", "GND_DR1", "GND_DR2", "VSS", "GND_A", "PAD")}, "AAT_A": "AAT_A", "AAT_B": "AAT_B"}, ("MCU_CLK", "EXT_LM", "TAD1", "TAD2")),
           *xtal("27.12 MHz", "NFC_X1", "NFC_X2", "18p 50V", "Y4"), R_("1k", "NFC_IRQ_C", "NFC_IRQ"), R_("10k", v, "NFC_CS_N"), *reg(v), *reg("NFC_DR"), *reg("NFC_AM"), *reg("NFC_A"), *reg("NFC_D"), C_("1u 10V", "NFC_AG"), C_("10n 50V", "NFC_AG"), C_("100n 50V", v)]
    match = []
    vary = lambda a, b, t: u("LXRW19V330", {"Vt": t, "GND": "GND", "PORT1": a, "PORT2": b}, (), "LXRW19V330-050")
    for k in (1, 2):
        c = "AB"[k - 1]
        match += [L_("470n 0.5A", f"RFO{k}", f"EMC{k}"), C_("160p 1% 50V", f"EMC{k}"), C_("24p 1% 50V", f"EMC{k}", f"TUNE_{c}", "series"), C_("180p 1% 50V", f"TUNE_{c}", note="parallel"), *trim((("47p 50V", True), ("22p 50V", False)), f"TUNE_{c}", "GND", f"N{c}"), R_("1R5 0.5W", f"TUNE_{c}", f"HF_{c}", "damps the coil"),
                  C_("10p 50V", f"TUNE_{c}", f"RFI{k}"), C_("100p 50V", f"RFI{k}"), vary(f"EMC{k}", f"TUNE_{c}", "TUNE_S"), vary(f"TUNE_{c}", "GND", "TUNE_P"), vary(f"TUNE_{c}", "GND", "TUNE_P")]
    for a, t in (("AAT_A", "TUNE_S"), ("AAT_B", "TUNE_P")):
        match += [R_("10k", a, t), R_("200k", t, "GND"), C_("10n 50V", t)]
    drive = [u("74LVC8T245", {"VCCA": v, "VCCB": "5V", "DIR": v, "~{OE}": "RFID_OE_N", **{f"A{k}": "RFID_OUT" for k in range(1, 9)}, **{f"B{k}": f"LF_D{k}" for k in range(1, 9)}, "GND": "GND"}), *[R_("200", f"LF_D{k}", "LF_DRV") for k in range(1, 9)],
             *[C_("10n C0G 50V", "LF_DRV", "LF_A") for _ in range(2)], *trim((("10n C0G 50V", True), ("10n C0G 50V", False), ("4n7 C0G 50V", False), ("2n2 C0G 50V", True), ("1n C0G 50V", True), ("1n C0G 50V", False)), "LF_DRV", "LF_A", "LT"), R_("0", "LF_B", "GND"), R_("10k", v, "RFID_OE_N"), R_("100k", "RFID_OUT", "GND"), C_("100n 50V", v), C_("100n 50V", "5V"), C_("10u 10V", "5V")]
    rx = [D_("LF_A", "LF_ENV"), R_("10k", "LF_ENV", "GND"), C_("1n 50V", "LF_ENV"), C_("47n 50V", "LF_ENV", "HP1"), R_("10k", "HP1", "AN1"), R_("100k", "AN1", "AO1"), C_("47p 50V", "AN1", "AO1"), C_("47n 50V", "AO1", "HP2"), R_("10k", "HP2", "AN2"), R_("100k", "AN2", "RFID_IN"), C_("47p 50V", "AN2", "RFID_IN"),
          u("TLV9002", {"IN1+": "VMID", "IN1-": "AN1", "OUT1": "AO1", "IN2+": "VMID", "IN2-": "AN2", "OUT2": "RFID_IN", "V+": v, "V-": "GND"}), R_("17k4", v, "VMID"), R_("10k", "VMID", "GND", "1.2 V, the comparator's own reference"), C_("1u 10V", "VMID"), C_("100n 50V", v)]
    emu = [u("AO3400A", {"G": "RFID_OE_N", "D": "LF_DRV", "S": "GND"}, (), None, "Q2"), part("D", "SMF24CA", {"1": "LF_A", "2": "LF_B"}, "D4", "two-way, holds a strong reader's field"), D_("LF_A", "MOD_D"), R_("100", "MOD_D", "MOD_R"), u("2N7002K", {"G": "RFID_MOD", "D": "MOD_R", "S": "GND"}, (), None, "Q1"), R_("100k", "RFID_MOD", "GND"), R_("100k", "LF_A", "RFID_CARRIER"), u("BAT54S", {"A": "GND", "K": v, "COM": "RFID_CARRIER"}, (), None, "D3")]
    pads = [ic("PADS4", {"LF_A": "LF_A", "LF_B": "LF_B", "HF_A": "HF_A", "HF_B": "HF_B"}, "coil board", "J3")]
    sheets = [("1_mcu.kicad_sch", "1  Processor, card, supply", [("STM32WB55RG with 1 MB, pins as in the Flipper Zero's open firmware where that has them", mcu), ("Memory card", sd), ("3.3 V. The small regulator of the other boards would reach 150 degrees while the NFC chip sends", ldo(kind="TLV1117LV33")), ("Flex from the hub board", [flex("J1", "Hub -> Flipper Zero", 1)])]),
            ("2_subghz.kicad_sch", "2  Sub-GHz radio", [("CC1101 and balun. The balun's DC pin only sees a capacitor, so both radio pins rest at the same voltage", sub), ("Band filters. RF_SW_1 RF_SW_0 = 01: 315 MHz, 10: 433 MHz, 11: 868 and 915 MHz, 00: off", filt)]),
            ("3_nfc.kicad_sch", "3  NFC, 13.56 MHz", [("ST25R3916B at 3.3 V", nfc), ("Filter and matching: 24 ohm for a coil of 0.75 to 0.83 uH. The chip turns the two tuning voltages (AAT_A, AAT_B) until it fits; the dividers keep them below 3.2 V", match)]),
            ("4_lf.kicad_sch", "4  125 kHz reader and emulation", [("Driver: eight outputs share the coil's current; RFID_OE_N high lets go of it for emulation. Close or open the bridges for the most voltage at LF_A", drive), ("Receiver: envelope, two stages of ten times, 0.3 to 34 kHz; the processor's own comparator follows", rx),
                ("Emulation: Q2 puts the capacitors across the coil, so that it resonates with the reader. RFID_MOD loads it, RFID_CARRIER hears the reader's clock", emu), ("Coil wires", pads)])]
    filt.append(R_("100k", "SUB_ANT", "GND", "leads the antenna's static charge away"))          # last, so that all other parts keep their numbers
    return sheets


# ------------------------------------------------------------------ coils
def coil_board():
    pm = [ic("COILS", {"LF_A": "LF_RAW", "LF_B": "GND", "HF_A": "HF_A", "HF_B": "GND"}, "Proxmark3 coil board", "AE1"), ic("PADS4", {"LF_A": "LF_RAW", "LF_B": "GND", "HF_A": "HF_A", "HF_B": "GND"}, "wires from the coil board", "J1"),
          ic("PADS6", {"LF_GND": "GND", "LF_RAW": "LF_RAW", "LF_PWR": "LF_PWR", "HF_PWR": "HF_PWR", "HF_RAW": "HF_RAW", "HF_GND": "GND"}, "wires to the RDV4's antenna pads", "J3")]
    low = [R_("10R 0.75W", "LF_PWR", "LF_S", "damps, and limits the driver's current"), C_("6n8 C0G 250V", "LF_S", "LF_RAW"), C_("1n5 C0G 100V", "LF_S", "LF_RAW"),
           *trim((("1n5 C0G 100V", True), ("1n5 C0G 100V", False), ("1n5 C0G 100V", False), ("820p C0G 100V", False), ("390p C0G 100V", True)), "LF_S", "LF_RAW", "LT")]
    high = [R_("3R3 0.75W", "HF_RAW", "HF_A", "damps the coil"), C_("39p C0G 100V", "HF_PWR", "HF_RAW"),
            *trim((("27p C0G 100V", True), ("18p C0G 100V", False), ("18p C0G 100V", False), ("10p C0G 100V", True), ("4p7 C0G 100V", False), ("2p2 C0G 100V", False)), "HF_RAW", "GND", "HT")]
    fl = [ic("COILS", {"LF_A": "FL_LF_A", "LF_B": "FL_LF_B", "HF_A": "FL_HF_A", "HF_B": "FL_HF_B"}, "Flipper Zero coil board", "AE2"), ic("PADS4", {"LF_A": "FL_LF_A", "LF_B": "FL_LF_B", "HF_A": "FL_HF_A", "HF_B": "FL_HF_B"}, "Flipper Zero board", "J2")]
    return [("1_coils.kicad_sch", "1  RFID coils and the Proxmark3's tuning tab", [("Proxmark3: a tab in place of the RDV4's own antenna board, with the same six connections", pm), ("125 kHz: capacitors in series with the coil. Close or open the bridges for the most volts in the Proxmark3's own tuning test (hw tune)", low),
        ("13.56 MHz: 39 pF from the driver, the rest across the coil. Tune the same way", high), ("Flipper Zero: tuned on the Flipper Zero board (sheets 3 and 4 there)", fl)])]


_rect = lambda start: next(b["rect"] for b in PLAN if b["name"].startswith(start))
_size = lambda r: (r[2] - r[0], r[3] - r[1])
# folder: (title, sheets, rails without a driver, plan size in mm, height left for parts in mm, how the power flows)
ALL = {
    "usb_hub": ("USB hub board", hub_board, ["GND", "5V", "+3V3"], _size(_rect("USB 2.0 hub")), 4.2, "5 V from the dock -> eight load switches and one current limiter -> the boards. The dock commands them over I2C; SHED_N and SILENCE_N open them by wire."),
    "modem": ("Modem carrier", modem_board, ["GND", "5V", "VBAT"], _size(_rect("LTE + GNSS")), 4.2, "5 V from the hub board -> 3.8 V converter -> modem; 3.3 V for the USB hub and the GNSS antenna."),
    "lora": ("LoRa carrier", lora_board, ["GND", "5V"], _size(_rect("LoRa node")), 4.2, "5 V from the hub board -> 3.3 V -> module."),
    "linux": ("Linux carrier", linux_board, ["GND", "5V"], _size(LINUX["rect"]), LINUX["stack"] - .3, "5 V from the dock feeds the module, which makes its own 3.3 V. All three USB lines go to the dock."),
    "front_end": ("HackRF front end", front_board, ["GND", "5V", "LNA_VDD"], _size(_rect("HackRF front end")), 4.2, "Receive: antenna -> filter -> amplifier -> limiter -> guard -> HackRF. Transmit: past all of them, only if the dock asks and radio silence is off."),
    "flipper": ("Flipper Zero circuits", flipper_board, ["GND", "5V"], _size(_rect("Flipper Zero")), 4.2, "5 V from the hub board -> 3.3 V. One processor, three radios: Sub-GHz, NFC, 125 kHz."),
    "coils": ("RFID coils", coil_board, ["GND"], (18.0, 12.5), 2.6, "The coils lie in the base plate's windows under their ferrite."),
}
# room each part takes on the board with the gap around it (mm), and its height
ROOM = {"R": (1.8, 1.0, .4), "C": (1.8, 1.0, .55), "D": (3.2, 1.8, 1.0), "USB2517": (10, 10, .9), "PCA9535PW": (7, 8.4, 1.2), "TCA9534A": (7, 5.6, 1.2), "TPS25221": (3.4, 3.4, 1.45), "TLV803S": (3.4, 3.0, 1.1), "TPS2553": (3.4, 3.4, 1.45), "EMC2303-1": (4.8, 4.8, .9),
        "TLV1117LV33": (7.4, 7.0, 1.8), "AP2112K-3.3": (3.4, 3.4, 1.45), "XTAL": (3.8, 3.1, .8), "XTAL2": (3.8, 2.1, .9), "FSUSB42MUX": (5.4, 3.5, 1.1), "TPS62933": (2.4, 2.4, .6), "EG25-G": (30, 33, 2.4), "SIM": (13, 13.5, 1.5), "SRV05-4": (3.4, 3.4, 1.45),
        "USB2514B": (6.8, 6.8, .9), "FT230XS": (5.4, 6.6, 1.75), "RAK4630": (24, 16, 3.0), "PE42442": (4.6, 4.6, .9), "LC_FILTER": (3.8, 2.2, 1.0), "SAW": (3.5, 3.5, 1.3), "TSS2-53LNB": (2.5, 2.5, .9), "SKY16602": (2.7, 2.7, .8), "HMC849A": (4.6, 4.6, .9),
        "ADL5904": (3.6, 3.6, .8), "STM32WB55RG": (8.8, 8.8, 1.0), "CC1101": (4.6, 4.6, .9), "BALUN": (2.6, 1.8, 1.05), "ST25R3916B": (5.6, 5.6, 1.0), "74LVC8T245": (7, 8.4, 1.2), "TLV9002": (3.6, 5.4, 1.1), "BAT54S": (3.4, 3.0, 1.1), "2N7002K": (3.4, 3.0, 1.1), "BSS138": (3.4, 3.0, 1.1),
        "MICROSD": (15.0, 15.5, 1.85), "COAX": (3.0, 3.0, 1.3), "FAN4": (7, 5, 1.55), "SWD": (6.5, 1.8, .1), "PADS4": (6, 2.2, .1), "PADS6": (9, 2.2, .1), "PADS2": (2.7, 1.7, .1), "LXRW19V330": (1.9, 1.5, .6), "SPRING": (4.6, 3.1, 3.0), "AO3400A": (3.4, 3.0, 1.1), "COILS": (0, 0, 0)}
ROOM |= {k: (2.6, 2.6, 1.1) for k in ("74LVC1G08", "74LVC1G02", "74LVC1G32", "74LVC1G17", "74AHCT1G08")}
VALUE_ROOM = {"10u 10V": (2.3, 1.5, .9), "22u 10V": (2.8, 2.0, 1.4), "100u 6.3V": (4.4, 3.4, 2.1), "4u7 2A 4x4x1.8": (4.6, 4.6, 1.8), "3u3 3A 4x4x2": (4.6, 4.6, 2.0), "470n 0.5A": (2.3, 1.5, 1.0), "10u 0.25A": (2.8, 2.0, 1.4), "BAT15-02EL": (1.8, 1.0, .4), "SMF24CA": (4.6, 2.3, 1.1), "1R5 0.5W": (2.8, 1.8, .6), "10R 0.75W": (4.2, 2.2, .7), "3R3 0.75W": (4.2, 2.2, .7), "6n8 C0G 250V": (2.8, 1.8, 1.4),
              **{f"{v} C0G 100V": (2.4, 1.3, .9) for v in HV}}
FILL_MAX = 0.75        # parts with their gaps may cover this much of one side beside a module, with parts on both faces; the rest is for traces and vias


def room(p):
    if p["kind"].startswith("FH34SRJ"):
        n = int(p["kind"].split("-")[1][:-1])
        return .5 * (n - 1) + 4.0, 5.0, 1.0
    if p["kind"].startswith("DF40"):
        return 22.9, 4.0, 0.0          # its height is the gap to the module
    return VALUE_ROOM.get(p["value"]) or ROOM.get(p["kind"]) or ROOM["R"]


RATING = {"USB2517": 3.6, "PCA9535PW": 5.5, "TCA9534A": 5.5, "TPS25221": 6, "TLV803S": 6, "TPS2553": 6.5, "EMC2303-1": 3.6, "TLV1117LV33": 5.5, "TPS62933": 30, "RAK4630": 5.5, "PE42442": 5.5, "TSS2-53LNB": 5.5, "HMC849A": 5.5, "ADL5904": 3.6, "STM32WB55RG": 3.6, "CC1101": 3.6,
          "ST25R3916B": 5.5, "TLV9002": 5.5, "74LVC1G02": 5.5, "74LVC1G32": 5.5, "74LVC1G17": 5.5, "74AHCT1G08": 5.5, "74LVC8T245": 5.5}


def rules(name, parts):
    """What the rest of the sled counts on."""
    bad, by = [], defaultdict(list)
    for p in parts:
        by[p["kind"]].append(p)
    has = lambda kind, **nets: any(all(p["nets"].get(k[1:] if k[0] == "p" else k) == v for k, v in nets.items()) for p in by[kind])
    ohm = lambda s: float(re.sub(r"[kRM]", ".", s.split()[0])) * (1e3 if "k" in s else 1e6 if "M" in s else 1)
    r_between = lambda a, b: [ohm(p["value"]) for p in by["R"] if set(p["nets"].values()) == {a, b}]
    farad = lambda s: (lambda v: float(re.sub("[pnu]", ".", v)) * {"p": 1e-12, "n": 1e-9, "u": 1e-6}[re.search("[pnu]", v)[0]])(s.split()[0])

    def bank(coil, which, a, b, hertz, most, more=0.0, stray=(0.0, 0.0)):
        """Do the bridges reach the resonance whatever the coil's and the capacitors' tolerances?"""
        steps = [farad(p["value"]) for p in by["C"] if a in p["nets"].values() and any(set(q["nets"].values()) == {next(n for n in p["nets"].values() if n != a), b} for q in by["PADS2"])]
        fixed = sum(farad(p["value"]) for p in by["C"] if set(p["nets"].values()) == {a, b})
        off = K.tuned(coil, which, K.sums(fixed + more, steps), hertz, stray)
        if off > most:
            bad.append(f"{coil}, {which} coil: the bridges leave it up to {off:.1%} off its frequency, {most:.1%} is the limit")
    for board, net in (("front_end", "ANT"), ("flipper", "SUB_ANT")):
        if name == board and not any(1e4 <= q <= 1e6 for q in r_between(net, "GND")):
            bad.append(f"{net}: nothing leads an antenna's static charge away")
    if name == "usb_hub":
        if not any({"HDG_TX", "HDG_RX", "5V_HDG"} <= set(p["nets"].values()) for p in by["SRV05-4"]):
            bad.append("the heading jack's contacts lead outdoors without protection")
        for n, wires in {"LTE": 2, "WIFI": 2, "PM3": 2, "FRONT": 1, "HDG": 1, "FLIPPER": 1, "LORA": 1, "BLE": 1}.items():
            w = {2: "BOTH_N"}.get(wires, "SHED_N" if n in ("FRONT", "HDG") else "SILENCE_N")
            if not has("74LVC1G08", p1=f"{n}_REQ", p2=w, p4=f"{n}_ON"):
                bad.append(f"{n} does not go off by wire with {w}")
        sys.path.append(str(HERE.parents[1] / "firmware/dock"))
        import gen_config as G
        short = {"LTE": "LTE", "FRONT": "HACKRF_FRONT", "WIFI": "WI_FI", "AIRSPY": "AIRSPY", "PM3": "PROXMARK3", "HDG": "TRUE_HEADING", "FLIPPER": "FLIPPER", "LORA": "LORA", "BLE": "BLE"}
        pins = {name_: next(p for p in by["PCA9535PW"])["nets"].get(n) for n, name_, _ in SYM["PCA9535PW"]["right"]}
        for k, board in enumerate(G.HUB_SWITCHES):
            if not G.SHORT[board].startswith(short.get(pins[f"P{k // 8}{k % 8}"][:-4], "?")):
                bad.append(f"port expander bit {k} switches {pins[f'P{k // 8}{k % 8}']}, the firmware means {board}")
        if pins[f"P{G.WIFI_SEL // 8}{G.WIFI_SEL % 8}"] != "WIFI_SEL" or G.HUB != dict(expander=0x20, fans=0x2E, front_end=0x38):
            bad.append("the firmware uses another Wi-Fi switch bit or other I2C addresses than the diagrams")
        silent = {G.SHORT[b] for b in G.L.SILENCED}
        wired = {q for q in silent if any(q.startswith(short[n]) for n, w in (("LTE", 1), ("WIFI", 1), ("PM3", 1), ("FLIPPER", 1), ("LORA", 1), ("BLE", 1)))}
        if silent != wired:
            bad.append(f"radio silence does not reach {silent - wired} by wire")
        for n, cable in {"LTE": "LTE modem", "FRONT": "front end", "WIFI": "Wi-Fi", "AIRSPY": "Airspy HF+", "PM3": "Proxmark3", "FLIPPER": "Flipper Zero", "LORA": "LoRa", "BLE": "BLE dongle", "HDG": "heading jack"}.items():
            sw = next((p for k in ("TPS2553", "TPS25221") for p in by[k] if p["nets"]["5"] == f"{n}_ILIM"), None)          # what each cable's switch lets through at most, and its contacts stand
            if not sw:
                bad.append(f"the cable to {cable} has no current limit")
                continue
            k, amps = r_between(f"{n}_ILIM", "GND")[0] / 1e3, next(r[2] for r in FFC_ROUTES if r[0] == f"Hub -> {cable}") * FFC["contact_a"]
            low, high = (25.05 / k ** 1.017, 23.2 / k ** .94) if sw["kind"] == "TPS2553" else (51.0 / k, 58.0 / k)               # curves through the data sheets' tables
            if high > amps:
                bad.append(f"the switch to {cable} lets {high:.2f} A through, its contacts stand {amps:.1f} A")
            if low < PEAK_A[n]:
                bad.append(f"the switch to {cable} may limit at {low:.2f} A, the board behind it takes {PEAK_A[n]:.2f} A")
        if r_between("+3V3", "FAN_ADDR") != [4700.0]:
            bad.append("the blower controller's address resistor is not 4.7 kohm (0x2E)")
    for fb, v, low, high in (("V3_FB", "+3V3", 3.23, 3.42),):
        if any(fb in p["nets"].values() for p in parts):
            top, bot = r_between(v, fb)[0], r_between(fb, "GND")[0]
            if not low <= .8 * (1 + top / bot) <= high:
                bad.append(f"{v} becomes {.8 * (1 + top / bot):.2f} V")
    if name == "modem":
        top, low = r_between("VBAT", "BUCK_FB")[0], r_between("BUCK_FB", "GND")[0]
        if not 3.7 <= .8 * (1 + top / low) <= 3.9:
            bad.append(f"the modem gets {.8 * (1 + top / low):.2f} V, not 3.8 V")
    if name == "front_end":
        if not has("74LVC1G08", p2="SILENCE_N", p4="TX_ON"):
            bad.append("radio silence does not block the transmit path")
        if any(p["nets"].get("14") == "I2C_SCL" or p["nets"].get("15") == "I2C_SDA" for p in by["TCA9534A"]):
            bad.append("the port expander hangs on the shared I2C bus although this board can be off")
        v = 3.3 * r_between("TRIP_REF", "GND")[0] / (r_between("TRIP_REF", "GND")[0] + r_between("+3V3", "TRIP_REF")[0])
        if not .044 <= v <= .053:
            bad.append(f"the guard's threshold is {v * 1e3:.0f} mV")
    if name == "linux":
        ours = {n for p in parts for n in p["nets"].values()}
        if not has("74LVC1G17", p2="HDG_TX", p4="HDG_RXD", p5="+3V3") or r_between("+3V3", "LINUX_OFF_N") != [10000.0] or "HDG_RXD" not in ours:
            bad.append("the module can be fed through its signal pins while it is off")
    if name == "flipper":
        if "SMPS_LX" not in by["STM32WB55RG"][0]["nets"].values() or not any(set(p["nets"].values()) == {"SMPS_LX", "SMPS_FB"} for p in by["L"]):
            bad.append("the processor's converter pin VLXSMPS hangs in the air")
        if by["AP2112K-3.3"]:
            bad.append("the 3.3 V regulator is too small for the NFC transmitter")
        v = 3.3 * r_between("VMID", "GND")[0] / (r_between("VMID", "GND")[0] + r_between("+3V3", "VMID")[0])
        if not 1.15 <= v <= 1.25:
            bad.append(f"the 125 kHz receiver rests at {v:.2f} V, the comparator switches at 1.2 V")
        caps = lambda a, b: sum(farad(p["value"]) for p in by["C"] if set(p["nets"].values()) == {a, b})
        vary = lambda a, b: sum({p["nets"]["3"], p["nets"]["4"]} == {a, b} for p in by["LXRW19V330"])
        low, usual, high = (v * 1e-6 for v in K.IN_PLACE["Flipper Zero", "HF"])
        steps, closed = {}, {}
        for c in "AB":              # the bridges beside each half of the coil, and what is closed to begin with
            q = {next(n for n in p["nets"].values() if n != f"TUNE_{c}"): farad(p["value"]) for p in by["C"] if f"TUNE_{c}" in p["nets"].values()}
            hit = [(q[p["nets"]["1"]], p["value"].endswith("closed")) for p in by["PADS2"] if p["nets"]["1"] in q and p["nets"]["2"] == "GND"]
            steps[c], closed[c] = sorted(v for v, _ in hit), sum(v for v, on in hit if on)
        tune = lambda coil, more, tol=1.0: K.matched(coil, r_between("TUNE_A", "HF_A")[0], caps("EMC1", "TUNE_A"), caps("TUNE_A", "GND") + more, caps("EMC1", "GND"), vary("EMC1", "TUNE_A"), vary("TUNE_A", "GND"), tol)
        if steps["A"] != steps["B"] or closed["A"] != closed["B"]:
            bad.append("the two halves of the NFC coil have different capacitors")
        for k in range(13):
            coil = low * (1 - K.RESERVE) + (high * (1 + K.RESERVE) - low * (1 - K.RESERVE)) * k / 12 + 15e-9
            off, volts = min(max(tune(coil, c, tol) for tol in (.98, 1.02)) for c in K.sums(0, steps["A"]))
            if off > .1 or volts > .8 * K.VARICAP[2]:
                bad.append(f"no setting of the bridges lets the NFC chip tune a coil of {coil * 1e6:.3f} uH: {off:.0%} of the wave come back, {volts:.0f} V")
        for coil, tol in ((low * .99 + 15e-9, .98), (low * .99 + 15e-9, 1.02), (usual + 15e-9, 1.0), (high * 1.01 + 15e-9, .98), (high * 1.01 + 15e-9, 1.02)):
            off, volts = tune(coil, closed["A"], tol)
            if off > .1:
                bad.append(f"the NFC chip cannot tune a coil of {coil * 1e6:.3f} uH: {off:.0%} of the wave come back")
            if volts > .8 * K.VARICAP[2]:
                bad.append(f"{volts:.0f} V stand across the tuning capacitors, they take {K.VARICAP[2]:.0f} V")
        for t in ("TUNE_S", "TUNE_P"):
            a, g = r_between({"TUNE_S": "AAT_A", "TUNE_P": "AAT_B"}[t], t)[0], r_between(t, "GND")[0]
            if 3.3 * g / (a + g) > 3.2:
                bad.append(f"{t} can rise above the 3.2 V that the tuning capacitors take")
        bank("Flipper Zero", "LF", "LF_DRV", "LF_A", 125e3, .015)
    if name == "coils":
        bank("Proxmark3", "LF", "LF_S", "LF_RAW", 125e3, .015)
        bank("Proxmark3", "HF", "HF_RAW", "GND", 13.56e6, .02, sum(farad(p["value"]) for p in by["C"] if set(p["nets"].values()) == {"HF_PWR", "HF_RAW"}), (2e-12, 25e-12))
        for p in by["C"]:
            if int(p["value"].split()[-1][:-1]) < 100:
                bad.append(f"{p['ref']}: up to 50 V stand across the Proxmark3's coils, {p['value']} is too weak")
    return bad


def fit(name, size, tall, parts):
    """Do the parts fit the board's free side, and the space above it? Returns (share covered, tallest part, complaints)."""
    modules = sum(room(p)[0] * room(p)[1] for p in parts if p["kind"] in ("EG25-G", "RAK4630"))          # solid blocks: the rest shares what they leave
    bad, area = [], sum(room(p)[0] * room(p)[1] for p in parts) - modules
    screws = 4 * 6.0 * 6.0 if name in ("usb_hub", "modem", "lora", "linux", "flipper") else 0
    fill, top = area / (size[0] * size[1] - screws - modules), max(parts, key=lambda p: room(p)[2])
    if fill > FILL_MAX:
        bad.append(f"parts would cover {fill:.0%} of the board, {FILL_MAX:.0%} is the limit")
    if room(top)[2] > tall:
        bad.append(f"{top['value']} is {room(top)[2]} mm tall, {tall} mm are free")
    return fill, room(top)[2], bad


def load(name):
    """Sets the dock's drawing program to one of these boards."""
    title, sheets, flags, *_ = ALL[name]
    D.PROJECT, D.BOARD, D.HERE, D.OVERVIEW = name, title, HERE / name, f"{ALL[name][5]}\nNets with a boxed label run between sheets. A plain label stays on its sheet."
    D.NS = uuid.uuid5(BASE_NS, name)
    D._ref.clear()
    D.SHEETS[:], D.FLAGS[:] = sheets(), flags
    D.VMAX.clear(), D.VMAX.update({"5V": 5.5, "VBAT": 3.9, "+3V3": 3.4} | {f"5V_{q}": 5.5 for q in ("LTE", "FRONT", "WIFI", "AIRSPY", "PM3", "FLIPPER", "LORA", "BLE", "HDG")})
    D.RATING.update(RATING)
    D.CLASSES = {n: (0.28, *c[1:]) if n in ("RF", "RF lid") and name in RF_WIDE else c for n, c in CLASSES.items()}
    return D.all_parts()


def check(name):
    parts = load(name)
    fill, top, bad = fit(name, ALL[name][3], ALL[name][4], parts)
    return D.check_list() + rules(name, parts) + bad, fill, top


def stale(name):
    """Is bom.csv, from which the shopping list is counted, the one of this circuit?"""
    here, there = defaultdict(int), defaultdict(int)
    for p in load(name):
        here[(p["kind"], p["value"])] += 1
    with open(HERE / name / "bom.csv", newline="") as f:
        for r in csv.DictReader(f):
            there[(r["Kind"], r["Value"])] += int(r["Qty"])
    return [] if here == there else ["bom.csv is out of date: run hardware/boards/build_boards.py"]


def main():
    failed = 0
    for name in ALL:
        bad, fill, top = check(name)
        (HERE / name).mkdir(exist_ok=True)
        print(f"{ALL[name][0]}: parts cover {fill:.0%}, tallest {top} mm;", end=" ")
        failed += D.main(bad)
    return failed


if __name__ == "__main__":
    sys.exit(main())
