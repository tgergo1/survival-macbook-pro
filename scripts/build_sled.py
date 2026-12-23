"""Build the caseless OSINT sled in Blender (bpy 5.2 or later).

All geometry comes from sled_config.py (millimetres in code, converted to
metres for Blender). Sled origin = front-left-bottom corner of the base plate;
x = right, y = towards the rear (hinge), z = up. Standard parts (screws, SMA,
MHF4, USB-C, springs, pins) come from parts.py.

usage: blender -b --factory-startup --python scripts/build_sled.py
       (or: python scripts/build_sled.py with the bpy module installed)
"""
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import bpy  # noqa: E402  must be imported before bmesh/mathutils, which it provides
import bmesh  # noqa: E402
import mathutils  # noqa: E402

import detail  # noqa: E402
import looks  # noqa: E402
import parts  # noqa: E402
import textures  # noqa: E402
from geom import (MM, apply_tf, boolean, boolean_cut, cut_many, cyl, join, lathe, link, mat,  # noqa: E402
                  place, poly_curve, polyline_length, prism, rbox, rounded_rect, rounded_slab, set_stage,
                  smooth_by_angle, to_mesh)
from sled_config import (  # noqa: E402
    BASE_T, BOARDS, BOARD_MAX_X, BOSS_R, CABLE_DESCENT_X, CORNER_R,
    CORNER_R_CABLE, COAX_R, D, EXHAUST, FINS, FLANGE_T, FLANGE_W, FOOT_H, HACKRF, HACKRF_AT, HACKRF_HOLES,
    HEAT_PIPES, HOLE_INSET, HP_FIT, HP_T, HP_W, JAWS, JAW_PINS, JAW_SCREWS, JAW_SCREW_X, JAW_T, LANES,
    LATCH, LID_KEEPOUT, LINER_SQUEEZE, LINER_T, MAC, MAC_FOOT_T, MAC_PLUG_LEN, MAC_PORTS, MAC_PORT_CZ, MAC_Z,
    MHF4_RECEPT_H, PAD_GAP, PAD_T, PCB_T, PCB_TOP, PCB_Z0, PEDESTALS, PLENUM, RAIL_T,
    REAR_RETURN, SIDE_INTAKE, SILICONE_RAILS, SMA_FERRULE_X, SMA_HOLE_FLAT, SMA_HOLE_R, TOP_SCREWS,
    TOP_Z0, TOP_Z1, USBC, USBC_PORTS, W, WALL_BOSS_R, WALL_T, Z_HIGH, Z_LOW, Z_SMA,
    ANTENNAS, BLADE, BLADE_ELEMENTS, BLADE_ELEMENT_W, BLADE_FEEDS, BRIDGE, COLUMN_FOOT, COLUMN_HOLE_R, COLUMN_R,
    FFC, FFC_ROUTES, MAC_BOTTOM_SCREWS, MAC_STUDS, MAC_VENTS, MHF4_TAB_T,
    MIN_ENGAGEMENT_STEEL, RFID, RFID_FERRITE_OVER, RFID_Z, SLED_FEET, STOCK_SCREW, STUD, STUD_BOLT_LEN, STUD_CBORE, STUD_WASHER, STUD_WRENCH,
    EXHAUST_FRONT, EXHAUST_RIGHT, FANS, FRONT_DUCT, GNSS_LNA, HEADING_JACK, INNER_LINKS, LINUX, LINUX_Z0, LTE_CABLE_SLOT, SILENCE, FPC_TABS, FPC_TAB_T, LEAD_CONN, LEADS, STOP_T, ffc_width, lead_runs, rounded_path,
    MAC_DISPLAY, MAC_KEYBOARD, MAC_THUMB, MAC_TRACKPAD,
)

ROOT = Path(__file__).resolve().parents[1]
HACKRF_GLB = str(ROOT / "model/assets/hackrf-pro.glb")
FLIPPER_GLB = str(ROOT / "model/assets/flipper-zero.glb")
OUT_BLEND = str(ROOT / "model/osint_sled.blend")
T = parts.THREAD

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
scene.unit_settings.length_unit = "MILLIMETERS"


def coll(name, parent=None):
    c = bpy.data.collections.new(name)
    (parent or scene.collection).children.link(c)
    return c


C_SLED = coll("Sled chassis")
C_THERMAL = coll("Thermal")
C_BOARDS = coll("Boards")
C_BDETAIL = coll("Board detail", C_BOARDS)          # small parts and markings: looks only, see detail.py
C_CABLES = coll("RF pigtails")
C_TDETAIL = coll("Cooling detail", C_THERMAL)
C_TOP = coll("Top plate")
C_FAST = coll("Fasteners")
C_MOUNT = coll("Mount")
C_BRIDGE = coll("Bridge")
C_FFC = coll("USB wiring")
C_MAC = coll("MacBook Pro 16")
C_EXT = coll("External cables")
C_BLADE = coll("Antenna blade")
C_KEEP = coll("Keep-out envelopes")
C_REF = coll("Reference - real assets")
C_STAGE = coll("Stage")
set_stage(C_STAGE)
C_KEEP.hide_render = True

# ---------------------------------------------------------------- materials
M = {
    "alu": looks.anodised("Aluminium 6061 bead-blasted", (0.66, 0.665, 0.675), 0.38, grain=6000.0, strength=0.3),
    "alu_mill": looks.milled("Aluminium 6061 milled", (0.78, 0.785, 0.79)),
    "alu_dark": looks.anodised("Anodised aluminium black", (0.040, 0.040, 0.043), 0.46, grain=6000.0, strength=0.25),
    "copper": looks.anodised("Copper heat pipe", (0.89, 0.44, 0.27), 0.30, grain=1500.0, strength=0.12, smudge=0.09),
    "pcb": mat("PCB soldermask", (0.012, 0.13, 0.055), 0.0, 0.35, coat=0.6, bump=0.08, bump_scale=600),
    "pcb_black": mat("PCB black", (0.02, 0.02, 0.025), 0.0, 0.35, coat=0.6, bump=0.08, bump_scale=600),
    "pcb_purple": mat("PCB purple", (0.18, 0.06, 0.28), 0.0, 0.35, coat=0.6, bump=0.08, bump_scale=600),
    "can": looks.anodised("Tin shield can", (0.60, 0.60, 0.59), 0.30, grain=2500.0, strength=0.08),
    "chip": mat("IC package", (0.03, 0.03, 0.03), 0.0, 0.55),
    "gold": mat("Gold plating", (1.0, 0.77, 0.34), 1.0, 0.2),
    "nickel": mat("Nickel plating", (0.75, 0.73, 0.70), 1.0, 0.25),
    "ptfe": mat("PTFE", (0.92, 0.92, 0.90), 0.0, 0.45),
    "coax": mat("Micro-coax 1.13", (0.15, 0.15, 0.16), 0.0, 0.6),
    "coax_kraken": mat("Micro-coax 1.13 phase-matched", (0.55, 0.12, 0.10), 0.0, 0.55),
    "rubber": mat("Rubber", (0.02, 0.02, 0.02), 0.0, 0.85),
    "silicone": mat("Silicone friction rail", (0.03, 0.03, 0.032), 0.0, 0.7),
    "foam": mat("Jaw foam", (0.05, 0.05, 0.055), 0.0, 0.95, bump=0.15, bump_scale=1500),
    "tpu": mat("TPU 85A pad", (0.06, 0.06, 0.065), 0.0, 0.75),
    "pom": mat("POM (Delrin) pawl", (0.85, 0.85, 0.82), 0.0, 0.4),
    "plastic": mat("Blower plastic", (0.04, 0.04, 0.045), 0.0, 0.5),
    "pad": mat("Thermal putty", looks.srgb(118, 158, 128), 0.0, 0.75, bump=0.1, bump_scale=900),
    "steel": mat("Stainless steel", (0.72, 0.72, 0.74), 1.0, 0.28),
    "screw": mat("Stainless A2 screw", (0.70, 0.70, 0.72), 1.0, 0.3),
    "spring": mat("Spring steel", (0.55, 0.56, 0.58), 1.0, 0.3),
    "ferrite": mat("Ferrite sheet", (0.06, 0.055, 0.05), 0.0, 0.6),
    "window": mat("Polycarbonate window", (0.85, 0.9, 1.0), 0.0, 0.05, transmission=1.0),
    "mac": looks.anodised("MacBook space black", (0.060, 0.060, 0.066), 0.40),
    "mac_edge": mat("MacBook polished edge", (0.10, 0.10, 0.11), 1.0, 0.18),
    "well": mat("Keyboard well, black anodised", (0.010, 0.010, 0.011), 0.6, 0.5),
    "grille": looks.perforated("Speaker grille", (0.060, 0.060, 0.066), 0.85, 0.42),
    "touchid": mat("Touch ID sensor", (0.006, 0.006, 0.007), 0.0, 0.12, coat=1.0),
    "lens": mat("Camera lens", (0.004, 0.006, 0.016), 0.0, 0.02, coat=1.0),
    "hinge": mat("Display hinge cover", (0.008, 0.008, 0.009), 0.0, 0.42),
    "glass": mat("Display bezel", (0.0025, 0.0025, 0.003), 0.0, 0.035),
    "port": mat("Port interior", (0.01, 0.01, 0.01), 0.0, 0.8),
    "floor": mat("Floor", (0.30, 0.31, 0.32), 0.0, 0.55),
    "flipper": mat("Flipper Zero shell", (0.92, 0.92, 0.90), 0.0, 0.45),
    "radome": mat("Radome PC-ABS", (0.03, 0.03, 0.034), 0.0, 0.42, coat=0.15, bump=0.06, bump_scale=2500),
    "keepout": mat("Keep-out", (1.0, 0.1, 0.1), 0.0, 0.5, alpha=0.3),
}


def screw(*a, **k):
    return parts.screw(*a, materials=M, stage=C_STAGE, **k)


def tap_hole(x, y, z_top, depth, size):
    """Cutter for a tapped hole (tap-drill diameter) going down from z_top."""
    return cyl("cut", x, y, z_top - depth / 2 + 0.05, T[size]["tap"] / 2, depth + 0.1, None, C_STAGE, verts=20)


def clr_hole(x, y, z0, z1, size):
    return cyl("cut", x, y, (z0 + z1) / 2, T[size]["clr"] / 2, z1 - z0 + 0.2, None, C_STAGE, verts=20)


def mirror_x(x):
    return W - x


# ================================================================ chassis
base = rbox("Base plate (6061, 2.5 mm)", 0, 0, 0, W, D, BASE_T, M["alu"], C_SLED, r=CORNER_R, seg=24, bevel=0.4)
for rname, w, coil in RFID:             # RFID / NFC: a polycarbonate tub through the base, coil board and ferrite in it
    boolean_cut(base, rbox("cut", w[0], w[1], -1, w[2], w[3], BASE_T + 1, None, C_SLED, r=4))
    z, t, o = RFID_Z, RFID_Z["wall"], RFID_FERRITE_OVER
    tub = rbox(f"RF window ({rname}) (PC)", w[0], w[1], z["window"][0], w[2], w[3], z["window"][1], M["window"], C_SLED, r=4)
    boolean_cut(tub, rbox("cut", w[0] + t, w[1] + t, z["window"][0] + z["floor"], w[2] - t, w[3] - t, z["window"][1] + 1, None, C_SLED, r=4 - t))
    pcb = rbox(f"RFID coil board ({rname})", coil[0], coil[1], z["coil"][0], coil[2], coil[3], z["coil"][1], M["pcb_black"], C_SLED, r=2)
    rbox(f"Ferrite ({rname})", coil[0] - o, coil[1] - o, z["ferrite"][0], coil[2] + o, coil[3] + o, z["ferrite"][1], M["ferrite"], C_SLED, r=2)

wall_z0, wall_z1 = BASE_T, TOP_Z0
walls = rbox("Side walls", 0, 0, wall_z0, W, D, wall_z1, M["alu"], C_SLED, r=CORNER_R, seg=24, bevel=0.3)
boolean_cut(walls, rbox("cut", WALL_T, WALL_T, wall_z0 - 1, W - WALL_T, D - WALL_T, wall_z1 + 1, None, C_SLED, r=CORNER_R - WALL_T, seg=24))

# bosses inside the wall: top-plate screws, jaw screws (vertical) and latch screws (horizontal)
JAW_SCREW_PTS = []
for j in JAWS:
    x = JAW_SCREW_X if j["side"] == "L" else W - JAW_SCREW_X
    JAW_SCREW_PTS += [(j["name"], x, y) for y in JAW_SCREWS[j["name"]]]
LATCH_SCREW_PTS = []
for side in "LR":
    for (sx, sz) in LATCH["screws"]:
        LATCH_SCREW_PTS.append((side, sx if side == "L" else W - sx, sz))
bosses = [cyl("boss", x, y, (wall_z0 + wall_z1) / 2, WALL_BOSS_R, wall_z1 - wall_z0, None, C_STAGE, verts=24)
          for x, y in TOP_SCREWS + [(x, y) for _, x, y in JAW_SCREW_PTS]]
for y in BRIDGE["screw_y"]:     # horizontal bosses behind the left wall for the bridge screws
    bosses.append(cyl("boss", WALL_T + 1.4, y, BRIDGE["screw_z"], WALL_BOSS_R, 3.0, None, C_STAGE, axis="X", verts=24))
