"""What the two RFID coils become under their ferrite, in their aluminium window: python3 hardware/boards/coil_tuning.py        (needs numpy, scipy; about 1 min)

build_coils.py gives each coil's inductance in open air. Here the ferrite behind it and the metal round it are added: the space round the coil is cut into
boxes, and the magnetic potential of what ferrite and metal answer is solved in them. Metal lets no field in (it is far thicker than the skin depth), so the
closed ring of the window carries whatever current keeps the flux through it at zero. The ferrite's permeability is only known to 25 %, and the glue under it
is 0.05 to 0.3 mm thick. The results stand in build_coils.py (IN_PLACE), where build_boards.py checks the capacitors with them.
The method is first tried where the exact answer is known: under an endless sheet of ferrite, and under an endless plate of metal.
"""
import math
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
import numpy as np  # noqa: E402
from scipy.sparse import coo_matrix, diags  # noqa: E402
from scipy.sparse.linalg import cg  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "hardware/boards")]
import build_coils as K  # noqa: E402
from sled_config import RFID, RFID_FERRITE_OVER, RFID_Z, TOP_Z0  # noqa: E402

MU0 = 4e-7 * math.pi
PLATE = (0.0, 2.5)                                       # the base plate round the window, mm


def closed(paths):
    """The coil's turns as closed outlines [(points in mm, height)]."""
    return [(pts + [pts[0]] if math.dist(pts[0], pts[-1]) > 1e-6 else pts, z) for pts, _, z in paths]


def pieces(paths, x0=0.0, y0=0.0, z0=0.0):
    """(starts, ends) in m."""
    a, b = zip(*[((x0 + p[0], y0 + p[1], z0 + z), (x0 + q[0], y0 + q[1], z0 + z)) for pts, z in closed(paths) for p, q in zip(pts, pts[1:]) if math.dist(p, q) > 1e-6])
    return np.array(a) / 1000, np.array(b) / 1000


def field(a, b, p):
    """H at the points p (m) of the straight pieces a to b with 1 A."""
    out = np.zeros_like(p)
    for s, e in zip(a, b):
        ra, rb = p - s, p - e
        na, nb = np.linalg.norm(ra, axis=1), np.linalg.norm(rb, axis=1)
        out += np.cross(ra, rb) * ((na + nb) / (na * nb * (na * nb + (ra * rb).sum(1)) + 1e-30))[:, None]
    return out / (4 * math.pi)


def coils(name, rect):
    """The board's two coils as paths for build_coils.inductance: the printed one, the wire in the opening."""
    pts, win, _, width = K.shape(name, rect)
    return {"HF": [(pts, 0.2235 * (width + .035), 0.0)], "LF": K.lf(win)}


def steps(marks, fine, far):
    """Box edges: every mark is one, fine ones between the first and the last, wider and wider out to "far" on both sides."""
    out = [marks[0]]
    for p, q in zip(marks, marks[1:]):
        n = max(1, round((q - p) / fine))
        out += [p + (q - p) * (k + 1) / n for k in range(n)]
    for side in (0, 1):
        s, x = fine, out[0] if side == 0 else out[-1]
        while abs(x - (marks[0] if side == 0 else marks[-1])) < far:
            s *= 1.3
            x += s if side else -s
            out.insert(0, x) if side == 0 else out.append(x)
    return np.array(out) / 1000


