"""Virtual assembly: puts the sled of model/osint_sled.blend together part by part, in the order a person would.

    python scripts/assemble.py [--quiet] [--write]        (needs bpy, numpy, python-fcl)

check_model.py proves that the finished sled fits together. This proves that it can be BUILT: every part has to
get to its place past everything that is already there, and every screw needs room for its driver.

  * A rigid part (or a finished subassembly) is moved along its approach in steps of 0.4 mm and tested against every
    part mounted before it. Parts are eroded by 0.03 mm, as in check_model.py, so touching is allowed.
  * A cable is flexible: it is laid in from above, so nothing mounted earlier may lie over it.
  * Every screw needs a free straight cylinder over its head for the driver, when it is tightened.
  * A cable that goes through a wall needs a hole its plug passes through.
  * Every part of the model must be in a step: nothing is left on the bench.

--write puts the steps into docs/build_steps.md and model/build_steps.json (the 3D page plays them).
"""
import json
import math
import re
import sys
from pathlib import Path

import bpy  # must be imported before mathutils
import bmesh
import fcl
import mathutils
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
EPS, STEP, FAR = 0.03, 0.4, 45.0          # mm: erosion, step, travel until a part is clear of the sled
COLLECTIONS = ["Sled chassis", "Thermal", "Boards", "RF pigtails", "Top plate", "Fasteners", "Mount", "Bridge", "USB wiring", "Antenna cover",
               "Cover straps"]
PIVOTS = np.array([[0.3, 30.0, 7.6], [352.7, 0.0, 6.3]])        # mm: the dock board turns about the mouth of its USB sockets, a jack about its hole
UP, DOWN = [(0, 0, FAR)], [(0, 0, -FAR)]
LEFT, RIGHT, FRONT, REAR = [(-FAR, 0, 0)], [(FAR, 0, 0)], [(0, -FAR, 0)], [(0, FAR, 0)]


# The dock board: nose down by 8 degrees, ports into the wall, then level. Found with a random tree search, straightened by hand.
JACK_IN = [(-9, 0, 0, 0), (-8.36, -0.09, 0.87, 5.76), (-12.09, 0.36, 2.98, 20.4), (-13.73, -0.4, 10.48, 15.8), (-13.73, -0.4, FAR, 15.8)]
HINGE = (263.4, 22.3)                    # mm, y and z of the cover's hinge
TURN = 90                                 # degrees the cover stands up while its hinge screws go in
SLANT = [(-0.11, -0.15, 0.28, -2.0), (1.89, -0.08, 0.44, -3.95), (2.99, 0.99, 0.3, -7.95), (4.17, 2.12, 6.1, -4.9), (4.17, 2.12, FAR, -4.9)]


def inwards(dx=0, dy=0):
    """A part that sits in a wall: lowered beside the wall, then pushed outwards into its opening."""
    return [(dx, dy, 0), (dx, dy, FAR)]


