"""Impedance of the boards' radio lines and USB pairs on the factory's own layer stacks: python hardware/impedance.py

A cross-section of the line is solved as a field problem (Laplace, finite differences on a graded net), once with the materials and once in air:
Z = 1 / (c * sqrt(C * C_air)). Beside the line runs the ground area of its own layer, over it lies the solder mask.
Stacks: JLCPCB's impedance-controlled ones, prepreg thickness and dielectric constant as its calculator lists them.
"""
import math
import sys

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import spsolve

STACKS = {"3313": (0.0994, 4.1), "7628": (0.2104, 4.4), "2116": (0.1090, 4.16)}          # prepreg between the outer and the first inner layer: mm, dielectric constant
# A line inside the board: the ground plane under it and the one over it, mm and dielectric constant each. The dock's sixth layer in JLCPCB's 8-layer stack of 1.6 mm with 2116
# and 1 oz inside: 0.25 mm of core on one side, two sheets of 2116 on the other
BURIED = {"2116 inside": ((0.250, 4.23), (0.218, 4.16))}
INNER = 0.030                                                    # copper of an inner layer, mm
COPPER, MASK, MASK_ER = 0.035, 0.02, 3.8
# line: stack, width, gap between the pair (None: a single line), distance to the ground area beside it, wanted ohm, tolerance
LINES = {
    "Radio, modem, LoRa and Flipper Zero": ("3313", 0.15, None, 0.16, 50, 0.10),
    "Radio, HackRF front end": ("7628", 0.28, None, 0.16, 50, 0.10),
    "USB pair, the seven small boards": ("3313", 0.15, 0.15, 0.16, 90, 0.15),
    "USB pair, dock, outer faces": ("2116", 0.15, 0.15, 0.16, 90, 0.15),
    "USB pair, dock, inside": ("2116 inside", 0.15, 0.15, 0.16, 90, 0.15),
}


def graded(marks, fine, reach):
    """Net lines: every mark is one, close together near the marks, wider with the distance."""
    pts = sorted(marks)
    out = []
    for a, b in zip(pts, pts[1:]):
        x, left, right = [a], [], []
        s, p, q = fine, a, b
        while q - p > 2 * s:
            p, q = p + s, q - s
            left.append(p), right.append(q)
            s = min(s * 1.25, reach)
        out += x + left + ([(p + q) / 2] if q - p > 1.2 * s else []) + right[::-1]
    return np.array(sorted(set(np.round(out + [pts[-1]], 7))))


