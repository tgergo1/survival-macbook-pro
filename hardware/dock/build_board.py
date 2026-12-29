"""Board layout of the dock, from the parts and nets in build_schematic.py and the places in placement.py.

Runs with the Python that KiCad 9 brings along (it needs the module pcbnew):
    python3 hardware/dock/build_board.py                all of it: dock.kicad_pcb with parts, tracks and copper areas
    python3 hardware/dock/build_board.py place          the parts only, and places.json for the 3D model
    python3 hardware/dock/build_board.py route          the copper only. While nothing has moved it takes routes.txt, the last routing that worked, as it is;
                                                       otherwise the router starts from there and does anew what no longer fits

Small parts stay where parts.txt has them as long as that place is free; delete it to place them all anew.
After a bigger change of places delete routes.txt. The router (router.cpp, compiled with g++) then starts from nothing: some minutes, and
it does not always find a way. Then give it another try with another seed and a lower cap (50) in SOLVE; four seeds side by side found one each time.
"""
import hashlib
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import pcbnew

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_schematic as SCH  # noqa: E402
import placement as P  # noqa: E402
import routing as RT  # noqa: E402
from routing import LAYERS, nm, mm, pt, xy  # noqa: E402

LIB = Path("/usr/share/kicad/footprints")
OWN = HERE / "dock.pretty"
PCB = HERE / "dock.kicad_pcb"
WORK = Path("/tmp/dock_route")
ROUTES = HERE / "routes.txt"
PARTS = HERE / "parts.txt"                   # where the small parts stood last
PLANES = {"GND", "VSYS", "+5V2", "+3V3", "VMAC", "CM_OUT", "VCHG", "VMACC", "VMACD"}
DIRS = {"N": (0, 1), "S": (0, -1), "E": (1, 0), "W": (-1, 0)}


def outline():
    """The board's edge as one closed list of points."""
    ex0, ey0, ex1, ey1 = P.EAR
    tx0, ty0, tx1 = P.TONGUE
    a = [(ex0, ey0), (ex1, ey0), (ex1, P.Y0), (tx0, P.Y0), (tx0, ty0), (tx1, ty0), (tx1, P.Y0), (P.X1, P.Y0), (P.X1, P.Y1), (ex1, P.Y1), (ex1, ey1), (ex0, ey1)]
    for y in sorted(P.PORT_Y.values(), reverse=True):              # down the left side, round every socket's cut-out
        x1 = P.PORT_X + P.CUT[1]
        a += [(ex0, y + P.CUT[0]), (x1, y + P.CUT[0]), (x1, y - P.CUT[0]), (ex0, y - P.CUT[0])]
    return a


def load(p):
    lib, name = SCH.footprint(p).split(":")
    f = pcbnew.FootprintLoad(str(OWN if lib == OWN.stem else LIB / f"{lib}.pretty"), name)
    assert f, f"{p['ref']}: no footprint {lib}:{name}"
    f.SetFPID(pcbnew.LIB_ID(lib, name))
    return f


def turn(f, want, at):
    """Rotate so that the named pads lie in the named directions from the part's origin."""
    best = None
    for a in (0, 90, 180, 270):
        f.SetOrientationDegrees(a)
        s = 0
        for n, d in want.items():
            q = [xy(q.GetPosition()) for q in f.Pads() if q.GetNumber() == n]
            assert q, f"{f.GetReference()}: no pad {n}"
            s += sum((x - at[0]) * DIRS[d][0] + (y - at[1]) * DIRS[d][1] for x, y in q) / len(q)
        if best is None or s > best[0] + 1e-6:
            best = (s, a)
    f.SetOrientationDegrees(best[1])


def court(f):
    b = f.GetCourtyard(pcbnew.B_CrtYd if f.IsFlipped() else pcbnew.F_CrtYd).BBox()
    if b.GetWidth() == 0:
        b = f.GetBoundingBox(False)
    x0, y1 = xy(b.GetPosition())
    x1, y0 = xy(b.GetEnd())
    return x0, y0, x1, y1


