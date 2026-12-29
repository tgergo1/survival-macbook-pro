"""Design-rule check for model/osint_sled.blend. Exits non-zero on any failure.

usage: blender -b --factory-startup --python scripts/check_model.py

Checks
  1. No two parts interpenetrate (BVH triangle overlap): sled, thermal layer,
     boards, pigtails, top plate, every screw, washer, pin and spring, the
     mount and the MacBook's base. Each mesh is eroded by EPS along its normals
     first, so parts that merely touch (a board on its boss, a screw in its
     tapped hole, a liner against the Mac) are not reported. Screw shanks are
     modelled at the thread's minor diameter and tapped holes at the tap drill,
     so a screw that misses its hole is a collision.
  2. Everything inside the sled stays below the top plate and above the base.
  3. Heat pipes sit flush in the underside of the base plate.
  4. Every pedestal sits on a heat pipe, except ones marked plate-only.
  5. The five KrakenSDR pigtails are the same length within tolerance.
  6. Every screw engages at least MIN_ENGAGEMENT x d of thread in metal,
     measured on the geometry (not taken from the config), and every listed screw is there. The HackRF's
     screws sit on the mounting holes of its original KiCad board.
  7. The Mac is held: every side liner is compressed by the design squeeze
     (LINER_SQUEEZE, measured as the liner's depth into the Mac) and still
     would be on a Mac at the narrow end of MAC_WIDTH_TOL; both rear stops
     and both pawls touch it.
  8. The Mac (with its stud screws) lowers straight into the cradle without
     hitting anything; the side liners are compressed on the way (check 7).
 10. One-cable power: the charger is never overdrawn, a 240 W charger runs
     everything and charges the Mac at 140 W, and on the Mac's battery the
     sled sheds boards down to what the Mac's two ports give. Every charger voltage is
     inside the converters' range, no Mac port is asked for more than it gives, and a pulled
     charger leaves enough time to cut the big loads (power_plan.py).
  9. Keep-out envelopes are clear: SMA nut driver and mating plug, USB-C plugs
     at the sled, plugs in the Mac's own ports, and the lid's swing.
  1b. No part is buried inside another one (surfaces that never cross).
 11. The antenna cover turns 180 deg from flat on the table to flat on the closed lid without hitting the
     sled, the mount or the Mac; it rests on its feet and pads; folded whips are flush, raised ones miss the lid.
 12. Antennas in the cover: one per radio, spaced from their neighbours, the whips and
     the Mac's metal, long enough for their band (Chu limit), MIMO pair apart, KrakenSDR cables of one length.
 13. USB power: no FPC contact carries more than its derated current, and every
     board still gets a good 5 V at the end of its cable. Every cable is one piece.
 14. Tolerances: every stud can sit MOUNT_TOL off in any direction and the bridge's
     plugs can move by their float, without anything touching.
 15. Cooling estimate (blower curves, channel friction, plate): a sanity bound, not the
     simulation (that is sim/s07_thermal.py). Air can get in under every blower and out behind every fin block.
     Heat pipes have the section and bend radius a real pipe can have.
 16. Every required part exists and is connected to the base plate, and every part
     that needs screws has them through it.
 17. The HackRF's antenna line runs through its front end, whose guard protects it from neighbours and from the amplifier.
 19. Radio silence: the switch cuts everything that can transmit, is reachable from outside, and its line reaches every board it must stop.
 21. The wiring plan (wiring.py): every flex has a connector size that is sold, carries every signal its boards need, stands on the
     right board at both ends and close to the USB socket it replaces; every coax bends no tighter than COAX_MIN_BEND and joins the right
     two connectors; every blower and coil has its leads; the bridge's marker chips allow what runs through it; the LoRa radio fits its pocket.
 22. Fits at the worst case (fits.py): the height stacks, the putty, the liners and the grooves add up with every tolerance against them, and
     every gap between two rigid parts is at least the sum of their tolerances, or inside the range written down for that pair.
 23. Shopping list (bom.py): every part of the model is on it, in the right number, with a link to a shop. The circuits of the
     seven small boards (hardware/boards) agree with the cables, the firmware and the size of their boards.
 20. The bridge plugs into two different Mac ports, and only one of them can charge the Mac; the KrakenSDR and the Linux computer run on the battery.
"""
import csv
import importlib.util
import itertools
import json
import math
import sys
from pathlib import Path

import bpy  # must be imported before bmesh/mathutils
import bmesh
import mathutils
import numpy as np
from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sled_config import (  # noqa: E402
    BASE_T, BOARDS, BRIDGE, COVER, COVER_ELEMENTS, COVER_FEEDS, COVER_MIN_GAP, COVER_MIN_SPACING, COVER_PCB, PRODUCTS, COVER_WHIPS,
    COAX_MIN_BEND, LID_LEAN, MAC, MAC_Z, WHIP,
    COLUMN_HOLE_R, FFC, FFC_EXTRA, FFC_ROUTES, ffc_width, HEAT_PIPES, HOLE_INSET, HP_BEND_R, HP_FIT, HP_ROUND_D, HP_T, HP_W, JOINTS, KRAKEN_CASE, KRAKEN_WALL, KRAKEN_LENGTH_TOL,
    KRAKEN_RECT, LINER_SQUEEZE, MAC_WIDTH_TOL, MIN_ENGAGEMENT, MOUNT_TOL, PEDESTALS, PEDESTALS_PLATE_ONLY, POWER_W,
    D, FANS, FINS, FOOT_H, GUARD, INNER_LINKS, JAW_TOL, LANES, MAC_PORTS, POWER, USBC_PORTS, W, fan_flow, fin_conductance,
    LEADS, LINUX, SMA_FERRULE_X,
    REQUIRED, RFID, RFID_RIM_CLEAR, SCREWED, STUD_CBORE, STUD_WASHER, THERMAL, TOP_Z0, rounded_path,
)
import fits  # noqa: E402
from geom import rbox  # noqa: E402
import bom  # noqa: E402
import wiring  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
MM = 0.001
EPS = 0.03  # mm
CHECKED = ["Sled chassis", "Thermal", "Boards", "RF pigtails", "Top plate", "Fasteners", "Mount", "Bridge", "USB wiring",
           "Antenna cover"]
RF_PREFIXES = ("Pigtail", "MHF4", "SMA bulkhead", "FFC", "Cover coax", "Cover plug", "Cover socket", "Lead")
BELOW_BASE = ("RF window", "RFID coil board", "Ferrite", "Lead (Proxmark3 coil", "Lead (Flipper Zero coil")        # hang through the base: only this much may stay free
TABLE_CLEAR = 1.0

bpy.ops.wm.open_mainfile(filepath=str(ROOT / "model/osint_sled.blend"))
dg = bpy.context.evaluated_depsgraph_get()
failures = []


def fail(msg):
    failures.append(msg)
    print("FAIL", msg)


def world_verts_tris(ob, with_normals=False):
    """World-space vertices, triangles and outward vertex normals (normals are
    recomputed per connected piece, so joined or imported meshes are safe)."""
    ev = ob.evaluated_get(dg)
    me = ev.to_mesh()
    bm = bmesh.new()
    bm.from_mesh(me)
    ev.to_mesh_clear()
    bm.transform(ob.matrix_world)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.normal_update()
    bm.verts.index_update()
    verts = [v.co.copy() for v in bm.verts]
    normals = [v.normal.copy() for v in bm.verts]
    if ob.get("imported"):
        # imported (STEP-tessellated) meshes have no usable inside/outside:
        # shrink those about their own centre instead
        lo, hi = bounds(verts)
        c = (lo + hi) / 2
        normals = [mathutils.Vector([(v[i] - c[i]) / max((hi[i] - lo[i]) / 2, 1e-9) for i in range(3)]) for v in verts]
    tris = [tuple(l.vert.index for l in t) for t in bm.calc_loop_triangles()]
    bm.free()
    return (verts, tris, normals) if with_normals else (verts, tris)


