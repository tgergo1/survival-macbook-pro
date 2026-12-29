"""The dock's firmware against the Python logic it was ported from, and against the program that talks to it.

    make -C firmware/dock && python -m emulator.test_firmware        (about 2 min)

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
from radios.dock import BOARDS, PATHS, Keeper, seal  # noqa: E402


class Contract(ct.Structure):
    _fields_ = [("mv", ct.c_uint16), ("ma", ct.c_uint16)]


class State(ct.Structure):
    _fields_ = [("on", ct.c_uint16), ("hot", ct.c_uint16), ("cold", ct.c_uint16), ("tx_ok", ct.c_uint16), ("offer", Contract), ("charger_w", ct.c_int32), ("port_uw", ct.c_int32 * 2), ("integ", ct.c_int32),
                ("fan_pm", ct.c_uint16), ("settle", ct.c_uint16), ("wait", ct.c_uint16), ("trim_wait", ct.c_uint16), ("trim", ct.c_uint8), ("amplifier", ct.c_bool), ("still", ct.c_bool)]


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
                plate = float(rng.uniform(-40, 25) if rng.random() < .3 else rng.uniform(25, 70))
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
                         ("<= l->peak", "<= l->budget"), ("&& !d->tx_ok;", ";"),
                         ("COLD_MIN[b] + COLD_GAP", "COLD_MIN[b]"), ("d->still && ", "")):
            self.assertIn(old, text)
            self.assertTrue(self.run_days(24, text.replace(old, new)), f"not noticed: {old} -> {new}")


class Wire:
    """What radios.dock.Keeper writes goes straight into the emulated microcontroller."""

    def __init__(self, board):
        self.board, self.out = board, bytearray()
        board.mcu.serial_out = self.out.append

    def write(self, b):
        self.board.mcu.serial_in += b

    def lines(self):
        *done, rest = bytes(self.out).split(b"\n")
        self.out[:] = rest
        return [q.decode() for q in done if q]


class Talks(unittest.TestCase):
    """The real firmware on the emulated board, the real program for the Mac on the other end of the line."""

    def setUp(self):
        from .circuit import HACKRF, KRAKEN, LINUX, Board
        self.linux, self.hackrf, self.kraken, self.b = LINUX, HACKRF, KRAKEN, Board()
        self.k = Keeper(Wire(self.b))
        self.b.plug(240)
        self.run_for(8)

    def run_for(self, seconds, until=lambda: False):
        """Returns the seconds that passed."""
        t0 = self.b.t
        said = -1.0
        while self.b.t - t0 < seconds and not until():
            self.b.step()
            if self.b.t - said >= .1:
                said = self.b.t
                self.k.step(self.b.t)
        return self.b.t - t0

    def test_checksums_with_letters(self):
        letters = 0
        for off in [()] + [(q,) for q in BOARDS] + [("LTE", q) for q in BOARDS if q != "LTE"]:
            self.k.off = set(off)
            want = sum(1 << i for i, q in enumerate(BOARDS) if q not in off)
            letters += any(c in "ABCDEF" for c in seal(f"W,{want:x}").decode().split("*")[1])
            self.run_for(2.5)
            self.assertEqual(self.k.state["want"], want, f"the dock did not take the wish without {off}")
        self.assertGreater(letters, 3)

    def test_filter_and_amplifier(self):
        """From the Mac's wish to the switches of the front end: the way is read off the joined circuit, not off the program."""
        self.k.wish = lambda now: False                     # the modem is quiet
        self.run_for(2)
        for path, name in enumerate(PATHS):
            self.k.path = path
            self.run_for(.6)
            self.assertEqual((self.b.path, self.b.amplifier), (name, True), "with the Wi-Fi card on, which only listens")
        self.k.wish = lambda now: True
        self.run_for(1.5)
        self.assertEqual((self.b.path, self.b.amplifier), ("highpass", False), "the modem may transmit now")
        self.k.wish, self.k.wifi_transmits = lambda now: False, True
        self.run_for(1.5)
        self.assertFalse(self.b.amplifier, "the Wi-Fi card may transmit now")
        self.k.wifi_transmits = False
        self.run_for(1.5)
        self.assertTrue(self.b.amplifier)
        for _ in range(2300):                               # the Mac's program has stopped: back to the straight way, no filter left behind
            self.b.step()
        self.assertEqual(self.b.path, "straight")

    def test_linux_goes_off_after_its_shutdown_time(self):
        self.assertIn(self.linux, self.b.powered)
        self.k.off = {"LINUX_COMPUTER", "LTE"}             # said again every second
        t = self.run_for(40, lambda: self.linux not in self.b.powered)
        self.assertGreater(t, 29, "power was cut before the Linux computer could shut down")
        self.assertLess(t, 33, "the Linux computer was never switched off")
        self.run_for(3)
        self.assertNotIn(self.linux, self.b.powered)
        self.k.off = set()
        self.run_for(10)
        self.assertIn(self.linux, self.b.powered)


