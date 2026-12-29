"""Voltage drop and loss in the dock board's power copper, worked out from the finished board (dock.kicad_pcb) on a 0.2 mm net of resistors.

    python3 hardware/dock/check_copper.py          needs KiCad's Python with numpy and scipy

35 um of copper on the outer layers and 35 um on the inner ones, at 80 C. Every via counts with a 20 um wall.
"""
import json
import math
import sys
from pathlib import Path

import numpy as np
import pcbnew
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.sparse.linalg import spsolve

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from routing import LAYERS, mm, xy  # noqa: E402

RHO = 1.72e-5 * (1 + 0.0039 * 60)           # ohm mm at 80 C
OUNCE = 0.035                               # mm
INNER = 0.035                               # mm, the layers inside
TRACKS = False                              # count the tracks too; the dock carries its power in areas
H = 0.2
X0, Y0, NX, NY = 0.0, 0.0, 670, 295
DEPTH = {"lid": 0.0, "gnd1": 0.14, "mid": 0.42, "deep": 0.67, "gnd3": 0.95, "low": 1.2, "gnd2": 1.48, "pocket": 1.62}
# net: what goes in where, and out where (A). The converters' outputs carry what the README's power table gives at most.
LOADS = {
    "VCHG": ("Charger socket to its gate", 5.0, [("J1", "A4 A9 B4 B9", 1)], [("Q2", "D", 1)]),
    "VSYS": ("48 V rail: charger gate to both converters", 5.0, [("R5", "2", 1)], [("Q16", "D", .7), ("Q12", "D", .3)]),
    "VSYS ": ("48 V rail on 5 V from the Mac's data port", 2.9, [("Q21", "S", 1)], [("Q12", "D", 1)]),
    "GC_SRC": ("Charger's gate: between its two MOSFETs", 5.0, [("Q2", "S", 1)], [("Q3", "S", 1)]),
    "GC_SNS": ("Charger's gate: MOSFET to shunt", 5.0, [("Q3", "D", 1)], [("R5", "1", 1)]),
    "VMACC ": ("5 V from the Mac's charging socket to its gate", 2.9, [("J2", "A4 A9 B4 B9", 1)], [("Q7", "D", 1)]),
    "GB_SRC": ("Charging socket's 5 V: between the two MOSFETs", 2.9, [("Q7", "S", 1)], [("Q8", "S", 1)]),
    "GB_SNS": ("Charging socket's 5 V: first barrier to shunt", 2.9, [("Q8", "D", 1)], [("R25", "1", 1)]),
    "GB_MID": ("Charging socket's 5 V: shunt to the second barrier", 2.9, [("R25", "2", 1)], [("Q20", "D", 1)]),
    "VSYS  ": ("48 V rail on 5 V from the charging socket", 2.9, [("Q20", "S", 1)], [("Q12", "D", 1)]),
    "VMACD": ("5 V from the Mac's data socket to its gate", 2.9, [("J3", "A4 A9 B4 B9", 1)], [("Q10", "D", 1)]),
    "GD_SRC": ("Data socket's 5 V: between the two MOSFETs", 2.9, [("Q10", "S", 1)], [("Q11", "S", 1)]),
    "GD_SNS": ("Data socket's 5 V: first barrier to shunt", 2.9, [("Q11", "D", 1)], [("R38", "1", 1)]),
    "GD_MID": ("Data socket's 5 V: shunt to the second barrier", 2.9, [("R38", "2", 1)], [("Q21", "D", 1)]),
    "GS_SRC": ("Mac's gate: between its two MOSFETs", 5.0, [("Q5", "S", 1)], [("Q6", "S", 1)]),
    "GS_SNS": ("Mac's gate: MOSFET to shunt", 5.0, [("Q6", "D", 1)], [("R17", "1", 1)]),
    "C5_SW1": ("5 V converter: input switch to shunt", 9.0, [("Q12", "S", 1)], [("R44", "1", 1)]),
    "CM_SW1": ("Mac converter: input switch to shunt", 6.0, [("Q16", "S", 1)], [("R56", "1", 1)]),
    "CM_OUT": ("Mac converter to its output shunt", 5.0, [("Q18", "D", 1)], [("R66", "1", 1)]),
    "VMAC": ("Mac's voltage: shunt to the port's gate", 5.0, [("R66", "2", 1)], [("Q5", "D", 1)]),
    "VMACC": ("Gate to the Mac's charging socket", 5.0, [("R17", "2", 1)], [("J2", "A4 A9 B4 B9", 1)]),
    "CM_L": ("Mac converter: shunt to coil", 6.0, [("R56", "2", 1)], [("L2", "1", 1)]),
    "CM_SW2": ("Mac converter: coil to output switch", 6.0, [("L2", "2", 1)], [("Q18", "S", 1)]),
    "C5_L": ("5 V converter: shunt to coil", 9.0, [("R44", "2", 1)], [("L1", "1", 1)]),
    "C5_SW2": ("5 V converter: coil to output switch", 9.0, [("L1", "2", 1)], [("Q14", "S", 1)]),
    "+5V2": ("5 V converter to the four load switches", 8.0, [("Q14", "D", 1)], [("U27", "5", .26), ("U28", "5", .06), ("U29", "5", .12), ("U30", "5", .56)]),
    "5V_HUB": ("Load switch to the hub's cable", 4.45, [("U30", "6", 1)], [("J7", "1 2 3 4 5 6 7 8 9 10 11", 1)]),
    "5V_KRAKEN": ("Load switch to the KrakenSDR's cable", 3.0, [("U27", "6", 1)], [("J4", "1 2 3 4 5 6 7 8", 1)]),
    "5V_HACKRF": ("Load switch to the HackRF's cable", 1.0, [("U28", "6", 1)], [("J5", "1 2 3 4", 1)]),
    "5V_LINUX": ("Load switch to the Linux computer's cable", 1.8, [("U29", "6", 1)], [("J6", "1 2 3 4", 1)]),
}


