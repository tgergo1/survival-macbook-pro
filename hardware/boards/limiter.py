"""The HackRF's guard before its switch has opened: python3 hardware/boards/limiter.py        (needs ngspice, a few seconds)

An outside signal that overdrives the front end's amplifier meets the limiter SKY16602 first. It lets about +6 dBm through (data sheet: 6 dBm at
0.9 GHz, compression from 6.7 dBm at most), and the detector needs 0.16 us to open the last switch. Until then the parts between limiter and switch
must keep the HackRF near the -5 dBm that its papers allow for ever: two pairs of Schottky diodes, each followed by a resistor pad.
Asked here: what reaches the HackRF in that time, and what do the parts cost while nothing is wrong (loss and mismatch from 1 MHz to 6 GHz)?
Values are read from the circuit diagram. Diode BAT15: model fitted to the data sheet's 0.25 V at 1 mA, 0.35 V at 10 mA, 0.2 pF, 0.2 nH. "Weak" is the
highest forward voltage it allows, 0.32 V at 1 mA. Each part's way to ground adds 0.15 nH, each 0402 resistor 0.35 nH (estimates); the resistors' inductance
and the diodes' capacitance make up for each other.
"""
import math
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
LET_THROUGH = (6.0, 9.0)                    # dBm behind the first limiter: usual, and with 3 dB to spare
SWITCH_DB, HACKRF_DBM = 1.2, -5.0           # HMC849A on its way to the HackRF; what the HackRF takes
IS = {"usual": 9.2e-8, "weak": 6.5e-9}
NET = """guard
.model s d(is={is_} rs=4.5 n=1.02 cjo=0.18p m=0.05 eg=0.69 xti=2 vj=0.2 bv=4.2 ibv=1e-5)
Vs s 0 dc 0 ac 2 sin(0 {emf} {f})
Rs s g 50
{chain}
Rsw1 o m {t1}
Rsw2 m 0 {t2}
Rsw3 m load {t1}
Rl load 0 50
.options temp={temp} reltol=1e-4
"""


def chain():
    """What the diagram has between GUARDED and the switch, as SPICE lines: diodes to ground, pads, coupling capacitor."""
    sys.path[:0] = [str(HERE), str(HERE.parent / "dock")]
    import build_boards as B
    out, name = [], {"GUARDED": "g", "GND": "0", "HMC_RX": "o"}
    for p in [q for _, _, groups in B.front_board() for _, ps in groups for q in ps]:
        n = {k: name.get(v, v.lower()) for k, v in p["nets"].items()}
        ends = set(p["nets"].values())
        k = len(out)
        if p["kind"] == "D" and p["value"].startswith("BAT15"):
            out += [f"Ld{k} {n['2']} da{k} 0.35n", f"D{k} da{k} {n['1']} s", f"Cp{k} {n['2']} {n['1']} 0.03p"]
        elif p["kind"] == "R" and ends <= {"GUARDED", "PAD_A", "PAD_B", "PAD_C", "PAD_D", "GND"}:
            out += [f"R{k} {n['1']} ra{k} {p['value'].replace('R', '.')}", f"Lr{k} ra{k} {n['2']} 0.35n"]
        elif p["kind"] == "C" and p["nets"]["2"] == "HMC_RX":
            out.append(f"C{k} {n['1']} {n['2']} 100p")
    return "\n".join(out)


def spice(text):
    with tempfile.NamedTemporaryFile("w", suffix=".cir") as f:
        f.write(text)
        f.flush()
        return subprocess.run(["ngspice", "-b", f.name], capture_output=True, text=True, timeout=100).stdout


def pad(db):
    k = 10 ** (db / 20)
    return 50 * (k - 1) / (k + 1), 100 * k / (k * k - 1)


def values(parts, **kw):
    a = dict(is_=IS["usual"], emf=.01, f=1e9, temp=27, chain=parts, t1=pad(SWITCH_DB)[0], t2=pad(SWITCH_DB)[1]) | kw
    return NET.format(**a)


def reaches(parts, dbm, f, diode, temp):
    """dBm at the HackRF: the power of a sine with the highest peak that is seen, so nothing is averaged away."""
    n = 8 / f + (2e-9 if f > 1e9 else 0)
    out = spice(values(parts, is_=IS[diode], emf=2 * math.sqrt(2 * 50 * 10 ** (dbm / 10) / 1e3), f=f, temp=temp) + f".tran {1 / f / 200} {n} {n / 2} {1 / f / 200}\n.control\nrun\nmeas tran a MAX v(load)\nmeas tran b MIN v(load)\nquit\n.endc\n.end\n")
    a, b = (float(re.search(rf"^{k}\s*=\s*([-+.\de]+)", out, re.M)[1]) for k in "ab")
    return 10 * math.log10(((a - b) / 2) ** 2 / 100 * 1e3)


def small(parts):
    """[(MHz, loss dB, return loss dB)] for signals far below the limit."""
    out = spice(values(parts) + ".ac dec 12 10meg 6g\n.control\nrun\nlet loss=-db(v(load))\nlet back=-db(v(g)-1)\nprint loss back\nquit\n.endc\n.end\n")
    return [(float(a) / 1e6, float(b), float(c)) for a, b, c in re.findall(r"^\d+\s+([\d.e+-]+)\s+([\d.e+-]+)\s+([\d.e+-]+)\s*$", out, re.M)]


if __name__ == "__main__":
    parts, bad = chain(), 0
    todo = [(p, f, d, t) for p in LET_THROUGH for f in (3e7, 1e8, 1e9, 2.4e9, 5.8e9) for d, t in (("usual", 27), ("weak", -20), ("weak", 27), ("usual", 70))]
    with ThreadPoolExecutor(4) as ex:
        res = dict(zip(todo, ex.map(lambda q: reaches(parts, *q), todo)))
        low = small(parts)
    print(f"behind the limiter   at the HackRF in the first 0.16 us (it takes {HACKRF_DBM:.0f} dBm)")
    for p in LET_THROUGH:
        for f in sorted({q[1] for q in todo}):
            r = [res[p, f, d, t] for q, g, d, t in todo if (q, g) == (p, f)]
            print(f"{p:+7.0f} dBm {f / 1e6:7.0f} MHz   {res[p, f, 'usual', 27]:+5.1f} dBm, at worst {max(r):+5.1f} dBm")
            bad += p == LET_THROUGH[0] and res[p, f, "usual", 27] > HACKRF_DBM or max(r) > HACKRF_DBM + (1.5 if p == LET_THROUGH[0] else 3)
    print("loss with the switch, return loss: " + ", ".join(f"{f:.0f} MHz {a:.1f} / {b:.0f} dB" for f, a, b in low[::6] + low[-1:]))
    bad += min(b for f, _, b in low if f < 5000) < 10
    print("too much" if bad else "all within limits")
    sys.exit(bool(bad))
