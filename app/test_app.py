"""The app without a browser: alerts, record, what it reads from the log, the controls, and who may talk to it.      python -m unittest app.test_app      (20 s)"""
import base64
import http.client
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

import numpy as np

from radios import spectrum
from radios.dock import BOARDS
from timeline import collect
from timeline.adapters import Fix, Obs
from timeline.store import Store

from . import alerts
from .__main__ import server
from .alerts import Alarm, look
from .live import Hub
from .replay import Replay, beside, forget
from .scene import overview, scene, sessions

DOCK = dict(answers=True, charger_w=240, on=list(BOARDS), want=list(BOARDS), hot=[], off=[], trim=0, plate_c100=2800, silent=0, gate_fault=0, trips=0)
RUNS = dict(state="running", good=9, bad=0, heard=1.0, starts=1, began=0.0)


def titles(**k):
    return {a["key"]: a["title"] for a in look(dict(dock=DOCK, fix=1.0) | k)}


class TestAlerts(unittest.TestCase):
    def test_all_well_says_nothing(self):
        src = {n: RUNS for n in alerts.BOARD}
        self.assertEqual(titles(sources=src, kraken=dict(problem=None), kraken_expected=True, plan=dict(devices=dict(dock=1, hackrf=1), missing=[], programs={}), north=True), {})
        self.assertEqual(look({}), [])

    def test_each_cause(self):
        ended = RUNS | dict(state="ended, waiting to start it again")
        for key, k in {
            "gate": dict(dock=DOCK | dict(gate_fault=1)), "trips": dict(trips=2), "hot": dict(dock=DOCK | dict(hot=["KRAKENSDR"])), "trim": dict(dock=DOCK | dict(trim=2)), "silence": dict(dock=DOCK | dict(silent=1)),
            "power": dict(dock=DOCK | dict(charger_w=0, on=["DOCK_BOARD"])), "dock": dict(dock=dict(answers=False), plan=dict(devices=dict(dock=1))), "gone:hackrf": dict(plan=dict(devices=dict(dock=1), missing=["hackrf"])),
            "alone": dict(plan=dict(devices={}, missing=[])), "program:lid": dict(plan=dict(devices=dict(dock=1), programs=dict(lid=dict(runs=False, starts=5)))), "stale": dict(stale=True),
            "linux": dict(kraken_expected=True, kraken=None, linux_s=500), "bearings": dict(kraken=dict(problem="the Mac does not send its lid angle"), sources=dict(bearings=RUNS)), "north": dict(north=False),
            "source:aprs": dict(sources=dict(aprs=ended)), "source:wifi": dict(sources=dict(wifi=RUNS | dict(bad=90)), kraken={}), "fix": dict(sources=dict(modem=RUNS), fix=None),
            "follow:7": dict(follow=[dict(entity=7, key="aa", name="", spots=[(0, 0, 0)] * 3)]), "back": dict(back=[dict(key="aa", name="Van")]),
        }.items():
            with self.subTest(key):
                self.assertEqual(list(titles(**k)), [key])

    def test_one_cause_is_told_once(self):
        ended = RUNS | dict(state="ended")
        off = DOCK | dict(on=[b for b in BOARDS if b != "HACKRF"], want=[b for b in BOARDS if b != "HACKRF"], off=["HACKRF"])
        self.assertEqual(titles(dock=off, sources=dict(aircraft=ended, sensors=ended), plan=dict(devices=dict(dock=1), missing=["hackrf"])), {}, "switched off on purpose")
        self.assertEqual(list(titles(sources=dict(aircraft=ended, sensors=ended))), ["source:sensors"], "both come from one program")
        self.assertEqual(list(titles(kraken_expected=True, kraken=None, linux_s=500, sources=dict(wifi=ended, bearings=ended))), ["linux"])
        self.assertEqual(titles(kraken_expected=True, kraken=None, linux_s=30, sources=dict(wifi=ended, bearings=ended)), {}, "it is still starting")

    def test_over_time(self):
        with tempfile.TemporaryDirectory() as t:
            r = Replay(Path(t) / "replay.db")
            a, x = Alarm(r), [dict(key="x", level="warning", title="X", detail="1", hold=5.0, entity=None)]
            self.assertEqual(a.step(x, 100), [])
            self.assertEqual(a.step([], 102), [], "shorter than hold")
            a.step(x, 110)
            self.assertEqual(a.step(x, 116)[0]["t0"], 110)
            a.seen("x")
            self.assertTrue(a.step([], 118)[0]["seen"], "does not flicker")
            self.assertEqual(a.step([], 130), [])
            a.step(x, 140)
            self.assertFalse(a.step(x, 146)[0]["seen"], "a new occasion")
            self.assertEqual([(q["t0"], q["t1"]) for q in r.alerts(0, 1000)], [(110, 130), (140, None)])
            Alarm(r)
            self.assertEqual(r.alerts(0, 1000)[1]["t1"], 140, "left open by a killed run")
            r.close()


