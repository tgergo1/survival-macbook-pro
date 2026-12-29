"""Single source of truth for the sled geometry. All values in millimetres.

Sled origin = front-left-bottom corner of the base plate; x = right,
y = towards the rear (hinge), z = up. build_sled.py and check_model.py both
read from here, so a dimension only ever lives in one place.
"""
import json
from pathlib import Path

# ------------------------------------------------------------------ envelope
W, D = 355.7, 248.1          # MacBook Pro 16" footprint (Apple's published size)
CORNER_R = 15.0              # plan-view corner radius of the plates (matches the Mac, see MAC)
WALL_T = 3.0                 # perimeter wall thickness

BASE_T = 2.5                 # 6061 base plate; heat pipes sit flush in grooves in its underside
PCB_T = 1.6
PCB_TOP = 8.4                # back of the chips-down boards
PCB_Z0 = PCB_TOP - PCB_T     # chip side of the boards (faces down)

# Above the boards: an MHF4 plug (1.2 mm mated) and two crossing layers of
# 1.13 mm micro-coax must fit under the top plate.
COAX_D = 1.13
COAX_R = COAX_D / 2
MHF4_TAB_T = 0.4             # re-termination tab: a 5 x 5 mm PCB soldered to the pads the board's own RF jack left free
MHF4_RECEPT_H = 0.6          # MHF 4L receptacle height
MHF4_MATED_H = 1.4           # MHF 4L, the variant for 1.13 mm cable (plain MHF 4 plugs take 0.81 mm); 1.4 mm max mated
CABLE_GAP = 0.02             # modelling gap so stacked cables don't touch
Z_LOW = PCB_TOP + COAX_R + CABLE_GAP              # cables running along x
Z_HIGH = Z_LOW + COAX_D + 2 * CABLE_GAP           # cables running along y
TOP_CLEAR = 3.1              # PCB back -> underside of top plate: two crossing coax at their thickest (1.21 mm each), the flex, and a
                             # board 10 % thicker than its nominal 1.6 mm; fits.py adds it up
TOP_Z0 = PCB_TOP + TOP_CLEAR # 11.5
TOP_Z1 = TOP_Z0 + 1.0        # 1 mm top plate
assert Z_HIGH + COAX_R < TOP_Z0, "coax crossings must clear the top plate"
assert PCB_TOP + MHF4_TAB_T + MHF4_MATED_H < TOP_Z0

MAC_GAP = 2.6                # Mac bottom above the top plate: set by the four stud bodies, not by the feet
RAIL_T = 0.5                 # soft silicone pads under the Mac's feet: 0.2 mm short of touching, so a foot up to
MAC_FOOT_T = 1.9             # 0.2 mm taller than measured (1.9 mm, Apple side photo) never lifts the Mac off its studs
MAC_Z = TOP_Z1 + MAC_GAP
assert RAIL_T + MAC_FOOT_T < MAC_GAP, "the studs, not the feet, must set the gap"

FOOT_H = 4.1                 # sled feet (3M SJ-5744, 19.1 mm across): 4 mm intake gap under the blower grille

# ------------------------------------------------------------------ RF edge
SMA_X = W                    # bulkheads on the right-hand wall
Z_SMA = 6.3                  # bulkhead centre height (hole Ø6.5 fits the 8.3 mm wall)
SMA_HOLE_R = 3.25            # 6.5 mm D-hole for the 1/4-36 barrel
SMA_HOLE_FLAT = 3.0          # D-flat 3.0 mm above the axis (anti-rotation)
SMA_INSIDE = 8.0             # flange + body + crimp ferrule behind the panel (parts.SMA)
SMA_FERRULE_X = W - WALL_T - SMA_INSIDE   # pigtail enters the ferrule here
CABLE_DESCENT_X = SMA_FERRULE_X - 7.5     # S-bend from Z_LOW down to Z_SMA (bend R > 5x coax OD)
BOARD_MAX_X = 336.0          # boards stay left of the cable descent zone
COAX_MIN_BEND = 4.0          # mm, about 3.5 x the coax diameter, for the tight bends in the hinge
CORNER_R_CABLE = 5.0         # bend radius at each cable corner (>= 5x coax OD)

# ------------------------------------------------------------------ thermal
HP_ROUND_D = 5.0             # round pipe before flattening
HP_W, HP_T = 6.9, 1.7        # flattened section: same perimeter as the 5 mm round pipe
HP_BEND_R = 15.0             # centre-line bend radius, 3 x the round diameter
PAD_T = 0.5                  # thermal putty between chip and pedestal, nominal. Boards vary by 10 % in thickness and chips by 0.15 mm, so a
                             # cut pad would press too hard on one and miss the next; putty (t-Global TG-N8000) fills PAD_RANGE
PAD_RANGE = (0.2, 1.2)       # mm, bond line at the worst tolerances (the maker allows 0.25 to 8 mm; see fits.py)
PAD_GAP = 0.05               # modelling gap so the putty does not overlap the chip
HP_FIT = (0.2, 0.15)         # room beside and below each heat pipe in its groove: filled with solder paste or silver epoxy

# Three bought blowers, all 5 V with a PWM input. Free flow and shut-off pressure are the makers' figures.
# rect: x0, y0, x1, y1; out: the side the air leaves; inlets on both faces, the lower one through a grille.
CFM = 4.7195e-4              # m3/s
FANS = [
    dict(name="Front blower", part="Sunon EG50040S1-CJ60-S9A", rect=(124.25, 57.25, 174.25, 107.25), h=5.0, inlet_r=15.0,
         q_max=3.2 * CFM, p_max=125.5, watts=2.25, out="-Y", outlet=(133.0, 172.0)),      # cools the dock: heat pipe 4 and the front fins
    dict(name="Rear blower", part="Delta ND35B00", rect=(289.0, 214.5, 319.0, 244.5), h=4.75, inlet_r=9.5,
         q_max=1.05 * CFM, p_max=102.0, watts=0.5, out="-X", outlet=(218.0, 243.0)),      # the long rear fins: KrakenSDR, HackRF, modem
    dict(name="Right blower", part="Delta ND35B00", rect=(297.0, 183.0, 327.0, 213.0), h=4.75, inlet_r=9.5,
         q_max=1.05 * CFM, p_max=102.0, watts=0.5, out="+X", outlet=(185.5, 210.5)),      # the short right-hand fins: HackRF, Wi-Fi, LoRa
]
# Fin blocks, full height between the plates. run: air direction through the channels.
FINS = [
    dict(name="Fin stack (front)", x0=133.4, x1=178.4, y0=6.5, y1=54.7, run="Y", pitch=1.3, t=0.3, fan="Front blower"),
    dict(name="Fin stack (rear)", x0=16.0, x1=287.0, y0=233.0, y1=D - WALL_T - 0.1, run="Y", pitch=1.35, t=0.3, fan="Rear blower"),
    dict(name="Fin stack (right)", x0=329.5, x1=351.5, y0=184.0, y1=212.0, run="X", pitch=1.3, t=0.3, fan="Right blower"),
]
LTE_CABLE_SLOT = 1.6         # the LTE pigtail crosses the front fins in a slot this wide
PLENUM = dict(x0=16.0, x1=287.0, y0=217.7, y1=233.0)           # rear blower -> rear fins
FRONT_DUCT = dict(x0=132.0, x1=179.2, y0=3.1, y1=57.05, t=0.5)   # sheet walls from the front blower to the front wall
EXHAUST = dict(x0=16.0, x1=287.0)                              # opening in the rear wall
EXHAUST_FRONT = dict(x0=133.4, x1=178.4)                       # opening in the front wall
EXHAUST_RIGHT = dict(y0=184.0, y1=212.0)                       # louvre in the right wall
SIDE_INTAKE = dict(y0=216.0, y1=232.0)                         # louvre in the right wall, works on a soft surface too

# Heat pipes run in grooves in the UNDERSIDE of the base plate (flush with z = 0), because the pocket walls are one piece with the
# plate and stand across every route: from above no pipe could be laid in (assemble.py). 0.65 mm of plate stays between pipe and pocket. From
# the hot spots to the fin stack. Corner points in plan view; every corner is
# rounded to HP_BEND_R.
# Sintered copper pipes are sealed at both ends and cannot be cut, so every route is as long as a pipe that shops stock (HEAT_PIPE_STOCK).
HEAT_PIPES = [
    ("Heat pipe 1 (KrakenSDR bar)", [(150, 200), (28, 200), (28, 235.2), (183.68, 235.2)]),
    ("Heat pipe 2 (HackRF)", [(215, 180.5), (267, 180.5), (267, 242.9), (168.52, 242.9)]),
    ("Heat pipe 3 (Linux computer)", [(52, 90.3), (16, 90.3), (16, 242.9), (90.28, 242.9)]),
    ("Heat pipe 4 (dock)", [(26.5, 31), (176.5, 31)]),
    ("Heat pipe 5 (dock, second)", [(26.5, 44.7), (176.5, 44.7)]),      # shares the load of pipe 4
    ("Heat pipe 6 (Linux computer, LTE modem)", [(34, 82.4), (80, 82.4), (80, 52.4), (166.88, 52.4)]),
]
HEAT_PIPE_STOCK = (150, 200, 250, 300)       # mm, round 5 mm pipes on sale (ATS-HP-D5L...)


def rounded_path(pts, r=HP_BEND_R, n=10):
    """Axis-aligned polyline with every corner replaced by an arc of radius r."""
    import math
    out = [pts[0]]
    for a, b, c in zip(pts, pts[1:], pts[2:]):
        la, lc = math.dist(a, b), math.dist(b, c)
        u = ((a[0] - b[0]) / la, (a[1] - b[1]) / la)
        v = ((c[0] - b[0]) / lc, (c[1] - b[1]) / lc)
        cx, cy = b[0] + r * (u[0] + v[0]), b[1] + r * (u[1] + v[1])
        for k in range(n + 1):
            t = math.pi / 2 * k / n
            out.append((cx - r * v[0] * math.cos(t) - r * u[0] * math.sin(t),
                        cy - r * v[1] * math.cos(t) - r * u[1] * math.sin(t)))
    return out + [pts[-1]]


# Thermal estimate (check 15). Not a simulation: a lumped fan curve, duct loss
# and plate convection, to catch a cooling path that cannot work at all.
THERMAL = dict(
    entry_k=1.5,                           # losses in velocity heads of each fin block's open area: grille, entry, turn, exit
    turn_k=2.0,                            # more for the cover cables over the right blower and the rear plenum's long turn
    fin_eta=0.9,                           # fin efficiency
    recirc_k=2.0,                          # K, exhaust air drawn back in under the sled
    plate_ua=0.6,                          # W/K from the outside of the base and walls (natural convection + radiation)
    max_rise=25.0,                         # K, plate above ambient
)


