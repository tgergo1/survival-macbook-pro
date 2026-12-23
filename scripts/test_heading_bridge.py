"""Tests for heading_bridge.py:  python scripts/test_heading_bridge.py

The last test needs gpsd: receiver -> pseudo-terminal -> the program itself -> UDP -> gpsd -> krakensdr_doa's rule."""
import json
import os
import pty
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from heading_bridge import Bridge, HOLD, crc32, nmea, nmea_ok, run

GPSD = shutil.which("gpsd") or ("/usr/sbin/gpsd" if os.path.exists("/usr/sbin/gpsd") else None)


def heading(deg, pos="NARROW_INT", sigma=.2, sol="SOL_COMPUTED"):
    b = f"UNIHEADINGA,COM1,0,60.0,FINE,2300,0.000,0,0,18,0;{sol},{pos},1.0000,{deg:.4f},0.5000,0.0000,{sigma:.4f},0.3000,\"999\",30,28,28,20,3,01,3,f3"
    return f"#{b}*{crc32(b):08x}\r\n"


def rmc(t=None, kn="0.02", track="211.0"):
    t = t or datetime.now(timezone.utc)
    return nmea(f"GNRMC,{t:%H%M%S}.00,A,4730.0000,N,01902.0000,E,{kn},{track},{t:%d%m%y},,,A")


def gga(t=None):
    return nmea(f"GNGGA,{t or datetime.now(timezone.utc):%H%M%S}.00,4730.0000,N,01902.0000,E,4,20,0.6,120.0,M,40.0,M,,")


class Messages(unittest.TestCase):
    def track(self, b, now):
        s = b.feed(rmc(), now)
        self.assertTrue(nmea_ok(s.strip()))
        f = s.split(",")
        return float(f[8]) if f[2] == "A" else None

    def test_crc(self):                # against the bit-by-bit version from Unicore's and NovAtel's manuals
        def slow(data, c=0):
            for x in data:
                c ^= x
                for _ in range(8):
                    c = c >> 1 ^ (0xEDB88320 if c & 1 else 0)
            return c
        for s in ("123456789", "UNIHEADINGA,COM1"):
            self.assertEqual(crc32(s), slow(s.encode()))

    def test_heading_replaces_track(self):
        b = Bridge()
        b.feed(heading(123.44), 0)
        self.assertEqual(self.track(b, .5), 123.4)

    def test_offset_and_north(self):
        for deg, off, want in ((350, 20, 10), (10, -20, 350), (0, 0, .1), (359.97, 0, .1), (180, 180, .1)):
            b = Bridge(off)
            b.feed(heading(deg), 0)
            self.assertAlmostEqual(self.track(b, 0), want, msg=f"{deg} {off}")

    def test_no_heading_is_no_fix(self):
        b = Bridge()
        self.assertIsNone(self.track(b, 0))
        self.assertEqual(b.feed(gga(), 0).split(",")[6], "0")
        b.feed(heading(90), 0)
        self.assertEqual(self.track(b, HOLD), 90)
        self.assertIsNone(self.track(b, HOLD + .1))

    def test_bad_headings_ignored(self):
        broken = heading(90).replace("90.0000", "91.0000")
        for m in (broken, heading(90, pos="NARROW_FLOAT"), heading(90, sigma=5), heading(0, sol="INSUFFICIENT_OBS", pos="NONE", sigma=0),
                  "#UNIHEADINGA", "#UNIHEADINGA,;*", heading(90)[:60]):
            b = Bridge()
            b.feed(m, 0)
            self.assertIsNone(self.track(b, 0), m)

    def test_other_lines_dropped(self):
        b = Bridge()
        b.feed(heading(90), 0)
        for m in ("", "\x00\xff", "$GNRMC,1*00", nmea("GNVTG,211.0,T,,M,0.02,N,0.04,K,A")):
            self.assertIsNone(b.feed(m, 0))


@unittest.skipUnless(GPSD, "gpsd is not installed")
class WithGpsd(unittest.TestCase):
    def test_standing_array(self):
        self.scenario(lambda master: os.write(master, (gga() + rmc()).encode()))

    def test_receiver_falls_silent(self):
        self.scenario(lambda master: None)

    def scenario(self, after):
        """The array stands still and points to 77 degrees; then the heading is lost: after(master) is what the receiver still sends, once a second."""
        free = [socket.socket(socket.AF_INET, k) for k in (socket.SOCK_DGRAM, socket.SOCK_STREAM)]
        for s in free:
            s.bind(("127.0.0.1", 0))
        udp, tcp = (s.getsockname()[1] for s in free)
        for s in free:
            s.close()
        master, slave = pty.openpty()
        c = None
        procs = [subprocess.Popen([GPSD, "-N", "-n", "-S", str(tcp), f"udp://127.0.0.1:{udp}"], stderr=subprocess.DEVNULL)]
        try:
            time.sleep(1)
            procs.append(subprocess.Popen([sys.executable, str(Path(__file__).with_name("heading_bridge.py")), "--serial", os.ttyname(slave), "--to", f"127.0.0.1:{udp}"]))
            c = socket.create_connection(("127.0.0.1", tcp))
            c.settimeout(.2)
            c.sendall(b'?WATCH={"enable":true,"json":true};\n')
            time.sleep(.5)
            text, marks = b"", []
            for k in range(11):
                if k < 5:
                    os.write(master, (heading(77.0) + gga() + rmc()).encode())
                else:
                    after(master)
                end = time.time() + 1
                while time.time() < end:
                    try:
                        text += c.recv(65536)
                    except socket.timeout:
                        pass
                marks.append([json.loads(q) for q in text.split(b"\n")[:-1] if b'"TPV"' in q])
        finally:
            if c:
                c.close()
            for q in procs:
                q.terminate()
                q.wait()
            os.close(master), os.close(slave)
        fix = [t for t in marks[4] if t.get("mode") == 3 and "track" in t and "speed" in t]
        self.assertTrue(fix, "gpsd reported no 3D fix with a track")
        self.assertAlmostEqual(fix[-1]["track"], 77.0, places=1)
        self.assertGreaterEqual(fix[-1]["speed"], 2.0)              # krakensdr_doa's threshold
        self.assertLess(marks[-1][-1]["mode"], 2)                   # no fix: krakensdr_doa sets the heading to 0.0, "none"
        self.assertFalse([t for t in marks[-1] if t.get("mode", 0) >= 2 and "track" in t and abs(t["track"] - 77) > .1])


class Unplugged(unittest.TestCase):
    def test_comes_back(self):
        """The USB serial port disappears and comes back; in between there is no fix."""
        path = Path(tempfile.mkdtemp()) / "port"
        got, ends = [], []

        def plug():
            master, slave = pty.openpty()
            path.unlink(missing_ok=True)
            path.symlink_to(os.ttyname(slave))
            ends.append((master, slave))
        plug()
        threading.Thread(target=run, args=(str(path), got.append, Bridge()), daemon=True).start()

        def feed(seconds):
            got.clear()
            for _ in range(seconds):
                os.write(ends[-1][0], (heading(77.0) + rmc()).encode())
                time.sleep(1)
        feed(2)
        self.assertIn(",77.0,", got[-1])
        got.clear()
        path.unlink()
        for fd in ends[-1]:
            os.close(fd)
        time.sleep(HOLD + 2)
        self.assertTrue(got and all(",V," in m for m in got))
        plug()
        feed(3)
        self.assertIn(",77.0,", got[-1])


if __name__ == "__main__":
    unittest.main()
