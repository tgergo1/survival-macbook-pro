"""Copper of a board of ours: via fields under the power areas, then every track (router.cpp), then stitching of the ground.

The figures here are the dock's. hardware/boards/build_layouts.py uses the same functions for the small boards and sets their own.
"""
import fnmatch
import math
import re
import subprocess
from collections import defaultdict
from pathlib import Path

import pcbnew

import build_schematic as SCH
import placement as P

HERE = Path(__file__).resolve().parent
OX, OY = 20.0, 90.0                         # KiCad sheet: x = OX + sled x, y = OY - sled y
nm, mm = pcbnew.FromMM, pcbnew.ToMM
LAYERS = {"lid": pcbnew.F_Cu, "gnd1": pcbnew.In1_Cu, "mid": pcbnew.In2_Cu, "deep": pcbnew.In3_Cu, "gnd3": pcbnew.In4_Cu, "low": pcbnew.In5_Cu, "gnd2": pcbnew.In6_Cu, "pocket": pcbnew.B_Cu}
ROUTED = ["lid", "mid", "deep", "low", "pocket"]   # the three ground planes stay whole: no track ever runs in them
ALL, LID, POCKET = 2 ** len(ROUTED) - 1, 1, 2 ** (len(ROUTED) - 1)
CLASS = list(SCH.CLASSES)
PLANES = ("GND", "+3V3", "+5V2", "VSYS")
STEP = 0.1
POUR_COST = {"lid": 5, "pocket": 6, "mid": 0, "deep": 5, "low": 5}      # how much dearer a track is through the copper area of another net; 0: never
STITCH = (((28, 24, 128, 38), 0.8), ((1, 1.5, 131, 57.5), 1.7))        # rectangles and how close the ground vias stand in them: closely round the two converters
PAIRS = None                                # how much dearer it is for a pair to part, and to go where only one of them fits (None: the router's own figures)
IN_PAD = 0.4                                   # vias may stand in pads at least this wide, mm: the factory fills all vias with resin and plates them over (IPC-4761 type VII), so no solder runs away
PAIR_VIA = 1.6                              # price of a via in a pair, mm of track
LID_ONLY = ()                               # net classes that may only run on the lid face
OUTSIDE = ()                                # net classes that may only run on the two faces, over ground
COVERED = {"USB": ("lid", "low", "pocket")}  # net classes that may only run where both neighbours of their layer are ground (or air)
THROUGH = {"+3V3"}                          # areas that ground vias may pierce


def plain(name):
    """The board's net of a routed piece: VSYS of "VSYS@U4.1" (a sense track) and of "VSYS#7" (one part of it on its way to the plane)."""
    return re.split("[@#]", name)[0]


def class_of(net):
    net = plain(net)
    for name, (*_, patterns) in SCH.CLASSES.items():
        if any(fnmatch.fnmatchcase(net, p) for p in patterns):
            return CLASS.index(name)
    return 0


def apart(net):
    """The copper distance the charger's nets want from everything else, and a hair more; the usual one does for all others."""
    return SCH.CLASSES["Charger"][1] + 0.005 if CLASS[class_of(net)] == "Charger" else 0


def pt(x, y):
    return pcbnew.VECTOR2I(nm(OX + x), nm(OY - y))


def xy(v):
    return mm(v.x) - OX, OY - mm(v.y)


def circle(x, y, r, n=16):
    r /= math.cos(math.pi / n)
    return [(x + r * math.cos(2 * math.pi * i / n), y + r * math.sin(2 * math.pi * i / n)) for i in range(n)]


def box(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def area_of(poly):
    return abs(sum(a * d - b * c for (a, b), (c, d) in zip(poly, poly[1:] + poly[:1]))) / 2


def text(poly):
    return f"{len(poly)} " + " ".join(f"{a:.4f} {b:.4f}" for a, b in poly)


def dist(poly, x, y):
    """Distance from a point to a polygon, negative inside."""
    d, inside = 1e9, False
    for (ax, ay), (bx, by) in zip(poly, poly[1:] + poly[:1]):
        if (ay > y) != (by > y) and x < (bx - ax) * (y - ay) / (by - ay) + ax:
            inside = not inside
        dx, dy = bx - ax, by - ay
        t = max(0, min(1, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy or 1)))
        d = min(d, math.hypot(x - ax - t * dx, y - ay - t * dy))
    return -d if inside else d