for x, y in MAC_STUDS:        # solid columns under the Mac's stud screws, through-bolted from below
    bosses.append(cyl("boss", x, y, (wall_z0 + wall_z1) / 2, COLUMN_R, wall_z1 - wall_z0, None, C_STAGE, verts=32))
    fr, fz = COLUMN_FOOT
    bosses.append(cyl("boss", x, y, (wall_z0 + fz) / 2, fr, fz - wall_z0, None, C_STAGE, verts=40))
for x, z in BLADE["screws"]:  # bosses inside the rear wall for the antenna hinge
    bosses.append(rbox("boss", x - 2.6, D - WALL_T - 4.1, wall_z0, x + 2.6, D - WALL_T + 0.1, z + 2.6, None, C_STAGE))
for _, x, z in LATCH_SCREW_PTS:
    bosses.append(cyl("boss", x, WALL_T + 1.75, z, WALL_BOSS_R, 3.5 + 0.2, None, C_STAGE, axis="Y", verts=24))
for b in bosses:
    apply_tf(b)
boolean(walls, join(bosses, "bosses"), op="UNION")

# rear exhaust behind the fin stack
boolean_cut(walls, rbox("cut", EXHAUST["x0"], D - 5, wall_z0 + 0.8, EXHAUST["x1"], D + 2, wall_z1 - 0.8, None, C_SLED))
boolean_cut(walls, rbox("cut", EXHAUST_FRONT["x0"], -2, wall_z0 + 0.8, EXHAUST_FRONT["x1"], 5, wall_z1 - 0.8, None, C_SLED))
# right-wall intake louvres feeding the blower's top inlet (works even on a soft surface)
slots = []
y = SIDE_INTAKE["y0"]
while y + 3 <= SIDE_INTAKE["y1"]:
    slots.append(rbox("cut", W - WALL_T - 1, y, wall_z0 + 1.0, W + 1, y + 3, wall_z1 - 1.0, None, C_SLED))
    y += 5
y = EXHAUST_RIGHT["y0"]                       # and the louvres the right-hand fins blow out of
while y + 4 <= EXHAUST_RIGHT["y1"] + 1e-6:
    slots.append(rbox("cut", W - WALL_T - 1, y, wall_z0 + 1.0, W + 1, y + 4, wall_z1 - 1.0, None, C_SLED))
    y += 4.8
cut_many(walls, slots)


def d_hole(at, axis="+X"):
    """6.5 mm SMA panel hole with an anti-rotation flat on top. `at` is a point
    0.5 mm inside the wall's inner face on the hole axis; `axis` points out."""
    ux, uy = parts.up_in_local(axis)
    pts = []
    for k in range(40):
        a = 2 * math.pi * k / 40
        lx, ly = SMA_HOLE_R * math.cos(a), SMA_HOLE_R * math.sin(a)
        over = lx * ux + ly * uy - SMA_HOLE_FLAT
        if over > 0:                      # push the point back onto the flat
            lx, ly = lx - over * ux, ly - over * uy
        pts.append((lx, ly))
    ob = prism("cut", pts, -1, WALL_T + 2, None, C_STAGE)
    place(ob, at, axis)
    return ob


USBC_ZC = PCB_Z0 + PCB_T / 2
cuts = [d_hole((W - WALL_T - 0.5, LANES[n], Z_SMA)) for n in LANES]
nx0, nx1, nz0, nz1 = BLADE["notch"]          # rear-wall notch for the antenna blade's micro-coax
cuts.append(rbox("cut", nx0, D - WALL_T - 1.0, nz0, nx1, D + 1.0, nz1, None, C_STAGE))
cuts += [rbox("cut", -1, yc - USBC["w"] / 2 - 0.5, USBC_ZC - USBC["h"] / 2 - 0.5,
              WALL_T + 1, yc + USBC["w"] / 2 + 0.5, USBC_ZC + USBC["h"] / 2 + 0.5, None, C_STAGE, r=1.2)
         for _, yc in USBC_PORTS]
si, hj = SILENCE, HEADING_JACK                # slot for the radio silence switch with its light, hole for the heading unit's jack
cuts.append(rbox("cut", si["x"] - si["slot"][0] / 2, -1, si["z"] - si["slot"][1] / 2, si["x"] + si["slot"][0] / 2, WALL_T + 1, si["z"] + si["slot"][1] / 2, None, C_STAGE))
cuts.append(cyl("cut", si["led_x"], WALL_T / 2, USBC_ZC, 0.8, WALL_T + 2, None, C_STAGE, axis="Y", verts=24))
cuts.append(cyl("cut", W - WALL_T / 2, hj["y"], hj["z"], hj["hole_r"] + 0.05, WALL_T + 2, None, C_STAGE, axis="X", verts=40))
# tapped holes: top-plate screws (4 mm deep), jaw screws (4.5 mm), latch screws (horizontal, 5 mm)
cuts += [tap_hole(x, y, TOP_Z0, 4.0, "M2") for x, y in TOP_SCREWS]
cuts += [tap_hole(x, y, TOP_Z0, 4.5, "M2") for _, x, y in JAW_SCREW_PTS]
cuts += [cyl("cut", x, 2.5, z, T["M2"]["tap"] / 2, 5.2, None, C_STAGE, axis="Y", verts=20) for _, x, z in LATCH_SCREW_PTS]
for x, y in MAC_STUDS:       # oversize bolt hole and the counterbore below it: the bolts float by MOUNT_TOL
    cuts.append(cyl("cut", x, y, (BASE_T + TOP_Z0) / 2, COLUMN_HOLE_R, TOP_Z0 - BASE_T + 2, None, C_STAGE, verts=32))
    cuts.append(cyl("cut", x, y, STUD_CBORE[1] / 2, STUD_CBORE[0], STUD_CBORE[1], None, C_STAGE, verts=40))
cuts += [cyl("cut", x, D - 3.5, z, T["M2.5"]["tap"] / 2, 7.2, None, C_STAGE, axis="Y", verts=20) for x, z in BLADE["screws"]]
cuts += [cyl("cut", 2.75, y, BRIDGE["screw_z"], T["M2"]["tap"] / 2, 5.7, None, C_STAGE, axis="X", verts=20) for y in BRIDGE["screw_y"]]
cut_many(walls, cuts)

# The booleans leave points a millionth of a millimetre apart, which would squeeze the wall's bevel to nothing: weld them
bm_ = bmesh.new()
bm_.from_mesh(walls.data)
bmesh.ops.remove_doubles(bm_, verts=bm_.verts, dist=0.002 * MM)
bm_.to_mesh(walls.data)
bm_.free()

# exhaust deflector: turns the hot air down and away from the Mac's underside
defl = rbox("Exhaust deflector", EXHAUST["x0"] - 2, 0, -0.8, EXHAUST["x1"] + 2, 14, 0, M["alu"], C_SLED, bevel=0.2)
defl.location = (0, (D + 0.43) * MM, TOP_Z0 * MM)
defl.rotation_euler = (math.radians(-38), 0, 0)

# SMA bulkhead jacks on the right wall, one per RF lane
for name, y in LANES.items():
    parts.sma_bulkhead(f"SMA bulkhead ({name})", (W, y, Z_SMA), WALL_T, C_SLED, M, C_STAGE)

# intake grilles through the base plate under every blower, plus taller feet for the intake gap
grille = []
for f in FANS:
    fx, fy = (f["rect"][0] + f["rect"][2]) / 2, (f["rect"][1] + f["rect"][3]) / 2
    rows = [(3.7 * (gx + gy / 2), 3.7 * gy * math.sqrt(3) / 2) for gx in range(-9, 10) for gy in range(-9, 10)]      # 3 mm holes, hexagonal
    grille += [cyl("g", fx + dx, fy + dy, BASE_T / 2, 1.5, BASE_T + 2, None, C_SLED, verts=16)
               for dx, dy in rows if math.hypot(dx, dy) + 1.5 <= f["inlet_r"]]
cut_many(base, grille)
cut_many(base, [cyl("cut", x, y, BASE_T / 2, STUD_CBORE[0], BASE_T + 1, None, C_STAGE, verts=40) for x, y in MAC_STUDS])
for i, (x, y) in enumerate(SLED_FEET):
    f = lathe(f"Sled foot {i + 1}", [(0, -FOOT_H), (4.2, -FOOT_H), (5, -FOOT_H + 0.8), (5, 0), (0, 0)], M["rubber"], C_SLED, seg=32)
    f.data.transform(mathutils.Matrix.Translation((x * MM, y * MM, 0)))

# ================================================================ thermal
grooves = []
def ribbon(pts, half, extra=0.0):
    """Plan outline of a strip of half-width `half` along pts, lengthened by `extra` at both ends."""
    n = len(pts)
    left, right = [], []
    for k in range(n):
        a, b = pts[max(k - 1, 0)], pts[min(k + 1, n - 1)]
        d = math.dist(a, b)
        ux, uy = (b[0] - a[0]) / d, (b[1] - a[1]) / d
        e = -extra if k == 0 else extra if k == n - 1 else 0.0
        x, y = pts[k][0] + ux * e, pts[k][1] + uy * e
        left.append((x - uy * half, y + ux * half))
        right.append((x + uy * half, y - ux * half))
    return left + right[::-1]


for name, pts in HEAT_PIPES:
    path = rounded_path(pts)
    prism(name, ribbon(path, HP_W / 2), BASE_T - HP_T, BASE_T, M["copper"], C_THERMAL)
    grooves.append(prism("cut", ribbon(path, HP_W / 2 + HP_FIT[0], 0.3), BASE_T - HP_T - HP_FIT[1], BASE_T + 1, None, C_STAGE))
cut_many(base, grooves)

lte_y = LANES["LTE"]
for F_ in FINS:
    run_y = F_["run"] == "Y"
    fin = rbox(F_["name"], F_["x0"], F_["y0"], BASE_T, F_["x0"] + F_["t"] if run_y else F_["x1"], F_["y1"] if run_y else F_["y0"] + F_["t"],
               TOP_Z0, M["alu_mill"], C_THERMAL)
    if F_["name"] == "Fin stack (front)":        # the LTE pigtail crosses in a slot
        boolean_cut(fin, rbox("cut", F_["x0"] - 1, lte_y - LTE_CABLE_SLOT / 2, PCB_TOP - 0.2, F_["x0"] + 2, lte_y + LTE_CABLE_SLOT / 2, TOP_Z0 + 1, None, C_STAGE))
    arr = fin.modifiers.new("array", "ARRAY")
    arr.use_relative_offset = False
    arr.use_constant_offset = True
    arr.constant_offset_displace = (F_["pitch"] * MM, 0, 0) if run_y else (0, F_["pitch"] * MM, 0)
    arr.count = int(((F_["x1"] - F_["x0"]) if run_y else (F_["y1"] - F_["y0"])) / F_["pitch"])
plen = rbox("Plenum duct", PLENUM["x0"], PLENUM["y0"], BASE_T, PLENUM["x1"], PLENUM["y1"], TOP_Z0, M["alu"], C_THERMAL, bevel=0.3)
boolean_cut(plen, rbox("cut", PLENUM["x0"] + 1, PLENUM["y0"] + 1, BASE_T + 0.6,
                       PLENUM["x1"] + 1, PLENUM["y1"] + 1, TOP_Z0 - 0.6, None, C_THERMAL))
FD = FRONT_DUCT                                  # two thin walls lead the front blower's air past the dock and the Proxmark3
sides = [rbox("web", x, FD["y0"], BASE_T, x + FD["t"], FD["y1"], TOP_Z0, M["alu"], C_STAGE) for x in (FD["x0"], FD["x1"] - FD["t"])]
fduct = join(sides, "Front duct")
link(fduct, C_THERMAL)
boolean_cut(fduct, rbox("cut", FD["x0"] - 1, lte_y - LTE_CABLE_SLOT / 2, PCB_TOP - 0.2, FD["x1"] + 1, lte_y + LTE_CABLE_SLOT / 2, TOP_Z0 + 1, None, C_STAGE))


def blower(f):
    """A flat centrifugal blower at its maker's outline: housing with an inlet in both faces and one outlet side, and its wheel."""
    x0, y0, x1, y1 = f["rect"]
    h, r, out = f["h"], f["inlet_r"], f["out"]
    cx, cy, zt = (x0 + x1) / 2, (y0 + y1) / 2, BASE_T + h
    hs = rbox(f"{f['name']} housing ({f['part']})", x0, y0, BASE_T, x1, y1, zt, M["plastic"], C_THERMAL, r=2.0, bevel=0.3)
    rw = min(x1 - x0, y1 - y0) / 2 - 1.5         # the scroll the wheel turns in
    a, b = f["outlet"]
    e = 1.0                                      # the outlet runs through the housing's side
    slot = {"-Y": (a, y0 - e, b, cy), "-X": (x0 - e, a, cx, b), "+X": (cx, a, x1 + e, b)}[out]
    cut_many(hs, [cyl("cut", cx, cy, (BASE_T + zt) / 2, rw, h - 1.2, None, C_STAGE, verts=64),
                  cyl("cut", cx, cy, zt, r, 3, None, C_STAGE, verts=48), cyl("cut", cx, cy, BASE_T, r, 3, None, C_STAGE, verts=48),
                  rbox("cut", slot[0], slot[1], BASE_T + 0.6, slot[2], slot[3], zt - 0.6, None, C_STAGE)])
    z0, z1 = BASE_T + 0.9, zt - 0.9
    wheel = [cyl("hub", cx, cy, (z0 + z1) / 2, r * 0.5, z1 - z0, M["plastic"], C_STAGE, verts=32)]
    apply_tf(wheel[0])
    n = 2 * int(r * 1.3) + 9
    for k in range(n):
        ri, ro, a0 = r * 0.48, rw - 0.8, 2 * math.pi * k / n
        arc = [(ri + (ro - ri) * j / 8, a0 - 0.55 * (j / 8) ** 1.6) for j in range(9)]      # blades swept back like the real wheels
        edge = [[(cx + (q_ * math.cos(t) - s_ * math.sin(t)), cy + (q_ * math.sin(t) + s_ * math.cos(t))) for q_, t in arc] for s_ in (-0.17, 0.17)]
        q = prism(f"blade{k}", edge[0][::-1] + edge[1], z0, z1, M["plastic"], C_STAGE)
        wheel.append(q)
    link(join(wheel, f"{f['name']} impeller"), C_THERMAL)
    detail.blower_marks(f, cx, cy, z1, BASE_T, C_TDETAIL, M, C_STAGE)