def fin_block(f):
    """Channels of a fin block: open area (m2), length along the air (m), wetted area (m2), gap (m)."""
    across, along = (f["x1"] - f["x0"], f["y1"] - f["y0"])[::1 if f["run"] == "Y" else -1]
    n, gap, h = int(across / f["pitch"]), f["pitch"] - f["t"], TOP_Z0 - BASE_T
    return n * gap * h * 1e-6, along / 1000, 2 * n * h * along * 1e-6, gap / 1000


def fan_flow(fan, speed=1.0, loss=1.0):
    """Operating point (m3/s) of a blower on its own fin block: straight fan line against laminar channel
    friction plus turbulent losses."""
    if speed <= 0:
        return 0.0
    f = next(q for q in FINS if q["fan"] == fan["name"])
    area, length, _, gap = fin_block(f)
    if f["name"] == "Fin stack (rear)":                              # the plenum, not the fins, is the tight spot
        duct = (PLENUM["y1"] - PLENUM["y0"] - 2) * (TOP_Z0 - BASE_T - 1.2) * 1e-6
    else:
        duct = (fan["outlet"][1] - fan["outlet"][0]) * (fan["h"] - 1.2) * 1e-6
    k = THERMAL["entry_k"] + (0 if fan["name"] == "Front blower" else THERMAL["turn_k"])
    lo, hi = 0.0, fan["q_max"] * speed
    for _ in range(50):
        q = (lo + hi) / 2
        have = fan["p_max"] * speed ** 2 * (1 - q / (fan["q_max"] * speed))
        need = 12 * 1.9e-5 * q / area * length / gap ** 2 + loss * 0.59 * k * (q / duct) ** 2
        lo, hi = (q, hi) if have > need else (lo, q)
    return q


def fin_conductance(f, q):
    """W/K from the base under a fin block to the incoming air, for a flow q."""
    import math
    if q <= 0:
        return 0.0
    _, _, wet, gap = fin_block(f)
    ua = 7.54 * 0.027 / (2 * gap) * wet * THERMAL["fin_eta"]
    mc = q * 1.18 * 1005
    return mc * (1 - math.exp(-ua / mc))


# ------------------------------------------------------------------ boards
# KrakenSDR: KrakenRF publishes the enclosure drawing (github.com/krakenrf/krakensdr_docs, drawings/
# KrakenSDR.Enclosure.Drawing.NEW.png) but not the board. The case is 177.3 x 104.5 x 21.5 mm, in two milled halves; SMA
# centres at -57.5, -29.6, -1.7, +26.3, +54.2 mm from the centre line (CH4 ... CH0, a uniform 27.9 mm pitch); four M3 case
# screws at 162.6 x 88.8 mm. The bay takes the LARGEST board that case can hold with walls of 3.35 mm. The case screws pass the
# board, so it either has holes there or ends inside them (at most 159.6 mm wide): the four screws below stand in exactly these
# places and hold it both ways, through its holes, or with KRAKEN_TOE washers over its edge.
# Where its chips and sockets sit is an estimate too. Measure the real board, then machine this bay and its bar last.
KRAKEN_PITCH = 27.9
KRAKEN_CASE = (177.3, 104.5)
KRAKEN_WALL = 3.35           # thinnest case wall allowed for
KRAKEN_CASE_SCREWS = (162.6, 88.8)
KRAKEN_RECT = (3.7, 119.3, 174.3, 217.1)
KRAKEN_CX = (KRAKEN_RECT[0] + KRAKEN_RECT[2]) / 2
KRAKEN_CY = (KRAKEN_RECT[1] + KRAKEN_RECT[3]) / 2
KX = [KRAKEN_CX + 54.2 - i * KRAKEN_PITCH for i in range(5)]     # CH0 (right) ... CH4 (left)
KRAKEN_HOLES = [(KRAKEN_CX + i * KRAKEN_CASE_SCREWS[0] / 2, KRAKEN_CY + j * KRAKEN_CASE_SCREWS[1] / 2) for i, j in ((-1, -1), (1, -1), (-1, 1), (1, 1))]
KRAKEN_TOE = dict(od=9.0, t=0.8)     # for a board that ends inside the screws: large washers (DIN 9021 M3) grip its edge
KRAKEN_UFL_Y = 213.0

# The dock board's layout (hardware/dock/build_board.py): outline, screws and the body of every part, [ref, face, x, y, w, d, h].
DOCK_LAYOUT = json.loads((Path(__file__).resolve().parents[1] / "hardware/dock/places.json").read_text())
DOCK_AT = {r: (x, y, w, d, h) for r, _, x, y, w, d, h in DOCK_LAYOUT["parts"]}
DOCK_REFS = {face: [r[0] for r in DOCK_LAYOUT["parts"] if r[1] == face] for face in ("pocket", "lid")}
# Bulk capacitors on the dock: three on the 48 V rail and two at the Mac converter's output, KEMET T521X226M063ATE075 (22 uF, 63 V polymer tantalum, 7.3 x 4.3 mm). They are up to 4.3 mm
# high, as much as the whole pocket, so the base plate has a shallow recess under each: (x0, y0, x1, y1, depth).
BULK_RELIEF = [(x - 4.4, y - 2.9, x + 4.4, y + 2.9, 0.6) for x, y, *_ in (DOCK_AT[r] for r in ("C14", "C96", "C97", "C147", "C148"))]
# The board's left end is wider and reaches into a recess milled in the left wall: the shell tabs of the USB sockets need board where the wall
# stands. The front one takes the tongue with the radio silence switch and is open at the top, and so is the lever's slot: the board goes in left end first at a slant
# of 8 degrees and is then let down (assemble.py runs that path).
DOCK_WALL = dict(left=(0.4, 15.4, 58.1, 6.2, 9.0),           # x where the thin skin ends, y0, y1, z0, z1
                 front=(0.9, 78.4, 95.6, 5.1))               # y where the thin skin ends, x0, x1, z0
# chips/cans: (cx, cy, w, d, h) hanging below the PCB; back_chips: the same, standing on its back; ufl: connector names -> (x, y)
BOARDS = [
    dict(name="KrakenSDR (bare board, largest it can be)", art=("KrakenSDR", "5 x R820T2 + RTL2832U"), density=0.5, rect=KRAKEN_RECT, mat="pcb_black", holes=KRAKEN_HOLES, hole_washer=True, retermination=True,
         chips=[(87, 150, 9, 9, 1.0), (40, 140, 6, 6, 1.0), (140, 140, 5, 5, 1.0)],
         cans=[(x, 203, 21, 19, 3.4) for x in KX],
         ufl={f"Kraken CH{i}": (x, KRAKEN_UFL_Y) for i, x in enumerate(KX)}),
    # Our own boards name their layout: every part then stands where hardware/boards/<layout>/places.json has it.
    # L1 of the hub is a filter in the Airspy's 5 V: it keeps the converters' ripple out of the HF receiver. U23 drives the three blowers
    # (Microchip EMC2303-1: three PWM outputs, three speed inputs, on I2C; full speed if the dock falls silent).
    dict(name="USB 2.0 hub (low-rate devices)", art=("USB 2.0 HUB", "7 ports"), rect=(175, 114, 288, 134), holes=[(177.6, 117), (272, 117), (186, 131), (258, 131)], layout="usb_hub"),
    # LTE + GNSS modem: Quectel EG25-G, a 29 x 32 x 2.4 mm solder-down LTE Cat 4 module (USB 2.0) on a
    # small carrier of our own, with a 2-port USB hub and a USB-serial bridge on the modem's main UART:
    # macOS has a driver for the bridge but none for the modem's own ports. It replaces the Flipper One, which is 40 mm thick and cannot go inside.
    dict(name="LTE + GNSS modem (EG25-G carrier)", art=("LTE + GNSS", "carrier for EG25-G"), rect=(60, 62, 110, 106), mat="pcb_purple",
         cans=[(80, 85, 29, 32, 2.4)], layout="modem", ufl={"LTE": (100, 68), "GNSS": (100, 98)}),
    # Airspy HF+ Discovery: board measured from RigPix's inside photos, scaled by the
    # ATSAM3U1C's 14 x 14 mm LQFP-100 body: about 58 x 42 mm, four ~3.2 mm corner holes
    # ~4.5 mm in, SMA on a short edge (fits the published 60 x 45 x 10 mm case).
    # Parts on both sides, as in the photos: the L-shaped shield can faces down, the processor sits on the back.
    dict(name="Airspy HF+ Discovery (bare)", art=("AIRSPY HF+", "Discovery"), rect=(181, 64, 239, 106), mask="green_bright", hole_washer=True, retermination=True,
         holes=[(185.5, 68.5), (234.5, 68.5), (185.5, 101.5), (234.5, 101.5)],
         cans=[(205, 97, 30, 13, 2.0), (199, 83, 18, 15.1, 2.0)], back_chips=[(220, 77.5, 14, 14, 1.6)], ufl={"Airspy HF+": (189, 85)}),
    # Wi-Fi: SparkLAN WUBM-273ACN(-M12W), an MT7612U module for building in: 55 x 25 x 4.75 +-0.3 mm over its connector, two U.FL jacks,
    # 5 V. No hole positions are published, so it lies on VHB pads; chip and jack places are estimates. Its 12-pin wafer connector
    # comes off (it is taller than the pocket) and the USB wires go to its pads.
    dict(name="Wi-Fi adapter (SparkLAN WUBM-273ACN)", art=("Wi-Fi 2x2", "MT7612U"), rect=(245.5, 80, 300.5, 105), holes=[],
         chips=[(270, 92, 8, 8, 0.9)], ufl={"Wi-Fi A": (285, 98), "Wi-Fi B": (298.7, 102)}),
    # Proxmark3 RDV4: 87 x 54 mm board (Lab401 spec)
    dict(name="Proxmark3 RDV4 (bare)", art=("proxmark3", "RDV4"), rect=(180, 6, 267, 60), mat="pcb_black", holes=[(183, 9), (264, 9), (185.75, 57.6), (264, 57)],
         chips=[(210, 48, 14, 14, 1.2), (241, 48, 10, 10, 1.4)]),
    # Flipper Zero: its four inner boards are not published and its body is 100 mm long, so they do not fit this bay. This is a board of
    # our own with the same circuits (STM32WB55, CC1101, 125 kHz and NFC front ends), 67 x 36 mm.
    dict(name="Flipper Zero (its circuits on our own board)", art=("FLIPPER ZERO", "circuits"), rect=(269, 18, BOARD_MAX_X, 54), holes=[(272, 24.5), (333, 24.5), (272, 48), (333, 48)], layout="flipper",
         ufl={"Flipper Zero Sub-GHz": (277, 37)}),
    # BLE sniffer: Nordic nRF52840 Dongle (PCA10059), 46 x 15.24 mm; no mounting holes, held by a
    # VHB pad on its pocket wall. Its PCB antenna needs re-working to a pigtail inside the shielded sled.
    dict(name="BLE sniffer nRF52840 Dongle (PCA10059)", art=("nRF52840 Dongle", "PCA10059"), rect=(290, 120, BOARD_MAX_X, 135.24), holes=[],
         retermination=True,
         chips=[(316, 127.6, 7, 7, 0.9)], ufl={"BLE": (292, 127.6)}),
    # LoRa: RAKwireless RAK4630 module (nRF52840 + SX1262, 15 x 23 x 3 mm) soldered to a 35 x 30 mm carrier of our own, with a
    # 3.3 V regulator, USB and a programming header. The RAK4631 as sold plugs into a base board and cannot fit: see LORA_STACK.
    dict(name="LoRa node (RAK4630 carrier)", art=("LoRa NODE", "carrier for RAK4630"), rect=(301, 140, BOARD_MAX_X, 170), mat="pcb_purple",
         cans=[(318, 155, 23, 15, 3.0)], layout="lora", ufl={"LoRa": (309, 157)}),
    # Dock board: a USB 2.0 hub on the Mac's data port for the KrakenSDR, the Linux computer, the hub board and the dock's own serial
    # line. The HackRF goes to the Mac's charging port on its own, so the two fastest radios sit on two different root ports of the Mac
    # (480 Mbit/s each). Until December 2026 a Thunderbolt controller with two USB controllers stood here: no shop sells the Intel
    # JHL7440, so it was replaced. Plus the single-cable power path (see POWER). Two four-switch buck-boost converters (TI LM5177) make the
    # sled's 5.2 V rail and the Mac's 5 to 28 V, so either can come from any charger voltage. Their switches and coils stand in one row over heat
    # pipe 4. Three USB-C ports: the charger, and one plug into each of the Mac's two left ports (see POWER). Every part stands where the
    # board's layout has it.
    dict(name="Dock board (USB 2.0 hub, power path)", art=("DOCK", "USB 2.0 HUB + PD 3.1"), rect=(4, 16.5, 131.5, 56.5), outline=DOCK_LAYOUT["outline"], holes=[tuple(q) for q in DOCK_LAYOUT["holes"]],
         chips=[DOCK_AT[r] for r in DOCK_REFS["pocket"] if r != "SW1"], refs=[r for r in DOCK_REFS["pocket"] if r != "SW1"],
         back_chips=[DOCK_AT[r] for r in DOCK_REFS["lid"]], back_refs=DOCK_REFS["lid"]),
    # HackRF front end, in the HackRF's own pigtail. Receive path: a four-way switch (pSemi PE42442), one of three ways
    # (a 1090 MHz filter for aircraft, a high-pass that keeps FM and TV out, or straight through), a second switch, an
    # amplifier with a built-in bypass (Mini-Circuits TSS2-53LNB+), then the guard: a limiter (Skyworks SKY16602) and a
    # detector (ADL5904, 12 ns) that opens the switches and bypasses the amplifier when more than GUARD["trip_dbm"] arrives.
    # Because the guard sits behind the amplifier, it protects the HackRF from the amplifier too. Transmit path: the
    # fourth way, past filters and amplifier, on the dock's command and never in radio silence. It gets its 5 V from the hub:
    # the HackRF's antenna port cannot feed the amplifier. How well unpowered switches isolate is not in their data sheets.
    dict(name="HackRF front end (filters, amplifier, guard)", art=("RF FRONT END", "0.5-5 GHz"), rect=(268.5, 55.5, 310.5, 70.5), holes=[], layout="front_end",
         ufl={"Guard radio": (272.5, 60.3), "HackRF": (283.0, 62.5)}),
]