class Pad:
    def __init__(self, ref, q):
        self.ref, self.num, self.net = ref, q.GetNumber(), q.GetNetname()
        self.x, self.y = xy(q.GetPosition())
        self.hole = mm(max(q.GetDrillSize().x, q.GetDrillSize().y)) / 2
        self.wide = mm(min(q.GetSizeX(), q.GetSizeY()))
        self.shapes = {}
        for name, layer in LAYERS.items():
            if q.IsOnLayer(layer):
                s = q.GetEffectivePolygon(layer, pcbnew.ERROR_OUTSIDE)
                if s.OutlineCount():
                    o = s.Outline(0)
                    self.shapes[name] = [xy(o.CPoint(i)) for i in range(o.PointCount())]


def read_pads(fps):
    pads = [Pad(r, q) for r, f in fps.items() for q in f.Pads()]
    return [p for p in pads if p.shapes or p.hole]


def pours():
    return [(layer, net, rects) for layer, rows in P.AREAS.items() for net, rects in rows]


def cut(a, b, least=0.6):
    x0, y0, x1, y1 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    return (x0, y0, x1, y1) if x1 - x0 > least and y1 - y0 > least else None


class Vias:
    """The vias on the board so far, and whether another one fits."""
    def __init__(self, pads, edge):
        self.pads, self.edge, self.all = pads, edge, []

    def fits(self, net, x, y, r=0.25, in_pad=False, gap=0.15, tracks=()):
        room, gap = gap, lambda other: max(room, apart(net), apart(other) if other else 0)          # the charger's nets want more room than the rest
        if dist(self.edge, x, y) > -(r + 0.3) or (net != "GND" and in_rim(x, y)) or any(math.hypot(x - a, y - b) < 2.35 + r for a, b in P.HOLES):
            return False
        if any(net != n and a - r - room < x < c + r + room and b - r - room < y < d + r + room for _, n, rects in P.KEEP for a, b, c, d in rects):
            return False
        for p in self.pads:
            if abs(p.x - x) > 4 or abs(p.y - y) > 4:
                continue
            for s in p.shapes.values():
                d = dist(s, x, y)
                if d < r + (gap(p.net) if p.net != net or not p.net else 0.05) and not (in_pad and p.net == net and d < 0):
                    return False
            if p.hole and math.hypot(p.x - x, p.y - y) < p.hole + 0.5:
                return False
        if any(math.hypot(x - a, y - b) < (0.55 if plain(n) == net else r + q + gap(plain(n))) for n, a, b, q, _ in self.all):
            return False
        return all(plain(n) == net or segment(a, b, x, y) > r + w / 2 + gap(plain(n)) for n, _, a, b, w in tracks)

    def add(self, net, x, y, r=0.25, drill=0.25):
        self.all.append((net, x, y, r, drill))


def segment(a, b, x, y):
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = max(0, min(1, ((x - a[0]) * dx + (y - a[1]) * dy) / (dx * dx + dy * dy or 1)))
    return math.hypot(x - a[0] - t * dx, y - a[1] - t * dy)


def in_rim(x, y):
    m = P.RIM + 0.25
    on_tongue = P.TONGUE[0] < x < P.TONGUE[2] and y < P.Y0 + m
    return x > P.EAR[2] - 0.1 and not on_tongue and (y < P.Y0 + m or y > P.Y1 - m or x > P.X1 - m)


