"""How the boards deal with every risk we found, riskiest first, and what has to be measured on the first boards. Used by build.py. Every number comes from the
reports and programs beside the boards. There are no open questions: what calculation can settle is settled, and where only a part or a meter can tell,
the design is safe either way and a check says what to do.

RISKS: group, title, where, what the design does, what that rests on, keys of the checks. CHECKS: heading, why there, [key, what, how, passes if, otherwise].
SETTLED: what else was open, what we did, what that rests on."""

GROUPS = {
    "A": ("Could destroy something", "The sled feeds a laptop with up to 140 W from a charger of up to 48 V. A mistake there costs the laptop, not just the board."),
    "B": ("Could keep the sled from working", "The boards would survive, but the sled would not start, would drop out, or would need another board run."),
    "C": ("Could make it work badly", "Reception and tuning."),
}

RISKS = [
    ("A", "The charger's 48 V stays away from the Mac, whatever single part breaks", "Dock, sheets 2, 3 and 9: gates U9, U14; second barriers Q20, U39, U40 and Q21, U41, U42",
     "Each of the Mac's two ports can feed the rail VSYS with 5 V, and that rail carries up to 48 V when a charger is there. Between them stand <b>two barriers that share no part</b>: an LTC4364-2 with two MOSFETs back to back, "
     "and behind it an 80 V P-channel MOSFET that a single transistor holds open only while VSYS is low. It closes between 6.3 V (hot) and 9.5 V (cold) and needs no supply and no software. "
     "The gate's controller has no pin beyond the second barrier, so <b>a chip that burns through cannot join the two sides either</b>. No 48 V copper comes nearer than 0.22 mm to copper that leads to the Mac. "
     "Both barriers are tested by the dock itself: a broken one is found before the other is ever needed, is reported, and keeps the charger out.",
     "Every part was broken in every way in a circuit simulation, and every chip short-circuited between any two pins: 732 cases, none puts more than 6 V on a port or pushes more than 10 mA into the Mac (single_faults.py). Not tried on real parts.",
     ("barriers",)),
    ("A", "The Mac never gets more voltage than it asked for", "Dock, sheets 2, 5 and 9: gate U8, steps U36 to U38; PD controller U6; converter U17",
     "The gate to the Mac's charging port limits the port to <b>5.9, 10.2, 16.5, 21.8 or 30.4 V</b>, for contracts of 5, 9, 15, 20 and 28 V. The PD controller's own outputs choose the step, not the microcontroller, which can only ask for less. "
     "It reads the step back and compares it with the contract: a step too high takes the Mac's supply away, a step too low gives 5 V. A step opens about 36 ms and closes about 20 ms after the contract.",
     "The steps hang on the PD controller's settings (usb_pd_settings.md), written from TI's manual and never loaded into a chip. With an empty memory the port stays below 5.9 V, and no single wrong setting puts more on the port than the contract, because the converter follows the contract too.",
     ("events", "steps")),
    ("A", "A 5 V converter that has lost control", "Dock, sheet 4: U15, U45 to U47, D5",
     "If the upper MOSFET of the 5 V converter burns through, or its feedback breaks, the radios' supply wants to follow the charger. A latch without software (TL431) <b>switches the charger's gate and the converter off above 6.5 V</b> and holds them off for a second or two. "
     "A surge diode holds the rail meanwhile, and every load switch opens above 5.9 V.",
     "Simulated: with 48 V behind a shorted MOSFET the rail reaches 11.6 V and everything is off after 49 µs. The load switches stand 23 V, so the radios stay whole; the Mac takes up to 20 V at any of its ports. The dock itself would need a repair.",
     ("latch",)),

    ("B", "Both LM5177 converters run steadily and quietly", "Dock, sheets 4 and 5: U15, L1 (5.12 V, 11.8 A) and U17, L2 (5 to 28 V, 5 A), 400 kHz",
     "Worked out over all input voltages, loads and part tolerances: phase margin <b>46 to 70°</b>, gain margin 11 dB or more, crossover 5.6 to 20.5 kHz. "
     "<b>The hot loops were taken from the finished layout:</b> 1.39 and 0.98 nH at the 5 V converter, 1.29 and 1.28 nH at the Mac's; the ringing was simulated with 1.55 and with 3.1 nH. It reaches 58 V at the 80 V MOSFETs and is gone after 40 ns. "
     "The sense lines run as pairs and keep 4.5 mm from switched copper, or have a ground layer between.",
     "Own calculation after TI's equations, ngspice, and the copper as a mesh (converters.py, ringing.py, hot_loops.py). Snubbers and gate resistors are in place and can be changed without a new board. Radiated noise was not worked out.",
     ("loop", "ringing", "noise")),
    ("B", "The Mac may or may not stay USB host while it is being charged", "Dock, sheets 2, 6 and 7: U6 (TPS26750), U44 (FSUSB42)",
     "The dock powers the Mac's charging port, and the HackRF's USB runs over the same plug. The PD controller asks the Mac once a second to be the USB host. If it is not after 5 s, "
     "<b>U44 moves the HackRF to the hub on the data port</b>, where the Mac is the host in any case. The KrakenSDR then runs on the Linux computer, as it normally does.",
     "The sled works either way; the check only tells which way macOS goes. Run in the emulator with a Mac that always says no.",
     ("host",)),
    ("B", "USB-C sockets", "Dock, sheets 1 to 3: J1 to J3, USB4500-03",
     "GCT's own drawing agrees with our pads, holes and cut-out. Every contact lies on its pad for 0.4 mm.",
     "GCT draws a board of 0.80 mm; ours is 1.6 mm. The pads are the same, but only a real socket shows how the shell sits in the cut-out.",
     ("socket",)),

    ("C", "HackRF front end: shielded and unable to oscillate", "HackRF front end, sheet 1 and layout",
     "22 dB amplifier, two limiter stages, detector and switches on 42 x 15 mm. <b>The pocket is the shield can:</b> the board lies with a bare gold rim on bare aluminium all round, and two spring contacts to the top plate press it down and ground its other face. "
     "The loop from the amplifier's output through the board to its input stays below <b>-30 dB at 1 GHz and -18 dB up to 6 GHz, the amplifier's gain included</b>, so the gain moves by 1.1 dB at most and the board cannot make it oscillate. "
     "In the first 0.16 µs, before the last switch opens, diodes and pads hold the HackRF at about -6 dBm, -3.6 dBm at worst; it stands -5 dBm for ever.",
     "The coupling of every line with every other, added up as if all came in step (crosstalk.py); ngspice (limiter.py). The amplifier's 47 nH coil costs reception below 80 MHz (1.4 dB at 100 MHz, 9 dB at 60 MHz); the Airspy covers those bands.",
     ("contact", "stable", "guard")),
    ("C", "RFID coils: enough range to trim", "RFID coils; Flipper Zero, sheets 3 and 4",
     "The coils were worked out in place, with their ferrite and the aluminium round them: Flipper Zero 0.76 to 0.81 µH at 13.56 MHz and 45 to 49 µH at 125 kHz; Proxmark3 1.39 to 1.48 µH and 146 to 156 µH. "
     "<b>Solder bridges also reach coils that are 12 % below or 19 % above those ranges.</b> The Flipper Zero's NFC chip then tunes itself with six varactors.",
     "The field model was tested against two exact answers, not against a coil. How the Proxmark3 RDV4's antenna pads are wired is read from photos; the tab's four pads take wires, so either order can be connected.",
     ("pads", "coils")),
]

