"""The cover's bought whips as wires, the same for every antenna simulation: each stands on its SMA jack over the antenna board, whose
copper is their common ground. The coax bundle ties the board to the sled's body at the hinge. Left out: the slots in the board, the
nuts and elbows, the plastic round it all."""
import math

import numpy as np

from params import C

W, D, HY, HZ = C.W / 1000, C.D / 1000, C.COVER["hinge_y"] / 1000, C.COVER["hinge_z"] / 1000
BOARD_Z = HZ + (sum(C.COVER_PCB["z"]) / 2 - C.COVER["w"][1]) / 1000               # the cover lies open, outer face down
CORNER = (W, D, .0275)                                    # the sled's and the Mac's body, a corner of its wire grid
FEET = {n: (x / 1000, HY + v / 1000) for n, x, v, *_ in C.COVER_WHIPS}


def add(m, mhz, heights, feet=None, lossy=False):
    """The board and a whip with a port on each name in heights (metres above the elbow). feet: moved positions."""
    lam = 300 / mhz
    cell = min(.026, lam / 10)
    (x0, x1), (v0, v1) = ([q / 1000 for q in C.COVER_PCB[k]] for k in "xv")
    y0, y1 = HY + v0, HY + v1
    nx, ny = round((x1 - x0) / cell), round((y1 - y0) / cell)
    m.grid([x0, y0, BOARD_Z], [x1 - x0, 0, 0], [0, y1 - y0, 0], nx, ny)
    at = {**FEET, **(feet or {})}
    for name, h in heights.items():
        x, y = at[name]
        node = tuple(np.round([x0 + (x1 - x0) * round((x - x0) / (x1 - x0) * nx) / nx, y0 + (y1 - y0) * round((y - y0) / (y1 - y0) * ny) / ny, BOARD_Z], 7))
        foot, top, tip = (x, y, BOARD_Z + .003), (x, y, BOARD_Z + .009), (x, y, BOARD_Z + .003 + h)
        m.wire(node, foot, 1, 1e-3, lossy)
        m.port(name, m.wire(foot, top, 1, 1e-3, lossy))
        m.wire(top, tip, max(5, math.ceil(h / (lam / 14)) | 1), 1e-3, lossy)
    m.wire(tuple(np.round([x1, y0, BOARD_Z], 7)), (W + .010, HY, HZ), 2, 2e-3)
    m.wire((W + .010, HY, HZ), CORNER, 1, 2e-3)
