"""Single source of truth for the sled geometry. All values in millimetres.

Sled origin = front-left-bottom corner of the base plate; x = right,
y = towards the rear (hinge), z = up. build_sled.py and check_model.py both
read from here, so a dimension only ever lives in one place.
"""

# ------------------------------------------------------------------ envelope
W, D = 355.7, 248.1          # MacBook Pro 16" footprint (Apple's published size)
CORNER_R = 15.0              # plan-view corner radius of the plates (matches the Mac, see MAC)
WALL_T = 3.0                 # perimeter wall thickness

BASE_T = 2.5                 # 6061 base plate; heat pipes sit flush in grooves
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
TOP_CLEAR = 2.7              # PCB back -> underside of top plate: coax crossings + the USB flat-flex layer
TOP_Z0 = PCB_TOP + TOP_CLEAR # 11.1
TOP_Z1 = TOP_Z0 + 1.0        # 1 mm top plate
assert Z_HIGH + COAX_R < TOP_Z0, "coax crossings must clear the top plate"
assert PCB_TOP + MHF4_TAB_T + MHF4_MATED_H < TOP_Z0

MAC_GAP = 2.6                # Mac bottom above the top plate: set by the four stud bodies, not by the feet
RAIL_T = 0.5                 # soft silicone pads under the Mac's feet: 0.2 mm short of touching, so a foot up to
MAC_FOOT_T = 1.9             # 0.2 mm taller than measured (1.9 mm, Apple side photo) never lifts the Mac off its studs
MAC_Z = TOP_Z1 + MAC_GAP
assert RAIL_T + MAC_FOOT_T < MAC_GAP, "the studs, not the feet, must set the gap"

FOOT_H = 4.0                 # sled feet: 4 mm intake gap under the blower grille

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
PAD_T = 0.5                  # thermal pad between chip and pedestal
PAD_GAP = 0.05               # compression allowance

BLOWER = dict(x0=296.0, y0=182.0, size=50.0, h=6.5, r=5.0)   # 50 x 50 x 6.5 mm laptop blower
BLOWER_C = (BLOWER["x0"] + BLOWER["size"] / 2, BLOWER["y0"] + BLOWER["size"] / 2)
PLENUM = dict(x0=16.0, x1=BLOWER["x0"], y0=217.6, y1=233.0)    # blower -> fins duct
FINS = dict(x0=16.0, x1=316.0, y0=233.0, y1=D - WALL_T - 0.1, pitch=1.35, t=0.3)
SIDE_INTAKE = dict(y0=192.0, y1=232.0)                         # louvre in the right wall
EXHAUST = dict(x0=16.0, x1=316.0)
BLOWER_REAR_OUTLET = (298.0, 316.0)     # x range: the blower also blows straight back into the fins behind it                               # opening in the rear wall

# Heat pipes run in grooves in the base plate (top flush with BASE_T), from
# the hot spots to the fin stack. Corner points in plan view; every corner is
# rounded to HP_BEND_R.
HEAT_PIPES = [
    ("Heat pipe 1 (KrakenSDR bar)", [(150, 200), (28, 200), (28, 235.7), (170, 235.7)]),
    ("Heat pipe 2 (HackRF)", [(205, 169), (242, 169), (242, 242.9), (314, 242.9)]),
    ("Heat pipe 3 (LTE modem)", [(100, 84), (16, 84), (16, 242.9), (60, 242.9)]),
]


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
    fan_q_max=1.6e-3, fan_p_max=200.0,     # typical 50 mm laptop blower: free flow (m3/s), shut-off pressure (Pa)
    loss_k=5.0,                            # grille + entry + turn + fins, plus 2 for the five blade cables that
                                           # cross the fan's top inlet; in velocity heads of the plenum
    fin_effectiveness=0.8,
    plate_ua=0.6,                          # W/K from the outside of the base and walls (natural convection + radiation)
    max_rise=25.0,                         # K, plate above ambient
)