class TestRecord(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.db = Path(self.t.name) / "timeline.db"

    def test_kept_moved_and_deleted(self):
        r = Replay(beside(self.db))
        self.addCleanup(r.close)
        for t in range(0, 100, 5):
            r.line(t, "aprs", 144.8, 192000, b"a" * 512, b"b" * 512)
            r.state(t, dict(n=t))
        r.db.execute("insert into alert(key,level,title,detail,entity,t0,t1) values('follow:3','warning','Van','',3,10,20),('back','info','1 thing','Van',null,50,null)")
        self.assertEqual([q[0] for q in r.lines(50, 70)["aprs"]], [50, 55, 60, 65])
        r.shift(50, 1000)
        self.assertEqual(([q[0] for q in r.states(1000, 1070)], len(r.lines(0, 100)["aprs"])), ([1050, 1055, 1060, 1065], 10))
        r.forget(before=40)
        self.assertEqual(min(q[0] for q in r.lines(0, 100)["aprs"]), 40)
        r.forget(entities={3})
        self.assertEqual(len(r.alerts(0, 2000)), 1, "the one from 10 to 20 is older than 40")
        for i in range(12000):
            r.line(5000 + i, "aprs", 144.8, 192000, b"a" * 512, b"b" * 512)
        r.forget(most=4 << 20)
        left = r.lines(5000, 20000)["aprs"]
        self.assertTrue(left and left[-1][0] == 16999 and left[0][0] > 5000, "the oldest go first")
        self.assertLess(os.path.getsize(beside(self.db)), 6 << 20)

    def test_names_go_with_the_thing(self):
        r = Replay(beside(self.db))
        r.db.execute("insert into alert(key,level,title,detail,entity,t0,t1) values('follow:3','warning','Van','',3,10,20),('back','info','1 thing','Van',null,50,60),('hot','warning','Hot','',null,50,60)")
        r.close()
        forget(self.db, entity=3)
        r = Replay(beside(self.db))
        self.assertEqual([a["key"] for a in r.alerts(0, 100)], ["hot"])
        r.close()

    def test_replay_does_not_know_what_came_later(self):
        s, now = Store(self.db), 1.7e9
        s.system_clock("b", 1000.0, now)
        for at, ft in ((0, 1000), (100, 1000), (200, 30000)):
            s.add("aircraft", "dump1090", Obs("aircraft", "ABC", "SIM1", mhz=1090.0, info=dict(altitude_ft=ft)), "b", 1000.0 + at, now + at)
        s.flush("b")
        e, = scene(s, now - 10, now + 300)["things"]
        self.assertEqual([e["v"][o[9]] for o in e["o"]], [[1090.0, dict(altitude_ft=q)] for q in (1000, 1000, 30000)])
        self.assertEqual(len(e["v"]), 2, "what stays the same is said once")
        s.db.close()

    def test_scene(self):
        s, m0, now = Store(self.db), 1000.0, 1.7e9
        s.system_clock("b", m0, now)
        s.add("modem", "modem", Fix(now, 47.5, 19.0, 5.0), "b", m0)
        s.add("modem", "modem", Fix(now + 580, 47.5, 19.0, 5.0), "b", m0 + 580)
        for i in range(0, 600, 20):                                             # one beacon the whole time: a single row that began long ago
            s.add("wifi", "wifi", Obs("wifi", "aa", "Net", mhz=2412.0, rssi=-50.0 - i / 100), "b", m0 + i, now + i)
        s.add("aircraft", "dump1090", Obs("aircraft", "ABC", "SIM1", lat=47.6, lon=19.1), "b", m0 + 590, now + 590)
        s.system_clock("b", m0 + 600, now + 600)
        s.flush("b")
        q = scene(s, now + 500, now + 700)
        self.assertEqual({e["n"] for e in q["things"]}, {"Net", "SIM1"}, "what began before the window counts too")
        plane = next(e for e in q["things"] if e["k"] == "aircraft")
        self.assertEqual((plane["o"][0][3:5], plane["o"][0][7:9]), ([47.5, 19.0], [47.6, 19.1]))
        self.assertEqual(q["sled"][0][1:], [47.5, 19.0], "where it stood before the window")
        self.assertEqual(scene(s, now - 900, now - 500)["things"], [])
        o = overview(s, now, now + 600, 10)
        self.assertEqual((o["lanes"]["wifi"][1:9], sum(o["lanes"]["aircraft"])), ([1] * 8, 1))
        for t in (2000, 2010, 9000, 9100):
            s.system_clock("b", m0 + t, now + t)
        self.assertEqual([[round(x - now) for x in q] for q in sessions(s)], [[0, 0], [600, 600], [2000, 2010], [9000, 9100]])
        s.close()


class TestSpectrum(unittest.TestCase):
    def test_levels(self):
        s, n = spectrum.Sum(), np.arange(51200)
        s.add((.5 * np.exp(2j * np.pi * 100 / 512 * n)).astype(np.complex64)[:777])
        s.add((.5 * np.exp(2j * np.pi * 100 / 512 * n)).astype(np.complex64)[777:])
        a, h = s.take()
        self.assertEqual((int(np.argmax(np.frombuffer(a, np.uint8))), max(a)), (256 + 100, 255 - 12))                       # half of full scale: -6 dB
        self.assertIsNone(s.take())
        q = np.zeros(1024 * 40, np.complex64)
        q[2000:2060] = 1                                                        # short: only the highest level shows it
        s.add(q)
        a, h = s.take()
        self.assertGreater(max(h) - max(a), 30)

    def test_nobody_listens(self):
        os.environ["SLED_SPECTRUM"] = "/nowhere/spectrum"
        self.addCleanup(os.environ.pop, "SLED_SPECTRUM")
        t = spectrum.Tap("aprs", 144.8, 192000)
        t.at = 0
        t(np.zeros(1024, np.complex64))


class TestApp(unittest.TestCase):
    """The program itself, with a dock that is made up."""

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir, self.posted = Path(t.name), []
        s = Store(self.dir / "timeline.db")
        s.add("ble", "ble", Obs("ble", "c0:11", "Tag", rssi=-60.0), "b", 5.0, time.time())
        s.close()
        test = self

        class Dock(__import__("http.server").server.BaseHTTPRequestHandler):
            def do_GET(self):
                b = json.dumps(DOCK | dict(off=["LTE"])).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def do_POST(self):
                test.posted.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                self.send_response(200)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *a):
                pass
        dock = __import__("http.server").server.ThreadingHTTPServer(("127.0.0.1", 0), Dock)
        threading.Thread(target=dock.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (dock.shutdown(), dock.server_close()))
        (self.dir / "state.json").write_text(json.dumps(dict(time=time.time() + 1e6, devices=dict(dock=1), missing=[], names={}, programs={}, possible=[], settings=dict(off=["tags"], aprs_mhz=144.8, aircraft_seconds=40, sensors_seconds=20))))
        self.hub = Hub(self.dir / "timeline.db", self.dir, self.dir / "app.json", f"http://127.0.0.1:{dock.server_port}", None, [sys.executable, "-c", "import sys; print('no way', file=sys.stderr); sys.exit(1)"])
        self.web = server(self.hub, 0)
        threading.Thread(target=self.web.serve_forever, args=(.05,), daemon=True).start()
        self.hub.start()
        self.addCleanup(lambda: (self.hub.close(), self.web.shutdown(), self.web.server_close()))

    def ask(self, method, path, body=None, **head):
        c = http.client.HTTPConnection("127.0.0.1", self.web.server_port, timeout=5)
        c.putrequest(method, path, skip_host=True)
        head = {"Host": f"127.0.0.1:{self.web.server_port}"} | {k.replace("_", "-"): v for k, v in head.items()}
        b = json.dumps(body).encode() if body is not None else b""
        if body is not None:
            head = {"Content-Type": "application/json", "Content-Length": str(len(b))} | head
        for k, v in head.items():
            c.putheader(k, v)
        c.endheaders(b)
        r = c.getresponse()
        out = r.status, r.read(), dict(r.getheaders())
        c.close()
        return out

    def do(self, what, value=None, **head):
        return self.ask("POST", "/api/do", dict(what=what, value=value), **head)[0]

    def wishes(self):
        return json.loads((self.dir / "app.json").read_text())

    def test_only_this_computer(self):
        for path in ("/", "/app.js", "/style.css", "/icon.svg", "/app.webmanifest"):
            code, _, head = self.ask("GET", path)
            self.assertEqual(code, 200)
            self.assertIn("default-src 'none'", head["Content-Security-Policy"])
        for path in ("/", "/api/events", "/api/scene?t0=1&t1=2"):
            self.assertEqual(self.ask("GET", path, Host="evil.example")[0], 403)
        self.assertEqual(self.do("modem_silent", True, Origin="http://evil.example"), 403)
        self.assertEqual(self.do("modem_silent", True, Host="evil.example"), 403)
        self.assertEqual(self.do("modem_silent", True, Content_Type="text/plain"), 415)
        self.assertEqual(self.posted, [])
        for path in ("/../README.md", "/live.py", "/api/scene", "/api/scene?t0=nan&t1=2", "/api/scene?t0=5&t1=4", "/api/scene?t0=0&t1=1e12"):
            self.assertIn(self.ask("GET", path)[0], (400, 404), path)

    def test_controls(self):
        self.assertEqual(self.do("board", dict(name="HACKRF", on=False)), 200)
        self.assertEqual(self.do("board", dict(name="LTE", on=True)), 200)
        self.assertEqual(self.do("modem_silent", True), 200)
        self.assertEqual(self.posted, [dict(off=["HACKRF", "LTE"]), dict(off=[]), dict(silent_modem=True)])
        for what, value in (("board", dict(name="FANS", on=False)), ("board", dict(name="X", on=False)), ("source", dict(name="x", on=True)), ("aprs_mhz", 45), ("aprs_mhz", "nan"), ("turns", dict(aircraft=0, sensors=9)), ("tune", 5), ("nothing", 1),
                            ("board", None), ("mine", dict(entity=99, on=True))):
            self.assertEqual(self.do(what, value), 400, (what, value))
        self.assertFalse((self.dir / "app.json").exists())
        self.do("source", dict(name="wifi", on=False))
        self.do("source", dict(name="tags", on=True))
        self.do("aprs_mhz", 144.39)
        self.do("turns", dict(aircraft=30, sensors=30))
        self.assertEqual(self.wishes(), dict(off=["wifi"], aprs_mhz=144.39, aircraft_seconds=30, sensors_seconds=30))
        self.do("defaults")
        self.assertFalse((self.dir / "app.json").exists())
        self.assertEqual(self.do("tune", 868), 200)
        for _ in range(50):
            if not self.hub.tuning["busy"]:
                break
            time.sleep(.05)
        self.assertEqual(self.hub.tuning, dict(mhz=868.0, busy=False, error="no way"))

    def test_mine(self):
        self.assertEqual(self.do("mine", dict(entity=1, on=True)), 200)
        now = time.time()
        q = json.loads(self.ask("GET", f"/api/scene?t0={now - 99}&t1={now + 9}")[1])
        self.assertEqual([(e["n"], e["m"]) for e in q["things"]], [("Tag", 1)])

    def test_spectrum_reaches_the_page_and_the_record(self):
        os.environ["SLED_SPECTRUM"] = str(self.dir / "spectrum")
        self.addCleanup(os.environ.pop, "SLED_SPECTRUM")
        page = self.hub.page()
        for _ in range(40):
            if (self.dir / "spectrum").exists():
                break
            time.sleep(.05)
        tap = spectrum.Tap("aprs", 144.8, 192000)
        got, t = [], time.time()
        while time.time() - t < 6.5:
            tap(np.full(4096, .5, np.complex64))
            time.sleep(.05)
            while not page.empty():
                kind, what = page.get()
                if kind == "line":
                    got.append(what)
        self.assertGreater(len(got), 15)
        self.assertEqual(base64.b64decode(got[-1]["highest"])[256], 243)
        a = json.loads(self.ask("GET", f"/api/replay?t0={t - 1}&t1={t + 20}")[1])
        self.assertEqual((len(a["lines"]["aprs"]), len(a["states"])), (1, 1))
        self.assertTrue(a["states"][0][1]["dock"]["answers"])


