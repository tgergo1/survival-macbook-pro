"""The shopping list: every part of the sled down to the washers, with the shop page where it can be bought.

    python scripts/bom.py            writes docs/shopping_list.md and hardware/shopping_list.csv

Rule: a part without an exact link does not go into the design; it is replaced by one that has a link. problems() enforces that for this
list and for the circuit diagrams of our boards, uncovered() for the finished 3D model (check_model.py, check 23): every object must be named in
the "covers" column of some row, and where a row counts pieces, the model must have that many.

Stock and prices are what the shops' pages showed on the date below. They are a snapshot: look again before ordering.
"""
import csv
import re
from collections import Counter, defaultdict
from pathlib import Path

import fits
from sled_config import COAX_BUY, COAX_BUY_COVER, COVER_ELEMENTS, COVER_WHIPS, FFC_ROUTES, GNSS_PATCH, HEAT_PIPES, HEAT_PIPE_STOCK, PRODUCTS, ffc_ways

ROOT = Path(__file__).resolve().parents[1]
CHECKED = "2026-12-25"
ASK = "see the page"
LCSC = "https://www.lcsc.com/product-detail/{}.html"
TP = "https://www.trustedparts.com/en/search/{}"
WF = "https://www.westfieldfasteners.co.uk/{}.html"
RS = "https://uk.rs-online.com/web/p/{}"
JLC_PCB, JLC_CNC, JLC_3D = "https://jlcpcb.com/", "https://jlccnc.com/capabilities/cnc-machining-service", "https://jlc3dp.com/"
CABLES = {
    "MHF4 to SMA jack": "https://www.data-alliance.net/mhf4-to-sma-female-cable-1-inch-2-inch-4-in-6-in-8-in-10-in-1-ft-14-in-16-in-18-in-24-inches/",
    "MHF4 to MHF4": "https://www.data-alliance.net/mhf4-female-to-female-cable-2-inch-3-in-4-in-6-in-8-in-10-in-1ft-14-inch/",
    "MHF4 to U.FL": "https://www.data-alliance.net/mhf4-to-u-fl-cable-2-inch-4-in-6-in-8-10-1ft-14-in-16-in-32-in-adapter/",
}
CABLE_PRICE = {"MHF4 to SMA jack": "$3.19 to 4.00", "MHF4 to MHF4": "$4.07", "MHF4 to U.FL": "from $3.09"}
GROUPS = ("Radios and boards", "Chips and modules on our own boards", "Dock board, from its circuit diagram", "Connectors, cables and wires", "Antennas", "Screws, washers, pins and springs", "Cooling",
          "Materials, tapes and glue", "Made to our drawings", "Resistors, capacitors, coils and crystals on our own boards")
ORDER = (0, 1, 9, 2, 3, 4, 5, 6, 7, 8)          # of the tables
ROWS = []


def part(group, qty, what, number, url, stock=ASK, price=ASK, covers=(), count=False, was=""):
    """covers: beginnings of the 3D model's object names. count: the model must hold exactly qty of them. was: what stood here before."""
    ROWS.append(dict(group=GROUPS[group], qty=qty, what=what, number=number, url=url, stock=stock, price=price, covers=(covers,) if isinstance(covers, str) else tuple(covers), count=count, was=was))


# ------------------------------------------------------------------ bought boards
part(0, 1, "HackRF Pro", "Great Scott Gadgets HackRF Pro", "https://www.sparkfun.com/hackrf-pro.html", "in stock", "$400", "HackRF Pro PCB", True)
part(0, 1, "KrakenSDR", "KrakenRF KrakenSDR", "https://www.krakenrf.com/product-page/krakensdr", "ships from 4 January 2027", "$749", "KrakenSDR (", True)
part(0, 1, "Airspy HF+ Discovery", "Airspy HF+ Discovery", "https://www.wimo.com/airspy-hfplus-sdr-receiver_e.html", "in stock", "EUR 232", "Airspy HF+ Discovery", True)
part(0, 1, "Proxmark3 RDV4", "Proxmark3 RDV4.01", "https://lab401.com/products/proxmark-3-rdv4", "on sale", "EUR 329", "Proxmark3 RDV4", True)
part(0, 1, "Wi-Fi module, MT7612U, two U.FL jacks", "SparkLAN WUBM-273ACN", "https://mfactors.com/wubm-273acn-series-802-11ac-b-g-n-usb-module-mediatek-mt7612u-2t2r/", "in stock", "$37", "Wi-Fi adapter", True)
part(0, 1, "BLE sniffer dongle", "Nordic nRF52840-DONGLE", "https://www.mouser.com/c/?q=949-NRF52840-DONGLE", "2287", "$17.21", "BLE sniffer", True)
part(0, 1, "Linux computer, 4 GB, 32 GB eMMC, no wireless", "Raspberry Pi CM5004032", "https://www.seeedstudio.com/Raspberry-Pi-Compute-Module-CM5004032-p-6277.html", "on sale", "$148.50", "Linux module", True)
part(0, 1, "Optional: true-heading receiver on the antenna array", "ArduSimple simpleRTK3B Compass (UM982)", "https://www.ardusimple.com/product/simplertk3b-compass/", "in stock", "EUR 299")
part(0, 2, "Optional: its two antennas, L1 and L2, 2.5 m cable to SMA", "ArduSimple AS-ANT2B-SUR-L1L2-25SMA-00", "https://www.ardusimple.com/product/survey-gnss-multiband-antenna/", "in stock", "EUR 89")
part(0, 1, "Optional: its 3.5 mm 4 pole plug", "Adafruit 1799", "https://www.adafruit.com/products/1799", "70", "$2.95")

part(1, 1, "Bridge: marker chip of the charging link, 50 V 5 A EPR", "Hynetek HUSB332D_U31DA", LCSC.format("C7471908"), 2110, "$0.23")

