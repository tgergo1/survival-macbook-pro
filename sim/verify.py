"""Do the solvers get textbook problems right? Run before trusting anything else here."""
import math
import subprocess
import tempfile
from pathlib import Path

import numpy as np

from common import RES, Report
from params import C, P


def close(r, what, got, want, tol, unit=""):
    err = abs(got - want) / abs(want)
    r.add("OK" if err <= tol else "FAULT", what, f"{got:.4g} {unit}".strip(), f"{want:.4g} {unit}, +-{tol * 100:.0f} %".strip())


def plate_ccx(n=20, a=200.0, t=2.5):
    N = lambda i, j: i * (n + 1) + j + 1
    o = ["*NODE, NSET=NALL"] + [f"{N(i, j)},{i * a / n},{j * a / n},0." for i in range(n + 1) for j in range(n + 1)] + ["*ELEMENT, TYPE=S4, ELSET=B"]
    k = 0
    for i in range(n):
        for j in range(n):
            k += 1
            o.append(f"{k},{N(i, j)},{N(i + 1, j)},{N(i + 1, j + 1)},{N(i, j + 1)}")
    o += ["*MATERIAL, NAME=AL", "*ELASTIC", f"{P['E_al']},0.3", "*DENSITY", "2.7e-9", "*SHELL SECTION, ELSET=B, MATERIAL=AL", str(t), "*BOUNDARY"]
    o += [f"{N(i, j)},3" for i in range(n + 1) for j in range(n + 1) if i in (0, n) or j in (0, n)] + [f"{N(0, 0)},1,2", f"{N(n, 0)},2"]
    o += ["*STEP", "*STATIC", "*DLOAD", "B,GRAV,9810.,0,0,-1", "*NODE PRINT, NSET=NALL", "U", "*END STEP"]
    with tempfile.TemporaryDirectory() as d:
        Path(d, "m.inp").write_text("\n".join(o) + "\n")
        subprocess.run(["ccx", "m"], cwd=d, capture_output=True)
        w = max(-float(q.split()[3]) for q in Path(d, "m.dat").read_text().splitlines() if len(q.split()) == 4)
    D = P["E_al"] * t ** 3 / (12 * (1 - .09))
    return w, .00406 * 2.7e-9 * 9810 * t * a ** 4 / D


def main():
    r = Report("verify", "Solver checks", "textbook problems with known answers")
    from s01_power import spice, sw_run
    o = spice("V1 a 0 PULSE(0 1 0 1n 1n 1 2)\nR1 a b 1k\nC1 b 0 1u IC=0", ["v(b)"], "1u 1m 0 1u uic")
    close(r, "ngspice: RC charge after one time constant", float(np.interp(1e-3, o["t"], o["v(b)"])), 1 - math.exp(-1), .01, "V")
    s = sw_run(False)
    k = s["t"] > 3e-3
    close(r, "ngspice: converter coil ripple while it steps down", float(np.ptp(s["i(Val)"][k])), 5.2 * (1 - 5.2 / 48) / (P["conv5_l"] * P["conv5_f"]), .1, "A")

    from s02_usb import diff_impedance, eye, schedule
    w, h, t, er = .3, .1, .0125, 4.2                  # microstrip against Hammerstad-Jensen
    z, _ = diff_impedance(w, 3.0, h, t, er, 0)
    u = w / h + t / h / math.pi * math.log(1 + 4 * math.e / (t / h / math.tanh(math.sqrt(6.517 * w / h)) ** 2)) * .5 * (1 + 1 / math.cosh(math.sqrt(er - 1)))
    ee = (er + 1) / 2 + (er - 1) / 2 * (1 + 10 / u) ** -.555
    f = 6 + (2 * math.pi - 6) * math.exp(-(30.666 / u) ** .7528)
    close(r, "field solver: two far-apart microstrips", z / 2, 376.73 / (2 * math.pi) * math.log(f / u + math.sqrt(1 + (2 / u) ** 2)) / math.sqrt(ee), .05, "ohm")
    close(r, "eye: matched, loss-free line keeps the full swing", eye(90, 3, 200, 0, lc=(1e-15, 1e-18))[0], P["hs_swing"], .05, "V")
    close(r, "scheduler: a flooded bus carries its capacity", schedule({"x": (80e6, 65536)}, ms=500)["x"][0], P["bulk_pkts"] * 512 / 125e-6, .01, "B/s")

    from nec import Match, Model, coupling_db
    m = Model()
    lam = .299792
    for q, x in (("a", 0), ("b", 1.0)):
        m.port(q, m.wire((x, 0, -lam / 4), (x, 0, lam / 4), 41, 1e-5), 21)
    _, Z = m.z(1000)
    close(r, "NEC2: half-wave dipole resistance", Z[0, 0].real, 73.1, .08, "ohm")
    net = [Match(Z[0, 0], 1000)] * 2
    net[0].QL = 1e9
    close(r, "NEC2: two dipoles 1 m apart against Friis", coupling_db(Z, net, 0, 1, 1000), 2 * 2.15 - 20 * math.log10(4 * math.pi / lam), .02, "dB")

    from s05_receivers import crc24, doa, lora_ser
    msg = f"{int('8D4840D6202CC371C32CE0576098', 16):0112b}"
    r.add("OK" if crc24([int(c) for c in msg]) == 0 else "FAULT", "ADS-B checksum on a real recorded message", "remainder 0", "0")
    e = doa(868, 0, snr_db=40, trials=40)
    r.add("OK" if e < .3 else "FAULT", "direction finder with perfect cables", f"{e:.2f} deg", "0.3 deg (0.5 deg search grid)")
    r.add("OK" if lora_ser(7, -7.5) < .03 < lora_ser(7, -12) else "FAULT", "LoRa SF7 works at its published -7.5 dB and fails 4.5 dB below", f"{lora_ser(7, -7.5) * 100:.1f} % / {lora_ser(7, -12) * 100:.0f} % symbol errors")

    import s07_thermal as th
    from scipy.sparse.linalg import splu
    keep, C.THERMAL["recirc_k"] = C.THERMAL["recirc_k"], 0.0              # no warm air drawn back in, or it counts as heat
    A, s_, cap, sp, *_ = th.build(th.airflow(), mac=0.0, ambient=0.0)       # everything relative to 0 C: s_ is now pure heat
    C.THERMAL["recirc_k"] = keep
    T = splu(A).solve(s_)
    out = float((A.sum(0).A1 if hasattr(A.sum(0), "A1") else np.asarray(A.sum(0)).ravel()) @ T)
    close(r, "heat model: heat out equals heat in", out, sum(C.POWER_W.values()) - .5 * C.POWER_W["Fans (PWM)"] - C.POWER_W["True-heading unit (on the array)"] + th.B5 + 140 * (1 / C.POWER["eff_mac"] - 1), .02, "W")

    wgot, wtheory = plate_ccx()
    close(r, "CalculiX: simply supported plate under its own weight", wgot, wtheory, .04, "mm")

    import s09_rfid as rf
    a, b = rf.rect_loop(-.02, -.02, .02, .02, 0)
    got = rf.seg_field(a, b, np.array([[0, 0, .0]])).sum(1)[0, 2]
    close(r, "coil field at the centre of a square loop", got, 2 * math.sqrt(2) / (math.pi * .04), .001, "A/m")
    r.save()
    return r


if __name__ == "__main__":
    main()