# ------------------------------------------------------------------ boards
# KrakenSDR: from KrakenRF's official enclosure drawing
# (github.com/krakenrf/krakensdr_docs, drawings/KrakenSDR.Enclosure.Drawing.NEW.png):
# 167.2 x 104.5 mm body; SMA centres at -57.5, -29.6, -1.7, +26.3, +54.2 mm from the
# centre line (CH4 ... CH0, a uniform 27.9 mm pitch). The drawing's 162.6 x 88.8 mm
# screw pattern belongs to the case: a board drilled on it would be wider than the
# case. The bare board is not published, so it is taken as 162 mm wide (the body
# less 2.6 mm of wall per side) and held by slotted edge clamps, not by its holes.
# Measure the real board before machining.
KRAKEN_PITCH = 27.9
KRAKEN_CASE_W = 167.2
KRAKEN_RECT = (8.0, 122.0, 170.0, 216.8)
KRAKEN_CX = (KRAKEN_RECT[0] + KRAKEN_RECT[2]) / 2
KRAKEN_CY = (KRAKEN_RECT[1] + KRAKEN_RECT[3]) / 2
KX = [KRAKEN_CX + 54.2 - i * KRAKEN_PITCH for i in range(5)]     # CH0 (right) ... CH4 (left)
KRAKEN_CLAMPS = [(5.4, 135.0), (5.4, 165.0), (5.4, 200.0), (172.4, 135.0), (172.4, 163.0), (172.4, 197.0)]  # screw centres
CLAMP = dict(t=0.8, w=6.0, bite=1.6, slot=1.5)      # plate thickness, width, overlap on the board, +- slot travel
KRAKEN_UFL_Y = 213.0

