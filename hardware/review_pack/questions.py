"""What we ask the engineer, riskiest first, and what we settled ourselves. Used by build.py. Every number comes from the reports beside the boards.

QUESTIONS: group, title, where, what is drawn, why we doubt it, what we ask. SETTLED: what was open before, what we did, how sure that is."""

GROUPS = {
    "A": ("Could destroy something", "The sled feeds a laptop with up to 140 W from a charger of up to 48 V. Mistakes here cost the laptop, not just the board."),
    "B": ("Could keep the sled from working", "The boards would survive, but the sled would not start, would drop out, or would need another board run."),
    "C": ("Could make it work badly", "Reception and heat. Mostly to be settled on the first boards."),
}

QUESTIONS = [
    ("A", "One broken MOSFET can put 48 V on the Mac", "Dock, sheets 1 to 3: gates U4 (charger), U9 (Mac's charging port), U14 (Mac's data port), U10",
     "The charger (up to 48 V) and 5 V from two ports of the Mac each reach the rail VSYS through an LTC4364-2 with two MOSFETs back to back. The way back from the charging port (U9) is held off by a transistor (U10) whenever the way out (U8) is on. "
     "The reverse blocking is fast enough by our calculation: 1.5 µs at 30 V/ms lets VSYS rise by less than 0.1 V.",
     "If Q8 or Q11 fails short, the body diode of its partner carries VSYS straight to the Mac. We added no second barrier.",
     "Is one failing MOSFET a case you would design for here? If so, what would you add?"),
    ("A", "Voltage sent to the Mac depends on software, within two steps", "Dock, sheets 2, 5 and 6: U17 (LM5177), U20 (STM32G0B1), U8, U36",
     "The PD controller agrees a voltage with the Mac (5, 9, 15, 20 or 28 V). The microcontroller sets the converter with a 160 kHz signal on DTRK. In hardware, U8 clamps at about 23 V, and at about 30 V only while the PD controller itself signals an extended contract (above 20 V).",
     "A firmware fault can therefore no longer send 28 V to a Mac that agreed 20 V or less, but it can still send 20 V while 5 V is agreed.",
     "Does the TPS26750's own overvoltage limit cut the port off in that case, as we have it wired? Is that enough?"),
    ("A", "Charger input: please confirm the new parts", "Dock, sheets 1 to 3: Q2 (Infineon ISC035N10NM5LF2), U33 to U35 (TI TVS5200)",
     "While a charger steps from 5 to 48 V, Q2 carries the load for about 10 ms, <b>35 W and 124 mJ at worst</b>. It is now a MOSFET made for linear use: 7.4 A at 50 V for 10 ms with a case at 25 °C, by our reckoning 185 W with a case at 100 °C. "
     "Each USB-C socket has a TVS5200 on its supply line (stands 52 V, clamps below 60 V). The other MOSFETs are rated 60 V.",
     "The derating with heat is our own straight-line estimate, and the clamping was compared with data sheets, not simulated with a real cable.",
     "Do you agree with both choices?"),

    ("B", "Must the Mac stay USB host while it is being charged?", "Dock, sheet 2: U6 (TPS26750), J2",
     "The dock is the power source on the Mac's charging port, and the HackRF's USB runs over the same plug. The PD controller asks for a data role swap so that the Mac is the host.",
     "If the Mac refuses, the HackRF has no USB. We have no measurement on a real Mac.",
     "Have you seen this work with macOS? It can be tried with TI's evaluation board before anything is ordered."),
    ("B", "Both LM5177 converters", "Dock, sheets 4 and 5: U15, L1 (5.12 V, 8 A) and U17, L2 (5 to 28 V, 5 A), 400 kHz",
     "Compensation after TI's example, calculated by hand: crossover about 6 kHz (5 V) and 5 to 13 kHz (Mac). Slope resistors 60.4 kΩ and 88.7 kΩ. The gate tracks are 12 to 20 mm long. "
     "New: 100 nF 2.8 mm from the switches on each converter's switched side, and 2.2 Ω in the gates that make the fast edges (HO1 and LO2).",
     "Nothing was simulated: not the loop, not the ringing, not the noise. Sensitive radios sit next to this board.",
     "Please check with TI's design calculator, and look at the hot loops and the current-sense wiring. Would you add places for snubbers?"),
    ("B", "5 V supply: planned for 8 A, asked for 9 A at worst", "Dock, sheets 4 and 7: U15, U27 to U30",
     "All loads at their peak at once need about 9 A. The firmware keeps the planned load below 8 A. If it fails, the converter does not limit at once: its peak coil current limit lies between 12.8 and 19.5 A, which covers 9 A.",
     "The coil and the switches would then run hotter than planned.",
     "Is this acceptable for a rare case?"),
    ("B", "USB PD controllers", "Dock, sheets 1 to 3: U2, U6, U12 (TPS26750)",
     "Three TPS26750, told apart by start-up straps, share one I2C bus. All start as 'always enable sink'.",
     "The settings still have to be made with TI's tool; straps and addresses come from the data sheet and were never tried.",
     "Are the straps right for a dead-battery start on all three ports?"),
    ("B", "Footprints to compare with the makers' drawings", "HackRF front end U3; dock J1 to J3, Q2, U33 to U35; LoRa U1; Flipper Zero J4",
     "<b>TSS2-53LNB+</b> (U3): a general 2 x 2 mm DFN-8 with a 0.8 x 1.6 mm middle pad; Mini-Circuits' own pattern (case MC3007, PL-760) was not readable for us. "
     "<b>USB4500-03</b> (J1 to J3): public libraries differ by 0.3 mm in the place of the contacts. <b>TVS5200</b> (VEB0006A) and <b>ISC035N10NM5LF2</b> (TDSON-8) are new and drawn from the numbers in their data sheets. "
     "<b>RAK4630</b> and the <b>TF-01A</b> microSD socket come from a single library each.",
     "A wrong footprint means a new board run.",
     "Please compare these six with the drawings. Our own footprints are in the folders dock.pretty and boards.pretty."),

    ("C", "HackRF front end: signal path", "HackRF front end, sheet 1 and layout",
     "22 dB amplifier, limiter, detector and switches on 42 x 15 mm. The line from the amplifier back to the guard is <b>38 mm long with four vias</b>. The amplifier needs a 47 nH coil at its input, which costs reception below 80 MHz (1.4 dB at 100 MHz, 9 dB at 60 MHz).",
     "Crosstalk, oscillation and matching were not simulated.",
     "Is the amplifier stable in this layout, with filters and an open antenna at its input? Would you add shielding?"),
    ("C", "The HackRF's guard in its first 0.2 µs", "HackRF front end, sheets 1 and 2: U4 (SKY16602), U5 (ADL5904), U9 (HMC849A)",
     "The HackRF survives -5 dBm. The detector now trips at about -10 dBm, and at -7 dBm in the worst case (one ADL5904 differs from the next by 2.5 dB). It opens the last switch after about 0.16 µs.",
     "Until then only the limiter protects, and it lets about +6 dBm through: 10 dB above the limit in the HackRF's papers, for a fraction of a microsecond.",
     "Would you accept that? If not, which limiter would you put behind an amplifier with a 50 Ω output?"),
    ("C", "Second ground layer of the dock", "Dock layout, layer 5 (In4), left end up to x = 32 mm",
     "At the left end the ground layer above the power parts also carries some tracks.",
     "The currents of the ports and gates return through this area.",
     "Is the ground there still good enough?"),
    ("C", "Heat", "USB hub U3; Flipper Zero U8; dock Q12 to Q19",
     "The hub's 3.3 V regulator (TLV1117LV33) turns 0.34 W into heat by our estimate, 0.8 W at most; at about 63 °C/W that is 50 °C above the air in its pocket. The Mac's supply loses 0.53 W in the dock's copper at 5 A. The hottest via carries 2.2 A, at the hub's fuse.",
     "Only the dock was included in a heat model (converter switches 55 °C, controllers 65 °C in a 25 °C room). The boards sit in closed pockets.",
     "Do you see a hot spot we missed?"),
    ("C", "RFID coils", "RFID coils; Flipper Zero, sheets 3 and 4",
     "Matching parts are calculated for coils in open air, with a guess for ferrite and aluminium around them (Flipper Zero 13.56 MHz: 0.56 µH calculated, matched for 0.65 µH).",
     "They will be wrong. We do not know how the Proxmark3 RDV4 expects its antennas to be tuned.",
     "How would you measure and trim them, and is there room for the range of values you expect?"),
]