for f in FANS:
    blower(f)

# ================================================================ boards
UFL_POS = {}
UFL_Z = {}


def receptacle(name, x, y, tab=False):
    UFL_POS[name] = (x, y)
    z = PCB_TOP
    if tab:                 # the board has no MHF4 of its own: a small tab soldered to its freed RF pads
        rbox(f"MHF4 tab ({name})", x - 2.5, y - 2.5, PCB_TOP, x + 2.5, y + 2.5, PCB_TOP + MHF4_TAB_T, M["pcb"], C_BOARDS)
        z += MHF4_TAB_T
    UFL_Z[name] = z
    return parts.mhf4_receptacle(f"MHF4 receptacle ({name})", x, y, z, C_BOARDS, M)


def board_holes(spec):
    if "holes" in spec:
        return spec["holes"]
    x0, y0, x1, y1 = spec["rect"]
    i = HOLE_INSET
    return [(x0 + i, y0 + i), (x1 - i, y0 + i), (x0 + i, y1 - i), (x1 - i, y1 - i)]


def board(spec):
    """Chips-down board: PCB on top, packages hang below toward the plate."""
    name, (x0, y0, x1, y1) = spec["name"], spec["rect"]
    assert x1 <= BOARD_MAX_X, f"{name} intrudes on the cable descent zone"
    pcb = rbox(name + " PCB", x0, y0, PCB_Z0, x1, y1, PCB_TOP, M[spec.get("mat", "pcb")], C_BOARDS, r=1.5)
    cuts = [clr_hole(hx, hy, PCB_Z0, PCB_TOP, "M2") for hx, hy in board_holes(spec)] or [None]
    for w in spec.get("windows", ()):       # openings for parts that are taller than the gap under the board
        cuts.append(rbox("cut", w[0], w[1], PCB_Z0 - 1, w[2], w[3], PCB_TOP + 1, None, C_STAGE, r=0.5))
    if name.startswith("Dock board"):       # notches for the mid-mount USB-C receptacles
        for _, yc in USBC_PORTS:
            cuts.append(rbox("cut", x0 - 1, yc - USBC["w"] / 2 - 0.15, PCB_Z0 - 1,
                             USBC["x0"] + parts.USBC_RCP["len"] + 0.2, yc + USBC["w"] / 2 + 0.15, PCB_TOP + 1, None, C_STAGE))
    cut_many(pcb, cuts)
    detail.artwork(pcb, spec["art"], spec["rect"], spec.get("mask", spec.get("mat", "pcb")), board_holes(spec), PCB_Z0, PCB_TOP, detail.layout(spec, board_holes(spec), USBC_PORTS))
    objs = [pcb]
    for (cx, cy, w, d, h) in spec.get("chips", ()):
        objs.append(rbox(name + " IC", cx - w / 2, cy - d / 2, PCB_Z0 - h, cx + w / 2, cy + d / 2, PCB_Z0, M["chip"], C_BOARDS, bevel=0.15))
    for (cx, cy, w, d, h) in spec.get("back_chips", ()):
        objs.append(rbox(name + " IC", cx - w / 2, cy - d / 2, PCB_TOP, cx + w / 2, cy + d / 2, PCB_TOP + h, M["chip"], C_BOARDS, bevel=0.15))
    for (cx, cy, w, d, h) in spec.get("cans", ()):
        objs.append(rbox(name + " can", cx - w / 2, cy - d / 2, PCB_Z0 - h, cx + w / 2, cy + d / 2, PCB_Z0, M["can"], C_BOARDS, bevel=0.2))
    ob = join(objs, name)
    detail.populate(ob, spec, detail.layout(spec, board_holes(spec), USBC_PORTS), C_BDETAIL, M, C_STAGE)
    for cname, (ux, uy) in spec.get("ufl", {}).items():
        receptacle(cname, ux, uy, tab=spec.get("retermination", False))
    if name.startswith("Dock board"):
        for pname, yc in USBC_PORTS:
            parts.usbc_receptacle(f"USB-C receptacle ({pname})", (USBC["x0"], yc, USBC_ZC), C_BOARDS, M, C_STAGE)
    for k, (hx, hy) in enumerate(board_holes(spec)):
        if spec.get("hole_washer"):       # 3.2 mm holes for M3 in the original enclosure: M2 + DIN 433 washer
            parts.washer("M2", (hx, hy, PCB_TOP), "+Z", C_FAST, f"Washer DIN 433 M2 ({name} #{k + 1})", M)
            screw("pan", "M2", 5, (hx, hy, PCB_TOP + parts.WASHER["M2"][2]), "+Z", C_FAST, f"Screw M2x5 ({name} #{k + 1})",
                  into="boss", grip=PCB_T + parts.WASHER["M2"][2])
        else:
            screw("pan", "M2", 5, (hx, hy, PCB_TOP), "+Z", C_FAST, f"Screw M2x5 ({name} #{k + 1})", into="boss", grip=PCB_T)
    return ob


def pocket_wall(name, x0, y0, x1, y1, holes, size="M2", notches=(), tap_depth=4.0, z1=PCB_Z0, boss_z1=None):
    """Milled wall under the board edge: with the board's ground plane on top it
    closes a shielded pocket around the chips (the RF lid is the PCB itself).
    Standoff bosses under the board's mounting holes are part of the wall."""
    bz = boss_z1 or z1
    ring = rbox(f"Pocket wall ({name})", x0 + 0.3, y0 + 0.3, BASE_T, x1 - 0.3, y1 - 0.3, z1, M["alu_mill"], C_SLED, r=1.5)
    boolean_cut(ring, rbox("cut", x0 + 1.5, y0 + 1.5, BASE_T - 1, x1 - 1.5, y1 - 1.5, z1 + 1, None, C_STAGE, r=0.8))
    bs = [cyl("boss", hx, hy, (BASE_T + bz) / 2, BOSS_R + (0.3 if size == "M2.5" else 0), bz - BASE_T, None, C_STAGE, verts=24)
          for hx, hy in holes]
    for b in bs:
        apply_tf(b)
    if bs:
        boolean(ring, join(bs, "bosses"), op="UNION")
    cuts = [rbox("cut", *n[:2], BASE_T - 1, *n[2:], z1 + 1, None, C_STAGE) for n in notches]
    cuts += [tap_hole(hx, hy, bz, tap_depth, size) for hx, hy in holes]
    cut_many(ring, cuts)
    return ring


def edge_notches(ob, rect, band=1.8, margin=0.4):
    """Notches in a pocket wall wherever the real board has parts over the wall."""
    x0, y0, x1, y1 = rect
    cells = set()
    mw = ob.matrix_world
    for v in ob.data.vertices:
        w = mw @ v.co
        x, y, z = w.x / MM, w.y / MM, w.z / MM
        if z > PCB_Z0 - 0.02:
            continue
        for side, d, t in (("L", x - x0, y), ("R", x1 - x, y), ("B", y - y0, x), ("T", y1 - y, x)):
            if d < band:
                cells.add((side, math.floor(t)))
    out = []
    for side in "LRBT":
        ts = sorted(t for s, t in cells if s == side)
        runs = []
        for t in ts:
            if runs and t <= runs[-1][1] + 1:
                runs[-1][1] = t
            else:
                runs.append([t, t])
        for a, b in runs:
            a, b = a - margin, b + 1 + margin
            out.append({"L": (x0 - 1, a, x0 + band + 0.2, b), "R": (x1 - band - 0.2, a, x1 + 1, b),
                        "B": (a, y0 - 1, b, y0 + band + 0.2), "T": (a, y1 - band - 0.2, b, y1 + 1)}[side])
    print(f"pocket wall notches for {ob.name}: {len(out)}")
    return out


for spec in BOARDS:
    board(spec)
    notches = []
    if spec["name"].startswith("Dock board"):
        notches = [(spec["rect"][0] - 1, yc - USBC["w"] / 2 - 0.5, spec["rect"][0] + 4, yc + USBC["w"] / 2 + 0.5)
                   for _, yc in USBC_PORTS]
    pocket_wall(spec["name"], *spec["rect"], board_holes(spec), notches=notches)

# The Linux computer: a Compute Module 5, chips down, its processor on a pad straight on the base plate; above it a carrier of
# our own. Four screws go through carrier, spacers and module into bosses under the module.
LX = LINUX
lc0, lc1 = LX["top"] - LX["t"], LX["top"]
carrier = rbox(LX["name"], *LX["rect"][:2], lc0, *LX["rect"][2:], lc1, M["pcb_black"], C_BOARDS, r=1.5)
cut_many(carrier, [clr_hole(hx, hy, lc0, lc1, "M2") for hx, hy in LX["holes"]])
detail.artwork(carrier, LX["art"], LX["rect"], "pcb_black", LX["holes"], lc0, lc1, [])
mz0, mz1 = LINUX_Z0, LINUX_Z0 + LX["module_t"]
module = rbox("LX module PCB", *LX["module"][:2], mz0, *LX["module"][2:], mz1, M["pcb"], C_BOARDS, r=3.5)
cut_many(module, [cyl("cut", hx, hy, (mz0 + mz1) / 2, 1.35, 3, None, C_STAGE, verts=24) for hx, hy in LX["holes"]])
detail.artwork(module, ("CM5", "Raspberry Pi"), LX["module"], "green", LX["holes"], mz0, mz1, [])
mparts = [module]
for cname, cx, cy, w, d, h in LX["chips"]:
    mparts.append(rbox("LX IC", cx - w / 2, cy - d / 2, mz0 - h, cx + w / 2, cy + d / 2, mz0, M["can" if cname == "BCM2712" else "chip"], C_BOARDS, bevel=0.15))
for cname, cx, cy, w, d, h in LX["back_chips"]:
    mparts.append(rbox("LX IC", cx - w / 2, cy - d / 2, mz1, cx + w / 2, cy + d / 2, mz1 + h, M["chip"], C_BOARDS, bevel=0.15))
module = join(mparts, "Linux module (Raspberry Pi CM5, no wireless)")
detail.module_marks(module, LX["chips"], mz0, C_BDETAIL)
for k, (cx, cy) in enumerate(LX["connectors"]):
    w, d = LX["conn"]
    rbox(f"Linux board connector {k + 1} (2 x 50 contacts, 1.5 mm stack)", cx - w / 2, cy - d / 2, mz1, cx + w / 2, cy + d / 2, lc0, M["chip"], C_BOARDS)
for k, (hx, hy) in enumerate(LX["holes"]):
    sp = lathe(f"Linux spacer {k + 1}", [(1.2, mz1), (2.2, mz1), (2.2, lc0), (1.2, lc0)], M["nickel"], C_BOARDS, seg=32, closed=True)
    sp.data.transform(mathutils.Matrix.Translation((hx * MM, hy * MM, 0)))
    screw("pan", "M2", 8, (hx, hy, lc1), "+Z", C_FAST, f"Screw M2x8 (Linux computer #{k + 1})", into="boss and base plate", grip=lc1 - mz0)
pocket_wall(LX["name"], *LX["rect"], LX["holes"], z1=lc0, boss_z1=mz0, tap_depth=mz0 - BASE_T + 0.1)
cut_many(base, [cyl("cut", hx, hy, (0.7 + BASE_T + 1) / 2, T["M2"]["tap"] / 2, BASE_T + 1 - 0.7, None, C_STAGE, verts=20) for hx, hy in LX["holes"]])

# The base's top face now has so many grooves and holes that drawing it as one polygon goes wrong: cut it into triangles.
bm_ = bmesh.new()
bm_.from_mesh(base.data)
bmesh.ops.triangulate(bm_, faces=[f for f in bm_.faces if len(f.verts) > 4])
bm_.to_mesh(base.data)
bm_.free()

