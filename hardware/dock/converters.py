"""The dock's two LM5177 converters, simulated cycle by cycle: python3 hardware/dock/converters.py        (needs numpy, about 1 min)

What is asked: is the control loop stable from the weakest to the strongest supply, how far does the output move when a load comes or goes, do coil
and shunt suit the current. Every part value is read from the circuit diagram (build_schematic.py), so a change there is tested here.

The model: peak current control as the data sheet (TI SNVSBU4) describes it. A clock starts each cycle; the coil's current rises until it meets the
error amplifier's command less the slope compensation; then it falls until the next clock. Buck above the output voltage, boost below it, and
between them all three states in each cycle. The loop's gain is measured as on the bench: a small sine is added in the feedback line of the running
converter and compared before and behind. The size of the slope compensation is not printed in the data sheet, so every case is run with half,
once and twice the coil's falling slope.
ringing.py looks at the first nanoseconds after each edge, which this model leaves out.
"""
import re
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_schematic as S  # noqa: E402

FS, STEPS = 400e3, 100                                   # Hz; time steps in a cycle, the switching instant is found inside a step
GM, ACS, GM_MAX = 600e-6, 10.0, 150e-6                   # error amplifier, current sense gain, the amplifier's largest current
LIMIT = (38.5e-3, 50e-3, 58.5e-3)                        # V across the shunt, cycle by cycle: least, usual, most
R_FILTER, C_FILTER, R_FET = 20.0, 180e-12, 9.4e-3        # filter at the shunt; one MOSFET, warm
# what is left of a ceramic capacitor at the voltage it stands at, usual value: (uF printed, volts printed) -> [(volts on it, share left)]
DERATE = {(330, 6): [(0, 1), (6, 1)], (22, 63): [(0, 1), (63, .95)], (100, 10): [(0, 1), (5.2, .52), (10, .22)], (10, 50): [(0, 1), (5, .98), (15, .75), (28, .42), (50, .2)]}
COIL_SATURATION = {"C5": 29.0, "CM": 24.0}               # A, Vishay IHLP-5050CE-ER, 2.2 and 4.7 uH
PORTS_W = 30.0                                           # what both ports of the Mac give at most


def number(text):
    """'4u7 24A' -> 4.7e-6, '2m5 1W' -> 2.5e-3, '1k91' -> 1910."""
    m = re.match(r"(?:\d+x )?(\d+)([pnumkMR.]?)(\d*)", text)
    unit = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3, "k": 1e3, "M": 1e6}.get(m[2], 1.0)
    return float(f"{m[1]}.{m[3] or 0}") * unit


def parts_of(t):
    """Values around one converter, from the circuit diagram."""
    out = "+5V2" if t == "C5" else "CM_OUT"
    v = {"C": []}
    for p in S.all_parts():
        n = set(p["nets"].values())
        if p["kind"] == "L" and f"{t}_L" in n:
            v["L"], v["dcr"] = number(p["value"]), float(re.search(r"(\d+)mohm", p["value"])[1]) * 1e-3
        elif p["kind"] == "RS" and f"{t}_SW1" in n:
            v["rs"] = number(p["value"])
        elif p["kind"] == "R" and n == {f"{t}_COMP", f"{t}_CZ"}:
            v["rc"] = number(p["value"])
        elif p["kind"] == "C" and n == {f"{t}_CZ", "GND"}:
            v["cc"] = number(p["value"])
        elif p["kind"] == "C" and n == {f"{t}_COMP", "GND"}:
            v["cp"] = number(p["value"])
        elif p["kind"] == "R" and n == {f"{t}_FB", "GND"}:
            v["low"] = number(p["value"])
        elif p["kind"] == "R" and n == {f"{t}_FB", out}:
            v["top"] = number(p["value"])
        elif p["kind"] == "C" and n == {out, "GND"} and p["note"].startswith("output"):
            m = re.match(r"(?:(\d+)x )?(\d+)u (\d+)(?:\.\d+)?V", p["value"])
            v["C"].append((int(m[1] or 1), int(m[2]), int(m[3])))
    return v


def capacity(v, volts):
    """Usual capacitance at the output, F."""
    return sum(n * uf * 1e-6 * np.interp(volts, *zip(*DERATE[uf, rated])) for n, uf, rated in v["C"])