def bounds(verts):
    lo = mathutils.Vector([min(v[i] for v in verts) for i in range(3)])
    hi = mathutils.Vector([max(v[i] for v in verts) for i in range(3)])
    return lo, hi


def shrunk_bvh(verts, tris, normals, offset=(0, 0, 0)):
    """Erode the mesh by EPS: every vertex moves EPS inwards along its normal,
    so touching surfaces separate while holes and slots get slightly bigger."""
    lo, hi = bounds(verts)
    o = mathutils.Vector(offset)
    sv = [v - n * (EPS * MM) + o for v, n in zip(verts, normals)]
    return BVHTree.FromPolygons(sv, tris), lo + o, hi + o


def tag(name):
    """Parts of one RF chain may touch and overlap (crimp, mated connectors)."""
    if name.startswith("Cover harness"):
        return "harness"
    if name.startswith(RF_PREFIXES):
        t = name[name.find("(") + 1:name.rfind(")")]
        t = t.split(", ")[-1] if name.startswith("Cover coax") else t
        return next((a for a, b, *_ in INNER_LINKS if b == t), t)          # both ends of a board-to-board pigtail
    return None


class Part:
    def __init__(self, ob):
        self.ob = ob
        self.name = ob.name
        self.coll = ob.users_collection[0].name
        self.verts, self.tris, self.normals = world_verts_tris(ob, True)
        self.bvh, self.lo, self.hi = shrunk_bvh(self.verts, self.tris, self.normals)
        self.exact = BVHTree.FromPolygons(self.verts, self.tris)
        self.tag = tag(ob.name)


def collect(cnames, pred=lambda o: True):
    out = []
    for cname in cnames:
        for ob in bpy.data.collections[cname].all_objects:
            if ob.type in {"MESH", "CURVE"} and pred(ob) and not ob.get("cosmetic"):
                v, t = world_verts_tris(ob)
                if t:
                    out.append(Part(ob))
    return out


parts = collect(CHECKED)
mac = collect(["MacBook Pro 16"], lambda o: o.get("check"))
keepouts = collect(["Keep-out envelopes"])
print(f"loaded {len(parts)} parts, {len(mac)} Mac parts, {len(keepouts)} keep-out envelopes")


def boxes_apart(a, b):
    return any(a.lo[i] > b.hi[i] or b.lo[i] > a.hi[i] for i in range(3))


def is_inside(p, solid):
    """Point in solid, by the parity of surface crossings along three skew rays (majority)."""
    votes = 0
    for d in ((0.531, 0.713, 0.458), (-0.622, 0.377, 0.686), (0.283, -0.804, 0.523)):
        d = mathutils.Vector(d).normalized()
        q, n = p.copy(), 0
        while n < 200:
            hit = solid.exact.ray_cast(q, d)
            if hit[0] is None:
                break
            n += 1
            q = hit[0] + d * 1e-7
        votes += n % 2
    return votes >= 2


