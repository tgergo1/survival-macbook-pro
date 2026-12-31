"""python -m unittest timeline.test_timeline      (about 15 s; the simulated week is sim/s10_timeline.py)"""
import json
import os
import pty
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
import warnings
from pathlib import Path

from . import adapters as A
from . import collect, view
from .__main__ import main
from .clock import Offsets, Utc
from .store import Store, followers, metres, repeats, visits


class Parsers(unittest.TestCase):
    def test_modem(self):
        fix, = A.modem("+QGPSLOC: 061951.50,31.84537,117.19882,0.7,62.2,3,0.0,0.0,0.0,110513,09\r")
        self.assertEqual((fix.stamp, fix.lat, fix.lon), (1368253191.5, 31.84537, 117.19882))
        c, = A.modem('+QENG: "servingcell","NOCONN","LTE","FDD",460,00,81EF7D0,78,1300,3,5,5,1806,-68,-8,-38,15,30')
        self.assertEqual((c.key, c.rssi, c.info["tac"]), ("460-00-136247248", -68, 0x1806))
        c, = A.modem('+QENG: "neighbourcell intra","LTE",38950,276,-3,-88,-65,0,37,7,16,6,44')
        self.assertEqual((c.stable, c.rssi, c.info["pci"]), (False, -88, 276))
        self.assertEqual(A.modem('+QENG: "neighbourcell inter","LTE",39148,-,-,-,-,-,37,0,30,7,-,-,-,-'), [])
        self.assertEqual(A.modem("+CME ERROR: 516"), [])           # no fix yet
        for bad in ("+QGPSLOC: 061951.50,31.8", "+QGPSLOC: 061951.50,91.8,117.1,0.7,62.2,3,0.0,0.0,0.0,110513,09"):
            self.assertRaises(ValueError, A.modem, bad)

    def test_dump1090(self):
        o, = A.dump1090("MSG,3,1,1,4B1234,1,2026/12/22,10:00:00.000,2026/12/22,10:00:00.000,,38000,,,47.61000,-19.22000,,,0,0,0,0\r\n")
        self.assertEqual((o.key, o.lat, o.lon, o.stamp, o.info["altitude_ft"]), ("4B1234", 47.61, -19.22, None, 38000))
        self.assertEqual(A.dump1090(""), [])
        self.assertRaises(ValueError, A.dump1090, "MSG,3,1,1,4B12")

    def test_rtl_433_local_time_is_not_trusted(self):
        o, = A.rtl_433('{"time":"2026-12-22 10:00:00","model":"X","id":5}')
        self.assertIsNone(o.stamp)
        o, = A.rtl_433('{"time":"1700000000.250000","model":"X","id":5,"code":"abc","button":3}')
        self.assertEqual((o.stamp, o.key, o.info), (1700000000.25, "X/5", {}))

    def test_kraken_heading(self):
        line = "1700000000000, 350, 5.0, -50.0, 446000000, UCA, 400, s, 47.5, 19.0, {0}, {0}, GPS, R, R, R, R, 0.1"
        o, = A.kraken(line.format("30.0"))
        self.assertEqual((o.bearing, o.stamp), (20.0, 1699999999.8))
        o, = A.kraken(line.format("0.0"))                          # it writes 0.0 when it has no heading
        self.assertIsNone(o.bearing)
        self.assertEqual(o.info["array_angle"], 350)

    def test_aprs(self):
        o, = A.aprs("APRS: SLED-1>APRS:!4730.00N/01903.00W>sled test")
        self.assertEqual((o.key, o.lat, round(o.lon, 4)), ("SLED-1", 47.5, -19.05))
        o, = A.aprs("N0CALL>APRS::OTHER    :a private word{1")
        self.assertNotIn("private", json.dumps(o.info))

    def test_codes_and_texts_are_not_kept(self):
        got = [r for ln in ("Princeton 24bit", "Key:0x00A1B2C3", "Yek:0x00C3D485", "Sn:0x0A1B2 Btn:3", "Te:400us  GT:Te*30") for r in A.flipper(ln)]
        self.assertEqual([g.key for g in got], ["Princeton 24 bit"])
        self.assertNotIn("A1B2", repr(got))
        o, = A.meshtastic('{"from":2712847316,"decoded":{"portnum":"TEXT_MESSAGE_APP","text":"secret"}}')
        self.assertEqual(o.key, "!a1b2c3d4")
        self.assertNotIn("secret", repr(o))

    def test_proxmark(self):
        o, = A.proxmark("[\x1b[32m+\x1b[0m]  UID: \x1b[32m04 A1 B2 C3 D4 E5 F6 \x1b[0m ( double )")
        self.assertEqual((o.key, o.stable), ("04A1B2C3D4E5F6", True))
        self.assertFalse(A.proxmark(" UID: 08 11 22 33 ")[0].stable)

    def test_garbage_never_escapes(self):
        import random
        r = random.Random(1)
        good = ['{"model":"X"}', "MSG,3,1,1,4B1234,1,,,,,,1,,,2,3,,,0,0,0,0", "[1,2]", "null", '{"decoded":3}', "+QENG: ", '+QENG: "LTE"', "+QGPSLOC: ,,,,,,,,,,", "A>B:!9999.99N/99999.99E>"]
        for i in range(4000):
            s = r.choice(good)
            s = s[:r.randrange(len(s) + 1)] + "".join(chr(r.randrange(1, 300)) for _ in range(r.randrange(4))) + s[r.randrange(len(s) + 1):]
            for f in A.LINES.values():
                try:
                    f(s)
                except A.BAD:
                    pass
            for f in A.FRAMES.values():
                try:
                    f(r.randbytes(r.randrange(60)), 0.0)
                except A.BAD:
                    pass