# Radio silence: slide switch and LED on a tab soldered to the dock board, reached through the front wall
SI = SILENCE
bw, bd, bh = SI["body"]
dock_y = next(s for s in BOARDS if s["name"].startswith("Dock board"))["rect"][1]
tab_y = WALL_T + 0.1 + bd
rbox("Radio silence tab", SI["tab"][0], tab_y, PCB_Z0, SI["tab"][1], dock_y, PCB_TOP, M["pcb"], C_BOARDS)
sw = rbox("Radio silence switch", SI["x"] - bw / 2, WALL_T + 0.1, SI["z"] - bh / 2, SI["x"] + bw / 2, tab_y, SI["z"] + bh / 2, M["can"], C_BOARDS, bevel=0.15)
lw, lh = SI["lever"]
lever = rbox("lever", SI["x"] - 1.0 - lw / 2, -SI["proud"], SI["z"] - lh / 2, SI["x"] - 1.0 + lw / 2, WALL_T + 0.2, SI["z"] + lh / 2, M["pom"], C_BOARDS, bevel=0.2)
join([sw, lever], "Radio silence switch")
led = cyl("Radio silence light pipe", SI["led_x"], tab_y / 2, PCB_Z0 + PCB_T / 2, 0.75, tab_y, M["window"], C_BOARDS, axis="Y", verts=24)

# Jack for the true-heading unit, between two of the KrakenSDR's jacks
HJ = HEADING_JACK
hl, hw_, hh = HJ["body"]
rbox("Heading jack board", *HJ["board"][:2], PCB_Z0, *HJ["board"][2:], PCB_TOP, M["pcb"], C_BOARDS)
jack_o = rbox("Heading jack (3.5 mm, 4 pole)", W - WALL_T - hl, HJ["y"] - hw_ / 2, HJ["z"] - hh / 2, W - WALL_T, HJ["y"] + hw_ / 2, HJ["z"] + hh / 2, M["plastic"], C_BOARDS)
nose = cyl("cut", W - WALL_T / 2 - 0.1, HJ["y"], HJ["z"], HJ["hole_r"], WALL_T + 0.2, M["plastic"], C_BOARDS, axis="X", verts=40)
apply_tf(nose)
boolean(jack_o, nose, op="UNION")
boolean_cut(jack_o, cyl("cut", W - 6.8, HJ["y"], HJ["z"], 1.8, 14.0, None, C_STAGE, axis="X", verts=32))

# HackRF Pro: real PCB from Great Scott Gadgets' KiCad design (open hardware),
# exported to STEP with KiCad 3D models, then to glTF.
before = set(bpy.data.objects)
bpy.ops.import_scene.gltf(filepath=HACKRF_GLB)
new = [o for o in bpy.data.objects if o not in before]
meshes = [o for o in new if o.type == "MESH"]
others = [o.name for o in new if o.type != "MESH"]
for o in meshes:  # bake the importer's Y-up conversion before dropping the empties
    mw = o.matrix_world.copy()
    o.parent = None
    o.matrix_world = mw
keep, off = [], []
for o in meshes:  # what is taller than the pocket or stands over the edge comes off the real board too (HACKRF["drop"])
    (off if o.name in HACKRF["drop"] else keep).append(o)
print("HackRF parts taken off:", ", ".join(sorted(o.name for o in off)))
for o in off:
    bpy.data.objects.remove(o, do_unlink=True)
gx_, gy_ = HACKRF["glb_origin"]
mx_, my_, mw_, mh_ = HACKRF["mcu"]                    # the processor has no 3D model in the board file: x right, z = -KiCad's y, y = -height here
mcu = rbox("U23", gx_ + mx_ - mw_ / 2, -PCB_T - mh_, -(gy_ + my_ + mw_ / 2), gx_ + mx_ + mw_ / 2, -PCB_T, -(gy_ + my_ - mw_ / 2),
           next(m for m in bpy.data.materials if m.name.split(".")[0] == "mat_2"), C_STAGE)
apply_tf(mcu)
keep.append(mcu)
for n in others:
    if n in bpy.data.objects:
        bpy.data.objects.remove(bpy.data.objects[n], do_unlink=True)
hack = join(keep, "HackRF Pro PCB (real KiCad design)")
hack["imported"] = True
bpy.ops.object.parent_clear(type="CLEAR_KEEP_TRANSFORM")
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
link(hack, C_BOARDS)
me = hack.data
me.transform(mathutils.Matrix.Rotation(math.radians(90), 4, "X"))  # parts face -Z
me.transform(mathutils.Matrix.Translation((-(gx_ + 60) * MM, -(gy_ + 37.5) * MM, 0)))
xs, ys, zs = ([v.co[i] / MM for v in me.vertices] for i in range(3))
hx0, hy0, hx1, hy1 = HACKRF["rect"]
hw, hd = hx1 - hx0, hy1 - hy0
print(f"HackRF extents mm: x {min(xs):.1f} to {max(xs):.1f}, y {min(ys):.1f} to {max(ys):.1f}, z {min(zs):.2f} to {max(zs):.2f}")
assert max(zs) < 0.05 and max(map(abs, xs)) < hw / 2 + 0.05, "a part of the HackRF that should have come off is still there"
hcx, hcy = HACKRF["center"]
hack.location = (hcx * MM, hcy * MM, PCB_TOP * MM)


def real_holes(me, dmin=2.0, dmax=6.0):
    """Round holes in the original board, before anything is cut: [(x, y, diameter)], world mm."""
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
    sides = {f for f in bm.faces if abs(f.normal.z) < 0.1 and any(v.co.z > -PCB_T * 0.5 * MM for v in f.verts)}
    out = []
    while sides:
        stack, vs = [sides.pop()], set()
        while stack:
            f = stack.pop()
            vs |= set(f.verts)
            for e in f.edges:
                for g in e.link_faces:
                    if g in sides:
                        sides.remove(g)
                        stack.append(g)
        x, y = [v.co.x / MM for v in vs], [v.co.y / MM for v in vs]
        dx, dy = max(x) - min(x), max(y) - min(y)
        if dmin < dx < dmax and abs(dx - dy) < 0.1:
            cx, cy = (max(x) + min(x)) / 2, (max(y) + min(y)) / 2
            if max(abs(math.hypot(a - cx, b - cy) - dx / 2) for a, b in zip(x, y)) < 0.05:     # round
                out.append((round(cx + hcx, 2), round(cy + hcy, 2), round(dx, 2)))
    bm.free()
    return out


detail.hackrf_surfaces(hack, (hw, hd), PCB_T)
hack["real_holes"] = json.dumps(real_holes(me))
print("HackRF: holes in the original board:", hack["real_holes"])
ref_h = hack.copy()
ref_h.data = hack.data.copy()
C_REF.objects.link(ref_h)
ref_h.name = "HackRF Pro PCB (real, reference view)"
ref_h.rotation_mode = "XYZ"
ref_h.rotation_euler = (math.pi, 0, 0)
ref_h.location = (-150 * MM, 120 * MM, -0.4 * MM)
for cname, (ux, uy) in HACKRF["ufl"].items():
    receptacle(cname, ux, uy, tab=True)
bpy.context.view_layer.update()
hrect = HACKRF["rect"]
pocket_wall("HackRF", *hrect, HACKRF_HOLES, notches=edge_notches(hack, hrect))
fx0, fy0, fx1, fy1 = (v + HACKRF_AT[k % 2] for k, v in enumerate(HACKRF["fence"]))      # stands where the board's own shield frame stood
ft = HACKRF["fence_t"] / 2
fence = rbox("HackRF shield fence", fx0 - ft, fy0 - ft, BASE_T, fx1 + ft, fy1 + ft, PCB_Z0, M["alu_mill"], C_SLED, r=0.5)
boolean_cut(fence, rbox("cut", fx0 + ft, fy0 + ft, BASE_T - 1, fx1 - ft, fy1 - ft, PCB_Z0 + 1, None, C_STAGE, r=0.2))
for k, (hx, hy) in enumerate(HACKRF_HOLES):
    ws = parts.WASHER["M2"][2]      # HackRF holes are 3.2 mm: M2 with a DIN 433 washer
    parts.washer("M2", (hx, hy, PCB_TOP), "+Z", C_FAST, f"Washer DIN 433 M2 (HackRF #{k + 1})", M)
    screw("pan", "M2", 5, (hx, hy, PCB_TOP + ws), "+Z", C_FAST, f"Screw M2x5 (HackRF #{k + 1})",
          into="boss", grip=PCB_T + ws)

# aluminium pedestals under the hottest chips, sized to each chip's measured depth
bpy.context.view_layer.update()
board_objs = [o for o in C_BOARDS.objects if o.type == "MESH"]
for pname, x0, y0, x1, y1 in PEDESTALS:
    lo = 1e9
    for o in board_objs:
        mw = o.matrix_world
        for v in o.data.vertices:
            w = mw @ v.co
            if x0 * MM <= w.x <= x1 * MM and y0 * MM <= w.y <= y1 * MM:
                lo = min(lo, w.z / MM)
    if lo > 1e8:
        raise SystemExit(f"pedestal {pname}: no board above it")
    pad_top = lo - PAD_GAP
    ped_top = pad_top - PAD_T
    if ped_top > BASE_T + 0.2:
        rbox(f"Pedestal ({pname})", x0, y0, BASE_T, x1, y1, ped_top, M["alu_mill"], C_THERMAL, bevel=0.2)
    rbox(f"Thermal putty ({pname})", x0 + 0.5, y0 + 0.5, max(ped_top, BASE_T), x1 - 0.5, y1 - 0.5, pad_top, M["pad"], C_THERMAL)
    print(f"pedestal {pname}: chip bottom {lo:.2f} mm")

# ================================================================ RF pigtails
def z_plug(name):
    """Height at which the cable leaves the plug."""
    return UFL_Z[name] + MHF4_RECEPT_H + COAX_R + 0.02


def route(ux, uy, lane, Z_PLUG, R=CORNER_R_CABLE):
    """Run along y on the upper layer, one bend, then along x on the lower
    layer, then an S-bend down into the SMA's crimp ferrule."""
    pts = [(ux, uy, Z_PLUG)]
    if abs(lane - uy) > 1e-6:
        s = 1 if lane > uy else -1
        assert abs(lane - uy) >= R + 3, f"lane {lane} too close to connector at y={uy}"
        pts += [(ux, uy + s * 3, Z_HIGH), (ux, lane - s * R, Z_HIGH)]
        cx, cy = ux + R, lane - s * R
        n = 8
        for k in range(1, n + 1):
            a = math.pi - s * (math.pi / 2) * k / n
            z = Z_HIGH + (Z_LOW - Z_HIGH) * k / n
            pts.append((cx + R * math.cos(a), cy + R * math.sin(a), z))
        direction = (0, s)
    else:
        pts += [(ux + 1.5, uy, Z_PLUG), (ux + 4, uy, Z_LOW)]
        direction = (1, 0)
    n = 10
    for k in range(n + 1):
        t = k / n
        x = CABLE_DESCENT_X + (SMA_FERRULE_X - CABLE_DESCENT_X) * t
        pts.append((x, lane, Z_LOW + (Z_SMA - Z_LOW) * (1 - math.cos(math.pi * t)) / 2))
    return pts, direction


lengths = {}
for a_, b_, lane, bend_r in INNER_LINKS:             # board to board: y-run, lane, then straight into the other plug
    (ux, uy), (vx, vy) = UFL_POS[a_], UFL_POS[b_]
    assert abs(lane - vy) < 1e-6, f"{b_} must sit on its lane"
    pts, direction = route(ux, uy, lane, z_plug(a_), bend_r)
    pts = [q for q in pts if q[0] < vx - 6] + [(vx - 5, lane, Z_LOW), (vx - 1.5, lane, z_plug(b_)), (vx, lane, z_plug(b_))]
    lengths[a_] = polyline_length(pts)
    poly_curve(f"Pigtail ({a_})", pts, M["coax"], C_CABLES, radius=COAX_R)
    parts.mhf4_plug(f"MHF4 plug ({a_})", ux, uy, UFL_Z[a_], direction, C_CABLES, M)
    parts.mhf4_plug(f"MHF4 plug ({b_})", vx, vy, UFL_Z[b_], (-1, 0), C_CABLES, M)
for cname, lane in LANES.items():
    ux, uy = UFL_POS[cname]
    pts, direction = route(ux, uy, lane, z_plug(cname))
    lengths[cname] = polyline_length(pts)
    kraken = cname.startswith("Kraken")
    poly_curve(f"Pigtail ({cname})", pts, M["coax_kraken" if kraken else "coax"], C_CABLES, radius=COAX_R)
    parts.mhf4_plug(f"MHF4 plug ({cname})", ux, uy, UFL_Z[cname], direction, C_CABLES, M)
def route_blade(ux, uy, lane, col, Z_PLUG):
    """To the antenna blade: along y (upper layer) to the lane, one bend down
    to the lower layer, along x to the column, one bend back up, then along y
    on the upper layer (over the blower) out through the rear-wall notch."""
    R = CORNER_R_CABLE
    s = 1 if lane > uy else -1
    assert abs(lane - uy) >= R + 3, f"blade lane {lane} too close to connector at y={uy}"
    assert col - R > ux + R + 1, f"blade column {col} too close to connector at x={ux}"
    pts = [(ux, uy, Z_PLUG), (ux, uy + s * 3, Z_HIGH), (ux, lane - s * R, Z_HIGH)]
    cx, cy = ux + R, lane - s * R
    for k in range(1, 9):
        a = math.pi - s * (math.pi / 2) * k / 8
        pts.append((cx + R * math.cos(a), cy + R * math.sin(a), Z_HIGH + (Z_LOW - Z_HIGH) * k / 8))
    pts.append((col - R, lane, Z_LOW))
    cx, cy = col - R, lane + R
    for k in range(1, 9):
        a = -math.pi / 2 + (math.pi / 2) * k / 8
        pts.append((cx + R * math.cos(a), cy + R * math.sin(a), Z_LOW + (Z_HIGH - Z_LOW) * k / 8))
    pts.append((col, D + 0.1, Z_HIGH))
    return pts, (0, s)