# ------------------------------------------------------------------ dock board: (kind, value) as hardware/dock/bom.csv has them -> (part number, link, stock, what it replaced)
_NOTB = "Thunderbolt controller Intel JHL7440 and two USB controllers: no shop sells the first, the others were never chosen"
DOCK = {
    "24LC512": ("Microchip 24LC512T-I/SN", "C52088", 20228), "74LVC1G00": ("SN74LVC1G00DCKR", "C8185", 80228), "74LVC1G08": ("SN74LVC1G08DCKR", "C7832", 65551),
    "AP2112K-3.3": ("AP2112K-3.3TRG1", "C51118", 49168), "FSUSB42MUX": ("FSUSB42MUX", "C11355", 40040), "FT230XS": ("FT230XS-R", "C69082", 2168), "LM5177": ("TI LM5177DCPR", "C7425536", 2443),
    "LMV331": ("LMV331IDBVR", "C34731", 111416), "LTC4364IDE": ("LTC4364IDE-2#TRPBF", "https://www.mouser.com/c/?q=584-C4364IDE-2TRPBF", 6137), "STM32G0B1CBT": ("STM32G0B1CBT6", "C2847904", 2033),
    "TPD4S480": ("TI TPD4S480RUKR", "C43131250", 2153), "TPS25947": ("TI TPS259470ARPWR", "C3662799", 14220), "TPS26750": ("TI TPS26750SRSMR", "https://www.mouser.com/c/?q=595-TPS26750SRSMR", 619, "TPS65987DDJ on the data port (not recommended for new designs)"),
    "USB2514BI-AEZG": ("Microchip USB2514BI-AEZG", TP.format("USB2514BI-AEZG"), 17054, _NOTB + "; USB2514B-AEZC, made for 0 to 70 degC only"), "24 MHz": ("YXC X322524MOB4SI", "C70590", 138705, "X322524MSB4SI: made for 20 pF, the 18 pF capacitors beside it give about 12"), "NMOS 60V 8mohm": ("TI CSD18543Q3A", "C840100", 1007),
    "NMOS 100V 3mohm": ("Infineon ISC035N10NM5LF2ATMA1", "https://www.mouser.com/c/?q=726-ISC035N10NM5LF2A", 7134, "TI CSD18543Q3A at the charger's input: not made to carry current while the charger steps from 5 to 48 V"),
    "TVS5200": ("TI TVS5200VEBR", TP.format("TVS5200VEBR"), 1228), "8m 1W small": ("Yageo PE1206FRF470R008L", "C326567", 7685),
    "NMOS 80V 7mohm": ("Infineon BSZ070N08LS5ATMA1", "C534678", "in stock", "TI CSD18543Q3A, 60 V: the ringing at the converters came within 4 V of that"), "PMOS 80V 25mohm": ("Vishay SI7469DP-T1-GE3", "C467910"),
    "TVS3300": ("TI TVS3300YZFR", TP.format("TVS3300YZFR"), 9199, "TVS5200 at the Mac's two sockets: it lets 58 V through"), "TMP390": ("TI TMP390A2DRLR", "C5219772"), "2N7002KDW": ("2N7002KDW", "C83502"), "BC846B": ("BC846B", "C87062"), "BC857B": ("Nexperia BC857B,215", "C59205", 85522), "TL431": ("TI TL431AIDBZR", "C23892", 88902), "SMBJ5.0A": ("MDD SMBJ5.0A", "C113974", 153313), "74LVC1G11": ("SN74LVC1G11DCKR", "C529281"),
    "2u2 29A 8mohm": ("Vishay IHLP5050CEER2R2M01", TP.format("IHLP5050CEER2R2M01"), 3680), "330u 6.3V": ("KEMET T520D337M006ATE015", "C116744"), "2m5 3W": ("2.5 mohm shunt", "C2904234"), "330p 100V": ("Murata GCM1885C2A331JA16D", "C126579"),
    "3R3 0.75W": ("Vishay CRCW12063R30FKEAHP", "C844038"), "0R68": ("Uniroyal 0603WAF680LT5E", "C27862", 19909), "4R7": ("Yageo RC0402FR-074R7L", "C137962", 176082), "1R": ("RC-02U1R0JT", "C258118", 34476), "150p 50V": ("Murata GRM1555C1H151JA01D", "C76951", 206369),
    "4n7 50V": ("TCC0603X7R472K500CT", "C376837", 187598), "BZT52C4V7S": ("BZT52C4V7S", "C22611", 56385),
    **{v: (f"Uniroyal 0402WGF{c}TCE", l, n) for v, c, l, n in (("120k", "1203", "C25750", 546802), ("12k7", "1272", "C25853", 223654), ("14k", "1402", "C54831", 169039), ("162k", "1623", "C54068", 85488), ("300k", "3003", "C25774", 1651735), ("31k6", "3162", "C11463", 630703),
                                                             ("34k", "3402", "C48939", 17927), ("39k", "3902", "C25783", 365968), ("3k74", "3741", "C15172", 131793), ("5k62", "5621", "C25909", 17494), ("8k2", "8201", "C25924", 475087))},
    "TPS62933": ("TI TPS62933DRLR", "C3200405", 9911), "4u7 2A 4x4x1.8": ("Sunlord SWPA4018S4R7MT", "C60117", 12889),
    "2k43": ("FRC0402F2431TS", "C5126216", 18752),
    "10k NTC": ("Murata NCP15XH103J03RC", "C96633", 17244), "amber": ("ams OSRAM LY L29K-H1J2-26", "C2900143", 5314, "BL-HJC37A-AV-TRB, which is an 0402 and does not fit the pads"), "radio silence": ("C&K PCM12SMTR", "C221841", 4801, "C&K OS102011MA1QN1, too high for the pocket"),
    "4u7 24A 15mohm": ("Vishay IHLP5050CEER4R7M01", TP.format("IHLP5050CEER4R7M01"), 1231), "6u8 18A 22mohm": ("Vishay IHLP5050CEER6R8M01", "https://www.mouser.com/c/?q=70-IHLP5050CEER6R8M1", 4565),
    "22u 63V": ("KEMET T521X226M063ATE075", "C4984061", 479, "one 68 uF 63 V electrolytic: every one on sale is 8 to 10 mm tall, the pocket is 4.3 mm deep"),
    "10u 100V": ("Murata GRM32EC72A106KE05L", "C576517"), "10u 50V": ("Murata GCM32EC71H106KA03L", "C126612"), "100u 10V": ("Samsung CL32A107MPVNNNE", "C23742", 7612), "2u2 100V": ("Yageo CC1206KKX7R0BB225", "C577211", 1940122), "6n8 100V": ("Yageo CC0603KRX7R0BB682", "C576854", 13213), "10n 50V": ("Samsung CL05B103KB5NNNC", "C15195", 4058818),
    "BZT52C15S": ("Diodes Inc. BZT52C15S-7-F", "C260889", 4686), "2N7002K": ("2N7002K", "C3008053", 549002), "100n 100V": ("Murata GRM155R62A104KE14D", "C162178"),
    "100n 50V": ("Samsung CL05B104KB54PNC", "C307331", 20100000), "18n 50V": ("Yageo CC0402KRX7R9BB183", "C576740"), "18p 50V": ("Yageo CC0402JRNPO9BN180", "C106202"), "180p 50V": ("Yageo CC0402JRNPO9BN181", "C106999", 295995),
    "220p 50V": ("Yageo CC0402FRNPO9BN221", "C326765", 614439, "CC0402KRX7R9BB221, an X7R whose value moves with heat and voltage"), "47p 50V": ("Yageo CC0402JRNPO9BN470", "C60137"), "1n 50V": ("Murata GRM1555C1H102JA01D", "C76947"),
    "1n8 50V": ("Yageo CC0402KRX7R9BB182", "C107024"), "47n 50V": ("Yageo CC0402KRX7R9BB473", "C272875"), "3n3 50V": ("Yageo CC0402KRX7R9BB332", "C107028"),
    "4u7 10V": ("Samsung CL05A475KP5NRNC", "C368809", 1293500, "CL10A475KP8NNNC, which is an 0603 and does not fit the pads"), "10u 10V": ("Samsung CL10A106KP8NNNC", "C19702"), "22u 10V": ("Samsung CL21A226MPQNNNE", "C29277", 342185), "1u 10V": ("Samsung CL05A105KP5NNNC", "C14445"),
    "3m 1W": ("3 mohm shunt", "C49164933"), "5m 1W": ("5 mohm shunt", "C7419996"), "8m 1W": ("8 mohm shunt", "C7420012"), "17m 1W": ("17 mohm shunt", "C201283"),
    # each of these numbers was looked up in the shop again: size, value and 1 %
    "10": ("Yageo RC0402FR-0710RL", "C138066"), "100": ("Uniroyal 0402WGF1000TCE", "C25076", "in stock", "RC0402JR-07100RL, which is only good to 5 %"), "100k": ("Uniroyal 0402WGF1003TCE", "C25741"),
    "10k": ("Uniroyal 0402WGF1002TCE", "C25744"), "12k": ("Uniroyal 0402WGF1202TCE", "C25752"), "200k": ("Uniroyal 0402WGF2003TCE", "C25764"), "1M": ("Uniroyal 0402WGF1004TCE", "C26083"), "13k3": ("Yageo RC0402FR-0713K3L", "C274352"),
    "1k": ("Uniroyal 0402WGF1001TCE", "C11702", 6353000, "FRC0402J102, which is only good to 5 %"), "1k1": ("Uniroyal 0402WGF1101TCE", "C25860"), "1k82": ("Yageo RC0402FR-071K82L", "C185449"),
    "470": ("Uniroyal 0402WGF4700TCE", "C25117"),
    "20k": ("Uniroyal 0402WGF2002TCE", "C25765"), "232k": ("FOJAN FRC0402F2323TS", "C3013159"), "24k": ("Uniroyal 0402WGF2402TCE", "C25769"), "27": ("Uniroyal 0402WGF270JTCE", "C25100"), "270k": ("FOJAN FRC0402F2703TS", "C2909341"),
    "2k2": ("Yageo RC0402FR-072K2L", "C114762"), "37k4": ("Yageo RC0402FR-0737K4L", "C185422"), "3k3": ("FOJAN FRC0402F3301TS", "C2909345"), "3k32": ("Uniroyal 0402WGF3321TCE", "C60075"), "41k2": ("Uniroyal 0402WGF4122TCE", "C26978"),
    "60k4": ("Uniroyal 0402WGF6042TCE", "C25911"), "430k": ("Uniroyal 0402WGF4303TCE", "C25786", 15800, "FRC0402J434, which is only good to 5 %"), "47k5": ("FOJAN FRC0402F4752TS", "C2930010"),
    "78k7": ("FOJAN FRC0402F7872TS", "C2998104"), "82k": ("Yageo RC0402FR-0782KL", "C137932"), "665": ("Yageo RC0402FR-07665RL", "C477780"), "33k": ("Uniroyal 0402WGF3302TCE", "C25779"),
}
NOT_HERE = {"FH34SRJ", "USB_C", "SWD"}       # counted with the connectors below; SWD is a row of bare pads
_dock_missing = []