class Clock(unittest.TestCase):
    def ticks(self, shift, n=200, every=10):
        return [(i * every + .1 + (i * 7 % 10) / 10, i * every - shift(i * every)) for i in range(n)]

    def test_clock_set_forward_and_back(self):
        for a, b in ((0, 90), (90, 0), (0, -3600)):
            o = Offsets(self.ticks(lambda t: a if t < 1000 else b))
            for t in range(0, 1990, 5):
                stamp = t - (a if t < 1000 else b)
                self.assertAlmostEqual(o.offset(t + .4, stamp)[0], t - stamp + .1, delta=.35, msg=(a, b, t))

    def test_stall_is_not_a_clock_change(self):
        k = [(max(m, 540 + i * .001) if 500 < m < 540 else m, s) for i, (m, s) in enumerate(self.ticks(lambda t: 5))]
        self.assertEqual(Offsets(k).cuts, [0])

    def test_wrong_computer_clock(self):
        m = [i * 10. for i in range(100)]
        gnss = [(q + .1 + i % 9 / 10, 1e9 + q) for i, q in enumerate(m)]
        u, err = Utc(gnss, [(q, 1e9 + q - 5000) for q in m])(505)
        self.assertLess(abs(u - 1e9 - 505), .2)
        self.assertLess(err, .3)
        self.assertEqual(Utc([], [(0, 1e9), (900, 1e9 + 960)])(0), (1e9 + 60, 2 + 900 * 50e-6))      # set meanwhile: the later value counts


