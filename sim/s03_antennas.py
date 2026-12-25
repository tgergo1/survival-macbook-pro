"""The bought antennas in the cover: what their data sheets promise there, and how much each hears of its neighbours (NEC2).
Direction finding: s12_cover.py.

A stick-on antenna's inside is its maker's business, so its efficiency comes from the data sheet, measured at the distance to metal
that check_model.py enforces. For the coupling it is a straight dipole of the same length, perfectly matched, less that efficiency.
The telescopic whips stand on the antenna board (whips.py) and sit straight on 50 ohm."""
import math
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from common import RES, Report, plt
from nec import Direct, Match, Model, coupling_db
import whips
from params import C, P

ZE = (C.COVER["hinge_z"] - C.COVER["w"][0] - C.COVER["skin"]) / 1000      # height of the stick-on antennas, cover open
HY = C.COVER["hinge_y"] / 1000
ELEMENTS = {e[0]: e for e in C.COVER_ELEMENTS}
LORA = sum(ELEMENTS["LoRa"][5:7]) / 2
LEAN = math.radians(18)
LID_A = np.array([0, C.D / 1000, .0275])
LID_V = np.array([0, .2455 * math.sin(LEAN), .2455 * math.cos(LEAN)])
ARRAY = [f"Kraken CH{i}" for i in range(5)]
LTE_BANDS = ((703, 748), (832, 862), (880, 915), (1710, 1785), (1920, 1980), (2500, 2570))        # uplinks in Europe: bands 28, 20, 8, 3, 1, 7


class Ideal(Match):
    QL = 1e6                                             # the losses are in the data sheet's efficiency


def efficiency(name, mhz):
    """Data-sheet efficiency as a fraction, straight lines between the maker's points."""
    t = C.PRODUCTS[ELEMENTS[name][7]]["eff"]
    return float(np.interp(mhz, sorted(t), [t[f] for f in sorted(t)]))


