"""The temperatures each part of our eight boards is made for, C: (pattern of its order number, coldest, hottest, basis, where it is the limit).

basis: D = the maker's data sheet or order code, T = usual for its kind. Where the maker gives a junction temperature the row says 125 or 150; for all
others it is the air or board around the part. scripts/bom.py has the order numbers, sim/s13_climate.py compares the ranges with the heat model."""
import re

RANGES = [
    # small parts
    (r"^(Uniroyal|UNI-ROYAL|(FOJAN )?FRC0402|RC-02|Yageo (RC|SR|PE)|Vishay CRCW|LCSC C(2904234|49164933|7419996|7420012|201283)|\d.* shunt)", -55, 155, "D", "resistor"),
    (r"^(Murata (GRM155C|GRM1555C|GRM1885C|GCM1885C|GRT1555C)|Yageo CC\w+NPO|TDK CGA\w+C0G|TCC0603COG)", -55, 125, "D", "C0G capacitor"),
    (r"^(Yageo CC\w+X7R|Murata (GRM155R6|GCM32EC7|GRM32EC7)|TCC0603X7R|Samsung CL05B)", -55, 105, "D", "X7R, X7S and X6S capacitor"),
    (r"^(Samsung CL(05|10|21|32)A|Yageo CC\w+X5R)", -55, 85, "D", "X5R capacitor"),
    (r"^KEMET T52", -55, 105, "D", "polymer capacitor"), (r"^Vishay IHLP", -55, 155, "D", "coil, its own heat included"),
    (r"^(Sunlord|Murata LQ)", -40, 105, "D", "coil"), (r"^Murata NCP15", -40, 125, "D", "temperature sensor"), (r"^(YXC|Seiko)", -40, 85, "D", "crystal"),
    (r"^ams OSRAM", -40, 100, "D", "LED"), (r"^C&K PCM12", -40, 85, "D", "switch"),
    # power
    (r"^(Infineon|TI CSD|Vishay SI|2N7002|AO3400|BSS138|BC846|Nexperia|1N4148|Diodes|BZT52|SMF24|MDD SMBJ|SRV05)", -55, 150, "D", "MOSFET, transistor or diode, junction"),
    (r"^TI (LM5177|TPS2594|TPS62933|TPD4S480|TVS)", -40, 125, "D", "junction"), (r"^(TPS62933|TLV1117|TPS25221|EMC2303)", -40, 125, "D", "junction"),
    (r"^TI TPS26750", -40, 85, "D", "USB PD controller"), (r"^LTC4364I", -40, 85, "D", "I grade"), (r"^(AP2112|TPS2553D)", -40, 85, "D", "regulator, load switch"), (r"^TI TMP390", -55, 130, "D", "temperature switch"), (r"^TI TL431AI", -40, 85, "D", "voltage reference, I grade"),
    # logic, USB, processors
    (r"^(SN74|LMV331|TLV803|TLV9002)", -40, 125, "D", "logic, comparator"), (r"^(PCA9535|TCA9534|FSUSB42|FT230|Microchip|USB2514BI|USB2517I|STM32\w+6$)", -40, 85, "D", "industrial grade"),
    # radio
    (r"^(CC1101|HMC849A|TDK HHM|RAK4630|Quectel)", -40, 85, "D", "radio"), (r"^ST25R3916B-A", -40, 105, "D", "radio"), (r"^(pSemi|ADL5904)", -40, 105, "D", "radio"), (r"^Mini-Circuits (L|H)FCN", -55, 100, "D", "filter"),
    (r"^Mini-Circuits TSS2", -40, 85, "D", "amplifier"), (r"^Skyworks", -55, 150, "D", "limiter, junction"), (r"^Tai-Saw", -30, 85, "D", "1090 MHz filter"), (r"^Murata LXRW", -30, 85, "D", "tuning capacitor of the NFC coil"),
    # sockets
    (r"^(Hirose DF40)", -35, 85, "D", "board connector"), (r"^Harwin S7101", -55, 125, "D", "spring contact"), (r"^(SHOU HAN|TF-01A)", -25, 85, "T", "card socket"),
]


def range_of(number):
    for pattern, low, high, basis, what in RANGES:
        if re.search(pattern, number):
            return low, high, basis, what
    raise KeyError(f"no temperature range known for {number}")