def hit(a, b, g=0.0):
    return a[0] < b[2] + g and b[0] < a[2] + g and a[1] < b[3] + g and b[1] < a[3] + g


class Placer:
    """Puts the small parts next to the pins they belong to."""
    sides = ("lid", "pocket")

    def __init__(self, board, parts, fps):
        self.board, self.parts, self.f = board, {p["ref"]: p for p in parts}, fps
        self.placed, self.boxes = set(), {}
        self.no = {"lid": [], "pocket": []}
        for x, y in P.HOLES:
            self.no["lid"].append((x - 2.15, y - 2.15, x + 2.15, y + 2.15))
            self.no["pocket"].append((x - 2.45, y - 2.45, x + 2.45, y + 2.45))
        self.no["lid"].append(P.COAX)
        for y in P.PORT_Y.values():
            for s in ("lid", "pocket"):
                self.no[s].append((-1, y - 6.3, 7.5, y + 6.3))
        self.no["pocket"] += POURS
        self.no["lid"] += [(15.8, 21.95, 20.3, 23.6), (29.1, 22.2, 31.7, 23.6), (44.1, 22.2, 46.7, 23.6), (57.1, 22.2, 61.7, 23.6), (60.9, 19.4, 63.1, 20.9), (56.2, 19.4, 58.7, 20.9)]      # load switch to flex contacts, and the 5 V on both sides of the hub's
        self.pads = defaultdict(list)                              # net -> [(ref, x, y, layer)]

    def put(self, ref, side, x, y, want=None, angle=None):
        f = self.f[ref]
        if f.IsFlipped() != (side == "pocket"):
            f.Flip(f.GetPosition(), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
        f.SetPosition(pt(x, y))
        if want is not None:
            turn(f, want, (x, y))
        elif angle is not None:
            f.SetOrientationDegrees(angle)

    def fix(self, ref, side):
        f = self.f[ref]
        holes = [q.GetBoundingBox() for q in f.Pads() if q.GetAttribute() != pcbnew.PAD_ATTRIB_SMD]          # pads and vias that go through to the other face
        c = [xy(p) for b in holes for p in (b.GetPosition(), b.GetEnd())]
        self.boxes[ref] = (side, court(f), (min(q[0] for q in c), min(q[1] for q in c), max(q[0] for q in c), max(q[1] for q in c)) if c else None)
        self.placed.add(ref)
        for q in f.Pads():
            if q.GetNetname():
                self.pads[q.GetNetname()].append((ref, *xy(q.GetPosition()), side))

    def drop(self, ref):
        self.placed.discard(ref)
        del self.boxes[ref]
        for n in self.pads:
            self.pads[n] = [q for q in self.pads[n] if q[0] != ref]

    def targets(self, ref):
        """[(own pad number, x, y, face, weight)] this part is drawn to."""
        near, out = P.NEAR.get(ref), []
        nets = {q.GetNumber(): q.GetNetname() for q in self.f[ref].Pads()}
        if near and isinstance(near[0], float):
            return [(n, *near, None, 3.0) for n in nets]
        if near:
            q = next(q for q in self.f[near[0]].Pads() if q.GetNumber() == near[1])
            x, y = xy(q.GetPosition())
            n = next((k for k, v in nets.items() if v == q.GetNetname()), None)
            assert n, f"{ref}: {near} is on another net"
            return [(n, x, y, "pocket" if self.f[near[0]].IsFlipped() else "lid", 3.0)]
        for n, net in nets.items():
            if net in PLANES or not net:
                continue
            c = [q for q in self.pads[net] if q[0] != ref]
            if c:
                out.append((n, c, None, None, 1.5 if len(c) == 1 else 1.0))
        return out

    def inside(self, side, x0, y0, x1, y1):
        """Is this courtyard on the board, clear of its edge?"""
        m = P.RIM + 0.1 if side == "pocket" else 0.4
        tx0, ty0, tx1 = P.TONGUE
        return ((x0 >= 7.6) & (x1 <= P.X1 - m) & (y0 >= P.Y0 + m) & (y1 <= P.Y1 - m)) | ((x0 >= tx0 + .5) & (x1 <= tx1 - .5) & (y0 >= ty0 + .5) & (y1 <= P.Y1 - m))

    def best(self, ref, reach=14.0, step=0.25):
        """Cheapest free place: (cost, face, x, y, angle)."""
        tg = self.targets(ref)
        if not tg:
            return None
        ends = [q[1:] for t in tg for q in (t[1] if isinstance(t[1], list) else [(0, t[1], t[2])])]
        k = np.arange(-int(reach / step), int(reach / step) + 1) * step
        gx, gy = np.meshgrid(k, k)
        disc = np.hypot(gx, gy) <= reach
        seeds = {(round(q[0]), round(q[1])) for q in ends}
        c0 = np.unique(np.concatenate([np.c_[gx[disc] + a, gy[disc] + b] for a, b in seeds]), axis=0)
        f, ans = self.f[ref], None
        for side in self.sides:
            for ang in (0, 90, 180, 270):
                self.put(ref, side, 0, 0, angle=ang)
                b0, own = court(f), {q.GetNumber(): xy(q.GetPosition()) for q in f.Pads()}
                x, y = c0[:, 0], c0[:, 1]
                c = np.zeros(len(x))
                for num, tx, ty, face, w in tg:
                    px, py = own[num][0] + x, own[num][1] + y
                    if isinstance(tx, list):
                        c += w * np.min([np.hypot(px - q[1], py - q[2]) + (1.2 if q[3] != side else 0) for q in tx], axis=0)
                    else:
                        c += w * (np.hypot(px - tx, py - ty) + (2.0 if face and face != side else 0))
                boxes = [(q, 0.0) for q in self.no[side]] + [(q, ROOM if r in CROWDED else GAP) for r, (s, q, _) in self.boxes.items() if s == side] + [(q, GAP) for s, _, q in self.boxes.values() if q and s != side]
                if ans is not None:
                    keep = c < ans[0] - 1e-6
                    x, y, c = x[keep], y[keep], c[keep]
                ok = np.ones(len(x), bool)
                bx0, by0, bx1, by1 = b0[0] + x, b0[1] + y, b0[2] + x, b0[3] + y
                for q, g in boxes:
                    ok &= ~((bx0 < q[2] + g) & (q[0] < bx1 + g) & (by0 < q[3] + g) & (q[1] < by1 + g))
                ok &= self.inside(side, bx0, by0, bx1, by1)
                if ok.any():
                    i = np.argmin(np.where(ok, c, 1e9))
                    ans = (float(c[i]), side, float(x[i]), float(y[i]), ang)
        return ans


PLACER = Placer
SOLVE = dict(rounds=300, cap=200, price=200, learn=2, seed=5)            # values for routing.solve(): many rounds at a high price, so that a few new tracks find room among the old ones
CROWDED = ("U1", "U2", "U5", "U6", "U11", "U12", "U20", "U32", "U4", "U8", "U9", "U14")
GAP, ROOM = 0.3, 0.55                                  # between courtyards of small parts, and round a chip with many pins: for tracks and vias
# faces of the pocket side that belong to the copper of the power path: no small parts here
POURS = [(8.2, 20.4, 28.6, 24.6), (8.2, 32.0, 28.6, 36.7), (8.2, 37.0, 18.8, 40.8), (18.7, 37.6, 31.0, 42.4), (8.2, 48.7, 31.0, 53.3), (26.8, 24.0, 28.6, 37.0), (28.6, 27.0, 74.0, 35.2), (74.0, 27.0, 126.5, 35.6), (62.0, 22.8, 74.0, 37.8), (63.6, 37.0, 69.4, 47.8), (109.6, 35.0, 112.0, 48.6), (31.0, 49.8, 34.4, 52.2)]


def build():
    parts = SCH.all_parts()
    board = pcbnew.BOARD()
    board.SetCopperLayerCount(len(LAYERS))
    nets, fps = {}, {}
    for n in sorted({n for p in parts for n in p["nets"].values()}):
        nets[n] = pcbnew.NETINFO_ITEM(board, n)
        board.Add(nets[n])
    root, sheet_of = SCH.uid("root"), {p["ref"]: SCH.uid(f, "sheet") for f, _, g in SCH.SHEETS for _, ps in g for p in ps}
    for p in parts:
        f = load(p)
        f.SetReference(p["ref"])
        f.SetValue(p["value"] + (f" ({p['note']})" if p["note"] and p["note"] != "60 V" else ""))
        f.SetPath(pcbnew.KIID_PATH(f"/{sheet_of[p['ref']]}/{SCH.uid(p['ref'])}"))
        board.Add(f)
        for q in f.Pads():
            net = p["nets"].get(q.GetNumber())
            if net:
                q.SetNet(nets[net])
        for q in list(f.GraphicalItems()):       # parts stand too close for any print between them: names stay on the drawing layer
            if q.GetLayer() == pcbnew.F_SilkS:
                q.SetLayer(pcbnew.F_Fab)
        for q in (f.Reference(), f.Value()):
            q.SetLayer(pcbnew.F_Fab)
        f.Value().SetVisible(False)
        f.Reference().SetTextSize(pcbnew.VECTOR2I(nm(0.5), nm(0.5))), f.Reference().SetTextThickness(nm(0.08)), f.Reference().SetPosition(f.GetPosition())
        fps[p["ref"]] = f
    o = outline()
    for a, b in zip(o, o[1:] + o[:1]):
        s = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_SEGMENT)
        s.SetStart(pt(*a)), s.SetEnd(pt(*b)), s.SetLayer(pcbnew.Edge_Cuts), s.SetWidth(nm(0.1))
        board.Add(s)
    for k, (x, y) in enumerate(P.HOLES):
        h = pcbnew.FootprintLoad(str(LIB / "MountingHole.pretty"), "MountingHole_2.2mm_M2_ISO7380")
        h.SetReference(f"H{k + 1}"), h.Value().SetVisible(False), h.Reference().SetLayer(pcbnew.F_Fab), h.SetPosition(pt(x, y)), h.SetBoardOnly(True), h.SetExcludedFromBOM(True), h.SetExcludedFromPosFiles(True)
        board.Add(h)
    return board, parts, fps


