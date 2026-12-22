"""RFID and NFC coils in the base windows: how much of the field survives the aluminium.

Metal is a perfect conductor at these frequencies (skin depth 0.23 mm at 125 kHz, 0.02 mm at
13.56 MHz). Plates are solved with a stream function on 4 mm panels: every panel must see zero
flux, and so must the window as a whole, because its rim is a closed ring. Ferrite is a sheet of
in-plane magnetic tiles."""
import math

import numpy as np

from common import RES, Report, plt
from params import C

MU0 = 4e-7 * math.pi


def seg_field(a, b, p):
    """H of straight filaments a->b (n x 3) carrying 1 A, at points p (m x 3): m x n x 3."""
    ra, rb = p[:, None] - a[None], p[:, None] - b[None]
    na, nb = np.linalg.norm(ra, axis=2), np.linalg.norm(rb, axis=2)
    c = np.cross(ra, rb)
    k = (na + nb) / (na * nb * (na * nb + (ra * rb).sum(2)) + 1e-30)
    return c * k[..., None] / (4 * math.pi)


def rect_loop(x0, y0, x1, y1, z):
    q = np.array([(x0, y0, z), (x1, y0, z), (x1, y1, z), (x0, y1, z)], float)
    return q, np.roll(q, -1, 0)


def coil(rect, turns, z, pitch=.0008):
    A, B = [], []
    for k in range(turns):
        d = k * pitch
        a, b = rect_loop(rect[0] + d, rect[1] + d, rect[2] - d, rect[3] - d, z)
        A.append(a), B.append(b)
    return np.vstack(A), np.vstack(B)


def solve(win, crect, turns, metal=True, slit=False, ferrite=True, mu=120, panel=.004, zs=(.01, .03, .05), zc=.0013, zf=.00185, tf=.0005, fr=None):
    """Field Hz per amp on the axis below the window at distances zs under the coil, relative scale only.
    zc: height of the coil; zf, tf: middle height and thickness of the ferrite; fr: ferrite outline."""
    a, b = coil(crect, turns, zc)
    zs, fr = zc - .0013 + np.asarray(zs) * -1, fr or crect
    zs = -zs
    mid = np.array([(crect[0] + crect[2]) / 2, (crect[1] + crect[3]) / 2])
    pts = np.array([(mid[0], mid[1], -z) for z in zs])
    # card-sized average: 5 x 5 points over 60 x 35 mm
    gx, gy = np.meshgrid(np.linspace(-.03, .03, 5), np.linspace(-.0175, .0175, 5))
    card = np.vstack([np.c_[mid[0] + gx.ravel(), mid[1] + gy.ravel(), np.full(25, -z)] for z in zs])
    cells, hole, up = [], [], []
    if metal:
        m = .055
        xs = np.arange(math.floor((win[0] - m) / panel), math.ceil((win[2] + m) / panel)) * panel + panel / 2
        ys = np.arange(math.floor((win[1] - m) / panel), math.ceil((win[3] + m) / panel)) * panel + panel / 2
        for x in xs:
            for y in ys:
                if not (0 < x < C.W / 1000 and 0 < y < C.D / 1000):
                    continue
                (hole if win[0] < x < win[2] and win[1] < y < win[3] else cells).append((x, y, .00125))
                up.append((x, y, C.TOP_Z0 / 1000))
    tiles = []
    if ferrite:
        t = .002
        for x in np.arange(fr[0] + t / 2, fr[2], t):
            for y in np.arange(fr[1] + t / 2, fr[3], t):
                tiles.append((x, y, zf))
    cells, hole, up, tiles = (np.array(v).reshape(-1, 3) for v in (cells, hole, up, tiles))
    P_ = np.vstack([cells, up])
    nP, nT = len(P_), len(tiles)
    Hc = lambda p: seg_field(a, b, p).sum(1)

    def panel_H(p, src):
        out = np.zeros((len(p), len(src), 3))
        h = panel / 2
        cs = [(-h, -h), (h, -h), (h, h), (-h, h)]
        for k in range(4):
            q0, q1 = src + [*cs[k], 0], src + [*cs[(k + 1) % 4], 0]
            for i in range(0, len(p), 400):
                out[i:i + 400] += seg_field(q0, q1, p[i:i + 400])
        return out

    def dip_H(p, src, vol):
        """H at p from unit in-plane magnetisation (x, y) of tiles: m x n x 2 x 3."""
        d = p[:, None] - src[None]
        rr = np.sqrt((d ** 2).sum(2) + 1e-18)
        out = np.zeros((len(p), len(src), 2, 3))
        for k in range(2):
            out[:, :, k] = 3 * d * (d[..., k] / rr ** 5)[..., None]
            out[:, :, k, k] -= 1 / rr ** 3
        return out * vol / (4 * math.pi)
    use_hole = metal and not slit
    nh = 1 if use_hole else 0
    n = nP + nh + 2 * nT
    if n == 0:
        H = Hc(card)[:, 2]
        return np.abs(H.reshape(len(zs), 25).mean(1)), None
    M, rhs = np.zeros((n, n)), np.zeros(n)
    if nP:
        M[:nP, :nP] = panel_H(P_, P_)[..., 2]
        third = (np.arange(3) - 1) * panel / 3
        rhs[:nP] = -np.mean([Hc(P_ + [u, v, 0])[:, 2] for u in third for v in third], 0)
    if use_hole:
        hh = panel_H(np.vstack([P_, hole]), hole)[..., 2].sum(1)       # the hole's panels share one stream value
        M[:nP, nP] = hh[:nP]
        M[nP, :nP] = hh[:nP]                                             # reciprocity
        sub = (np.arange(4) - 1.5) * panel / 4                           # flux of the rim current through the hole, 4 x 4 per panel
        M[nP, nP] = panel_H(np.vstack([hole + [u, v, 0] for u in sub for v in sub]), hole)[..., 2].sum() / 16
        fine = panel / 5                                                 # the coil lies in the hole's plane: finer flux sum
        off = (np.arange(5) - 2) * fine
        q = np.vstack([hole + [u, v, -.0006] for u in off for v in off])
        rhs[nP] = -Hc(q)[:, 2].sum() / 25
    if nT:
        t = .002
        chi, vol = mu - 1, t * t * tf
        o = nP + nh
        Nd = .17 * tf / .0005                                              # in-plane demagnetising factor of a 2 x 2 x 0.5 mm tile, about in proportion to thickness
        D = dip_H(tiles, tiles, vol)
        for k in range(2):
            for l in range(2):
                blk = D[:, :, l, k].copy()
                np.fill_diagonal(blk, -Nd if k == l else 0)
                M[o + k * nT:o + (k + 1) * nT, o + l * nT:o + (l + 1) * nT] = -blk
            M[o + k * nT:o + (k + 1) * nT, o + k * nT:o + (k + 1) * nT] += np.eye(nT) / chi
            rhs[o + k * nT:o + (k + 1) * nT] = Hc(tiles)[:, k]
        if nP:
            ph = panel_H(tiles, P_)
            for k in range(2):
                M[o + k * nT:o + (k + 1) * nT, :nP] = -ph[..., k]
                M[:nP, o + k * nT:o + (k + 1) * nT] = ph[..., k].T * vol / panel ** 2      # reciprocity: exact flux
            if use_hole:
                hh = panel_H(tiles, hole).sum(1)
                for k in range(2):
                    M[o + k * nT:o + (k + 1) * nT, nP] = -hh[:, k]
                    M[nP, o + k * nT:o + (k + 1) * nT] = hh[:, k] * vol / panel ** 2
    x = np.linalg.solve(M, rhs)
    H = Hc(card)[:, 2]
    if nP:
        H = H + panel_H(card, P_)[..., 2] @ x[:nP]
    if use_hole:
        H = H + panel_H(card, hole)[..., 2].sum(1) * x[nP]
    if nT:
        dh = dip_H(card, tiles, vol)
        o = nP + nh
        H = H + dh[:, :, 0, 2] @ x[o:o + nT] + dh[:, :, 1, 2] @ x[o + nT:]
    return np.abs(H.reshape(len(zs), 25).mean(1)), x