def _layout(spec, name):
    """Sets a board's parts to its layout. The module that "cans" already holds is left out."""
    parts = json.loads((Path(__file__).resolve().parents[1] / f"hardware/boards/{name}/places.json").read_text())["parts"]
    parts = [q for q in parts if tuple(q[2:]) not in {tuple(c) for c in spec.get("cans", ())}]
    for face, chips, refs in (("pocket", "chips", "refs"), ("lid", "back_chips", "back_refs")):
        spec[chips], spec[refs] = [tuple(q[2:]) for q in parts if q[1] == face], [q[0] for q in parts if q[1] == face]


for _b in BOARDS:
    if "layout" in _b:
        _layout(_b, _b["layout"])

# Height of the LoRa parts in the pocket under a chips-down board, mm. The plug-in stack is a lower bound: the module, the thinnest
# usual circuit board under it, and the lowest board-to-board connector there is.
LORA_STACK = dict(module=3.0, clear=0.3, plug_in=(3.0, 0.8, 0.6))

# Makers' figures. The guard's detector sits behind the amplifier; loss_db is what follows it (two pads of 3 dB, the last switch).
# hold_dbm: most that two pairs of diodes let reach the HackRF before the switch has opened (hardware/boards/limiter.py), leak_dbm what the limiter lets through.
# trip_dbm is the latest it can trip: 49 mV at the detector mean -9.8 dBm on the line, and one ADL5904 differs from the next by 2.5 dB, with heat 2.8 dB.
GUARD = dict(trip_dbm=-7.0, trip_ns=12.0, switch_ns=150.0, isolation_db=50.0, leak_dbm=6.0, hold_dbm=-3.6, loss_db=7.2)
# The rest of the front end. (MHz: dB) tables: PE42442 per pass, TSS2-53LNB+ gain, noise figure and bypass loss; the filter is a Tai-Saw TA1090EC SAW.
FRONT_END = dict(switch={900: 1.0, 2100: 1.2, 6000: 2.1}, saw_1090=2.3, highpass=0.6, limiter=0.3,
                 # outside its band: the SAW's data sheet promises 25 dB up to 970 MHz and from 1150 to 1300 MHz, nothing beyond; the high-pass starts at 440 MHz
                 saw_band=(1075, 1105), saw_stop=25.0, highpass_from=440, highpass_stop=20.0,
                 gain={500: 22.6, 1000: 22.5, 2000: 21.7, 3000: 20.6, 5000: 18.6}, nf={500: 1.3, 1000: 1.1, 2000: 1.2, 3000: 1.3, 5000: 1.3},
                 bypass={500: 0.7, 1000: 0.7, 2000: 0.9, 3000: 1.0, 5000: 0.9})

# The Linux computer: a Raspberry Pi Compute Module 5 (no wireless), chips down on the base plate, under a carrier of our own.
# Outline, thickness, stack and processor height: Raspberry Pi's data sheet. Places of the chips: the reverse-engineered board file at
# github.com/schlae/cm5-reveng, turned to stand upright here (its long side runs along y). The connectors, 33.92 mm apart: Raspberry Pi's own CM4 footprint.
LINUX = dict(name="Linux computer carrier", art=("LINUX", "carrier for CM5"), rect=(15.5, 58.3, 59.5, 117.3), top=9.0, t=1.0,
             module=(17.5, 60.3, 57.5, 115.3), module_t=1.24, stack=1.5, holes=[(21.0, 63.8), (54.0, 63.8), (21.0, 111.8), (54.0, 111.8)],
             chips=[("BCM2712", 40.5, 83.4, 17.0, 17.0, 2.2), ("LPDDR4X", 25.9, 83.4, 10.0, 14.5, 1.1), ("RP1", 35.7, 67.0, 12.0, 12.0, 1.2),
                    ("PMIC", 48.1, 105.3, 6.0, 6.0, 0.9), ("PHY", 47.0, 64.8, 7.0, 7.0, 0.8)],
             back_chips=[("eMMC", 30.75, 101.4, 11.5, 13.0, 0.9)], connectors=[(20.54, 90.34), (54.46, 90.34)], conn=(4.0, 22.5))
# The parts of the carrier, all on its upper face, where hardware/boards/linux has them: (name, x, y, w, d, h)
LINUX["parts"] = [(q[0], *q[2:]) for q in json.loads((Path(__file__).resolve().parents[1] / "hardware/boards/linux/places.json").read_text())["parts"]]
LINUX_Z0 = LINUX["top"] - LINUX["t"] - LINUX["stack"] - LINUX["module_t"]       # chip side of the module

# Radio silence: a slide switch in the front wall (C&K PCM12SMTR, 6.7 x 2.7 x 1.4 mm, 2 mm travel) under a tongue of the dock
# board. It does not ask any software: its line switches off the power of every board that can transmit, and holds
# the HackRF's transmit path open and its transmitter disabled. The LED beside it shows it. The wall is milled down to 0.9 mm here; the lever ends
# just behind its outer face, so that nothing catches on it: a fingernail or a pen moves it. The first choice (C&K OS102011MA1QN1) is 4.7 mm high
# and does not fit under the board.
SILENCE = dict(x=DOCK_AT["SW1"][0], y=DOCK_AT["SW1"][1], z=PCB_Z0 - 0.7, body=(6.7, 2.7, 1.4), slot=(5.4, 1.8), lever=(1.3, 1.0), proud=-0.2, led=DOCK_AT["D3"], led_z=PCB_Z0 - 0.5, pipe=0.8)
# Jack for the true-heading unit on the KrakenSDR's antenna array (3.5 mm, 4 pole: 5 V, ground, serial both ways), between two
# of the array's five jacks, where the rail's board has a window for it.
HEADING_JACK = dict(y=101.3, z=6.3, body=(12.0, 6.0, 5.0), hole_r=2.6, board=(331.5, 98.3, 340.7, 104.3))

# HackRF Pro: the board files are public (github.com/greatscottgadgets/hackrf-pro, KiCad, CERN-OHL-P). A place (x, y) in that file is
# HACKRF_AT + (x, y) here. All parts sit on one side, which looks down. These come off, because they are taller than the pocket or
# stick out: both SMA jacks and their neighbours on the edge, the USB-C socket, two buttons, the expansion sockets, and the
# 5.08 mm shield frame (TE 2118732-2) with its lid. A fence milled in the base stands on the frame's own pads instead.
HACKRF_SIZE = (120.0, 75.0)
HACKRF_AT = (175.0, 138.9)
HACKRF = dict(center=(HACKRF_AT[0] + 60, HACKRF_AT[1] + 37.5), ufl={"HackRF radio": (HACKRF_AT[0] + 7.5, HACKRF_AT[1] + 61)},     # level with the antenna jack P3 (left edge)
              rect=(HACKRF_AT[0], HACKRF_AT[1], HACKRF_AT[0] + HACKRF_SIZE[0], HACKRF_AT[1] + HACKRF_SIZE[1]),
              glb_origin=(60.0, 100.0),                                    # where the board's corner lies in the exported file
              drop=("P20", "P22", "P26", "P28", "SW1", "SW2", "TP6", "=>[0:1:1:40]", "=>[0:1:1:41]"),   # parts of the file that come off; the last two are the USB-C socket J1
              mcu=(92.0, 50.0, 12.0, 1.2),                                 # LPC4330FET180: no 3D model in the file; 12 mm, 1.2 mm high at most
              fence=(7.6, 32.95, 58.4, 71.05), fence_t=0.8)

# USB-C receptacles on the left wall (mid-mount, centred in the dock PCB)
USBC_PORTS = [("USB-C PD 3.1 in (the one cable, up to 240 W)", 22.5),
              ("140 W to the Mac, 15 W from it", 36.6),
              ("Data to the Mac, 15 W from it", 51.0)]