def answer(paths, at, z0, ferrite=None, mu=120, window=None, top=None, fine=1.0):
    """What ferrite and metal add to the inductance, H. ferrite: (x0, y0, z0, x1, y1, z1). window: the hole in the plate, None: no plate, "none": no hole."""
    a, b = pieces(paths, at[0], at[1], z0)
    lo, hi = np.minimum(a, b).min(0) * 1000, np.maximum(a, b).max(0) * 1000
    marks = [sorted({lo[k] - 1, hi[k] + 1, *([ferrite[k], ferrite[k + 3]] if ferrite else []), *([window[k], window[k + 2]] if window and window != "none" and k < 2 else [])}) for k in (0, 1)]
    if ferrite and ferrite[3] - ferrite[0] > 200:                              # the endless sheet
        marks = [[lo[k] - 1, hi[k] + 1] for k in (0, 1)]
    X, Y = (steps(m, fine, 70) for m in marks)
    zc = float((a[:, 2].min() + a[:, 2].max()) / 2 * 1000)                     # the flux is counted in this plane
    zm = sorted({zc - .6, zc, *([ferrite[2], (ferrite[2] + ferrite[5]) / 2, ferrite[5]] if ferrite else [zc + .6]), *(PLATE if window else ())})
    Z = steps(zm, .25, 70)
    if top:
        Z = np.r_[Z[Z < top / 1000 - 5e-4], top / 1000]
    c = [(v[1:] + v[:-1]) / 2 for v in (X, Y, Z)]
    d = [np.diff(v) for v in (X, Y, Z)]
    n = [len(v) for v in c]
    gx, gy, gz = np.meshgrid(*c, indexing="ij")
    m = np.ones(n)
    if ferrite:
        f = np.array(ferrite) / 1000
        m[(gx > f[0]) & (gx < f[3]) & (gy > f[1]) & (gy < f[4]) & (gz > f[2]) & (gz < f[5])] = mu
    metal = np.zeros(n, bool)
    if window:
        w = None if window == "none" else np.array(window) / 1000
        metal = (gz > PLATE[0] / 1000) & (gz < PLATE[1] / 1000)
        if w is not None:
            metal &= ~((gx > w[0]) & (gx < w[2]) & (gy > w[1]) & (gy < w[3]))
        m[metal] = 0
    idx = np.arange(m.size).reshape(n)
    rows, cols, vals = [], [], []
    diag, rhs = np.zeros(m.size), np.zeros(m.size)
    for k in range(3):
        s0, s1 = [slice(None)] * 3, [slice(None)] * 3
        s0[k], s1[k] = slice(None, -1), slice(1, None)
        s0, s1 = tuple(s0), tuple(s1)
        i, j, m0, m1 = idx[s0].ravel(), idx[s1].ravel(), m[s0].ravel(), m[s1].ravel()
        shape = [1, 1, 1]
        shape[k] = -1
        h0, h1 = (np.broadcast_to((d[k] / 2)[sl].reshape(shape), idx[s0].shape).ravel() for sl in (slice(None, -1), slice(1, None)))
        area = np.multiply.outer(np.ones(1), np.ones(1))
        o = [q for q in range(3) if q != k]
        area = np.broadcast_to(d[o[0]].reshape([-1 if q == o[0] else 1 for q in range(3)]) * d[o[1]].reshape([-1 if q == o[1] else 1 for q in range(3)]), n)[s0].ravel()
        both = (m0 > 0) & (m1 > 0)
        g = np.where(both, area / (h0 / np.maximum(m0, 1e-9) + h1 / np.maximum(m1, 1e-9)), 0.0)
        rows += [i, j]
        cols += [j, i]
        vals += [-g, -g]
        np.add.at(diag, i, g), np.add.at(diag, j, g)
        centre = [np.broadcast_to(q, n)[s0].ravel() for q in (gx, gy, gz)]
        centre[k] = np.broadcast_to((X, Y, Z)[k][1:-1].reshape(shape), idx[s0].shape).ravel()
        centre = np.stack(centre, 1)
        # inside and at the ferrite: the coil's field along the way from box to box, times what the box is better than air
        s = both & ((m0 > 1) | (m1 > 1))
        if s.any():
            way = np.zeros(s.sum())
            for u, wgt in ((-.7745967, 5 / 18), (0, 8 / 18), (.7745967, 5 / 18)):
                for h, sign in ((h0, -1), (h1, 1)):                              # each half of the way on its own
                    p = centre[s].copy()
                    p[:, k] += sign * h[s] * (1 + u) / 2
                    way += wgt * h[s] * field(a, b, p)[:, k]
            flow = g[s] * way - area[s] * field(a, b, centre[s])[:, k]
            np.add.at(rhs, i[s], -flow), np.add.at(rhs, j[s], flow)
        s = (m0 > 0) != (m1 > 0)                                              # at metal: the answer cancels the coil's field through the surface
        if s.any():
            flow = -area[s] * field(a, b, centre[s])[:, k]
            np.add.at(rhs, i[s], -flow), np.add.at(rhs, j[s], flow)
        # the rim of the space: free below and beside, closed above the plate (the lid, and walls round the space under it)
        for end, box, hh, edge, sign in ((0, idx.take(0, k), d[k][0] / 2, (X, Y, Z)[k][0], -1), (-1, idx.take(-1, k), d[k][-1] / 2, (X, Y, Z)[k][-1], 1)):
            box = box.ravel()
            ar = np.broadcast_to(d[o[0]].reshape([-1 if q == o[0] else 1 for q in range(3)]) * d[o[1]].reshape([-1 if q == o[1] else 1 for q in range(3)]), n).take(end, k).ravel()
            live = m.ravel()[box] > 0
            shut = (np.broadcast_to(gz, n).take(end, k).ravel() > PLATE[1] / 1000) & bool(top)
            fr = live & ~shut
            diag[box[fr]] += ar[fr] / hh
            sh = live & shut
            if sh.any():
                p = np.stack([q.take(end, k).ravel()[sh] for q in (gx, gy, gz)], 1)
                p[:, k] = edge
                rhs[box[sh]] += sign * ar[sh] * field(a, b, p)[:, k]
    diag[diag == 0] = 1.0
    A = coo_matrix((np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))), (m.size, m.size)).tocsr() + diags(diag)
    x, info = cg(A, rhs, rtol=1e-6, maxiter=6000, M=diags(1 / diag))
    assert info == 0, "no answer found"
    x = x.reshape(n)
    # flux of the answer through every turn
    z = int(np.argmin(abs(Z - zc / 1000)))
    up = (x[:, :, z - 1] - x[:, :, z]) / ((d[2][z - 1] + d[2][z]) / 2) * d[0][:, None] * d[1][None]
    turns = np.zeros(n[:2])
    for pts, _ in closed(paths):
        q = np.array(pts) / 1000 + np.array(at) / 1000
        for u in (-.375, -.125, .125, .375):
            for v in (-.375, -.125, .125, .375):
                px, py = c[0][:, None] + u * d[0][:, None], c[1][None] + v * d[1][None]
                for (x0, y0), (x1, y1) in zip(q, q[1:]):
                    cross = (x1 - x0) * (py - y0) - (px - x0) * (y1 - y0)
                    turns += (((y0 <= py) & (y1 > py) & (cross > 0)).astype(float) - ((y0 > py) & (y1 <= py) & (cross < 0))) / 16
    return MU0 * float((turns * up).sum())


