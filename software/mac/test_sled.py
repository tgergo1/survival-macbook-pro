"""The sled command without a Mac: a made-up device list and the emulator's modem and dock behind it.      python -m unittest software.mac.test_sled      (40 s)"""
import json
import os
import plistlib
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
import tomllib
import unittest
import urllib.request
from pathlib import Path

from emulator.modules import Modem, SubGhz
from emulator.world import World
from radios.test_radios import Bench, until
from software.mac import sled


def device(where, vendor, product, port=None, serial="", name="", behind=()):
    d = dict(locationID=where, idVendor=vendor, idProduct=product, IORegistryEntryChildren=list(behind))
    d |= {"USB Serial Number": serial} if serial else {}
    d |= {"USB Product Name": name} if name else {}
    if port:                                    # as in ioreg: the port is some levels down, below the interface and the driver
        d["IORegistryEntryChildren"].append(dict(bInterfaceNumber=0, IORegistryEntryChildren=[dict(IOClass="IOSerialBSDClient", IOCalloutDevice=port)]))
    return d


class TestDevices(unittest.TestCase):
    def test_tree(self):
        inner = device(3, 0x1D50, 0x6089, serial="abc", name="HackRF Pro")
        tree = [device(1, 0x1A40, 0x0201, behind=[inner, device(4, 0x0483, 0x5740, "/dev/cu.usbmodemflip_X1", name="Flipper X"), device(5, 0x0483, 0x5740, "/dev/cu.other", name="STM32")]), inner]
        got = sled.usb_devices(tree)
        self.assertEqual(len(got), 4)                       # the HackRF is in the list twice and counted once
        self.assertEqual(next(d for d in got if "Flipper" in d["name"])["ports"], ["/dev/cu.usbmodemflip_X1"])
        with tempfile.NamedTemporaryFile() as f:
            f.write(plistlib.dumps(tree))
            f.flush()
            os.environ["SLED_IOREG"] = f.name
            self.addCleanup(os.environ.pop, "SLED_IOREG")
            self.assertEqual(sled.Finder()(), {"hackrf": True, "flipper": "/dev/cu.usbmodemflip_X1"})

    def test_settings_are_what_the_timeline_reads(self):
        from timeline.collect import load
        s = sled.settings() | {"off": []}
        dev = dict(dock="/d", modem="/m", hackrf=True, airspy=True, proxmark="/p", flipper="/f", mesh="/l", sniffer="/s")
        with tempfile.NamedTemporaryFile("w", suffix=".toml") as f:
            f.write(sled.toml(sled.timeline_settings(dev, s), 30))
            f.flush()
            self.assertEqual(set(load(f.name)["source"]), {"aircraft", "sensors", "aprs", "bearings", "wifi", "bluetooth", "mesh", "modem", "remotes", "tags"})
        self.assertIn("0", sled.timeline_settings(dev, s | {"off": ["sensors"]})["sensors"]["command"])        # the same program still has to serve the aircraft
        self.assertNotIn("aircraft", sled.timeline_settings(dev, s | {"off": ["aircraft"]}))
        self.assertNotIn("sensors", sled.timeline_settings(dev, s | {"off": ["aircraft", "sensors"]}))
        self.assertNotIn("tags", sled.timeline_settings(dev, sled.settings()))
        self.assertEqual(set(sled.programs({}, s | {"linux": ""})), {"app"})                    # it can show the log without any device

    def test_what_is_set_in_the_app(self):
        with tempfile.TemporaryDirectory() as t:
            home, sled.HOME = sled.HOME, Path(t)
            self.addCleanup(setattr, sled, "HOME", home)
            (sled.HOME / "sled.toml").write_text('aprs_mhz = 144.39\noff = ["tags"]\n')
            (sled.HOME / "app.json").write_text('{"off": ["wifi", "aircraft", "sensors"], "linux": "elsewhere"}')
            s = sled.settings()
            self.assertEqual((s["aprs_mhz"], s["off"], s["linux"]), (144.39, ["wifi", "aircraft", "sensors"], "sled-linux.local"))      # the address is not the app's to change
            dev = dict(hackrf=True)
            self.assertEqual(set(sled.timeline_settings(dev, s)), {"bearings"})
            self.assertIn("timeline", sled.programs(dev, s | {"linux": ""}))                      # everything is switched off, and can be switched on again
            (sled.HOME / "app.json").write_text("{")
            self.assertEqual(sled.settings()["off"], ["tags"])

    def test_the_example_settings(self):
        self.assertEqual(set(tomllib.loads((sled.REPO / "software/mac/sled.toml").read_text())), set(sled.settings()))