USBC = dict(x0=0.3, w=8.94, h=3.26)     # opening 0.3 mm behind the wall face

# Pedestals: (name, x0, y0, x1, y1). Heights come from the measured chip depth.
KRAKEN_BAR = ("KrakenSDR isothermal bar", min(KX) - 11.5, 192, max(KX) + 11.5, 214)
PEDESTALS = [
    KRAKEN_BAR,                                   # one bar under all 5 tuner cans
    ("LTE modem", 65, 68.5, 95, 101.5),
    ("Linux processor", 31.5, 74.4, 49.5, 92.4),
    ("Linux memory", 20.5, 75.7, 31.2, 92.8),
    ("HackRF processor", 261.0, 182.9, 273.0, 194.9),       # LPC4330
    ("HackRF converter", 218.9, 175.9, 225.9, 182.9),       # MAX5865
    ("HackRF transceiver", 215.8, 196.2, 222.8, 203.2),     # MAX2831
    ("Dock 5 V input MOSFETs", 35.2, 27.0, 39.8, 35.0),
    ("Dock 5 V inductor", 44.8, 24.4, 58.2, 37.6),
    ("Dock 5 V output MOSFETs", 59.0, 27.0, 63.4, 35.0),
    ("Dock Mac input MOSFETs", 80.9, 27.0, 85.5, 35.0),
    ("Dock Mac inductor", 90.5, 24.4, 103.9, 37.6),
    ("Dock Mac output MOSFETs", 104.8, 27.0, 109.3, 35.0),
    ("KrakenSDR hub", 82, 145, 92, 155),              # spreads into the base plate
    ("Wi-Fi chip", 265.5, 87.5, 274.5, 96.5),
]
PEDESTALS_PLATE_ONLY = {"KrakenSDR hub", "Wi-Fi chip", "HackRF transceiver"}     # allowed without a heat pipe

# ------------------------------------------------------------------ RF routing
# Each pigtail runs along y first (upper layer, Z_HIGH), turns once, then runs
# along x (lower layer, Z_LOW) to its bulkhead. Distinct x for every y-run and
# distinct y for every x-run means crossings are always one layer over the other.
# KrakenSDR lanes step by the channel pitch, so all 5 coherent channels have
# exactly the same Manhattan length (phase matched by construction).
KRAKEN_LANE0 = 64.9         # CH0 (rightmost on the board) takes the lowest lane
LANES = {f"Kraken CH{i}": KRAKEN_LANE0 + i * KRAKEN_PITCH for i in range(5)}
LANES.update({               # the other bulkheads sit in front of the Kraken group,
    "Flipper Zero Sub-GHz": 20.5,     # so an 8 mm spanner gets round every nut
    "LTE": 31.5,
    "Airspy HF+": 42.5,
    "HackRF": 53.5,
})

INNER_LINKS = [("HackRF radio", "Guard radio", 60.3, 4.5)]     # board-to-board pigtails: from, to, lane, corner radius
INNER_SIDESTEP = (-0.7, 15.0)                                 # mm: their y-run steps this far aside over this length, clear of the hub's wide flex

# ------------------------------------------------------------------ antenna cover
# Every antenna lives in one flat cover, so nothing has to be carried or plugged in. Closed, it lies on the Mac's closed lid and
# protects it. Open, it turns half round about a hinge behind the Mac and lies flat on the table behind the screen, inner face up:
# six telescopic whips fold up out of it, everything else is printed on the inside of its inner skin.
# The hinge axis is halfway between the two positions, so one plain hinge does both: closed the inner face is lid_gap above the
# lid, open the outer face stands on 2 mm feet on the table.
# Panel coordinates: x as in the sled; v = distance from the hinge axis along the panel; w = height off the axis plane.
# Closed: y = hinge_y - v, z = hinge_z + w. Open: y = hinge_y + v, z = hinge_z - w.
_LID_TOP = MAC_Z + 16.8
COVER = dict(
    lid_gap=1.0,             # felt pads (1.2 mm self-adhesive sheet, pressed to 1.0) between the cover and the lid
    t=13.5,                  # panel thickness: two layers of the YouLoop's cable under the antenna board, and an SMA nut lying flat
    feet=2.2, foot_r=3.95,   # 3M SJ5302 bumpers on the outer face
    hinge_y=D + 15.3,        # behind the open lid's lower edge (LID_KEEPOUT) and the rear jaws
    x=(0.0, W), v=(19.4, 263.4), r=15.0,
    skin=0.6,                # glass-fibre skins, outer and inner
    rim=2.5,                 # solid rim round the foam
    cable_w=2.4,             # space for two crossing layers of coax between the outer skin and the foam
    ear_r=7.5,               # hinge ears: radius round the axis
    ear_x=((-10.3, -4.9), (W + 4.3, W + 16.3)),          # left, right (the right one is hollow: all cables pass through it)
    ear_v=46.0,              # the ears reach this far into the panel
    lug_x=((-4.6, -0.3), (W - 6.0, W + 4.0)),            # the sled's side of the hinge
    base=(318.5, D, -2.0, W + 4.0, D + 13.0, 11.9),      # right-hand hinge base (x0, y0, z0, x1, y1, z1)
    notch=(320.8, 328.6, 9.3, 11.0),                     # rear-wall cable notch: x0, x1, z0, z1
    screws=((323.5, 4.6), (335.5, 4.6)), screw_y=D + 5.5, screw_len=12,   # 2 x ISO 4762 M2.5 into bosses in the rear wall
    left_y=(216.5, 270.5), left_screws=((220.5, 4.8), (229.5, 4.8)),      # left bracket: 2 x M2x8 into bosses in the left wall (y, z)
    left_cbore_x=-2.4,
    pin=(4.5, 3.5), pin_x=(W + 2.0, W + 8.0),            # hollow stainless pin on the right: outer and inner radius
    pin_left=(2.5, -9.0, -1.0),                          # solid pin on the left: radius, from, to
)
COVER["hinge_z"] = (_LID_TOP + COVER["lid_gap"] + COVER["t"] - FOOT_H + COVER["feet"]) / 2
COVER["w"] = (_LID_TOP + COVER["lid_gap"] - COVER["hinge_z"], _LID_TOP + COVER["lid_gap"] + COVER["t"] - COVER["hinge_z"])     # inner and outer face
# ---- What is bought, and how its maker wants it mounted. Everything that radiates is a product on sale; prices without tax and stock as
# the shops' pages showed them in autumn and winter 2026.
# size: outline from the data sheet, mm. clear: distance to metal, mm (the maker's figure, or "assumed" where it gives none).
PRODUCTS = {
    "ANT700": dict(maker="Great Scott Gadgets", what="telescopic antenna, 300 to 1100 MHz, SMA plug with elbow", length=(95.0, 245.0), grams=13.5,
                   url="https://greatscottgadgets.com/ant700", price="29.50 USD", stock="in stock at SparkFun and Core Electronics"),
    "ANT500": dict(maker="Great Scott Gadgets", what="telescopic antenna, 75 to 1000 MHz, SMA plug with elbow", length=(200.0, 880.0), grams=25.0,
                   url="https://greatscottgadgets.com/ant500/", price="about 45 USD", stock="in stock at some resellers"),
    "YouLoop": dict(maker="Airspy", what="passive magnetic loop, 10 kHz to 30 MHz (VHF up to 300 MHz), made for the Airspy HF+ Discovery", grams=210.0,
                    url="https://airspy.com/youloop", price="about 30 USD", stock="31 at rtl-sdr.com"),           # weight estimated from 4 m of RG402
    "FXUB63.07.0150C": dict(maker="Taoglas", what="LTE flex antenna, 617 to 5925 MHz", size=(96.0, 21.0, 0.2), clear=20.0, clear_from="maker: at least 10, ideally 20",
                            cable=150.0, eff={700: .246, 830: .574, 890: .574, 1750: .675, 1950: .675, 2535: .743}, url="https://azcus.digikey.com/en/products/detail/taoglas-limited/FXUB63-07-0150C/4965532", price="6.81 USD", stock="1797 from a DigiKey marketplace seller, else 10 weeks"),
    "206764-0100": dict(maker="Molex", what="868/915 MHz flex dipole", size=(87.4, 12.4, 0.2), clear=20.0, clear_from="maker", cable=100.0, eff={866: .70, 915: .70},
                        url="https://www.digikey.de/en/products/detail/molex/2067640100/9520958", price="4.86 EUR", stock="4796 at DigiKey"),
    "FXP830.07.0100C": dict(maker="Taoglas", what="2.4/5 GHz Wi-Fi flex antenna", size=(42.0, 7.0, 0.1), clear=20.0, clear_from="assumed, the maker gives none", cable=100.0, eff={2442: .53, 5500: .63},
                            url="https://www.digikey.co.uk/en/products/detail/taoglas-limited/FXP830-07-0100C/2690267", price="5.41 GBP", stock="5033 at DigiKey"),
    "AP.12F.07.0045A": dict(maker="Taoglas", what="active GPS/Galileo L1 patch, 1.8 to 5.5 V", size=(13.4, 13.4, 6.3), cable=45.0, zenith_dbic=-5.0,
                            url="https://www.digikey.co.uk/en/products/detail/taoglas-limited/AP-12F-07-0045A/3877418", price="13.57 GBP", stock="998 at DigiKey"),
    "142-0701-881": dict(maker="Cinch Johnson", what="SMA jack for the edge of a 0.8 mm board", url="https://www.digikey.com/en/products/detail/cinch-connectivity-solutions-johnson/142-0701-881/210495", price="see shop", stock="active part"),
}
# Whips: they screw onto SMA jacks on the edges of the antenna board, lie in its slots and stand up on their own elbows. Where the elbow
# sits and how thick the tubes are is not in any data sheet: the slots leave room, measure one before milling.
WHIP = dict(nut_r=4.62, nut_l=8.0, elbow=15.0, d=6.0, knuckle_r=4.0, half=5.3, thread_r=3.05, thread_l=9.5, stud=1.0)
SMA_W = 7.8                  # the jacks' axis over the outer face
# The antenna board: one ordinary 0.8 mm two-layer board. Its copper is the whips' ground plane, its edges carry the jacks, its traces
# (50 ohm, the five KrakenSDR ones of one length) and small coax sockets collect every antenna's signal at the hinge side.
COVER_PCB = dict(x=(80.0, 348.0), v=(50.0, 259.5), t=0.8, z=(SMA_W + 0.64, SMA_W + 1.44), trace=150.0)
ARRAY = dict(x=194.0, v=153.0, r=70.0, first=-48.8)         # five whips on a true circle, each folding along the tangent like a pinwheel