class Log(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.db = Path(self.dir.name) / "t.db"
        self.s = Store(self.db)
        self.addCleanup(lambda: self.s.db.close())

    def ble(self, key, t, m=None, **k):
        self.s.add("b", "ble", A.Obs("ble", key, stamp=t, **k), "x", m)

    def test_reports_before_the_first_fix_are_corrected(self):
        ses = collect.Session(self.s, "x")
        wrong = 1000.0
        for m in range(0, 600, 5):
            ses.take("a", "dump1090", float(m), b"MSG,1,1,1,4B1234,1,,,,,TEST,,,,,,,,,,,", 1e9 + m - wrong)
            if m > 300:
                g = time.gmtime(1e9 + m)
                ses.take("g", "modem", m + .1, time.strftime("+QGPSLOC: %H%M%S.00,47.5,19.05,1.0,1,3,0,0,0,%d%m%y,09", g).encode(), 1e9 + m - wrong)
            ses.beat(float(m), 1e9 + m - wrong)
        ses.beat(600., 1e9 + 600 - wrong, last=True)
        for q in self.s.db.execute("select m0,t0,t_err from obs"):
            self.assertLess(abs(q["t0"] - 1e9 - q["m0"]), .5)

    def gps(self, ses, m, wrong):
        ses.take("g", "modem", m + .1, time.strftime("+QGPSLOC: %H%M%S.00,47.5,19.05,1.0,1,3,0,0,0,%d%m%y,09", time.gmtime(1.7e9 + m)).encode(), 1.7e9 + m + wrong)

    def test_a_bearing_without_north_stays_unknown(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = Store(Path(tmp) / "l.db")
            for i, true in enumerate([None, None, 39.0, 40.0, None]):         # one second apart, so within one row's time
                s.add("k", "kraken", A.Obs("bearing", "446.006 MHz", "x", False, mhz=446.006, bearing=true, info=dict(confidence=300 - i)), "b", 100.0 + i, 1.7e9 + i)
            s.flush()
            self.assertEqual([tuple(q) for q in s.db.execute("select bearing, n from obs order by id")], [(None, 2), (39.0, 2), (None, 1)])
            s.close()

    def test_retention_does_not_trust_a_wrong_clock(self):
        ahead = 90 * 86400.
        self.ble("old", 1.7e9 - 10 * 86400)
        self.ble("older", 1.7e9 - 40 * 86400)
        self.s.flush("x")
        ses = collect.Session(self.s, "y", keep_days=30)
        for m in range(0, 7300, 20):
            self.gps(ses, float(m), ahead)
            ses.take("a", "dump1090", float(m), b"MSG,1,1,1,4B1234,1,,,,,TEST,,,,,,,,,,,", 1.7e9 + m + ahead)
            ses.beat(float(m), 1.7e9 + m + ahead)
            if m == 0:
                self.assertEqual(len(self.s.find("old")), 2)       # nothing is deleted before the clock could be checked
        self.assertEqual({q["key"] for q in self.s.db.execute("select key from entity")}, {"old", "4B1234"})
        self.assertGreater(self.s.db.execute("select count(*) from fix").fetchone()[0], 180)      # one in 40 s is kept

    def test_long_gps_outage_keeps_the_gps_time(self):
        ses = collect.Session(self.s, "x")
        for m in range(0, 3000, 10):
            if m < 600:
                self.gps(ses, float(m), -1000.)
            ses.take("a", "dump1090", float(m), b"MSG,1,1,1,4B1234,1,,,,,TEST,,,,,,,,,,,", 1.7e9 + m - 1000)
            ses.beat(float(m), 1.7e9 + m - 1000)
        self.s.flush()
        for q in self.s.db.execute("select m0,t0,t_err from obs"):
            self.assertLess(abs(q["t0"] - 1.7e9 - q["m0"]), 1, q["m0"])

    def test_deleted_identity_is_not_reused(self):
        self.ble("old", 1e9)
        self.s.flush("x")
        o = Store(self.db)
        o.forget(entity=o.find("old")[0]["id"])
        o.close()
        self.ble("new", 1e9 + 5)
        self.ble("old", 1e9 + 10)
        self.s.flush("x")
        got = {q["key"]: q["s0"] for q in self.s.db.execute("select key,s0 from obs join entity e on e.id=entity")}
        self.assertEqual(got, dict(new=1e9 + 5, old=1e9 + 10))

    def test_place_follows_doubt(self):
        for t, la in ((0, 47.5), (31, 47.5), (3630, 47.5), (7230, 47.6)):
            self.s.add("g", "modem", A.Fix(1e9 + t, la, 19.05, 5), "x")
        for t in (15, 1800, 3640, 5400):
            self.ble(f"k{t}", 1e9 + t)
        self.s.flush("x")
        e = [q["pos_err"] for q in self.s.db.execute("select pos_err from obs order by t0")]
        self.assertLess(e[0], 20)
        self.assertLess(e[1], 100)             # parked: both ends agree
        self.assertLess(e[2], 500)
        self.assertIsNone(e[3])                # drove 11 km without reception

    def test_forget(self):
        self.ble("a", 1e9)
        self.ble("b", 2e9, name="B")
        self.s.flush("x")
        self.assertEqual(self.s.forget(before=1.5e9), 1)
        self.assertEqual([q["key"] for q in self.s.db.execute("select key from entity")], ["b"])
        # another program deletes something while this one collects
        o = Store(self.db)
        o.forget(entity=o.find("B")[0]["id"])
        o.close()
        self.ble("b", 2e9 + 5)
        self.s.flush("x")
        self.ble("b", 2e9 + 10)
        self.s.flush("x")
        self.assertEqual(self.s.db.execute("select count(*) from obs join entity e on e.id=entity").fetchone()[0], self.s.db.execute("select count(*) from obs").fetchone()[0])
        self.assertEqual(self.s.db.execute("select count(*) from obs").fetchone()[0], 1)

    def test_questions_leave_out_mine_and_rotating(self):
        for d in range(4):
            t = 1e9 + d * 86400
            self.s.add("g", "modem", A.Fix(t, 47.5 + d * .02, 19.05, 5), "x")
            for k, st in (("mine", True), ("tag", True), ("phone", False)):
                self.ble(k, t + 1, stable=st)
        self.s.flush("x")
        main(["--db", str(self.db), "mine", "ble:mine", "--label", "my watch"])
        self.assertEqual([q["key"] for q in followers(self.s, 0, 2e9)], ["tag"])
        self.assertEqual([q["key"] for q in repeats(self.s, 0, 2e9, 47.5, 19.05, 1e5)], ["tag"])

    def test_lone_visitor_is_not_a_neighbour(self):
        for h in range(40):                                        # 40 hours in a quiet place: one neighbour, one visitor, nothing else
            t = 1e9 + h * 3600
            self.s.add("g", "modem", A.Fix(t, 47.5, 19.05, 5), "x")
            self.ble("neighbour", t + 1)
            if h in (3, 20):
                self.s.add("w", "wifi", A.Obs("wifi", "visitor", stamp=t + 2), "x")
        self.s.flush("x")
        self.assertEqual({q["key"]: q["resident"] for q in repeats(self.s, 0, 2e9, 47.5, 19.05)}, dict(neighbour=True, visitor=False))
        self.assertEqual({q["key"]: q["resident"] for q in repeats(self.s, 0, 1e9 + 4 * 3600, 47.5, 19.05)}, dict(neighbour=False))      # too early to tell

    def test_import_twice(self):
        f = Path(self.dir.name) / "r.json"
        f.write_text('{"time":"1700000000.5","model":"X","id":5}\nbroken\n')
        self.assertEqual(collect.import_file(self.s, f, "rtl_433"), (1, 1))
        self.assertIsNone(collect.import_file(self.s, f, "rtl_433"))
        self.assertEqual(self.s.db.execute("select count(*), min(t0) from obs").fetchone()[:], (1, 1700000000.5))

    def test_page_and_server(self):
        self.ble("aa", time.time(), name="</script><script>alert(1)</script>")
        self.s.flush("x")
        self.assertNotIn("</script><script>alert", view.page(self.s, 0, 9e9))
        self.assertEqual(os.stat(self.db).st_mode & 0o77, 0)
        with socket.socket() as q:
            q.bind(("127.0.0.1", 0))
            port = q.getsockname()[1]
        threading.Thread(target=view.serve, args=(self.db, 7, port), daemon=True).start()
        time.sleep(.3)
        self.assertIn(b"Radio timeline", urllib.request.urlopen(f"http://127.0.0.1:{port}/").read())
        with self.assertRaises(urllib.error.HTTPError):
            urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}/", headers={"Host": "evil.example"}))


class Live(unittest.TestCase):
    def test_starts_with_everything_switched_off(self):
        with tempfile.TemporaryDirectory() as tmp:
            db, conf, mark = Path(tmp) / "l.db", Path(tmp) / "t.toml", Path(tmp) / "mark"
            conf.write_text("keep_days = 30\n")
            p = subprocess.Popen([sys.executable, "-m", "timeline", "--db", str(db), "run", str(conf), "--state", str(mark)], stderr=subprocess.DEVNULL)
            try:
                time.sleep(2)
                self.assertIsNone(p.poll())
                conf.write_text('[source.a]\nformat = "rtl_433"\ncommand = ["sleep", "60"]\n')       # one is switched on again
                for _ in range(80):
                    if mark.exists() and "a" in json.loads(mark.read_text())["sources"]:
                        break
                    time.sleep(.1)
                self.assertIn("a", json.loads(mark.read_text())["sources"])
            finally:
                p.terminate()
                p.wait(10)

    def test_stopping_leaves_no_program_behind(self):
        for how in (signal.SIGINT, signal.SIGTERM):
            with self.subTest(how), tempfile.TemporaryDirectory() as tmp:
                pid, conf = Path(tmp) / "pid", Path(tmp) / "t.toml"
                conf.write_text(f'[source.a]\nformat = "rtl_433"\ncommand = ["sh", "-c", "echo $$ > {pid}; sleep 60 | cat"]\n')
                # as in the background, where SIGINT is ignored from the start
                p = subprocess.Popen([sys.executable, "-m", "timeline", "--db", str(Path(tmp) / "l.db"), "run", str(conf)], preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_IGN), stderr=subprocess.DEVNULL)
                try:
                    for _ in range(100):
                        if pid.exists() and pid.read_text().strip():
                            break
                        time.sleep(.1)
                    p.send_signal(how)
                    p.wait(10)
                finally:
                    p.kill()
                    p.wait()
                left = [q.split() for q in subprocess.run(["ps", "-A", "-o", "pgid=,stat="], capture_output=True, text=True).stdout.splitlines()]
                self.assertEqual([st for g, st in left if g == pid.read_text().strip() and st[0] != "Z"], [])       # the whole group has ended
    """The collector with real processes, a TCP server, a web server and a serial port (pseudo-terminal)."""

    def test_all_ways(self):
        with tempfile.TemporaryDirectory() as tmp:
            say = "import time,sys\nfor i in range(3):\n print('{\"time\":\"%.6f\",\"model\":\"X\",\"id\":7}'%time.time());print('gar{bage');sys.stdout.flush();time.sleep(.1)"
            frames = struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 272)
            adv = b"\xd6\xbe\x89\x8e" + bytes([0x40, 6]) + bytes.fromhex("5544332211c0") + b"\0\0\0"
            fr = bytes([6]) + struct.pack("<HBHB", 10 + len(adv), 3, 1, 2) + bytes([10, 1, 37, 60]) + bytes(6) + adv
            frames += struct.pack("<IIII", int(time.time()), 0, len(fr), len(fr)) + fr
            (Path(tmp) / "b.pcap").write_bytes(frames)
            self.enterContext(warnings.catch_warnings())
            warnings.simplefilter("ignore", ResourceWarning)
            srv = socket.create_server(("127.0.0.1", 0))

            def planes():
                for _ in range(2):                                   # the link drops after the first aircraft
                    c, _ = srv.accept()
                    c.sendall(b"MSG,1,1,1,4B1230,1,,,,,ONE,,,,,,,,,,,\r\nMSG,1,1")
                    c.close()
            threading.Thread(target=planes, daemon=True).start()
            (Path(tmp) / "DOA_value.html").write_text(f"{time.time() * 1000:.0f}, 10, 5.0, -50, 446000000, UCA, 400, s, 0.0, 0.0, 20.0, 20.0, GPS, R, R, R, R, 0.1 \n")
            import functools
            import http.server
            quiet = type("Q", (http.server.SimpleHTTPRequestHandler,), dict(log_message=lambda *a: None))
            web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(quiet, directory=tmp))
            threading.Thread(target=web.serve_forever, daemon=True).start()
            master, slave = pty.openpty()

            def modem():
                buf = b""
                while True:
                    try:
                        buf += os.read(master, 100)
                    except OSError:
                        return
                    while b"\r" in buf:
                        q, buf = buf.split(b"\r", 1)
                        if q == b"AT+QGPSLOC=2":
                            os.write(master, time.strftime("\r\n+QGPSLOC: %H%M%S.00,47.5,19.05,1.0,120,3,0.0,0.0,0.0,%d%m%y,09\r\n\r\nOK\r\n", time.gmtime()).encode())
            threading.Thread(target=modem, daemon=True).start()
            conf = dict(source=dict(
                sensors=dict(format="rtl_433", command=[sys.executable, "-c", say]),
                bt=dict(format="pcap", command=["cat", str(Path(tmp) / "b.pcap")]),
                missing=dict(format="aprs", command=["/no/such/program"]),
                planes=dict(format="dump1090", tcp=f"127.0.0.1:{srv.getsockname()[1]}"),
                kraken=dict(format="kraken", url=f"http://127.0.0.1:{web.server_address[1]}/DOA_value.html"),
                modem=dict(format="modem", serial=os.ttyname(slave), ask={"AT+QGPSLOC=2": .5})))
            s, stop = Store(Path(tmp) / "l.db"), threading.Event()
            threading.Timer(6.5, stop.set).start()
            srcs = {q.name: q for q in collect.run(s, conf, stop)}
            got = {(q["kind"], q["key"]) for q in s.db.execute("select kind,key from entity")}
            self.assertEqual(got, {("sensor", "X/7"), ("ble", "c0:11:22:33:44:55"), ("aircraft", "4B1230"), ("bearing", "446.000 MHz")})
            self.assertGreaterEqual(srcs["planes"].starts, 2)
            self.assertGreaterEqual(srcs["sensors"].bad, 3)
            self.assertIn("FileNotFoundError", srcs["missing"].state)
            self.assertEqual(srcs["kraken"].good, 1)                  # the same measurement read many times counts once
            q = s.db.execute("select o.lat, o.bearing from obs o join entity e on e.id=entity where kind='bearing'").fetchone()
            self.assertEqual((q["lat"], q["bearing"]), (47.5, 30.0))
            for q in s.db.execute("select t0 from obs where source like 'rtl%'"):
                self.assertLess(abs(q["t0"] - time.time()), 12)
            s.close()
            web.shutdown()
            os.close(slave)
            os.close(master)


if __name__ == "__main__":
    unittest.main()