class TestRun(unittest.TestCase):
    def test_from_plugging_in_to_stopping(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        home = Path(t.name)
        b = Bench(t.name, run=False)
        self.addCleanup(b.end)
        sub = SubGhz(home / "flip", World(time.time()))
        sub.plug(True)
        tree = [device(1, 0x0403, 0x6015, f"{home}/modem", "D30A"), device(2, 0x0403, 0x6015, os.ttyname(b.slave), "D30B"), device(3, 0x0483, 0x5740, str(home / "flip"), name="Flipper X")]
        (home / "ioreg").write_bytes(plistlib.dumps(tree))
        (home / "sled.toml").write_text('linux = ""\nmodem_share = "3/6"\n')
        env = os.environ | {"SLED_HOME": str(home), "SLED_IOREG": str(home / "ioreg")}
        cmd = [sys.executable, str(sled.REPO / "software/mac/sled.py")]
        run = subprocess.Popen([*cmd, "run"], env=env, start_new_session=True)
        self.addCleanup(lambda: run.poll() is None and (run.terminate(), run.wait(20)))

        def fix():
            if not (home / "timeline.db").exists():
                return False
            db = sqlite3.connect(f"file:{home}/timeline.db?mode=ro", uri=True)
            try:
                return db.execute("select count(*) from fix").fetchone()[0] > 0        # one for as long as the sled stands still
            except sqlite3.OperationalError:
                return False
            finally:
                db.close()
        if not until(fix, 45):
            self.fail("no position in the log\n" + "".join(f"--- {q.name}\n{q.read_text()}" for q in [*home.glob("log/*"), *home.glob("run/*.*"), *home.glob("ports.json")]))
        self.assertEqual(json.loads((home / "ports.json").read_text()), {"D30A": "modem", "D30B": "dock"})
        s = subprocess.run([*cmd, "status"], env=env, capture_output=True, text=True).stdout
        for word in ("dock, ", "LTE and GNSS modem", "Flipper Zero", "Modem:", "°C"):
            self.assertIn(word, s)
        self.assertNotIn("does not run", s)
        with urllib.request.urlopen("http://127.0.0.1:8433/", timeout=3) as r:
            self.assertIn(b"<title>Sled</title>", r.read())

        # a radio is switched off in the app: the others go on as they were
        sources = lambda: json.loads((home / "run/sources.json").read_text())["sources"]
        self.assertTrue(until(lambda: set(sources()) == {"modem", "remotes"}, 8))
        began = sources()["modem"]["began"]
        q = urllib.request.Request("http://127.0.0.1:8433/api/do", json.dumps(dict(what="source", value=dict(name="remotes", on=False))).encode(), {"Content-Type": "application/json"})
        urllib.request.urlopen(q, timeout=3).close()
        self.assertTrue(until(lambda: set(sources()) == {"modem"}, 12))
        self.assertEqual(sources()["modem"]["began"], began)
        twice = subprocess.run([*cmd, "run"], env=env, capture_output=True, text=True)
        self.assertIn("running already", twice.stderr)

        # the modem is pulled: the others go on as they were
        starts = json.loads((home / "run/state.json").read_text())["programs"]
        (home / "ioreg").write_bytes(plistlib.dumps(tree[1:]))
        self.assertTrue(until(lambda: json.loads((home / "run/state.json").read_text())["missing"] == ["modem"], 8))
        self.assertEqual(json.loads((home / "run/state.json").read_text())["programs"], starts)

        # killed without a chance to clean up, and started again: the old programs must not stay beside the new ones
        run.kill()
        run.wait()
        old = {q["pid"] for q in json.loads((home / "run/state.json").read_text())["programs"].values()}
        (home / "ioreg").write_bytes(plistlib.dumps(tree))
        run = subprocess.Popen([*cmd, "run"], env=env, start_new_session=True)
        self.assertTrue(until(lambda: not any(sled.command_of(n) for n in old), 12), "programs of the killed run are still there")
        self.assertTrue(until(lambda: b.modem.radio, 12))
        run.send_signal(signal.SIGTERM)
        run.wait(20)
        self.assertFalse(b.modem.radio, "the modem still transmits after the stop")
        left = subprocess.run(["pgrep", "-af", str(home)], capture_output=True, text=True).stdout
        self.assertEqual(left, "")


if __name__ == "__main__":
    unittest.main()