def place(board, parts, fps, log=print):
    pl = PLACER(board, parts, fps)
    for ref, (side, x, y, want) in P.FIXED.items():
        pl.put(ref, side, x, y, want)
        pl.fix(ref, side)
    refs = list(pl.boxes)
    for i, a in enumerate(refs):
        for b in refs[i + 1:]:
            (sa, qa, ta), (sb, qb, tb) = pl.boxes[a], pl.boxes[b]
            if (sa == sb and hit(qa, qb, -0.02)) or (sa != sb and ((ta and hit(ta, qb)) or (tb and hit(qa, tb)))):
                log(f"overlap {a} {b}: {[round(v, 2) for v in qa]} {[round(v, 2) for v in qb]}")
    kept = {}
    for ref, side, x, y, ang in map(str.split, PARTS.read_text().splitlines() if PARTS and PARTS.exists() else ()):       # who has a free place already stays there, so that the tracks fit too
        if ref in fps and ref not in P.FIXED:
            pl.put(ref, side, float(x), float(y), angle=float(ang))
            box = court(fps[ref])
            if all(ref_ == ref or s != side or not hit(box, q, 0.2) for ref_, (s, q, _) in pl.boxes.items()) and not any(t and hit(box, t, 0.2) for _, _, t in pl.boxes.values()) and not any(hit(box, q) for q in pl.no[side]) and pl.inside(side, *(np.float64(v) for v in box)):
                pl.fix(ref, side)
                kept[ref] = 0
    for ref in [q["ref"] for q in parts if q["ref"] in P.NEAR and q["ref"] not in pl.boxes] if kept else ():      # one that must stand by its pin may push resistors away
        light = {q: pl.boxes.pop(q) for q in list(kept) if q[0] == "R" and q not in P.NEAR}
        q = pl.best(ref)
        if q:
            pl.put(ref, *q[1:4], angle=q[4])
            pl.fix(ref, q[1])
            kept[ref] = 0
        for n, b in light.items():
            pl.boxes[n] = b
            if q and b[0] == q[1] and hit(b[1], pl.boxes[ref][1], GAP - 0.01):
                pl.drop(n)
                del kept[n]
    log(f"{len(kept)} small parts stay where they were")
    todo = [p["ref"] for p in parts if p["ref"] not in P.FIXED and p["ref"] not in kept]
    size = lambda r: (lambda b: (b[2] - b[0]) * (b[3] - b[1]))(court(fps[r]))
    todo.sort(key=lambda r: (r not in P.NEAR, -size(r)))
    wait, total = todo, {}
    while wait:
        later = []
        for r in wait:
            q = pl.best(r) or pl.best(r, reach=24)
            if q is None:
                later.append(r)
                continue
            pl.put(r, *q[1:4], angle=q[4])
            pl.fix(r, q[1])
            total[r] = q[0]
        if len(later) == len(wait):
            log("no place for", later)
            break
        wait = later
    for _ in range(2):                       # everyone once more, now that the others stand
        for r in sorted(total, key=lambda r: -total[r]):
            pl.drop(r)
            q = pl.best(r) or pl.best(r, reach=24)
            pl.put(r, *q[1:4], angle=q[4])
            pl.fix(r, q[1])
            total[r] = q[0]
        log(f"wire to small parts: {sum(total.values()):.0f} mm")
    if PARTS:
        PARTS.write_text("".join(f"{r} {'pocket' if fps[r].IsFlipped() else 'lid'} {xy(fps[r].GetPosition())[0]:.3f} {xy(fps[r].GetPosition())[1]:.3f} {fps[r].GetOrientationDegrees():g}\n" for r in [*kept, *total]))
    log("farthest from their pins:", ", ".join(f"{r} {total[r]:.1f}" for r in sorted(total, key=lambda r: -total[r])[:16]))
    return pl