for cname, (lane, col) in BLADE_FEEDS.items():
    ux, uy = UFL_POS[cname]
    pts, direction = route_blade(ux, uy, lane, col, z_plug(cname))
    lengths[cname] = polyline_length(pts)
    poly_curve(f"Pigtail ({cname})", pts, M["coax"], C_CABLES, radius=COAX_R)
    parts.mhf4_plug(f"MHF4 plug ({cname})", ux, uy, UFL_Z[cname], direction, C_CABLES, M)
for cname, L in lengths.items():
    print(f"pigtail {cname:20s} {L:6.1f} mm")
scene["pigtail_lengths_mm"] = {k: round(v, 2) for k, v in lengths.items()}

# ================================================================ top plate
top = rbox("Top plate (1 mm, grounded shield)", 0, 0, TOP_Z0, W, D, TOP_Z1, M["alu_dark"], C_TOP, r=CORNER_R, seg=24, bevel=0.3)
cut_many(top, [cyl("cut", x, y, TOP_Z0 + 0.5, COLUMN_HOLE_R, 2, None, C_STAGE, verts=32) for x, y in MAC_STUDS] +
         [clr_hole(x, y, TOP_Z0, TOP_Z1, "M2") for x, y in TOP_SCREWS + [(x, y) for _, x, y in JAW_SCREW_PTS]] +
         [cyl("cut", JAW_SCREW_X if n.endswith("L") else W - JAW_SCREW_X, y, TOP_Z0 + 0.5, 0.75, 1.4, None, C_STAGE, verts=24) for n, y in JAW_PINS.items()])
for k, (x, y) in enumerate(TOP_SCREWS):
    screw("pan", "M2", 4, (x, y, TOP_Z1), "+Z", C_FAST, f"Screw M2x4 (top plate #{k + 1})", into="wall boss", grip=1.0)
for i, (xa, xb) in enumerate(SILICONE_RAILS):
    rbox(f"Silicone rail {i + 1}", xa, 12, TOP_Z1, xb, D - 12, TOP_Z1 + RAIL_T, M["silicone"], C_TOP, bevel=0.2)

# ================================================================ USB wiring (flat flex under the top plate)
M["ffc"] = looks.flex("FFC (polyimide, copper)")
M["fpc_conn"] = mat("FPC connector (LCP)", (0.85, 0.83, 0.78), 0.0, 0.5)
Z_FFC = {"x": TOP_Z0 - FFC["t"] / 2 - 0.01, "y": TOP_Z0 - 1.5 * FFC["t"] - 0.03}   # upper layer: x-runs, lower: y-runs


def back_z(q):
    """Back of the board under a connector: the Linux computer's carrier is thicker built than the others."""
    a = LINUX["rect"]
    return LINUX["top"] if a[0] < q[0] < a[2] and a[1] < q[1] < a[3] else PCB_TOP


def ffc_route(name, pts, n5v):
    ew, cd, ch = FFC["conn"]
    width = ffc_width(n5v, name)
    tab = FPC_TAB_T if name in FPC_TABS else 0.0           # a bought board gets its connector on a small board of its own
    Z_A, Z_B = back_z(pts[0]) + 0.45, back_z(pts[-1]) + tab + 0.45
    cw = width + ew
    unit = []
    for (xa, ya), (xb, yb) in zip(pts, pts[1:]):
        L = math.hypot(xb - xa, yb - ya)
        unit.append(((xb - xa) / L, (yb - ya) / L))
    lay = ["x" if abs(dx) > abs(dy) else "y" for dx, dy in unit]
    for end, (cx, cy), (dx, dy) in (("A", pts[0], unit[0]), ("B", pts[-1], unit[-1])):
        w2, d2 = (cd / 2, cw / 2) if abs(dx) > abs(dy) else (cw / 2, cd / 2)
        z0 = back_z((cx, cy)) + (tab if end == "B" else 0.0)
        if end == "B" and tab:
            rbox(f"FFC tab ({name})", cx - w2 - 0.5, cy - d2 - 0.5, z0 - tab, cx + w2 + 0.5, cy + d2 + 0.5, z0, M["pcb"], C_FFC)
        rbox(f"FFC connector {end} ({name})", cx - w2, cy - d2, z0, cx + w2, cy + d2, z0 + ch, M["fpc_conn"], C_FFC, bevel=0.1)
    # One continuous strip cut to an L at every corner (never folded, so the ground plane keeps facing
    # the top plate). A corner stays on its first leg's layer; the strip changes layer just after it.
    e, drop = width / 2, FFC["drop"]
    bm = bmesh.new()
    uvl = bm.loops.layers.uv.new("strip")

    def piece(a, za, b, zb, d):
        """Slab from a to b (plan points) along the unit direction d."""
        px, py, h = -d[1] * e, d[0] * e, FFC["t"] / 2
        q = [(a[0] + px, a[1] + py, za), (a[0] - px, a[1] - py, za), (b[0] - px, b[1] - py, zb), (b[0] + px, b[1] + py, zb)]
        lo = [bm.verts.new((x * MM, y * MM, (z - h) * MM)) for x, y, z in q]
        hi = [bm.verts.new((x * MM, y * MM, (z + h) * MM)) for x, y, z in q]
        for f in (lo[::-1], hi, *[(lo[k], lo[(k + 1) % 4], hi[(k + 1) % 4], hi[k]) for k in range(4)]):
            for lp in bm.faces.new(f).loops:             # distance across and along the strip, for the copper pattern
                q_ = lp.vert.co / MM
                lp[uvl].uv = ((q_.x - a[0]) * -d[1] + (q_.y - a[1]) * d[0] + e, (q_.x - a[0]) * d[0] + (q_.y - a[1]) * d[1])

    def along(p, d, t):
        return p[0] + d[0] * t, p[1] + d[1] * t

    here, z = pts[0], Z_A
    for k, d in enumerate(unit):
        zl, last = Z_FFC[lay[k]], k == len(unit) - 1
        end = pts[-1] if last else along(pts[k + 1], d, -e)          # the leg stops where the corner square begins
        room = math.dist(here, end)
        if last and room < 2 * drop:                                 # short last leg: straight down into the connector
            piece(here, z, end, Z_B, d)
            break
        ramp = along(here, d, drop)
        piece(here, z, ramp, zl, d)
        if last:
            piece(ramp, zl, along(end, d, -drop), zl, d)
            piece(along(end, d, -drop), zl, end, Z_B, d)
        else:
            piece(ramp, zl, end, zl, d)
            piece(end, zl, along(pts[k + 1], d, e), zl, d)           # corner square
            here, z = along(pts[k + 1], unit[k + 1], e), zl
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
    seen = {}
    for f in bm.faces:
        seen.setdefault(frozenset(f.verts), []).append(f)
    bmesh.ops.delete(bm, geom=[f for fs in seen.values() if len(fs) > 1 for f in fs], context="FACES_ONLY")   # inner walls between pieces
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    me = bpy.data.meshes.new(f"FFC ({name})")
    bm.to_mesh(me)
    bm.free()
    me.materials.append(M["ffc"])
    C_FFC.objects.link(bpy.data.objects.new(f"FFC ({name})", me))


for rname, rpts, n5v, _, _ in FFC_ROUTES:
    ffc_route(rname, rpts, n5v)

# ================================================================ loose leads: blowers and RFID coils
LEAD_COLOURS = {"5V_FAN": (0.5, 0.02, 0.02), "GND": (0.01, 0.01, 0.01)}
lead_mm = {}
for q in LEADS:
    if q["conn"]:
        cx, cy, along = q["conn"]
        w, d = LEAD_CONN[:2] if along == "X" else LEAD_CONN[1::-1]
        rbox(f"Lead connector ({q['name']})", cx - w / 2, cy - d / 2, PCB_TOP, cx + w / 2, cy + d / 2, PCB_TOP + LEAD_CONN[2], M["fpc_conn"], C_FFC, bevel=0.1)
    runs = lead_runs(q)
    lead_mm[q["name"]] = max(polyline_length(run_) for run_ in runs)
    for k, run_ in enumerate(runs):
        rgb = LEAD_COLOURS.get(q["signals"][k], (0.6, 0.45, 0.05) if k == 2 else (0.02, 0.1, 0.4))
        poly_curve(f"Lead ({q['name']}) {k + 1}", run_, mat(f"Wire {rgb}", rgb, 0.0, 0.45), C_FFC, radius=q["od"] / 2)
scene["lead_lengths_mm"] = {k: round(v, 1) for k, v in lead_mm.items()}

# ================================================================ mount: jaws, rear stops, front latches
JAW_Z1 = {}


def jaw(j):
    """One side jaw: web outside the Mac's side, flange on the top plate (under
    the Mac's edge), foam liner, and for the rear jaws a corner return that
    stops the Mac sliding back."""
    left = j["side"] == "L"
    sx = (lambda x: x) if left else mirror_x
    z1 = MAC_Z + j["top"]
    JAW_Z1[j["name"]] = z1
    y0, y1 = j["y0"], j["y1"]
    yo = y1 + (STOP_T + JAW_T if j["rear"] else 0)
    sq = LINER_SQUEEZE                     # jaws sit this much inside the Mac's free width
    xa, xb = sorted((sx(-LINER_T - JAW_T + sq), sx(-LINER_T + sq)))
    objs = [rbox("web", xa, y0, TOP_Z1, xb, yo, z1, M["alu_dark"], C_STAGE)]
    fa, fb = sorted((sx(-LINER_T - JAW_T + sq), sx(FLANGE_W)))
    objs.append(rbox("flange", fa, y0, TOP_Z1, fb, y1 if not j["rear"] else D - CORNER_R * 0.4, TOP_Z1 + FLANGE_T, M["alu_dark"], C_STAGE, r=0.8))
    if j["rear"]:
        ra, rb = sorted((sx(-LINER_T - JAW_T + sq), sx(REAR_RETURN)))
        objs.append(rbox("return", ra, D + STOP_T, TOP_Z1, rb, D + STOP_T + JAW_T, z1, M["alu_dark"], C_STAGE))
    for o in objs:
        apply_tf(o)
    body = objs[0]
    for o in objs[1:]:
        boolean(body, o, op="UNION")
    if j["rear"]:            # window for the thin wrench that holds the stud (STUD_WRENCH)
        wx = MAC_STUDS[0][0]
        a_, b_ = sorted((sx(wx - STUD_WRENCH["w"] / 2 - 0.3), sx(wx + STUD_WRENCH["w"] / 2 + 0.3)))
        boolean_cut(body, rbox("cut", a_, D + 0.1, TOP_Z1 - 1, b_, D + 6, MAC_Z - 0.1, None, C_STAGE))
    body.name = j["name"] + " (6061, black anodised)"
    link(body, C_MOUNT)
    # countersunk holes for the screws (ISO 14581 M2, 90 deg)
    cuts = []
    for y in JAW_SCREWS[j["name"]]:
        x = sx(JAW_SCREW_X)
        c = lathe("cut", [(0, TOP_Z1 + FLANGE_T + 0.5), (2.4, TOP_Z1 + FLANGE_T + 0.5), (2.0, TOP_Z1 + FLANGE_T),
                          (T["M2"]["clr"] / 2, TOP_Z1 + FLANGE_T - (2.0 - T["M2"]["clr"] / 2)),
                          (T["M2"]["clr"] / 2, TOP_Z1 - 0.5), (0, TOP_Z1 - 0.5)], None, C_STAGE, seg=24)
        c.data.transform(mathutils.Matrix.Translation((x * MM, y * MM, 0)))
        cuts.append(c)
    if j["name"] in JAW_PINS:    # pressed locating pin through flange and top plate
        px, py, ph = sx(JAW_SCREW_X), JAW_PINS[j["name"]], 1.0 + FLANGE_T
        cuts.append(cyl("cut", px, py, TOP_Z1 + 0.5, 0.75, 4.0, None, C_STAGE, verts=24))
        cyl(f"Locating pin ({j['name']})", px, py, TOP_Z0 + ph / 2, 0.75, ph, M["steel"], C_MOUNT, verts=24)
    cut_many(body, cuts)
    bev = body.modifiers.new("bevel", "BEVEL")
    bev.width = 0.25 * MM
    bev.limit_method = "ANGLE"
    # foam on the inside of the web, a firm TPU pad on the rear return
    # free (uncompressed) liner: it overlaps the Mac's side by LINER_SQUEEZE, which is the preload
    la, lb = sorted((sx(-LINER_T + sq), sx(sq)))
    rbox(j["name"] + " foam liner", la, y0 + 0.5, TOP_Z1 + FLANGE_T, lb, y1, z1 - 0.3, M["foam"], C_MOUNT)
    if j["rear"]:
        ra, rb = sorted((sx(MAC["r_plan"] + 0.5), sx(REAR_RETURN - 0.5)))
        rbox(j["name"] + " rear stop liner", ra, D, TOP_Z1 + 0.3, rb, D + STOP_T, z1 - 0.3, M["tpu"], C_MOUNT)
    for k, y in enumerate(JAW_SCREWS[j["name"]]):
        screw("csk", "M2", 6, (sx(JAW_SCREW_X), y, TOP_Z1 + FLANGE_T), "+Z", C_FAST,
              f"Screw M2x6 countersunk ({j['name']} #{k + 1})", into="wall boss", grip=FLANGE_T + 1.0)


