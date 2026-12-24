"""The cover's whips as wires, the same for every antenna simulation: each stands on its knuckle over the braid of its own coax, which
is its other half. The braids run as scripts/cover.py draws them: beside the foot to the lanes at the hinge, as one bundle to the
hinge pin, and on to the sled's body."""
import math

from params import C

W, D, HY, HZ = C.W / 1000, C.D / 1000, C.COVER["hinge_y"] / 1000, C.COVER["hinge_z"] / 1000
FOOT_Z = HZ - C.COVER["w"][0] / 1000 - .001               # knuckle, just under the inner face
CABLE_Z = HZ - C.COVER["w"][1] / 1000 + .0012             # over the outer skin
LANE_Y = HY + .033                                        # middle of the 14 lanes
CORNER = (W, D, .0275)                                    # the sled's and the Mac's body, a corner of its wire grid
FEET = {n: (x / 1000, HY + v / 1000) for n, x, v, _ in C.COVER_WHIPS}


def add(m, mhz, heights, feet=None, lossy=False):
    """All six braids, and a whip with a port on each name in heights (metres above the knuckle). feet: moved positions."""
    seg = 300 / mhz / 14
    n = lambda a, b: max(1, math.ceil(math.dist(a, b) / seg))
    run = lambda a, b, r: m.wire(a, b, n(a, b), r, lossy)
    at = {**FEET, **(feet or {})}
    knots = []
    for name, (x, y) in at.items():
        xc = FEET[name][0] + C.WHIP_CABLE_DX[name] / 1000
        foot, down, lane = (x, y, FOOT_Z), (xc, y, CABLE_Z), (xc, LANE_Y, CABLE_Z)
        run(foot, down, 5e-4)
        run(down, lane, 5e-4)
        knots.append(lane)
        if name in heights:
            top = (x, y, FOOT_Z + .006)
            m.port(name, m.wire(foot, top, 1, 1e-3, lossy))
            tip = (x, y, FOOT_Z + heights[name])
            m.wire(top, tip, max(5, n(top, tip) | 1), 1e-3, lossy)
    knots = sorted(knots) + [(W + .010, LANE_Y, CABLE_Z), (W + .010, HY, HZ), CORNER]
    for a, b in zip(knots, knots[1:]):
        run(a, b, 2e-3)