class Protects(Talks):
    """Faults of parts and a Mac that says no, on the emulated board with the real firmware."""
    test_checksums_with_letters = test_linux_goes_off_after_its_shutdown_time = test_filter_and_amplifier = None

    def field(self, name):
        self.run_for(1.2)
        return self.k.state[name]

    def test_a_restart_leaves_the_linux_computer_on(self):
        for watts in (0, 240):
            self.restart(watts=watts)
            self.assertTrue(self.run_for(12, lambda: self.linux in self.b.powered) < 12)
            self.run_for(8)
            before = len(self.b.mcu.resets)
            self.b.mcu.hang = True
            lost = self.run_for(12, lambda: self.linux not in self.b.powered)
            self.assertGreaterEqual(lost, 12, f"{watts} W: the Linux computer lost its power when the watchdog restarted the dock")
            self.assertEqual(len(self.b.mcu.resets), before + 1)
        self.k.off = {"LINUX_COMPUTER"}                    # and it can still be switched off
        self.assertLess(self.run_for(40, lambda: self.linux not in self.b.powered), 33)

    def test_voltage_follows_the_contract(self):
        self.assertEqual(self.b.pd["MCC"].pdo[0], 28)
        self.assertAlmostEqual(self.b.v["VMACC"], 28, delta=.6)
        self.assertLess(max(self.b.mac_max.values()), 1.05)
        for watts in (65, 100):                             # the circuit's limit must let the agreed voltage through, not only keep more out
            self.b.plug(0)
            self.run_for(2)
            self.b.plug(watts)
            self.run_for(6)
            volts = self.b.pd["MCC"].pdo[0]
            self.assertGreaterEqual(volts, 15)
            self.assertAlmostEqual(self.b.v["VMACC"], volts, delta=.6)

    def test_stuck_firmware_cannot_overvolt_the_mac(self):
        self.b.plug(0)
        self.run_for(3)
        self.b.mcu.pwm = lambda: .999                       # the converter gives its 28 V whatever the program wants
        contracts = set()
        for watts in (65, 100, 140, 240):
            self.b.plug(watts)
            self.run_for(6, lambda: contracts.add(self.b.pd["MCC"].pdo))
            contracts.add(self.b.pd["MCC"].pdo)
            self.b.plug(0)
            self.run_for(2)
        self.assertGreater(len({q[0] for q in contracts if q}), 1, "the test saw one voltage only")
        self.assertGreater(self.b.mac_max["VMACC"], 1.05, "the test did not reach the limit")
        self.assertLess(self.b.mac_max["VMACC"], 1.2)

    def test_one_broken_mosfet_of_each_gate(self):
        for tag in ("GB", "GD"):
            for k in "12":
                with self.subTest(broken=tag + k):
                    self.b.plug(0)
                    self.run_for(2)
                    self.b.broken = {tag + k}
                    self.b.mac_max = dict.fromkeys(self.b.mac_max, 0.0)
                    self.b.plug(240)
                    self.run_for(6)
                    self.assertLess(max(self.b.mac_max.values()), 1.2)
                    if k == "2":                            # the broken barrier is noticed, and the charger kept out until it is pulled
                        self.assertEqual(self.field("gate_fault"), 1)
                        self.assertLess(self.b.v["VSYS"], 6)
        self.b.broken = {"GB1", "GB2"}                      # both at once: the test itself must notice
        self.b.plug(0)
        self.run_for(1)
        self.b.plug(240)
        self.run_for(1)
        self.assertGreater(max(self.b.mac_max.values()), 3)

    def restart(self, broken=(), watts=0):
        """The sled starts from the Mac's ports with something burnt, runs a while, then gets a charger."""
        from .circuit import Board
        self.b = Board()
        self.k = Keeper(Wire(self.b))
        self.b.broken = set(broken)
        self.run_for(6)
        if watts:
            self.b.plug(watts)
            self.run_for(6)

    def test_finds_a_burnt_first_barrier_before_a_charger_comes(self):
        self.restart()
        self.assertEqual(self.field("gate_fault"), 0)
        self.assertGreater(len(self.b.powered), 5, "the first look keeps the boards waiting")
        for tag, code in (("GB", 2), ("GD", 4)):
            with self.subTest(broken=tag):
                self.restart({tag + "1"})
                self.assertEqual(self.field("gate_fault"), code)
                self.b.plug(240)
                self.run_for(6)
                self.assertLess(self.b.v["VSYS"], 6, "the charger was let in")
                self.assertGreater(len(self.b.powered), 5)

    def test_does_not_feed_the_mac_through_a_burnt_mosfet(self):
        self.restart({"GS1"}, 240)
        self.assertEqual(self.field("gate_fault"), 8)
        self.assertEqual(self.b.mac_w, 0)
        self.assertGreater(self.b.v["VSYS"], 40, "the boards still run from the charger")
        self.assertIn(self.kraken, self.b.powered)

    def test_wrong_step_of_the_pd_controller(self):
        self.b.plug(0)
        self.run_for(2)
        for step, code, watts in ((28, 16, 0), (5, 32, 15)):        # too high: nothing for the Mac. Too low: 5 V, which need no step
            with self.subTest(step=step):
                self.b.wrong_step = step
                self.b.plug(100)
                self.run_for(8)
                self.assertEqual(self.field("gate_fault") & 48, code)
                self.assertAlmostEqual(self.b.mac_w, watts, delta=1)
                self.assertIn(self.kraken, self.b.powered)
                self.b.wrong_step = None
                self.b.plug(0)
                self.run_for(2)
        self.b.plug(100)
        self.run_for(6)
        self.assertEqual(self.b.pd["MCC"].pdo[0], 20)
        self.assertEqual(self.field("gate_fault"), 0)

    def test_asks_until_the_mac_is_usb_host(self):
        self.assertFalse(self.b.pd["MCC"].host)             # the model says no twice, as Macs do (setUp ran for 8 s)
        self.assertEqual(self.field("hackrf_usb"), 1)
        self.b.refusals = 10**6
        self.b.plug(0)
        self.run_for(2)
        self.b.plug(240)
        self.run_for(12)
        self.assertTrue(self.b.pd["MCC"].host)
        self.assertEqual(self.field("hackrf_usb"), 2)
        self.assertEqual((self.b.usb_side(self.hackrf), self.b.usb_side(self.kraken)), ("mac", "linux"))

    def test_least_load_after_a_dip(self):
        both = {self.hackrf, self.kraken}
        self.assertLessEqual(both, self.b.powered)
        for wait in (10, 20):
            self.b.five_bad = True                          # far shorter than a tick of the firmware
            self.b.settle()
            self.b.five_bad = False
            self.b.settle()
            self.run_for(.1)
            self.assertFalse(both & self.b.powered)
            t = self.run_for(60, lambda: both <= self.b.powered)
            self.assertGreater(t, wait - .5)
            self.assertLess(t, wait + 8)
        self.assertEqual(self.field("trips"), 2)
        self.b.too_hot = True
        self.b.settle()
        self.run_for(1)
        self.assertFalse(both & self.b.powered)
        self.assertEqual(self.b.mac_w, 0)

    def test_frees_a_bus_whose_data_line_is_held_low(self):
        for bus in ("I2C1", "I2C2"):
            for clocks in (1, 9):
                self.b.mcu.i2c[bus].stuck = clocks         # in the middle of its work
                self.run_for(.1)
                self.assertEqual(self.b.mcu.i2c[bus].stuck, 0, f"{bus}: {clocks} clocks were missing and never came")
        self.b.mcu.i2c["I2C1"].stuck = 9                   # and when the watchdog restarts the chip in the middle of a byte
        self.b.mcu.hang = True
        self.run_for(1)
        self.assertEqual(self.b.mcu.i2c["I2C1"].stuck, 0)
        errors = self.field("i2c_errors")
        self.b.plug(0)
        self.run_for(2)
        self.b.plug(100)
        self.run_for(6)
        self.assertEqual(self.b.pd["MCC"].pdo[0], 20, "the dock does not talk to the PD controllers any more")
        self.assertEqual(self.field("i2c_errors"), errors, "transfers still fail")

    def test_pins_are_free_of_the_dead_battery_resistors(self):
        self.assertTrue(self.b.mcu._level("A", 8), "the PD controllers' interrupt line reads low although nobody pulls it")

    def test_settings_of_the_pd_controllers_stay_locked(self):
        self.assertIsNone(self.b.mcu.drive("A", 11))        # let go: the pull-up keeps the three memories write protected


if __name__ == "__main__":
    unittest.main()