def fields(vias, pads):
    """Rows of vias where a surface area lies over the inner area of the same net, and under the cooling pads of the chips."""
    for q in P.FEED:
        if vias.fits(*q):
            vias.add(*q)
        else:
            print("no room for a via at", *q)
    inner = [q for q in pours() if q[0] in ("mid", "deep")]
    for layer, net, rects in pours():
        if layer in ("mid", "deep"):
            continue
        for a in rects:
            for _, n, others in inner:
                for b in others if n == net else ():
                    c = cut(a, b)
                    if not c:
                        continue
                    size = (c[2] - c[0]) * (c[3] - c[1])
                    pitch = 0.62 if 9 < size < 16 and net == "+5V2" else 0.95 if size < 16 or net == "VMAC" and size < 30 else 1.7
                    nx, ny = max(1, int((c[2] - c[0] - 0.6) / pitch)), max(1, int((c[3] - c[1] - 0.6) / pitch))
                    for i in range(nx + 1):
                        for j in range(ny + 1):
                            x, y = c[0] + 0.3 + (c[2] - c[0] - 0.6) * i / nx, c[1] + 0.3 + (c[3] - c[1] - 0.6) * j / ny
                            if vias.fits(net, x, y, gap=0.37 if pitch < 0.9 else 0.15):      # a track still passes between a close row and a pad
                                vias.add(net, x, y)
    for x, y in (q for _, rows, _ in cooling(pads, getattr(P, "COOLED", 1.4)) for q in rows):
        if vias.fits("GND", x, y, 0.225, in_pad=True):
            vias.add("GND", x, y, 0.225, 0.2)


def cooling(pads, least=0.95):
    """Every chip's middle pad on ground, at least so wide: (pad, places in even rows, any other places from the middle outwards)."""
    for p in pads:
        s = next(iter(p.shapes.values()), None)
        if not s or p.net != "GND" or p.hole or p.ref[0] != "U":
            continue
        w, h = (max(q[k] for q in s) - min(q[k] for q in s) for k in (0, 1))
        if min(w, h) < least or sum(1 for q in pads if q.ref == p.ref and q.hole):
            continue
        step, edge = (0.9, 0.5) if min(w, h) >= 1.4 else (0.551, 0.44)
        (nx, a), (ny, b) = ((int((k - edge) / step), int((k - 0.44) / 0.2)) for k in (w, h))
        rest = sorted(((i / 10, j / 10) for i in range(-a, a + 1) for j in range(-b, b + 1)), key=lambda q: (math.hypot(*q), q))
        yield p, [(p.x + (i - nx / 2) * step, p.y + (j - ny / 2) * step) for i in range(nx + 1) for j in range(ny + 1)], [(p.x + i, p.y + j) for i, j in rest]


def moats(tracks, pads):
    """Where a sense track runs through the copper area of its own net the area keeps away from it, all but at the shunt's pad: [(layer, rectangle)]."""
    ends = [min((s for p in pads if (p.ref, p.num) == b for s in p.shapes.values()), key=area_of) for _, b in P.KELVIN]
    out = []
    for name, layer, a, b, w in tracks:
        if "@" not in name:
            continue
        areas = [r for l_, net, rects in pours() if l_ == layer and net == plain(name) for r in rects]
        n = max(1, math.ceil(math.dist(a, b) / 0.4))
        for i in range(n):                    # short pieces, so that a slanting track gets a narrow moat too
            p, q = ([a[k] + (b[k] - a[k]) * j / n for k in (0, 1)] for j in (i, i + 1))
            x, y = (p[0] + q[0]) / 2, (p[1] + q[1]) / 2
            if any(r[0] - 0.2 < x < r[2] + 0.2 and r[1] - 0.2 < y < r[3] + 0.2 for r in areas) and all(dist(e, x, y) > 0.35 for e in ends):
                g = w / 2 + 0.15
                out.append((layer, (min(p[0], q[0]) - g, min(p[1], q[1]) - g, max(p[0], q[0]) + g, max(p[1], q[1]) + g)))
    return out


EVEN = 2.0                                   # mm, the most a fast USB pair's two lines may differ in length before the shorter one gets bends (12 ps)
SLOW = ("USB_DOCK_",)                       # 12 Mbit/s: no need