def sheet(paths, h, mu=None, t=1.0):
    """Exact: what an endless sheet h mm above the coil adds, H. mu None: metal. A sum of plane waves."""
    a, b = pieces(paths)
    n, dk = 700, 12.0                                      # 1/m
    k = (np.arange(-n, n) + .5) * dk
    kx, ky = np.meshgrid(k, k)
    q = np.hypot(kx, ky)
    jx = jy = 0
    for p, e in zip(a, b):
        s, m = e - p, (e + p) / 2
        w = np.exp(-1j * (kx * m[0] + ky * m[1])) * np.sinc((kx * s[0] + ky * s[1]) / 2 / math.pi)
        jx, jy = jx + s[0] * w, jy + s[1] * w
    r = -1.0
    if mu:
        s = np.exp(-2 * q * t / 1000)
        r = (mu * mu - 1) * (1 - s) / ((mu + 1) ** 2 - (mu - 1) ** 2 * s)
    return MU0 / 2 * float(((abs(jx) ** 2 + abs(jy) ** 2) * np.exp(-2 * q * h / 1000) * r / q).sum()) * dk * dk / 4 / math.pi ** 2


def in_place(name, which, mu=120, glue=.05, metal=True, ferrite=True):
    """(inductance in air, in place), H. glue: mm between coil board and ferrite. The printed coil lies on the board's lower face, the wire coil in its opening."""
    win, rect = next((w, c) for n, w, c in RFID if n == name)
    paths = coils(name, rect)[which]
    z = RFID_Z
    z0 = z["coil"][0] + (0.0 if which == "HF" else .185)
    lift, o = glue - .05, RFID_FERRITE_OVER
    f = (rect[0] - o, rect[1] - o, z["ferrite"][0] + .05 + lift, rect[2] + o, rect[3] + o, z["ferrite"][1] + .05 + lift) if ferrite else None
    air = K.inductance(paths)
    return air, air + answer(paths, rect[:2], z0, f, mu, win if metal else None, TOP_Z0 if metal else None)