def ring(pts):
    c = pcbnew.SHAPE_LINE_CHAIN()
    for x, y in pts:
        c.Append(pt(x, y))
    c.SetClosed(True)
    return c


def area(board, net, layers, rects=None, pts=None, prio=0, no=None, name=""):
    """A copper area, or with no=("tracks", "vias", ...) an area that forbids these."""
    z = pcbnew.ZONE(board)
    ls = pcbnew.LSET()
    for q in layers:
        ls.AddLayer(LAYERS[q])
    z.SetLayerSet(ls)
    shape = z.Outline()
    for x0, y0, x1, y1 in rects or ():
        shape.AddOutline(ring([(x0, y0), (x1, y0), (x1, y1), (x0, y1)]))
    if pts:
        shape.AddOutline(ring(pts))
    shape.Simplify()
    z.SetZoneName(name)
    if no:
        z.SetIsRuleArea(True)
        z.SetDoNotAllowTracks("tracks" in no), z.SetDoNotAllowVias("vias" in no), z.SetDoNotAllowPads("pads" in no), z.SetDoNotAllowCopperPour("fill" in no), z.SetDoNotAllowFootprints(False)
    else:
        z.SetNet(board.FindNet(net))
        z.SetAssignedPriority(prio)
        z.SetLocalClearance(nm(0.2 if net != "GND" else 0.16))
        z.SetMinThickness(nm(0.2))
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_FULL if net != "GND" else pcbnew.ZONE_CONNECTION_THERMAL)
        z.SetThermalReliefGap(nm(0.18)), z.SetThermalReliefSpokeWidth(nm(0.3))
        z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
    board.Add(z)
    return z