def even(tracks, vias, pads, edge, log=print):
    """Bends in the shorter line of every fast USB pair, where there is room for them, until both are as long. Returns {pair: (before, after)}."""
    out = {}
    fast = sorted({n[0][:-1] for n in tracks if n[0].startswith("USB_") and n[0].endswith("P") and SCH.CLASSES and CLASS[class_of(n[0])] == "USB" and not n[0].startswith(SLOW)})
    length = lambda net: sum(math.dist(a, b) for n, _, a, b, _ in tracks if n == net)
    for pair in fast:
        p, n = length(pair + "P"), length(pair + "N")
        if not n:
            continue
        need, short, first = abs(p - n), pair + ("P" if p < n else "N"), abs(p - n)
        for i in sorted(range(len(tracks)), key=lambda i: -math.dist(tracks[i][2], tracks[i][3])):
            net, layer, a, b, w = tracks[i]
            run = math.dist(a, b)
            if need <= EVEN / 2 or net != short or run < 0.9:
                continue
            ux, uy = (b[0] - a[0]) / run, (b[1] - a[1]) / run
            box_ = (min(a[0], b[0]) - 2, min(a[1], b[1]) - 2, max(a[0], b[0]) + 2, max(a[1], b[1]) + 2)
            near = [(q[2], q[3], q[4] / 2 + max(0, apart(q[0]) - 0.16)) for k, q in enumerate(tracks) if k != i and q[1] == layer and min(q[2][0], q[3][0]) < box_[2] and max(q[2][0], q[3][0]) > box_[0] and min(q[2][1], q[3][1]) < box_[3] and max(q[2][1], q[3][1]) > box_[1]]
            shapes = [(z.shapes[layer], max(0, apart(z.net) - 0.16) if z.net else 0) for z in pads if layer in z.shapes and box_[0] - 3 < z.x < box_[2] + 3 and box_[1] - 3 < z.y < box_[3] + 3]
            holes = [(x, y, r + max(0, apart(m) - 0.16)) for m, x, y, r, _ in vias.all if box_[0] < x < box_[2] and box_[1] < y < box_[3]] + [(x, y, 2.4) for x, y in P.HOLES]
            areas = [r for l_, m, rects in pours() if l_ == layer and m != "GND" for r in rects] + [r for l_, _, rects in P.KEEP if l_ == layer for r in rects]
            gap = w / 2 + 0.16

            def free(x, y):
                return dist(edge, x, y) < -0.45 and not (layer == "pocket" and in_rim(x, y)) and all(segment(c, d, x, y) > gap + h for c, d, h in near) and all(math.hypot(x - c, y - d) > gap + r for c, d, r in holes) \
                    and all(dist(s, x, y) > gap + h for s, h in shapes) and not any(r[0] - gap < x < r[2] + gap and r[1] - gap < y < r[3] + gap for r in areas)

            way, at = [a], 0.2
            while at + 0.7 <= run and need > EVEN / 2:
                best = None
                for side in (1, -1):
                    high = min(1.5, need / 2)
                    while high >= 0.3 and not best:
                        spot = lambda t, h: (a[0] + ux * t - uy * side * h, a[1] + uy * t + ux * side * h)
                        steps = int(high / 0.1) + 1
                        if all(free(*spot(t, high * k / steps)) for t in (at, at + 0.5) for k in range(2, steps + 1)) and all(free(*spot(at + 0.1 * k, high)) for k in range(6)):
                            best = [spot(at, 0), spot(at, high - 0.1), spot(at + 0.1, high), spot(at + 0.4, high), spot(at + 0.5, high - 0.1), spot(at + 0.5, 0)]
                            need -= 2 * high - 0.12
                        high -= 0.1
                    if best:
                        break
                way += best or []
                at += 1.0 if best else 0.1
            if len(way) > 1:
                way.append(b)
                pieces = [(net, layer, c, d, w) for c, d in zip(way, way[1:]) if math.dist(c, d) > 1e-6]
                tracks[i] = pieces[0]
                tracks += pieces[1:]
        out[pair] = (first, abs(length(pair + "P") - length(pair + "N")))
    log("USB pairs, difference before and after: " + ", ".join(f"{k[:-1]} {a:.1f} {b:.1f}" for k, (a, b) in out.items() if a > 0.05))
    return out


def neck(tracks, pads):
    """A charger's track gets narrower where a chip's next pin would come too near. Those pins only measure: a chip takes its few mA there."""
    done = 0
    for i, (net, layer, a, b, w) in enumerate(tracks):
        if not apart(net):
            continue
        n = max(1, math.ceil(math.dist(a, b) / 0.05))
        way = [(a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n) for k in range(n + 1)]
        near = [p.shapes[layer] for p in pads if layer in p.shapes and p.net != plain(net) and abs(p.x - a[0]) < 6 and abs(p.y - a[1]) < 6]
        d = min((dist(s, x, y) for s in near for x, y in way), default=9)
        if d < w / 2 + apart(net):
            tracks[i], done = (net, layer, a, b, max(0.15, math.floor(200 * (d - apart(net))) / 100)), done + 1
    return done