# (step title, how the parts go in, [groups of name patterns; a group moves as one piece], note)
# Kinds: rigid (with a list of approaches, the first free one is used), cable (laid in from above), soft (putty, tape, foam: no test), screw.
STEPS = [
    ("Milled aluminium tub", "start", [["Base plate", "Side walls", "Pocket wall", "Pedestal"]], "One piece of 6061: base plate, side walls, pocket walls and pedestals."),
    ("Heat pipes in their grooves", [UP, DOWN], [["Heat pipe #"]], "Silver epoxy fills the groove. Clamp flat until it is hard."),
    ("Rubber feet", [DOWN], [["Sled foot"]], ""),
    ("RFID tubs, coils and ferrites", [DOWN, UP], [["RF window (#)", "RFID coil board (#)", "Ferrite (#)"]], "Each tub is filled on the bench (coil board, then ferrite) and bonded in from below."),
    ("Leads of the RFID coils", "soft", [["Lead (Proxmark3 coil", "Lead (Flipper Zero coil"]], "Soldered to the coil boards on the bench, pulled up through the plate, soldered to their boards before those are turned over."),
    ("HackRF shield fence", [UP], [["HackRF shield fence"]], "Conductive epoxy."),
    ("Fin blocks", [UP], [["Fin stack #"]], "Thermal epoxy over the heat pipes."),
    ("Jacks in the right wall", [inwards(dx=-22), JACK_IN], [["SMA bulkhead (#)"], ["Heading jack", "FFC connector B (Hub -> heading"]], "Each SMA jack comes on its cable and is held tail up, dipped behind the wall and pushed through its hole from inside; its nut goes on from outside."),
    ("Nuts of the SMA jacks", [RIGHT], [["Nut of SMA bulkhead (#)"]], "Lock washer first, 5/16 inch wrench."),
    ("Thermal putty", "soft", [["Thermal putty"]], "On every pedestal, in one go before the boards."),
    ("Linux computer and its carrier", [UP], [["Linux", "FFC connector B (Dock -> Linux"]], "Put the module on the carrier on the bench, washers between them."),
    ("Dock board", [UP, SLANT], [["Dock board", "USB-C receptacle", "Radio silence switch", "FFC connector A (Dock"]], "Hold it with its left end 8 degrees down, slide its three USB ports into the left wall, then let the right end down. The switch drops into its slot."),
    ("Light pipe of the silence switch", [FRONT], [["Radio silence light"]], "Pushed in from outside, glued."),
    ("Ducts and exhaust deflector", [UP, REAR, DOWN], [["Plenum duct"], ["Front duct"], ["Exhaust deflector"]], ""),
    ("Three blowers", [UP], [["Front blower"], ["Rear blower"], ["Right blower"]], ""),
    ("Radio boards, hub and modem", [UP], [["KrakenSDR (bare", "MHF4 tab (Kraken", "MHF4 receptacle (Kraken", "FFC tab (Dock -> Kraken", "FFC connector B (Dock -> Kraken"],
        ["HackRF Pro PCB", "MHF4 tab (HackRF radio", "MHF4 receptacle (HackRF radio", "FFC tab (Dock -> HackRF", "FFC connector B (Dock -> HackRF"],
        ["Airspy HF+ Disc", "MHF4 tab (Airspy", "MHF4 receptacle (Airspy", "FFC tab (Hub -> Airspy", "FFC connector B (Hub -> Airspy"],
        ["LTE + GNSS modem", "MHF4 receptacle (LTE", "MHF4 receptacle (GNSS", "FFC connector B (Hub -> LTE"],
        ["Wi-Fi adapter", "MHF4 receptacle (Wi-Fi", "FFC tab (Hub -> Wi-Fi", "FFC connector B (Hub -> Wi-Fi"],
        ["Proxmark3 RDV4", "FFC tab (Hub -> Prox", "FFC connector B (Hub -> Prox"],
        ["Flipper Zero (its", "MHF4 receptacle (Flipper", "FFC connector B (Hub -> Flipper"],
        ["BLE sniffer", "MHF4 tab (BLE", "MHF4 receptacle (BLE", "FFC tab (Hub -> BLE", "FFC connector B (Hub -> BLE"],
        ["LoRa node", "MHF4 receptacle (LoRa", "FFC connector B (Hub -> LoRa"],
        ["HackRF front end", "MHF4 receptacle (Guard", "MHF4 receptacle (HackRF)", "FFC connector B (Hub -> front"],
        ["USB 2.0 hub", "FFC connector A (Hub", "FFC connector B (Dock -> USB", "Lead connector"]], "Chips down, straight onto the putty."),
    ("Board screws", "screw", [["Washer DIN 433", "Screw M2x5", "Screw M2x8 (Linux"]], "Crosswise, T6."),
    ("Blower leads", "cable", [["Lead (Front blower", "Lead (Right blower", "Lead (Rear blower"]], ""),
    ("Antenna cables inside the sled", "cable", [["Pigtail", "MHF4 plug"]], "Lower layer first. The cables for the cover go out through the rear wall."),
    ("Flat USB cables", "cable", [["FFC (#)"]], "Lower layer first. Tape to the plate when it goes on."),
    ("Top plate", [UP], [["Top plate", "Silicone rail"]], ""),
    ("Top plate screws", "screw", [["Screw M2x4"]], ""),
    ("Four jaws", [UP], [["Locating pin (Jaw FL", "Jaw FL"], ["Locating pin (Jaw FR", "Jaw FR"], ["Jaw RL"], ["Jaw RR"]], "Liners glued on first."),
    ("Jaw screws", "screw", [["Screw M2x6"]], ""),
    ("Front stops", [FRONT], [["Latch # (front left)"], ["Latch # (front right)"]], "Pawl, spring and pin go into the block on the bench."),
    ("Front stop screws", "screw", [["Screw M2x8 socket head (latch"]], ""),
    ("The Mac on its four stud screws", [UP], [["Stud screw", "MacBook base", "Mac foot", "Mac bottom-case screw"]], "Straight down between the jaws."),
    ("Stud bolts from below", "screw", [["Washer DIN 9021", "Screw M2x12"]], "Hold the stud with the thin wrench."),
    ("Bridge", [LEFT], [["Bridge"]], "Its four plugs go into the sled and the Mac together."),
    ("Bridge screws", "screw", [["Screw M2x8 socket head (bridge"]], ""),
    ("Tray of the antenna cover", "start", [["Cover tray"]], "Built on the bench, open side up."),
    ("Lower layer of the foam", [UP], [["Cover core, lower"]], ""),
    ("Antenna board with its jacks and whips", [UP], [["Cover loop bay"], ["Cover board", "Cover jack (Kraken", "Cover jack (HackRF", "Cover jack (Flipper", "Cover jack (Airspy", "Cover whip", "Cover socket"]], "Whips folded flat."),
    ("Cables in the cover", "soft", [["Cover coax (panel", "Cover coax (lead", "Cover clamp"]], "14 cables, each plugged onto its socket on the board."),
    ("Upper layer of the foam", [UP], [["Cover core, upper"]], ""),
    ("GNSS patch, flat antennas and inner skin", [UP], [["GNSS patch", "Antenna element", "Cover inner skin"]], "The flat antennas and the patch are taped to the skin."),
    ("YouLoop and its door", [DOWN], [["YouLoop"], ["Cover loop door"]], ""),
    ("Pads of the cover", [UP], [["Cover pad"]], ""),
    ("Feet of the cover", [DOWN], [["Cover foot"]], ""),
    ("Hinge", [RIGHT, LEFT], [["Hinge pin (left"], ["Cover bracket"], ["Cover hinge base", "Hinge pin (right"]], "On the bench: left pin into the tray, bracket onto it, base with its hollow pin into the right ear."),
    ("The cover onto the sled", [REAR], [["@bench"]], "The five cables that leave the rear wall go through the hinge on the way."),
    ("Rail with its nine plugs", [RIGHT], [["Cover rail", "Cover plug", "Cover coax (rail"]], "The nine plugs go onto the nine jacks together."),
    ("Cables through the hinge", "soft", [["Cover harness", "Cover coax (hinge"]], "14 cables with a loose loop through the hollow pin."),
    ("Hinge screws", "screw", [["Screw M2.5x12", "Screw M2x8 socket head (cover bracket"]], "With the cover standing up, or it hides the screws."),
    ("Straps", "soft", [["Cover strap"]], ""),
]