def dock_rows():
    """The dock's parts, counted from the list its circuit diagram writes."""
    need, kinds = Counter(), {}
    with open(ROOT / "hardware/dock/bom.csv", newline="") as f:
        for r in csv.DictReader(f):
            if r["Kind"].split("-")[0] in NOT_HERE:
                continue
            m = re.fullmatch(r"(\d+)x (.+)", r["Value"])          # "6x 10u 100V" is six capacitors
            value, n = (m.group(2), int(m.group(1))) if m else (r["Value"], 1)
            value = value if value in DOCK else r["Kind"]
            need[value] += n * int(r["Qty"])
            kinds[value] = r["Kind"]
    for value, n in need.items():
        if value not in DOCK:
            _dock_missing.append(value)
            continue
        number, link, stock, was = (*DOCK[value], "", "")[:4]
        if re.fullmatch(r"C\d+", link) and number[0].isdigit():        # small parts of no particular make: the shop's own number names them
            number = f"LCSC {link} ({number})"
        name = {"C": "capacitor ", "R": "resistor ", "RS": "shunt ", "L": "inductor "}.get(kinds[value], "")
        part(2, n, f"{name}{value}", number, link if link.startswith("http") else LCSC.format(link), stock or "in stock", ASK, {"radio silence": "Radio silence switch"}.get(value, ()), value == "radio silence", was)


dock_rows()