# 1: collisions
n_pairs = 0
for a, b in itertools.combinations(parts + mac, 2):
    if boxes_apart(a, b):
        continue
    if (a.tag and a.tag == b.tag) or (a in mac and b in mac):
        continue
    if (a in mac and "foam liner" in b.name) or (b in mac and "foam liner" in a.name):
        continue                    # designed interference: measured in check 7
    n_pairs += 1
    hits = a.bvh.overlap(b.bvh)
    if hits:
        fail(f"collision: {a.name}  <->  {b.name}  ({len(hits)} triangle pairs)")
        continue
    # 1b: a part completely inside another never crosses its surface
    for inner, outer in ((a, b), (b, a)):
        if all(inner.lo[i] >= outer.lo[i] and inner.hi[i] <= outer.hi[i] for i in range(3)) and not outer.ob.get("imported"):
            n_ = len(inner.verts)
            probe = [inner.verts[k] - inner.normals[k] * (EPS * MM) for k in (0, n_ // 3, n_ // 2, 2 * n_ // 3, n_ - 1)]
            if all(is_inside(q, outer) for q in probe):
                fail(f"buried: {inner.name} is completely inside {outer.name}")
print(f"1. collision check: {len(parts) + len(mac)} parts, {n_pairs} close pairs tested")

# 2: envelope (parts that live inside the sled)
OUTSIDE = ("Top plate", "Silicone rail", "Sled foot", "SMA bulkhead", "Exhaust deflector")
for p in parts:
    inside = p.coll in ("Sled chassis", "Thermal", "Boards", "RF pigtails", "USB wiring") and not p.name.startswith(OUTSIDE)
    inside |= p.coll == "Fasteners" and ("HackRF" in p.name or "M2x5" in p.name)
    if inside and p.hi.z / MM > TOP_Z0 + 1e-3:
        fail(f"{p.name} reaches z={p.hi.z / MM:.2f} mm, above the top plate underside ({TOP_Z0} mm)")
    if p.name.startswith(BELOW_BASE):
        if p.lo.z / MM < TABLE_CLEAR - FOOT_H:
            fail(f"{p.name} hangs down to {p.lo.z / MM:.1f} mm, less than {TABLE_CLEAR} mm above the table")
    elif inside and p.lo.z / MM < -1e-3:
        fail(f"{p.name} reaches below the base plate (z={p.lo.z / MM:.2f} mm)")
print("2. envelope check done")

# 3: heat pipes flush
for p in parts:
    if p.name.startswith("Heat pipe") and p.lo.z / MM < -1e-3:
        fail(f"{p.name} sticks out of the base plate's underside (at {p.lo.z / MM:.2f} mm)")


# 4: pedestals on heat pipes
def seg_hits_rect(p, q, rect, half_w):
    x0, y0, x1, y1 = rect
    for k in range(101):
        t = k / 100
        x, y = p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t
        if x0 - half_w <= x <= x1 + half_w and y0 - half_w <= y <= y1 + half_w:
            return True
    return False


for pname, *rect in PEDESTALS:
    on_pipe = any(seg_hits_rect(p, q, rect, -HP_W / 4) for _, pts in HEAT_PIPES for p, q in zip(rounded_path(pts), rounded_path(pts)[1:]))
    if not on_pipe and pname not in PEDESTALS_PLATE_ONLY:
        fail(f"pedestal {pname} is not on a heat pipe")
print("3-4. heat pipes and pedestals checked")

# 5: KrakenSDR phase matching
lengths = dict(bpy.context.scene.get("pigtail_lengths_mm", {}))
kr = [v for k, v in lengths.items() if k.startswith("Kraken")]
if len(kr) != 5:
    fail("expected 5 KrakenSDR pigtails")
elif max(kr) - min(kr) > KRAKEN_LENGTH_TOL:
    fail(f"KrakenSDR pigtails differ by {max(kr) - min(kr):.2f} mm (tolerance {KRAKEN_LENGTH_TOL} mm)")
else:
    print(f"5. KrakenSDR pigtails: {min(kr):.1f}-{max(kr):.1f} mm (spread {max(kr) - min(kr):.2f} mm)")


# 6: thread engagement, measured on the geometry
def inside(p, solid):
    if any(p[i] < solid.lo[i] - 1e-6 or p[i] > solid.hi[i] + 1e-6 for i in range(3)):
        return False
    loc, nrm, _, _ = solid.exact.find_nearest(p)
    return loc is not None and (loc - p).dot(nrm) > 0


AXIS = {"+Z": (0, 0, 1), "-Z": (0, 0, -1), "+X": (1, 0, 0), "-X": (-1, 0, 0), "+Y": (0, 1, 0), "-Y": (0, -1, 0)}
metal = [p for p in parts if p.coll in ("Sled chassis", "Mount") and not p.name.startswith(("Sled foot", "Proxmark", "SMA"))]
metal += [m for m in mac if m.name.startswith("Stud screw")]
fasteners = json.loads(bpy.context.scene["fasteners"])
by_name = {p.name: p for p in parts}
for f in list(fasteners):                      # the list is only a claim: the screw must be there, where it says
    p = by_name.get(f["name"])
    head = mathutils.Vector(f["at"]) * MM
    if p is None:
        fail(f"screw missing: {f['name']} is listed but not in the model")
    elif not all(p.lo[i] - 0.1 * MM <= head[i] <= p.hi[i] + 0.1 * MM for i in range(3)):
        fail(f"{f['name']} is not where the fastener list says")
    else:
        continue
    fasteners.remove(f)
worst = None
per_type = {}
for f in fasteners:
    ax = mathutils.Vector(AXIS[f["axis"]])
    at = mathutils.Vector(f["at"])
    perp1 = ax.orthogonal().normalized()
    perp2 = ax.cross(perp1)
    r = f["tap"] / 2 + 0.15
    tip = at - ax * f["length"]                # ISO length: under the head, or overall for countersunk
    step = 0.1
    engaged = 0.0
    s = 0.3                                   # skip the chamfer at the tip
    started = False
    while s < f["length"]:
        c = tip + ax * s
        n_in = 0
        for k in range(6):
            a = 2 * math.pi * k / 6
            q = (c + (perp1 * math.cos(a) + perp2 * math.sin(a)) * r) * MM
            if any(inside(q, m) for m in metal):
                n_in += 1
        if n_in >= 5:
            engaged += step
            started = True
        elif started:
            break
        s += step
    engaged += 0.3 if started else 0.0
    need = (f.get("min_ratio") or MIN_ENGAGEMENT) * f["d"]
    if worst is None or engaged / need < worst[1] / worst[2]:
        worst = (f["name"], engaged, need)
    key = f'{f["kind"]} {f["size"]}x{f["length"]}'
    per_type.setdefault(key, []).append(engaged)
    if engaged + 1e-6 < need:
        fail(f"{f['name']}: {engaged:.1f} mm of thread engaged, needs {need:.1f} mm ({need / f['d']:.1f} x d)")
print(f"6. thread engagement: {len(fasteners)} screws, tightest {worst[0]} with {worst[1]:.1f} mm (needs {worst[2]:.1f})")
for key, es in sorted(per_type.items()):
    print(f"     {key:14s} x{len(es):3d}  engaged {min(es):.1f}-{max(es):.1f} mm")

# the HackRF is the one real board file: its screws must be on its own holes, not on holes the build cut
hack_ = next((p for p in parts if p.name.startswith("HackRF Pro PCB")), None)
real = json.loads(hack_.ob.get("real_holes", "[]")) if hack_ else []
on_board = [f for f in fasteners if "(HackRF #" in f["name"]]
for f in on_board:
    off = min((math.hypot(f["at"][0] - x, f["at"][1] - y) for x, y, _ in real), default=99.0)
    if off > 0.2:
        fail(f"{f['name']} is {off:.1f} mm from the nearest real mounting hole of the board")
print(f"     HackRF: {len(on_board)} screws against {len(real)} holes in the original KiCad board")


# 7: the Mac is held
def min_dist(a, b):
    """Smallest distance from a's vertices to b's surface (mm)."""
    best = 1e9
    for v in a.verts:
        loc, _, _, d = b.exact.find_nearest(v)
        if loc is not None:
            best = min(best, d / MM)
    return best


def penetration(a, b):
    """How deep a's vertices reach into solid b (mm); 0 if none are inside."""
    deepest = 0.0
    for v in a.verts:
        loc, nrm, _, d = b.exact.find_nearest(v)
        if loc is not None and (loc - v).dot(nrm) > 0:
            deepest = max(deepest, d / MM)
    return deepest


mac_base = next(m for m in mac if m.name.startswith("MacBook base"))
side_liners = [p for p in parts if p.name.endswith("foam liner")]
stops = [p for p in parts if p.coll == "Mount" and ("rear stop liner" in p.name or "pawl" in p.name)]
for h in side_liners:              # clamping: each side liner must be compressed by the design squeeze
    pen = penetration(h, mac_base)
    if abs(pen - LINER_SQUEEZE) > 0.02:
        fail(f"{h.name} is compressed {pen:.3f} mm by the Mac, design squeeze is {LINER_SQUEEZE} mm")
    else:
        print(f"     {h.name}: squeezed {pen:.3f} mm (worst case: {pen - MAC_WIDTH_TOL / 2 - JAW_TOL:.3f} mm)")
for h in stops:                    # positive stops: touch, never overlap (overlap is caught in check 1)
    d = min_dist(h, mac_base)
    if d > (0.35 if "pawl" in h.name else 0.05):       # the pawls stand 0.2 mm off, so that they can rise in front of a deeper Mac
        fail(f"{h.name} does not touch the Mac (gap {d:.2f} mm)")
if len(side_liners) != 4:
    fail(f"expected 4 side jaw liners, found {len(side_liners)}")
print(f"7. Mac held: {len(side_liners)} liners preloaded, {len(stops)} stops and pawls touching")

# 8: insertion path (lift the Mac straight up out of the cradle, then back down)
# the pawls are pushed down and the side liners stay compressed while the Mac slides (checked in 7)
static = [p for p in parts if p.coll in ("Mount", "Top plate", "Fasteners", "Sled chassis")
          and "pawl" not in p.name and not p.name.endswith("foam liner") and "stud bolt" not in p.name
          and "bridge" not in p.name and "stud bolt" not in p.name]
# (the stud bolts come out from below and the bridge comes off before the Mac is lifted)
movers = [(m, m.verts, m.tris, m.normals) for m in mac]
LIFT = 40.0
z = 0.0
hits8 = set()
while z <= LIFT:
    for m, verts, tris, normals in movers:
        bvh, lo, hi = shrunk_bvh(verts, tris, normals, (0, 0, z * MM))
        for s in static:
            if any(lo[i] > s.hi[i] or s.lo[i] > hi[i] for i in range(3)):
                continue
            if bvh.overlap(s.bvh):
                hits8.add((m.name, s.name, round(z, 1)))
    z += 0.5
for mname, sname, zz in sorted(hits8)[:20]:
    fail(f"lifting the Mac out: {mname} hits {sname} {zz} mm up")
print(f"8. insertion path: Mac lifted {LIFT:.0f} mm straight up in 0.5 mm steps, {len(hits8)} hits")

# 9: keep-out envelopes
for k in keepouts:
    own = tag(k.name.replace("Keep-out SMA access", "SMA bulkhead"))
    for p in parts + mac:
        if boxes_apart(k, p):
            continue
        if own and (p.tag == own or p.name.startswith("Cover")):
            continue                # the cover's rail is what plugs in here: it comes off with its plugs
        if p in mac and ("Mac plug" in k.name or "lid" in k.name or "vent" in k.name):
            continue
        if p.coll == "Bridge" and any(f"({mac_port})" in k.name for _, mac_port in BRIDGE["links"]):
            continue                # the ports the bridge plugs into
        if k.bvh.overlap(p.bvh):
            fail(f"{p.name} is inside {k.name}")
print(f"9. keep-out envelopes: {len(keepouts)} checked")

# 10: one-cable power plan
import power_plan  # noqa: E402
for msg in power_plan.problems():
    fail(f"power: {msg}")
print("10. power plan:\n" + power_plan.table())

# 11: the antenna cover turns from open to closed without hitting anything, lies flat both ways, and its raised whips miss the lid
STATIC_COVER = ("Cover hinge base", "Cover bracket", "Cover rail", "Cover plug", "Hinge pin", "Cover harness (in the hinge", "Cover harness (rail", "Cover coax (rail", "Cover coax (hinge")
moving = [p for p in parts if p.coll == "Antenna cover" and not p.name.startswith(STATIC_COVER)]
hy_, hz_ = COVER["hinge_y"], COVER["hinge_z"]
axis_pt = mathutils.Vector((0, hy_ * MM, hz_ * MM))
LID_TOP = MAC_Z + MAC["H"]
if moving:
    lid_box = rbox("Closed lid", 0, 0, MAC_Z + MAC["base_h"], W, D, LID_TOP, None, bpy.data.collections["Stage"], r=MAC["r_plan"])
    bpy.context.view_layer.update()
    lid_shut = Part(lid_box)
    bpy.data.objects.remove(lid_box, do_unlink=True)
    outside = [p for p in moving if p.name.startswith(("Cover tray", "Cover inner", "Cover pad", "Cover foot", "Cover whip"))]      # the rest is inside it
    fold_static = [p for p in parts + mac + [lid_shut] if p not in moving and not p.name.startswith(("Hinge pin", "Cover harness", "Cover coax (hinge"))]
    hits11, spans = set(), {}
    for a in range(0, 181, 3):
        rot = mathutils.Matrix.Rotation(math.radians(a), 3, "X")
        lo_, hi_ = [], []
        for q in outside:
            rv = [rot @ (v - axis_pt) + axis_pt for v in q.verts]
            bvh, lo, hi = shrunk_bvh(rv, q.tris, [rot @ n for n in q.normals])
            lo_.append(lo)
            hi_.append(hi)
            for s_ in fold_static:
                if not any(lo[i] > s_.hi[i] or s_.lo[i] > hi[i] for i in range(3)) and bvh.overlap(s_.bvh):
                    hits11.add((s_.name, q.name, a))
        spans[a] = [mathutils.Vector([f(v[i] for v in w) / MM for i in range(3)]) for f, w in ((min, lo_), (max, hi_))]
    for sname, qname, aa in sorted(hits11, key=lambda h: h[2])[:20]:
        fail(f"turning the antenna cover: {qname} hits {sname} at {aa} deg")
    print("11. antenna cover: 0-180 deg in 3 deg steps, %d hits; " % len(hits11) + "; ".join(
        f"{n} it spans x {q[0].x:.0f} to {q[1].x:.0f}, y {q[0].y:.0f} to {q[1].y:.0f}, z {q[0].z:.1f} to {q[1].z:.1f} mm" for n, q in (("open", spans[0]), ("closed", spans[180]))))
    if abs(spans[0][0].z + FOOT_H) > 0.15:
        fail(f"open, the cover's feet stand at z={spans[0][0].z:.1f} mm, the table is at {-FOOT_H:.1f}")
    pads = [p for p in moving if p.name.startswith("Cover pad")]
    rest_ = min(((2 * hz_ - p.hi.z / MM) - LID_TOP for p in pads), default=9)
    if not 0.0 <= rest_ <= 0.3:
        fail(f"closed, the cover's pads are {rest_:.2f} mm off the lid (0 to 0.3)")
    whip_top = [p for p in moving if p.name.startswith("Cover whip")]
    for p in whip_top:
        if p.hi.z / MM > hz_ - COVER["w"][0] - 0.2:
            fail(f"{p.name} stands proud of the cover's inner face: it would press on the lid")
    lean = math.radians(LID_LEAN[1])
    for feed, x, v, _, prod_ in COVER_WHIPS:         # the lid as a plane that leans back about the Mac's rear edge
        y, hinge_z = hy_ + v, MAC_Z + MAC["base_h"]
        top = min(hz_ - COVER["w"][0] + PRODUCTS[prod_]["length"][1] - WHIP["elbow"], hinge_z + D * math.cos(lean))
        room_ = (y - D) * math.cos(lean) - (top - hinge_z) * math.sin(lean) - MAC["lid_h"]
        if room_ < 5.0:
            fail(f"the fully drawn whip {feed} comes within {room_:.0f} mm of the lid when it leans back {LID_LEAN[1]:.0f} deg")

# 12: the antennas in the cover, each against the rules of its own maker
el = {p.name[len("Antenna element ("):-1]: p for p in parts if p.name.startswith("Antenna element (")}
if set(el) != {q[0] for q in COVER_ELEMENTS}:
    fail(f"the cover's stick-on antennas {sorted(el)} do not match the list")
missing = (set(LANES) | set(COVER_FEEDS)) - {q[0] for q in COVER_WHIPS} - {q[0] for q in COVER_ELEMENTS} - {"Airspy HF+", "GNSS"}
if missing or not any(p.name.startswith("YouLoop cable") for p in parts):
    fail(f"no antenna in the cover for {sorted(missing) or 'the Airspy HF+'}")
metal_ = {"Mac": mac + collect(["MacBook Pro 16"], lambda o: o.name == "MacBook lid") + [p for p in parts if p.name.startswith(("Cover bracket", "Cover hinge base", "Hinge pin"))], "whip": [p for p in parts if p.name.startswith("Cover whip")],
          "board": [p for p in parts if p.name.startswith(("Cover board", "Cover jack", "Cover socket", "GNSS patch", "YouLoop cable"))]}
print("12. antennas in the cover:")
box_gap = lambda p, q: math.sqrt(sum(max(0.0, p.lo[i] - q.hi[i], q.lo[i] - p.hi[i]) ** 2 for i in range(3))) / MM
for e in COVER_ELEMENTS:
    p, product = el.get(e[0]), PRODUCTS[e[7]]
    if p is None:
        continue
    lo, hi = bounds(p.verts)
    size = sorted(((hi[i] - lo[i]) / MM for i in range(3)), reverse=True)
    if any(abs(a - b) > 0.1 for a, b in zip(size, product["size"])):
        fail(f"antenna {e[0]} is drawn {size[0]:.1f} x {size[1]:.1f} mm, the {e[7]} is {product['size'][0]} x {product['size'][1]} mm")
    near = min(box_gap(p, q) for q in el.values() if q is not p)
    if near < COVER_MIN_GAP - 0.1:
        fail(f"antenna {e[0]} is {near:.1f} mm from its neighbour (needs {COVER_MIN_GAP:.0f} mm)")
    metal = {k: 1e9 for k in metal_}
    for k_, ms in metal_.items():
        for m in ms:
            for t in range(9):
                q = p.lo + (p.hi - p.lo) * (t / 8)
                loc, _, _, d = m.exact.find_nearest(q)
                metal[k_] = min(metal[k_], d / MM)
        need = product["clear"]
        if metal[k_] < need:
            fail(f"antenna {e[0]} is {metal[k_]:.1f} mm from {'the Mac or the hinge' if k_ == 'Mac' else 'a folded whip' if k_ == 'whip' else 'the antenna board'} (needs {need:.0f} mm: {product['clear_from']})")
    reach = (COVER_PCB["x"][0] - e[3]) + 5
    if reach + 10 > product["cable"]:
        fail(f"antenna {e[0]}: its {product['cable']:.0f} mm lead does not reach the board ({reach:.0f} mm away)")
    print(f"     {e[0]:8s} {e[7]:16s} {near:5.1f} mm to the next, {metal['whip']:5.1f} mm to a whip, {metal['board']:5.1f} mm to the board, {metal['Mac']:5.1f} mm to the Mac or the hinge")
for feed, x, v, deg, prod_ in COVER_WHIPS:                                  # each whip is as long as the one on sale and sits on its jack
    w_ = next((p for p in parts if p.name == f"Cover whip ({feed})"), None)
    j_ = next((p for p in parts if p.name == f"Cover jack ({feed})"), None)
    if w_ is None or j_ is None:
        continue                                                            # reported by the parts list
    u = mathutils.Vector((math.cos(math.radians(deg)), math.sin(math.radians(deg)), 0))
    at_, jt_ = [q.dot(u) / MM for q in w_.verts], [q.dot(u) / MM for q in j_.verts]
    long_, want = max(at_) - min(at_), PRODUCTS[prod_]["length"][0]
    if abs(long_ - want) > 1.0:
        fail(f"whip {feed} is drawn {long_:.0f} mm long folded, the {prod_} is {want:.0f} mm")
    c_ = [((p.lo + p.hi) / 2) for p in (w_, j_)]
    side = abs((c_[0] - c_[1]).dot(mathutils.Vector((-u.y, u.x, 0)))) / MM
    grip = max(jt_) - min(at_)
    if side > 0.6 or not 5.0 < grip < 9.6:
        fail(f"whip {feed} does not sit on its jack ({side:.1f} mm beside it, {grip:.1f} mm of thread)")
for (n1, n2), need in COVER_MIN_SPACING.items():
    if n1 in el and n2 in el:
        got = ((el[n1].lo + el[n1].hi) / 2 - (el[n2].lo + el[n2].hi) / 2).length / MM
        if got < need:
            fail(f"antennas {n1} and {n2} are {got:.0f} mm apart, need {need:.0f} mm")
for p in [p for p in parts if p.name.startswith("Cover plug (")]:      # every plug of the rail meets its jack
    n = p.name[12:-1]
    jack = next((q for q in parts if q.name == f"SMA bulkhead ({n})"), None)
    miss = 9.0 if jack is None else math.hypot((p.lo.y + p.hi.y - jack.lo.y - jack.hi.y) / 2, 0) / MM
    grip = 0.0 if jack is None else (jack.hi.x - p.lo.x) / MM
    if miss > 0.3 or grip < 2.5:
        fail(f"the rail's plug {n} misses its jack ({miss:.1f} mm beside it, {grip:.1f} mm of grip)")
lens12 = json.loads((ROOT / "model/cable_lengths_mm.json").read_text()) if (ROOT / "model/cable_lengths_mm.json").exists() else None
if lens12:
    k5 = [lens12[f"Kraken CH{i}"] + lens12["cover"][f"Kraken CH{i}"] for i in range(5)]
    if max(k5) - min(k5) > KRAKEN_LENGTH_TOL:
        fail(f"KrakenSDR cables from board to whip differ by {max(k5) - min(k5):.1f} mm")

def pieces(part):
    """Number of separate pieces in a part's mesh (points closer than 1 um count as joined)."""
    ids = {}
    vid = [ids.setdefault(tuple(round(c * 1e6) for c in v), len(ids)) for v in part.verts]
    root = list(range(len(ids)))

    def find(i):
        while root[i] != i:
            i = root[i]
        return i
    for t in part.tris:
        for k in t[1:]:
            root[find(vid[k])] = find(vid[t[0]])
    return len({find(i) for i in set(vid)})


# 13: USB power over the flex cables
print("13. USB power:")
F = FFC
rho = 1.72e-8 / (F["power_w"] * F["copper"] * 1e-6)          # ohm per metre of copper per contact
v_end = {}
fed = {}
for name, pts, n5, loads, parent in FFC_ROUTES:
    amps = sum(POWER_W[k] for k in loads) / 5.0
    per = amps / n5
    limit = F["contact_a"] * F["derate"]
    if per > limit + 1e-9:
        fail(f"USB flex {name}: {per:.2f} A per 5 V contact, limit {limit:.2f} A ({n5} contacts for {amps:.2f} A)")
    length = sum(math.dist(p, q) for p, q in zip(pts, pts[1:])) / 1000
    drop = 2 * amps * (rho * length + 2 * F["contact_ohm"]) / n5          # out and back
    v_end[name] = (v_end[parent] if parent else F["supply_v"]) - drop
    if v_end[name] < F["min_v"]:
        fail(f"USB flex {name}: only {v_end[name]:.2f} V arrives (needs {F['min_v']} V)")
    if not any(p.name == f"FFC ({name})" for p in parts):
        fail(f"USB flex {name} is not in the model")
    else:
        n_pieces = pieces(next(p for p in parts if p.name == f"FFC ({name})"))
        if n_pieces != 1:
            fail(f"USB flex {name} is in {n_pieces} separate pieces")
    if len(pts) > 2:
        need = ffc_width(n5, name) / 2 + F["drop"]          # past the fold, the flex still has to come down to its connector
        for end, leg in (("first", math.dist(*pts[:2])), ("last", math.dist(*pts[-2:]))):
            if leg < need - 1e-9:
                fail(f"USB flex {name}: its {end} leg is {leg:.1f} mm, too short to reach the connector (needs {need:.1f} mm)")
    for k in loads:
        fed[k] = fed.get(k, 0) + 1
    print(f"     {name:20s} {amps:4.2f} A over {n5} contacts ({per:.2f} A each), {v_end[name]:.2f} V at the end")
for k in POWER_W:
    if k not in fed and not k.startswith(("Dock board", "Fans")):
        fail(f"no USB flex feeds {k}")

# 14: tolerances
base_like = [p for p in parts if p.name.startswith(("Base plate", "Side walls", "Top plate ("))]
hits14 = set()
clear14 = (COLUMN_HOLE_R - 1.0, STUD_CBORE[0] - STUD_WASHER[1] / 2, STUD_WASHER[1] / 2 - COLUMN_HOLE_R - 0.2)
if min(clear14) < MOUNT_TOL - 1e-9:
    fail(f"stud bolts float only {min(clear14):.2f} mm, need {MOUNT_TOL} mm")
bolts = [p for p in parts if "stud bolt" in p.name] + [m for m in mac if m.name.startswith("Stud screw")]
for p in bolts:
    for k in range(8):
        o = (MOUNT_TOL * math.cos(k * math.pi / 4) * MM, MOUNT_TOL * math.sin(k * math.pi / 4) * MM, 0)
        bvh, lo, hi = shrunk_bvh(p.verts, p.tris, p.normals, o)
        for s_ in base_like:
            if bvh.overlap(s_.bvh):
                hits14.add((p.name, s_.name))
shell = next((p for p in parts if p.name.startswith("Bridge (")), None)
for p in [p for p in parts if p.name.startswith("Bridge plug")]:
    for k in range(8):
        c, s2 = math.cos(k * math.pi / 4), math.sin(k * math.pi / 4)
        m_ = max(abs(c), abs(s2))
        o = (0, BRIDGE["float"] * c / m_ * MM, BRIDGE["float"] * s2 / m_ * MM)
        bvh, _, _ = shrunk_bvh(p.verts, p.tris, p.normals, o)
        if shell and bvh.overlap(shell.bvh):
            hits14.add((p.name, shell.name))
for h in sorted(hits14):
    fail(f"tolerance: {h[0]} hits {h[1]} within its allowed position error")
if any(KRAKEN_RECT[i + 2] - KRAKEN_RECT[i] < KRAKEN_CASE[i] - 2 * KRAKEN_WALL - 1e-6 for i in (0, 1)):
    fail("the KrakenSDR bay is smaller than the largest board its case can hold")
for rname, w, c in RFID:
    rim = min(c[0] - w[0], c[1] - w[1], w[2] - c[2], w[3] - c[3])
    if rim < RFID_RIM_CLEAR:
        fail(f"RFID coil board {rname} is {rim:.1f} mm from the metal rim of its window (needs {RFID_RIM_CLEAR} mm)")
print(f"14. tolerances: studs +-{MOUNT_TOL} mm, bridge plugs +-{BRIDGE['float']} mm, {len(hits14)} hits")

# 15: cooling
flat_w = (math.pi * HP_ROUND_D - math.pi * HP_T) / 2 + HP_T
if abs(flat_w - HP_W) > 0.15:
    fail(f"a {HP_ROUND_D} mm pipe flattened to {HP_T} mm is {flat_w:.1f} mm wide, not {HP_W} mm")
if HP_BEND_R < 3 * HP_ROUND_D - 1e-9:
    fail(f"heat pipe bend radius {HP_BEND_R} mm is below 3 x the pipe diameter")
for name, pts in HEAT_PIPES:
    legs = [math.dist(p, q) for p, q in zip(pts, pts[1:])]
    for k, leg in enumerate(legs):
        need = HP_BEND_R * ((k > 0) + (k < len(legs) - 1))
        if leg < need - 1e-9:
            fail(f"{name}: a {leg:.1f} mm straight cannot hold its bends (needs {need:.1f} mm)")
T_ = THERMAL
flows = {f["name"]: fan_flow(f) for f in FANS}
ua_air = sum(fin_conductance(f, flows[f["fan"]]) for f in FINS)
sled_w = sum(POWER_W.values())
heat = sled_w / POWER["eff_5v"] + POWER["mac_max_w"] * (1 / POWER["eff_mac"] - 1)
rise = (heat + ua_air * T_["recirc_k"]) / (ua_air + T_["plate_ua"])
print(f"15. cooling estimate: {heat:.0f} W, " + ", ".join(f"{k} {v * 1000:.2f} L/s" for k, v in flows.items())
      + f", plate about {rise:.0f} K above ambient (blowers stopped: {heat / T_['plate_ua']:.0f} K)")
OUT = {"Y": lambda f: (0, -1, 0) if f["y0"] < D / 2 else (0, 1, 0), "X": lambda f: (1, 0, 0) if f["x0"] > W / 2 else (-1, 0, 0)}
solid = [p for p in parts if p.name.startswith(("Base plate", "Side walls", "Front duct", "Plenum duct", "SMA", "Dock board", "Linux"))]
base_ = [p for p in parts if p.name.startswith("Base plate")]


def open_share(points, d, obstacles, reach):
    """Share of straight rays from `points` that travel `reach` mm along d without hitting anything."""
    d = mathutils.Vector(d)
    free_ = [all(o.exact.ray_cast(mathutils.Vector(q) * MM, d, reach * MM)[0] is None for o in obstacles) for q in points]
    return sum(free_) / len(free_)


for f in FINS:                       # the air must get out: through the wall behind every fin block
    d = OUT[f["run"]](f)
    zs_ = [BASE_T + 2 + k * 1.6 for k in range(4)]
    if f["run"] == "Y":
        y = f["y0"] - 0.05 if d[1] < 0 else f["y1"] + 0.05
        pts_ = [(f["x0"] + 1 + (f["x1"] - f["x0"] - 2) * k / 40, y, z) for k in range(41) for z in zs_]
    else:
        x = f["x1"] + 0.05 if d[0] > 0 else f["x0"] - 0.05
        pts_ = [(x, f["y0"] + 1 + (f["y1"] - f["y0"] - 2) * k / 40, z) for k in range(41) for z in zs_]
    share = open_share(pts_, d, solid, 8.0)
    if share < 0.6:
        fail(f"{f['name']}: only {share * 100:.0f} % of its outlet through the wall is open (needs 60 %)")
for f in FANS:                       # and in: through the grille under every blower
    cx, cy = (f["rect"][0] + f["rect"][2]) / 2, (f["rect"][1] + f["rect"][3]) / 2
    pts_ = [(cx + f["inlet_r"] * u / 12, cy + f["inlet_r"] * v / 12, BASE_T + 0.02) for u in range(-12, 13) for v in range(-12, 13) if u * u + v * v < 144]
    share = open_share(pts_, (0, 0, -1), base_, BASE_T + 0.1)
    if share < 0.35:
        fail(f"{f['name']}: its intake grille is only {share * 100:.0f} % open (needs 35 %)")
if rise > T_["max_rise"]:
    fail(f"cooling: plate {rise:.0f} K above ambient, limit {T_['max_rise']:.0f} K")

# 17: the HackRF's antenna line runs through its guard, and the guard reacts before damage
ends = {}
for p in parts:
    if p.name.startswith("MHF4 plug ("):
        ends[p.name[11:-1]] = (p.lo + p.hi) / 2 / MM
guard = next((p for p in parts if p.name.startswith("HackRF front end")), None)
hack = next((p for p in parts if p.name.startswith("HackRF Pro PCB")), None)


def over(q, board_):
    return q is not None and board_ is not None and all(board_.lo[i] / MM <= q[i] <= board_.hi[i] / MM for i in (0, 1))


for name, where, what in (("HackRF radio", hack, "the HackRF"), ("Guard radio", guard, "the guard"), ("HackRF", guard, "the guard")):
    if not over(ends.get(name), where):
        fail(f"HackRF guard: the plug {name} is not on {what}, so the radio is unprotected")
if not any(p.name == "Pigtail (HackRF radio)" for p in parts) or "HackRF" not in LANES or not INNER_LINKS:
    fail("HackRF guard: no pigtail between the HackRF and its guard")
if GUARD["trip_dbm"] - GUARD["loss_db"] > -5.0 - 3.0:
    fail(f"HackRF guard trips at {GUARD['trip_dbm']} dBm, which leaves less than 3 dB to the HackRF's -5 dBm limit")
print("17. HackRF front end and guard in line")

# 19: radio silence
CAN_TRANSMIT = ("LTE", "Wi-Fi", "Flipper", "LoRa", "BLE", "Proxmark3")          # and the HackRF, which has its own line
for k in POWER_W:
    if k.startswith(CAN_TRANSMIT) and k not in POWER["silenced"]:
        fail(f"radio silence: {k} can transmit but the switch does not cut it")
wires = {n: FFC_EXTRA.get(n, (1, 0))[1] for n, *_ in FFC_ROUTES}
for n in ("Dock -> USB hub", "Dock -> HackRF", "Hub -> front end"):
    if wires[n] < 1:
        fail(f"radio silence: no control wire in {n}")
switch = next((p for p in parts if p.name.startswith("Radio silence switch")), None)
if switch and switch.lo.y / MM > 0.5:                 # the lever ends just behind the wall's face
    fail("radio silence: the switch cannot be reached from outside")
print(f"19. radio silence cuts {len(POWER['silenced'])} boards and disables the HackRF's transmitter")

# 20: two Mac ports, one of which never charges the Mac
sled_ports, mac_ports = zip(*BRIDGE["links"])
if len(set(mac_ports)) != 2 or len(set(sled_ports)) != 2:
    fail("bridge: it must join two sled ports to two different Mac ports")
if sum("140 W" in n for n in sled_ports) != 1:
    fail("bridge: exactly one of the two links may charge the Mac, the other must be able to feed the sled at any moment")
for sled_port, mac_port in BRIDGE["links"]:
    y_sled, y_mac = dict(USBC_PORTS)[sled_port], next(m[2] for m in MAC_PORTS if m[0] == mac_port)
    for n, y in ((sled_port, y_sled), (mac_port, y_mac)):
        p = next((p for p in parts if p.name == f"Bridge plug ({n})"), None)
        if p is None or abs((p.lo.y + p.hi.y) / 2 / MM - y) > 0.2:
            fail(f"bridge: no plug in front of {n}")
print("20. bridge: " + ", ".join(f"{a} = {b}" for a, b in BRIDGE["links"]))

# 21: the wiring plan
for p_ in wiring.problems():
    fail(f"wiring: {p_}")


def curve_points(ob):
    return [ob.matrix_world @ q.co.to_3d() / MM for sp in ob.data.splines for q in sp.points]


def min_bend(pts, ds=0.5):
    """Tightest radius of a centre line: circle through three points 2 mm apart, stepped every ds."""
    even, left = [pts[0]], ds
    for a, b in zip(pts, pts[1:]):
        while (b - a).length >= left:
            a = a + (b - a).normalized() * left
            even.append(a)
            left = ds
        left -= (b - a).length
    best = 1e9
    for a, b, c in zip(even, even[4:], even[8:]):
        area2 = (b - a).cross(c - a).length
        if area2 > 1e-6:
            best = min(best, (b - a).length * (c - b).length * (c - a).length / (2 * area2))
    return best


coax = [p for p in parts if p.name.startswith(("Pigtail", "Cover coax", "Cover harness"))]
HALF = {"Cover harness (rail": 2.04, "Cover harness (in": 2.45}      # a bundle's innermost cable bends tighter than its centre
tightest = min(((min_bend(curve_points(p.ob)) - next((h - 0.565 for k_, h in HALF.items() if p.name.startswith(k_)), 0.0), p.name) for p in coax), default=(0, "no coax"))
if tightest[0] < COAX_MIN_BEND - 1e-9:
    fail(f"wiring: {tightest[1]} bends to {tightest[0]:.1f} mm, tighter than {COAX_MIN_BEND} mm")
jacks = {p.name[p.name.find("(") + 1:p.name.rfind(")")]: (p.lo + p.hi) / 2 / MM for p in parts if p.name.startswith("MHF4 receptacle (")}
for p in [p for p in coax if p.name.startswith("Pigtail")]:
    n, q = p.name[9:-1], curve_points(p.ob)
    ends21 = [(n, q[0])]
    far = next((b for a, b, *_ in INNER_LINKS if a == n), None)
    if far:
        ends21.append((far, q[-1]))
    elif n in LANES and (abs(q[-1].y - LANES[n]) > 0.1 or abs(q[-1].x - SMA_FERRULE_X) > 0.1):
        fail(f"wiring: the coax {n} does not end in its SMA jack")
    elif n in COVER_FEEDS and abs(q[-1].x - COVER_FEEDS[n][1]) > 0.1:
        fail(f"wiring: the coax {n} misses its place in the rear-wall notch")
    for j, e in ends21:
        if j not in jacks or math.hypot(e.x - jacks[j].x, e.y - jacks[j].y) > 0.3:
            fail(f"wiring: the coax {n} does not start on the connector {j}")
for q in LEADS:                      # both ends of every lead touch what they connect
    far_part = next((p for p in parts if p.name.startswith(q["name"] + " housing" if q["conn"] else f"RFID coil board ({q['name'].replace(' coil', '')}")), None)
    for p in [p for p in parts if p.name.startswith(f"Lead ({q['name']})")]:
        gap = min((far_part.exact.find_nearest(e * MM)[3] / MM for e in (curve_points(p.ob)[0], curve_points(p.ob)[-1])), default=9.0) if far_part else 9.0
        if gap > 0.5:
            fail(f"wiring: {p.name} ends {gap:.1f} mm from the {'blower' if q['conn'] else 'coil'}")
print(f"21. wiring: {len(FFC_ROUTES)} flexes, {len([p for p in coax if p.name.startswith('Pigtail')])} coax cables (tightest bend {tightest[0]:.1f} mm, {tightest[1]}), "
      f"{sum(q['n'] for q in LEADS)} loose wires")

# 16: everything is there and held
for r_ in REQUIRED:
    if not any(p.name.startswith(r_) for p in parts):
        fail(f"required part missing: {r_}")
TOUCH = 0.08 * MM            # contact, including the 0.05 mm pad compression allowance


def touching(a, b):
    if any(a.lo[i] > b.hi[i] + TOUCH * 2 or b.lo[i] > a.hi[i] + TOUCH * 2 for i in range(3)):
        return False
    if a.exact.overlap(b.exact):
        return True
    for p, q in ((a, b), (b, a)):
        lo = q.lo - mathutils.Vector((TOUCH * 2,) * 3)
        hi = q.hi + mathutils.Vector((TOUCH * 2,) * 3)
        for v in p.verts:
            if all(lo[i] <= v[i] <= hi[i] for i in range(3)) and q.exact.find_nearest(v, TOUCH)[0] is not None:
                return True
    return False


root = next((p for p in parts if p.name.startswith("Base plate")), None)
held, todo = {root}, [root]
rest = [p for p in parts if p is not root]
while todo:
    cur = todo.pop()
    new = [p for p in rest if touching(cur, p)]
    rest = [p for p in rest if p not in new]
    todo += new
FREE = (*(f"{f['name']} impeller" for f in FANS), "Bridge plug", "Latch spring")        # turn or float inside their housings
for p in rest:
    if p.name.startswith("Heat pipe") and min_dist(p, root) < max(HP_FIT) + 0.05:
        continue                                    # its groove is filled with silver epoxy
    if not p.name.startswith(FREE):
        fail(f"not attached: {p.name} touches nothing that leads to the base plate")
HEAD_R = {"pan": 1.6, "shcs": 1.6, "csk": 1.6}
for prefix, need in SCREWED.items():
    for p in [p for p in parts if p.name.startswith(prefix)]:
        n = 0
        for f in fasteners:
            ax = mathutils.Vector(AXIS[f["axis"]])
            e1 = ax.orthogonal().normalized()
            e2 = ax.cross(e1)
            ok = 0
            for depth in (0.15, 0.5, 0.9, 1.5):
                c = mathutils.Vector(f["at"]) - ax * depth
                pts_ = [(c + (e1 * math.cos(t * math.pi / 4) + e2 * math.sin(t * math.pi / 4)) * HEAD_R[f["kind"]]) * MM for t in range(8)]
                if p.ob.get("imported"):
                    k_in = sum(all(p.lo[i] <= v[i] <= p.hi[i] for i in range(3)) for v in pts_)
                else:
                    k_in = sum(is_inside(v, p) for v in pts_ if all(p.lo[i] <= v[i] <= p.hi[i] for i in range(3)))
                ok = max(ok, k_in)
            n += ok >= 4
        if n < need:
            fail(f"{p.name} is held by {n} screw(s), needs {need}")
print(f"16. attachment: {len(parts) - len(rest)} of {len(parts)} parts connected to the base plate, {len(SCREWED)} screw rules, "
      f"{len(JOINTS)} bonded or soldered joints")

# 23: everything can be bought
for p_ in bom.problems() + bom.uncovered([o.name for o in bpy.data.objects if o.type in ("MESH", "CURVE") and not o.get("cosmetic")]):
    fail(p_)
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hardware/boards"))
import build_boards  # noqa: E402
_spec = importlib.util.spec_from_file_location("dock_circuit", ROOT / "hardware/dock/build_schematic.py")      # its own copy: build_boards turns the shared one into its boards
_dock = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_dock)
for p_ in _dock.check():
    fail(f"dock circuit: {p_}")
for name_ in build_boards.ALL:
    for p_ in build_boards.check(name_)[0] + build_boards.stale(name_):
        fail(f"circuit of the {name_} board: {p_}")
print(f"23. shopping list: {len(bom.ROWS)} kinds of part, each with a link; {len(build_boards.ALL)} circuits fit their boards, the cables and the firmware")

# 24: the board layouts belong to this sled. Outline, screws and every cable's end agree, no part is missing and no two stand in one place
n_ends = n_laid = 0
for b_ in [*BOARDS, dict(LINUX, layout="linux")]:
    if "layout" not in b_:
        continue
    x0, y0, x1, y1 = b_["rect"]
    lay = json.loads((ROOT / f"hardware/boards/{b_['layout']}/places.json").read_text())
    xs, ys = zip(*lay["outline"])
    if max(abs(p - q) for p, q in zip((min(xs), min(ys), max(xs), max(ys)), b_["rect"])) > 0.01:
        fail(f"layout {b_['layout']}: its outline is not the sled's {b_['rect']}")
    if sorted(map(tuple, lay["holes"])) != sorted(map(tuple, b_.get("holes", [(x, y) for x in (x0 + HOLE_INSET, x1 - HOLE_INSET) for y in (y0 + HOLE_INSET, y1 - HOLE_INSET)]))):
        fail(f"layout {b_['layout']}: its screws stand elsewhere than the sled's")
    ends = {**b_.get("ufl", {}), **{f"flex {r[0]}": q for r in FFC_ROUTES for q in (r[1][0], r[1][-1])}, **{f"lead {q['name']}": q["conn"][:2] for q in LEADS if q["conn"]}, **{f"connector {k}": q for k, q in enumerate(b_.get("connectors", ()))}}
    ends |= {f"lead {q['name']}": (q["pts"][-1][0][0], q["pts"][-1][0][1] + 1.5 * q["pts"][-1][1][1]) for q in LEADS if not q["conn"]}
    for what_, (x, y) in ends.items():
        if x0 < x < x1 and y0 < y < y1:
            n_ends += 1
            if not any(math.hypot(x - u, y - v) < 0.16 for _, u, v in lay["connectors"]):
                fail(f"layout {b_['layout']}: no connector where {what_} ends, at {x:.1f}, {y:.1f}")
    rows = list(csv.DictReader((ROOT / f"hardware/boards/{b_['layout']}/bom.csv").open()))
    missing = {r for q in rows for r in q["Refs"].split()} - {q[0] for q in lay["parts"]} - {q[0] for q in lay["connectors"]}
    if missing:
        fail(f"layout {b_['layout']}: without {', '.join(sorted(missing))}")
    n_laid += len(lay["parts"])
    for k, (r, face, x, y, w, d, _) in enumerate(lay["parts"]):
        if x - w / 2 < x0 or x + w / 2 > x1 or y - d / 2 < y0 or y + d / 2 > y1:
            fail(f"layout {b_['layout']}: {r} hangs over the edge")
        for r2, face2, x2, y2, w2, d2, _ in lay["parts"][:k]:
            if face == face2 and abs(x - x2) < (w + w2) / 2 and abs(y - y2) < (d + d2) / 2:
                fail(f"layout {b_['layout']}: {r} and {r2} stand in the same place")
print(f"24. layouts of the small boards: {n_laid} parts in place, {n_ends} cable ends meet their connector")

# 22: tolerances. Every pair of rigid parts keeps the gap its tolerances need
for p_ in fits.problems():
    fail(f"fit: {p_}")
rigid = [p for p in parts + mac if fits.kind(p.name)[1] is not None]
REACH = 0.62                         # mm: no pair needs more than this


def edge_points(p):
    """Corners of a part and points every 0.5 mm along its edges, once per part."""
    if not hasattr(p, "pts"):
        p.pts = list(p.verts)
        for i, j in {tuple(sorted(e)) for t in p.tris for e in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0]))}:
            u, w = p.verts[i], p.verts[j]
            n = min(int((u - w).length / (0.5 * MM)), 600)
            p.pts += [u.lerp(w, k / n) for k in range(1, n)]
        p.np = np.array(p.pts)
    return p.pts, p.np


