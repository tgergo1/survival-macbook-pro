"""How tight are the loops round which the converters' current jumps, and do the sense lines keep away from the noise?

    python3 hardware/dock/hot_loops.py          needs KiCad's Python with numpy and scipy, works on the finished board (dock.kicad_pcb)

When a MOSFET pair switches, the current jumps from one to the other within nanoseconds; it comes from the 100 nF capacitor beside them and goes back to it. The copper of that
loop lies 0.11 mm from an unbroken ground plane, which carries the mirror image of every current. A sheet of current that far from its mirror image has the inductance
mu0 x 0.11 mm for every square it crosses. The squares are counted with the net of resistors of check_copper.py, on the outer layer alone: the real loop, which also uses the plane,
is smaller. ringing.py runs with 1.55 nH and with twice as much. Its sum has room for what is found here and for the MOSFETs' own 0.3 to 0.5 nH.

The sense lines must run as a pair from the shunt to the chip, and nowhere beside or under a switched node without a ground layer between.
"""
import math
import sys
from pathlib import Path

import pcbnew

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import check_copper as C  # noqa: E402
import placement as P  # noqa: E402

MU0, HEIGHT = 1.2566, .109                               # nH/mm, mm from the parts' face to the ground plane under it
SIMULATED = 1.55                                         # nH of copper in ringing.py's tighter case
FETS = .5                                                # nH, leads and clips of two SON 3.3 x 3.3 packages
# loop: rail, capacitor's pads, upper MOSFET, switched node, lower MOSFET
LOOPS = {"5 V converter, input side": ("VSYS", "C138", "Q12", "C5_SW1", "Q13"), "5 V converter, output side": ("+5V2", "C47", "Q14", "C5_SW2", "Q15"),
         "Mac converter, input side": ("VSYS", "C139", "Q16", "CM_SW1", "Q17"), "Mac converter, output side": ("CM_OUT", "C140", "Q18", "CM_SW2", "Q19")}
NOISY = ("C5_SW1", "C5_SW2", "CM_SW1", "CM_SW2")


def squares(board, net, src, dst):
    """On the outer layer; ground that a track cuts there goes on through the vias and the plane under it."""
    for only in (("pocket",), ("pocket", "gnd2")) if net == "GND" else (("pocket",),):
        r = C.solve(board, net, 1.0, [src], [dst], only=only)
        if r:
            return r[1] / (C.RHO / C.OUNCE)


def loops(board):
    bad = 0
    for name, (rail, cap, high, node, low) in LOOPS.items():
        n = [squares(board, rail, (cap, "1", 1), (high, "D", 1)), squares(board, node, (high, "S", 1), (low, "D", 1)), squares(board, "GND", (low, "S", 1), (cap, "2", 1))]
        if None in n:
            print(f"FAIL {name}: the loop leaves the outer layer")
            bad += 1
            continue
        nh = MU0 * HEIGHT * sum(n)
        ok = nh + FETS < 2 * SIMULATED
        bad += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {name:28} {' + '.join(f'{q:.1f}' for q in n)} squares, {nh:.2f} nH of copper, {nh + FETS:.2f} nH with the MOSFETs; simulated with {SIMULATED} and {2 * SIMULATED} nH")
    return bad


def pad_xy(board, ref, number):
    f = board.FindFootprintByReference(ref)
    return next(C.xy(q.GetPosition()) for q in f.Pads() if q.GetNumber() == number), next(q.GetNetname() for q in f.Pads() if q.GetNumber() == number)


def sense(board):
    """The tracks of each sense pair: how long, how far apart at most, and the least distance to a switched node on the same or the next layer without ground between."""
    order = list(C.LAYERS)
    solid = {"gnd1", "gnd2", "gnd3"}
    noisy = [(k, C.raster(o)) for z in board.Zones() if z.GetNetname() in NOISY for k in order if z.IsOnLayer(C.LAYERS[k]) for o in C.outlines(z.GetFilledPolysList(C.LAYERS[k]))]
    bad = 0
    tracks = {}
    for t in board.GetTracks():
        if not isinstance(t, pcbnew.PCB_VIA):
            a, b = C.xy(t.GetStart()), C.xy(t.GetEnd())
            tracks.setdefault(t.GetNetname(), []).append((next(k for k in order if C.LAYERS[k] == t.GetLayer()), a, b))
    for t, chip in (("C5", "U15"), ("CM", "U17")):
        a, b = f"{t}_CSA", f"{t}_CSB"
        length = {n: sum(math.dist(p, q) for _, p, q in tracks.get(n, [])) for n in (a, b)}
        near = 99.0
        for n in (a, b):
            for k, p, q in tracks.get(n, []):
                m = max(1, round(math.dist(p, q) / .2))
                for i in range(m + 1):
                    x, y = p[0] + (q[0] - p[0]) * i / m, p[1] + (q[1] - p[1]) * i / m
                    for kn, mask in noisy:
                        between = order[min(order.index(k), order.index(kn)) + 1:max(order.index(k), order.index(kn))]
                        if solid & set(between):
                            continue
                        js, is_ = mask.nonzero()
                        near = min(near, float((((is_ * C.H + C.X0 - x) ** 2 + (js * C.H + C.Y0 - y) ** 2) ** .5).min()))
        ok = near > .5 and abs(length[a] - length[b]) < 5
        bad += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {chip}: current sense behind its filter {length[a]:.1f} and {length[b]:.1f} mm long, {near:.1f} mm from the nearest switched copper that no ground layer hides")
    return bad


if __name__ == "__main__":
    board = pcbnew.LoadBoard(sys.argv[1] if len(sys.argv) > 1 else str(HERE / "dock.kicad_pcb"))
    sys.exit(bool(loops(board) + sense(board)))