# ------------------------------------------------------------------ our seven other boards: (kind or value) as hardware/boards/*/bom.csv have them. What they share with the dock is in DOCK
BOARDS = {"usb_hub": "USB hub", "modem": "modem", "lora": "LoRa", "linux": "Linux carrier", "front_end": "HackRF front end", "flipper": "Flipper Zero", "coils": "RFID coils"}
CHIPS = {      # what it is, part number, link, stock, price, what it replaced
    "USB2517I-JZX": ("seven-port USB 2.0 hub", "USB2517I-JZX", TP.format("USB2517I-JZX"), 16562, 6.71, "USB2517-JZX, made for 0 to 70 degC only"), "EMC2303-1": ("controller of the three blowers", "EMC2303-1-KP-TR", "C621414", 104, 3.47),
    "PCA9535PW": ("port expander, 16 lines", "PCA9535PW,118", "C255606", 5674, 1.22), "TCA9534A": ("port expander, 8 lines", "TCA9534APWR", "C206010", 5544, 1.37),
    "TPS2553": ("load switch with a current limit", "TPS2553DBVR", "C55266", 26138, 0.54, "TPS22918, which has no current limit"), "TPS25221": ("the modem's load switch, limits at 2.3 A", "TPS25221DBVR", "C470965", 1595, 0.60, "TPS22918, which has no current limit"),
    "TLV803S": ("reset chip of a USB hub", "TLV803SDBZR", "C132016", 18518, 0.19, "a resistor and a capacitor, which Microchip advises against"),
    "TLV1117LV33": ("3.3 V regulator, 1 A", "TLV1117LV33DCYR", "C15578", 12927, 0.39, "AP2112K-3.3 on the USB hub board: it would run too hot at the hub's 0.4 A"), "AP2112K-3.3": ("3.3 V regulator", "AP2112K-3.3TRG1", "C51118", 49168, 0.17),
    "FSUSB42MUX": ("USB switch of the Wi-Fi module", "FSUSB42MUX", "C11355", 40040, ASK), "EG25-G": ("LTE and GNSS module", "Quectel EG25GGB-256-SGNS", "C8750274", 225, 59.82), "USB2514BI-AEZG": ("four-port USB 2.0 hub", "USB2514BI-AEZG", TP.format("USB2514BI-AEZG"), 17054, 3.19, "USB2514B-AEZC, made for 0 to 70 degC only"),
    "FT230XS": ("USB to serial bridge", "FT230XS-R", "C69082", 2168, 8.23), "TPS62933": ("3.8 V converter", "TPS62933DRLR", "C3200405", 9911, 0.47), "NANO SIM 7P H1.37": ("nano SIM socket", "SHOU HAN NANO SIM 7P H1.37", "C7529384", 67020, 0.15),
    "SRV05-4": ("protection of the SIM lines and of the heading jack", "SRV05-4", "C558418", 253650, 0.02), "RAK4630": ("LoRa module", "RAK4630-9-SM-I", "C33033533", 178, 18.95),
    "STM32WB55RGV6": ("processor", "STM32WB55RGV6", "C401505", 313, 13.34, "STM32WB55REV6: 512 KB is too small for the Flipper Zero's open firmware"), "CC1101": ("Sub-GHz radio", "CC1101RGPR", "C29953", 12420, 1.94),
    "ST25R3916B": ("NFC chip", "ST25R3916B-AQWT", "C5267436", 2401, 4.67), "HHM1591A2": ("balun, 350 to 950 MHz", "TDK HHM1591A2", "C695165", 1293, 0.18), "LFCN-320+": ("low-pass filter for 315 MHz", "Mini-Circuits LFCN-320+", "C879842", 375, 3.75),
    "LFCN-490+": ("low-pass filter for 433 MHz", "Mini-Circuits LFCN-490+", "C3008205", 292, 3.35), "LFCN-1000+": ("low-pass filter for 868 and 915 MHz", "Mini-Circuits LFCN-1000+", "C879868", 1332, 2.11),
    "74LVC8T245": ("driver of the 125 kHz coil", "SN74LVC8T245PWR", "C27643", 24036, 0.34), "TLV9002": ("double amplifier of the 125 kHz receiver", "TLV9002IDGKR", "C398361", 10037, 0.25, "LMV331 comparator in the 125 kHz receiver: the processor has one inside"),
    "AO3400A": ("puts the capacitors across the 125 kHz coil for emulation", "AO3400A", "C20917", 1175887, 0.09), "LXRW19V330-050": ("tuning capacitor set by the NFC chip", "Murata LXRW19V330-050", "C3273438", 2947, 0.36, "fixed capacitors, trimmed by hand"),
    "BAT15-02EL": ("limiter diode in front of the HackRF", "Infineon BAT1502ELE6327XTMA1", TP.format("BAT1502ELE6327XTMA1"), 92364, 0.47), "SMF24CA": ("holds the 125 kHz coil's voltage near a strong reader", "SMF24CA", "C123811", 29497, 0.03),
    "TF-01A": ("microSD socket", "TF-01A", "C91145", 69143, 0.19), "2N7002K": ("MOSFET, 60 V", "2N7002K", "C3008053", 549002, 0.01), "BSS138": ("cuts the front end off the I2C bus while it is off", "BSS138-7-F", "C40912", 365643, 0.04), "BAT54S": ("double Schottky diode", "Nexperia BAT54S,215", "C47546", 333181, 0.03), "1N4148WS": ("diode", "1N4148WS", "C2128", 3328937, 0.01),
    "PE42442": ("four-way radio switch", "pSemi PE42442A-Z", "C470913", 314, 4.96), "TA1090EC": ("1090 MHz filter", "Tai-Saw TA1090EC", "C20415295", 80, 2.17), "HFCN-440+": ("high-pass filter", "Mini-Circuits HFCN-440+", "C879886", 215, 3.69),
    "HMC849A": ("guard switch", "HMC849ALP4CETR", "C579577", 74, 10.20), "TSS2-53LNB+": ("22 dB amplifier with bypass", "Mini-Circuits TSS2-53LNB+", "https://www.mouser.com/c/?q=139-TSS2-53LNB+", 791, 6.10),
    "S7101-42R": ("spring contact, holds the board on its pocket", "Harwin S7101-42R", "https://www.digikey.co.uk/en/products/detail/harwin-inc/S7101-42R/3131063", 25100, 0.48), "SKY16602-632LF": ("limiter", "Skyworks SKY16602-632LF", "https://www.mouser.com/c/?q=873-SKY16602-632LF", 157, 33), "ADL5904": ("detector", "ADL5904ACPZN-R7", TP.format("ADL5904ACPZN-R7"), 25049, 8.49),
    "74LVC1G08": ("logic gate, AND", "SN74LVC1G08DCKR", "C7832", 65551, ASK), "74LVC1G02": ("logic gate, NOR", "SN74LVC1G02DCKR", "C113520", 16076, 0.07), "74LVC1G32": ("logic gate, OR", "SN74LVC1G32DCKR", "C7840", 10746, 0.07),
    "74LVC1G17": ("logic gate, Schmitt trigger", "SN74LVC1G17DCKR", "C19829631", 11867, 0.05), "74AHCT1G08": ("logic gate, AND, 5 V", "SN74AHCT1G08DCKR", "C113517", 4868, 0.12),
    "DF40C-100DS": ("100-contact board connector, 1.5 mm stack", "Hirose DF40C-100DS-0.4V(51)", "C597931", 35262, 0.97),
}
SMALL = {      # part number, link, stock
    "100u 6.3V": ("KEMET T520B107M006ATE040", "C116740", 14739, "a 1210 ceramic, 0.05 mm too tall under the top plate"),
    "4u7 2A 4x4x1.8": ("Sunlord SWPA4018S4R7MT", "C60117", 12889, "SWPA4018S100MT, 10 uH, in the Airspy's 5 V: the simulation was made with 4.7 uH"), "3u3 3A 4x4x2": ("Sunlord SWPA4020S3R3MT", "C83424", 3486), "470n 0.5A": ("Murata LQW18CNR47J00D", "C341701", 14398),
    "47n": ("Murata LQW15AN47NG00D", "C22334", 229250), "56n": ("Murata LQW15AN56NG00D", "C167482", 97189), "10u 0.25A": ("Murata LQM21DN100M70L", "C6980427", 5310), "26 MHz": ("YXC X322526MMB4SI", "C15192", 44475), "27.12 MHz": ("YXC X32252712MOB4SI", "C113669", 60562), "32 MHz": ("YXC X201632MKB4SI", "C718072", 67781),
    "32.768 kHz": ("Seiko SC-32S, 7 pF", "C97604", 92481), **{f"{v} 50V": (f"Yageo CC0402JRNPO9BN{c}", l, n) for v, c, l, n in (("10p", 100, "C106199", 3957153), ("15p", 150, "C106997", 993431), ("22p", 220, "C106203", 1007505), ("33p", 330, "C107005", 6109532),
                                                                                                                         ("100p", 101, "C106200", 4265911), ("270p", 271, "C107003", 131984), ("390p", 391, "C282239", 53269))},
    "10n 50V": ("Samsung CL05B103KB5NNNC", "C15195", 4058818), "10n C0G 50V": ("Murata GRM1555C1H103JE01D", "C22400107", 71022), "4n7 C0G 50V": ("Murata GRM1555C1H472JE01D", "C1518204", 173559), "2n2 C0G 50V": ("Murata GRM1555C1H222GA01D", "C2987940", 100695),
    "160p 1% 50V": ("Murata GRT1555C1H161FA02D", "C3878107", 1228), "24p 1% 50V": ("Yageo CC0402FRNPO9BN240", "C541435", 117845), "180p 1% 50V": ("Yageo CC0402FRNPO9BN181", "C541470", 71065), "1n C0G 50V": ("Murata GRM1555C1H102JA01D", "C76947"),
    "6n8 C0G 250V": ("TDK CGA4J3C0G2E682JT0Y0N", "C5213809", 1717), "1n5 C0G 100V": ("Murata GRM1885C2A152JA01D", "C710906", 1427), "820p C0G 100V": ("TCC0603COG821J101CT", "C5375814", 3945), "390p C0G 100V": ("Yageo CC0603JRNPO0BN391", "C576808", 3534),
    "39p C0G 100V": ("Murata GRM1885C2A390JA01D", "C913637", 5794), "27p C0G 100V": ("Yageo CC0603FRNPO0BN270", "C576772", 34139), "18p C0G 100V": ("Yageo CC0603JRNPO0BN180", "C576804", 8226), "10p C0G 100V": ("Murata GCM1885C2A100JA16D", "C126575", 46895),
    "4p7 C0G 100V": ("Yageo CC0603BRNPO0BN4R7", "C527034", 5033), "2p2 C0G 100V": ("Murata GCM1885C2A2R2BA16D", "C1864703", 4132), "1R5 0.5W": ("Yageo SR0805FR-471R5L", "C5759287", 8402), "10R 0.75W": ("Vishay CRCW120610R0FKEAHP", "C511457", 346055),
    "8R66": ("Yageo RC0402FR-078R66L", "C477802", 5296), "143": ("Uniroyal 0402WGF1430TCE", "C270643", 1489),
    "2u2 10V": ("Yageo CC0402KRX5R6BB225", "C326606", 191393), "4R02": ("Yageo RC0402FR-074R02L", "C327249", 10014), "150": ("UNI-ROYAL 0402WGF1500TCE", "C25082", 453318),
    **{v: (f"Uniroyal 0402WGF{c}TCE", l, n) for v, c, l, n in (("0", "0000", "C17168", 14721417), ("15k", "1502", "C25756", 1669230), ("17k4", "1742", "C26957", 91230), ("200", "2000", "C25087", 1701061), ("22", "220J", "C25092", 6276031), ("3k92", "3921", "C25892", 10194),
                                                             ("49R9", "499J", "C25120", 1594806), ("4k7", "4701", "C25900", 11796650), ("56k", "5602", "C25796", 535553))},
}
NO_PART = {"FH34SRJ", "COAX", "FAN4", "SWD", "PADS2", "PADS4", "PADS6", "COILS"}         # counted with the connectors below, or bare copper