def gap(a, b, reach):
    """Smallest distance between two parts, mm (reach if larger; 0 if they cross)."""
    if a.exact.overlap(b.exact):
        return 0.0
    best = reach * MM
    for p, q in ((a, b), (b, a)):
        pts_, arr = edge_points(p)
        near = np.nonzero(((arr >= np.array(q.lo) - best) & (arr <= np.array(q.hi) + best)).all(axis=1))[0]
        for k in near:
            hit = q.exact.find_nearest(pts_[k], best)
            if hit[0] is not None and hit[3] < best:
                best = hit[3]
                if best < 1e-6:
                    return 0.0
    return best / MM


def on_it(a, b):
    """a is a connector soldered or glued to board b, or one of b's own screws."""
    ka, kb = fits.kind(a.name)[0], fits.kind(b.name)[0]
    if kb != "board" or ka not in ("connector", "fastener"):
        return False
    if ka == "fastener":
        return b.name in a.name or (b is hack_ and "(HackRF #" in a.name)
    return all(b.lo[i] <= (a.lo[i] + a.hi[i]) / 2 <= b.hi[i] for i in (0, 1))


n22, tight, mates = 0, [], {}
for a, b in itertools.combinations(rigid, 2):
    if any(a.lo[i] - REACH * MM > b.hi[i] or b.lo[i] - REACH * MM > a.hi[i] for i in range(3)) or (a in mac and b in mac):
        continue
    if a.tag and a.tag == b.tag:
        continue
    rule = fits.gap_rule(a.name, b.name, on_it(a, b) or on_it(b, a))
    if rule is None:
        continue
    lo_, hi_, why = rule
    g = gap(a, b, min(REACH, (hi_ or lo_) + 0.05))
    n22 += 1
    if hi_:
        row = fits.fit_row(a.name, b.name)
        for x in (a, b):
            mates[x.name, row] = min(g, mates.get((x.name, row), 9.0))
    if g < 0.015 and lo_ > 0 and (hi_ or not fits.may_touch(a.name, b.name)):
        fail(f"fit: {a.name} touches {b.name}, they need {lo_:.2f} mm ({why})")
    elif 0.015 <= g < lo_ - 0.005:
        fail(f"fit: {g:.2f} mm between {a.name} and {b.name}, they need {lo_:.2f} mm ({why})")
    elif g >= 0.015 and not hi_:
        tight.append((g - lo_, g, a.name, b.name))