def bare(board):
    """Takes the solder mask off where the board touches metal, so that its ground does: on the pocket's wall and under the screws. Gold on aluminium closes the shield; mask would leave a gap."""
    for x0, y0, x1, y1 in RT.rim():
        q = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_RECT)
        q.SetStart(pt(x0 + .25, y0 + .25)), q.SetEnd(pt(x1 - .25, y1 - .25)), q.SetFilled(True), q.SetWidth(0), q.SetLayer(pcbnew.B_Mask)
        board.Add(q)
    for x, y in P.HOLES:
        for layer in (pcbnew.F_Mask, pcbnew.B_Mask):
            q = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_CIRCLE)
            q.SetCenter(pt(x, y)), q.SetEnd(pt(x + 1.8, y)), q.SetFilled(False), q.SetWidth(nm(.6)), q.SetLayer(layer)          # a ring: the hole itself has no net
            board.Add(q)


def zones(board):
    for layer, rows in P.AREAS.items():
        for net, rects in rows:
            area(board, net, [layer], rects, prio=5, name=net)
    for layer in LAYERS:
        area(board, "GND", [layer], pts=outline(), name=f"GND {layer}")
    # the milled wall of the pocket touches the board here: nothing but ground
    for k, r in enumerate(RT.rim()):
        area(board, None, ["pocket"], [r], no=("nothing",), name=f"rim {k + 1}")
    bare(board)
    for layer, rects in getattr(P, "EMPTY", {}).items():
        area(board, None, [layer], rects, no=("tracks", "vias", "fill"), name=f"empty {layer}")
    for k, (x, y) in enumerate(P.HOLES):
        c = [(x + 2.35 * math.cos(math.pi * i / 12), y + 2.35 * math.sin(math.pi * i / 12)) for i in range(24)]
        area(board, None, ["lid", "pocket"], pts=c, no=("nothing",), name=f"screw {k + 1}")