def stitch(vias, tracks, pads):
    """Ground vias wherever there is room: under the chips, closely round the two converters, whose current comes back through them, further apart elsewhere."""
    foreign = [r for _, net, rects in pours() if net not in THROUGH for r in rects] + [r for rects in getattr(P, "EMPTY", {}).values() for r in rects]
    before = len(vias.all)
    room = lambda x, y: not any(a - 0.4 < x < c + 0.4 and b - 0.4 < y < d + 0.4 for a, b, c, d in foreign)
    close = lambda x, y: [q for q in tracks if min(q[2][0], q[3][0]) - 1 < x < max(q[2][0], q[3][0]) + 1 and min(q[2][1], q[3][1]) - 1 < y < max(q[2][1], q[3][1]) + 1]
    for p, rows, rest in cooling(pads):                    # under a chip whose even rows found no room, because of parts on the other face: anywhere else under it
        shape = next(iter(p.shapes.values()))
        there = sum(q[0].startswith("GND") and dist(shape, q[1], q[2]) < 0 for q in vias.all)
        for want, anywhere in ((len(rows), False), (4, True)):                  # four of them may also pierce a supply's area; check_copper.py looks at what is left of it
            for x, y in rows + rest:
                if there < want and (anywhere or room(x, y)) and vias.fits("GND", x, y, 0.225, in_pad=True, tracks=close(x, y)):
                    vias.add("GND", x, y, 0.225, 0.2)
                    there += 1
    for (x0, y0, x1, y1), pitch in STITCH:
        for j in range(int((y1 - y0) / pitch) + 1):
            for i in range(int((x1 - x0) / pitch) + 1):
                x, y = x0 + i * pitch, y0 + j * pitch
                if not room(x, y):
                    continue
                if any(abs(x - q[1]) < 0.75 * pitch and abs(y - q[2]) < 0.75 * pitch for q in vias.all if q[0].startswith("GND")):
                    continue
                if vias.fits("GND", x, y, 0.225, tracks=close(x, y)):
                    vias.add("GND", x, y, 0.225, 0.2)
    return len(vias.all) - before