def _whips():
    import math
    out = []
    for i in range(5):
        a = math.radians(ARRAY["first"] + 72 * i)
        out.append((f"Kraken CH{i}", ARRAY["x"] + ARRAY["r"] * math.cos(a), ARRAY["v"] + ARRAY["r"] * math.sin(a), ARRAY["first"] + 72 * i + 90, "ANT700"))
    return out + [("HackRF", 318.0, 236.0, -90.0, "ANT500"), ("Flipper Zero Sub-GHz", 336.0, 110.0, 90.0, "ANT700")]


COVER_WHIPS = _whips()       # (feed, x and v of the elbow, direction it folds in, degrees from +x to +v, product)
WHIP_SETTINGS = {434: 165.0, 868: 83.0, 1090: 80.0}          # MHz: height over the elbow to pull the five array whips to, mm
LID_LEAN = (10.0, 24.0)      # the open lid may lean back this far past upright: more, and a whip touches it
# The YouLoop travels rolled up in a bay under the board's middle, behind a door in the outer face; in use it hangs or stands beside the
# table on its own 2 m cable and plugs into the jack in the cover's right-hand edge.
LOOP_BAY = dict(r=63.0, wall=1.2, core_r=34.0, pcb_r=35.0, coil_r=60.1, coax_r=1.79, metres=4.0, jack=(345.0, 204.0),
                parts=(("balun", 50.0, 32.0, 9.0, 0.0, -6.0), ("inverter", 30.0, 10.5, 9.0, 0.0, 16.5)))      # their sizes are guesses: Airspy gives none
# The rail beside the sled: a small circuit board of our own with nine ordinary SMA plugs (Amphenol RF 132133), one per jack, and a U.FL
# socket for each cable. Every plug's nut stands free between sled and rail, so an 8 mm spanner reaches it. Behind it lies a trough that takes
# the cables back to the hinge. (Until December 2026 it had nine push-on plugs that nobody sells.)
SMA_PLUG = dict(part="Amphenol RF 132133", front=3.4, nut_l=8.40, seat=12.86, af=8.0, base=7.0, nose_r=3.55, legs=1.2)    # maker's drawing; front: nut's
                             # lip ahead of the mating plane (SMA standard, about 3.4); legs: what stands behind a 0.8 mm board after trimming
_JACK_OUT = 6.6              # how far the sled's SMA jacks stand out (parts.SMA)
RAIL_SEAT = W + _JACK_OUT - SMA_PLUG["front"] + SMA_PLUG["seat"]          # front face of the rail's board
RAIL = dict(
    x=(W + 8.4, W + 19.0), y=(13.5, 184.5), z=(-2.8, 12.0), wall=0.9,
    duct=dict(x=(W + 8.4, W + 14.3), z=(-2.8, 2.6)),       # behind the jacks only a low duct is left, clear of the right-hand louvres
    lip=1.3, box_x=W + 12.2, window_r=3.6,                 # in front of box_x only the low trough, open upwards under the nuts; a window leaves the heading jack free
    board=(RAIL_SEAT, RAIL_SEAT + 0.8),
    sockets={"Kraken CH0": 70.9, "Airspy HF+": 75.5, "HackRF": 79.0, "LTE": 82.5, "Flipper Zero Sub-GHz": 86.0,       # y of each cable's socket: the board's
             "Kraken CH1": 106.8, "Kraken CH2": 130.7, "Kraken CH3": 154.6, "Kraken CH4": 170.5})                     # traces bring them close to the hinge
# Every coax is a ready-made cable from one shop (Data Alliance, 1.13 mm): (kind, inches). Nothing is crimped. What is too long lies in the foam.
INCH = 25.4
COAX_BUY = {
    "HackRF radio": ("MHF4 to MHF4", 10), **{f"Kraken CH{i}": ("MHF4 to SMA jack", 14) for i in range(5)}, "Flipper Zero Sub-GHz": ("MHF4 to SMA jack", 4),
    "LTE": ("MHF4 to SMA jack", 12), "Airspy HF+": ("MHF4 to SMA jack", 8), "HackRF": ("MHF4 to SMA jack", 3),
}
COAX_BUY_COVER = {           # rail to antenna board, then the five that come straight from their radios through the hinge
    **{n: ("MHF4 to U.FL", 16) for n in RAIL["sockets"]}, "LTE": ("MHF4 to U.FL", 32), **{n: ("MHF4 to U.FL", 32) for n in ("Wi-Fi A", "Wi-Fi B", "BLE", "GNSS", "LoRa")},
}
COAX_SLACK = 4.0             # mm a bought cable must be longer than its route
UFL_MATED_H = 2.5            # a U.FL plug on its socket, at most (Hirose)
# Feeds: name -> (lane y, column x). Each pigtail runs along y (upper layer) to
# its lane, along x (lower layer) to its column, then along y (upper layer, over
# the blower) out through the rear-wall notch. Lower lanes take columns further
# right, so no bend sits under another cable's run.
COVER_FEEDS = {
    "Wi-Fi B": (57.5, 327.25),
    "BLE": (70.5, 326.0),
    "Wi-Fi A": (75.0, 324.75),
    "GNSS": (88.2, 323.5),              # between the Airspy's processor and its USB connector
    "LoRa": (127.5, 322.25),
}
LORA_REGION = "EU868"        # or "US915": the bought antenna covers both, the radio's settings differ
LORA_BANDS = {"EU868": (863, 870), "US915": (902, 928)}
LORA_TX_DBM = {"EU868": 16, "US915": 22}       # setting for the SX1262: about 14 dBm radiated is the limit in most EU 868 MHz channels
# Stick-on antennas under the inner skin, clear of the board's copper. The LTE one lies square to the nearest array
# whip: that puts 2 dB less into the KrakenSDR than the other end of the strip. (feed, x0, v0, x1, v1, lowest MHz, highest MHz, product)
COVER_ELEMENTS = [
    ("LTE", 8.0, 124.4, 29.0, 220.4, 698, 2690, "FXUB63.07.0150C"),
    ("LoRa", 12.0, 27.0, 24.4, 114.4, *LORA_BANDS[LORA_REGION], "206764-0100"),
    ("Wi-Fi A", 40.0, 55.0, 47.0, 97.0, 2400, 2483.5, "FXP830.07.0100C"),
    ("Wi-Fi B", 40.0, 130.0, 47.0, 172.0, 2400, 2483.5, "FXP830.07.0100C"),
    ("BLE", 40.0, 210.0, 47.0, 252.0, 2400, 2483.5, "FXP830.07.0100C"),
]
FLEX_LEADS = {"LTE": 191.0, "LoRa": 106.0, "Wi-Fi A": 76.0, "Wi-Fi B": 151.0, "BLE": 231.0}        # v where each one's own lead runs to the board
GNSS_PATCH = dict(product="AP.12F.07.0045A", x=336.0, v=228.0)          # looks up through a cut-out in the board
GNSS_LNA = dict(gain=28.0, nf=2.0, p1db_out=5.0, reject=25.0)           # inside the patch, data sheet at 3 V; reject at 100 MHz or more from L1
COVER_MIN_GAP = 10.0         # mm between neighbouring antennas
COVER_MIN_SPACING = {("Wi-Fi A", "Wi-Fi B"): 300e3 / 2400 / 2}    # lambda/2 centre to centre, for MIMO
KRAKEN_LENGTH_TOL = 0.5      # mm, max spread across the 5 Kraken pigtails

# ------------------------------------------------------------------ power budget (estimates)
POWER_W = {
    "KrakenSDR (5 tuners, onboard hub)": 11.0,
    "Linux computer (CM5, clock capped)": 5.0,           # measured by others: 2.7 W idle, 6.7 to 8 W flat out at full clock
    "LTE + GNSS modem (est., LTE active)": 4.0,
    "Dock board (controllers, USB 2.0 hub)": 2.7,         # 1.2 W of it on the hub board: a seven-port hub at 0.2 A and its 3.3 V regulator
    "HackRF (RX)": 2.5,
    "HackRF front end (amplifier, filters)": 0.6,        # 94 mA at 5 V for the amplifier
    "Wi-Fi adapter": 2.0,
    "Airspy HF+ Discovery": 1.0,
    "Fans (PWM)": 3.25,
    "Proxmark3 RDV4": 0.8,
    "True-heading unit (on the array)": 0.7,             # outside the sled
    "Flipper Zero": 0.3,
    "LoRa node (RX)": 0.2,
    "BLE sniffer": 0.1,
}

# ------------------------------------------------------------------ MacBook Pro 16"
# Apple publishes the envelope (355.7 x 248.1 x 16.8 mm, 16-inch 2021 and later)
# but no dimensioned drawing. The rest is MEASURED from Apple's own straight-on
# photos (scale set by the published width and depth; see docs/mac_measurements.md):
#   underside: support.apple.com/100572 (bottom case service guide), 0.219 mm/px,
#              width/depth scales agree to 0.1 %
#   sides:     support.apple.com/111901 (tech specs port images), 0.267 mm/px
# Accuracy is about +-0.5 mm (one or two pixels); check against your own Mac.
MAC = dict(
    W=W, D=D, H=16.8,            # published
    base_h=12.6, lid_h=4.0,      # measured: lid/base seam in the side photo
    r_plan=15.0,                 # measured: plan corner radius 16.0 front, 13.9 rear (bottom photo)
    r_bot=2.5,                   # estimate: bottom edge fillet
    r_top=1.2,                   # estimate: top deck edge fillet
    foot_d=19.0, foot_inset=(26.2, 26.7),   # measured: 4 round feet, centres 26.2 mm from the sides, 26.4/27.0 mm from front/rear
    mass_kg=2.15,                # published (16-inch, M5 Max, 2026)
)
# Bottom-case screws (measured): x 10.0/10.3 and 119.0/119.6 mm from each side,
# 10.4 mm from the front (4 short) and 10.8 mm from the rear (4 long), heads ~3.3 mm.
MAC_BOTTOM_SCREWS = [(10.3, 10.4), (119.3, 10.4), (W - 119.3, 10.4), (W - 10.3, 10.4),
                     (10.3, D - 10.8), (119.3, D - 10.8), (W - 119.3, D - 10.8), (W - 10.3, D - 10.8)]
