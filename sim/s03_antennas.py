"""Antennas: every blade element and the sled's own whips, solved with the Mac's metal around them (NEC2).

Each blade element is a copper meander that fills its box in BLADE_ELEMENTS and is tuned to
its band; a real-inductor L-network then matches it. NEC2 cannot model the plastic radome or the
FR4 board, which pull the tuning down by several percent: that is a retune, not a fault, but
it means the exact dimensions here are not a drawing to build from."""
import math
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from common import RES, Report, plt
from nec import Direct, Match, Model, coupling_db, meander
from params import C, P

B = C.BLADE
XE = 0.36765                                             # element plane (measured in the .blend)
YC = 0.2546
Z0 = B["hinge_z"] / 1000
BANDS = {"Wi-Fi A": (2400, 2483.5), "LoRa": (863, 928), "BLE": (2400, 2483.5), "Wi-Fi B": (2400, 2483.5), "GNSS": (1565, 1586)}
REGIONS = {"LoRa EU868": (863, 870), "LoRa US915": (902, 928)}
LIMIT_RL = 6.0                                           # dB return loss at band edge (about 3:1 VSWR, usual for small antennas)
TR = 1.0 / 4000                                          # 1 mm strip -> 0.25 mm equivalent radius
LID_A, LID_B = np.array([0, .2481, .0275]), np.array([0, .3286, .2633])


def element(name):
    e = next(x for x in C.BLADE_ELEMENTS if x[0] == name)
    return Z0 + e[1] / 1000, (e[2] - e[1]) / 1000