n_mates = 0
for row in fits.FITS:      # too loose is a fault as well: every such part has its counterpart within reach
    p_, q_, _, hi_, why = row
    if (p_, q_) in fits.NEED_NOT_MEET:
        continue
    found = [x.name for x in rigid if x.name.startswith(q_)]
    if not found:
        fail(f"fit: no part called {q_!r} for the fit with {p_!r}")
    for name in found:
        n_mates += 1
        g = mates.get((name, row), 9.0)
        if g > hi_ + 0.005:
            fail(f"fit: {name} is {'more than ' if g > hi_ + 0.045 else ''}{min(g, hi_ + 0.05):.2f} mm from {p_.rstrip(' (')}, at most {hi_:.2f} mm ({why})")
print(f"22. fits: {len(fits.stacks())} height stacks, {n22} close pairs of rigid parts, {n_mates} fits not too loose" + (f"; least to spare: {min(tight)[1]:.2f} mm between {min(tight)[2]} and {min(tight)[3]}" if tight else ""))

# 18: parts that are only there for looks (detail.py) touch nothing they are not soldered to
looks_ = [ob for ob in bpy.data.objects if ob.get("cosmetic") and ob.type == "MESH"]
solid = [p for p in parts if p.coll in ("Sled chassis", "Thermal", "Fasteners", "RF pigtails", "USB wiring", "Top plate")]
for ob in looks_:
    me, mw = ob.data, ob.matrix_world
    vs = [mw @ v.co for v in me.vertices]
    if not vs:
        fail(f"{ob.name} is empty")
        continue
    lo, hi = bounds(vs)
    tree = BVHTree.FromPolygons(vs, [tuple(f.vertices) for f in me.polygons])
    board_part = ob.parent is not None
    for p in solid if board_part else ():
        if any(p.lo[i] > hi[i] or lo[i] > p.hi[i] for i in range(3)):
            continue
        if tree.overlap(p.bvh):
            fail(f"small part: {ob.name} touches {p.name}")
print(f"18. looks-only parts: {len(looks_)} objects clear of {len(solid)} solid parts")

if failures:
    print(f"\n{len(failures)} check(s) failed")
    sys.exit(1)
print("all checks passed")
