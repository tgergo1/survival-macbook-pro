"""Can the front end's amplifier hear itself? python3 hardware/boards/crosstalk.py        (KiCad's own Python, some seconds)

The amplifier makes signals 22 dB larger and stands on a board of 42 x 15 mm between the antenna's filters and the way back to the HackRF. Whatever leaks from behind
it to before it goes round again. This adds up the leaks from the finished layout: every piece of the lines behind the amplifier against every piece of those before it.

Both faces have a ground plane 0.21 mm away, so lines on different faces do not see each other. On the same face two short pieces of line, each with its mirror image
in the ground plane, share the mutual inductance mu0 / 4 pi (1 / r - 1 / sqrt(r^2 + 4 h^2)) times their lengths. Over the wave's impedance that is the voltage which leaks
through the magnetic field, for pieces that run side by side. The electric field leaks no more than that, whatever way they run. All pieces are added as if they came
together in step, which they do not: the sum is an upper limit. A part's body counts as a line 0.5 mm above ground, a via as one 0.6 mm from its return.
"""
import math
import sys
from pathlib import Path

import numpy as np
import pcbnew

HERE = Path(__file__).resolve().parent
BEFORE = ("ANT", "ANT_AC", "SAW_IN", "SAW_OUT", "HPF_IN", "HPF_OUT", "STRAIGHT", "RX_SEL", "LNA_IN")
BEHIND = {"LNA_OUT": 0, "LIM_IN": 0, "GUARDED": -.2, "PAD_A": -1.5, "PAD_B": -3.3, "PAD_C": -4.8, "PAD_D": -6.3, "HMC_RX": -6.5, "HMC_C": -7.2, "RADIO": -7.3, "TAP": -9.5, "DET_IN": -9.6}          # dB against the amplifier's output
GAIN = {1e9: 22.5, 2e9: 22.0, 3e9: 21.4, 4e9: 20.6, 5e9: 19.6, 6e9: 18.5}          # TSS2-53LNB+, data sheet, rounded up
LIMIT = -15.0                                            # dB round the loop: far from oscillating (0), and the gain ripples by 1.6 dB at most
H, BODY, VIA = 0.21, 0.5, 0.6
EPS = 3.3                                                # effective, 0.28 mm wide over 0.21 mm
OWN = 50 * math.sqrt(EPS) / 299.8e6                      # H/m
STEP = 0.2


def pieces(board, nets):
    """(net, face, height, x, y, length, direction) of everything these nets are made of, mm."""
    mm, out = pcbnew.ToMM, []

    def line(net, face, h, a, b):
        d = math.dist(a, b)
        n = max(1, math.ceil(d / STEP))
        out.extend((net, face, h, a[0] + (b[0] - a[0]) * (k + .5) / n, a[1] + (b[1] - a[1]) * (k + .5) / n, d / n, math.atan2(b[1] - a[1], b[0] - a[0])) for k in range(n) if d)
    xy = lambda p: (mm(p.x), mm(p.y))
    for t in board.GetTracks():
        if t.GetNetname() in nets:
            if t.GetClass() == "PCB_VIA":
                out.append((t.GetNetname(), -1, VIA, *xy(t.GetPosition()), 1.6, 0.0))
            else:
                line(t.GetNetname(), t.GetLayer(), H, xy(t.GetStart()), xy(t.GetEnd()))
    for f in board.GetFootprints():
        ps = [p for p in f.Pads() if p.GetNetname() in nets]
        if len(f.Pads()) == 2:
            a, b = (f.Pads()[k] for k in (0, 1))
            mid = tuple((u + v) / 2 for u, v in zip(xy(a.GetPosition()), xy(b.GetPosition())))
            for p in ps:
                line(p.GetNetname(), f.GetLayer(), BODY, xy(p.GetPosition()), mid)
        for p in ps:
            q, s = xy(p.GetPosition()), mm(max(p.GetSize().x, p.GetSize().y))
            out.append((p.GetNetname(), f.GetLayer(), H, *q, s / 2, 0.0))
    return out


def leaks(board):
    """{(net behind, net before): share of the voltage per rad/mm, all added up, and where most of it leaks}."""
    a, b = pieces(board, BEHIND), pieces(board, BEFORE)
    A, B = (np.array([p[1:] for p in q], float) for q in (a, b))
    r2 = np.maximum((A[:, None, 2] - B[None, :, 2]) ** 2 + (A[:, None, 3] - B[None, :, 3]) ** 2, .3 ** 2)
    k = 1 / np.sqrt(r2) - 1 / np.sqrt(r2 + 4 * A[:, None, 1] * B[None, :, 1])
    m = 1e-7 / OWN * k * A[:, None, 4] * B[None, :, 4] * (1 + abs(np.cos(A[:, None, 5] - B[None, :, 5]))) / 2 * (A[:, None, 0] == B[None, :, 0])
    out = {}
    names = [p[0] for p in a], [p[0] for p in b]
    for x in dict.fromkeys(names[0]):
        for y in dict.fromkeys(names[1]):
            q = m[np.ix_([n == x for n in names[0]], [n == y for n in names[1]])]
            if q.sum():
                i, j = np.unravel_index(q.argmax(), q.shape)
                p = [r for r in a if r[0] == x][i]
                out[x, y] = (float(q.sum()), (p[3], p[4]))
    return out


def loop(board):
    """[(hertz, dB round the loop)] and the worst pairs at 2 GHz."""
    ls = leaks(board)
    beta = lambda f: 2 * math.pi * f * math.sqrt(EPS) / 299.8e9                       # rad/mm
    level = {k: v[0] * 10 ** (BEHIND[k[0]] / 20) for k, v in ls.items()}
    rows = [(f, g + 20 * math.log10(min(1, sum(level.values()) * beta(f)))) for f, g in GAIN.items()]
    worst = sorted(((20 * math.log10(v * beta(2e9)) + GAIN[2e9], *k, ls[k][1]) for k, v in level.items()), reverse=True)
    return rows, worst


if __name__ == "__main__":
    b = pcbnew.LoadBoard(sys.argv[1] if len(sys.argv) > 1 else str(HERE / "front_end/front_end.kicad_pcb"))
    rows, worst = loop(b)
    for f, db in rows:
        print(f"{f / 1e9:.0f} GHz: at most {db:.0f} dB round the loop, the gain moves by {20 * math.log10(1 / (1 - 10 ** (min(db, -.1) / 20))):.1f} dB at most")
    print("largest leaks at 2 GHz, gain included: " + ", ".join(f"{a} to {c} {db:.0f} dB" for db, a, c, _ in worst[:5]))
    bad = max(db for _, db in rows) > LIMIT
    print(f"FAIL: more than {LIMIT} dB" if bad else f"below {LIMIT:.0f} dB everywhere")
    sys.exit(bad)
