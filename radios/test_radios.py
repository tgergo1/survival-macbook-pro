"""The dock's program with one modem port for two users, against the emulator's modem.      python -m unittest radios.test_radios      (25 s)"""
import os
import pty
import queue
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
import tty
import unittest

from emulator.modules import Modem
from radios.dock import BOARDS, FIELDS, mask, seal
from timeline.collect import Source


class World:
    start = time.time()

    def sled(self, t):
        return 0.0, 0.0, 0.0, 0.0


class Bench:
    """A modem, a dock that always allows LTE, and radios/dock.py between them with windows of 3 s out of 6."""

    def __init__(self, tmp, run=True):
        self.modem, self.halt, self.dock_talks = Modem(f"{tmp}/modem", World()), False, True
        self.modem.plug(True)
        self.dock, self.slave = pty.openpty()
        tty.setraw(self.slave)
        self.guest = f"{tmp}/guest"
        threading.Thread(target=self.turn, daemon=True).start()
        self.run = run and subprocess.Popen([sys.executable, "-m", "radios.dock", os.ttyname(self.slave), "--modem", f"{tmp}/modem", "--modem-for", self.guest, "--share", "3/6", "--http", "18434"])
        while run and not os.path.exists(self.guest):
            time.sleep(.05)

    def turn(self):
        n = 0
        while not self.halt:
            self.modem.step(time.time() - World.start)
            if n % 10 == 0 and self.dock_talks:
                v = dict.fromkeys(FIELDS, 0) | {"tx_ok": mask(["LTE"]), "on": mask(BOARDS)}
                os.write(self.dock, seal("D," + ",".join(f"{v[f]:x}" if f == "tx_ok" else str(v[f]) for f in FIELDS)))
            n += 1
            time.sleep(.02)

    def end(self):
        self.halt = True
        if self.run:
            self.run.kill()
            self.run.wait()


def until(what, seconds):
    t = time.time()
    while time.time() - t < seconds:
        if what():
            return True
        time.sleep(.02)
    return False


class TestSharedModem(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.b = Bench(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(self.b.end)

    def test_both_get_their_answers(self):
        out, halt = queue.Queue(), threading.Event()
        s = Source("modem", {"format": "modem", "serial": self.b.guest, "start": ["ATE0", "AT+QGPS=1", "AT+CFUN=1", "ATD112;"],
                             "ask": {"AT+QGPSLOC=2": .11, 'AT+QENG="servingcell"': .23}}, out, halt)
        s.start()
        time.sleep(14)
        halt.set()
        s.join(2)
        got = [out.get()[2].decode() for _ in range(out.qsize())]
        whole = [q for q in got if re.fullmatch(r'OK|\+CME ERROR: 516|\+QENG: "servingcell",.*|\+QGPSLOC: [\d.,-]+', q)]
        self.assertEqual([q for q in got if q not in whole and q != "+CME ERROR: 504"], ["ERROR", "ERROR"])      # the two it may not send. 504: GNSS runs already
        self.assertGreater(len(whole), 100)
        self.assertEqual(sum(q == "AT+CFUN=1" for q in self.b.modem.sent), sum(on for _, on in self.b.modem.on_air) - 1)      # it starts with it on
        self.assertGreaterEqual(sum(on for _, on in self.b.modem.on_air), 2)                    # it did transmit in its windows
        self.assertNotIn("ATD112;", self.b.modem.sent)
        air = self.b.modem.on_air
        for (a, on), (z, _) in zip(air, air[1:]):
            if on:
                self.assertLess(z - a, 3.4)

    def test_silent_when_stopped_or_plugged_in_again(self):
        m = self.b.modem
        self.assertTrue(until(lambda: not m.radio, 3), "the modem starts with its transmitter on and has to be silenced")
        self.b.dock_talks = False                                                               # from here on nothing allows it to transmit
        time.sleep(4)
        m.plug(False)
        time.sleep(.5)
        m.plug(True)
        self.assertTrue(m.radio)
        self.assertTrue(until(lambda: not m.radio, 3), "after it came back")
        self.assertTrue(until(lambda: m.gps, 3), "GNSS has to run again without the timeline's help")
        self.b.dock_talks = True
        self.assertTrue(until(lambda: m.radio, 8), "allowed again")
        self.b.run.send_signal(signal.SIGTERM)
        self.assertTrue(until(lambda: not m.radio, 3), "after the program was stopped")

    def test_silent_when_stopped_during_a_slow_command(self):
        m, busy = self.b.modem, threading.Event()
        answer = m.answer

        def slow(c, t):
            a = answer(c, t)
            if c == "AT+CFUN=1":                                                                # it transmits already, and says OK later. The manual allows 15 s
                busy.set()
                time.sleep(5)
            return a
        m.answer = slow
        self.assertTrue(busy.wait(10))
        self.b.run.send_signal(signal.SIGTERM)
        self.b.run.wait(25)
        self.assertTrue(until(lambda: not m.radio, 1), "the last AT+CFUN=4 was never sent")


if __name__ == "__main__":
    unittest.main()