def run(v, vin, vout, load, cycles, slope=1.0, cap=1.0, sine=None, limit=LIMIT[1], step=None, start=None):
    """All arguments may be arrays of one length: that many converters run side by side. load: A. step: (cycle, new load in A). sine: (Hz, V) in the
    feedback line. Gives the voltage in the middle and at the end of each cycle, the coil's peak, and the feedback line before and behind the sine."""
    vin, vout, load, slope, cap = np.broadcast_arrays(*(np.atleast_1d(np.asarray(a, float)) for a in (vin, vout, load, slope, cap)))
    n, dt, period = len(vin), 1 / FS / STEPS, 1 / FS
    L, C = v["L"], capacity(v, vout) * cap
    esr = 1e-3
    ratio = v["low"] / (v["low"] + v["top"])
    ref = vout * ratio
    boost = vin < vout * 1.1                              # LO2 works
    buck = vin > vout * .92                               # LO1 works
    t3 = np.where(boost & buck, .12, 0.0)                 # share of the cycle for the third state where all three run
    fall = np.where(buck, vout, vout - vin) / L
    se = slope * np.maximum(fall, .1 * vout / L)          # A/s
    r_on = 2 * R_FET + v["rs"] + v["dcr"]
    # start in balance
    gain_in = np.where(boost & ~buck, vout / vin, 1.0)
    i = load * gain_in if start is None else start.copy()
    q, vc = vout.copy(), None
    duty = np.where(boost & ~buck, 1 - vin / vout, np.where(buck & ~boost, vout / vin, .15))
    peak0 = i + .5 * duty * period * np.where(boost & ~buck, vin, np.where(buck & ~boost, vin - vout, vin)) / L + se * duty * period
    cz = cmd = peak0 * v["rs"] * ACS
    sense = i.copy()
    top = (limit / v["rs"] + se * period) * v["rs"] * ACS        # COMP mirrors the peak current (data sheet, 7.3.7): the slope does not eat into the limit
    freq, amp = (0.0, 0.0) if sine is None else sine
    freq, amp = np.broadcast_to(freq, n), np.broadcast_to(amp, n)
    v_mid, v_end, i_peak, before, behind = (np.empty((cycles, n)) for _ in range(5))
    tau = R_FILTER * C_FILTER
    t = 0.0
    for k in range(cycles):
        if step and k == step[0]:
            load = np.broadcast_to(np.asarray(step[1], float), n)
        on, peak = np.ones(n, bool), i.copy()
        acc_a, acc_b = np.zeros(n), np.zeros(n)
        for s in range(STEPS):
            ic = np.minimum(cmd / ACS / v["rs"] - se * s * dt, limit / v["rs"])
            third = s >= STEPS * (1 - t3)
            up = np.where(boost, vin, vin - q)
            down = np.where(buck & boost, np.where(third, -q, vin - q), np.where(buck, -q, vin - q))
            drop = i * r_on
            rate = (up - drop) / L
            # share of this step before the comparator trips: the sensed current lags behind by the filter
            share = np.where(on, np.clip((ic - sense) / np.maximum((rate + se) * dt, 1e-12), 0, 1), 0.0)
            on = on & (share >= 1)
            i_new = i + dt * (share * rate + (1 - share) * (down - drop) / L)
            sense = sense + (dt / (dt + tau)) * (i_new - sense)
            mean = (i + i_new) / 2
            flows = np.where(boost, (1 - share) * mean, mean)             # with LO2 on, the coil's current does not reach the output
            iq = flows - load
            vo = q + iq * esr
            q = q + dt * iq / C
            i = i_new
            peak = np.maximum(peak, i)
            wave = amp * np.sin(2 * np.pi * freq * t)
            fb = vo * ratio + wave
            ig = np.clip(GM * (ref - fb), -GM_MAX, GM_MAX)
            ir = (cmd - cz) / v["rc"]
            cmd = np.clip(cmd + dt * (ig - ir) / v["cp"], -.05, top)
            cz = cz + dt * ir / v["cc"]
            acc_a, acc_b = acc_a + vo * ratio, acc_b + fb
            if s == STEPS // 2:
                v_mid[k] = vo
            t += dt
        v_end[k], i_peak[k], before[k], behind[k] = vo, peak, acc_b / STEPS, acc_a / STEPS
    return dict(mid=v_mid, end=v_end, peak=i_peak, x=before, y=behind, state=i)


F_TEST = np.geomspace(1.5e3, 90e3, 17)


def loop(v, cases):
    """Bench measurement of the loop for each case (vin, vout, load, slope, cap): crossover (Hz), phase margin (deg), gain margin (dB)."""
    rows = [(c, f) for c in cases for f in F_TEST]
    a = np.array([c for c, _ in rows], float).T
    f = np.array([q for _, q in rows])
    settle, look = 300, 500
    f = np.round(f * look / FS) * FS / look                                # whole waves in the window
    r = run(v, a[0], a[1], a[2], settle + look, a[3], a[4], sine=(f, 4e-3))
    k = np.arange(look)[:, None] / FS
    e = np.exp(-2j * np.pi * f * k)
    x, y = ((r[q][settle:] - r[q][settle:].mean(0)) * e for q in "xy")
    g = (-y.sum(0) / x.sum(0)).reshape(len(cases), -1)
    f = f.reshape(len(cases), -1)
    out = []
    for gi, fi in zip(g, f):
        db, ph = 20 * np.log10(abs(gi)), np.degrees(np.unwrap(np.angle(gi)))
        ph -= 360 * round((ph[0] + 100) / 360)
        below = np.flatnonzero(db < 0)
        if len(below) == 0 or below[0] == 0:
            out.append((fi[0] if len(below) else fi[-1], np.nan, np.nan))
            continue
        j = below[0]
        w = db[j - 1] / (db[j - 1] - db[j])
        fc, pm = fi[j - 1] * (fi[j] / fi[j - 1]) ** w, 180 + ph[j - 1] + w * (ph[j] - ph[j - 1])
        turn = np.flatnonzero(ph < -180)
        gm = 99.0
        if len(turn) and turn[0]:
            m = turn[0]
            u = (ph[m - 1] + 180) / (ph[m - 1] - ph[m])
            gm = -(db[m - 1] + u * (db[m] - db[m - 1]))
        out.append((fc, pm, gm))
    return out