class TestReload(unittest.TestCase):
    def test_only_what_changed_starts_again(self):
        with tempfile.TemporaryDirectory() as t:
            say = lambda word: dict(format="aprs", command=[sys.executable, "-uc", f"import time\nwhile 1: print('{word}>APRS:>x'); time.sleep(.1)"])
            text = lambda src: "keep_days = 5\n" + "".join(f"[source.{n}]\nformat = 'aprs'\ncommand = {json.dumps(s['command'])}\n" for n, s in src.items())
            f, state = Path(t) / "t.toml", Path(t) / "state.json"
            f.write_text(text(dict(one=say("AA1"), two=say("BB1"))))
            store, stop = Store(Path(t) / "t.db"), threading.Event()

            def change():
                read = lambda: json.loads(state.read_text())["sources"]
                time.sleep(7)
                first.update(read())
                f.write_text("nonsense [")                                      # half written: the old ones go on
                time.sleep(.8)
                f.write_text(text(dict(one=say("AA1"), three=say("CC1"))))
                time.sleep(6)
                then.update(read())
                f.write_text("keep_days = 5\n")                                 # everything switched off
                time.sleep(6)
                last.append(read())
                stop.set()
            first, then, last = {}, {}, []
            c = threading.Thread(target=change)
            c.start()
            q = Store(Path(t) / "t.db")
            q.db.close()
            collect.run(store, collect.load(f), stop, lambda s: collect.write_state(s, state), collect.Reload(f))
            c.join()
            self.assertEqual((set(first), set(then), last), ({"one", "two"}, {"one", "three"}, [{}]))
            self.assertEqual(first["one"]["began"], then["one"]["began"])
            self.assertGreater(then["one"]["good"], first["one"]["good"])
            self.assertEqual({r[0] for r in store.db.execute("select key from entity")}, {"AA1", "BB1", "CC1"})
            store.close()


if __name__ == "__main__":
    unittest.main()