def save(board):
    pcbnew.SaveBoard(str(PCB), board, True)           # True: leave dock.kicad_pro with the design rules alone


def stub(t, tracks, vias, pads):
    """Is this a last step of a track, shorter than 0.3 mm, that leads nowhere? Or one that lies in the copper of another track with both ends?"""
    net, layer, a, b, _ = t
    if math.dist(a, b) > .3:
        return False
    if any(u is not t and u[1] == layer and u[0] == net and math.dist(u[2], u[3]) > .3 and max(RT.segment(u[2], u[3], *q) for q in (a, b)) < u[4] / 2 - .002 for u in tracks if min(u[2][0], u[3][0]) - 1 < a[0] < max(u[2][0], u[3][0]) + 1):
        return True
    def held(q):
        return any(u is not t and u[1] == layer and RT.plain(u[0]) == RT.plain(net) and RT.segment(u[2], u[3], *q) < .02 for u in tracks if min(u[2][0], u[3][0]) - 1 < q[0] < max(u[2][0], u[3][0]) + 1) \
            or any(RT.plain(v[0]) == RT.plain(net) and math.dist(q, v[1:3]) < v[3] for v in vias.all) or any(p.net == RT.plain(net) and math.dist(q, (p.x, p.y)) < 2.5 for p in pads)
    return not (held(a) and held(b))


def start_routing(board, log=print):
    """Everything but the tracks: empty board, via fields, and the task for the router."""
    for q in [*board.GetTracks(), *board.Zones(), *(d for d in board.GetDrawings() if d.GetLayer() in (pcbnew.F_Mask, pcbnew.B_Mask))]:
        board.Delete(q)
    pads, edge = RT.read_pads({f.GetReference(): f for f in sorted(board.GetFootprints(), key=lambda f: f.GetReference())}), outline()
    vias = RT.Vias(pads, edge)
    RT.fields(vias, pads)
    task, names = RT.problem(pads, vias, edge)
    log(f"{len(vias.all)} vias in fields, {len(names)} nets to route")
    WORK.mkdir(exist_ok=True)
    old = ROUTES.read_text().splitlines(True) if ROUTES.exists() else []
    known = f"task {hashlib.sha1(task.encode()).hexdigest()}\n"
    (WORK / "task.txt").write_text(task + "".join(l for l in old if l.startswith("was ")))
    return pads, vias, names, known, known in old[:1]