def raster(points, holes=True):
    """Grid places inside a closed outline (even-odd, so a fractured outline with its holes works)."""
    p = np.array(points)
    q = np.roll(p, -1, axis=0)
    m = np.zeros((NY, NX), bool)
    j0, j1 = max(0, int((p[:, 1].min() - Y0) / H)), min(NY - 1, int((p[:, 1].max() - Y0) / H) + 1)
    for j in range(j0, j1 + 1):
        y = Y0 + j * H + 1e-4
        k = (p[:, 1] > y) != (q[:, 1] > y)
        xs = np.sort(p[k, 0] + (y - p[k, 1]) / (q[k, 1] - p[k, 1]) * (q[k, 0] - p[k, 0]))
        for a, b in zip(xs[::2], xs[1::2]):
            i, k_ = max(0, math.ceil((a - X0) / H)), min(NX - 1, math.floor((b - X0) / H))
            m[j, i:k_ + 1] = True
    return m


def outlines(shape):
    for i in range(shape.OutlineCount()):
        o = shape.Outline(i)
        yield [xy(o.CPoint(k)) for k in range(o.PointCount())]


def solve(board, net, amps, sources, sinks, only=None):
    """only: count the copper of these layers and no other."""
    names = list(LAYERS)
    copper = np.zeros((len(names), NY, NX), bool)
    for z in board.Zones():
        if z.GetNetname() == net and not z.GetIsRuleArea():
            for k, n in enumerate(names):
                if z.IsOnLayer(LAYERS[n]):
                    for o in outlines(z.GetFilledPolysList(LAYERS[n])):
                        copper[k] |= raster(o)
    pads = {}
    for f in board.GetFootprints():
        for q in f.Pads():
            if q.GetNetname() == net:
                for k, n in enumerate(names):
                    if q.IsOnLayer(LAYERS[n]):
                        for o in outlines(q.GetEffectivePolygon(LAYERS[n])):
                            r = raster(o)
                            copper[k] |= r
                            pads.setdefault((f.GetReference(), q.GetNumber()), []).append((k, r))
    links = []
    for t in board.GetTracks():
        if t.GetNetname() == net and isinstance(t, pcbnew.PCB_VIA):
            x, y = xy(t.GetPosition())
            links.append((round((y - Y0) / H), round((x - X0) / H), math.pi * mm(t.GetDrill()) * 0.02))
        elif TRACKS and t.GetNetname() == net:
            line = pcbnew.SHAPE_POLY_SET()
            t.TransformShapeToPolygon(line, t.GetLayer(), 0, pcbnew.FromMM(0.005), pcbnew.ERROR_INSIDE)
            for o in outlines(line):
                copper[[k for k, n in enumerate(names) if LAYERS[n] == t.GetLayer()][0]] |= raster(o)
    if only:
        copper[[k for k, n in enumerate(names) if n not in only]] = False
    number = -np.ones_like(copper, dtype=int)
    number[copper] = np.arange(copper.sum())
    g = np.array([(OUNCE if n in ("lid", "pocket") else INNER) / RHO for n in names])          # siemens of one square
    a, b, c = [], [], []
    for s, t in ((number[:, :, :-1], number[:, :, 1:]), (number[:, :-1], number[:, 1:])):
        k = (s >= 0) & (t >= 0)
        a.append(s[k]), b.append(t[k]), c.append(np.broadcast_to(g[:, None, None], k.shape)[k])
    planar = sum(map(len, a))                        # the edges after these stand upright, in the vias
    for j, i, area in links:
        ks = [k for k in range(len(names)) if number[k, j, i] >= 0]
        for p, q in zip(ks, ks[1:]):
            a.append([number[p, j, i]]), b.append([number[q, j, i]]), c.append([area / RHO / (DEPTH[names[q]] - DEPTH[names[p]])])
    a, b, c = map(np.concatenate, (a, b, c))
    n = copper.sum()
    spread = lambda rows: sum((w * np.bincount(np.concatenate([number[k][r] for ref_num in nums.split() for k, r in pads[(ref, ref_num)]]), minlength=n)
                               / sum(r.sum() for ref_num in nums.split() for _, r in pads[(ref, ref_num)]) for ref, nums, w in rows), np.zeros(n))
    into, out = spread(sources), spread(sinks)
    graph = coo_matrix((c, (a, b)), (n, n)).tocsr()
    _, part = connected_components(graph, directed=False)
    main = part[np.argmax(into)]
    if (part[(into > 0) | (out > 0)] != main).any():
        return None
    keep = part == main
    lap = coo_matrix((np.concatenate([-c, -c, c, c]), (np.concatenate([a, b, a, b]), np.concatenate([b, a, a, b]))), (n, n)).tocsr()[keep][:, keep]
    v = np.zeros(n)
    load = (into - out)[keep] * amps
    idx = np.flatnonzero(keep)
    v[idx[1:]] = spsolve(lap[1:, 1:].tocsc(), load[1:])
    drop = (v * into).sum() - min((v * out_).sum() for out_ in (spread([(r, q, 1)]) for r, q, _ in sinks))
    flow = c * np.abs(v[a] - v[b])
    dense, top = flow[:planar].max() / H, float(flow[planar:].max(initial=0))
    return drop, float((c * (v[a] - v[b]) ** 2).sum()), dense, top, len(links)