def board_rows():
    """The parts of the seven boards, counted from the lists their circuit diagrams write."""
    need, kinds = defaultdict(Counter), {}
    for folder, name in BOARDS.items():
        with open(ROOT / f"hardware/boards/{folder}/bom.csv", newline="") as f:
            for r in csv.DictReader(f):
                if r["Kind"].split("-")[0] not in NO_PART:
                    need[r["Value"]][name] += int(r["Qty"])
                    kinds[r["Value"]] = r["Kind"]
    where = lambda c: ", ".join(f"{n} {k}" if len(c) > 1 else n for n, k in c.items())
    for value in [v for v in CHIPS if v in need]:
        what, number, link, stock, price, was = (*CHIPS[value], "")[:6]
        df40 = value.startswith("DF40")
        part(1, sum(need[value].values()), f"{what[0].upper()}{what[1:]} ({where(need[value])})", number, link if link.startswith("http") else LCSC.format(link), stock, f"${price:.2f}" if price != ASK else ASK, "Linux board connector" if df40 else (), df40, was)
    for value, c in need.items():
        if value in CHIPS:
            continue
        if value not in SMALL and value not in DOCK:
            _dock_missing.append(f"{value} ({where(c)})")
            continue
        number, link, stock, was = (*(SMALL.get(value) or DOCK[value]), "", "")[:4]
        if re.fullmatch(r"C\d+", link) and number[0].isdigit():
            number = f"LCSC {link} ({number})"
        name = {"C": "Capacitor", "R": "Resistor", "L": "Coil", "XTAL": "Crystal", "XTAL2": "Crystal"}[kinds[value]]
        part(9, sum(c.values()), f"{name} {value} ({where(c)})", number, link if link.startswith("http") else LCSC.format(link), stock or "in stock", ASK, (), False, was)


board_rows()

# ------------------------------------------------------------------ connectors, cables, wires
part(3, 3, "USB-C socket of the dock board, 16 contacts", "GCT USB4500-03-1-A", TP.format("USB4500-03-1-A"), 80871, "$0.72", "USB-C receptacle", True, "24-contact sockets for Thunderbolt")
part(3, 4, "USB-C plug of the bridge", "JAE DX07P024MJ1R1500", LCSC.format("C134112"), 1749, "$1.45", "Bridge plug", True)
_n = Counter(ffc_ways(n5, name) for name, _, n5, *_ in FFC_ROUTES)
_FPC = {6: "C224194", 8: "C88372", 10: "C324723", 14: "C324724", 16: "C324725", 20: "C2802370", 22: "C2889325", 30: "C324727", 34: "C424660"}
for ways in sorted(_n):
    part(3, 2 * _n[ways], f"Flat flex connector, {ways} contacts", f"Hirose FH34SRJ-{ways}S-0.5SH(50)", LCSC.format(_FPC.get(ways, "")) if ways in _FPC else "", "in stock", ASK, "FFC connector")
part(3, 25, "Coax jack MHF4: 14 at the radios, 11 on the antenna board", "I-PEX 20449-001E-03", "https://www.digikey.com/en/products/detail/i-pex/20449-001E-03/22109129", 108689, "$0.74", "MHF4 receptacle")
part(3, 18, "Coax jack U.FL: 9 on the rail's board, 9 on the antenna board", "Hirose U.FL-R-SMT-1(10)", LCSC.format("C88373"), 19319, "$0.22", "Cover socket")
part(3, 9, "SMA plug of the rail, one per jack", "Amphenol RF 132133", TP.format("132133"), 482, "$9.51", "Cover plug", True, "push-on SMA plugs: not found in any shop")
part(3, len(COVER_WHIPS) + 1, "SMA jack for the edge of the antenna board", "Cinch 142-0701-881", TP.format("142-0701-881"), 94, "$15.97", "Cover jack", True)
_c = Counter(COAX_BUY.values()) + Counter(COAX_BUY_COVER.values())
for (kind, inch), n in sorted(_c.items()):
    part(3, n, f"Coax cable {kind}, {inch} inch, 1.13 mm" + (" (its SMA bulkhead jack comes with nut and washer)" if "SMA" in kind else ""), f"Data Alliance, {inch} in", CABLES[kind], "in stock", CABLE_PRICE[kind],
         {"MHF4 to SMA jack": ("Pigtail", "MHF4 plug", "SMA bulkhead"), "MHF4 to U.FL": ("Cover coax", "Cover harness")}.get(kind, ()), False, "cables cut and crimped to length")