for j in JAWS:
    jaw(j)

LATCH_TOP = MAC_Z - MAC_FOOT_T - 0.4       # the Mac's feet slide over the latch block
PAWL_TOP = MAC_Z + LATCH["pawl_up"]
PAWL_H = 9.0


def latch(side):
    """Spring pawl latch in front of the sled's front wall. The pawl rises in
    front of the Mac's front face; press it down to slide the Mac out."""
    L = LATCH
    sx = (lambda x: x) if side == "L" else mirror_x
    tag = "front left" if side == "L" else "front right"
    xa, xb = sorted((sx(L["x0"]), sx(L["x1"])))
    block = rbox(f"Latch block ({tag}) (6061, black anodised)", xa, L["y0"], L["z0"], xb, 0, LATCH_TOP, M["alu_dark"], C_MOUNT, r=0.6)
    pa, pb = sorted((sx(L["pawl_x"][0]), sx(L["pawl_x"][1])))
    pya, pyb = L["pawl_y"]
    pcx = (pa + pb) / 2
    pcy = (pya + pyb) / 2
    cuts = [rbox("cut", pa - 0.1, pya - 0.1, 1.0, pb + 0.1, 0.5, LATCH_TOP + 1, None, C_STAGE)]   # pawl pocket
    pin_z = PAWL_TOP - PAWL_H + 2.1                                                                   # pawl up: pin at slot bottom
    cuts.append(cyl("cut", pcx, pcy, pin_z, 0.5, 10.0, None, C_STAGE, axis="X", verts=16))           # pin bore
    for (sxx, sz) in L["screws"]:
        x = sx(sxx)
        cuts.append(cyl("cut", x, L["y0"] + 1.0, sz, 2.1, 2.4, None, C_STAGE, axis="Y", verts=24))   # counterbore
        cuts.append(cyl("cut", x, (L["y0"] + 2.2) / 2, sz, T["M2"]["clr"] / 2, -L["y0"] - 2.2 + 0.4, None, C_STAGE, axis="Y", verts=20))
    cut_many(block, cuts)
    # pawl (POM): vertical locking face towards the Mac, entry ramp towards the front
    z_bot = PAWL_TOP - PAWL_H
    pawl = rbox(f"Latch pawl ({tag}) (POM)", pa, pya, z_bot, pb, pyb, PAWL_TOP, M["pom"], C_STAGE)
    ramp = prism("cut", [(pya - 1, PAWL_TOP - 3.4), (pya + 2.0, PAWL_TOP + 0.01), (pya - 1, PAWL_TOP + 2)], pa - 1, pb + 1, None, C_STAGE)
    # prism() extrudes along z; map (u, v, w) -> (x=w, y=u, z=v) to extrude the (y, z) wedge along x
    ramp.data.transform(mathutils.Matrix(((0, 0, 1, 0), (1, 0, 0, 0), (0, 1, 0, 0), (0, 0, 0, 1))))
    slot = rbox("cut", pa - 1, pcy - 0.525, z_bot + 1.6, pb + 1, pcy + 0.525, z_bot + 6.2, None, C_STAGE)
    cut_many(pawl, [ramp, slot])
    link(pawl, C_MOUNT)
    parts.dowel(f"Latch pin ({tag})", 1.0, 8.0, (pcx, pcy, pin_z), "+X", C_MOUNT, M["steel"])
    sp = L["spring"]
    parts.spring(f"Latch spring ({tag})", sp["od"], sp["wire"], 1.0, z_bot, sp["turns"], (pcx, pcy), C_MOUNT, M["spring"])
    for k, (sxx, sz) in enumerate(L["screws"]):
        screw("shcs", "M2", 8, (sx(sxx), L["y0"] + 2.2, sz), "-Y", C_FAST,
              f"Screw M2x8 socket head (latch {tag} #{k + 1})", into="front wall + boss", grip=-L["y0"] - 2.2)


latch("L")
latch("R")

# ================================================================ MacBook Pro 16
BASE_H, LID_H = MAC["base_h"], MAC["lid_h"]
mac = rounded_slab("MacBook base", 0, 0, W, D, MAC_Z, MAC_Z + BASE_H, MAC["r_plan"], MAC["r_bot"], MAC["r_top"], M["mac"], C_MAC)
port_cuts = []
for pname, side, py, (pw, ph), _ in MAC_PORTS:
    x = 0 if side == "L" else W
    c = prism("cut", rounded_rect(-pw / 2, -ph / 2, pw / 2, ph / 2, min(ph, pw) / 2 - 1e-3, 6), -0.5, 7.0, None, C_STAGE)
    place(c, (x, py, MAC_Z + MAC_PORT_CZ), "+X" if side == "L" else "-X", spin=math.pi / 2)
    port_cuts.append(c)
cut_many(mac, port_cuts)
for pname, side, py, (pw, ph), _ in MAC_PORTS:          # dark port interiors
    x = 0 if side == "L" else W
    c = prism(f"Mac port {pname}", rounded_rect(-pw / 2, -ph / 2, pw / 2, ph / 2, min(ph, pw) / 2 - 1e-3, 6), 6.0, 7.0, M["port"], C_MAC)
    place(c, (x, py, MAC_Z + MAC_PORT_CZ), "+X" if side == "L" else "-X", spin=math.pi / 2)
kb_z = MAC_Z + BASE_H
KB, TP, DS, TH = MAC_KEYBOARD, MAC_TRACKPAD, MAC_DISPLAY, MAC_THUMB
kw, kd = KB["units"] * KB["pitch"], 6 * KB["row"]
kx0, ky0 = (W - kw) / 2, KB["y0"]
scoop = prism("cut", rounded_rect(-TH["w"] / 2, -6.0, TH["w"] / 2, TH["depth"], 2.3, 10), kb_z - TH["h"], kb_z + 1, None, C_STAGE)
scoop.data.transform(mathutils.Matrix.Translation((W / 2 * MM, 0, 0)))
cut_many(mac, [                                       # keyboard well, trackpad pocket, finger scoop
    rbox("cut", kx0 - 0.6, ky0 - 0.6, kb_z - KB["depth"], kx0 + kw + 0.6, ky0 + kd + 0.6, kb_z + 1, None, C_STAGE, r=2.6),
    rbox("cut", (W - TP["w"]) / 2 - 0.12, TP["y0"] - 0.12, kb_z - 0.5, (W + TP["w"]) / 2 + 0.12, TP["y0"] + TP["d"] + 0.12, kb_z + 1, None, C_STAGE, r=TP["r"]),
    scoop])
rbox("Keyboard well", kx0 - 0.55, ky0 - 0.55, kb_z - KB["depth"] - 0.05, kx0 + kw + 0.55, ky0 + kd + 0.55, kb_z - KB["depth"] + 0.1, M["well"], C_MAC, r=2.5)
M["key"] = looks.keycaps(KB, kx0, ky0)
keys = []
for x0_, y0_, x1_, y1_, kname in textures.keyboard(KB):
    keys.append(rbox("k", kx0 + x0_, ky0 + y0_, kb_z - KB["depth"] + 0.2, kx0 + x1_, ky0 + y1_, kb_z + KB["proud"], M["key"], C_MAC, r=KB["r"]))
    if kname == "touchid":
        cyl("Touch ID ring", kx0 + (x0_ + x1_) / 2, ky0 + (y0_ + y1_) / 2, kb_z + KB["proud"], 6.0, 0.03, M["mac_edge"], C_MAC, verts=64)
        cyl("Touch ID sensor", kx0 + (x0_ + x1_) / 2, ky0 + (y0_ + y1_) / 2, kb_z + KB["proud"] + 0.005, 5.7, 0.04, M["touchid"], C_MAC, verts=64)
caps = join(keys, "Keycaps")
bv = caps.modifiers.new("bevel", "BEVEL")
bv.width, bv.segments, bv.limit_method = 0.22 * MM, 3, "ANGLE"
rbox("Trackpad", (W - TP["w"]) / 2, TP["y0"], kb_z - 0.45, (W + TP["w"]) / 2, TP["y0"] + TP["d"], kb_z - 0.02, looks.anodised("Trackpad glass", (0.052, 0.052, 0.058), 0.34, strength=0.05), C_MAC, r=TP["r"], bevel=0.06)
for i, (xa, xb) in enumerate(((7.5, kx0 - 5.5), (kx0 + kw + 5.5, W - 7.5))):     # speaker grilles beside the keyboard
    rbox(f"Speaker grille {i + 1}", xa, ky0 + 0.5, kb_z - 0.02, xb, ky0 + kd - 0.5, kb_z + 0.004, M["grille"], C_MAC, r=1.2)
hinge = bpy.data.objects.new("Lid hinge", None)
C_MAC.objects.link(hinge)
hinge.location = (0, D * MM, kb_z * MM)
lid = rounded_slab("MacBook lid", 0, 0, W, D, 0, LID_H, MAC["r_plan"], 1.0, 1.5, M["mac"], C_MAC)
# The lid is drawn closed, inner face down: its y = D edge is at the hinge, the top of the picture at y = 0.
gr, dw, dh = DS["glass_rim"], DS["w"], DS["h"]
next(n for n in M["glass"].node_tree.nodes if n.type == "BSDF_PRINCIPLED").inputs["Specular IOR Level"].default_value = 0.2      # anti-reflective coating
M["strip"] = mat("Display strip", (0.006, 0.006, 0.0065), 0.0, 0.5)
next(n for n in M["strip"].node_tree.nodes if n.type == "BSDF_PRINCIPLED").inputs["Specular IOR Level"].default_value = 0.15
gy, gc = DS["top"] + dh + DS["chin"], MAC["r_plan"] - gr - 3.0
edge = [(W - gr, gy), (gr, gy)]                       # round corners at the top, a straight lower edge
for cx_, a0_ in ((gr + gc, 180), (W - gr - gc, 270)):
    edge += [(cx_ + gc * math.cos(math.radians(a0_ + 7.5 * q)), gr + gc + gc * math.sin(math.radians(a0_ + 7.5 * q))) for q in range(13)]
glass = prism("Display glass", edge, -0.02, 0.3, M["glass"], C_MAC)
strip = rbox("Display lower strip", gr, D / 2, -0.015, W - gr, D - 1.0, 0.3, M["strip"], C_MAC, r=gc, seg=12)     # matte black down to the hinge, on every colour of Mac
r_, corner = DS["r_top"], []
for cx_, a0_ in ((dw - r_, 0), (r_, 90)):             # the picture's outline: round top corners, square bottom ones
    corner += [(cx_ + r_ * math.cos(math.radians(a0_ + 9 * q)), dh - r_ + r_ * math.sin(math.radians(a0_ + 9 * q))) for q in range(11)]
panel = prism("Display panel", [(0, 0), (dw, 0), *corner], 0.0, 0.02, looks.display(dw, dh), C_MAC)
nw, nh = DS["notch"]
notch = prism("Display notch", rounded_rect(-nw / 2, dh - nh, nw / 2, dh + 0.2, 1.6, 8), 0.02, 0.03, M["glass"], C_MAC)
cam = cyl("Camera lens", 0, 0, 0, 1.5, 0.04, M["lens"], C_MAC, verts=40)
cam.location = (dw / 2 * MM, (dh - nh / 2) * MM, 0.02 * MM)
apply_tf(cam)
notch.data.transform(mathutils.Matrix.Translation((dw / 2 * MM, 0, 0)))
barrel = cyl("Display hinge cover", 0, 0, 0, 2.6, W - 58, M["hinge"], C_MAC, axis="X", verts=40)
apply_tf(barrel)
for o in (lid, glass, strip):
    o.location = (0, -D * MM, 0)
    o.parent = hinge
for o in (panel, notch, cam):
    o.parent = hinge
    o.rotation_euler = (math.pi, 0, 0)
    o.location = ((W - dw) / 2 * MM, (-D + DS["top"] + dh) * MM, -0.025 * MM)
barrel.parent = hinge
barrel.location = (W / 2 * MM, -1.2 * MM, 0.2 * MM)
hinge.rotation_euler = (math.radians(-108), 0, 0)
fi_x, fi_y = MAC["foot_inset"]
for i, (x, y) in enumerate([(fi_x, fi_y), (W - fi_x, fi_y), (fi_x, D - fi_y), (W - fi_x, D - fi_y)]):
    r = MAC["foot_d"] / 2
    f = lathe(f"Mac foot {i + 1}", [(0, MAC_Z - MAC_FOOT_T), (r - 0.4, MAC_Z - MAC_FOOT_T), (r, MAC_Z - MAC_FOOT_T + 0.3),
                                    (r, MAC_Z + 0.2), (0, MAC_Z + 0.2)], M["rubber"], C_MAC, seg=40)
    f.data.transform(mathutils.Matrix.Translation((x * MM, y * MM, 0)))
for x, y in MAC_BOTTOM_SCREWS:          # stock pentalobe heads that stay in the Mac
    if (x, y) not in MAC_STUDS:
        h = lathe("Mac bottom-case screw", [(0, MAC_Z - 0.05), (1.65, MAC_Z - 0.05), (1.65, MAC_Z + 0.5), (0, MAC_Z + 0.5)],
                  M["screw"], C_MAC, seg=24)
        h.data.transform(mathutils.Matrix.Translation((x * MM, y * MM, 0)))
