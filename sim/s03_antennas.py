"""Antennas printed in the cover, solved with the Mac's metal beside them (NEC2). Direction finding: s12_cover.py.

Each small element is a copper meander that fills its box in COVER_ELEMENTS and is tuned to
its band; a real-inductor L-network then matches it. NEC2 cannot model the plastic cover, the
board under the copper or the table, which pull the tuning down by several percent: that is a retune, not a fault, but
it means the exact dimensions here are not a drawing to build from. The coax under the elements is not modelled either."""
import math
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from common import RES, Report, plt
from nec import Direct, Match, Model, coupling_db, meander
from params import C, P

ZE = (C.COVER["hinge_z"] - C.COVER["w"][0] - C.COVER["skin"]) / 1000      # height of the copper, cover open
HY = C.COVER["hinge_y"] / 1000
BANDS = {e[0]: (e[5], e[6]) for e in C.COVER_ELEMENTS}
LORA = sum(BANDS["LoRa"]) / 2
LIMIT_RL = 6.0                                           # dB return loss at band edge (about 3:1 VSWR, usual for small antennas)
TR = 1.0 / 4000                                          # 1 mm strip -> 0.25 mm equivalent radius
LEAN = math.radians(18)
LID_A = np.array([0, C.D / 1000, .0275])
LID_B = LID_A + [0, .2455 * math.sin(LEAN), .2455 * math.cos(LEAN)]


def element(name):
    """Centre (x, y) and length of a small element, metres."""
    e = next(x for x in C.COVER_ELEMENTS if x[0] == name)
    return (e[1] + e[3]) / 2000, HY + (e[2] + e[4]) / 2000, (e[3] - e[1]) / 1000