def main():
    board = pcbnew.LoadBoard(sys.argv[1] if len(sys.argv) > 1 else str(HERE / "dock.kicad_pcb"))
    rows, bad = [], 0
    for net, (what, amps, sources, sinks) in LOADS.items():
        r = solve(board, net.strip(), amps, sources, sinks)
        if r is None:
            print(f"FAIL {what}: the copper of {net} is in pieces")
            bad += 1
            continue
        drop, loss, dense, via, n = r
        rows.append(dict(net=net.strip(), what=what, amps=amps, drop_mv=round(drop * 1000, 1), loss_mw=round(loss * 1000), a_per_mm=round(dense, 1), via_a=round(via, 2), vias=n))
        over = [w for w, x, most in (("voltage lost", drop, 0.15), ("a neck in the copper", dense, 25), ("one via", via, 2.2)) if x > most]
        bad += bool(over)
        print(f"{'FAIL ' + ', '.join(over) + ': ' if over else ''}{net:7} {what:48} {amps:4.1f} A  {drop * 1000:6.1f} mV {loss * 1000:6.0f} mW   at most {dense:5.1f} A/mm, {via:4.2f} A in one via")
    (HERE / "copper.json").write_text(json.dumps(rows, indent=1) + "\n")
    return bad


if __name__ == "__main__":
    sys.exit(main())
