"""The antenna cover: does direction finding work next to a metal laptop, how well does the YouLoop hear, how long does it run on
the Mac's battery, what does it all weigh?

The five whips, the open lid, the Mac and the sled are one wire model (NEC2). What each whip receives from every direction is the
table that scripts/cover_bearing.py works with. The test then changes what a real one would get wrong: another lid angle between
the tabulated ones, a lid sensor that is a degree off, whips a millimetre off their place, channels that do not match, noise."""
import json
import math
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from common import RES, Report, plt
from nec import Model
from params import C, P, ROOT
import whips

sys.path.insert(0, str(ROOT / "scripts"))
import cover_bearing as cb  # noqa: E402
import power_plan  # noqa: E402

ARRAY = [q for q in C.COVER_WHIPS if q[0].startswith("Kraken")]
POS = [whips.FEET[q[0]] for q in ARRAY]
STEP = 5
LEANS = (10, 13, 17, 21, 24)                            # degrees past upright, inside LID_LEAN
TESTS = (12, 15, 19, 23)
LIMIT = 5.0                                              # degrees RMS, the usual claim for a small five-element array


def model(mhz, h, lean, pos, extra):
    """Mac + sled as a box, the lid leaning back, the whips over the braids of their coax.
    extra: "" or "HackRF" (its whip up) or "charger" (1.2 m of cable at the sled's left edge)."""
    lam, m, W, D = 300 / mhz, Model(), C.W / 1000, C.D / 1000
    cell = max(.03, min(.06, lam / 9))
    nx, ny, l = max(2, round(W / cell)), max(2, round(D / cell)), math.radians(lean)
    m.grid([0, 0, .0275], [W, 0, 0], [0, D, 0], nx, ny)
    m.grid([0, 0, 0], [W, 0, 0], [0, D, 0], nx, ny)
    for y in (0, D):
        m.grid([0, y, 0], [0, 0, .0275], [W, 0, 0], 1, nx)
    for x in (0, W):
        m.grid([x, 0, 0], [0, 0, .0275], [0, D, 0], 1, ny)
    m.grid([0, D, .0275], [W, 0, 0], [0, .2455 * math.sin(l), .2455 * math.cos(l)], nx, ny)
    names = [q[0] for q in ARRAY]
    whips.add(m, mhz, {**{n: h for n in names}, **({"HackRF": .2} if extra == "HackRF" else {})}, dict(zip(names, pos)))
    if extra == "charger":
        m.wire((0, 0, 0), (-1.2, 0, 0), math.ceil(1.2 / (lam / 12)), 2e-3)
    return m