# chips/cans: (cx, cy, w, d, h) hanging below the PCB; ufl: connector names -> (x, y)
BOARDS = [
    dict(name="KrakenSDR (bare board, edge-clamped)", rect=KRAKEN_RECT, mat="pcb_black", holes=[], retermination=True,
         chips=[(87, 150, 9, 9, 1.0), (40, 140, 6, 6, 1.0), (140, 140, 5, 5, 1.0)],
         cans=[(x, 203, 21, 19, 3.4) for x in KX],
         ufl={f"Kraken CH{i}": (x, KRAKEN_UFL_Y) for i, x in enumerate(KX)}),
    dict(name="USB 2.0 hub (low-rate devices)", rect=(175, 114, 288, 134), holes=[(177.6, 117), (272, 117), (186, 131), (258, 131)],
         chips=[(205, 124, 7, 7, 0.9), (255, 124, 5, 5, 0.9)]),
    # LTE + GNSS modem: Quectel EG25-G, a 29 x 32 x 2.4 mm solder-down LTE Cat 4 module (USB 2.0) on a
    # small carrier of our own. It replaces the Flipper One, which is 40 mm thick and cannot go inside.
    dict(name="LTE + GNSS modem (EG25-G carrier)", rect=(60, 62, 110, 106), mat="pcb_purple",
         chips=[(80, 85, 29, 32, 2.4)], ufl={"LTE": (100, 68), "GNSS": (100, 98)}),
    # Airspy HF+ Discovery: board measured from RigPix's inside photos, scaled by the
    # ATSAM3U1C's 14 x 14 mm LQFP-100 body: about 58 x 42 mm, four ~3.2 mm corner holes
    # ~4.5 mm in, SMA on a short edge (fits the published 60 x 45 x 10 mm case).
    dict(name="Airspy HF+ Discovery (bare)", rect=(181, 64, 239, 106), hole_washer=True, retermination=True,
         holes=[(185.5, 68.5), (234.5, 68.5), (185.5, 101.5), (234.5, 101.5)],
         chips=[(222, 80, 14, 14, 1.4)], cans=[(202, 87, 26, 24, 2.0)], ufl={"Airspy HF+": (189, 85)}),
    dict(name="Wi-Fi adapter (bare)", rect=(240, 80, 310, 105),
         chips=[(270, 92, 8, 8, 0.9)], ufl={"Wi-Fi A": (285, 98), "Wi-Fi B": (300, 103)}),
    # Proxmark3 RDV4: 87 x 54 mm board (Lab401 spec)
    dict(name="Proxmark3 RDV4 (bare)", rect=(180, 6, 266, 60), mat="pcb_black", holes=[(183, 9), (263, 9), (185.75, 57.6), (263, 57)],
         chips=[(210, 50, 14, 8, 1.4), (245, 50, 8, 8, 1.0)]),
    dict(name="Flipper Zero (bare-board bay)", rect=(269, 18, BOARD_MAX_X, 54), holes=[(272, 24.5), (333, 24.5), (272, 48), (333, 48)], retermination=True,
         chips=[(296, 36, 10, 10, 1.0), (326, 36, 6, 6, 1.0)], ufl={"Flipper Zero Sub-GHz": (277, 37)}),
    # BLE sniffer: Nordic nRF52840 Dongle (PCA10059), 46 x 15.24 mm; no mounting holes, held by a
    # VHB pad on its pocket wall. Its PCB antenna needs re-working to a pigtail inside the shielded sled.
    dict(name="BLE sniffer nRF52840 Dongle (PCA10059)", rect=(290, 121, BOARD_MAX_X, 136.24), holes=[],
         retermination=True,
         chips=[(316, 128.6, 7, 7, 0.9)], ufl={"BLE": (292, 128.6)}),
    # LoRa: RAKwireless RAK4631 core (nRF52840 + SX1262, 20 x 30 mm) on a RAK19003 mini base (35 x 30 mm)
    dict(name="LoRa node RAK4631 on RAK19003", rect=(301, 140, BOARD_MAX_X, 170),
         retermination=True,
         chips=[(318, 155, 20, 14, 2.0)], ufl={"LoRa": (309, 157)}),
    # Dock board: Thunderbolt device controller with PCIe out to two extra xHCI
    # controllers, so the HackRF and the KrakenSDR each get their own USB 2.0
    # root (480 Mbit/s each), plus the single-cable power path (see POWER):
    # EPR sink on the input, 48->28 V EPR source on the Mac port, 48->5 V
    # buck for the sled, ideal-diode OR with the Mac's Thunderbolt port and one
    # load switch per board for load shedding.
    dict(name="Dock board (TB controller, 2x xHCI, power path)", rect=(4, 16.5, 150, 56.5),
         holes=[(11, 19.5), (147, 19.5), (11, 54.5), (140, 49.5)],
         chips=[(62, 28.5, 12, 12, 1.2), (98, 28.5, 7, 7, 0.9), (122, 28.5, 7, 7, 0.9), (138, 28.5, 6, 6, 1.0),
                (15, 23.5, 4, 4, 0.9),             # USB PD 3.1 EPR sink controller (input)
                (15, 37.5, 4, 4, 0.9),             # USB PD 3.1 EPR source controller (Mac port, 140 W)
                (22, 49.5, 4, 4, 0.9),             # 5 V back-feed switch (Mac -> sled, 15 W)
                (34, 25.5, 7, 7, 3.0),             # 48 -> 5 V buck inductor
                (34, 36.5, 5, 5, 0.9),             # 48 -> 5 V buck controller
                (80, 47.5, 10, 10, 4.0),           # 48 -> 28 V buck inductor (140 W)
                (95, 47.5, 5, 6, 1.0),             # 48 -> 28 V buck MOSFETs
                (108, 47.5, 3, 3, 0.9),            # ideal-diode OR controller (5 V rail)
                (116, 47.5, 2, 2, 0.6), (121, 47.5, 2, 2, 0.6), (126, 47.5, 2, 2, 0.6),   # load switches
                (131, 47.5, 2, 2, 0.6), (116, 52.5, 2, 2, 0.6), (121, 52.5, 2, 2, 0.6),
                (126, 52.5, 2, 2, 0.6), (131, 52.5, 2, 2, 0.6)]),
]

HACKRF = dict(center=(235, 177.5), ufl={"HackRF": (182.5, 201)})     # at the board's own antenna SMA (left edge, y = 201 in the KiCad file)
HACKRF_KEEP_X = (0.0595, 0.1805)   # metres in the imported glTF: drops edge SMAs + micro-USB