part(3, 3, "Blower plug on the hub board, 4 contacts", "Molex Pico-EZmate 78171-0004", LCSC.format("C588524"), 9171, ASK, "Lead connector", True)
part(3, 3, "Its mating housing", "Molex 78172-0004", TP.format("781720004"), 50793, "$0.19")
part(3, 12, "Crimp contacts of the housing (28 to 30 AWG)", "Molex 78172-0410", "https://uk.farnell.com/molex/78172-0410/contact-socket-28awg-crimp/dp/2751604", 39433, "GBP 0.11", "Lead (Front")
part(3, 1, "Wire for the rear and right blower, 28 AWG, 0.71 mm (reel)", "RS 841-7131", RS.format("hook-up-wire/8417131"), 223, "GBP 105.66 / 100 m", ("Lead (Rear", "Lead (Right"))
part(3, 1, "Wire for the two coils, 30 AWG, 0.61 mm (reel)", "RS 878-8247", RS.format("hook-up-wire/8788247"), ASK, "GBP 49.57 / 30 m", ("Lead (Proxmark3", "Lead (Flipper"))
part(3, 1, "Heading jack, 3.5 mm, 4 pole", "PJ-320D", LCSC.format("C431535"), 76222, "$0.05", "Heading jack (3.5", True)
part(3, 1, "Charger, 240 W, 48 V 5 A", "240 W USB-C PD 3.1 charger", "https://www.newegg.com/p/16J-02CB-01YM1?Item=9SIC7P6M9W6045", "can be ordered", "$159.90")
part(3, 1, "Charger cable, 240 W, 2 m", "UGREEN 240 W USB-C, 2 m", "https://uk.ugreen.com/products/ugreen-usb-c-to-usb-c-pd-3-1-240w-charger-cable?variant=45832614707506", "in stock", "GBP 8.99", ("USB-C PD 3.1 cable", "USB-C plug (charger"))

# ------------------------------------------------------------------ antennas: from PRODUCTS, so that model, simulation and list use the same ones
_use = Counter(q[4] for q in COVER_WHIPS) + Counter(q[7] for q in COVER_ELEMENTS) + Counter([GNSS_PATCH["product"], "YouLoop"])
_seen = {"ANT700": ("Cover whip (Kraken", "Cover whip (Flipper"), "ANT500": ("Cover whip (HackRF",), "YouLoop": ("YouLoop",), GNSS_PATCH["product"]: ("GNSS patch",)}
for name, n in _use.items():
    q = PRODUCTS[name]
    part(4, n, q["what"], f"{q['maker']} {name}", q["url"], q["stock"], q["price"], _seen.get(name, "Antenna element"))

# ------------------------------------------------------------------ fasteners: all A2 stainless, packs as sold
part(5, 11, "Screw M2x4, pan head, Torx (ISO 14583): top plate", "WF26458", WF.format("Bolts-Screws-Metric/Torx-Pan-Screw-M2x4-A2-Stainless"), 827, "GBP 1.16 / 20", "Screw M2x4", True)
part(5, 36, "Screw M2x5, pan head, Torx (ISO 14583): boards", "WF26459", WF.format("Bolts-Screws-Metric/Torx-Pan-Screw-M2x5-A2-Stainless"), 1402, "GBP 1.21 / 20", "Screw M2x5", True)
part(5, 4, "Screw M2x8, pan head, Torx (ISO 14583): Linux computer", "WF26461", WF.format("Bolts-Screws-Metric/Torx-Pan-Screw-M2x8-A2-Stainless"), 4005, "GBP 0.91 / 15", "Screw M2x8 (Linux", True)
part(5, 4, "Screw M2x12, pan head, Torx (ISO 14583): into the Mac's studs", "WF26463", WF.format("Bolts-Screws-Metric/Torx-Pan-Screw-M2x12-A2-Stainless"), 2495, "GBP 1.20 / 15", "Screw M2x12", True)
part(5, 6, "Screw M2x6, countersunk, Torx (ISO 14581): jaws", "WF26586", WF.format("Bolts-Screws-Metric/Torx-Countersunk-Screw-M2x6-A2-Stainless"), 1463, "GBP 1.52 / 30", "Screw M2x6 countersunk", True)
part(5, 8, "Screw M2x8, socket head (ISO 4762): latches, bridge, cover bracket", "WF2330", WF.format("Bolts-Screws-Metric/Socket-Head-Cap-Allen-Screw-M2x8-A2-Stainless"), 703, "GBP 0.96 / 8", "Screw M2x8 socket head", True)
part(5, 2, "Screw M2.5x12, socket head (ISO 4762): cover hinge", "WF2338", WF.format("Bolts-Screws-Metric/Socket-Head-Cap-Screw-M2.5x12-A2-Stainless"), 4763, "GBP 1.20 / 8", "Screw M2.5x12", True)
part(5, 32, "Washer M2, narrow (DIN 433): 12 under board screws, 20 as spacers of the Linux computer (five on each screw)", "WF10619", WF.format("Metric-Washers/For-Cheesehead-Washer-M2-A2-Stainless"), 9744, "GBP 1.44 / 40", ("Washer DIN 433 M2", "Linux spacer"), False, "four turned spacers of a length not found in any shop")
part(5, 4, "Washer M2, wide, 7 x 0.8 mm (DIN 9021): under the stud bolts", "WF86841", WF.format("Metric-Washers/DIN-9021-Washer-M2-A2-Stainless"), 4680, "GBP 1.41 / 30", "Washer DIN 9021 M2", True, "a 0.6 mm washer: this size is only sold 0.8 mm thick")
part(5, 2, "Parallel pin 1.5 x 3 mm (ISO 2338): front jaws", "WF49288", WF.format("Pins-and-Clips/Dowel-Pin-Parallel-Pin-1.5x3-with-m6-fit-A1-Stainless-Steel"), 926, "GBP 1.67 / 4", "Locating pin", True)
part(5, 2, "Parallel pin 1 x 8 mm (ISO 2338): latch pawls", "WF49145", WF.format("Pins-and-Clips/Dowel-Pin-Parallel-Pin-1x8-with-m6-fit-A1-Stainless-Steel"), 1653, "GBP 1.90 / 4", "Latch pin", True)
part(5, 1, "Parallel pin 5 x 8 mm (ISO 2338): cover hinge, left", "WF49240", WF.format("Pins-and-Clips/Dowel-Pin-Parallel-Pin-5x8-with-m6-fit-A1-Stainless-Steel"), 196, "GBP 1.81 / 2", "Hinge pin (left", True)
part(5, 2, "Compression spring 2.75 x 15.7 mm, wire 0.25, 0.18 N/mm: latches", "RS 082-1245", RS.format("compression-springs/0821245"), 528, "GBP 6.94 / 10", "Latch spring", True, "a 2.6 mm spring with 0.3 mm wire")
part(5, 1, "Tube 9 x 7 mm, stainless, cut to 8 mm: cover hinge, right", "Eowpower capillary tube 9 mm OD 7 mm ID", "https://www.amazon.com/Eowpower-Pieces-Stainless-Capillary-Tubing/dp/B0C3CWLJ7R", ASK, ASK, "Hinge pin (right", True)