def route(board, log=print, solve=True):
    pads, vias, names, task, solved = start_routing(board, log)
    if solve and solved:                      # the very task that routes.txt answers
        number = {n: i for i, n in enumerate(names)}
        lines = [f"{w[2]} {number[w[1]]} {' '.join(w[3:])}" + (f" {list(SCH.CLASSES.values())[RT.class_of(w[1])][0]}" if w[2] == "seg" else "") for w in map(str.split, ROUTES.read_text().splitlines()) if w[0] == "was"]
        log("nothing has moved: the tracks of routes.txt")
    else:
        if solve:
            RT.solve(WORK, **SOLVE)
        lines = (WORK / "result.txt").read_text().splitlines()
    tracks, bad = [], []
    for w in map(str.split, lines):
        net = names[int(w[1])]
        if w[0] == "seg":
            tracks.append((net, RT.ROUTED[int(w[2])], (float(w[3]), float(w[4])), (float(w[5]), float(w[6])), float(w[7])))
        elif w[0] == "via":
            _, _, d, h, _ = list(SCH.CLASSES.values())[RT.class_of(net)]
            vias.add(net, float(w[2]), float(w[3]), d / 2, h)
        else:
            bad.append((w[0], net))
    if not bad:
        ROUTES.write_text(task + "".join(f"was {names[int(w[1])]} {w[0]} {' '.join(w[2:7] if w[0] == 'seg' else w[2:4])}\n" for w in map(str.split, lines)))
    tracks = [t for t in tracks if not stub(t, tracks, vias, pads)]
    seen, once = set(), []
    for v in vias.all:                        # parts of the ground may share a via
        if (RT.plain(v[0]), v[1], v[2]) not in seen:
            seen.add((RT.plain(v[0]), v[1], v[2])), once.append(v)
    vias.all = once
    log(f"{len(tracks)} tracks, {len(vias.all)} vias, not solved: {bad}")
    RT.neck(tracks, pads)
    RT.even(tracks, vias, pads, outline(), log)
    log(f"{RT.stitch(vias, tracks, pads)} more ground vias")
    for net, layer, a, b, width in tracks:
        q = pcbnew.PCB_TRACK(board)
        q.SetStart(pt(*a)), q.SetEnd(pt(*b)), q.SetWidth(nm(width)), q.SetLayer(LAYERS[layer]), q.SetNet(board.FindNet(RT.plain(net)))
        board.Add(q)
    for f in board.GetFootprints():            # cooling pads and the MOSFETs' ground pins stand in full copper
        for q in f.Pads():
            w, h = mm(q.GetBoundingBox().GetWidth()), mm(q.GetBoundingBox().GetHeight())
            if q.GetNetname() == "GND" and ((f.GetReference()[0] == "U" and min(w, h) > 1.4) or f.GetReference()[0] == "Q"):
                q.SetLocalZoneConnection(pcbnew.ZONE_CONNECTION_FULL)
    for net, x, y, r, drill in vias.all:
        q = pcbnew.PCB_VIA(board)
        q.SetPosition(pt(x, y)), q.SetWidth(nm(2 * r)), q.SetDrill(nm(drill)), q.SetNet(board.FindNet(RT.plain(net)))
        board.Add(q)
    zones(board)
    for k, (layer, r) in enumerate(RT.moats(tracks, pads)):
        area(board, None, [layer], [r], no=("fill",), name=f"sense {k + 1}")
    return tracks, vias, bad