# USB-C receptacles on the left wall (mid-mount, centred in the dock PCB)
USBC_PORTS = [("USB-C PD 3.1 in (the one cable, up to 240 W)", 23.5),
              ("Thunderbolt + 140 W to the Mac", 50.0)]
USBC = dict(x0=0.3, w=8.94, h=3.26)     # opening 0.3 mm behind the wall face

# Pedestals: (name, x0, y0, x1, y1). Heights come from the measured chip depth.
KRAKEN_BAR = ("KrakenSDR isothermal bar", min(KX) - 11.5, 192, max(KX) + 11.5, 214)
PEDESTALS = [
    KRAKEN_BAR,                                   # one bar under all 5 tuner cans
    ("LTE modem", 65, 68.5, 95, 101.5),
    ("HackRF CPLD/MCU", 196, 160, 214, 178),
    ("HackRF RF front end", 232, 168, 252, 188),
    ("Dock TB controller", 55, 21.5, 69, 35.5),       # spreads into the base plate
    ("Dock 28 V buck MOSFETs", 92, 44.5, 98, 50.5),   # about 4 W at 140 W out
]
PEDESTALS_PLATE_ONLY = {"Dock TB controller", "Dock 28 V buck MOSFETs"}     # allowed without a heat pipe

# ------------------------------------------------------------------ RF routing
# Each pigtail runs along y first (upper layer, Z_HIGH), turns once, then runs
# along x (lower layer, Z_LOW) to its bulkhead. Distinct x for every y-run and
# distinct y for every x-run means crossings are always one layer over the other.
# KrakenSDR lanes step by the channel pitch, so all 5 coherent channels have
# exactly the same Manhattan length (phase matched by construction).
KRAKEN_LANE0 = 65.5         # CH0 (rightmost on the board) takes the lowest lane
LANES = {f"Kraken CH{i}": KRAKEN_LANE0 + i * KRAKEN_PITCH for i in range(5)}
LANES.update({               # the other bulkheads sit in front of the Kraken group,
    "Flipper Zero Sub-GHz": 20.5,     # so the five Kraken jacks take one gang plug (see ANTENNAS)
    "LTE": 31.5,
    "Airspy HF+": 42.5,
    "HackRF": 53.5,
})

# ------------------------------------------------------------------ antenna blade
# Wi-Fi x2, BLE, LoRa and GNSS share one fold-flat blade at the rear-right
# corner. LTE and Sub-GHz are NOT on it: at 698 and 315 MHz an element that fits
# the blade is too small to work (see chu_bandwidth), and an LTE transmitter next
# to the GNSS element would jam it. They get SMA jacks instead.
# The blade swings about an x-axis hinge: upright (0 deg) beside the open lid,
# or folded forward (90 deg) flat along the right side, outboard of the SMA row.
# Its micro-coax leaves through a notch in the rear wall, runs through a channel
# in the hinge base and the hollow hinge pin, and turns up into the blade inside
# a round hub, where there is room for the cable's bend radius.
BLADE = dict(
    x0=W + 7.5,              # radome inner face: clears the SMA barrels (W + 6.6) when folded
    t=6.5,                   # radome thickness
    width=16.0,
    length=236.0,            # hinge axis to tip
    wall=1.2,                # radome shell
    board_t=0.8,             # FR4 element board against the outer face; the coax runs behind it
    hinge_y=D + 6.5,
    hinge_z=5.0,
    base=(318.5, D, -2.0, W + 2.0, D + 13.0, 11.9),          # hinge base block (x0, y0, z0, x1, y1, z1)
    drum_r=6.8,              # friction-hinge drum on the base, coaxial with the hinge
    pin=(3.4, 2.4),          # hollow stainless hinge pin: outer and inner radius
    hub=dict(r=8.0, x1=W + 15.8),                            # local bulge of the radome over the hinge
    notch=(320.8, 328.6, 9.3, 11.0),                         # rear-wall cable notch: x0, x1, z0, z1
    screws=((323.5, 4.6), (335.5, 4.6)), screw_y=D + 5.5, screw_len=12,   # 2 x ISO 4762 M2.5 into bosses in the rear wall
)
# Feeds: name -> (lane y, column x). Each pigtail runs along y (upper layer) to
# its lane, along x (lower layer) to its column, then along y (upper layer, over
# the blower) out through the rear-wall notch. Lower lanes take columns further
# right, so no bend sits under another cable's run.
BLADE_FEEDS = {
    "Wi-Fi B": (57.5, 327.25),
    "BLE": (70.5, 326.0),
    "Wi-Fi A": (75.0, 324.75),
    "GNSS": (79.5, 323.5),
    "LoRa": (127.5, 322.25),
}
# Elements on the blade's element board, one above the other in a single column:
# (feed, s0, s1, lowest MHz, highest MHz, what). s = distance from the hinge axis.
BLADE_ELEMENTS = [
    ("Wi-Fi A", 24, 50, 2400, 2483.5, "2.4/5 GHz dual-band"),
    ("LoRa", 61, 131, 863, 928, "868/915 MHz meander dipole"),
    ("BLE", 142, 164, 2400, 2483.5, "2.4 GHz"),
    ("Wi-Fi B", 175, 197, 2400, 2483.5, "2.4/5 GHz dual-band"),
    ("GNSS", 208, 229.5, 1565, 1586, "GNSS L1, at the tip"),
]
BLADE_ELEMENT_W = 11.0       # element width across the blade
BLADE_MIN_GAP = 10.0         # mm between neighbouring elements
BLADE_METAL_CLEAR = 10.0     # mm from any element to the Mac's metal, blade upright (Taoglas flex-antenna guidance)
BLADE_BW_MARGIN = 1.5        # the size-limited bandwidth must be this much wider than the band
BLADE_MIN_SPACING = {("Wi-Fi A", "Wi-Fi B"): 300e3 / 2400 / 2}    # lambda/2 centre to centre, for MIMO