def capacitance(width, gap, side, h, er, mask=True, odd=True, over=None):
    """F/m of one line to everything at 0 V. With a gap: one line of a pair in opposite phase, the middle between them is at 0 V.
    over: (mm, dielectric constant) of the layer between the line and a second ground plane over it, for a line inside the board."""
    x0 = gap / 2 if gap else 0.0                       # half of the picture: the other one is its mirror image
    x1 = x0 + width if gap else width / 2
    far = x1 + side
    t = INNER if over else COPPER
    xs = graded([0, *([x0] if gap else []), x1, far, far + 2.0], 0.004, 0.1)
    ys = graded([0, h, h + t, h + t + over[0]] if over else [0, h, h + t, h + t + MASK, h + 6.0], 0.004, 0.25)
    nx, ny = len(xs), len(ys)
    cx, cy = (xs[1:] + xs[:-1]) / 2, (ys[1:] + ys[:-1]) / 2
    eps = np.ones((ny - 1, nx - 1))
    eps[cy < h] = er
    if over:
        eps[cy > h] = over[1]
    elif mask:
        eps[(cy > h) & (cy < h + MASK)] = MASK_ER                                               # between the copper
        eps[np.ix_((cy > h) & (cy < h + t + MASK), (cx > x0 - MASK) & (cx < x1 + MASK) | (cx > far - MASK))] = MASK_ER       # round it
    v = np.full((ny, nx), np.nan)
    X, Y = np.meshgrid(xs, ys)
    v[(Y == 0) | (Y == ys[-1]) | (X == xs[-1])] = 0
    on = (Y > h - 1e-6) & (Y < h + t + 1e-6)
    v[on & (X > far - 1e-6)] = 0
    v[on & (X > x0 - 1e-6) & (X < x1 + 1e-6)] = 1
    if gap and odd:
        v[X == 0] = 0
    n = nx * ny
    idx = np.arange(n).reshape(ny, nx)
    dx, dy = np.diff(xs), np.diff(ys)
    e = np.zeros((ny + 1, nx + 1))
    e[1:-1, 1:-1] = eps
    ddx, ddy = np.r_[0, dx, 0], np.r_[0, dy, 0]
    gh = (e[:-1, 1:-1] * ddy[:-1, None] + e[1:, 1:-1] * ddy[1:, None]) / 2 / dx[None, :]        # between neighbours in x
    gv = (e[1:-1, :-1] * ddx[None, :-1] + e[1:-1, 1:] * ddx[None, 1:]) / 2 / dy[:, None]        # and in y
    a = np.r_[idx[:, :-1].ravel(), idx[:-1].ravel()]
    b = np.r_[idx[:, 1:].ravel(), idx[1:].ravel()]
    g = np.r_[gh.ravel(), gv.ravel()]
    m = coo_matrix((np.r_[g, g, -g, -g], (np.r_[a, b, a, b], np.r_[a, b, b, a])), (n, n)).tocsr()
    fixed = ~np.isnan(v.ravel())
    sol = np.where(fixed, v.ravel(), 0.0)
    free = ~fixed
    sol[free] = spsolve(m[free][:, free].tocsc(), -(m[free][:, fixed] @ sol[fixed]))
    energy = sol @ (m @ sol)
    return 8.854e-12 * energy * (1 if gap else 2)


def impedance(stack, width, gap=None, side=0.16):
    """Ohm of a single line, or of a pair between its two lines; and the dielectric constant the wave sees."""
    if stack in BURIED:
        (h, er), over = BURIED[stack]
        c, air = capacitance(width, gap, side, h, er, over=over), capacitance(width, gap, side, h, 1.0, over=(over[0], 1.0))
    else:
        h, er = STACKS[stack]
        c, air = capacitance(width, gap, side, h, er), capacitance(width, gap, side, h, 1.0, mask=False)
    return (2 if gap else 1) / (299792458 * math.sqrt(c * air)), c / air


def main():
    failed = 0
    h, er = 0.5, 4.4                                       # the program's own test: a wide-open microstrip has a known answer (Hammerstad and Jensen, about 1 %)
    global COPPER
    keep, COPPER = COPPER, 0.001
    u = 1.0 / h
    a, b = 1 + math.log((u**4 + (u / 52)**2) / (u**4 + .432)) / 49 + math.log(1 + (u / 18.1)**3) / 18.7, .564 * ((er - .9) / (er + 3))**.053
    ee = (er + 1) / 2 + (er - 1) / 2 * (1 + 10 / u)**(-a * b)
    book = 376.73 / (2 * math.pi) * math.log((6 + (2 * math.pi - 6) * math.exp(-(30.666 / u)**.7528)) / u + math.sqrt(1 + 4 / u**2)) / math.sqrt(ee)
    got = 1 / (299792458 * math.sqrt(capacitance(1.0, None, 4.0, h, er, mask=False) * capacitance(1.0, None, 4.0, h, 1.0, mask=False)))
    COPPER = keep
    print(f"test: 1 mm over 0.5 mm of 4.4: {got:.1f} ohm, formula {book:.1f} ohm")
    failed += abs(got / book - 1) > 0.03
    for name, (stack, w, gap, side, want, tol) in LINES.items():
        z, e = impedance(stack, w, gap, side)
        ok = abs(z / want - 1) <= tol
        failed += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {name}: {w} mm{f' and {gap} mm apart' if gap else ''} on {STACKS[stack][0] if stack in STACKS else BURIED[stack][0][0]} mm of {stack}: {z:.1f} ohm, wanted {want} (+-{tol:.0%}); {math.sqrt(e) / 0.299792458:.2f} ps/mm")
    return failed


if __name__ == "__main__":
    sys.exit(main())