# ------------------------------------------------------------------ cooling
part(3, 1, "microSD card, 32 GB: Flipper Zero circuits", "SanDisk SDSQXAF-032G-GN6MA", RS.format("sd-cards/2836582"), 1599, "GBP 30.08")
part(6, 2, "Blower 30 x 30 mm: rear and right", "Delta ND35B00", "https://www.digikey.co.uk/en/products/detail/delta-electronics/ND35B00/11201161", 985, "GBP 12.10", ("Rear blower", "Right blower"))
part(6, 1, "Blower 50 x 50 x 5 mm: front", "Sunon EG50040S1-CJ60-S9A", "https://www.equipspares.com/product/eg50040s1-cj60-s9a-sunon-5vdc-50mm-laptop-cooling-blower", "in stock", "$25.99", "Front blower", False, "Sunon EG50040S1-CG61-S9A: not found in stock")
_HP = {150: ("ATS-HP-D5L150S53W-122", 974, "$5.49"), 200: ("ATS-HP-D5L200S40W-007", 50, ASK), 250: ("ATS-HP-D5L250S32W-124", 100, ASK), 300: ("ATS-HP-D5L300S25W-008", 222, ASK)}


for mm, n in sorted(Counter(min(HEAT_PIPE_STOCK, key=lambda q: abs(q - fits.pipe_length(pts))) for _, pts in HEAT_PIPES).items()):
    part(6, n, f"Heat pipe, sintered copper, round 5 mm, {mm} mm long (pressed to 1.7 mm and bent by hand)", _HP[mm][0], f"https://www.trustedparts.com/en/part/advanced-thermal-solutions/{_HP[mm][0]}", _HP[mm][1], _HP[mm][2],
         "Heat pipe", False, "pipes cut to length: sealed pipes cannot be cut")
part(6, 1, "Thermal putty, 30 g, 8 W/mK", "t-Global TG-N8000-30", "https://www.digikey.co.uk/en/products/detail/t-global-technology/TG-N8000-30/21572751", 34, "GBP 39.36", "Thermal putty", False, "t-Global TG-PP10: not found in stock")
part(6, 1, "Conformal coating, acrylic, 200 ml can: repairs, and the RFID coils once they are tuned (hardware/coating.md)", "Electrolube HPA200H", RS.format("conformal-coatings/2909476"), 876, "GBP 14.78")
part(6, 1, "Conductive epoxy: heat pipes in their grooves, HackRF fence", "RS 918-5006", RS.format("adhesives/9185006"), 16, "GBP 111.47", "HackRF shield fence")
part(6, 1, "Thermal epoxy: pedestals, fins", "RS 181-0363", RS.format("adhesives/1810363"))

# ------------------------------------------------------------------ materials
_ALU = "https://www.scalemodelshop.co.uk/albion-alloys-aluminum-sheet-{}/"
part(7, 1, "Aluminium 0.28 mm: fins", "Albion Alloys SM10M", _ALU.format("sm10m"), "in stock", "GBP 6.00 / 2 sheets", "Fin stack")
part(7, 1, "Aluminium 0.5 mm: front duct, plenum", "Albion Alloys SM5M", _ALU.format("sm5m"), "in stock", "GBP 6.00 / 2 sheets", ("Front duct", "Plenum duct"))
part(7, 1, "Aluminium 0.8 mm: exhaust deflector", "Albion Alloys SM3M", _ALU.format("sm3m"), "in stock", "GBP 6.60 / 2 sheets", "Exhaust deflector")
part(7, 1, "Neoprene sponge 1.5 mm, 1 x 2 m: jaw liners and stops", "RS 733-6731", RS.format("rubber-sheets/7336731"), 109, "GBP 13.90", "Jaw ", False, "1.2 mm PORON foam: not found in small sheets")
part(7, 1, "Silicone 0.5 mm, 1 x 1 m: strips under the Mac's feet", "RS 020-5472", RS.format("rubber-sheets/0205472"), 26, "GBP 241.90", "Silicone rail")
part(7, 1, "Felt 1.2 mm, self-adhesive, 22 x 22 cm: six pads between cover and lid", "Oh Sew Crafty adhesive felt sheet 1.2 mm", "https://ohsewcrafty.co.uk/home/52536-adhesive-felt-sheets-22cm-x-22cm-polyester-fabric-12mm-thick.html", "in stock", "GBP 0.65", "Cover pad")
part(7, 4, "Bumper foot 19.1 x 4.1 mm (one pack of 40): under the sled", "3M SJ-5744", "https://www.newark.com/3m/sj-5744-black/feet-adhesive-4-1-mm-19-1mm/dp/95B2997", "in stock", ASK, "Sled foot", True, "4.0 mm feet of no named make")
part(7, 4, "Bumper foot 7.9 x 2.2 mm (one card of 80): on the cover", "3M SJ5302", "https://www.newark.com/3m/sj5302bi/standoff-dome-adhesive-7-9-mm/dp/76AJ0448", "in stock", "$10.34", "Cover foot", True)
part(7, 1, "Ferrite sheet 0.3 mm, three layers: behind the two RFID coils", "Wurth 364003", "https://www.trustedparts.com/en/part/wurth-elektronik/364003", 211, "$32.68", "Ferrite", False, "Wurth 354003: made for wireless charging, it turns a good part of the 13.56 MHz field into heat")
part(7, 1, "Foam core 10 mm, 75 kg/m3: antenna cover (slit in two layers with a fine saw, never a hot wire: PVC foam gives off acid fumes, 6.6 and 3.4 mm)", "Easycell 75, 10 mm", "https://www.easycomposites.co.uk/easycell75-closed-cell-pvc-foam", "in stock", "GBP 5.75", "Cover core", False, "10.6 mm foam: not a stock thickness")
part(7, 1, "Glass cloth 200 g: joints of the cover's tray", "Easy Composites 200 g 2/2 twill", "https://www.easycomposites.co.uk/200g-22-twill-woven-glass-cloth", "in stock")
part(7, 1, "Foam tape 19 mm x 3 m x 1.1 mm: boards without holes, blowers", "3M VHB 4941", RS.format("foam-tapes/1848206"), "in stock", "GBP 12.88")
part(7, 1, "Plastic fibre 1.5 mm, 10 ft: light pipe of the radio silence LED", "Edmund Optics 02-535", "https://www.edmundoptics.com/p/1500mum-optical-grade-plastic-optical-fiber-unjacketed/68/", "20 or more", "$2.75 / ft", "Radio silence light pipe")
part(7, 1, "TPU filament 85A: the cover's straps", "NinjaTek NinjaFlex 1.75 mm", "https://3dprintingusa.com/products/midnight-black-ninjatek-ninjaflex-tpu-85a-1-75mm-0-5-kg", ASK, ASK, "Cover strap")

# ------------------------------------------------------------------ made to our drawings by a service that takes orders online
_MADE = "made to order"
part(7, 1, "Enamelled copper wire 0.2 mm, 100 m: the 125 kHz windings of both RFID coils (about 9 m)", "Elektrisola POLYSOL 155 1X0.20 MM HG, RS 283-6447", RS.format("copper-wire/2836447"), 2900, "GBP 7.40")