# Side intake vents on the underside edge (measured): 25.5 to 150.5 mm from the front, both sides.
MAC_VENTS = dict(y0=25.5, y1=150.5)
# Side ports (measured centres, mm from the FRONT edge): (name, side, y, opening w x h, mating plug overmould w x h).
# Overmould sizes are typical values for each connector type.
MAC_PORTS = [
    ("MagSafe 3", "L", 212.5, (9.6, 3.0), (12.0, 5.0)),
    ("Thunderbolt 4 L1", "L", 193.8, (8.9, 3.2), (12.2, 6.5)),
    ("Thunderbolt 4 L2", "L", 178.8, (8.9, 3.2), (12.2, 6.5)),
    ("Headphone", "L", 166.0, (3.6, 3.6), (7.0, 7.0)),
    ("HDMI", "R", 212.3, (14.4, 4.6), (21.0, 10.5)),
    ("Thunderbolt 4 R", "R", 193.8, (8.9, 3.2), (12.2, 6.5)),
    ("SDXC", "R", 169.2, (24.0, 2.2), (24.0, 2.1)),
]
# Keyboard, trackpad and display. Apple publishes the key count (78, ANSI) and the panel (3456 x 2234 pixels at
# 254 per inch). An owner measured the trackpad as half a millimetre short of 160 and one short of 100 mm
# (forums.macrumors.com, thread 2327176). The rest is an estimate: 19 mm key pitch (the full-size standard;
# 14.5 keys then fill the width between the speakers), the notch (185 x 32 points at 2 pixels each, from memory
# of macOS's own figures) and every position on the deck.
MAC_KEYBOARD = dict(pitch=19.0, row=18.9, gap=2.6, units=14.5, y0=118.0, depth=1.3, proud=0.15, r=1.5)   # y0: front edge of the well
MAC_TRACKPAD = dict(w=159.5, d=99.0, y0=9.0, r=7.0)
MAC_DISPLAY = dict(w=3456 / 254 * 25.4, h=2234 / 254 * 25.4, top=5.0, r_top=4.0, notch=(37.0, 6.4), glass_rim=1.1, chin=3.5)
MAC_THUMB = dict(w=62.0, depth=2.4, h=1.5)          # finger scoop in the front edge (estimate)
MAC_PORT_CZ = 8.4                 # measured: port centres above the Mac's bottom face
MAC_PLUG_LEN = 40.0               # plug + strain relief sticking out of the side
# Lid swing (estimate): when open, the display's lower edge drops behind the
# base's rear face. Keep this box clear: up to 8 mm behind the rear face, from
# 5 mm above the Mac's bottom face upward.
LID_KEEPOUT = dict(dy=8.0, z_above_bottom=5.0)

# ------------------------------------------------------------------ mount (Mac to sled)
# Slide-in cradle: the Mac slides in from the front between four foam-lined side
# jaws, stops against two rear corner stops and is locked by two spring pawls
# that pop up in front of its front face. Lift is held by the jaws' clamp
# friction (the MacBook has no undercut that could be hooked without covering
# a port, a vent or the lid's path).
JAW_T = 2.5                  # 6061 jaw web, black anodised
LINER_T = 1.5                # neoprene sponge (RS PRO 733-6731, 122 kg/m3), free thickness
LINER_SQUEEZE = 0.45         # interference per side: the jaws sit this much closer than the free liner needs, so the foam stays pressed
                             # (modelled as overlap). The liners centre the Mac and stop rattle; the four studs hold it.
LINER_RANGE = (0.12, 0.75)   # squeeze the foam works in: 8 to 50 % of its thickness
MAC_WIDTH_TOL = 0.2          # estimate: total width tolerance of the Mac
JAW_TOL = 0.1                # each jaw's position: machining and screw play against its pin
STOP_T = 0.8                 # TPU 85A pads of the two rear stops, which must not give
FLANGE_T = 1.2               # jaw flange on the top plate, under the Mac's edge (1.4 mm air gap left)
FLANGE_W = 6.0               # flange reaches this far in under the Mac
JAWS = [   # side, y0, y1, top above the Mac's bottom face, rear corner return
    dict(name="Jaw FL", side="L", y0=8.0, y1=25.0, top=7.0, rear=False),    # ends before the side intake vents
    dict(name="Jaw FR", side="R", y0=12.0, y1=25.0, top=7.0, rear=False),
    dict(name="Jaw RL", side="L", y0=200.0, y1=D, top=3.0, rear=True),
    dict(name="Jaw RR", side="R", y0=220.0, y1=D, top=3.0, rear=True),
]
REAR_RETURN = 28.0           # rear stop wraps 28 mm in from each side (about 14 mm of contact past the corner radius)
JAW_SCREWS = {"Jaw FL": (10.0,),     # one screw: the dock's USB-C ports fill the wall behind
               "Jaw FR": (14.0,), "Jaw RL": (221.0, 238.0), "Jaw RR": (233.0, 241.0)}
JAW_PINS = {"Jaw FL": 20.0, "Jaw FR": 22.0}   # y of a 1.5 mm locating pin in each one-screw jaw, so it cannot turn
JAW_SCREW_X = 4.0            # countersunk screws through the flange, top plate and into the wall boss
LATCH = dict(x0=15.5, x1=30.5, y0=-6.5, z0=0.5,            # block in front of the sled's front wall (left; mirrored)
             pawl_x=(19.5, 24.5), pawl_y=(-3.2, -0.2), pawl_up=2.5,  # pawl rises 2.5 mm above the Mac's bottom face
             pin_z=10.0, spring=dict(od=2.75, wire=0.25, turns=12, free=15.7, solid=5.0, rate=0.18),
             screws=((18.0, 5.0), (27.5, 5.0)))          # (x, z) of the two M2 screws into the front wall
SILICONE_RAILS = [(16.0, 42.0), (W - 42.0, W - 16.0)]       # x ranges; the Mac's feet sit on these

# ------------------------------------------------------------------ fasteners
WALL_BOSS_R = 2.0            # bosses milled inside the perimeter wall, tapped M2
TOP_SCREWS = [               # ISO 14583 M2x4 pan head through the top plate into wall bosses
    (4.0, 88.0), (4.0, 114.6),              # the KrakenSDR fills the wall behind these
    (60.0, 4.0), (125.0, 4.0), (185.0, 3.6), (222.0, 3.6), (293.0, 4.0),
    (W - 4.0, 59.2), (W - 4.0, 106.75), (W - 4.0, 134.65), (W - 4.0, 162.55),
]
BOSS_R = 2.2                 # board standoff bosses (milled), tapped M2 / M2.5
HOLE_INSET = 3.0             # default board hole inset from each corner
# HackRF Pro corner mounting holes (world mm): 3.2 mm, 4 mm in from each edge in the KiCad design.
# check_model.py compares them with the holes found in the original board.
HACKRF_HOLES = [(HACKRF_AT[0] + x, HACKRF_AT[1] + y) for x, y in ((4, 4), (116, 4), (116, 71), (4, 71))]
MIN_ENGAGEMENT = 1.5         # x nominal diameter of thread engaged in aluminium

# ------------------------------------------------------------------ bolting the sled to the Mac
# Four of the Mac's eight P5 pentalobe bottom-case screws (four 9.1 mm and four
# 5 mm on the 2021 16", per iFixit) are replaced by STUD SCREWS: the same thread,
# the same thread length and the same under-head shape as the stock screw they
# replace, so nothing goes deeper into the Mac than before. Instead of a
# pentalobe head, each has a 4 mm stainless body that bridges the 2.6 mm gap to
# the sled's top plate and carries an M2 female thread. An M2 countersunk screw
# from under the sled, through a column milled in the base, pulls the stud down
# onto the top plate. Screw positions are measured from Apple's underside photo;
# check them (and the thread) against your own Mac before machining.
MAC_STUDS = [  # (x, y) of the four corner screws, measured from Apple's bottom-case photo
    (10.3, 10.4), (W - 10.3, 10.4), (10.3, D - 10.8), (W - 10.3, D - 10.8),
]
STUD = dict(body_d=5.5, flats=4.5, thread_depth=2.4)   # wide enough to bridge the oversize hole
# The stock bottom-case screws are SHOULDER screws: a flat countersunk head, a
# smooth shoulder and a short thread at the tip. Measured from Apple's part
# photos (support.apple.com/100570, 923-06866 front / 923-06867 rear), scaled
# to iFixit's 5 mm and 9.1 mm lengths: head ~2.7 mm, shoulder ~2.0 mm, thread
# ~1.75 mm major at ~0.37 mm pitch (so about M1.7 x 0.35, not a common metric
# size), ~2.2 mm of thread. The stud copies these exactly (it is only the head
# end that changes), so check one stock screw with a caliper and thread gauge.
STOCK_SCREW = {
    "front": dict(length=5.0, head_d=2.7, head_h=0.9, shoulder_d=2.0, shoulder_len=1.7, thread_d=1.75, thread_len=2.2,
                  pitch=0.37, apple_part="923-06866 (silver) / 923-06868 (space gray)"),
    "rear": dict(length=9.1, head_d=2.7, head_h=0.85, shoulder_d=2.0, shoulder_len=5.95, thread_d=1.75, thread_len=2.3,
                 pitch=0.37, apple_part="923-06867 (silver) / 923-06869 (space gray)"),
}
# The bolts FLOAT: photo measurements are good to about 0.5 mm, so each bolt runs in an
# oversize hole and clamps through a wide washer. A stud may sit up to MOUNT_TOL off.
MOUNT_TOL = 0.7              # mm, radial error each stud position may have
COLUMN_HOLE_R = 1.8          # 3.6 mm hole for the 2 mm bolt
COLUMN_R = 2.9               # column milled under each stud
COLUMN_FOOT = (5.4, 4.6)     # its wider foot around the counterbore: radius, top z
STUD_CBORE = (4.5, 3.5)      # counterbore from below: radius, depth
STUD_WASHER = (2.2, 7.0, 0.8)    # DIN 9021 M2 as sold: inner, outer, thickness
STUD_BOLT_LEN = 12           # ISO 14583 M2x12 pan head, from under the base
STUD_WRENCH = dict(w=8.0, t=1.6, reach=25.0)   # thin open wrench that holds a stud's flats while its bolt is tightened
FOOT_R = 9.55                # 3M SJ-5744 bumper
SLED_FEET = [(26.0, 10.0), (W - 26.0, 10.0), (26.0, D - 14.0), (W - 26.0, D - 14.0)]
MIN_ENGAGEMENT_STEEL = 1.0   # x d, thread engaged in a stainless female thread