def pattern(p):
    """'Heat pipe #' or 'Latch # (front left)': # stands for anything; the start of the name must match."""
    return re.compile("^" + ".*".join(re.escape(q) for q in p.split("#")))


class Part:
    def __init__(self, ob, dg):
        ev = ob.evaluated_get(dg)
        me = ev.to_mesh()
        bm = bmesh.new()
        bm.from_mesh(me)
        ev.to_mesh_clear()
        bm.transform(ob.matrix_world)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        bm.normal_update()
        bm.verts.index_update()
        v = np.array([q.co[:] for q in bm.verts]) * 1000
        n = np.array([q.normal[:] for q in bm.verts])
        if ob.get("imported"):                 # no usable inside: shrink about its own middle, as check_model.py does
            lo, hi = v.min(0), v.max(0)
            n = (v - (lo + hi) / 2) / np.maximum((hi - lo) / 2, 1e-6)
        t = np.array([[l.vert.index for l in q] for q in bm.calc_loop_triangles()])
        bm.free()
        self.name, self.kind, self.true = ob.name, ob.type, v
        self.v, self.t = v - n * EPS, t
        self.build()

    def build(self):
        t = self.t
        self.lo, self.hi = self.v.min(0), self.v.max(0)
        m = fcl.BVHModel()
        m.beginModel(len(self.v), len(t))
        m.addSubModel(self.v, t)
        m.endModel()
        self.model, self.here = m, fcl.CollisionObject(m, fcl.Transform())