SETTLED = [
    ("Charger's MOSFET might burn while the charger steps up", "A MOSFET made for linear use at Q2, with five times the power in hand. The rule check now refuses any other.", "calculated, see question 3"),
    ("No surge diodes on the USB-C supply lines", "A TVS5200 at each of the three sockets.", "data sheets, see question 3"),
    ("Small cables behind a 5 A fuse", "Every output of the USB hub now has its own limit: TPS2553 with 33 kΩ (0.72 to 0.87 A) for cables of 1 A, 60.4 kΩ (0.39 to 0.50 A) for the heading jack, TPS25221 with 24 kΩ (2.1 to 2.4 A) for the modem.", "limit formulas of the data sheets"),
    ("28 V for a Mac that agreed 20 V", "A clamp in two steps at U8, switched by the PD controller and not by the firmware.", "calculated, see question 2"),
    ("Thin reserve when the charger is pulled", "Five more 10 µF capacitors on the 48 V rail. From 20 V they last 0.55 ms; 0.40 ms are asked for, shedding takes 0.20 ms.", "calculated; measure on the first board"),
    ("No reset chip on the hubs", "TLV803S on the USB hub and the modem carrier. The dock's microcontroller does it there.", "as Microchip advises"),
    ("Capacitors far from the PD controllers", "The regulators' capacitors now stand 1.6 to 5 mm from their pins. Those on the CC lines (0.5 to 8 mm) only slow down 300 kHz signals, where a few millimetres do not matter.", "measured in the layout"),
    ("Fuse of the hub's cable against the modem's bursts", "Kept at 665 Ω, 4.45 to 5.45 A. The lowest limit meets the load only with every radio at its peak at once, and 0.6 ms bursts pass by the timer.", "calculated"),
    ("HackRF's guard might trip too late", "Threshold 49 mV instead of 62 mV: -10 dBm, at worst -7 dBm.", "data sheet, set it with a signal generator"),
    ("50 Ω and 90 Ω lines", "Solved for real stacks of JLCPCB. 0.15 mm wide is 48.4 Ω and the USB pairs are 86 Ω on JLC06161H-3313; the front end's lines are now 0.28 mm, 48.9 Ω on the 7628 stack.", "2-D field solver of our own, tested against a formula to 1 %"),
    ("USB pairs of unequal length", "Bends in the shorter line. At 480 Mbit/s the largest differences are now 7.4 mm (Linux, dock), 5.9 mm (LTE, hub) and 5.2 mm (KrakenSDR, dock), all others below 2.2 mm. 7.4 mm are about 50 ps, 2.4 % of a bit.", "measured in the layout"),
    ("Tracks under the modem", "No track, via or copper is left on the module's face under its middle, which Quectel reserves.", "place of the reserved area read from the gap in the pads"),
]