CASES = {"usual": {}, "weak ferrite, thick glue": dict(mu=90, glue=.3), "strong ferrite": dict(mu=150), "weak ferrite": dict(mu=90)}
SHEETS = {"Wurth 364003, for NFC": (120, 2), "Wurth 354003, for wireless charging": (150, 90)}           # permeability and loss at 13.56 MHz, application note ANP022


def one(job):
    if job[2] in CASES:
        return in_place(job[0], job[1], **CASES[job[2]])
    rect = next(c for n, _, c in RFID if n == job[0])
    p = coils(job[0], rect)[job[1]]
    if job[2] == "test ferrite":
        return sheet(p, 1.0, 120) , answer(p, (0, 0), -1.0, (-300, -300, 0, 300, 300, 1.0))
    return sheet(p, 2.0), answer(p, (0, 0), -2.0, window="none")


if __name__ == "__main__":
    jobs = [("Flipper Zero", "HF", "test ferrite"), ("Flipper Zero", "HF", "test metal")] + [(n, w, c) for n, _, _ in RFID for w in ("HF", "LF") for c in CASES]
    with ProcessPoolExecutor(4) as ex:
        res = dict(zip(jobs, ex.map(one, jobs)))
    for j in jobs[:2]:
        print(f"{j[2]}: exact {res[j][0] * 1e6:+.3f} uH, by this method {res[j][1] * 1e6:+.3f} uH")
    bad = [f"{j[2]}: more than 3 % off" for j in jobs[:2] if abs(res[j][1] / res[j][0] - 1) > .03]
    for n, _, rect in RFID:
        for w in ("HF", "LF"):
            v = {c: res[n, w, c][1] * 1e6 for c in CASES}
            print(f"{n} {w}: {res[n, w, 'usual'][0] * 1e6:.3g} uH in open air, " + ", ".join(f"{q:.3g} ({c})" for c, q in v.items()))
            known = K.IN_PLACE[n, w]
            if max(abs(q / k - 1) for q, k in zip((v["weak ferrite, thick glue"], v["usual"], v["strong ferrite"]), known)) > .01:
                bad.append(f"IN_PLACE in build_coils.py has {known} uH for {n} {w}")
            if w == "HF":                                                   # L(mu) = L - a / mu fits both ends; a lossy sheet turns that into resistance
                a = (v["strong ferrite"] - v["weak ferrite"]) / (1 / 90 - 1 / 150)
                for sheet_, (mu, loss) in SHEETS.items():
                    print(f"   {sheet_}: its losses add {2 * math.pi * 13.56 * a * loss / (mu * mu + loss * loss):.2f} ohm to the coil")
    for b in bad:
        print("FAIL", b)
    print(f"{len(bad)} problem(s)")
    sys.exit(bool(bad))