def nut_apart(p):
    """An SMA jack goes through its hole from inside, its nut and lock washer come from outside: two parts for the check."""
    root = list(range(len(p.v)))

    def find(i):
        while root[i] != i:
            root[i] = root[root[i]]
            i = root[i]
        return i
    for a, b, c in p.t:
        root[find(a)] = find(b)
        root[find(b)] = find(c)
    piece = np.array([find(i) for i in range(len(p.v))])
    mid = (p.lo + p.hi) / 2
    nut = np.zeros(len(p.v), bool)
    for k in set(piece):
        q = p.v[piece == k]
        nut[piece == k] = q[:, 0].min() > p.hi[0] - 9 and np.hypot(*(q[:, 1:] - mid[1:]).T).max() > 3.6 and q[:, 0].max() < p.hi[0] - 0.5
    out = []
    for name, m in ((p.name, ~nut), ("Nut of " + p.name, nut)):
        q = object.__new__(Part)
        q.name, q.kind = name, p.kind
        q.v, q.true = p.v[m], p.true[m]
        q.t = (np.cumsum(m) - 1)[p.t[m[p.t[:, 0]]]]
        q.build()
        out.append(q)
    return out


def pose(q, pivot):
    """A way point is (dx, dy, dz) or (dx, dy, dz, degrees): the fourth number turns the part about the y axis through the pivot."""
    q = np.asarray(q, float)
    if len(q) == 3 or not q[3]:
        return np.eye(3), q[:3]
    a = math.radians(q[3])
    R = np.array([[math.cos(a), 0, math.sin(a)], [0, 1, 0], [-math.sin(a), 0, math.cos(a)]])
    return R, pivot - R @ pivot + q[:3]


def hits(a, q, b):
    """Does part a, moved to way point q, touch part b in its place?"""
    R, t = pose(q, PIVOTS[int(a.name.startswith("SMA"))])
    if len(q) == 3 or not q[3]:
        if (a.lo + t > b.hi).any() or (a.hi + t < b.lo).any():
            return False
    return fcl.collide(fcl.CollisionObject(a.model, fcl.Transform(R, t)), b.here, fcl.CollisionRequest(), fcl.CollisionResult()) > 0


def along(way):
    """Way points from the final place outwards, close enough together that nothing is jumped over."""
    p = np.zeros(max(len(q) for q in way) if way else 3)
    yield p
    for q in way:
        q = np.array(list(q) + [0.0] * (len(p) - len(q)))
        d = q - p
        L = max(np.linalg.norm(d[:3]), abs(d[3]) * 2 if len(d) > 3 else 0)       # the far end of the dock moves 2 mm per degree
        s = 0.0
        while s < L - 1e-9:
            s = min(L, s + (STEP if s < 16 else 2 * STEP))
            yield p + d * s / L
        p = q


