"""Thin layer over PyNEC: wire grids, meandered elements, port matrices, matching networks."""
import numpy as np
from PyNEC import nec_context

from params import P


class Model:
    """Wires in metres. Ports are single segments; everything else is passive."""

    def __init__(self):
        self.wires, self.ports, self.tag = [], {}, 0
        self.seen = set()

    def wire(self, a, b, segs=1, rad=2e-4, lossy=False):
        self.tag += 1
        self.wires.append((self.tag, segs, *map(float, a), *map(float, b), rad, lossy))
        return self.tag

    def path(self, pts, seglen, rad, lossy=True):
        return [self.wire(a, b, max(1, int(round(np.linalg.norm(np.subtract(b, a)) / seglen))), rad, lossy) for a, b in zip(pts, pts[1:])]

    def grid(self, o, u, v, nu, nv):
        """Wire-mesh plate, equal-area wire radius. u, v are full edge vectors."""
        o, u, v = map(np.asarray, (o, u, v))
        cell = (np.linalg.norm(u) / nu + np.linalg.norm(v) / nv) / 2
        rad = cell / (2 * np.pi) * 0.6
        q = lambda i, j: tuple(np.round(o + u * i / nu + v * j / nv, 7))
        for i in range(nu + 1):
            for j in range(nv + 1):
                for d in ((1, 0), (0, 1)):
                    i2, j2 = i + d[0], j + d[1]
                    if i2 > nu or j2 > nv:
                        continue
                    a, b = q(i, j), q(i2, j2)
                    key = tuple(sorted((a, b)))
                    if key in self.seen:
                        continue
                    self.seen.add(key)
                    self.wire(a, b, 1, rad)

    def port(self, name, tag, seg=1):
        self.ports[name] = (tag, seg)

    def nseg(self):
        return sum(w[1] for w in self.wires)

    def _ctx(self, mhz):
        c = nec_context()
        g = c.get_geometry()
        for tag, n, x1, y1, z1, x2, y2, z2, rad, _ in self.wires:
            g.wire(tag, n, x1, y1, z1, x2, y2, z2, rad, 1.0, 1.0)
        c.geometry_complete(0)
        c.gn_card(-1, 0, 0, 0, 0, 0, 0, 0)
        for w in self.wires:
            if w[-1]:
                c.ld_card(5, w[0], 0, 0, P["copper_sigma"], 0, 0)
        c.fr_card(0, 1, float(mhz), 0)
        return c

    def y_matrix(self, mhz):
        """Port admittance matrix: drive each port with 1 V, the others shorted."""
        names = list(self.ports)
        Y = np.zeros((len(names), len(names)), complex)
        c = self._ctx(mhz)
        for j, n in enumerate(names):
            c.ex_card(0, self.ports[n][0], self.ports[n][1], 0, 1.0, 0, 0, 0, 0, 0)
            c.xq_card(0)
            sc = c.get_structure_currents(j)
            tags, cur = np.array(sc.get_current_segment_tag()), np.array(sc.get_current())
            for i, k in enumerate(names):
                Y[i, j] = cur[np.where(tags == self.ports[k][0])[0][self.ports[k][1] - 1]]
        return names, (Y + Y.T) / 2

    def z(self, mhz):
        n, Y = self.y_matrix(mhz)
        return n, np.linalg.inv(Y)

    def copper_efficiency(self, mhz, port):
        """1 - (I squared R in the copper wires) / (power fed in)."""
        c = self._ctx(mhz)
        c.ex_card(0, self.ports[port][0], self.ports[port][1], 0, 1.0, 0, 0, 0, 0, 0)
        c.xq_card(0)
        sc = c.get_structure_currents(0)
        tags, cur = np.array(sc.get_current_segment_tag()), np.array(sc.get_current())
        rs = np.sqrt(np.pi * mhz * 1e6 * 4e-7 * np.pi / P["copper_sigma"])
        loss = 0.0
        for tag, n, x1, y1, z1, x2, y2, z2, rad, lossy in self.wires:
            if lossy:
                seg = np.linalg.norm([x2 - x1, y2 - y1, z2 - z1]) / n
                loss += (abs(cur[tags == tag]) ** 2).sum() / 2 * rs / (2 * np.pi * rad) * seg
        pin = cur[np.where(tags == self.ports[port][0])[0][self.ports[port][1] - 1]].real / 2
        return float(1 - loss / pin)

    def pattern(self, mhz, port, step=10):
        """Total gain in dBi over the sphere: (theta, phi, G[theta, phi]) and its mean (should be near 1).
        The other ports are shorted, which is close to matched-out for elements this far apart."""
        c = self._ctx(mhz)
        c.ex_card(0, self.ports[port][0], self.ports[port][1], 0, 1.0, 0, 0, 0, 0, 0)
        nt, nph = 180 // step + 1, 360 // step
        c.rp_card(0, nt, nph, 0, 0, 0, 0, 0.0, 0.0, float(step), float(step), 0.0, 0.0)
        g = np.array(c.get_radiation_pattern(0).get_gain())
        th = np.radians(np.arange(nt) * step)
        lin = 10 ** (np.maximum(g, -99) / 10)
        w = np.sin(th)
        w[0] = w[-1] = np.sin(np.radians(step / 4)) / 2
        eff = float((lin * w[:, None]).sum() / (w.sum() * lin.shape[1]))
        return th, g, eff


