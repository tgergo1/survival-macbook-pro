"""What we ask the engineer, riskiest first, and what we settled ourselves. Used by build.py. Every number comes from the reports and programs beside the boards.

QUESTIONS: group, title, where, what is drawn, what is left to doubt, what we ask. SETTLED: what was open, what we did, what that rests on."""

GROUPS = {
    "A": ("Could destroy something", "The sled feeds a laptop with up to 140 W from a charger of up to 48 V. Two barriers and a voltage limit without software now stand between them. A mistake there costs the laptop, not just the board."),
    "B": ("Could keep the sled from working", "The boards would survive, but the sled would not start, would drop out, or would need another board run."),
    "C": ("Could make it work badly", "Reception and tuning. To be settled on the first boards."),
}

QUESTIONS = [
    ("A", "What keeps the charger's 48 V away from the Mac", "Dock, sheets 2, 3 and 9: gates U9, U14; second barriers Q20, U39, U40 and Q21, U41, U42",
     "Each of the Mac's two ports can feed the rail VSYS with 5 V, and that rail carries up to 48 V when a charger is there. Between them stand <b>two barriers that share no part</b>: an LTC4364-2 with two MOSFETs back to back, "
     "and behind it an 80 V P-channel MOSFET that a single transistor holds open only while VSYS is low. It closes between 6.3 V (hot) and 9.5 V (cold), needs no supply and no software, and a broken one is reported on GATE_FLT_N. "
     "The firmware then keeps the charger out until it is pulled.",
     "One MOSFET that fails short, in any place, leaves the Mac's ports at 5 V: worked out from the diagram, and run in an emulator with each of the four broken in turn. It was never tried on real parts.",
     "Do you see a single fault that defeats both barriers? On the first board we would short Q8 and then Q11, put 48 V on VSYS and measure both ports before any laptop is connected. Is that test enough?"),
    ("A", "The highest voltage the Mac can get", "Dock, sheets 2, 5 and 9: gate U8, steps U36 to U38; PD controller U6; converter U17",
     "The gate to the Mac's charging port limits the port to <b>5.9, 10.2, 16.5, 21.8 or 30.4 V</b>, for contracts of 5, 9, 15, 20 and 28 V. The PD controller's own outputs choose the step, not the microcontroller. "
     "They tell the place of the contract in the list of offers, so the firmware keeps every voltage in its place. A step opens about 36 ms and closes about 20 ms after the contract.",
     "The steps hang on the PD controller's settings (dock/pd_settings.md), which were written from TI's manual and never loaded into a chip. With an empty memory the port stays below 5.9 V.",
     "Are events 8, 9, 10 and 92 the right ones for GPIO2, 3, 6 and 0? Do the times suit a Mac that changes its contract?"),

    ("B", "Both LM5177 converters on the first board", "Dock, sheets 4 and 5: U15, L1 (5.12 V, 11.8 A) and U17, L2 (5 to 28 V, 5 A), 400 kHz",
     "Worked out over all input voltages, loads and part tolerances: phase margin <b>46 to 70°</b>, gain margin 11 dB or more, crossover 5.6 to 20.5 kHz. The 5 V move by 3.3 % at most when the load drops from full to a tenth. "
     "Switches with their packages and the board's loops in ngspice: 58 V at most at the 80 V MOSFETs, ringing gone after 40 ns. Snubbers and gate resistors are in place.",
     "Loop inductances are estimates from the layout, the capacitors' loss under voltage comes from makers' curves, and radiated noise was not worked out.",
     "Would you check hot loops and current-sense wiring in the layout? We would then measure loop, ringing at SW1 and SW2, and the noise the Airspy hears."),
    ("B", "Will the Mac stay USB host while it is being charged?", "Dock, sheets 2, 6 and 7: U6 (TPS26750), U44 (FSUSB42)",
     "The dock powers the Mac's charging port, and the HackRF's USB runs over the same plug. The PD controller asks the Mac once a second to be the USB host. If it is not after 5 s, "
     "<b>U44 moves the HackRF to the hub on the data port</b>, where the Mac is the host in any case. The KrakenSDR then has to run on the Linux computer, as it normally does.",
     "The sled works either way. We just do not know which way macOS goes.",
     "Have you seen this with macOS? It can be tried with TI's evaluation board TPS26750EVM before anything is ordered."),
    ("B", "Footprints not yet compared with a maker's drawing", "HackRF front end U3; dock J1 to J3; LoRa U1; Flipper Zero NFC varactors",
     "All others agree with the makers' numbers or with KiCad's library. Left are: <b>TSS2-53LNB+</b> (U3): pads agree with the data sheet, the middle pad is ours (0.8 x 1.6 mm, Mini-Circuits' pattern PL-760). "
     "<b>USB4500-03</b> (J1 to J3): agrees with GCT's drawing except for the distance from the contact row to the front tabs, ours is 5.35 mm. <b>RAK4630</b> (LoRa U1): from one library. <b>LXRW19V</b> (Flipper Zero): order of the pads.",
     "We could not open these drawings from where we work.",
     "Please compare these four with the drawings. Ours are in the folders dock.pretty and boards.pretty."),

    ("C", "HackRF front end: what to measure", "HackRF front end, sheet 1 and layout",
     "22 dB amplifier, two limiter stages, detector and switches on 42 x 15 mm. The way back from the amplifier now runs far from its input: by our estimate the loop through the board stays below <b>-31 dB at 1 GHz and -20 dB at 5 to 6 GHz, the amplifier's gain included</b>. So the gain moves by 0.9 dB at most and the board "
     "cannot make it oscillate. In the first 0.16 µs, before the last switch opens, diodes and pads hold the HackRF at about -6 dBm, -3.6 dBm at worst; it stands -5 dBm for ever.",
     "The amplifier needs a 47 nH coil at its input, which costs reception below 80 MHz (1.4 dB at 100 MHz, 9 dB at 60 MHz). The Airspy covers those bands.",
     "Would you add a shield can? We would measure gain, stability with an open input, and the guard's trip level (-10 dBm, at worst -7 dBm)."),
    ("C", "RFID coils: trimming on the first boards", "RFID coils; Flipper Zero, sheets 3 and 4",
     "The coils were worked out in place, with their ferrite and the aluminium round them: Flipper Zero 0.76 to 0.81 µH at 13.56 MHz and 45 to 49 µH at 125 kHz; Proxmark3 1.39 to 1.48 µH and 146 to 156 µH. "
     "The Flipper Zero's NFC chip tunes itself over that range with two varactors. All other resonances have solder bridges that add or remove capacitors.",
     "The field model was tested against two exact answers, not against a coil. How the Proxmark3 RDV4's antenna pads are wired is read from photos: measure its stock antenna with an ohmmeter first.",
     "Is the range of the bridges wide enough in your experience?"),
]