# Bodies of the parts, mm, as the footprint lies unturned: width, depth and the most they may be high (makers' drawings)
OFF_CENTRE = ("SIM_nano", "microSD_HYC")          # their bodies are not centred on the pads
BODY = {"D_SMB": (4.6, 3.95, 2.62), "RUK0020B": (3, 3, 0.8), "NexFET": (3.3, 3.3, 0.9), "VQFN-32": (4, 4, 1.0), "SOIC-8": (4.9, 3.9, 1.75), "C_0402": (1.0, 0.5, 0.6), "C_0603": (1.6, 0.8, 0.95), "C_1206": (3.2, 1.6, 1.8),
        "C_0805": (2.0, 1.25, 1.45), "R_0402": (1.0, 0.5, 0.4), "DFN-14": (4, 3, 0.8), "R_2512": (6.35, 3.2, 0.8), "SOD-323": (1.7, 1.25, 1.0), "C_1210": (3.2, 2.5, 2.8), "7343-43": (7.3, 4.3, 4.3), "SOT-23-5": (1.6, 2.9, 1.45),
        "SOT-23": (1.3, 2.9, 1.12), "HTSSOP-38": (4.4, 9.7, 1.2), "IHLP-5050": (13.2, 12.9, 3.5), "SOT-353": (1.25, 2.0, 1.1), "LQFP-48": (7, 7, 1.6), "SSOP-16": (3.9, 4.9, 1.75), "PCM12": (6.7, 2.7, 1.5),
        "LED_0603": (1.6, 0.8, 0.8), "RPW0010A": (2, 2, 0.8), "MSOP-10": (3, 3, 1.1), "QFN-36": (6, 6, 1.0), "Crystal_SMD_3225": (3.2, 2.5, 0.8), "TDSON-8": (6.15, 5.15, 1.1), "VEB0006A": (1.6, 1.6, 0.6),
        "R_1206": (3.2, 1.6, 0.9), "R_0805": (2.0, 1.25, 0.65), "R_0603": (1.6, 0.8, 0.55),
        "SOT-363": (1.25, 2.0, 1.1), "PowerPAK_SO-8": (6.15, 5.15, 1.12), "WLCSP-4": (0.9, 0.9, 0.63), "SOT-583": (1.6, 2.1, 0.6), "SOT-563": (1.6, 1.6, 0.6), "7343-31": (7.3, 4.3, 3.1), "SWPA4018": (4, 4, 1.8)}


DRAWN = ("Hirose", "USB_C", "SWD", "MountingHole")


def bodies(board):
    """places.json for the 3D model: outline, screws and every part's body, but not the flex connectors and USB sockets, which the model draws itself."""
    rows = []
    for f in sorted(board.GetFootprints(), key=lambda f: f.GetReference()):
        name = str(f.GetFPID().GetLibItemName())
        size = next((v for k, v in BODY.items() if k in name), None)
        if not size:
            assert name.startswith(DRAWN), name
            continue
        w, d, h = size
        if round(f.GetOrientationDegrees()) % 180:
            w, d = d, w
        x, y = xy(f.GetPosition())
        if name.startswith(OFF_CENTRE):
            x, y = xy(pcbnew.BOX2I.GetCenter(next(q for q in f.GraphicalItems() if q.GetShape() == pcbnew.SHAPE_T_RECTANGLE and q.GetLayer() in (pcbnew.F_Fab, pcbnew.B_Fab)).GetBoundingBox()))
        rows.append([f.GetReference(), "pocket" if f.IsFlipped() else "lid", round(x, 2), round(y, 2), w, d, h])
    edge = [[round(v, 3) for v in q] for q in outline()]
    (HERE / "places.json").write_text('{"outline": ' + json.dumps(edge) + ',\n "holes": ' + json.dumps(P.HOLES) + ',\n "parts": [\n' + ",\n".join("  " + json.dumps(r) for r in rows) + "\n ]}\n")


if __name__ == "__main__":
    what = sys.argv[1:] or ["place", "route"]
    if "place" in what:
        b_, parts_, f_ = build()
        place(b_, parts_, f_)
        save(b_)
        bodies(b_)
    if "task" in what:
        start_routing(pcbnew.LoadBoard(str(PCB)))
    if "route" in what or "draw" in what:          # draw: with the router's last result
        b_ = pcbnew.LoadBoard(str(PCB))
        route(b_, solve="route" in what)
        save(b_)
        b_ = pcbnew.LoadBoard(str(PCB))            # read back, so that the filling knows the net classes
        pcbnew.ZONE_FILLER(b_).Fill(b_.Zones())
        save(b_)