part(8, 1, "Milled aluminium 6061: base plate with pocket walls and pedestals, side walls, top plate. Conductive finish (chromate conversion), never plain anodising: the pocket walls are the boards' shield and ground", "JLCCNC, 6061, conductive conversion coating", JLC_CNC, _MADE, "by quote", ("Base plate", "Side walls", "Top plate", "Pocket wall", "Pedestal"))
part(8, 1, "Milled aluminium 6061, black anodised: jaws, latch blocks, bridge, hinge base, bracket", "JLCCNC, 6061 black anodised", JLC_CNC, _MADE, "by quote", ("Jaw FL (", "Jaw FR (", "Jaw RL (", "Jaw RR (", "Latch block", "Bridge (", "Cover hinge base", "Cover bracket"))
part(8, 2, "Milled POM: latch pawls", "JLCCNC, POM", JLC_CNC, _MADE, "by quote", "Latch pawl", True)
part(8, 1, "Milled POM: strain relief of the cover's cables", "JLCCNC, POM", JLC_CNC, _MADE, "by quote", "Cover clamp", True)
part(8, 2, "Milled polycarbonate: windows over the RFID coils", "JLCCNC, PC", JLC_CNC, _MADE, "by quote", "RF window", True)
part(8, 4, "Turned stainless SUS304: stud screws with the Mac's own thread (about M1.7 x 0.35; measure one first)", "JLCCNC, SUS304", JLC_CNC, _MADE, "by quote; ask whether they cut this thread", "Stud screw", True)
part(8, 1, "Milled FR4: tray, inner skin and loop door of the antenna cover", "JLCCNC, FR4", JLC_CNC, _MADE, "by quote", ("Cover tray", "Cover inner skin", "Cover loop door"))
part(8, 1, "Printed nylon: rail and loop bay of the antenna cover", "JLC3DP, PA12-GF", JLC_3D, _MADE, "by quote", ("Cover rail (", "Cover loop bay"))
part(8, 1, "Circuit boards: dock, USB hub, modem carrier, LoRa carrier, Flipper Zero circuits, HackRF front end, Linux carrier, heading jack, two RFID coils, antenna board, rail board, glued tabs", "JLCPCB", JLC_PCB, _MADE, "by quote",
     ("Dock board", "USB 2.0 hub", "LTE + GNSS modem", "LoRa node", "Flipper Zero (its", "HackRF front end", "Linux computer carrier", "Heading jack board", "RFID coil board", "Cover board", "Cover rail board", "MHF4 tab", "FFC tab"))
part(8, len(FFC_ROUTES), "Flat flex cables, two layers, 0.15 mm, stiffened ends", "JLCPCB flex", JLC_PCB, _MADE, "by quote", "FFC (", True)

# objects of the 3D file that are not parts of the sled: the Mac, the scene, free space, and second views of a part already counted
NOT_PARTS = ("Linux carrier parts", "Mac ", "MacBook", "Display", "Floor", "Camera", "Keep-out", "Keyboard", "Keycaps", "proto", "Raised whip", "Speaker", "Touch ID", "Trackpad", "Flipper Zero body", "HackRF Pro PCB (real, reference", "Small parts")


def problems():
    bad = [f"shopping list: {v} on one of our boards has no part number and link" for v in _dock_missing]
    for r in ROWS:
        if not re.fullmatch(r"https://[\w.-]+/\S*", r["url"]) or r["url"].endswith("/.html"):
            bad.append(f"shopping list: {r['what']} has no link")
    return bad


def uncovered(names):
    """names: every object of the 3D model that is not decoration. What is in the model but not on the list, or in another number."""
    bad, hits = [], defaultdict(int)
    for n in names:
        if n.startswith(NOT_PARTS):
            continue
        rows = [k for k, r in enumerate(ROWS) if r["covers"] and n.startswith(r["covers"])]
        if not rows:
            bad.append(f"shopping list: {n} is in the model but nobody says where to buy it")
        for k in rows:
            hits[k] += 1
    bad += [f"shopping list: {r['qty']} x {r['what']}, but the model has {hits[k]}" for k, r in enumerate(ROWS) if r["count"] and hits[k] != r["qty"]]
    return bad


def write():
    head = ["Quantity", "Part", "Part number", "Link", "Stock when checked", "Price without tax", "Replaced"]
    with open(ROOT / "hardware/shopping_list.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Group", *head])
        w.writerows([r["group"], r["qty"], r["what"], r["number"], r["url"], r["stock"], r["price"], r["was"]] for r in ROWS)
    out = [f"""# Shopping list

Generated by `scripts/bom.py`. Do not edit by hand. The same list as a table for a spreadsheet: [`hardware/shopping_list.csv`](../hardware/shopping_list.csv).

**Every part of the design, down to the washers, has a page where it can be bought or ordered.** A part without one was replaced, and the model,
the wiring and the dock's circuit diagram were changed to fit the new part. `check_model.py` fails if a part of the 3D model is missing here.

Stock and prices are what the shops' pages showed on {CHECKED} or, for some pages, in a copy a few weeks old. "{ASK}" means that the figure was not noted. Look again before you order.
LCSC and TrustedParts links: part number and stock come from a daily index of the shop or from its search page, not from opening every page; six LCSC pages were opened as a spot check and all matched.
Nothing has been ordered, and no part has been held in hand.

**What this list cannot promise**

- **No engineer has reviewed the circuits behind it.** All eight boards of our own have [circuit diagrams](../hardware/boards/README.md) down to the last resistor, but none was built. The matching parts of the
  two RFID coils are calculated and have bridges to trim them. The dock and the seven boards have one table each for their small parts, so some parts appear in both.
- **Parts made to our drawings** (last table) come from services that take orders online. They quote after you upload the files.
- **The four stud screws** need the Mac's own thread, about M1.7 x 0.35. Nobody sells them ready-made. Measure one of your screws and ask the shop whether it cuts that thread; if it does not, the studs have to go to a local watch or instrument maker.
- **Scarce parts** (100 or fewer on the page): buy them first.
""", "## What was replaced", "", "| Now | Instead of |", "|---|---|"]
    out += [f"| {r['number']} ({r['what']}) | {r['was']} |" for r in {r["was"]: r for r in reversed(ROWS) if r["was"]}.values()][::-1]
    few = [r for r in ROWS if isinstance(r["stock"], int) and r["stock"] <= 100]
    out += ["", "## Buy these first", "", "| Part | Stock |", "|---|---|", *(f"| [{r['number']}]({r['url']}) | {r['stock']} |" for r in sorted(few, key=lambda r: r["stock"])), ""]
    for g in (GROUPS[k] for k in ORDER):
        out += [f"## {g}", "", "| Qty | Part | Part number and link | Stock | Price |", "|---|---|---|---|---|"]
        out += [f"| {r['qty']} | {r['what']} | [{r['number']}]({r['url']}) | {r['stock']} | {r['price']} |" for r in ROWS if r["group"] == g] + [""]
    (ROOT / "docs/shopping_list.md").write_text("\n".join(out))


if __name__ == "__main__":
    write()
    for p_ in problems():
        print("FAIL", p_)
    print(f"{len(ROWS)} rows, {sum(r['qty'] for r in ROWS)} pieces written to docs/shopping_list.md and hardware/shopping_list.csv")