for side in "LR":                       # side intake vents on the underside edge
    xa, xb = (0.8, 2.7) if side == "L" else (W - 2.7, W - 0.8)
    rbox(f"Mac intake vent ({side})", xa, MAC_VENTS["y0"], MAC_Z + 0.2, xb, MAC_VENTS["y1"], MAC_Z + 1.0, M["port"], C_MAC, r=0.9)
for k, (x, y) in enumerate(MAC_STUDS):
    tag = ("front " if y < D / 2 else "rear ") + ("left" if x < W / 2 else "right")
    parts.stud_screw(f"Stud screw ({tag})", x, y, TOP_Z1, MAC_Z, STUD, STOCK_SCREW["front" if y < D / 2 else "rear"],
                     C_MAC, M, C_STAGE)
    zw = STUD_CBORE[1] - STUD_WASHER[2]
    parts.washer("M2", (x, y, zw), "+Z", C_FAST, f"Washer DIN 9021 M2 (stud bolt {tag})", M, dims=STUD_WASHER, standard="DIN 9021")
    screw("pan", "M2", STUD_BOLT_LEN, (x, y, zw), "-Z", C_FAST, f"Screw M2x{STUD_BOLT_LEN} (stud bolt {tag})",
          into="stud screw (stainless)", grip=TOP_Z1, min_ratio=MIN_ENGAGEMENT_STEEL)
for o in C_MAC.objects:
    if o.type == "MESH" and o.name.startswith(("MacBook base", "Mac foot", "Stud screw")):
        o["check"] = True          # parts of the Mac that take part in the fit check

# ================================================================ external cables (renders) and keep-out envelopes
# ---- bridge: one slim rigid part replaces every jumper cable on the left side.
# A machined aluminium shell around a rigid-flex PCB carries Thunderbolt from the sled's data port to the Mac's L2 port
# and power (28 V EPR to the Mac, 5 V back from it) between the two charging ports. Its low run passes under the
# Mac's side intake vents, it steps up after them, and it has a window for the headphone jack. All four plugs float on flex tails.
B = BRIDGE
zc2 = MAC_Z + MAC_PORT_CZ
bx0, bx1 = B["x0"], B["x1"]
segs = [rbox("b", bx0, B["y0"], B["z_low"][0], bx1, B["step_y"][1], B["z_low"][1], M["alu_dark"], C_STAGE, r=1.5),
        rbox("b", bx0, B["step_y"][0], B["z_low"][0], bx1, B["step_y"][1], B["z_high"][1], M["alu_dark"], C_STAGE, r=1.5),
        rbox("b", bx0, B["step_y"][0], B["z_high"][0], bx1, B["y1"], B["z_high"][1], M["alu_dark"], C_STAGE, r=1.5)]
for o in segs:
    apply_tf(o)
bridge = segs[0]
for o in segs[1:]:
    boolean(bridge, o, op="UNION")
bridge.name = "Bridge (6061, black anodised, rigid-flex inside)"
link(bridge, C_BRIDGE)
cuts = []
for wname in B["windows"]:                 # windows for the ports the bridge passes over
    p = next(pp for pp in MAC_PORTS if pp[0] == wname)
    ow, oh = p[4]
    cuts.append(rbox("cut", bx0 - 1, p[2] - ow / 2 - 0.3, zc2 - oh / 2 - 0.3, bx1 + 1, p[2] + ow / 2 + 0.3, zc2 + oh / 2 + 0.3,
                     None, C_STAGE, r=1.0))
for y in B["screw_y"]:                     # counterbored holes for the two M2 screws into the sled wall
    cuts.append(cyl("cut", (bx0 - 0.1 + B["cbore_x"]) / 2, y, B["screw_z"], 2.1, B["cbore_x"] - bx0 + 0.2, None, C_STAGE, axis="X", verts=24))
    cuts.append(cyl("cut", (B["cbore_x"] + bx1) / 2, y, B["screw_z"], T["M2"]["clr"] / 2, bx1 - B["cbore_x"] + 0.4, None, C_STAGE, axis="X", verts=20))
cut_many(bridge, cuts)


up = parts.USBC_PLUG
fw, fh, ft = B["flange"]
cx0, cx1 = B["cavity_x"]


def floating_plug(name, y, z, x_open):
    """USB-C plug whose flange sits loose in a cavity in the bridge: it can move
    B["float"] mm any way in y and z to find its receptacle (opening at x_open)."""
    f = B["float"]
    cut_many(bridge, [rbox("cut", cx0, y - fw / 2 - f - 0.05, z - fh / 2 - f - 0.05, cx1, y + fw / 2 + f + 0.05, z + fh / 2 + f + 0.05,
                           None, C_STAGE),
                      rbox("cut", cx1 - 0.5, y - up["w"] / 2 - f - 0.05, z - up["h"] / 2 - f - 0.05, bx1 + 1, y + up["w"] / 2 + f + 0.05,
                           z + up["h"] / 2 + f + 0.05, None, C_STAGE, r=0.0)])
    xf = cx1 - 0.05                          # flange rests against the cavity's inner lip
    tip = prism(name, rounded_rect(-up["w"] / 2, -up["h"] / 2, up["w"] / 2, up["h"] / 2, up["h"] / 2 - 1e-3, 8), 0,
                x_open + 6.2 - xf, M["steel"], C_BRIDGE)
    boolean(tip, prism("cut", rounded_rect(-up["w"] / 2 + 0.3, -up["h"] / 2 + 0.3, up["w"] / 2 - 0.3, up["h"] / 2 - 0.3, up["h"] / 2 - 0.31, 8),
                       x_open - xf, x_open + 6.3 - xf, None, C_STAGE))
    place(tip, (xf, y, z), "+X", spin=math.pi / 2)
    flange = rbox("fl", xf - ft, y - fw / 2, z - fh / 2, xf, y + fw / 2, z + fh / 2, M["rubber"], C_STAGE)
    ob = join([tip, flange], name)
    link(ob, C_BRIDGE)
    return ob


for sled_port, mac_port in B["links"]:
    floating_plug(f"Bridge plug ({sled_port})", dict(USBC_PORTS)[sled_port], USBC_ZC, USBC["x0"])
    floating_plug(f"Bridge plug ({mac_port})", next(p for p in MAC_PORTS if p[0] == mac_port)[2], zc2, 0.0)
bridge.modifiers.new("soft", "BEVEL").width = 0.3 * MM
bridge.modifiers["soft"].segments = 2
bridge.modifiers["soft"].limit_method = "ANGLE"
for k, y in enumerate(B["screw_y"]):
    screw("shcs", "M2", 8, (B["cbore_x"], y, B["screw_z"]), "-X", C_FAST, f"Screw M2x8 socket head (bridge #{k + 1})",
          into="left wall + boss", grip=bx1 - B["cbore_x"])
x_om = USBC["x0"] - (parts.USBC_PLUG["len"] - 6.2) - parts.USBC_PLUG["om_len"] - 5.5


def nurbs_cable(name, pts, r):
    c = poly_curve(name, pts, M["rubber"], C_EXT, radius=r, res=4)
    sp = c.data.splines[0]
    sp.type = "NURBS"
    sp.use_endpoint_u = True
    sp.order_u = 4
    c.data.resolution_u = 24
    return c


# the one cable: charger into the PD input
pd_y = USBC_PORTS[0][1]
parts.usbc_plug("USB-C plug (charger)", (USBC["x0"], pd_y, USBC_ZC), "-X", C_EXT, M, C_STAGE)
nurbs_cable("USB-C PD 3.1 cable (240 W, from the charger)",
            [(x_om, pd_y, USBC_ZC), (x_om - 20, pd_y, USBC_ZC), (x_om - 60, pd_y - 30, USBC_ZC - 2),
             (x_om - 90, pd_y - 120, -FOOT_H + 2.5), (x_om - 110, pd_y - 260, -FOOT_H + 2.5)], 2.3)

for name, y in LANES.items():         # nut driver / mating SMA plug around every bulkhead
    parts.envelope_cyl(f"Keep-out SMA access ({name})", (W + 0.6, y, Z_SMA), "+X", 5.6, 22.0, C_KEEP, M["keepout"])

# ================================================================ antenna blade
bx0_, by0_, bz0_, bx1_, by1_, bz1_ = BLADE["base"]
hy, hz = BLADE["hinge_y"], BLADE["hinge_z"]
xb0, xb1 = BLADE["x0"], BLADE["x0"] + BLADE["t"]
po, pi_ = BLADE["pin"]
base_blk = rbox("hb", bx0_, by0_, bz0_, bx1_, by1_, bz1_, M["alu_dark"], C_BLADE, r=0.0, bevel=0.3)
drum = cyl("hd", (bx1_ + xb0 - 0.3) / 2, hy, hz, BLADE["drum_r"], xb0 - 0.3 - bx1_ + 0.4, M["alu_dark"], C_BLADE, axis="X", verts=48)
apply_tf(base_blk)
apply_tf(drum)
boolean(base_blk, drum, op="UNION")
hcuts = [rbox("cut", 318.5 + 1.2, D - 1, 9.1, 346.0, by1_ - 1.2, 11.1, None, C_STAGE),            # cable channel from the wall notch
         rbox("cut", 334.0, D + 1.2, 7.6, 349.0, by1_ - 1.2, 11.1, None, C_STAGE),                # drops to the pin's level
         rbox("cut", 339.0, hy - 5.0, hz - 2.6, 349.0, by1_ - 1.2, 11.1, None, C_STAGE),
         cyl("cut", 351.5, hy, hz, po + 0.02, 40.0, None, C_STAGE, axis="X", verts=40)]
hcuts[-1].location.x = 368.0 * MM            # pin bore: from the channel out through the drum
for x, z in BLADE["screws"]:
    hcuts.append(cyl("cut", x, (D - 1 + BLADE["screw_y"]) / 2, z, T["M2.5"]["clr"] / 2, BLADE["screw_y"] - D + 2, None, C_STAGE, axis="Y", verts=24))
    hcuts.append(cyl("cut", x, (BLADE["screw_y"] + by1_ + 1) / 2, z, 2.5, by1_ + 1 - BLADE["screw_y"], None, C_STAGE, axis="Y", verts=24))
cut_many(base_blk, hcuts)
base_blk.name = "Antenna blade hinge base"
for k, (x, z) in enumerate(BLADE["screws"]):
    screw("shcs", "M2.5", BLADE["screw_len"], (x, BLADE["screw_y"], z), "+Y", C_FAST, f"Screw M2.5x{BLADE['screw_len']} (antenna hinge #{k + 1})",
          into="rear wall + boss", grip=BLADE["screw_y"] - D)
hub, wt_ = BLADE["hub"], BLADE["wall"]
pin = lathe("Hinge pin (hollow, stainless)", [(pi_, 0), (po, 0), (po, xb0 + wt_ - 349.0), (pi_, xb0 + wt_ - 349.0)], M["steel"], C_BLADE,
            seg=40, closed=True)
place(pin, (349.0, hy, hz), "+X")

# radome: a stadium shell, hollow, with a round hub over the hinge. Built at the
# hinge axis and upright (0 deg); renders fold it with rotation_euler.x = 90 deg.
r_end, L, wt = BLADE["width"] / 2, BLADE["length"], BLADE["wall"]
YZX = mathutils.Matrix(((0, 0, 1, 0), (1, 0, 0, 0), (0, 1, 0, 0), (0, 0, 0, 1)))


def stadium(r, top):
    p = [(r * math.cos(math.pi + math.pi * k / 16), r * math.sin(math.pi + math.pi * k / 16)) for k in range(17)]
    return p + [(r * math.cos(math.pi * k / 16), top - r + r * math.sin(math.pi * k / 16)) for k in range(17)]


blade = prism("Antenna blade radome", stadium(r_end, L), xb0, xb1, M["radome"], C_BLADE)
blade.data.transform(YZX)
hub_o = cyl("cut", (xb0 + hub["x1"]) / 2, 0, 0, hub["r"], hub["x1"] - xb0, M["radome"], C_STAGE, axis="X", verts=64)
apply_tf(hub_o)
fair = prism("cut", [(xb0, 0), (hub["x1"], 0), (hub["x1"], 7.6), (xb1, 18.0), (xb0, 17.0)], -r_end + 0.6, r_end - 0.6, M["radome"], C_STAGE)
fair.data.transform(mathutils.Matrix(((1, 0, 0, 0), (0, 0, 1, 0), (0, 1, 0, 0), (0, 0, 0, 1))))   # (x, z) profile, extruded in y
fair.data.flip_normals()          # swapping two axes mirrors the mesh
boolean(blade, hub_o, op="UNION")
boolean(blade, fair, op="UNION")
inner = prism("cut", stadium(r_end - wt, L - wt), xb0 + wt, xb1 - wt, None, C_STAGE)
inner.data.transform(YZX)
hub_i = cyl("cut", (xb0 + wt + 0.4 + hub["x1"] - wt) / 2, 0, 0, hub["r"] - wt - 0.05, hub["x1"] - xb0 - 2 * wt - 0.4, None, C_STAGE, axis="X", verts=48)
apply_tf(hub_i)
fair_i = prism("cut", [(xb0 + wt + 0.6, 0.3), (hub["x1"] - wt - 0.05, 0.3), (hub["x1"] - wt - 0.05, 6.7), (xb1 - wt - 0.05, 16.8), (xb0 + wt + 0.6, 16.8)], -r_end + 0.6 + wt, r_end - 0.6 - wt,
               None, C_STAGE)