# (converter, supply V, output V, most load A) that the sled can meet. Loads on the Mac's ports end at 30 W; the Mac converter runs from a charger only
POINTS = [("C5", 4.3, 5.12, PORTS_W * .9 / 5.12), ("C5", 5.0, 5.12, PORTS_W * .9 / 5.12), ("C5", 9.0, 5.12, 5.0), ("C5", 15.0, 5.12, 8.0), ("C5", 20.0, 5.12, 11.8), ("C5", 28.0, 5.12, 11.8), ("C5", 48.0, 5.12, 11.8),
          ("CM", 15.0, 5.0, 3.0), ("CM", 48.0, 5.0, 3.0), ("CM", 15.0, 20.0, 1.5), ("CM", 20.0, 20.0, 4.0), ("CM", 28.0, 20.0, 5.0), ("CM", 48.0, 20.0, 5.0), ("CM", 20.0, 28.0, 2.8), ("CM", 28.0, 28.0, 4.4), ("CM", 48.0, 28.0, 5.0)]


def report(t):
    """Text lines and faults for one converter."""
    v, bad, text = parts_of(t), [], []
    pts = [p[1:] for p in POINTS if p[0] == t]
    corners = [(s, c) for s in (.5, 1.0, 2.0) for c in (.65, 1.0, 1.25)]        # slope; capacitors: tolerance, age and cold, or new and warm
    cases = [(vi, vo, i * share, s, c) for vi, vo, i in pts for share in (.15, 1.0) for s, c in corners]
    res = loop(v, cases)
    by = defaultdict(list)
    for (vi, vo, *_), r in zip(cases, res):
        by[vi, vo].append(r)
    text.append(f"{'supply':>7} {'output':>7} {'load':>6}  {'crossover':>14} {'phase margin':>13} {'gain margin':>12} {'load goes':>10} {'load comes':>11} {'coil peak':>10}")
    vi, vo, full = (np.array(q) for q in zip(*pts))
    rep = np.tile(np.arange(len(pts)), len(corners))
    s, c = (np.repeat([q[k] for q in corners], len(pts)) for k in (0, 1))
    away = run(v, vi[rep], vo[rep], full[rep], 700, s, c, step=(300, full[rep] * .1))
    comes = run(v, vi[rep], vo[rep], full[rep] * .3, 700, s, c, step=(300, full[rep]))
    steady = run(v, vi, vo, full, 300)
    for k, (a, b, i) in enumerate(pts):
        fc, pm, gm = (np.array(q) for q in zip(*by[a, b]))
        up = (away["mid"][295:, rep == k] / b - 1).max() * 100
        dn = (comes["mid"][295:, rep == k] / b - 1).min() * 100
        ip = steady["peak"][250:, k].max()
        text.append(f"{a:6.1f}V {b:6.2f}V {i:5.1f}A  {np.nanmin(fc) / 1e3:5.1f} to {np.nanmax(fc) / 1e3:4.1f}k {np.nanmin(pm):9.0f} deg {np.nanmin(gm):9.0f} dB {up:+9.1f}% {dn:+10.1f}% {ip:8.1f}A")
        if np.isnan(pm).any() or np.nanmin(pm) < 45 or np.nanmin(gm) < 8:
            bad.append(f"{t} at {a} V in, {b} V out: phase margin {np.nanmin(pm):.0f} deg, gain margin {np.nanmin(gm):.0f} dB")
        most = 6 if t == "C5" else 3.5 + 50 / b                                       # 5.12 V stays between 4.81 and 5.43 V; USB PD lets a source move by 0.5 V beyond its 5 %, of which 1.5 go to the resistors
        if up > most or dn < -most:
            bad.append(f"{t} at {a} V in, {b} V out: a load step moves the output by {up:+.1f} and {dn:+.1f} %")
        if ip > LIMIT[0] / v["rs"]:
            bad.append(f"{t} at {a} V in, {b} V out: the coil's peak of {ip:.1f} A meets the current limit, which may start at {LIMIT[0] / v['rs']:.1f} A")
    if LIMIT[2] / v["rs"] > COIL_SATURATION[t] * 1.1:
        bad.append(f"{t}: the current limit may be {LIMIT[2] / v['rs']:.1f} A, the coil saturates at {COIL_SATURATION[t]:.0f} A")
    return text, bad


if __name__ == "__main__":
    faults = []
    names = {"C5": "5.1 V converter", "CM": "Mac converter"}
    with ProcessPoolExecutor(2) as ex:
        both = list(ex.map(report, names))
    for (t_, name), (lines, b_) in zip(names.items(), both):
        print(name, {k: q for k, q in parts_of(t_).items()})
        print(*lines, sep="\n")
        faults += b_
    for b_ in faults:
        print("FAIL", b_)
    sys.exit(bool(faults))