# ------------------------------------------------------------------ one-cable power
# One USB-C PD 3.1 charger plugs into the sled. The dock board takes up to 240 W (48 V, 5 A EPR). Two
# four-switch buck-boost converters (TI LM5177, 3.5 to 60 V in) hang on it: one makes the sled's 5.2 V, the other
# the Mac's voltage: 16" models from November 2023 on take 140 W over USB-C (2021-22 models only over MagSafe). A
# buck-boost makes its voltage from any input, higher or lower, so a 28 V charger can feed the Mac 28 V and a 20 V one 20 V.
# The bridge plugs into BOTH left ports of the Mac. The charging port gives the Mac its power and carries the HackRF's
# USB 2.0; the data port carries everything else's and never charges the Mac, so its direction never changes and it offers 5 V at every moment. Without a charger
# both feed the sled (Apple's ports source 15 W), each through its own current-limited switch, so neither is overdrawn
# and neither can push current into the other. When a charger is pulled, the data port alone carries the sled until
# the charging port has turned round (up to gap_s): a comparator cuts the big loads within shed_s, before the input
# capacitors are empty, and the dock switches them on again when both ports deliver. Nobody has yet measured whether both left
# ports give 15 W at once, so the dock plans with the current each port advertises, and sheds more if it is less. The dock
# re-advertises the Mac's power whenever the sled's load or the charger changes, so the charger is never overdrawn.
POWER = dict(
    eff_5v=0.91,             # any input -> 5.2 V, buck-boost (estimate)
    eff_mac=0.97,            # any input -> 28/20 V to the Mac (estimate)
    vin_min=4.5,             # lowest converter input the dock allows itself (LM5177 runs down to 3.5 V)
    vin_max=60.0,            # LM5177 input range
    gap_s=1.3,               # longest time without VBUS while the port's role turns round (USB PD: tSrcRecover 1.0 s + tSrcTurnOn 0.275 s)
    shed_s=0.2e-3,           # comparator and load switches: the big loads are off this long after the charger's voltage falls
    shed_drop=0.10,          # the comparator trips when the charger's voltage is this far below its normal value
    shed_lag_s=20e-6,        # its input filter (10 us), the comparator, a logic gate and the Mac converter's enable pin
    bulk_f=128e-6,           # capacitance on the converters' input at 20 V, the worst case for the shut-off: 3 x 22 uF polymer and what bias and ageing leave of 11 x 10 uF ceramic (5.7 uF each)
    port_limit_a=2.9,        # each Mac port's current limit; the dock trims it against its own shunt (untrimmed it is only good to 10 %)
    port_limit_tol=0.02,
    surge=0.25,              # a board draws this much more for 0.2 s when it starts (assumption); on the battery there must be room for it
    ripple=0.03,             # and the running boards' load wanders by this much (assumption)
    # coldest plate a bought board is switched on at, C. Linux: the Compute Module 5's product brief; modem: Quectel's EG25-G; the others
    # name no lower limit, so they count as made for 0 C and up. A board that is not listed is good for -40 C
    cold_min_c={"KrakenSDR (5 tuners, onboard hub)": 0.0, "HackRF (RX)": 0.0, "Wi-Fi adapter": 0.0, "Airspy HF+ Discovery": 0.0, "Proxmark3 RDV4": 0.0,
                "Linux computer (CM5, clock capped)": -20.0, "LTE + GNSS modem (est., LTE active)": -35.0},
    trim_mac_w=60.0,         # what the Mac still gets when the plate is warm and the dock trades charging for comfort
    fan_battery=0.69,        # fan speed limit on the Mac's battery: power goes with the cube, so a third
    overhead_w=1.0,          # PD controllers, OR-ing, quiescent
    headroom=0.10,           # keep 10 % of the charger's rating unused
    mac_max_w=140.0,         # 16" MacBook Pro, late 2023 or newer
    mac_ports_w=(15.0, 15.0),    # what the Mac's data port and its charging port supply (5 V 3 A each; the dock uses the voltage it measures)
    eff_backfeed=0.93,       # Mac's 5 V -> 5.2 V (estimate, almost 1:1)
    lte_2g_peak_w=8.4,       # what the modem draws for 0.6 ms at a time in 2G; the dock locks it to LTE (AT+QCFG="nwscanmode",3)
    # fixed PD source voltages the dock can offer the Mac, current set in 50 mA steps;
    # 28 V (EPR) only from a >= 140 W charger
    mac_voltages=[28, 20, 15, 9, 5],
    chargers_w=[240, 140, 100, 65, 0],
    charger_volts={240: 48, 140: 28, 100: 20, 65: 20},
    # shed in this order when the budget is short (first = first to go), then whatever still fits comes back, last shed first.
    # On the battery this leaves the KrakenSDR, the Linux computer and the heading unit: direction finding. Switch the KrakenSDR
    # off and the HackRF and the Wi-Fi run instead.
    shed_order=["LTE + GNSS modem (est., LTE active)", "HackRF (RX)", "Wi-Fi adapter", "Proxmark3 RDV4", "KrakenSDR (5 tuners, onboard hub)",
                "Linux computer (CM5, clock capped)", "Airspy HF+ Discovery"],
    hottest="KrakenSDR (5 tuners, onboard hub)",      # goes first when the plate is too hot
    # useless without its host, so it goes with it
    companions={"HackRF front end (amplifier, filters)": "HackRF (RX)", "True-heading unit (on the array)": "KrakenSDR (5 tuners, onboard hub)"},
    # what the radio silence switch cuts: everything that can transmit. The HackRF stays on, its transmitter disabled in hardware
    silenced=["LTE + GNSS modem (est., LTE active)", "Wi-Fi adapter", "Flipper Zero", "LoRa node (RX)", "BLE sniffer", "Proxmark3 RDV4"],
)

# ------------------------------------------------------------------ left-side bridge (replaces both jumper cables)
BRIDGE = dict(
    x0=-5.6, x1=-0.3,                  # 5.3 mm thick, 0.3 mm off the sled wall and the Mac's side
    y0=29.0, y1=201.5,                 # from the sled's two Mac ports to the Mac's two left ones; the MagSafe port stays free
    z_low=(2.5, 12.2),                 # runs under the Mac's side intake vents, clear of their air path
    step_y=(152.0, 160.0),             # steps up after the vents end (150.5 mm)
    z_high=(18.6, 27.7),               # above the rear jaw up to the top of the Mac's base
    windows=["Headphone"],
    screw_y=(70.0, 108.0), screw_z=5.0, cbore_x=-3.4,   # two M2x8 socket screws into the left wall
    # sled port -> Mac port: the data port takes the nearer one
    links=[("Data to the Mac, 15 W from it", "Thunderbolt 4 L2"), ("140 W to the Mac, 15 W from it", "Thunderbolt 4 L1")],
    # to both ports the bridge is a cable, so the charging link needs a marker chip: without one a PD source stops at 20 V and 3 A.
    # The data link carries 5 V, 3 A and USB 2.0, which needs none. (volts, amps, Gbit/s) the marker declares.
    emarkers={"140 W to the Mac, 15 W from it": (50, 5, 0.48)},
    # all four USB-C plugs float on flex tails: the plug's flange sits loose in a cavity in the shell
    float=1.0, flange=(11.6, 5.6, 1.6), cavity_x=(-4.7, -1.3),
)

# ------------------------------------------------------------------ USB wiring: flat flex under the top plate
# Every board gets USB 2.0 and 5 V over a two-layer flex (0.15 mm thick): signals and
# 5 V below, a solid ground plane on the face towards the top plate, so the plate does
# not upset the 90 ohm data pair. One contact of a 0.5 mm-pitch FPC connector carries
# 0.5 A at most, so each run has as many 5 V contacts as its load needs (check 13),
# the same number of ground contacts, a guard, and three contacts (D-, D+, ground) for each data pair.
# The dock's fuse for each cable opens before its contacts are overloaded (review() in hardware/dock/build_schematic.py).
# Runs along x sit on the upper layer and runs along y on the lower one, so crossings
# never stack. At each end the flex drops into a 1 mm-high back-flip FPC connector.
FFC = dict(t=0.15, pitch=0.5, conn=(2.5, 4.0, 1.0), drop=4.0,       # conn: extra width, depth, height
           contact_a=0.5, derate=0.7, contact_ohm=0.03, copper=0.035,
           data_w=0.10, power_w=0.45,           # the pair is 90 ohm at 0.1 mm; 5 V and ground are poured solid across their contacts
           supply_v=5.12, min_v=4.75)             # the converter senses the voltage behind the load switches
_HUB = ["LTE + GNSS modem (est., LTE active)", "Airspy HF+ Discovery", "Wi-Fi adapter", "Proxmark3 RDV4", "Flipper Zero",
        "LoRa node (RX)", "BLE sniffer", "HackRF front end (amplifier, filters)", "True-heading unit (on the array)", "Fans (PWM)"]
# Two pairs or more: the KrakenSDR and the Wi-Fi adapter can be switched from the Mac to the Linux computer (USB 2.0 switches on the dock
# and the hub), which itself is a USB network device of the Mac. Control wires: radio silence, the heading unit's serial line, the
# front end's I2C.
FFC_ROUTES = [   # name, plan polyline (upstream ... downstream connector), 5 V contacts, loads it carries, fed by
    ("Dock -> KrakenSDR", [(21, 25.5), (21, 128), (41, 128)], 8, ["KrakenSDR (5 tuners, onboard hub)"], None),
    ("Dock -> HackRF", [(48, 25.5), (48, 157), (284, 157)], 4, ["HackRF (RX)"], None),
    ("Dock -> Linux", [(35, 25.5), (35, 67)], 4, ["Linux computer (CM5, clock capped)"], None),
    ("Dock -> USB hub", [(65, 25.5), (65, 105.1), (191.3, 105.1), (191.3, 117.9)], 11, _HUB, None),
    ("Hub -> Airspy HF+", [(202.5, 128), (202.5, 98.7), (228.3, 98.7)], 2, ["Airspy HF+ Discovery"], "Dock -> USB hub"),
    ("Hub -> LTE modem", [(212, 128), (212, 75), (90, 75)], 6, ["LTE + GNSS modem (est., LTE active)"], "Dock -> USB hub"),
    ("Hub -> Proxmark3", [(221.5, 128), (221.5, 48)], 2, ["Proxmark3 RDV4"], "Dock -> USB hub"),
    ("Hub -> LoRa", [(233, 128), (233, 165), (311, 165)], 2, ["LoRa node (RX)"], "Dock -> USB hub"),
    ("Hub -> Wi-Fi", [(250.2, 128), (250.2, 98)], 2, ["Wi-Fi adapter"], "Dock -> USB hub"),
    ("Hub -> Flipper Zero", [(267, 128), (267, 36), (290, 36)], 2, ["Flipper Zero"], "Dock -> USB hub"),
    ("Hub -> BLE dongle", [(280.4, 128), (300, 128)], 2, ["BLE sniffer"], "Dock -> USB hub"),
    ("Hub -> front end", [(258.5, 126), (258.5, 60.2), (293.5, 60.2)], 2, ["HackRF front end (amplifier, filters)"], "Dock -> USB hub"),
    ("Hub -> heading jack", [(284.5, 117.2), (335, 117.2), (335, 102)], 1, ["True-heading unit (on the array)"], "Dock -> USB hub"),
]
# The most a cable has to carry for longer than a millisecond, A, where that is more than the watts of POWER_W at 5 V: the hub's cable with every
# board and blower behind it at its peak at once and the modem in LTE (hardware/boards/check_layouts.py adds them up), the Linux computer flat out.
FFC_PEAK_A = {"Dock -> USB hub": 4.45, "Dock -> Linux": 1.6}
FFC_EXTRA = {                # name: (USB pairs, control wires); one pair and none if not listed. What each wire carries: wiring.py
    "Dock -> Linux": (3, 3), "Dock -> USB hub": (2, 6), "Dock -> HackRF": (1, 1), "Hub -> front end": (1, 1),
}
# Contact counts of Hirose's FH34SRJ series that shops had in stock in December 2026 (0.5 mm pitch, 1.0 mm high, 3.8 mm deep, contacts on both sides).
# The flex is 0.3 mm thick at its ends, with a stiffener.
FPC_SIZES = (6, 8, 10, 14, 16, 20, 22, 30, 34)
FFC_PACKED = ("Dock -> USB hub",)       # no ground contact to spare: the last one of the supply's return is also the guard beside the first data pair