def add_element(m, name, rows, amp, seg=2.2e-3):
    xc, yc, L = element(name)
    pts, feed = meander(L, .011, rows, amp, xc - L / 2, 0, yc)
    pts = [(z, y, ZE) for _, y, z in pts]                # nec.meander runs along z: lay it along x
    tags = m.path(pts, seg, TR)
    n = next(w for w in m.wires if w[0] == tags[feed])[1]
    m.port(name, tags[feed], (n + 1) // 2)


def add_print(m, name, mhz):
    """The large printed dipoles, centre-fed: a bow-tie of three wires a side for LTE, a strip for Sub-GHz."""
    _, x0, v0, x1, v1, _ = next(q for q in C.COVER_PRINTS if q[0] == name)
    x0, x1, y0, y1 = x0 / 1000, x1 / 1000, HY + v0 / 1000, HY + v1 / 1000
    xc, yc, g = (x0 + x1) / 2, (y0 + y1) / 2, .003
    seg = 300 / mhz / 14
    t = m.wire((xc - g, yc, ZE), (xc + g, yc, ZE), 1, 7e-4, True)
    for s_, xe in ((-1, x0), (1, x1)):
        if name == "LTE":
            tips = [(xe, y, ZE) for y in (y0, yc, y1)]
            for q in tips:
                m.path([(xc + s_ * g, yc, ZE), q], seg, 7e-4)
            m.path(tips, seg, 7e-4)
        else:
            m.path([(xc + s_ * g, yc, ZE), (xe, yc, ZE)], seg, 7e-4)
    m.port(name, t)


def add_whip(m, name, mhz, h):
    """A raised whip over a cross of ground strips printed round its foot."""
    _, x, v, _ = next(q for q in C.COVER_WHIPS if q[0] == name)
    x, y, z = x / 1000, HY + v / 1000, ZE - .003
    seg = 300 / mhz / 14
    t = m.wire((x, y, z), (x, y, z + .006), 1, 1e-3, True)
    m.path([(x, y, z + .006), (x, y, z + h)], seg, 1e-3)
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        m.path([(x, y, z), (x + dx * .022, y + dy * .022, z)], seg, 5e-4)
    m.port(name, t)


def tune(name):
    """Fewest meander rows that resonate in the band inside the element's box; amplitude by bisection."""
    f0 = sum(BANDS[name]) / 2

    def x(rows, amp):
        m = Model()
        add_element(m, name, rows, amp)
        return m.z(f0)[1][0, 0].imag
    for rows in range(3, 61, 2):
        if element(name)[2] / rows < 5 * TR:
            break
        if x(rows, .0095) > 0:
            lo, hi = .001, .0095
            for _ in range(9):
                mid = (lo + hi) / 2
                lo, hi = (mid, hi) if x(rows, mid) < 0 else (lo, mid)
            return name, rows, hi, True
    return name, rows - 2, .0095, False


def scene(tuned, cell, x_range, names, extra=()):
    """The open cover's antennas behind the open lid and the Mac + sled body, gridded over x_range."""
    m = Model()
    for n in names:
        add_element(m, n, *tuned[n][:2])
    for f, a, *b in extra:
        f(m, a, *b)
    x0, x1 = max(0., x_range[0]), min(.3557, x_range[1])
    nx = max(2, round((x1 - x0) / cell))
    m.grid(LID_A + [x0, 0, 0], [x1 - x0, 0, 0], LID_B - LID_A, nx, max(2, round(.2455 / cell)))
    deep = min(.2481, .1 + 3 * cell)
    ny = max(2, round(deep / cell))
    m.grid([x0, .2481 - deep, .0275], [x1 - x0, 0, 0], [0, deep, 0], nx, ny)
    m.grid([x0, .2481 - deep, .0], [x1 - x0, 0, 0], [0, deep, 0], nx, ny)
    m.grid([x0, .2481, .0], [0, 0, .0275], [x1 - x0, 0, 0], 1, nx)
    return m


def solo(name, tuned):
    """In-place performance of one element: match, bandwidth, efficiency, pattern."""
    lo, hi = BANDS[name]
    f0 = (lo + hi) / 2
    cell = .30 / (f0 / 1000) / 9.5
    m = scene(tuned, cell, (element(name)[0] - .15 / (f0 / 1000), element(name)[0] + .15 / (f0 / 1000)), [name])
    fs = np.linspace(f0 * .9, f0 * 1.1, 9)
    fs = np.unique(np.r_[fs, lo, f0, hi])
    zs = {f: m.z(f)[1][0, 0] for f in fs}
    net = Match(zs[f0], f0)
    rl = {f: -20 * math.log10(max(1e-4, abs((net.zin(z, f) - 50) / (net.zin(z, f) + 50)))) for f, z in zs.items()}
    th, g, _ = m.pattern(f0, name)
    _, eta = net.thevenin(f0)
    # efficiency from the copper loss in the wires, then the FR4 board: the element's stored energy
    # (its Q) times the share of it that sits in the lossy board
    eff = m.copper_efficiency(f0, name)
    f1, f2 = fs[np.searchsorted(fs, f0) - 1], fs[np.searchsorted(fs, f0) + 1]
    q = f0 / (2 * zs[f0].real) * abs((zs[f2] - zs[f1]) / (f2 - f1))
    eff *= 1 / (1 + q * P["fr4_fill"] * P["fr4_tand"])
    up = 10 ** (g[th <= math.radians(60)] / 10)
    return dict(name=name, rows=tuned[name][0], fits=tuned[name][2], segs=m.nseg(), z0=[zs[f0].real, zs[f0].imag],
                freqs=list(map(float, fs)), rl=[rl[f] for f in fs], edge_rl=min(rl[lo], rl[hi]), q=q, eff=eff, match_eff=eta,
                total_eff_db=10 * math.log10(eff * eta), upper_gain_db=10 * math.log10(up.mean() * eta), peak=float(g.max()) + 10 * math.log10(eta),
                horizon=[float(q) for q in g[9]])


def couple(tuned, f, names, extra=()):
    """Port matrix of several antennas at one frequency."""
    cell = max(.013, .30 / (f / 1000) / 9)
    xs = [element(n)[0] for n in names]
    near = (-1, 1) if extra or not xs else (min(xs) - .08, max(xs) + .08)
    m = scene(tuned, cell, near, names, extra)
    nm, Z = m.z(f)
    return f, nm, Z.real.tolist(), Z.imag.tolist(), m.nseg()


ARRAY = [f"Kraken CH{i}" for i in range(5)]
LTE_BANDS = ((703, 748), (832, 862), (880, 915), (1710, 1785), (1920, 1980), (2500, 2570))        # uplinks in Europe: bands 28, 20, 8, 3, 1, 7


def main():
    r = Report("s03_antennas", "Antennas", "NEC2 (PyNEC), wire-grid Mac body and lid")
    m = plt()
    with ProcessPoolExecutor(4) as ex:
        tuned = {n: (rows, amp, ok) for n, rows, amp, ok in ex.map(tune, BANDS)}
        so = {n: ex.submit(solo, n, tuned) for n in BANDS}
        ew, el, es, ek = (add_whip, "HackRF"), (add_print, "LTE"), (add_print, "Flipper Zero Sub-GHz"), [(add_whip, n) for n in ARRAY]
        at = lambda f, hk=.2: [(*ew, f, hk), (*el, f), (*es, f)] + [(*k, f, .165 if f < 600 else .11) for k in ek]
        bc = [ex.submit(couple, tuned, 2441.75, ["Wi-Fi A", "Wi-Fi B", "BLE"], [(*ew, 2441.75, .2)]), ex.submit(couple, tuned, 2442.0, ["Wi-Fi B", "GNSS"]),
              ex.submit(couple, tuned, LORA, ["LoRa", "GNSS"], at(LORA)), ex.submit(couple, tuned, 1575.42, ["GNSS", "LoRa"]),
              ex.submit(couple, tuned, 433.92, ["LoRa"], at(433.92)), ex.submit(couple, tuned, 836.0, [], at(836.0))]
        lt = [ex.submit(couple, tuned, (a + b) / 2, [], [(*el, (a + b) / 2)]) for a, b in LTE_BANDS]
        solos = {n: j.result() for n, j in so.items()}
        bc = [j.result() for j in bc]
        lt = [j.result() for j in lt]

    for n, s in solos.items():
        if not s["fits"]:
            r.add("RISK", f"{n}: resonance inside its {element(n)[2] * 1000:.1f} mm box", "not reached with 1 mm traces",
                  "", "a loading coil has to finish the job and eats part of the signal; a ready-made chip antenna is the safer choice")
        lo, hi = BANDS[n]
        v = "OK" if s["edge_rl"] >= LIMIT_RL else ("RISK" if s["edge_rl"] >= 4 else "FAULT")
        r.add(v, f"{n}: match across {lo:g} to {hi:g} MHz", f"{s['edge_rl']:.1f} dB return loss at the band edge", f"{LIMIT_RL:.0f} dB")
        e = s["total_eff_db"]
        r.add("OK" if e > -3 else ("RISK" if e > -6 else "FAULT"), f"{n}: efficiency behind the open lid", f"{10 ** (e / 10) * 100:.0f} % ({e:.1f} dB)", "-3 dB good, -6 dB poor",
              f"{s['rows']}-row meander, impedance {s['z0'][0]:.0f} ohm before matching")
    r.value("solo", solos)

    # coupling: every antenna matched or not as it would be
    CM = {}
    for f, nm, zr, zi, seg in bc:
        Z = np.array(zr) + 1j * np.array(zi)
        w = []
        for k, n in enumerate(nm):
            if n in BANDS:
                w.append(Match(complex(*solos[n]["z0"]), sum(BANDS[n]) / 2))
            else:
                w.append(Match(Z[k, k], 433.92) if n.startswith("Flipper") and f < 500 else Direct())
        for i, a in enumerate(nm):
            for j, b in enumerate(nm):
                if i != j:
                    a_, b_ = (q.replace("Flipper Zero", "Flipper") for q in (a, b))
                    CM[f"{a_}>{b_}@{f:.0f}"] = coupling_db(Z, w, i, j, f)
        if f < 500:
            zw = Z[nm.index("Flipper Zero Sub-GHz"), nm.index("Flipper Zero Sub-GHz")]
            r.add("INFO", "Sub-GHz dipole at 433.92 MHz", f"{zw.real:.0f}{zw.imag:+.0f}j ohm", "", f"needs a simple match; 315 and 868 MHz work with loss ({seg} wire segments)")
    r.add("OK" if CM["Wi-Fi A>Wi-Fi B@2442"] < -15 else "RISK", "isolation between the two Wi-Fi elements", f"{-CM['Wi-Fi A>Wi-Fi B@2442']:.0f} dB", "15 dB for 2 x 2 MIMO")
    r.add("OK" if CM["Wi-Fi B>BLE@2442"] < -30 else "RISK", "isolation, Wi-Fi transmitter to BLE sniffer", f"{-CM['Wi-Fi B>BLE@2442']:.0f} dB", "30 dB",
          "the sniffer misses packets while the Wi-Fi adapter transmits")
    r.add("INFO", f"isolation, LoRa transmitter to GNSS element at {LORA:.0f} MHz", f"{-CM[f'LoRa>GNSS@{LORA:.0f}']:.0f} dB")
    lte = {}
    for (a, b), (f, _, zr, zi, _) in zip(LTE_BANDS, lt):
        z = complex(zr[0][0], zi[0][0])
        lte[f"{a}-{b}"] = 1 - abs((z - 50) / (z + 50)) ** 2
    bad = {k: 10 * math.log10(max(v, 1e-9)) for k, v in lte.items()}
    r.add("OK" if min(bad.values()) > -3 else "RISK", "LTE dipole: worst mismatch loss over the European uplinks", f"{-min(bad.values()):.1f} dB in {min(bad, key=bad.get)} MHz", "3 dB",
          ", ".join(f"{k}: {-v:.1f} dB" for k, v in bad.items()) + "; no matching network, which would even this out")
    r.value("lte_mismatch_db", bad)
    r.value("coupling_db", CM)

    fig, ax = m.subplots(1, 3, figsize=(12, 3.3))
    for n, s in solos.items():
        f0 = sum(BANDS[n]) / 2
        ax[0].plot([(f / f0 - 1) * 100 for f in s["freqs"]], s["rl"], label=n)
    ax[0].axhline(LIMIT_RL, color="#888", ls="--", lw=.8)
    ax[0].set(title="Match against detuning", xlabel="% off band centre", ylabel="return loss, dB", ylim=(0, 30))
    ax[0].legend()
    names = list(solos)
    ax[1].bar(names, [10 ** (solos[n]["total_eff_db"] / 10) * 100 for n in names], color="#2a78d6", width=.6)
    ax[1].set(title="Efficiency behind the open lid", ylabel="%", ylim=(0, 100))
    ax[1].tick_params(axis="x", rotation=20)
    ax[2].remove()
    axp = fig.add_subplot(1, 3, 3, projection="polar")
    ph = np.radians(np.arange(0, 361, 10))
    for n in ("Wi-Fi A", "LoRa", "BLE"):
        h = solos[n]["horizon"]
        axp.plot(ph, np.maximum(h + h[:1], -20), label=n)
    axp.set(ylim=(-20, 8), title="Horizon gain, dBi (270° = over the Mac)")
    axp.legend(loc="lower left", bbox_to_anchor=(-.62, -.12))
    fig.tight_layout()
    fig.savefig(RES / "antennas.png")
    r.save()


if __name__ == "__main__":
    main()