def swept(group, way, mounted):
    """Mounted parts in the way of a group: {name: (part that hits it, way point where it first does, seen from the final place)}."""
    out = {}
    pts = np.array([np.zeros(3)] + [np.array(q[:3], float) for q in way])
    turns = any(len(q) > 3 for q in way)
    for a in group:
        lo, hi = a.lo + pts.min(0), a.hi + pts.max(0)
        if turns:
            lo, hi = lo - 20, hi + 20
        near = [b for b in mounted if not ((lo > b.hi).any() or (hi < b.lo).any())]
        for q in along(way):
            for b in [n for n in near if n.name not in out]:
                if hits(a, q, b):
                    out[b.name] = (a.name, tuple(round(float(x), 1) for x in q))
    return out


class Rays:
    """Vertical rays against one part, for cables."""
    def __init__(self, p):
        self.tree = mathutils.bvhtree.BVHTree.FromPolygons([tuple(q) for q in p.v], [tuple(int(i) for i in q) for q in p.t])

    def over(self, x, y, z):
        return self.tree.ray_cast((x, y, z), (0, 0, 1))[0] is not None


def cable_blockers(c, mounted, rays, through):
    """Mounted parts that lie over a cable. `through`: parts whose holes the cable is threaded through."""
    v = c.v[:: max(1, len(c.v) // 400)]
    out = set()
    for b in mounted:
        if b.name in through or b.hi[2] < c.lo[2] or (b.lo[:2] > c.hi[:2]).any() or (b.hi[:2] < c.lo[:2]).any():
            continue
        q = v[((v[:, :2] > b.lo[:2]) & (v[:, :2] < b.hi[:2])).all(1)]
        if len(q) and any(rays(b).over(*p) for p in q + [0, 0, 0.1]):
            out.add(b.name)
    return out


def driver(f, hang=60.0):
    """The screwdriver over a screw's head, as a part."""
    ax = np.array({"+Z": (0, 0, 1), "-Z": (0, 0, -1), "+X": (1, 0, 0), "-X": (-1, 0, 0), "+Y": (0, 1, 0), "-Y": (0, -1, 0)}[f["axis"]], float)
    r = 1.6 if f["kind"] == "shcs" else 1.9                                # a 1.5 mm hex key, a T6 blade of 3.5 mm
    m = fcl.Cylinder(r, hang)
    R = np.array(mathutils.Vector((0, 0, 1)).rotation_difference(mathutils.Vector(ax)).to_matrix())
    c = np.array(f["at"], float) + ax * ({"pan": 1.6, "shcs": 2.0, "csk": 0.0}[f["kind"]] + 0.15 + hang / 2)
    return fcl.CollisionObject(m, fcl.Transform(R, c))


def assemble(say=print, change=None):
    """Runs every step. Returns (list of steps for the page, list of faults)."""
    dg = bpy.context.evaluated_depsgraph_get()
    obs = [o for c in COLLECTIONS for o in bpy.data.collections[c].all_objects if o.type in ("MESH", "CURVE") and not o.get("cosmetic")]
    obs += [o for o in bpy.data.collections["MacBook Pro 16"].all_objects if o.type == "MESH" and o.get("check")]
    parts = [p for p in (Part(o, dg) for o in obs if o.type != "EMPTY") if len(p.t)]
    parts = [q for p in parts for q in (nut_apart(p) if p.name.startswith("SMA bulkhead") else [p])]
    screws = {f["name"]: f for f in json.loads(bpy.context.scene["fasteners"])}
    left, mounted, faults, out = {p.name: p for p in parts}, [], [], []
    cache = {}

    panel = {p.name for p in parts if p.name.startswith(("Cover tray", "Cover core", "Cover board", "Cover jack", "Cover whip", "Cover socket", "Cover loop", "Cover coax (panel",
             "Cover coax (lead", "Cover clamp", "Cover inner", "Cover pad", "Cover foot", "GNSS", "Antenna element", "YouLoop"))}
    up = {}

    def stood_up(p):
        """A part of the cover with the panel turned up by 90 degrees on its hinge."""
        if p.name not in up:
            q = object.__new__(Part)
            q.name, q.kind, q.t, q.true = p.name, p.kind, p.t, p.true
            y, z = HINGE
            q.v = p.v if not TURN else np.column_stack([p.v[:, 0], y - (p.v[:, 2] - z), z + (p.v[:, 1] - y)])
            q.build()
            up[p.name] = q
        return up[p.name]

    def rays(p):
        return cache.setdefault(p.name, Rays(p))

    bench = []                                  # what stood finished before a second bench was started
    steps = STEPS if change is None else change(STEPS)
    for title, how, groups, note in steps:
        done, turns = [], 0
        for g in groups:
            pats = [pattern(q) for q in g]
            if g == ["@bench"]:                  # the second subassembly, finished: it goes to the first as one piece
                left.update((p.name, p) for p in mounted)
                pats, mounted, bench = [re.compile("^" + re.escape(p.name) + "$") for p in mounted], bench, []
            elif how == "start" and mounted:
                bench, mounted = mounted, []
            team = [p for p in left.values() if any(q.match(p.name) for q in pats)]
            if not team:
                faults.append(f"{title}: no part matches {g[0]}")
                continue
            for p in team:
                del left[p.name]
            # a pattern with "(#)" or a single "#" at its end means: every such part goes in by itself (or with those of the same name in brackets)
            bunches = [team]
            if how not in ("start", "soft", "cable", "screw") and "#" in g[0] and "front" not in g[0]:
                key = (lambda p: p.name[p.name.find("(") + 1:p.name.rfind(")")]) if "(#)" in g[0] else (lambda p: p.name)
                bunches = [[p for p in team if key(p) == k] for k in dict.fromkeys(key(p) for p in team)]
            if how == "screw":
                bunches = [[p] for p in sorted(team, key=lambda p: not p.name.startswith("Washer"))]
            if how == "cable":                    # the lower cable first, wherever two cross
                under = {c.name: cable_blockers(c, [q for q in team if q is not c and q.kind == "CURVE" or "FFC (" in q.name and q is not c], rays, ()) for c in team}
                order, todo = [], list(team)
                while todo:
                    ready = [c for c in todo if not any(c.name in under[q.name] for q in todo if q is not c)]
                    if not ready:
                        faults.append(f"{title}: these cables lie over and under each other: {', '.join(c.name for c in todo[:6])}")
                        ready = todo[:]
                    order += [c.name for c in ready]
                    todo = [c for c in todo if c.name not in order]
                bunches = [[c] for n in order for c in team if c.name == n]
            for b in bunches:
                used = None
                if how in ("start", "soft"):
                    used = [(0, 0, FAR)] if how == "soft" else []
                elif how == "cable":
                    used = [(0, 0, FAR)]
                    for c in b:
                        if c.name.startswith("MHF"):
                            bad = {k for k in swept([c], UP[0:1], mounted) if tag(k) != tag(c.name)}
                        else:
                            bad = cable_blockers(c, mounted, rays, {q.name for q in mounted if q.name in ("Side walls", "Base plate (6061, 2.5 mm)") or tag(q.name) == tag(c.name)})
                        for k in sorted(bad):
                            faults.append(f"{title}: {c.name} cannot be laid in, {k} is over it")
                else:
                    ways = how
                    if how == "screw":
                        f = screws.get(b[0].name)
                        ax = {"+Z": UP, "-Z": DOWN, "+X": RIGHT, "-X": LEFT, "+Y": REAR, "-Y": FRONT}
                        ways = [ax[f["axis"]]] if f else [UP if b[0].name.startswith("Washer DIN 433") else DOWN]
                        if f:
                            d = driver(f)
                            for q in mounted:
                                if b[0].name.startswith("Screw") and "(cover" in b[0].name and q.name in panel:
                                    q = stood_up(q)
                                if fcl.collide(d, q.here, fcl.CollisionRequest(), fcl.CollisionResult()):
                                    faults.append(f"{title}: no room for the driver over {b[0].name}, {q.name} is in the way")
                    tries = []
                    for way in ways:
                        bad = {k: v for k, v in swept(b, way, [stood_up(q) if "(cover" in b[0].name and q.name in panel else q for q in mounted]).items() if not (tag(k) and tag(k) == tag(v[0])) and not ("foam liner" in k and v[0].startswith("Mac"))}
                        tries.append((way, bad))
                        if not bad:
                            used = way
                            break
                    if used is None:
                        way, bad = min(tries, key=lambda q: len(q[1]))
                        used = way
                        for k, (who, off) in sorted(bad.items()):
                            faults.append(f"{title}: {who} cannot get in, it hits {k} {np.linalg.norm(off):.1f} mm before its place")
                mounted += b
                turns += 1
                done.append(dict(parts=[p.name for p in b], way=[list(map(float, q)) for q in used]))
        out.append(dict(title=title, note=note, how=how if isinstance(how, str) else "rigid", moves=done))
        say(f"{len(out):2d}. {title}: {sum(len(q['parts']) for q in done)} parts in {turns} move{'s' if turns != 1 else ''}")
    for n in left:
        faults.append(f"left on the bench: {n}")
    return out, faults


def tag(name):
    """Parts of one antenna line may touch (plug in socket, cable in plug)."""
    name = name.removeprefix("Nut of ")
    if name.startswith(("Pigtail", "MHF4", "SMA bulkhead", "FFC", "Cover coax", "Cover plug", "Cover socket", "Lead")):
        t = name[name.find("(") + 1:name.rfind(")")].split(", ")[-1]
        return "HackRF" if t in ("HackRF radio", "Guard radio") else t
    return None


def write(steps):
    """docs/build_steps.md for people, model/build_steps.json for the 3D page."""
    out = ["# Putting the sled together", "", "Written by `scripts/assemble.py --write`, which has carried out these steps on the 3D model: every part gets to its place past everything that is there before it, "
           "and every screw has room for its driver. Nobody has built it from metal yet.", "", "| | Step | Parts | How |", "|---|---|---|---|"]
    way = {(0, 0, 1): "from above", (0, 0, -1): "from below", (-1, 0, 0): "from the left", (1, 0, 0): "from the right", (0, -1, 0): "from the front", (0, 1, 0): "from behind"}
    for k, s in enumerate(steps):
        ways = []
        for m in s["moves"] if s["how"] in ("rigid", "screw", "cable") else ():
            for q in m["way"][-1:]:
                d = "at a slant" if len(q) > 3 or len(m["way"]) > 1 else way[tuple(int(np.sign(round(x))) for x in q[:3])]
                if d not in ways:
                    ways.append(d)
        n = sum(len(m["parts"]) for m in s["moves"])
        note = s["note"].replace("|", "/")
        out.append(f"| {k + 1} | {s['title']} | {n} | {', '.join(ways).capitalize()}{'. ' if ways and note else ''}{note} |")
    (ROOT / "docs/build_steps.md").write_text("\n".join(out) + "\n")
    (ROOT / "model/build_steps.json").write_text(json.dumps(steps, indent=0) + "\n")


if __name__ == "__main__":
    bpy.ops.wm.open_mainfile(filepath=str(ROOT / "model/osint_sled.blend"))
    steps, faults = assemble()
    for f in faults:
        print("FAIL", f)
    if "--write" in sys.argv and not faults:
        write(steps)
    print("the sled can be built in this order" if not faults else f"{len(faults)} faults")
    sys.exit(bool(faults))