def ffc_signals(n5v, name=None):
    """Contacts a cable needs."""
    pairs, wires = FFC_EXTRA.get(name, (1, 0))
    return 2 * n5v + (name not in FFC_PACKED) + 3 * pairs + wires


def ffc_ways(n5v, name=None):
    """Contacts of the connector: the next size that is sold. The ones left over are ground."""
    return next(k for k in FPC_SIZES if k >= ffc_signals(n5v, name))


def ffc_width(n5v, name=None):
    return FFC["pitch"] * (ffc_ways(n5v, name) + 1)


# Bought boards have no FPC connector: a 0.4 mm board with one is glued to their back, and short wires go to their USB pads.
FPC_TAB_T = 0.4
FPC_TABS = ("Dock -> KrakenSDR", "Dock -> HackRF", "Hub -> Airspy HF+", "Hub -> Wi-Fi", "Hub -> Proxmark3", "Hub -> BLE dongle")
# Where the high-speed (480 Mbit/s) boards have their USB sockets, plan mm. The wires from the tab are not controlled-impedance, so they
# must stay short. The other bought boards run at 12 Mbit/s, where 45 mm does no harm.
USB_PADS = {
    "Dock -> HackRF": [(HACKRF_AT[0] + 117.35, HACKRF_AT[1] + 24.0)],     # J1 in Great Scott Gadgets' KiCad file
    "Dock -> KrakenSDR": [(KRAKEN_CX - 62.9, KRAKEN_RECT[1]), (KRAKEN_CX - 32.0, KRAKEN_RECT[1])],      # power and data, KrakenRF's enclosure drawing
    "Hub -> Airspy HF+": [(239.0, 85.0)],                    # short edge opposite the SMA (from photos, estimate)
}
USB_TAP_MAX = 20.0           # mm, tab to USB pads

# ------------------------------------------------------------------ loose leads (stranded wire, soldered or in a bought plug)
# Blowers: 5 V, ground, PWM and speed signal, 0.7 mm wires in a Molex Pico-EZmate plug on the hub. The rear and the right one run
# in the gutter behind the hub, one above the other on the base plate, and up between the HackRF and the right blower.
# Coils: two wires for the LF and two for the HF coil, from the coil board up past the ferrite's edge to the board above.
# wire k of n runs through (x, y, z) + k * (dx, dy, dz) for every point, or + the k-th offset where a list of offsets is given.
PAIRS = [(0, 0, 0), (0.75, 0, 0), (0, 0, 0.75), (0.75, 0, 0.75)]       # four wires, two on two
LEAD_CONN = (7.0, 5.0, 1.55)                                   # Pico-EZmate, 4 contacts, mated: room to leave (check on a sample)
LEADS = [
    dict(name="Front blower", od=0.7, n=4, conn=(178.7, 126.7, "Y"), signals=("5V_FAN", "GND", "PWM1", "TACH1"),      # up beside the blower, then two by two over the hub's edge and the coax lane
         pts=[((174.3, 100.0, 3.4), (0, 0, 0.75)), ((177.4, 100.0, 3.4), (0, 0, 0.75)), ((177.4, 107.5, 3.4), (0, 0, 0.75)),
              ((180.0, 112.6, 9.97), PAIRS), ((180.0, 121.7, 9.97), PAIRS), ((178.1, 123.3, 9.2), [(0, 0, 0), (1.2, 0, 0), (-1.2, 0, 0), (2.4, 0, 0)])]),
    dict(name="Right blower", od=0.7, n=4, conn=(274.45, 130.3, "X"), signals=("5V_FAN", "GND", "PWM3", "TACH3"),
         pts=[((272.5, 130.5, 9.2), (1.2, 0, 0)), ((272.5, 134.7, 9.2), (1.2, 0, 0)), ((272.5, 136.1, 3.0), (1.2, 0, 0.75)), ((297.8, 136.1, 3.0), (0, 0, 0.75)),
              ((297.8, 182.95, 3.0), (0, 0, 0.75))]),
    dict(name="Rear blower", od=0.7, n=4, conn=(241.5, 130.3, "X"), signals=("5V_FAN", "GND", "PWM2", "TACH2"),
         pts=[((239.7, 130.5, 9.2), (1.2, 0, 0)), ((239.7, 134.7, 9.2), (1.2, 0, 0)), ((239.7, 137.1, 3.0), (1.2, 0, 0.75)), ((296.2, 137.1, 3.0), (0, 0, 0.75)),
              ((296.2, 214.45, 3.0), (0, 0, 0.75))]),
    dict(name="Proxmark3 coil", od=0.61, n=4, conn=None, signals=("LF_A", "LF_B", "HF_A", "HF_B"),
         pts=[((253.05, 28.0, -2.0), (0, 1.5, 0)), ((257.8, 28.0, -2.0), (0, 1.5, 0)), ((257.8, 28.0, 6.75), (0, 1.5, 0))]),
    dict(name="Flipper Zero coil", od=0.61, n=4, conn=None, signals=("LF_A", "LF_B", "HF_A", "HF_B"),
         pts=[((322.55, 33.0, -2.0), (0, 1.5, 0)), ((327.4, 33.0, -2.0), (0, 1.5, 0)), ((327.4, 33.0, 6.75), (0, 1.5, 0))]),
]


def lead_runs(q):
    """Centre line of every wire of a lead."""
    step = lambda o, k: o[k] if isinstance(o, list) else tuple(k * v for v in o)
    return [[tuple(a + b for a, b in zip(p, step(o, k))) for p, o in q["pts"]] for k in range(q["n"])]


# ------------------------------------------------------------------ antennas behind each SMA jack (all in the cover, over the rail)
ANTENNAS = {
    **{f"Kraken CH{i}": "Great Scott Gadgets ANT700 in the cover; the five stand in a circle of 140 mm" for i in range(5)},
    "Flipper Zero Sub-GHz": "Great Scott Gadgets ANT700 in the cover",
    "LTE": "Taoglas FXUB63 flex antenna in the cover",
    "HackRF": "Great Scott Gadgets ANT500 in the cover",
    "Airspy HF+": "Airspy YouLoop, rolled up in the cover, 10 kHz to 30 MHz",
}
# RFID / NFC: each coil is its own thin antenna board in a polycarbonate tub that hangs through a window
# of the base plate, so the coil lies BELOW the metal, with a 1 mm ferrite sheet between them. The window's rim
# is a closed ring that would otherwise cancel half of the field. 1.1 mm stays free above the table.
RFID = [   # name, window rect in the base plate, coil board rect
    ("Proxmark3", (186.0, 8.0, 260.0, 55.2), (193.0, 14.5, 253.0, 48.5)),
    ("Flipper Zero", (275.0, 20.0, 330.0, 52.0), (282.5, 28.0, 322.5, 44.0)),
]
RFID_Z = dict(window=(-2.9, 1.0), floor=0.6, wall=0.8, coil=(-2.3, -1.7), ferrite=(-1.7, -0.7))     # z of each layer
RFID_FERRITE_OVER = 3.0      # mm, ferrite beyond the coil board on every side
RFID_RIM_CLEAR = 4.0         # mm, coil board to the metal edge of its window

# ------------------------------------------------------------------ joints that are not screws
# Parts held by solder, glue, tape or a press fit. check_model.py (check 12) accepts these
# if they touch what they are fixed to; everything in SCREWED must have that many screws.
JOINTS = {
    "Fin stack": "thermal epoxy on the base plate, over the heat pipes", "Plenum duct": "bonded", "Front duct": "bonded", "Exhaust deflector": "bonded to the rear wall",
    "housing": "blowers on foam tape", "BLE sniffer": "VHB pad", "Wi-Fi adapter": "VHB pads", "HackRF front end": "VHB pad", "Linux module": "two board-to-board connectors and the carrier's four screws",
    "Radio silence": "soldered under the tongue of the dock board", "Heading jack": "bonded into the wall, soldered to its board",
    "RF window": "bonded into the base plate", "GNSS patch": "taped into the foam", "YouLoop": "lies in its bay, held by its own spring and the door", "Cover loop door": "clips into the bay's lip",
    "Cover core": "two layers slit from one 10 mm sheet at the antenna board's upper face; the lower one bonded into the tray, the upper one onto it", "Cover inner skin": "bonded to the core and the rim", "Cover rail": "held by its nine plugs, bonded to the hinge base", "Cover rail board": "glued to the rail's back wall",
    "Hinge pin": "pressed in",
}
SCREWED = {"Cover hinge base": 2, "Cover bracket": 2, "Bridge (": 2, "Latch block": 2, "Jaw FL (": 1, "Jaw FR (": 1, "Jaw RL (": 2,
           "Jaw RR (": 2, "HackRF Pro PCB": 4, "Airspy HF+": 4, "LTE + GNSS modem": 4, "USB 2.0 hub": 4, "KrakenSDR (": 4,
           "Proxmark3 RDV4 (bare)": 4, "Flipper Zero (its": 4, "LoRa node": 4, "Dock board": 4, "Linux computer carrier": 4,
           "Top plate (": 15}
REQUIRED = [*[f"Lead ({q['name']}) {k + 1}" for q in LEADS for k in range(q["n"])], *[f"Lead connector ({q['name']})" for q in LEADS if q["conn"]],
            "Base plate", "Side walls", "Top plate (", *[f["name"] for f in FINS], "Plenum duct", "Front duct",
            *[f"{f['name']} {q}" for f in FANS for q in ("housing", "impeller")],
            *[name for name, _ in HEAT_PIPES], "KrakenSDR", "HackRF Pro PCB", "Airspy HF+", "LTE + GNSS modem",
            "Linux computer carrier", "Linux module (", *[f"Linux board connector {k + 1}" for k in range(2)], "HackRF front end",
            "Radio silence switch", "Heading jack (", "Heading jack board", *[f"Bridge plug ({q})" for link_ in BRIDGE["links"] for q in link_], "GNSS patch (",
            "Locating pin (Jaw FL)", "Locating pin (Jaw FR)",
            "Bridge (", "Cover tray", "Cover core, lower", "Cover core, upper", "Cover inner skin", "Cover hinge base", "Cover bracket", "Hinge pin (right", "Hinge pin (left", "Cover rail (", "Cover rail board", "Cover board", "Cover loop door", "Cover loop bay", "YouLoop cable", "YouLoop balun", "YouLoop inverter", "Cover jack (Airspy HF+)",
            *[f"Cover jack ({q[0]})" for q in COVER_WHIPS],
            *[f"Cover whip ({q[0]})" for q in COVER_WHIPS], *[f"Cover plug ({q})" for q in LANES], *[f"Antenna element ({q[0]})" for q in COVER_ELEMENTS],
            *[f"{q} ({r[0]})" for r in RFID for q in ("RF window", "RFID coil board", "Ferrite")]]