def chu_bandwidth(length_mm, f_mhz):
    """Best possible fractional 2:1-VSWR bandwidth of a lossless antenna that fits in a
    sphere of this length (Chu limit). Real strips do worse: this only rules out the impossible."""
    import math
    ka = 2 * math.pi * f_mhz * 1e6 / 299792458 * length_mm / 2000
    return 0.7071 / (1 / ka ** 3 + 1 / ka)


KRAKEN_LENGTH_TOL = 0.5      # mm, max spread across the 5 Kraken pigtails

# ------------------------------------------------------------------ power budget (estimates)
POWER_W = {
    "KrakenSDR (5 tuners, onboard hub)": 11.0,
    "LTE + GNSS modem (est., LTE active)": 4.0,
    "Dock board (TB controller, 2x xHCI, hub)": 4.0,
    "HackRF (RX)": 2.5,
    "Wi-Fi adapter": 2.0,
    "Airspy HF+ Discovery": 1.0,
    "Blower (PWM)": 1.0,
    "Proxmark3 RDV4": 0.8,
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
MAC_PORT_CZ = 8.4                 # measured: port centres above the Mac's bottom face
MAC_PLUG_LEN = 40.0               # plug + strain relief sticking out of the side
# Lid swing (estimate): when open, the display's lower edge drops behind the
# base's rear face. Keep this box clear: up to 8 mm behind the rear face, from
# 5 mm above the Mac's bottom face upward.
LID_KEEPOUT = dict(dy=8.0, z_above_bottom=5.0)

# ------------------------------------------------------------------ mount (Mac to sled)
# Slide-in cradle: the Mac slides in from the front between four TPU-lined side
# jaws, stops against two rear corner stops and is locked by two spring pawls
# that pop up in front of its front face. Lift is held by the jaws' clamp
# friction (the MacBook has no undercut that could be hooked without covering
# a port, a vent or the lid's path).
JAW_T = 2.5                  # 6061 jaw web, black anodised
LINER_T = 0.8                # TPU 85A liner, free thickness
LINER_SQUEEZE = 0.15         # interference per side: the jaws sit 0.15 mm closer than the free liner needs,
                             # so the liners are compressed and clamp the Mac (modelled as overlap)
MAC_WIDTH_TOL = 0.2          # estimate: total width tolerance of the Mac; worst case leaves 0.05 mm squeeze per side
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
               "Jaw FR": (14.0,), "Jaw RL": (206.0, 238.0), "Jaw RR": (233.0, 241.0)}