CHECKS = [
    ("Before the boards are ordered", "Costs three USB-C sockets and TI's evaluation board.", [
        ("socket", "USB-C socket on our board", "Lay a USB4500-03 on a 1:1 print of the dock's left end, or on a bare board. Look at contacts, pegs and shell from the side.", "contacts lie on their pads, the pegs reach into their holes, nothing of the shell stands on the board", "correct cut-out and pads before the order"),
        ("events", "Settings of the USB PD controller", "Load the settings of U6 into TI's TPS26750EVM. Let a USB PD tester ask for 5, 9, 15, 20 and 28 V.", "GPIO2, 3 and 6 go high for 9, 15 and 20 V, GPIO0 for 28 V, within 40 ms", "correct the event in TI's tool; no board changes"),
        ("pads", "Antenna pads of the Proxmark3 RDV4", "Measure its stock antenna with an ohmmeter.", "two pads with a few ohms (125 kHz), two with less than one (13.56 MHz), as marked on the tab", "connect the tab's wires in the order you measured"),
    ]),
    ("On the first dock board, with no laptop connected", "In this order. A bench supply feeds the rail VSYS at capacitor C14, limited to 0.3 A until check 4 has passed.", [
        ("barriers", "Both barriers of both ports", "1 kΩ from VBUS to ground on J2 and on J3, 48 V on the rail. Measure both ports. Repeat with one MOSFET bridged from drain to source: Q8, Q11, Q20, Q21.", "below 6 V on both ports, every time", "<b>no laptop on this board</b> until the reason is found"),
        ("latch", "5 V out of control", "Feed the 5 V rail itself, limited to 0.5 A, and raise it slowly from 5.2 V.", "the charger's gate and the converter go off between 6.3 and 6.8 V and stay off for a second or more", "change R157 (39 kΩ)"),
        ("steps", "Highest voltage at the Mac's port", "A USB PD tester stands in for the Mac. At each contract, lift the net VMAC 3 V above it with the bench supply, limited to 0.5 A.", "the port stops at 5.9, 10.2, 16.5, 21.8 and 30.4 V, each within 4 %", "change the step's resistor: R116, R119, R122 or R114"),
        ("weak", "5 V for the Mac", "Let the dock offer the Mac's port 5 V and draw 3 A there, board at room temperature and then cooled with freezing spray. Measure across Q5: at 5 V the gate chip can drive it only weakly.", "0.25 V at most, and Q5 does not get too hot to touch", "offer 5 V with 1.5 A only (offer_to_mac in main.c and the settings of U6)"),
        ("loop", "Converters, slow", "Jump from a tenth of the load to all of it and back; with a loop analyser if there is one. 5 V at 9 A, Mac's port at 20 and 28 V.", "5 V move by less than 5 %, the Mac's by less than 6 %, back without swinging; phase margin 40° or more", "R50, or R62, one step smaller"),
        ("ringing", "Converters, fast", "Oscilloscope with a ground spring at both switched nodes of both converters, 48 V in, full load.", "peaks below 64 V", "R126 and R128 from 4.7 to 10 Ω, then C141 and C143 from 330 to 680 pF"),
        ("pull", "Charger pulled", "Pull a 20 V charger at full load.", "big loads off within 0.25 ms, 5 V never below 4.75 V", "raise the threshold in the firmware (SHED_DROP_PM)"),
        ("heat", "Heat", "One hour at full load in the closed pocket, thermocouples at U15, L1, Q12 and Q5.", "at most 50 °C above the room (calculated: 37)", "more heat putty on that part's pedestal; the temperature switch protects the board meanwhile"),
    ]),
    ("With a laptop, an old one first", "Only after every step above has passed.", [
        ("host", "Who is USB host while charging", "Connect the Mac and a charger, then ask for the HackRF (hackrf_info).", "it answers within 10 s; the status line's hackrf_usb says 1 (direct) or 2 (through the hub)", "both are fine; nothing to change"),
        ("usb", "USB through the port protection", "Copy a large file from a USB stick on the hub for ten minutes, then with a scope the eye pattern at J2 and J3 if there is one.", "480 Mbit/s all the time, no errors in the Mac's log", "bridge the switches of U5 or U11 (SBU pins) with two wires to compare"),
        ("hour", "An hour of normal use", "Watch the dock's status line.", "offer_mv follows the contract, gate_fault stays 0", "gate_fault names the part: WEAK_... in main.c"),
        ("noise", "Noise the radios hear", "Airspy with its antenna, 0.5 to 30 MHz; then the HackRF at 50 to 500 MHz. Converters loaded and off.", "the noise floor rises by 3 dB at most", "R127 and R129 from 1 to 2.2 Ω, then a ferrite core on that radio's cable"),
    ]),
    ("On the other boards", "None of them carries more than 5 V.", [
        ("hub", "Limits of the USB hub", "Short each output in turn.", "that output goes off or holds its limit; everything else keeps running", "do not use that output"),
        ("contact", "Shield", "Ohmmeter from each board's ground to the base plate, all screws tight.", "below 0.05 Ω after subtracting the leads", "clean the rim and the wall; no coating and no anodising may be there"),
        ("stable", "Front end: gain and stability", "Network analyser at 1 GHz; then a spectrum analyser with the antenna jack open, shorted and at 50 Ω, lid closed.", "the amplifier adds 20 to 25 dB; no tone of its own from 10 MHz to 6 GHz", "a thin absorber sheet on the top plate above the board"),
        ("guard", "Front end: guard", "Signal generator at the antenna jack, -40 to +10 dBm, amplifier on.", "the HackRF's jack never shows more than -5 dBm for longer than 1 µs", "make R5 smaller (150 Ω: trips at -10 dBm)"),
        ("coils", "RFID coils", "Proxmark3: hw tune. Flipper Zero: read one card of each kind.", "hw tune calls both antennas OK; cards read at 2 cm or more", "move the bridges: JP31 to JP46 on the tab, JP11 to JP36 on the Flipper Zero board. A closed bridge lowers the frequency"),
    ]),
]

