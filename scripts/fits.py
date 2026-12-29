"""Sizes, tolerances and fits: where every size comes from, how far it can be off, and whether the parts still go together.

    python scripts/fits.py             writes docs/fits.md

The geometry lives in sled_config.py. This file says how good each number is, adds up the stacks that must fit in height
at the worst case, and lists what has to be measured on real parts. check_model.py (check 22) runs problems() and compares
every gap between two rigid parts in the finished model with the tolerances below.
"""
from pathlib import Path

import sled_config as C

ROOT = Path(__file__).resolve().parents[1]

# ------------------------------------------------------------------ where the sizes come from
PUBLISHED, PHOTO, OURS, ESTIMATE = "published", "measured on a photo", "our own part", "estimate"
SIZES = [   # part, size in mm, tolerance, basis, source
    ("MacBook Pro 16-inch, early 2026: outline", f"{C.W} x {C.D} x {C.MAC['H']}", "+-0.1 a side (assumed)", PUBLISHED, "Apple technical specifications"),
    ("MacBook: four corner screws", "10.3 from the sides, 10.4 front, 10.8 rear", "+-0.7 allowed for; two photos agree within 0.5, 1.0 in the least favourable fit", PHOTO, "Apple's repair manuals for the 2021 and the 2026 model (support.apple.com/100572 and 125830)"),
    ("MacBook: feet and side vents", "feet 19 across; vents 25.5 to 150.5 from the front", "+-0.5", PHOTO, "the same two manuals"),
    ("MacBook: left ports", "Thunderbolt at 178.8 and 193.8 from the front, 8.4 up", "+-0.5; the bridge's plugs float +-1.0", PHOTO, "Apple's 2021 side photos (support.apple.com/111901)"),
    ("MacBook: stock screw", "about M1.7 x 0.35", "+-0.1", PHOTO, "Apple's part photos (support.apple.com/100570)"),
    ("HackRF Pro board", f"{C.HACKRF_SIZE[0]:g} x {C.HACKRF_SIZE[1]:g} x 1.6, four 3.2 holes", "+-0.15 outline, +-0.1 holes", PUBLISHED, "Great Scott Gadgets' KiCad files (github.com/greatscottgadgets/hackrf-pro)"),
    ("KrakenSDR case", f"{C.KRAKEN_CASE[0]} x {C.KRAKEN_CASE[1]} x 21.5, screws {C.KRAKEN_CASE_SCREWS[0]} x {C.KRAKEN_CASE_SCREWS[1]}, jacks 27.9 apart", "not given", PUBLISHED, "KrakenRF's enclosure drawing (github.com/krakenrf/krakensdr_docs)"),
    ("KrakenSDR board", f"at most {C.KRAKEN_RECT[2] - C.KRAKEN_RECT[0]:.1f} x {C.KRAKEN_RECT[3] - C.KRAKEN_RECT[1]:.1f}", "the bay takes any smaller board", ESTIMATE, "largest board the case can hold; chips and sockets are guesses"),
    ("Airspy HF+ Discovery board", "58 x 42, four 3.2 holes", "+-0.5", PHOTO, "RigPix inside photos, scaled by a 14 mm chip"),
    ("Wi-Fi module SparkLAN WUBM-273ACN", "55 x 25 x 4.75 over its connector", "+-0.3 in height", PUBLISHED, "SparkLAN data sheet; chip and jack places are guesses"),
    ("Proxmark3 RDV4 board", "87 x 54", "not given", PUBLISHED, "Lab401; holes, chips and socket places are guesses"),
    ("nRF52840 Dongle", "46 x 15.24", "not given", PUBLISHED, "Nordic; the USB plug comes off"),
    ("LTE modem Quectel EG25-G", "29 x 32 x 2.4", "+-0.15, +-0.2 in height", PUBLISHED, "Quectel hardware design guide"),
    ("LoRa module RAK4630", "15 x 23 x 3", "not given", PUBLISHED, "RAKwireless data sheet"),
    ("Raspberry Pi CM5", "55 x 40, board 1.24, processor 2.2 high, 1.5 stack", "+-10 % board, +-0.15 processor", PUBLISHED, "Raspberry Pi data sheet"),
    ("Front blower Sunon EG50040S1-CJ60-S9A", "50 x 50 x 5", "+-0.15 a side (assumed)", PUBLISHED, "shop's page; the outline's shape and the outlet's place are guesses"),
    ("Rear and right blower Delta ND35B00", "30 x 30, 4.5 high; 4.75 allowed for", "+-0.15 a side (assumed)", PUBLISHED, "maker's page; outlet and lead places are guesses"),
    ("SMA plug Amphenol RF 132133", "12.86 from the nut's lip to its board, 8 across the nut", "+-0.4", PUBLISHED, "maker's drawing"),
    ("Coax plug U.FL", "2.5 high at most when mated", "", PUBLISHED, "Hirose"),
    ("Dock inductors Vishay IHLP-5050CE", "13.2 x 12.9 x 3.5", "height at most", PUBLISHED, "maker's data sheet"),
    ("Dock bulk capacitors KEMET T521X", "7.3 x 4.3 x 4.3", "height at most", PUBLISHED, "maker's case size 7343-43; a recess in the base takes them"),
    ("Flat flex connector Hirose FH34SRJ", "1.0 high, 3.8 deep, 0.5 x (contacts - 1) + 2.5 wide", "+-0.1", PUBLISHED, "Hirose drawing"),
    ("Coax and plug I-PEX MHF 4L", "coax 1.13; mated 1.4 at most", "+0.08 / -0.05", PUBLISHED, "I-PEX drawing"),
    ("Blower plug Molex Pico-EZmate, 4 contacts", "7 x 5 x 1.55 kept free", "", ESTIMATE, "room to leave; check on a sample"),
    ("Dock, hub, LTE, LoRa, front end, Linux carrier and Flipper Zero boards", "as drawn", "+-0.15 outline, +-0.1 holes, +-10 % thickness", OURS, "usual limits of a circuit board maker"),
    ("Base plate, walls, bosses, jaws, bridge", "as drawn", "+-0.1, +-0.05 in height", OURS, "usual CNC limits; ask for them on the drawing"),
]
MEASURE = [   # what no source gives: part, what to measure, what depends on it
    ("KrakenSDR", "board outline, holes, height and place of the five tuner cans and the hub chip, place of both USB-C sockets", "pocket wall, isothermal bar, hub pedestal: machine these last. A board up to "
     f"{C.KRAKEN_RECT[2] - C.KRAKEN_RECT[0]:.1f} x {C.KRAKEN_RECT[3] - C.KRAKEN_RECT[1]:.1f} mm fits the bay"),
    ("Your MacBook", "the four corner screws (place, and one of them with a thread gauge) and the centres of the two left Thunderbolt ports", "stud screws and bridge. The design forgives 0.7 mm at the screws and 1.0 mm at the ports"),
    ("Both blower types", "outlet opening, lead exit and lead length", "ducts and fin blocks; the outlines are published"),
    ("Airspy HF+ Discovery", "hole places, can height, USB socket", "pocket bosses and the USB tab (sizes so far come from a photo)"),
    ("Proxmark3 RDV4", "hole places, tallest part on the chip side, USB pads and coil pads", "pocket bosses, 4.3 mm pocket, coil wires"),
    ("SparkLAN Wi-Fi module", "chip and U.FL places, height without its wafer connector", "Wi-Fi pedestal and the start of two coax cables"),
    ("ANT700 and ANT500 whips", "diameter of tubes and elbow, distance from the SMA nut to the elbow", "the slots in the antenna cover: 10.6 mm wide, elbow drawn 15 mm behind the nut's end"),
    ("YouLoop", "its balun and phase inverter boxes, how tightly its cable coils", "the bay in the antenna cover: 126 mm across, 7.8 mm deep, 70 mm hole in the middle"),
    ("nRF52840 Dongle", "USB pads and the re-worked antenna feed", "USB tab and one coax cable"),
]