JAW_PINS = {"Jaw FL": 20.0, "Jaw FR": 22.0}   # y of a 1.5 mm locating pin in each one-screw jaw, so it cannot turn
JAW_SCREW_X = 4.0            # countersunk screws through the flange, top plate and into the wall boss
LATCH = dict(x0=15.5, x1=30.5, y0=-6.5, z0=0.5,            # block in front of the sled's front wall (left; mirrored)
             pawl_x=(19.5, 24.5), pawl_y=(-3.0, 0.0), pawl_up=2.5,  # pawl rises 2.5 mm above the Mac's bottom face
             pin_z=10.0, spring=dict(od=2.6, wire=0.3, turns=7),
             screws=((18.0, 5.0), (27.5, 5.0)))          # (x, z) of the two M2 screws into the front wall
SILICONE_RAILS = [(16.0, 42.0), (W - 42.0, W - 16.0)]       # x ranges; the Mac's feet sit on these

# ------------------------------------------------------------------ fasteners
WALL_BOSS_R = 2.0            # bosses milled inside the perimeter wall, tapped M2
TOP_SCREWS = [               # ISO 14583 M2x4 pan head through the top plate into wall bosses
    (4.0, 100.0), (4.0, 150.0),
    (60.0, 4.0), (120.0, 4.0), (172.0, 4.0), (222.0, 4.0), (293.0, 4.0),
    (W - 4.0, 59.5), (W - 4.0, 107.35), (W - 4.0, 135.25), (W - 4.0, 163.15),
]
BOSS_R = 2.2                 # board standoff bosses (milled), tapped M2 / M2.5
HOLE_INSET = 3.0             # default board hole inset from each corner
# HackRF One corner mounting holes (world mm): 3.2 mm, 4 mm in from each edge in the KiCad design.
# check_model.py compares them with the holes found in the original board.
HACKRF_HOLES = [(179.0, 144.0), (291.0, 144.0), (291.0, 211.0), (179.0, 211.0)]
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
COLUMN_FOOT = (4.9, 4.6)     # its wider foot around the counterbore: radius, top z
STUD_CBORE = (4.0, 3.1)      # counterbore from below: radius, depth
STUD_WASHER = (2.2, 6.0, 0.8)    # DIN 9021 M2: inner, outer, thickness
STUD_BOLT_LEN = 12           # ISO 14583 M2x12 pan head, from under the base
STUD_WRENCH = dict(w=8.0, t=1.6, reach=25.0)   # thin open wrench that holds a stud's flats while its bolt is tightened
SLED_FEET = [(26.0, 14.0), (W - 26.0, 14.0), (26.0, D - 14.0), (W - 26.0, D - 14.0)]
MIN_ENGAGEMENT_STEEL = 1.0   # x d, thread engaged in a stainless female thread

# ------------------------------------------------------------------ one-cable power
# One USB-C PD 3.1 charger plugs into the sled. The dock board takes up to
# 240 W (48 V, 5 A EPR), runs the sled from a 48 -> 5 V buck and feeds the Mac
# through a 48 -> 28 V EPR source on the same Thunderbolt port that carries the
# data: 16" models from November 2023 on take 140 W over USB-C (2021-22 models
# only over MagSafe). With no charger that port back-feeds the sled from the Mac
# (Apple's ports source 15 W), with load shedding. The dock re-advertises the Mac's power whenever the sled's load or
# the charger changes, so the charger is never overdrawn.
POWER = dict(
    eff_5v=0.92,             # 48 -> 5 V buck (estimate)
    eff_mac=0.97,            # 48 -> 28/20 V buck to the Mac (estimate)
    overhead_w=1.0,          # PD controllers, OR-ing, quiescent
    headroom=0.10,           # keep 10 % of the charger's rating unused
    mac_max_w=140.0,         # 16" MacBook Pro, late 2023 or newer
    mac_tb_source_w=15.0,    # what a Mac Thunderbolt port supplies (5 V 3 A)
    eff_backfeed=0.95,       # Mac's 5 V -> sled 5 V rail (OR-ing and switch losses)
    # fixed PD source voltages the dock can offer the Mac, current set in 50 mA steps;
    # 28 V (EPR) only from a >= 140 W charger
    mac_voltages=[28, 20, 15, 9, 5],
    chargers_w=[240, 140, 100, 65, 0],
    # shed in this order when the budget is short (first = first to go)
    shed_order=["KrakenSDR (5 tuners, onboard hub)", "LTE + GNSS modem (est., LTE active)", "HackRF (RX)",
                "Wi-Fi adapter", "Airspy HF+ Discovery", "Proxmark3 RDV4"],
)