SETTLED = [
    ("1. One broken MOSFET could put 48 V on the Mac", "A second barrier in each way back, made of other parts, with its own test for a broken one.", "worked out from the diagram; emulator with every single fault. See question 1"),
    ("2. The Mac's voltage depended on software", "Five limits, chosen by the PD controller's outputs. The microcontroller can only ask for less.", "all tolerances worked out: every contract fits under its limit, none can be passed by more than 20 % (28 V: 31.5 V). See question 2"),
    ("3. Charger's input parts", "Q2 and the MOSFET to the Mac (Q5) are made for linear use. Worst case while a charger steps up: 35 W for 10 ms, 124 mJ; hot, the part stands 185 W. TVS5200 at the charger (below 60 V, all MOSFETs behind it stand 80 or 100 V), TVS3300 at both Mac ports (below 40 V).", "calculated from data sheets; every other choice stops the rule check"),
    ("4. The Mac might refuse to be USB host", "A USB switch gives the HackRF a second way through the hub.", "runs in the emulator with a Mac that always says no. See question 4"),
    ("5. Converters not simulated", "Loop, load steps and ringing are worked out (dock/converters.py, dock/ringing.py). New coils of 2.2 and 4.7 µH, polymer capacitors, snubbers, gate resistors.", "own calculation after TI's equations, ngspice. See question 3"),
    ("6. 5 V planned for 8 A, asked for 9 A", "The converter gives 11.8 A from a supply of 20 V up. Its lowest current limit, 15.4 A, lies above the sum of all fuses, so a fuse opens first. If the 5 V sag, or rise above 5.9 V, the big loads go off by wire.", "calculated with all tolerances"),
    ("7. PD controllers never tried", "Every setting is written down (dock/pd_settings.md), and the memories are write protected. The straps give the three chips their own addresses and a start from a flat sled.", "TI's manual SLVUCR7 and data sheet"),
    ("8. Footprints from single libraries", "MOSFETs, surge diodes, USB-C sockets and microSD socket agree with the makers' numbers.", "drawings and KiCad's library. Four left, see question 5"),
    ("9. HackRF front end might oscillate", "Laid out again: the line behind the amplifier is kept away from its input, with ground between.", "coupling of every piece of line with every other, added up as if all in step (boards/crosstalk.py). See question 6"),
    ("10. HackRF open to +6 dBm for 0.2 µs", "Two pairs of Schottky diodes with 3 dB pads behind the limiter.", "ngspice (boards/limiter.py)"),
    ("11. Ground layer cut by tracks", "The dock has eight layers now. Three of them are unbroken ground; no track runs through any of them.", "KiCad's rules, and the copper worked out as a mesh"),
    ("12. Heat", "3.3 V now comes from switching converters on dock and hub. A temperature switch beside the converters sheds the big loads at 100 °C without software. In a room of 35 °C the plate reaches 57 °C and the hottest part 72 °C; with a dead front blower or at 3000 m, 78 °C at most. Every part stands -25 to 85 °C or more.", "3-D heat model of the whole sled (sim/s07, s13)"),
    ("12. Cold and damp", "Below 0 °C only the boards that stand it start; the rest join when the plate is warm (25 min from -10 °C). Seven boards get a conformal coating.", "heat model; IPC-2221B distances (coating.md)"),
    ("13. Coils matched by guess", "Worked out with ferrite and aluminium, new capacitors, bridges to trim.", "own 3-D field model (boards/coil_tuning.py). See question 7"),
    ("Small cables behind a 5 A fuse", "Every output of the USB hub has its own limit: TPS2553 with 33 kΩ (0.72 to 0.87 A) for cables of 1 A, 60.4 kΩ (0.39 to 0.50 A) for the heading jack, TPS25221 with 24 kΩ (2.1 to 2.4 A) for the modem.", "limit formulas of the data sheets"),
    ("Thin reserve when the charger is pulled", "128 µF on the 48 V rail. From 20 V they last 0.55 ms; 0.40 ms are asked for, shedding takes 0.20 ms.", "calculated; measure on the first board"),
    ("No reset chip on the hubs", "TLV803S on the USB hub and the modem carrier. The dock's microcontroller does it there.", "as Microchip advises"),
    ("50 Ω and 90 Ω lines", "50 Ω lines are 48.4 and 48.9 Ω, USB pairs 84 to 88 Ω, on the JLCPCB stacks named under <i>Making the boards</i>.", "2-D field solver of our own, tested against a formula to 1 %"),
    ("USB pairs of unequal length", "Bends in the shorter line. At 480 Mbit/s both lines of a pair are equal to 0.9 mm on the dock and 2.8 mm on the other boards (20 ps, 1 % of a bit).", "measured in the layout"),
]