def add_element(m, name, mhz):
    """A centre-fed dipole along the antenna's long side."""
    _, x0, v0, x1, v1, *_ = ELEMENTS[name]
    x, a, b = (x0 + x1) / 2000, HY + v0 / 1000, HY + v1 / 1000
    n = max(9, math.ceil((b - a) / (300 / mhz / 20)) | 1)
    m.port(name, m.wire((x, a, ZE), (x, b, ZE), n, 5e-4, True), n // 2 + 1)


def couple(mhz, names, heights):
    """Couplings in dB between all antennas in use at one frequency, behind the open lid. heights: whips that are up, metres."""
    m = Model()
    for n in names:
        add_element(m, n, mhz)
    whips.add(m, mhz, heights, lossy=True)
    cell = max(.013, .30 / (mhz / 1000) / 9)
    w, deep = C.W / 1000, min(.2481, .1 + 3 * cell)
    nx, ny = max(2, round(w / cell)), max(2, round(deep / cell))
    m.grid(LID_A, [w, 0, 0], LID_V, nx, max(2, round(.2455 / cell)))
    for z in (0, .0275):
        m.grid([0, .2481 - deep, z], [w, 0, 0], [0, deep, 0], nx, ny)
    m.grid([0, .2481, 0], [0, 0, .0275], [w, 0, 0], 1, nx)
    nm, Z = m.z(mhz)
    nets = [Ideal(Z[k, k], mhz) if n in ELEMENTS else Direct() for k, n in enumerate(nm)]
    loss = [10 * math.log10(efficiency(n, mhz)) if n in ELEMENTS else 0.0 for n in nm]
    q = lambda n: n.replace("Flipper Zero", "Flipper")
    cm = {f"{q(a)}>{q(b)}@{mhz:.0f}": float(coupling_db(Z, nets, i, j, mhz)) + loss[i] + loss[j] for i, a in enumerate(nm) for j, b in enumerate(nm) if i != j}
    refl = {n: float(10 * math.log10(1 - abs((Z[k, k] - 50) / (Z[k, k] + 50)) ** 2)) for k, n in enumerate(nm) if n not in ELEMENTS}
    return cm, refl, m.nseg()


def main():
    r = Report("s03_antennas", "Antennas", "maker's data sheets; NEC2 (PyNEC) with the antenna board, the Mac's body and its lid")
    m = plt()
    solo = {}
    for n, e in ELEMENTS.items():
        pr, f0 = C.PRODUCTS[e[7]], (e[5] + e[6]) / 2
        fs = [(a + b) / 2 for a, b in LTE_BANDS] if n == "LTE" else [f0]
        eff = {round(f): efficiency(n, f) for f in fs}
        lo = min(eff, key=eff.get)
        db = 10 * math.log10(eff[lo])
        solo[n] = dict(total_eff_db=db, eff=eff)
        r.add("OK" if db > -4 else "RISK" if db > -8 else "FAULT", f"{n}: efficiency of the {pr['maker']} {e[7]}", f"{eff[lo] * 100:.0f} % ({db:.1f} dB) at {lo} MHz" + (f", {max(eff.values()) * 100:.0f} % at best" if len(eff) > 1 else ""),
              "-4 dB", f"data sheet, {pr['clear']:.0f} mm from metal ({pr['clear_from']})")
    r.value("solo", solo)

    up = {"HackRF": .2, "Flipper Zero Sub-GHz": .165}
    jobs = {433.92: ([], {**up, **{n: .165 for n in ARRAY}}), LORA: (["LoRa"], {**up, "Flipper Zero Sub-GHz": .083, **{n: .083 for n in ARRAY}}),
            836.0: (["LTE"], {"HackRF": .2, **{n: .083 for n in ARRAY}}), 2441.75: (["Wi-Fi A", "Wi-Fi B", "BLE"], {"HackRF": .2})}
    with ProcessPoolExecutor(4) as ex:
        got = {f: j.result() for f, j in {f: ex.submit(couple, f, *a) for f, a in jobs.items()}.items()}
    CM = {k: v for cm, *_ in got.values() for k, v in cm.items()}
    d = lambda a, b: math.dist([(a[1] + a[3]) / 2, (a[2] + a[4]) / 2], [b["x"], b["v"]]) / 1000
    patch = C.PRODUCTS[C.GNSS_PATCH["product"]]["zenith_dbic"]
    for n, f in (("LoRa", LORA), ("Wi-Fi B", 2441.75), ("LTE", 1575.42)):          # into the GPS patch: straight through the air, both antennas pointing at each other
        CM[f"{n}>GNSS@{f:.0f}"] = 2.15 + 10 * math.log10(efficiency(n, f)) + patch - 20 * math.log10(4 * math.pi * d(ELEMENTS[n], C.GNSS_PATCH) * f * 1e6 / 299792458)
    for (n, f, tx) in (("Flipper Zero Sub-GHz", 433.92, "433.92 MHz, whip at 165 mm"), ("Flipper Zero Sub-GHz", LORA, f"{LORA:.0f} MHz, whip at 83 mm"), ("HackRF", 433.92, "434 MHz, whip at 200 mm")):
        q = got[f][1][n]
        r.add("OK" if q > -3 else "RISK", f"{n}: whip on its jack at {tx}", f"{-q:.1f} dB lost to mismatch", "3 dB", f"{got[f][2]} wire segments")
    r.add("OK" if CM["Wi-Fi A>Wi-Fi B@2442"] < -15 else "RISK", "isolation between the two Wi-Fi antennas", f"{-CM['Wi-Fi A>Wi-Fi B@2442']:.0f} dB", "15 dB for 2 x 2 MIMO")
    r.add("OK" if CM["Wi-Fi B>BLE@2442"] < -30 else "RISK", "isolation, Wi-Fi transmitter to BLE sniffer", f"{-CM['Wi-Fi B>BLE@2442']:.0f} dB", "30 dB",
          "the sniffer misses packets while the Wi-Fi adapter transmits")
    r.value("coupling_db", CM)

    fig, ax = m.subplots(1, 2, figsize=(11, 3.3))
    names = [f"{n}\n{f} MHz" for n in solo for f in solo[n]["eff"]]
    ax[0].bar(names, [100 * v for n in solo for v in solo[n]["eff"].values()], color="#2a78d6", width=.6)
    ax[0].set(title="Efficiency of the stick-on antennas (data sheets)", ylabel="%", ylim=(0, 100))
    ax[0].tick_params(axis="x", labelsize=6)
    show = {k: v for k, v in CM.items() if k.split(">")[0] in ("Flipper Sub-GHz", "LoRa", "LTE", "Wi-Fi B") and not k.split(">")[1].startswith(("Kraken CH1", "Kraken CH2", "Kraken CH3", "Kraken CH4"))}
    ax[1].barh(list(show), [-v for v in show.values()], color="#2a78d6", height=.6)
    ax[1].invert_yaxis()
    ax[1].tick_params(axis="y", labelsize=6)
    ax[1].set(title="Isolation between neighbours", xlabel="dB")
    fig.tight_layout()
    fig.savefig(RES / "antennas.png")
    r.save()


if __name__ == "__main__":
    main()