# ------------------------------------------------------------------ left-side bridge (replaces both jumper cables)
BRIDGE = dict(
    x0=-5.6, x1=-0.3,                  # 5.3 mm thick, 0.3 mm off the sled wall and the Mac's side
    y0=41.6, y1=187.3,                 # from the sled's Thunderbolt port to the Mac's front-left one
    z_low=(2.5, 12.2),                 # runs under the Mac's side intake vents, clear of their air path
    step_y=(152.0, 160.0),             # steps up after the vents end (150.5 mm)
    z_high=(17.8, 27.3),               # above the rear jaw up to the top of the Mac's base
    windows=["Headphone"],
    screw_y=(70.0, 130.0), screw_z=5.0, cbore_x=-3.4,   # two M2x8 socket screws into the left wall
    # both USB-C plugs float on flex tails: the plug's flange sits loose in a cavity in the shell
    float=1.0, flange=(11.6, 5.6, 1.6), cavity_x=(-4.7, -1.3),
)

# ------------------------------------------------------------------ USB wiring: flat flex under the top plate
# Every board gets USB 2.0 and 5 V over a two-layer flex (0.15 mm thick): signals and
# 5 V below, a solid ground plane on the face towards the top plate, so the plate does
# not upset the 90 ohm data pair. One contact of a 0.5 mm-pitch FPC connector carries
# 0.5 A at most, so each run has as many 5 V contacts as its load needs (check 13),
# the same number of ground contacts, and 4 more for D+, D- and their guards.
# Runs along x sit on the upper layer and runs along y on the lower one, so crossings
# never stack. At each end the flex drops into a 1 mm-high back-flip FPC connector.
FFC = dict(t=0.15, pitch=0.5, conn=(2.5, 4.0, 1.0), drop=4.0,       # conn: extra width, depth, height
           contact_a=0.5, derate=0.7, contact_ohm=0.03, trace_w=0.3, copper=0.035,
           supply_v=5.1, min_v=4.75)
_HUB = ["LTE + GNSS modem (est., LTE active)", "Airspy HF+ Discovery", "Wi-Fi adapter", "Proxmark3 RDV4", "Flipper Zero",
        "LoRa node (RX)", "BLE sniffer"]
FFC_ROUTES = [   # name, plan polyline (upstream ... downstream connector), 5 V contacts, loads it carries, fed by
    ("Dock -> KrakenSDR", [(25, 25.5), (25, 128)], 8, ["KrakenSDR (5 tuners, onboard hub)"], None),
    ("Dock -> HackRF", [(45, 25.5), (45, 157), (188, 157)], 3, ["HackRF (RX)"], None),
    ("Dock -> USB hub", [(65, 25.5), (65, 109), (190, 109), (190, 116.5)], 8, _HUB, None),
    ("Hub -> Airspy HF+", [(199.5, 128), (199.5, 89)], 2, ["Airspy HF+ Discovery"], "Dock -> USB hub"),
    ("Hub -> LTE modem", [(212, 128), (212, 75), (90, 75)], 4, ["LTE + GNSS modem (est., LTE active)"], "Dock -> USB hub"),
    ("Hub -> Proxmark3", [(221, 128), (221, 48)], 2, ["Proxmark3 RDV4"], "Dock -> USB hub"),
    ("Hub -> LoRa", [(233, 128), (233, 165), (311, 165)], 2, ["LoRa node (RX)"], "Dock -> USB hub"),
    ("Hub -> Wi-Fi", [(250, 128), (250, 88)], 2, ["Wi-Fi adapter"], "Dock -> USB hub"),
    ("Hub -> Flipper Zero", [(267, 128), (267, 36), (290, 36)], 2, ["Flipper Zero"], "Dock -> USB hub"),
    ("Hub -> BLE dongle", [(280, 128), (300, 128)], 2, ["BLE sniffer"], "Dock -> USB hub"),
]