# ------------------------------------------------------------------ worst-case stacks
CNC_Z = 0.05                 # mm, height of a machined face
BOARD_T = 0.10               # share: thickness tolerance of a circuit board
COAX_MAX = C.COAX_D + 0.08
FLEX_MAX = C.FFC["t"] + 0.03
WIRE_MAX = 0.75              # a 0.7 mm lead
GLUE = 0.05


def stacks():
    """[(what, needed mm, room mm)] at the worst case: everything that lies between two faces."""
    top = C.TOP_CLEAR - BOARD_T * C.PCB_T - 2 * CNC_Z              # back of a thick board to the underside of a low top plate
    pocket = C.PCB_Z0 - C.BASE_T - 2 * CNC_Z
    conn = C.FFC["conn"][2] + 0.1
    out = [("two crossing coax cables under two crossing flexes", 2 * COAX_MAX + 2 * FLEX_MAX, top),
           ("U.FL plug on the Wi-Fi module's own sockets", C.UFL_MATED_H, top),
           ("spring contacts of the front end, pressed to their limit", 2.5, top),
           ("and at the widest gap they still reach the plate (free height)", C.TOP_CLEAR + BOARD_T * C.PCB_T + 2 * CNC_Z, 3.5),
           ("coax plug on a glued tab under two crossing flexes", C.MHF4_TAB_T + GLUE + C.MHF4_MATED_H + 2 * FLEX_MAX, top),
           ("a coax over the flex connector on our own board", conn + COAX_MAX + 2 * FLEX_MAX, top),
           ("front blower's wires, two on two, over a coax", COAX_MAX + 2 * WIRE_MAX, top),
           ("blower plug under a flex", C.LEAD_CONN[2] + 0.1 + 2 * FLEX_MAX, top),
           ("Airspy's processor on the back of its board under a flex", 1.6 + 2 * FLEX_MAX, top)]
    for b in C.BOARDS:
        if b["name"].startswith("KrakenSDR"):
            continue                                                # nobody has published its parts: see MEASURE
        sunk = lambda q: next((d for x0, y0, x1, y1, d in C.BULK_RELIEF if b["name"].startswith("Dock") and x0 < q[0] < x1 and y0 < q[1] < y1), 0.0)       # over a recess in the base
        tall = max(q[4] - sunk(q) for q in [*b.get("chips", ()), *b.get("cans", ())])
        out.append((f"tallest part under the {b['name'].split(' (')[0]}", tall + 0.2, pocket))
    out.append(("processor under the HackRF Pro", C.HACKRF["mcu"][3] + 0.2, pocket))
    lx = C.LINUX
    out.append(("Linux computer's processor over the base plate", max(q[5] for q in lx["chips"]) + 0.15 + C.PAD_RANGE[0], C.LINUX_Z0 - C.BASE_T - 2 * CNC_Z))
    out.append(("Linux carrier with its flex connector", C.LINUX["top"] + conn + FLEX_MAX, C.TOP_Z0 - 2 * CNC_Z))
    return out