fair_i.data.transform(mathutils.Matrix(((1, 0, 0, 0), (0, 0, 1, 0), (0, 1, 0, 0), (0, 0, 0, 1))))
fair_i.data.flip_normals()          # swapping two axes mirrors the mesh
boolean(inner, hub_i, op="UNION")
boolean(inner, fair_i, op="UNION")
boolean_cut(blade, inner)                    # one cavity, so no skin is left where the three meet
bore = cyl("cut", xb0, 0, 0, po + 0.02, 10.0, None, C_STAGE, axis="X", verts=40)
apply_tf(bore)
boolean_cut(blade, bore)
blade.location = (0, hy * MM, hz * MM)
blade_parts = []
xe1 = xb1 - wt - 0.02                       # element board against the outer face's inside
eb = rbox("Antenna blade element board", xe1 - BLADE["board_t"], -6.2, 20.0, xe1, 6.2, L - wt - 5.5, M["pcb_black"], C_BLADE, r=0.0)
blade_parts.append(eb)
ew = BLADE_ELEMENT_W / 2
for (nm, s0, s1, _, _, _) in BLADE_ELEMENTS:
    blade_parts.append(rbox(f"Antenna element ({nm})", xe1 - BLADE["board_t"] - 0.04, -ew, s0, xe1 - BLADE["board_t"], ew, s1, M["copper"], C_BLADE))
g0 = next(e[1] for e in BLADE_ELEMENTS if e[0] == "GNSS")      # the GNSS element's amplifier sits at its feed
lw, ld, lh = GNSS_LNA["size"]
blade_parts.append(rbox("GNSS amplifier (SKY65943-11)", xe1 - BLADE["board_t"] - lh, -5.6, g0 - 1.0 - lw, xe1 - BLADE["board_t"], -5.6 + ld, g0 - 1.0, M["chip"], C_BLADE))

# coax through the hinge: from the notch round into the pin (fixed), then up inside the blade (turns with it)
feeds = sorted(BLADE_FEEDS.items(), key=lambda f: -f[1][1])          # rightmost column first: it takes the inside of the bend
PIN_POS = [(-1.5, -0.45), (-0.75, 0.75), (0.0, -0.45), (0.75, 0.75), (1.5, -0.45)]     # bundle inside the pin
blade_len = {}
bends = []


def min_bend_radius(path, ds=1.0):
    """Tightest radius along a path: the circle through three points 2 mm apart, stepped every mm."""
    even, left = [mathutils.Vector(path[0])], ds
    for a_, b_ in zip(path, path[1:]):
        a_, b_ = mathutils.Vector(a_), mathutils.Vector(b_)
        while (b_ - a_).length >= left:
            a_ = a_ + (b_ - a_).normalized() * left
            even.append(a_)
            left = ds
        left -= (b_ - a_).length
    best = 1e9
    for a_, b_, c_ in zip(even, even[2:], even[4:]):
        area2 = (b_ - a_).cross(c_ - a_).length
        if area2 > 1e-6:
            best = min(best, (b_ - a_).length * (c_ - b_).length * (c_ - a_).length / (2 * area2))
    return best


def smooth_s(t):
    return t * t * (3 - 2 * t)


for k, (cname, (lane, col)) in enumerate(feeds):
    s0 = next(e[1] for e in BLADE_ELEMENTS if e[0] == cname)
    R = CORNER_R_CABLE
    yy = D + 0.6 + R + 1.25 * k * 1.0
    dy, dz = PIN_POS[k]
    pts = [(col, D + 0.1, Z_HIGH), (col, yy - R, Z_HIGH)]
    pts += [(col + R - R * math.cos(math.pi / 2 * q / 8), yy - R + R * math.sin(math.pi / 2 * q / 8), Z_HIGH) for q in range(1, 9)]
    xa, xb = 334.5, 349.0
    pts += [(xa + (xb - xa) * q / 14, yy + (hy + dy - yy) * smooth_s(q / 14), Z_HIGH + (hz + dz - Z_HIGH) * smooth_s(q / 14)) for q in range(15)]
    pts.append((xb0 + wt, hy + dy, hz + dz))
    poly_curve(f"Hinge coax ({cname})", pts, M["coax"], C_BLADE, radius=COAX_R)
    # inside the blade, relative to the hinge axis: out into the hub, a 90 deg bend up, then back behind the board
    ly = 1.3 * (k - 2)
    xt = xb0 + wt + 0.75                     # the cables lie against the inner face
    xr = xb0 + wt
    q0 = [(xr, dy, dz)]
    zc = dz + R
    q0 += [(xr + R * math.sin(math.pi / 2 * q / 8), dy + (ly - dy) * smooth_s(q / 8), zc - R * math.cos(math.pi / 2 * q / 8)) for q in range(1, 9)]
    z1, z2 = zc + 0.5, 21.0
    q0 += [(xr + R + (xt - xr - R) * smooth_s(q / 12), ly, z1 + (z2 - z1) * q / 12) for q in range(13)]
    q0 += [(xt, ly, s0 + 1.0)] if s0 + 1.0 > z2 + 0.5 else []
    blade_parts.append(poly_curve(f"Blade coax ({cname})", q0, M["coax"], C_BLADE, radius=COAX_R))
    bends += [min_bend_radius(pts), min_bend_radius(q0)]
    blade_len[cname] = polyline_length(pts) + polyline_length(q0)
    print(f"blade feed {cname:22s} lane y={lane:6.2f} column x={col:6.2f}  total coax {lengths[cname] + blade_len[cname]:.0f} mm")
scene["hinge_min_bend_mm"] = round(min(bends), 2)
print("tightest coax bend in the hinge:", scene["hinge_min_bend_mm"])
scene["blade_coax_mm"] = {k: round(lengths[k] + v, 1) for k, v in blade_len.items()}
(ROOT / "model/cable_lengths_mm.json").write_text(json.dumps({**{k: round(v, 1) for k, v in lengths.items()}, **scene["blade_coax_mm"].to_dict(),
                                                              "leads": scene["lead_lengths_mm"].to_dict()},
                                                             indent=1, sort_keys=True) + "\n")       # read by sim/s04_interference.py
bpy.context.view_layer.update()
for o in blade_parts:                        # everything in the blade turns with the radome
    o.parent = blade

# what plugs into each bulkhead (shown in the antennas render only)
C_ANT = coll("Antennas")
out_len = parts.SMA["out_len"]
gang = []
for name, spec in ANTENNAS.items():
    at, axis, side = (W + out_len, LANES[name], Z_SMA), "+X", (0, 1, 0)
    kind = spec[0]
    if kind == "gang":
        parts.sma_antenna(f"Antenna ({name})", at, axis, "plug", 0, C_ANT, M, C_STAGE)
        gang.append(LANES[name])
        continue
    length = spec[1] if kind == "whip" else 0
    if name in ("Airspy HF+", "LTE"):
        side = (0, -1, 0)
    parts.sma_antenna(f"Antenna ({name})", at, axis, kind, length, C_ANT, M, C_STAGE, cable_dir=side)
if gang:   # one gang plug over the five Kraken jacks, one sleeved phase-matched harness
    gx = W + out_len + 2.5
    rbox("Antenna (Kraken gang plug)", gx, min(gang) - 6.0, Z_SMA - 6.0, gx + 11.0, max(gang) + 6.0, Z_SMA + 6.0,
         M["rubber"], C_ANT, r=3.0, bevel=1.0)
    gm = (min(gang) + max(gang)) / 2
    hc = nurbs_cable("Antenna (Kraken harness)", [(gx + 10.5, gm, Z_SMA), (gx + 40, gm, Z_SMA), (gx + 80, gm + 40, Z_SMA - 6),
                                                  (gx + 120, gm + 160, -FOOT_H + 4.5), (gx + 150, gm + 320, -FOOT_H + 4.5)], 4.5)
    C_EXT.objects.unlink(hc)
    C_ANT.objects.link(hc)
for pname, yc in USBC_PORTS[:1]:      # USB-C plug overmould at the charger port (the others are bridged)
    rbox(f"Keep-out USB-C plug ({pname})", -30, yc - 6.3, USBC_ZC - 3.4, -0.2, yc + 6.3, USBC_ZC + 3.4, M["keepout"], C_KEEP)
for pname, side, py, _, (ow, oh) in MAC_PORTS:   # plugs in the Mac's own ports
    xa, xb = (-MAC_PLUG_LEN, -0.05) if side == "L" else (W + 0.05, W + MAC_PLUG_LEN)
    cz = MAC_Z + MAC_PORT_CZ
    rbox(f"Keep-out Mac plug ({pname})", xa, py - ow / 2, cz - oh / 2, xb, py + ow / 2, cz + oh / 2, M["keepout"], C_KEEP)
for (x, y) in MAC_STUDS:              # a thin wrench reaches each stud's flats from the front or rear edge
    w_, zt = STUD_WRENCH["w"] / 2, TOP_Z1 + 0.6
    ya, yb = (y - STUD_WRENCH["reach"], y - 3.0) if y < D / 2 else (y + 3.0, y + STUD_WRENCH["reach"])
    rbox(f"Keep-out stud wrench ({'front' if y < D / 2 else 'rear'} {'left' if x < W / 2 else 'right'})", x - w_, ya, zt, x + w_, yb,
         zt + STUD_WRENCH["t"], M["keepout"], C_KEEP)
for side in "LR":                     # the Mac's side intake vents and the air path to them
    xa, xb = (-10.0, 3.0) if side == "L" else (W - 3.0, W + 10.0)
    rbox(f"Keep-out Mac intake vent ({side})", xa, MAC_VENTS["y0"], TOP_Z1 + 1.7, xb, MAC_VENTS["y1"], MAC_Z + MAC["r_bot"],
         M["keepout"], C_KEEP)
rbox("Keep-out lid swing", 0, D + 0.05, MAC_Z + LID_KEEPOUT["z_above_bottom"], W, D + LID_KEEPOUT["dy"], MAC_Z + 40,
     M["keepout"], C_KEEP)
for o in C_KEEP.objects:
    o.display_type = "WIRE"

# ================================================================ reference: real downloaded assets
before = set(bpy.data.objects)
bpy.ops.import_scene.gltf(filepath=FLIPPER_GLB)
fz = [o for o in bpy.data.objects if o not in before and o.type == "MESH"]
for o in fz:
    link(o, C_REF)
    o.data.materials.clear()
    o.data.materials.append(M["flipper"])
fz_obj = fz[0]
fz_obj.name = "Flipper Zero body (official model, donor device)"
bpy.context.view_layer.update()
fzb = [fz_obj.matrix_world @ mathutils.Vector(v) for v in fz_obj.bound_box]
fz_obj.location.x += -60 * MM - min(v.x for v in fzb)
fz_obj.location.y += 70 * MM - min(v.y for v in fzb)
fz_obj.location.z += -2 * MM - min(v.z for v in fzb)
# ================================================================ stage
cyl("Floor", W / 2, D / 2, -FOOT_H - 0.5, 2500, 1.0, M["floor"], C_STAGE, verts=64)
world = bpy.data.worlds.new("World")
scene.world = world
world.use_nodes = True
bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
bg.inputs["Color"].default_value = (0.55, 0.57, 0.60, 1)
bg.inputs["Strength"].default_value = 0.35


def area(name, loc, size, energy, target):
    lt = bpy.data.lights.new(name, "AREA")
    lt.size = size
    lt.energy = energy
    o = bpy.data.objects.new(name, lt)
    C_STAGE.objects.link(o)
    o.location = loc
    d = mathutils.Vector(target) - mathutils.Vector(loc)
    o.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    return o


ctr = (W / 2 * MM, D / 2 * MM, 0.01)
area("Key light", (-0.35, -0.55, 0.75), 0.8, 140, ctr)
area("Fill light", (0.75, -0.35, 0.45), 1.0, 60, ctr)
area("Rim light", (0.2, 0.9, 0.6), 0.6, 110, ctr)

# helper objects left over from booleans
for o in list(bpy.data.objects):
    if o.type == "MESH" and o.name.split(".")[0] in ("cut", "boss", "bosses", "cutters", "g", "louvres", "web",
                                                    "flange", "return", "rear liner"):
        bpy.data.objects.remove(o, do_unlink=True)

# the inside floor of the base plate is face-milled, the outside is bead-blasted
base.data.materials.append(M["alu_mill"])
for f in base.data.polygons:
    if f.normal.z > 0.9 and f.center.z > 0.0015 and f.material_index == 0:
        f.material_index = 1

# booleans add edges that are not marked sharp yet: redo the smoothing on the final meshes
for o in bpy.data.objects:
    if o.type == "MESH" and not o.get("imported") and o.data.users == 1:
        smooth_by_angle(o)

scene["fasteners"] = json.dumps(parts.FASTENERS)
scene["mount"] = json.dumps(dict(jaw_top={k: round(v, 3) for k, v in JAW_Z1.items()}, latch_top=LATCH_TOP, pawl_top=PAWL_TOP))
print(f"fasteners: {len(parts.FASTENERS)} screws")
bpy.ops.wm.save_as_mainfile(filepath=OUT_BLEND)
print("saved", OUT_BLEND)