def ffc_ways(n5v):
    return 2 * n5v + 4


def ffc_width(n5v):
    return FFC["pitch"] * (ffc_ways(n5v) + 1)


# ------------------------------------------------------------------ antennas (what plugs into each SMA)
# type: whip = folding dipole on an SMA hinge, length in mm; cable = SMA plug and a coax
# run leaving the sled; gang = the five Kraken jacks share one gang plug and one sleeved harness
ANTENNAS = {
    **{f"Kraken CH{i}": ("gang", "KrakenTenna array on one 5-way phase-matched harness (gang plug)") for i in range(5)},
    "Flipper Zero Sub-GHz": ("whip", 60.0, "433 MHz helical stub (swap for a 315 or 868 MHz one)"),
    "LTE": ("cable", "LTE antenna, 698-2690 MHz, magnetic base on 1 m of coax, away from the receivers"),
    "HackRF": ("whip", 200.0, "Great Scott Gadgets ANT500 telescopic, 75 MHz-1 GHz (collapsed), or any SMA antenna"),
    "Airspy HF+": ("cable", "HF loop or long wire (e.g. YouLoop) on a coax run"),
}
# RFID / NFC: each coil is its own thin antenna board lying INSIDE the base window, right
# behind the polycarbonate, with a ferrite sheet between it and the metal above it.
RFID = [   # name, window rect in the base plate, coil board rect
    ("Proxmark3", (187.0, 10.0, 259.0, 56.0), (193.0, 16.0, 253.0, 50.0)),
    ("Flipper Zero", (276.0, 26.0, 326.0, 51.0), (281.0, 30.5, 321.0, 46.5)),
]
RFID_Z = dict(window=(0.2, 1.0), coil=(1.0, 1.6), ferrite=(1.6, 2.1))     # z of each layer
RFID_RIM_CLEAR = 4.0         # mm, coil board to the metal edge of its window

# ------------------------------------------------------------------ joints that are not screws
# Parts held by solder, glue, tape or a press fit. check_model.py (check 12) accepts these
# if they touch what they are fixed to; everything in SCREWED must have that many screws.
JOINTS = {
    "Fin stack": "soldered to the heat pipes", "Plenum duct": "bonded", "Exhaust deflector": "bonded to the rear wall",
    "Blower housing": "foam tape", "BLE sniffer": "VHB pad",
}
SCREWED = {"Antenna blade hinge base": 2, "Bridge (": 2, "Latch block": 2, "Jaw FL (": 1, "Jaw FR (": 1, "Jaw RL (": 2,
           "Jaw RR (": 2, "HackRF One PCB": 4, "Airspy HF+": 4, "LTE + GNSS modem": 4, "USB 2.0 hub": 4, "Wi-Fi adapter": 4,
           "Proxmark3 RDV4 (bare)": 4, "Flipper Zero (bare": 4, "LoRa node": 4, "Dock board": 4, "Kraken edge clamp": 1,
           "Top plate (": 15}
REQUIRED = ["Base plate", "Side walls", "Top plate (", "Fin stack", "Plenum duct", "Blower housing", "Blower impeller",
            "Heat pipe 1", "Heat pipe 2", "Heat pipe 3", "KrakenSDR", "HackRF One PCB", "Airspy HF+", "LTE + GNSS modem",
            "Locating pin (Jaw FL)", "Locating pin (Jaw FR)",
            "Bridge (", "Antenna blade radome", "Antenna blade element board", "Antenna blade hinge base", "Hinge pin",
            "Ferrite (Proxmark3)", "Ferrite (Flipper Zero)"]