def problem(pads, vias, edge):
    """The routing task as text for router.cpp, and the net names by number."""
    kelvin, names = {}, []
    for (r, q), (s, k) in P.KELVIN:
        a = next(p for p in pads if (p.ref, p.num) == (r, q))
        b = next(p for p in pads if (p.ref, p.num) == (s, k))
        assert a.net == b.net, (r, q, a.net, b.net)
        kelvin[id(a)] = (f"{a.net}@{r}.{q}", b)
    members, surfaces = defaultdict(list), defaultdict(list)
    for p in pads:
        if p.net and p.shapes and id(p) not in kelvin:
            members[p.net].append(p)
    for layer, net, rects in pours():
        surfaces[net].append((layer, rects))
    out, number = [], {}

    def add(name, kind=0, mate=-1, cost=1.6, owner=None):
        number[name] = len(names)
        names.append(name)
        out.append(f"net {number[name]} {name} {class_of(name)} {kind} {mate} {number[owner or name]} {cost}")

    pairs = [n[:-1] for n in members if n.startswith("USB_") and n.endswith("P") and n[:-1] + "N" in members and CLASS[class_of(n)] == "USB"]
    for n in pairs:
        k = len(names)
        add(n + "P", 1, k + 1, PAIR_VIA), add(n + "N", 2, k, PAIR_VIA)
    for name, _ in kelvin.values():
        add(name)
    for n in sorted(members):
        if n not in number and (len(members[n]) > 1 or n == "GND"):
            add(n)
    mask = {n: 1 << k for k, n in enumerate(ROUTED)}
    sensed = {id(b): name for name, b in kelvin.values()}        # a shunt's pad belongs to its sense track; the current comes over the copper area
    for p in pads:
        owner = number.get(kelvin[id(p)][0] if id(p) in kelvin else sensed.get(id(p), p.net), -1)
        for name, s in p.shapes.items():
            if name in mask:
                out.append(f"poly {owner} {mask[name]} 0 {text(s)}")
        for s in list(p.shapes.values())[:1]:
            if p.wide < IN_PAD:
                out.append(f"novia 0.28 {text(s)}")
        if p.hole:
            out.append(f"poly {owner} {ALL} 0.2 {text(circle(p.x, p.y, p.hole))}")
            out.append(f"novia 0.5 {text(circle(p.x, p.y, p.hole))}")
    for net, x, y, r, drill in vias.all:
        out.append(f"poly {number[net]} {ALL} 0 {text(circle(x, y, r))}")
        out.append(f"novia 0.4 {text(circle(x, y, drill / 2))}")
    for (ax, ay), (bx, by) in zip(edge, edge[1:] + edge[:1]):
        out.append(f"poly -1 {ALL} 0.25 {text(box(min(ax, bx) - 0.01, min(ay, by) - 0.01, max(ax, bx) + 0.01, max(ay, by) + 0.01))}")
    for x, y in P.HOLES:
        out.append(f"poly {number['GND']} {LID | POCKET} 0.1 {text(circle(x, y, 2.3, 32))}")
        out.append(f"poly -1 {ALL} 0.25 {text(circle(x, y, P.HOLE_D / 2, 32))}")
    for r in rim():
        out.append(f"poly {number['GND']} {POCKET} 0 {text(box(*r))}")
    for layer, net, rects in pours():
        for r in rects:
            if layer in ("lid", "pocket"):            # the current's way: others only come in where they have a pad there, and leave by the next via
                out.append(f"cost {ROUTED.index(layer)} {number[net]} 0 {text(box(*r))}")
                out.append(f"cost -1 {number[net]} 4 {text(box(*r))}")
    for layer, net, rects in pours():
        for r in rects:
            if layer in ("lid", "pocket"):
                for p in pads:
                    if layer in p.shapes and (p.net != net or id(p) in sensed):
                        s, m = p.shapes[layer], 1.6 if p.net != net else 0.6
                        q = cut((min(a for a, _ in s) - m, min(b for _, b in s) - m, max(a for a, _ in s) + m, max(b for _, b in s) + m), r, 0.05)
                        if q:
                            out.append(f"cost {ROUTED.index(layer)} {number[net]} {POUR_COST[layer]} {text(box(*q))}")
                continue
            out.append(f"cost {ROUTED.index(layer)} {number[net]} {12 if net == '+3V3' or (net == '+5V2' and r[2] < 30) else POUR_COST[layer]} {text(box(*r))}")
    for layer, net, rects in P.KEEP:
        for r in rects:
            out.append(f"cost {ROUTED.index(layer)} {number[net]} 0 {text(box(r[0] - 0.1, r[1] - 0.1, r[2] + 0.1, r[3] + 0.1))}")
            out.append(f"cost -1 {number[net]} 1000 {text(box(r[0] - 0.3, r[1] - 0.3, r[2] + 0.3, r[3] + 0.3))}")
    for layer, rects in getattr(P, "EMPTY", {}).items():
        for r in rects:
            out += [f"cost {ROUTED.index(layer)} -1 0 {text(box(*r))}", f"novia 0.3 {text(box(*r))}"]
    for layer, net, rects in P.KEEP_TRACKS:
        for r in rects:
            out.append(f"cost {ROUTED.index(layer)} {number[net]} 0 {text(box(*r))}")
    # what is joined already: pads and via fields in the same area
    for name, k in list(number.items()):
        net = plain(name)
        if "@" in name:
            a = next(p for p in pads if kelvin.get(id(p), ("",))[0] == name)
            things = [([(n, s) for n, s in q.shapes.items() if n in mask], []) for q in (a, kelvin[id(a)][1])]
        else:
            things = [([(n, s) for n, s in q.shapes.items() if n in mask], [(q.x, q.y, n) for n in q.shapes]) for q in members[net]]
            things += [([(layer, box(r[0] + 0.25, r[1] + 0.25, r[2] - 0.25, r[3] - 0.25)) for r in rects], []) for layer, rects in surfaces[net]]
            things += [([(n, circle(x, y, r)) for n in ROUTED], [(x, y, n) for n in ROUTED]) for m, x, y, r, _ in vias.all if m == net]
        comp = list(range(len(things)))
        for i, (_, points) in enumerate(things):
            for x, y, n in points:
                for j, (shapes, _) in enumerate(things):
                    if comp[i] != comp[j] and any(m == n and dist(s, x, y) < -0.05 for m, s in shapes):
                        a, b = comp[i], comp[j]
                        comp = [b if c == a else c for c in comp]
        if net == "GND":                          # vias and pins reach the ground planes by themselves
            for i, (shapes, _) in enumerate(things):
                if len(shapes) == len(ROUTED):
                    a = comp[i]
                    comp = [-1 if c == a else c for c in comp]
            comp.append(-1)
        order = {c: i for i, c in enumerate(dict.fromkeys(comp))}
        def aim(k, c, number_):
            for q, (shapes, _) in zip(comp, things):
                if q == c:
                    out.extend(f"target {k} {number_} {ROUTED.index(n)} {text(s)}" for n, s in shapes)

        if len(order) < 2:
            continue
        if net in PLANES and "@" not in name:      # every part of it finds its own way to the plane, so that one can move without the others
            main_ = -1 if net == "GND" else max(order, key=lambda c: sum(area_of(s) for q, (shapes, _) in zip(comp, things) if q == c for _, s in shapes))
            for i, c in enumerate(q for q in order if q != main_):
                add(f"{net}#{i}", cost=0.3 if net == "GND" else 0.8, owner=net)
                aim(len(names) - 1, c, 0)
                out.append(f"target {len(names) - 1} 1 {-1 if net == 'GND' else -2} 0")
                if not i:
                    aim(len(names) - 1, main_, 1)
        else:
            for c, i in order.items():
                aim(k, c, i)
    for layer, net, rects in P.CUT_OFF:
        for r in rects:
            out.append(f"away {number[net]} {ROUTED.index(layer)} {text(box(*r))}")
    x0, y0 = math.floor(min(a for a, _ in edge)), math.floor(min(b for _, b in edge))
    nx, ny = (round((math.ceil(max(q[k] for q in edge)) - o) / STEP) + 1 for k, o in ((0, x0), (1, y0)))
    head = [f"grid {x0} {y0} {nx} {ny} {STEP}", f"layers {len(ROUTED)}"]
    head += [f"pairs {PAIRS[0]} {PAIRS[1]}"] if PAIRS else []
    head += [f"class {k} {w} {c} {3 if name == "Charger" else 1 if v > 0.4 else 2 if c > 0.12 else 0}" + (f" {LID}" if name in LID_ONLY else f" {LID | POCKET}" if name in OUTSIDE else f" {sum(1 << ROUTED.index(q) for q in COVERED[name])}" if name in COVERED else "") for k, (name, (w, c, v, _, _)) in enumerate(SCH.CLASSES.items())]
    return "\n".join(head + out) + "\n", names


def rim():
    """Where the milled wall of the pocket touches the board: nothing but ground."""
    m, x0 = P.RIM, P.EAR[2]
    tx0, _, tx1 = P.TONGUE
    return [(x0, P.Y0, tx0, P.Y0 + m), (tx1, P.Y0, P.X1, P.Y0 + m), (x0, P.Y1 - m, P.X1, P.Y1), (P.X1 - m, P.Y0, P.X1, P.Y1)]


def solve(work, rounds=12, tries=200000, price=80, learn=1, seed=1, cap=20):
    """Compile and run the router. rounds: of everybody at once, their price of a place that another net holds growing to cap at most; tries: of single nets after that; price: of a place that another net holds; learn: how fast fought-over places get dearer."""
    exe = work / "router"
    subprocess.run(["g++", "-O3", "-march=native", "-std=c++20", "-o", exe, HERE / "router.cpp"], check=True)
    with open(work / "log.txt", "w") as err:
        subprocess.run([exe, work / "task.txt", work / "result.txt", *map(str, (rounds, tries, cap, 2, price, learn, seed))], check=True, stderr=err)
