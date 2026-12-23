"""The dock's firmware against the Python logic it was ported from.

    python -m emulator.test_firmware        (about 15 s)

logic.c is compiled for this computer and stepped beside scripts/dock_logic.py through random days. Every switch, offer, fan
speed and transmit permission must agree at every tick."""
import ctypes as ct
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
FW = ROOT / "firmware/dock"
sys.path[:0] = [str(ROOT / "scripts"), str(FW)]
import dock_logic as L  # noqa: E402
import gen_config as G  # noqa: E402


class Contract(ct.Structure):
    _fields_ = [("mv", ct.c_uint16), ("ma", ct.c_uint16)]


class State(ct.Structure):
    _fields_ = [("on", ct.c_uint16), ("hot", ct.c_uint16), ("tx_ok", ct.c_uint16), ("offer", Contract), ("charger_w", ct.c_int32), ("port_uw", ct.c_int32 * 2), ("integ", ct.c_int32),
                ("fan_pm", ct.c_uint16), ("settle", ct.c_uint16), ("wait", ct.c_uint16), ("trim_wait", ct.c_uint16), ("trim", ct.c_uint8), ("amplifier", ct.c_bool)]


class Input(ct.Structure):
    _fields_ = [("charger_w", ct.c_int32), ("accepted", Contract), ("want", ct.c_uint16), ("tx_requests", ct.c_uint16), ("plate_cc", ct.c_int32), ("port_uw", ct.c_int32 * 2),
                ("hackrf_exposed", ct.c_bool), ("silent", ct.c_bool)]


def library(source=None):
    """logic.c as a shared library. source: another version of the file, to see that the comparison notices a fault."""
    d = tempfile.mkdtemp()
    src = Path(d) / "logic.c"
    src.write_text(source or (FW / "logic.c").read_text())
    subprocess.run(["cc", "-shared", "-fPIC", "-O2", "-Wall", "-Wextra", "-Werror", f"-I{FW}", str(src), "-o", f"{d}/logic.so"], check=True)
    return ct.CDLL(f"{d}/logic.so")


class CDock:
    """The C logic behind the interface of dock_logic.Dock, so any test or simulation can use either."""

    def __init__(self, lib):
        self.lib, self.s = lib, State()
        lib.dock_init(ct.byref(self.s))

    def step(self, charger_w, accepted, want, plate_c, tx, exposed, ports_w=L.BOTH, silent=False):
        con = Contract(round(accepted[0] * 1000), round(accepted[1] * 1000)) if accepted else Contract()
        i = Input(charger_w, con, G.mask(want), G.mask(tx), round(plate_c * 100), (ct.c_int32 * 2)(*[round(w * 1e6) for w in ports_w]), exposed, silent)
        self.lib.dock_step(ct.byref(self.s), ct.byref(i))
        s = self.s
        names = lambda m: {n for n in G.BOARDS if m >> G.BIT[n] & 1}
        self.amplifier = s.amplifier
        return names(s.on), (s.offer.mv / 1000, s.offer.ma / 1000) if s.offer.mv else None, s.fan_pm / 1000, names(s.tx_ok)


def day(seed, lib, ticks=20000):
    """The first tick at which the two disagree, or None."""
    rng = np.random.default_rng(seed)
    py, c = L.Dock(), CDock(lib)
    opt = [k for k in G.BOARDS if k not in L.ALWAYS]
    charger, want, silent, exposed, tx = 0, set(opt), False, True, set()
    plate, ports, acc, offered, timer = 40.0, (15.0, 15.0), None, None, None
    for t in range(ticks):
        if rng.random() < .002:
            k = rng.integers(7)
            if k == 0:
                charger = int(rng.choice([0, 65, 100, 140, 240, 45, 30, 60, 96]))
            elif k == 1:
                want ^= {str(rng.choice(opt))}
            elif k == 2:
                silent = not silent
            elif k == 3:
                exposed = not exposed
            elif k == 4:
                tx = {b for b in sorted(L.TX_RISK) if rng.random() < .6}
            elif k == 5:
                ports = tuple(float(q) for q in rng.choice([0, 2.5, 7.5, 15], 2))
            else:
                plate = float(rng.uniform(25, 70))
        plate = round(plate + rng.normal(0, .02), 2)
        a = py.step(charger, acc, set(want), plate, tx, exposed, ports, silent)
        b = c.step(charger, acc, set(want), plate, tx, exposed, ports, silent)
        if set(a[0]) != b[0] or a[1] != b[1] or abs(a[2] - b[2]) > .003 or set(a[3]) != b[3] or py.amplifier != c.amplifier:
            return seed, t, charger, ports, set(a[0]) ^ b[0], a[1:], b[1:]
        if a[1] != offered:
            offered, timer = a[1], int(rng.integers(10, 60))
        if a[1] is None:
            acc, timer = None, None
        elif timer is not None:
            timer -= 1
            if timer <= 0:
                acc, timer = offered, None
    return None


def days(args):
    lo, hi, source = args
    lib = library(source)
    return [q for q in (day(s, lib) for s in range(lo, hi)) if q]


class SameDecisions(unittest.TestCase):
    def run_days(self, n, source=None):
        k = (n + 3) // 4
        with ProcessPoolExecutor(4) as ex:
            return sum(ex.map(days, [(i, min(i + k, n), source) for i in range(0, n, k)]), [])

    def test_random_days(self):
        bad = self.run_days(160)
        self.assertEqual(bad, [], f"{len(bad)} of 160 days differ")

    def test_notices_faults(self):
        text = (FW / "logic.c").read_text()
        for old, new in (("d->wait = 6000", "d->wait = 5999"), ("steps >= 20", "steps > 20"), ("d->settle = 40;                                   /*", "d->settle = 41;   /*"),
                         ("<= l->peak", "<= l->budget"), ("!HAS(d->on, B_WI_FI_ADAPTER)", "true")):
            self.assertIn(old, text)
            self.assertTrue(self.run_days(24, text.replace(old, new)), f"not noticed: {old} -> {new}")


if __name__ == "__main__":
    unittest.main()