SETTLED = [
    ("USB data contacts beside 48 V", "The data lines of J2 and J3 run through spare switches of U5 and U11 (TPD4S480), which open above about 4.2 V. The heading jack has an SRV05-4, both antenna jacks without one a resistor of 100 kΩ for static charge.", "TI's data sheet names this use; the eye pattern was not simulated"),
    ("Small capacitors at the right pins", "Those of the gates, the port protection, the PD controllers' memories and the front end's guard were up to 32 mm from their pins. They now stand within 5 mm, except at the memory U3 (7 mm) and at U8 (10 and 14 mm, behind resistors).", "measured in the layout (check_close.py)"),
    ("MOSFETs that limit current", "10 Ω at the gate of each keeps it from oscillating.", "engineering practice, not simulated"),
    ("I2C bus held low", "The firmware gives up to nine clocks by hand and a stop, at its start and after a failed transfer.", "the real firmware in the emulator, with one and with nine clocks missing"),
    ("Charger's input parts", "Q2 and the MOSFET to the Mac (Q5) are made for linear use. Worst case while a charger steps up: 35 W for 10 ms, 124 mJ; hot, the part stands 185 W. TVS5200 at the charger (below 60 V, all MOSFETs behind it stand 80 or 100 V), TVS3300 at both Mac ports (below 40 V).", "calculated from data sheets; every other choice stops the rule check"),
    ("5 V planned for 8 A, asked for 9 A", "The converter gives 11.8 A from a supply of 20 V up. Its lowest current limit, 15.4 A, lies above the sum of all fuses, so a fuse opens first. If the 5 V sag, or rise above 5.9 V, the big loads go off by wire.", "calculated with all tolerances"),
    ("PD controllers' memories", "They are write protected; the firmware never releases them. The straps give the three chips their own addresses and a start from a flat sled.", "TI's manual SLVUCR7 and data sheet"),
    ("Footprints from single libraries", "Every part number that LCSC's library knows, 108 of them, was compared pad by pad with that second library (compare_library.py), and the open ones with the makers' drawings. <b>One real fault came out:</b> the pads of the six varactors that tune the Flipper Zero's NFC (LXRW19V) were numbered in the wrong order. It is corrected.",
     "drawings of GCT, Murata, Mini-Circuits, RAKwireless and Harwin"),
    ("HackRF open to +6 dBm for 0.2 µs", "Two pairs of Schottky diodes with 3 dB pads behind the limiter.", "ngspice (limiter.py)"),
    ("Ground layer cut by tracks", "The dock has eight layers. Three of them are unbroken ground; no track runs through any of them.", "KiCad's rules, and the copper worked out as a mesh"),
    ("Heat", "3.3 V comes from switching converters on dock and hub. A temperature switch beside the converters sheds the big loads at 100 °C without software. In a room of 35 °C the plate reaches 57 °C and the hottest part 72 °C; with a dead front blower or at 3000 m, 78 °C at most. Every part stands -25 to 85 °C or more.", "3-D heat model of the whole sled"),
    ("Cold and damp", "Below 0 °C only the boards that stand it start; the rest join when the plate is warm (25 min from -10 °C). Seven boards get a conformal coating.", "heat model; IPC-2221B distances (conformal_coating.md)"),
    ("Small cables behind a 5 A fuse", "Every output of the USB hub has its own limit: TPS2553 with 33 kΩ (0.72 to 0.87 A) for cables of 1 A, 60.4 kΩ (0.39 to 0.50 A) for the heading jack, TPS25221 with 24 kΩ (2.1 to 2.4 A) for the modem.", "limit formulas of the data sheets"),
    ("Restart of the dock's program", "Its pins float for a moment, and the Linux computer lost its power in the middle of writing. C158 now holds its switch on for about 10 ms, and the restarted program takes it over in time. R174 keeps the pin from charging C158 with more than 4 mA. A chip that stays dead still lets everything go off.", "the real firmware, hung on purpose in the emulator"),
    ("Thin reserve when the charger is pulled", "128 µF on the 48 V rail. From 20 V they last 0.55 ms; 0.40 ms are asked for, shedding takes 0.20 ms.", "calculated"),
    ("No reset chip on the hubs", "TLV803S on the USB hub and the modem carrier. The dock's microcontroller does it there.", "as Microchip advises"),
    ("50 Ω and 90 Ω lines", "50 Ω lines are 48.4 and 48.9 Ω, USB pairs 84 to 88 Ω, on the JLCPCB stacks named under <i>Making the boards</i>.", "2-D field solver of our own, tested against a formula to 1 %"),
    ("USB pairs of unequal length", "At 480 Mbit/s the two lines of a pair differ by 2.8 mm at most on the small boards and by 0.3 mm on the dock, except the HackRF's to the charging port (2.3 mm) and the KrakenSDR's to the Mac (2.4 mm). 2.8 mm are 19 ps, 0.9 % of a bit; USB 2.0 allows a cable alone 100 ps.", "measured in the layout"),
]