# How much a chip's height can differ from its drawing, mm: package, solder and the machined faces on both sides
CHIP_H_TOL = 0.2


def pipe_length(pts):
    """Length of a heat pipe along its rounded route, mm."""
    path = C.rounded_path(pts)
    return sum(((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5 for a, b in zip(path, path[1:]))


def problems():
    bad = []
    for what, need, room in stacks():
        if need > room + 1e-9:
            bad.append(f"{what}: needs {need:.2f} mm at the worst case, has {room:.2f} mm")
    lo, hi = C.PAD_T + C.PAD_GAP - CHIP_H_TOL - 2 * CNC_Z, C.PAD_T + C.PAD_GAP + CHIP_H_TOL + 2 * CNC_Z
    if lo < C.PAD_RANGE[0] - 1e-9 or hi > C.PAD_RANGE[1] + 1e-9:
        bad.append(f"thermal putty: bond line {lo:.2f} to {hi:.2f} mm, outside {C.PAD_RANGE[0]} to {C.PAD_RANGE[1]} mm")
    for name, pts in C.HEAT_PIPES:                                  # sealed pipes cannot be cut
        length = pipe_length(pts)
        if min(abs(length - q) for q in C.HEAT_PIPE_STOCK) > 1.0:
            bad.append(f"{name}: its route is {length:.1f} mm long, shops stock {', '.join(map(str, C.HEAT_PIPE_STOCK))} mm")
    side = C.MAC_WIDTH_TOL / 2 + C.JAW_TOL
    lo, hi = C.LINER_SQUEEZE - side, C.LINER_SQUEEZE + side
    if lo < C.LINER_RANGE[0] - 1e-9 or hi > C.LINER_RANGE[1] + 1e-9:
        bad.append(f"jaw liners: pressed {lo:.2f} to {hi:.2f} mm, outside {C.LINER_RANGE[0]} to {C.LINER_RANGE[1]} mm")
    port = 0.5 + 0.1 + 0.2                                          # photo, rear stop, sled and bridge
    if C.BRIDGE["float"] < port:
        bad.append(f"bridge plugs float {C.BRIDGE['float']} mm, the Mac's ports may be {port:.1f} mm off")
    if min(C.HP_FIT) < 0.1 - 1e-9:
        bad.append(f"heat pipe grooves leave {min(C.HP_FIT)} mm, a flattened pipe varies by 0.1 mm")
    walls = []
    for i, (na, pa) in enumerate(C.HEAT_PIPES):                     # metal left between two grooves
        for nb, pb in C.HEAT_PIPES[i + 1:]:
            a, b = C.rounded_path(pa), C.rounded_path(pb)
            walls.append((min(_seg_dist(p, q, u, v) for p, q in zip(a, a[1:]) for u, v in zip(b, b[1:])) - C.HP_W - 2 * C.HP_FIT[0], na, nb))
    for w, na, nb in walls:
        if w < 0.3:
            bad.append(f"only {w:.2f} mm of metal between the grooves of {na} and {nb}")
    return bad


def _seg_dist(p, q, u, v):
    """Distance of two plan segments that do not cross."""
    def d(a, s, t):
        l2 = (t[0] - s[0]) ** 2 + (t[1] - s[1]) ** 2
        k = 0 if l2 == 0 else max(0, min(1, ((a[0] - s[0]) * (t[0] - s[0]) + (a[1] - s[1]) * (t[1] - s[1])) / l2))
        return ((a[0] - s[0] - k * (t[0] - s[0])) ** 2 + (a[1] - s[1] - k * (t[1] - s[1])) ** 2) ** 0.5
    return min(d(p, u, v), d(q, u, v), d(u, p, q), d(v, p, q))


# ------------------------------------------------------------------ gaps between rigid parts (check 22)
# How far a face of each kind of part can be from where it is drawn, mm. Two parts of different kinds need the sum between them.
KINDS = [   # kind, tolerance, how the parts' names start
    ("soft", None, ("Pigtail", "Cover coax", "Cover harness", "Cover clamp", "Cover core", "YouLoop cable", "Cover foot", "Cover pad", "FFC (", "Lead (", "Thermal putty", "Latch spring", "Sled foot", "Mac foot", "Silicone rail",
                    "Jaw FL foam", "Jaw FR foam", "Jaw RL foam", "Jaw RR foam", "Jaw RL rear stop", "Jaw RR rear stop")),       # gives way: covered by the stacks
    ("chassis", 0.10, ("Base plate", "Side walls", "Top plate (", "Pocket wall", "HackRF shield fence", "Pedestal", "RF window", "Exhaust deflector")),
    ("duct", 0.10, ("Fin stack", "Plenum duct", "Front duct", "Heat pipe")),
    ("blower", 0.25, ("Front blower", "Rear blower", "Right blower")),
    ("fastener", 0.15, ("Screw", "Washer", "Locating pin", "Stud screw")),
    ("connector", 0.20, ("FFC connector", "FFC tab", "Lead connector", "MHF4", "SMA bulkhead", "USB-C receptacle", "Heading jack (", "Radio silence")),
    ("bridge", 0.10, ("Bridge",)),
    ("mount", 0.10, ("Jaw", "Latch")),
    ("cover", 0.10, ("Cover", "Antenna element", "GNSS patch", "Hinge pin")),
    ("Mac", 0.10, ("MacBook",)),
    ("board", 0.25, ("",)),                                         # everything else: outline 0.15 and holes 0.1
]
NEVER_TOUCH = [("board", "board"), ("connector", "connector"), ("board", "blower"), ("board", "duct"), ("blower", "blower"), ("blower", "duct"), ("connector", "blower"),
               ("connector", "duct"), ("connector", "fastener"), ("fastener", "blower"), ("fastener", "duct"), ("mount", "bridge"), ("mount", "cover"), ("bridge", "Mac"),
               ("bridge", "chassis"), ("cover", "Mac")]
# Pairs that are meant to be closer than that: name of one, name of the other, smallest and largest gap, why it holds
FITS = [
    ("Side walls", "Exhaust deflector", 0.0, 0.1, "bonded"),
    ("Cover hinge base", "Hinge pin (right", 0.0, 0.05, "pressed in"),
    ("Cover bracket", "Hinge pin (left", 0.0, 0.05, "pressed in"),
    ("Cover tray", "Hinge pin", 0.0, 0.05, "reamed bore on a ground pin"),
    ("Cover tray", "Cover inner skin", 0.0, 0.1, "bonded to the rim"),
    ("Cover tray", "Cover loop door", 0.0, 0.2, "the door lies in its opening with 0.1 all round"),
    ("Cover tray", "YouLoop", 0.0, 0.3, "lies in the bay on the door; bay and door leave 1 mm in height"),
    ("Cover loop door", "YouLoop", 0.0, 0.3, "lies on the door"),
    ("Cover inner skin", "GNSS patch", 0.0, 0.2, "taped to it"),
    ("Cover board", "Cover loop bay", 0.0, 0.1, "bonded"),
    ("Cover board", "Cover jack", 0.0, 0.2, "soldered"),
    ("Cover jack", "Cover whip", 0.0, 0.8, "SMA standard: nut on its thread"),
    ("Cover tray", "Cover hinge base", 0.2, 0.4, "running gap of the hinge, set by a shim"),
    ("Cover tray", "Cover bracket", 0.2, 0.4, "running gap of the hinge, set by a shim"),
    ("Cover hinge base", "Cover rail (", 0.0, 0.1, "bonded"),
    ("Side walls", "Cover bracket", 0.2, 0.4, "0.3 beside the wall; its screws pull it against the two bosses"),
    ("Cover bracket", "Screw", 0.0, 0.3, "screw head in its counterbore"),
    ("Cover rail", "Cover plug", 0.0, 0.5, "each plug has 0.3 all round and is soldered while screwed to its jack"),
    ("USB-C receptacle", "Bridge plug (140 W to", 0.02, 0.1, "USB-C standard: plug in socket"),
    ("USB-C receptacle", "Bridge plug (Data to", 0.02, 0.1, "USB-C standard: plug in socket"),
    ("Bridge (", "Bridge plug", 0.0, 0.1, "flange rests on its lip; beside it the plug floats 1.0 (check 14)"),
    ("Bridge (", "Screw", 0.0, 0.3, "screw head in its counterbore"),
    ("Linux spacer", "Screw M2x8 (Linux", 0.05, 0.4, "five washers on their screw"),
    ("Stud screw", "Screw M2x12 (stud bolt", 0.0, 0.1, "bolt in its thread"),
    ("Side walls", "Screw", 0.0, 0.3, "screw in its hole"),
    ("MacBook base", "Bridge plug (Thunderbolt 4", 0.1, 0.5, "USB-C standard: plug in socket"),
    ("Side walls", "Radio silence switch", 0.2, 0.7, "its slot is 0.4 wider all round, more than the board can be off"),
    ("Side walls", "Radio silence light", 0.03, 0.6, "the pipe is glued into its hole"),
    ("Side walls", "Dock board", 0.4, 0.8, "the board is held by its four screws; tolerances of board and wall together come to 0.35"),
    ("HackRF front end (", "Top plate (", 0.0, 0.2, "its two spring contacts press on the plate"),
    ("Side walls", "Fin stack (rear)", 0.05, 0.2, "fins are trimmed to the wall"),
    ("Side walls", "Front duct", 0.05, 0.2, "sheet duct is bonded in after the wall is measured"),
    ("Front duct", "Front blower housing", 0.05, 0.3, "foam tape closes this gap"),
    ("Latch block", "Latch pawl", 0.08, 0.15, "sliding fit, filed on assembly"),
    ("MacBook base", "Latch pawl", 0.1, 0.35, "the Mac's depth may differ by 0.2 either way; the studs hold it"),
    ("Side walls", "Latch pawl", 0.1, 0.35, "the pawl slides past the wall"),
    ("Top plate", "Latch pawl", 0.1, 0.35, "the pawl slides past the plate"),
    ("Pocket wall (HackRF)", "HackRF Pro PCB", 0.0, 0.2, "the board lies on its bosses; its file has no solder mask, so it is drawn 0.1 thin"),
    ("HackRF shield fence", "HackRF Pro PCB", 0.0, 0.2, "conductive paste closes this gap"),
    ("Base plate", "Heat pipe", 0.1, 0.3, "filled with solder or silver epoxy"),
    ("Side walls", "Locating pin", 0.1, 0.4, "the pin stands in the plate, not in the wall"),
    ("Side walls", "Pocket wall", 0.0, 0.5, "one piece of metal with the wall"),
    ("Pocket wall", "Pedestal", 0.0, 0.5, "one piece of metal"),
    ("Base plate", "Bridge (", 0.15, 0.5, "0.3 behind the bridge; its screws pull it against its two bosses"),
    ("Side walls", "Bridge (", 0.15, 0.5, "the same"),
    ("Top plate", "Bridge (", 0.15, 0.5, "the same"),
]
# in these rows the parts may be close, but not every part of the second kind has to meet the first
NEED_NOT_MEET = {("Cover tray", "YouLoop"), ("Cover bracket", "Screw"), ("Side walls", "Screw"), ("Bridge (", "Screw"), ("Side walls", "Pocket wall"), ("Pocket wall", "Pedestal")}
# parts of one sub-assembly may touch: they are soldered or screwed together on the bench
TOGETHER = ("Front blower", "Rear blower", "Right blower", "Linux", "Radio silence", "Heading jack", "RFID coil board", "Ferrite")


def kind(name):
    return next((k, t) for k, t, starts in KINDS if name.startswith(starts))


def fit_row(a, b):
    """Row of FITS for this pair of parts, or None."""
    return next((r for r in FITS if (a.startswith(r[0]) and b.startswith(r[1])) or (a.startswith(r[1]) and b.startswith(r[0]))), None)


def gap_rule(a, b, soldered=False):
    """(smallest gap, largest gap or None, reason) two parts need, or None if touching is what they should do and nothing else matters."""
    row = fit_row(a, b)
    if row:
        return row[2:]
    (ka, ta), (kb, tb) = kind(a), kind(b)
    if ta is None or tb is None or soldered or any(a.startswith(t) and b.startswith(t) for t in TOGETHER) or {a.split(" (")[0], b.split(" (")[0]} <= {"RFID coil board", "Ferrite", "RF window"}:
        return None
    return ta + tb, None, f"{ka} and {kb}"


def may_touch(a, b):
    ka, kb = kind(a)[0], kind(b)[0]
    return (ka, kb) not in NEVER_TOUCH and (kb, ka) not in NEVER_TOUCH


# ------------------------------------------------------------------ document


def write():
    out = ["# Sizes, tolerances and fits", "", "Generated by `scripts/fits.py`; do not edit. All sizes in millimetres. Nothing here has been built or measured on a real part yet.", "",
           "## To measure on the real parts before cutting metal", "", "No source gives these. The model uses an estimate in each place.", "", "| Part | Measure | What depends on it |", "|---|---|---|"]
    out += [f"| {a} | {b} | {c} |" for a, b, c in MEASURE]
    out += ["", "## Where each size comes from", "", "| Part | Size | Tolerance | Basis | Source |", "|---|---|---|---|---|"]
    out += [f"| {' | '.join(r)} |" for r in SIZES]
    out += ["", "## Heights at the worst case", "", "Thickest cable, thickest board, highest chip and lowest plate at the same time.", "", "| What | Needs | Room | Left |", "|---|---|---|---|"]
    out += [f"| {w} | {n:.2f} | {r:.2f} | {r - n:.2f} |" for w, n, r in stacks()]
    out += ["", "## Gaps between rigid parts", "", "`check_model.py` measures every gap in the finished model. Two parts need at least the sum of these, unless the pair is in the second table. There the largest gap is checked too: a loose fit is a fault as well.", "",
            "| Kind of part | How far a face can be off |", "|---|---|"]
    out += [f"| {k} | {t:.2f} |" for k, t, _ in KINDS if t is not None]
    out += ["", "| Close on purpose | and | Gap | Why it holds |", "|---|---|---|---|"]
    out += [f"| {a.rstrip(' (')} | {b.rstrip(' (')} | {lo:g} to {hi:g} | {why} |" for a, b, lo, hi, why in FITS]
    (ROOT / "docs/fits.md").write_text("\n".join(out) + "\n")


if __name__ == "__main__":
    write()
    for s in stacks():
        print("%-62s needs %.2f has %.2f" % s)
    print("\n".join(problems()) or "every stack fits at its worst case")