def response(a):
    """Voltage each of the five receivers sees for a vertically polarised wave from every direction, 5 degrees over the horizon
    (by reciprocity: from the field each whip radiates, and the port matrix with 50 ohm behind every whip)."""
    mhz, h, lean, pos, extra = a
    m = model(mhz, h, lean, pos, extra)
    names, Y = m.y_matrix(mhz)
    E = []
    for n in names:
        c = m._ctx(mhz)
        c.ex_card(0, m.ports[n][0], m.ports[n][1], 0, 1.0, 0, 0, 0, 0, 0)
        c.rp_card(0, 1, 360 // STEP, 0, 0, 0, 0, 85.0, 0.0, 0.0, float(STEP), 0.0, 0.0)
        E.append(np.array(c.get_radiation_pattern(0).get_e_theta()).reshape(-1))
    return (np.linalg.inv(Y + np.eye(len(names)) / 50) @ np.array(E))[:5]


def off(d):
    return np.abs((d + 180) % 360 - 180)


def errors(truth, table, lid, rng, trials=6, snr=15.0):
    """Bearing errors, degrees, over every direction: channel errors of 0.5 dB and 3 degrees, a lid sensor 1 degree off, noise."""
    out, sc = [], np.sqrt(np.mean(np.abs(truth) ** 2))
    for _ in range(trials):
        g = 10 ** (rng.normal(0, .5, 5) / 20) * np.exp(1j * np.radians(rng.normal(0, 3, 5)))
        lid_ = float(np.clip(lid + rng.normal(0, 1), LEANS[0], LEANS[-1]))
        for k in range(0, 360, 10):
            s = rng.normal(size=64) + 1j * rng.normal(size=64)
            n = (rng.normal(size=(5, 64)) + 1j * rng.normal(size=(5, 64))) * sc * 10 ** (-snr / 20)
            b, _ = cb.bearing(cb.covariance((g * truth[:, k // STEP])[:, None] * s + n), table, lid_)
            out.append(off(b - k))
    return np.array(out)


def loop_noise():
    """YouLoop on the Airspy HF+ Discovery: the noise that is in the air anyway (ITU-R P.372, residential) against the receiver's own.
    The loop is taken as one plain turn into 50 ohm, its transformer as free of loss."""
    a, mu = P["loop_d"] / 2, 4e-7 * math.pi
    L, area = mu * a * (math.log(8 * a / P["rg402_r"]) - 2), math.pi * a ** 2
    own = math.sqrt(10 ** ((P["airspy_mds_dbm"] - 10 * math.log10(500)) / 10) * 1e-3 * 50)          # V per root Hz at 50 ohm
    rows = {}
    for f in (1, 3, 7, 14, 28):
        air = 10 ** ((72.5 - 27.7 * math.log10(f) + 20 * math.log10(f) - 95.5) / 20) * 1e-6          # V/m per root Hz
        w = 2 * math.pi * f * 1e6
        rows[f] = 20 * math.log10(air * w * area / 299792458 * 50 / abs(50 + 1j * w * L) / own)
    return area, L, rows


def main():
    r = Report("s12_cover", "Antenna cover", "NEC2 with the open Mac in the model; scripts/cover_bearing.py; link and power sums")
    rng = np.random.default_rng(5)
    jobs = {}
    with ProcessPoolExecutor(4) as ex:
        for mhz, h in C.WHIP_SETTINGS.items():
            h /= 1000
            for l in LEANS:
                jobs[mhz, "table", l] = ex.submit(response, (mhz, h, l, POS, ""))
            for l in TESTS:
                pos = [(x + dx, y + dy) for (x, y), (dx, dy) in zip(POS, rng.normal(0, .001, (5, 2)))]
                jobs[mhz, "real", l] = ex.submit(response, (mhz, h * 1.01, l, pos, ""))
            jobs[mhz, "HackRF whip up", 17] = ex.submit(response, (mhz, h, 17, POS, "HackRF"))
            jobs[mhz, "charger", 17] = ex.submit(response, (mhz, h, 17, POS, "charger"))
            jobs[mhz, "lid wide open", 45] = ex.submit(response, (mhz, h, 45, POS, ""))
        got = {k: j.result() for k, j in jobs.items()}
    ph = np.radians(np.arange(0, 360, STEP))
    res = {}
    for mhz in C.WHIP_SETTINGS:
        table = cb.Table({l: got[mhz, "table", l] for l in LEANS})
        e = np.concatenate([errors(got[mhz, "real", l], table, l, rng) for l in TESTS])
        ideal = np.exp(2j * np.pi * mhz / 300 * np.array([x * np.cos(ph) + y * np.sin(ph) for x, y in POS]))
        it = cb.Table({l: ideal for l in LEANS})
        e0 = errors(got[mhz, "real", 15], it, 15, rng, 2)
        ek = errors(got[mhz, "HackRF whip up", 17], table, 17, rng, 2)
        ec = errors(got[mhz, "charger", 17], table, 17, rng, 2)
        ew = errors(got[mhz, "lid wide open", 45], table, 24, rng, 2)
        rms = lambda q: float(np.sqrt(np.mean(q ** 2)))
        res[mhz] = dict(rms=rms(e), p95=float(np.percentile(e, 95)), ideal=rms(e0), hackrf_up=rms(ek), lid45=rms(ew), charger=rms(ec))
        v = "FAULT" if res[mhz]["rms"] > 2 * LIMIT else "RISK" if res[mhz]["rms"] > LIMIT or res[mhz]["p95"] > 2 * LIMIT else "OK"
        r.add(v, f"bearing error at {mhz} MHz, table for this Mac, whips at {C.WHIP_SETTINGS[mhz]:.0f} mm", f"{res[mhz]['rms']:.1f} degrees RMS, 95 % within {res[mhz]['p95']:.0f}", f"{LIMIT:.0f} degrees RMS",
              f"one signal, 15 dB over the noise, no echoes; without the table {res[mhz]['ideal']:.0f} degrees, with the HackRF's whip up {res[mhz]['hackrf_up']:.1f}, lid leaning 45 degrees {res[mhz]['lid45']:.0f}, charger cable plugged in {res[mhz]['charger']:.1f}")
    r.value("bearing", res)
    r.add("RISK", "the table is calculated, not measured", "turn the sled once round in front of a steady transmitter for each band", "", "a metal table, a hand or a wall beside the cover changes it; echoes in a room are not in this simulation")
    lens = json.loads((ROOT / "model/cable_lengths_mm.json").read_text())
    from s04_interference import coax
    total = {k: lens[k] + lens["cover"][k] for k in C.LANES}
    k5 = [total[f"Kraken CH{i}"] for i in range(5)]
    r.add("INFO", "KrakenSDR: cable from the whip to the board", f"{max(k5):.0f} mm, all five cut to the same length: {coax(max(k5), 434):.1f} dB lost at 434 MHz, {coax(max(k5), 1090):.1f} dB at 1090 MHz")

    a, L, rows = loop_noise()
    lost = {f: 10 * math.log10(1 + 10 ** (-v / 10)) for f, v in rows.items()}          # how far the receiver's own noise lifts the floor
    r.add("OK" if max(lost.values()) < 3 else "RISK", "YouLoop on the Airspy: weak signals lost in the receiver's own noise", ", ".join(f"{f} MHz {v:.0f} dB" for f, v in lost.items()), "3 dB",
          f"{a * 1e4:.0f} cm2, {L * 1e6:.1f} uH, no amplifier, so no power through the coax; hang it 1 to 2 m from the Mac, whose own noise is not in this sum")

    # battery and weight
    plan = power_plan.plan(0)
    for name, sled in (("direction finding (KrakenSDR and Linux computer on)", plan["input_w"]),
                       ("radios off, dock only", (C.POWER_W["Dock board (controllers, USB 2.0 hub)"] + C.POWER["overhead_w"]) / C.POWER["eff_backfeed"])):
        t = P["mac_battery_wh"] * .95 / (sled + P["mac_use_w"])
        r.add("INFO", f"running time on the Mac's battery: {name}", f"{t:.1f} h, {t + P['bank_wh'] * .85 / (sled + P['mac_use_w']):.1f} h with a {P['bank_wh']:.0f} Wh USB-C power bank", "", f"sled {sled:.0f} W, Mac {P['mac_use_w']:.0f} W (light use, assumed)")
    m_ = json.loads((ROOT / "model/cover_mass.json").read_text())
    r.add("INFO", "cover, hinge, rail and all antennas", f"{m_['total_g']:.0f} g; {m_['closed_mm']:.1f} mm thick closed, feet included", "", "volumes from the model")
    r.value("mass", m_)

    m = plt()
    fig = m.figure(figsize=(11, 3.4))
    ax = fig.add_subplot(1, 2, 1)
    x = np.arange(len(res))
    ax.bar(x - .2, [q["rms"] for q in res.values()], .38, label="with the table for this Mac", color="#2a78d6")
    ax.bar(x + .2, [min(q["ideal"], 60) for q in res.values()], .38, label="ideal antennas assumed (cut off at 60)", color="#d9622b")
    ax.axhline(LIMIT, color="#888", ls="--", lw=.8)
    ax.set(title="Bearing error, degrees RMS", xticks=x, xticklabels=[f"{f} MHz" for f in res], ylim=(0, 62))
    ax.legend()
    axp = fig.add_subplot(1, 2, 2, projection="polar")
    g = got[434, "table", 17]
    for k, (n, *_) in enumerate(ARRAY):
        y = 20 * np.log10(np.abs(g[k]) / np.abs(g).max())
        axp.plot(np.r_[ph, ph[0]], np.r_[y, y[0]], label=n.replace("Kraken ", ""))
    axp.set(ylim=(-25, 2), title="What each whip hears at 434 MHz, dB (90° = behind the lid)")
    axp.legend(loc="lower left", bbox_to_anchor=(1.02, 0))
    fig.tight_layout()
    fig.savefig(RES / "cover.png")
    np.savez_compressed(RES / "cover_table.npz", **{f"{mhz}_{l}": got[mhz, "table", l].astype(np.complex64) for mhz in C.WHIP_SETTINGS for l in LEANS})
    r.save()


if __name__ == "__main__":
    main()
