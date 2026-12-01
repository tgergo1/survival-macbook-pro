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
  3. Heat pipes sit flush in the base plate.
  4. Every pedestal sits on a heat pipe, except ones marked plate-only.
  5. The five KrakenSDR pigtails are the same length within tolerance.
  6. Every screw engages at least MIN_ENGAGEMENT x d of thread in metal,
     measured on the geometry (not taken from the config).
  7. The Mac is held: every side liner is compressed by the design squeeze
     (LINER_SQUEEZE, measured as the liner's depth into the Mac) and still
     would be on a Mac at the narrow end of MAC_WIDTH_TOL; both rear stops
     and both pawls touch it.
  8. The Mac (with its stud screws) lowers straight into the cradle without
     hitting anything; the side liners are compressed on the way (check 7).
 10. One-cable power: the charger is never overdrawn, a 240 W charger runs
     everything and charges the Mac at 140 W, and on the Mac's battery the
     sled sheds boards down to the Thunderbolt port's 15 W (power_plan.py).
  9. Keep-out envelopes are clear: SMA nut driver and mating plug, USB-C plugs
     at the sled, plugs in the Mac's own ports, and the lid's swing.
 11. The antenna blade folds from upright to flat along the right side without
     hitting the sled, the SMA jacks, the mount or the Mac, in 1.5 deg steps.
 12. The blade's elements fit on its element board without overlapping, every
     blade feed has exactly one element, and MIMO / diversity pairs are far
     enough apart.
"""
import itertools
import json
import math
import sys
from pathlib import Path

import bpy  # must be imported before bmesh/mathutils
import bmesh
import mathutils
from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sled_config import (  # noqa: E402
    BASE_T, BLADE, BLADE_COLUMNS, BLADE_ELEMENTS, BLADE_FEEDS, BLADE_MIN_SPACING, D, HEAT_PIPES, HP_W, KRAKEN_LENGTH_TOL, LINER_SQUEEZE, MAC_WIDTH_TOL, MIN_ENGAGEMENT, PEDESTALS, PEDESTALS_PLATE_ONLY, TOP_Z0,
)

ROOT = Path(__file__).resolve().parents[1]
MM = 0.001
EPS = 0.03  # mm
CHECKED = ["Sled chassis", "Thermal", "Boards", "RF pigtails", "Top plate", "Fasteners", "Mount", "Bridge", "USB wiring",
           "Antenna blade"]
RF_PREFIXES = ("Pigtail", "MHF4", "SMA bulkhead", "FFC")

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
    if name.startswith(RF_PREFIXES):
        return name[name.find("(") + 1:name.rfind(")")]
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
            if ob.type in {"MESH", "CURVE"} and pred(ob):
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


# 1: collisions
n_pairs = 0
for a, b in itertools.combinations(parts + mac, 2):
    if boxes_apart(a, b):
        continue
    if (a.tag and a.tag == b.tag) or (a in mac and b in mac):
        continue
    if (a in mac and "TPU liner" in b.name) or (b in mac and "TPU liner" in a.name):
        continue                    # designed interference: measured in check 7
    n_pairs += 1
    hits = a.bvh.overlap(b.bvh)
    if hits:
        fail(f"collision: {a.name}  <->  {b.name}  ({len(hits)} triangle pairs)")
print(f"1. collision check: {len(parts) + len(mac)} parts, {n_pairs} close pairs tested")

# 2: envelope (parts that live inside the sled)
OUTSIDE = ("Top plate", "Silicone rail", "Sled foot", "SMA bulkhead", "Exhaust deflector")
for p in parts:
    inside = p.coll in ("Sled chassis", "Thermal", "Boards", "RF pigtails", "USB wiring") and not p.name.startswith(OUTSIDE)
    inside |= p.coll == "Fasteners" and ("HackRF" in p.name or "M2x5" in p.name)
    if inside and p.hi.z / MM > TOP_Z0 + 1e-3:
        fail(f"{p.name} reaches z={p.hi.z / MM:.2f} mm, above the top plate underside ({TOP_Z0} mm)")
    if inside and p.lo.z / MM < -1e-3:
        fail(f"{p.name} reaches below the base plate (z={p.lo.z / MM:.2f} mm)")
print("2. envelope check done")

# 3: heat pipes flush
for p in parts:
    if p.name.startswith("Heat pipe") and p.hi.z / MM > BASE_T + 1e-3:
        fail(f"{p.name} sticks out of the base plate (top at {p.hi.z / MM:.2f} mm)")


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
    on_pipe = any(seg_hits_rect(p, q, rect, -HP_W / 4) for _, pts in HEAT_PIPES for p, q in zip(pts, pts[1:]))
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
side_liners = [p for p in parts if p.name.endswith("TPU liner")]
stops = [p for p in parts if p.coll == "Mount" and ("rear stop liner" in p.name or "pawl" in p.name)]
for h in side_liners:              # clamping: each side liner must be compressed by the design squeeze
    pen = penetration(h, mac_base)
    if abs(pen - LINER_SQUEEZE) > 0.02:
        fail(f"{h.name} is compressed {pen:.3f} mm by the Mac, design squeeze is {LINER_SQUEEZE} mm")
    elif pen - MAC_WIDTH_TOL / 2 <= 0:
        fail(f"{h.name}: a Mac {MAC_WIDTH_TOL / 2} mm narrower per side would leave the liner slack")
    else:
        print(f"     {h.name}: squeezed {pen:.3f} mm (worst-case Mac width: {pen - MAC_WIDTH_TOL / 2:.3f} mm)")
for h in stops:                    # positive stops: touch, never overlap (overlap is caught in check 1)
    d = min_dist(h, mac_base)
    if d > 0.05:
        fail(f"{h.name} does not touch the Mac (gap {d:.2f} mm)")
if len(side_liners) != 4:
    fail(f"expected 4 side jaw liners, found {len(side_liners)}")
print(f"7. Mac held: {len(side_liners)} liners preloaded, {len(stops)} stops and pawls touching")

# 8: insertion path (lift the Mac straight up out of the cradle, then back down)
# the pawls are pushed down and the side liners stay compressed while the Mac slides (checked in 7)
static = [p for p in parts if p.coll in ("Mount", "Top plate", "Fasteners", "Sled chassis")
          and "pawl" not in p.name and not p.name.endswith("TPU liner") and "stud bolt" not in p.name
          and "bridge" not in p.name]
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
        if own and p.tag == own:
            continue
        if p in mac and ("Mac plug" in k.name or "lid" in k.name or "vent" in k.name):
            continue
        if p.coll == "Bridge" and ("MagSafe 3" in k.name or "Thunderbolt 4 L2" in k.name):
            continue                # the ports the bridge plugs into
        if k.bvh.overlap(p.bvh):
            fail(f"{p.name} is inside {k.name}")
print(f"9. keep-out envelopes: {len(keepouts)} checked")

# 10: one-cable power plan
import power_plan  # noqa: E402
for msg in power_plan.problems():
    fail(f"power: {msg}")
print("10. power plan:\n" + power_plan.table())

# 11: the antenna blade folds flat without hitting anything
radome = next(p for p in parts if p.name == "Antenna blade radome")
fold_static = [p for p in parts + mac if p is not radome and p.name != "Antenna blade hinge base"]
axis_pt = mathutils.Vector((0, BLADE["hinge_y"] * MM, BLADE["hinge_z"] * MM))
hits11 = set()
STEP = 1.5
a = 0.0
while a <= 90.0 + 1e-6:
    rot = mathutils.Matrix.Rotation(math.radians(a), 3, "X")
    rv = [rot @ (v - axis_pt) + axis_pt for v in radome.verts]
    rn = [rot @ n for n in radome.normals]
    bvh, lo, hi = shrunk_bvh(rv, radome.tris, rn)
    for s_ in fold_static:
        if any(lo[i] > s_.hi[i] or s_.lo[i] > hi[i] for i in range(3)):
            continue
        if bvh.overlap(s_.bvh):
            hits11.add((s_.name, round(a, 1)))
    if abs(a - 90.0) < 1e-6:
        folded_lo, folded_hi = lo / MM, hi / MM
    a += STEP
for sname, aa in sorted(hits11, key=lambda h: h[1])[:20]:
    fail(f"folding the antenna blade: hits {sname} at {aa} deg")
print(f"11. antenna blade fold: 0-90 deg in {STEP} deg steps, {len(hits11)} hits; folded it spans "
      f"x {folded_lo.x:.1f}-{folded_hi.x:.1f}, y {folded_lo.y:.1f}-{folded_hi.y:.1f}, z {folded_lo.z:.1f}-{folded_hi.z:.1f} mm")
if folded_lo.z < -4.0 + 0.3:
    fail(f"folded blade reaches z={folded_lo.z:.1f} mm, too close to the table (sled feet at -4 mm)")

# 12: blade element layout
names = [e[0] for e in BLADE_ELEMENTS]
for feed in BLADE_FEEDS:
    if names.count(feed) != 1:
        fail(f"blade feed {feed} has {names.count(feed)} elements")
for e in BLADE_ELEMENTS:
    if e[0] not in BLADE_FEEDS:
        fail(f"blade element {e[0]} has no feed")
    if e[2] < BLADE["drum_r"] + 3 or e[3] > BLADE["length"] - 1.5:
        fail(f"blade element {e[0]} ({e[2]}-{e[3]} mm) runs into the hinge or past the tip")
for col in BLADE_COLUMNS:
    es = sorted((e for e in BLADE_ELEMENTS if e[1] == col), key=lambda e: e[2])
    for e1, e2 in zip(es, es[1:]):
        if e2[2] - e1[3] < 2.0:
            fail(f"blade elements {e1[0]} and {e2[0]} are {e2[2] - e1[3]:.1f} mm apart (need 2 mm)")
# every element's footprint has to fit inside the radome shell, including where
# the stadium profile rounds off at the tip (and at the hinge end)
r_in = BLADE["width"] / 2 - BLADE["wall"]
L = BLADE["length"]


def inner_half_width(s):
    """Half-width of the radome interior at distance s from the hinge axis."""
    d = max(0.0, s - (L - BLADE["width"] / 2), -s)    # distance into a rounded end
    return math.sqrt(max(0.0, r_in * r_in - d * d))


for e in BLADE_ELEMENTS:
    c0, c1 = BLADE_COLUMNS[e[1]]
    across = max(abs(c0 - BLADE["width"] / 2), abs(c1 - BLADE["width"] / 2))
    for s in (e[2], e[3]):
        if across > inner_half_width(s) + 1e-6:
            fail(f"blade element {e[0]} at s={s} mm reaches {across:.2f} mm off the centreline; "
                 f"the radome interior is only {inner_half_width(s):.2f} mm there")
centre = {e[0]: (e[2] + e[3]) / 2 for e in BLADE_ELEMENTS}
for (n1, n2), need in BLADE_MIN_SPACING.items():
    got = abs(centre[n1] - centre[n2])
    if got < need:
        fail(f"blade elements {n1} and {n2} are {got:.0f} mm apart, need {need:.0f} mm")
    else:
        print(f"     {n1} / {n2}: {got:.0f} mm apart (need {need:.0f})")
print(f"12. blade elements: {len(BLADE_ELEMENTS)} elements for {len(BLADE_FEEDS)} feeds")

if failures:
    print(f"\n{len(failures)} check(s) failed")
    sys.exit(1)
print("all checks passed")