def add_element(m, name, rows, amp, seg=2.2e-3):
    z, L = element(name)
    pts, feed = meander(L, .011, rows, amp, z, XE, YC)
    tags = m.path(pts, seg, TR)
    n = next(w for w in m.wires if w[0] == tags[feed])[1]
    m.port(name, tags[feed], (n + 1) // 2)


def tune(name):
    """Fewest meander rows that resonate in the band inside the element's box; amplitude by bisection."""
    f0 = sum(BANDS[name]) / 2

    def x(rows, amp):
        m = Model()
        add_element(m, name, rows, amp)
        return m.z(f0)[1][0, 0].imag
    for rows in range(3, 41, 2):
        if element(name)[1] / rows < 5 * TR:
            break
        if x(rows, .0095) > 0:
            lo, hi = .001, .0095
            for _ in range(9):
                mid = (lo + hi) / 2
                lo, hi = (mid, hi) if x(rows, mid) < 0 else (lo, mid)
            return name, rows, hi, True
    return name, rows - 2, .0095, False


def scene(tuned, cell, x_from, names, whips=()):
    """Blade elements beside the open lid and the Mac + sled body, gridded from x_from to the right edge."""
    m = Model()
    for n in names:
        add_element(m, n, *tuned[n][:2])
    X1 = .3557
    nx = max(2, round((X1 - x_from) / cell))
    lid_len = float(np.linalg.norm(LID_B - LID_A))
    m.grid(LID_A + [x_from, 0, 0], [X1 - x_from, 0, 0], LID_B - LID_A, nx, max(2, round(lid_len / cell)))
    deep = .2481 if whips else min(.2481, (X1 - x_from) * 1.4)
    ny = max(2, round(deep / cell))
    m.grid([x_from, .2481 - deep, .0275], [X1 - x_from, 0, 0], [0, deep, 0], nx, ny)
    m.grid([x_from, .2481 - deep, .0], [X1 - x_from, 0, 0], [0, deep, 0], nx, ny)
    m.grid([X1, .2481 - deep, .0], [0, 0, .0275], [0, deep, 0], 1, ny)
    m.grid([x_from, .2481, .0], [0, 0, .0275], [X1 - x_from, 0, 0], 1, nx)
    for name, y, h in whips:              # SMA elbow: a stub out of the wall, then a vertical rod
        node = min(((w[2 + 3 * k], w[3 + 3 * k], w[4 + 3 * k]) for w in m.wires for k in (0, 1)
                    if abs(w[2 + 3 * k] - X1) < 1e-6 and abs(w[4 + 3 * k]) < 1e-6), key=lambda q: abs(q[1] - y))
        t = m.wire(node, (.3743, node[1], .0063), 3, 5e-4, True)
        m.path([(.3743, node[1], .0063), (.3743, node[1], .0063 + h)], max(.006, h / 25), 5e-4)
        m.port(name, t, 2)
    return m


def solo(name, tuned):
    """In-place performance of one element: match, bandwidth, efficiency, pattern."""
    lo, hi = BANDS[name]
    f0 = (lo + hi) / 2
    cell = .30 / (f0 / 1000) / 9.5
    m = scene(tuned, cell, max(0., .3557 - 1.0 * .30 / (f0 / 1000)), [name])
    fs = np.linspace(f0 * .9, f0 * 1.1, 9)
    regions = {k: v for k, v in REGIONS.items() if k.startswith(name)}
    fs = np.unique(np.r_[fs, lo, f0, hi, [q for a, b in regions.values() for q in (a, (a + b) / 2, b)]])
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

    def edge(a, b):
        fc = (a + b) / 2
        nt = Match(zs[fc], fc)
        return min(-20 * math.log10(abs((nt.zin(zs[f], f) - 50) / (nt.zin(zs[f], f) + 50))) for f in (a, b))
    reg = {k: edge(*v) for k, v in regions.items()}
    up = 10 ** (g[th <= math.radians(60)] / 10)
    return dict(name=name, rows=tuned[name][0], fits=tuned[name][2], segs=m.nseg(), z0=[zs[f0].real, zs[f0].imag],
                freqs=list(map(float, fs)), rl=[rl[f] for f in fs], edge_rl=min(rl[lo], rl[hi]), regions=reg, q=q, eff=eff, match_eff=eta,
                total_eff_db=10 * math.log10(eff * eta), upper_gain_db=10 * math.log10(up.mean() * eta), peak=float(g.max()) + 10 * math.log10(eta),
                horizon=[float(q) for q in g[9]])


def blade_coupling(tuned, f, cell, x_from):
    names = list(BANDS)
    m = scene(tuned, cell, x_from, names)
    nm, Z = m.z(f)
    return f, nm, Z.real.tolist(), Z.imag.tolist()


def whip_coupling(tuned, f, blade_names):
    """Blade radios and the SMA whips on one body."""
    cell = min(.030, .30 / (f / 1000) / 8.5)
    m = scene(tuned, cell, .3557 - min(.3557, 1.15 * .30 / (f / 1000)) if f > 1500 else 0., blade_names,
              whips=[("HackRF", .0535, .200), ("Flipper Sub-GHz", .0205, .060)])
    nm, Z = m.z(f)
    return f, nm, Z.real.tolist(), Z.imag.tolist(), m.nseg()


def main():
    r = Report("s03_antennas", "Antennas", "NEC2 (PyNEC), wire-grid Mac body and lid")
    m = plt()
    with ProcessPoolExecutor(4) as ex:
        tuned = {n: (rows, amp, ok) for n, rows, amp, ok in ex.map(tune, BANDS)}
        so = {n: ex.submit(solo, n, tuned) for n in BANDS}
        bc = [ex.submit(blade_coupling, tuned, 2441.75, .0125, .3557 - .125), ex.submit(blade_coupling, tuned, 895.5, .035, .02),
              ex.submit(blade_coupling, tuned, 1575.42, .021, .3557 - .19)]
        wc = [ex.submit(whip_coupling, tuned, f, b) for f, b in ((433.92, ["LoRa"]), (868.0, ["LoRa", "GNSS"]), (915.0, ["LoRa", "GNSS"]), (2441.75, ["Wi-Fi A", "BLE", "Wi-Fi B"]))]
        solos = {n: j.result() for n, j in so.items()}
        bc = [j.result() for j in bc]
        wc = [j.result() for j in wc]

    for n, s in solos.items():
        if not s["fits"]:
            r.add("RISK", f"{n}: resonance inside its {element(n)[1] * 1000:.1f} mm box", "not reached with 1 mm traces",
                  "", "a loading coil has to finish the job and eats part of the signal; a ceramic GNSS chip antenna is the safer choice")
        lo, hi = BANDS[n]
        v = "OK" if s["edge_rl"] >= LIMIT_RL else ("RISK" if s["edge_rl"] >= 4 else "FAULT")
        r.add(v, f"{n}: match across {lo:g} to {hi:g} MHz", f"{s['edge_rl']:.1f} dB return loss at the band edge", f"{LIMIT_RL:.0f} dB")
        e = s["total_eff_db"]
        r.add("OK" if e > -3 else ("RISK" if e > -6 else "FAULT"), f"{n}: efficiency beside the open lid", f"{10 ** (e / 10) * 100:.0f} % ({e:.1f} dB)", "-3 dB good, -6 dB poor",
              f"{s['rows']}-row meander, impedance {s['z0'][0]:.0f} ohm before matching")
    r.value("solo", solos)

    for k, v in solos["LoRa"]["regions"].items():        # one region at a time, matched for it
        r.add("OK" if v >= LIMIT_RL else "RISK", f"{k} on its own ({REGIONS[k][0]} to {REGIONS[k][1]} MHz)", f"{v:.1f} dB return loss at the band edge", f"{LIMIT_RL:.0f} dB")

    # blade coupling
    CM = {}
    nets = {n: Match(complex(*solos[n]["z0"]), sum(BANDS[n]) / 2) for n in BANDS}
    for f, nm, zr, zi in bc:
        Z = np.array(zr) + 1j * np.array(zi)
        for i, a in enumerate(nm):
            for j, b in enumerate(nm):
                if i != j:
                    CM[f"{a}>{b}@{f:.0f}"] = coupling_db(Z, [nets[k] for k in nm], i, j, f)
    f, nm, zr, zi = bc[0]
    ia, ib = nm.index("Wi-Fi A"), nm.index("Wi-Fi B")
    r.add("OK" if CM["Wi-Fi A>Wi-Fi B@2442"] < -15 else "RISK", "isolation between the two Wi-Fi elements", f"{-CM['Wi-Fi A>Wi-Fi B@2442']:.0f} dB", "15 dB for 2 x 2 MIMO")
    r.add("OK" if CM["Wi-Fi B>BLE@2442"] < -30 else "RISK", "isolation, Wi-Fi transmitter to BLE sniffer", f"{-CM['Wi-Fi B>BLE@2442']:.0f} dB", "30 dB",
          "the sniffer misses packets while the Wi-Fi adapter transmits")
    r.add("INFO", "isolation, LoRa transmitter to GNSS element at 868/915 MHz", f"{-CM['LoRa>GNSS@896']:.0f} dB")

    # whips
    for f, nm, zr, zi, seg in wc:
        Z = np.array(zr) + 1j * np.array(zi)
        w = []
        for k, n in enumerate(nm):
            if n == "HackRF":
                w.append(Direct())
            elif n == "Flipper Sub-GHz":
                w.append(Match(Z[k, k], 433.92) if f < 500 else Match(Z[k, k], f))
            else:
                w.append(nets[n])
        for i, a in enumerate(nm):
            for j, b in enumerate(nm):
                if i != j:
                    CM[f"{a}>{b}@{f:.0f}"] = coupling_db(Z, w, i, j, f)
        if f < 500:
            k = nm.index("Flipper Sub-GHz")
            zw = Z[k, k]
            r.add("INFO", "Flipper Zero stub at 433.92 MHz", f"{zw.real:.1f}{zw.imag:+.0f}j ohm before its loading coil", "", f"{seg} wire segments")
        if abs(f - 868) < 1:
            r.add("INFO", "coupling, LoRa blade element to the HackRF whip", f"{CM['LoRa>HackRF@868']:.0f} dB at 868 MHz")
    r.add("INFO", "coupling, Flipper Zero stub to the HackRF whip 33 mm away", f"{CM['Flipper Sub-GHz>HackRF@434']:.0f} dB at 433.92 MHz")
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
    ax[1].set(title="Efficiency beside the open lid", ylabel="%", ylim=(0, 100))
    ax[1].tick_params(axis="x", rotation=20)
    ax[2].remove()
    axp = fig.add_subplot(1, 3, 3, projection="polar")
    ph = np.radians(np.arange(0, 361, 10))
    for n in ("Wi-Fi A", "LoRa", "BLE"):
        h = solos[n]["horizon"]
        axp.plot(ph, np.maximum(h + h[:1], -20), label=n)
    axp.set(ylim=(-20, 8), title="Horizon gain, dBi (180° = over the Mac)")
    axp.legend(loc="lower left", bbox_to_anchor=(-.62, -.12))
    fig.tight_layout()
    fig.savefig(RES / "antennas.png")
    r.save()


if __name__ == "__main__":
    main()