def main():
    r = Report("s09_rfid", "RFID and NFC coils", "stream-function eddy-current model with ferrite tiles")
    m = plt()
    zs = np.array([.01, .02, .03, .04, .05])
    fig, ax = m.subplots(1, 2, figsize=(9, 3.1))
    z = C.RFID_Z
    lay = dict(zc=sum(z["coil"]) / 2000, zf=sum(z["ferrite"]) / 2000, tf=(z["ferrite"][1] - z["ferrite"][0]) / 1000)
    for a_, (name, w, c) in zip(ax, C.RFID):
        w, c = [v / 1000 for v in w], [v / 1000 for v in c]
        o = C.RFID_FERRITE_OVER / 1000
        fr = (c[0] - o, c[1] - o, c[2] + o, c[3] + o)
        turns = 3
        free, _ = solve(w, c, turns, metal=False, ferrite=False, zs=zs, zc=lay["zc"])
        now, _ = solve(w, c, turns, zs=zs, fr=fr, **lay)
        nof, _ = solve(w, c, turns, ferrite=False, zs=zs, zc=lay["zc"])
        inside, _ = solve(w, c, turns, zs=zs)
        i = 2
        pct = now[i] / free[i] * 100
        r.add("OK" if pct >= 70 else ("RISK" if pct > 40 else "FAULT"), f"{name}: field 30 mm below the coil against the same coil in open air", f"{pct:.0f} %", "70 %",
              f"with the coil level with the plate, as before: {inside[i] / free[i] * 100:.0f} %; without the ferrite: {nof[i] / free[i] * 100:.0f} %")
        r.value(name, dict(z_mm=(zs * 1000).tolist(), designed=(now / free).tolist(), level_with_plate=(inside / free).tolist(), no_ferrite=(nof / free).tolist()))
        for y, n in ((now, "as designed: coil under the plate"), (inside, "coil level with the plate"), (nof, "as designed, no ferrite")):
            a_.plot(zs * 1000, y / free * 100, marker="o", ms=3, label=n)
        a_.set(title=f"{name}: field left, % of open air", xlabel="mm below the coil", ylim=(0, 130))
        a_.legend(fontsize=7)
    fig.tight_layout()
    fig.savefig(RES / "rfid.png")
    r.save()


if __name__ == "__main__":
    main()