def meander(length, width, rows, amp, z0, xc, yc):
    """Half-wave dipole folded into length x width: a zig-zag of `rows` steps, centre-fed along z."""
    dz = length / rows
    pts, side = [(xc, yc, z0)], 1
    mid = rows // 2
    z = z0
    for k in range(rows):
        if k == mid:                          # the feed step runs straight up on the centre line
            pts += [(xc, yc, z)] if pts[-1] != (xc, yc, z) else []
            pts.append((xc, yc, z + dz))
        else:
            y = yc + side * amp / 2
            pts += [(xc, y, z), (xc, y, z + dz)]
            side = -side
        z += dz
    if pts[-1][1] != yc:
        pts.append((xc, yc, z0 + length))
    out = [pts[0]]
    for q in pts[1:]:
        if np.linalg.norm(np.subtract(q, out[-1])) > 1e-9:
            out.append(q)
    feed = next(i for i, (a, b) in enumerate(zip(out, out[1:])) if a[1] == b[1] == yc and abs((a[2] + b[2]) / 2 - (z0 + (mid + .5) * dz)) < 1e-9)
    return out, feed


class Match:
    """L-network from an antenna impedance to 50 ohm at f0, with real inductors (Q = 40)."""
    QL = 40.0

    def __init__(self, za, f0, z0=50.0):
        self.f0, self.z0 = f0, z0
        R, X = za.real, za.imag
        if R < z0:
            q = np.sqrt(z0 / R - 1)
            self.kind, self.xs, self.bp = "series first", q * R - X, q / z0
        else:
            ya = 1 / za
            G, B = ya.real, ya.imag
            q = np.sqrt(1 / (G * z0) - 1) if G * z0 < 1 else 0.0
            self.kind, self.bp, self.xs = "shunt first", q * G - B, q * z0

    def _zs(self, f):
        x = self.xs * (f / self.f0 if self.xs > 0 else self.f0 / f)
        return (x / self.QL if x > 0 else 0) + 1j * x

    def _yp(self, f):
        b = self.bp * (f / self.f0 if self.bp > 0 else self.f0 / f)
        return (-b / self.QL if b < 0 else 0) + 1j * b

    def zin(self, za, f):
        if self.kind == "series first":
            return 1 / (1 / (za + self._zs(f)) + self._yp(f))
        return 1 / (1 / za + self._yp(f)) + self._zs(f)

    def thevenin(self, f):
        """Impedance the antenna sees looking back into the network, 50 ohm behind it, and the
        network's loss (available-power ratio)."""
        if self.kind == "series first":
            zp = 1 / (1 / self.z0 + self._yp(f))
            zt = zp + self._zs(f)
            v = zp / self.z0
        else:
            zs = self.z0 + self._zs(f)
            zt = 1 / (1 / zs + self._yp(f))
            v = zt / zs
        eta = abs(v) ** 2 * self.z0 / zt.real     # available power out / in for a 1 V source
        return zt, min(1.0, eta)


class Direct:
    """No matching network: the antenna sits straight on 50 ohm."""

    def zin(self, za, f):
        return za

    def thevenin(self, f):
        return 50.0 + 0j, 1.0


def coupling_db(Z, nets, i, j, f):
    """Power delivered to receiver j's 50 ohm / power available from transmitter i, dB."""
    th = [n.thevenin(f) for n in nets]
    zt = np.array([t[0] for t in th])
    Yt = np.linalg.inv(Z + np.diag(zt))
    g = 4 * zt[i].real * zt[j].real * abs(Yt[j, i]) ** 2
    return 10 * np.log10(g * th[i][1] * th[j][1] + 1e-30)
