"""Gathers what the app shows while it happens, records what the log does not hold, and passes the person's wishes on.

One thread listens for spectrum lines, one asks the Linux computer, one puts the questions to the log, and one beats once a second: it
reads the state of everything, works out the alerts and tells every open page."""
import base64
import json
import os
import queue
import socket
import sqlite3
import subprocess
import threading
import time
import tomllib
import urllib.request
from pathlib import Path

from timeline.clock import boot_id, mono
from timeline.store import Store, followers, repeats

from . import alerts, replay

QUESTIONS = 60.0                        # s between looks at the two questions, longer if they take long
FAR_HZ = 24.0, 1766.0                   # MHz the KrakenSDR hears
NOT_OFF = {"DOCK_BOARD", "FANS"}
KRAKEN = "bearings"


def get(url, seconds=2.0):
    try:
        with urllib.request.urlopen(url, timeout=seconds) as r:
            return json.load(r)
    except (OSError, ValueError):
        return None


def read(path):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return None


class Hub:
    def __init__(self, db, run=None, settings=None, dock=None, kraken=None, tune=None, plan=None):
        self.db, self.run, self.settings = Path(db), Path(run) if run else None, Path(settings) if settings else None
        self.dock_url, self.kraken_url, self.tune_cmd = dock, kraken, tune
        self.plan_file = Path(plan) if plan else self.run and self.run / "state.json"
        self.store, self.replay = Store(self.db), replay.Replay(replay.beside(self.db))
        self.alarm = alerts.Alarm(self.replay)
        self.lock, self.stop, self.pages = threading.Lock(), threading.Event(), []
        self.offset, self.began = 0.0, time.time()
        self.dock, self.kraken, self.kraken_at, self.bands = None, None, None, {}
        self.follow, self.back, self.tuning, self.trips = [], [], None, []
        self.linux_since, self.version, self.state, self.recorded = None, None, None, 0.0
        self.boot, self.threads, self.ask = boot_id(), [], threading.Event()

    def now(self):
        """The log's clock: the computer's, corrected by GPS once there was a fix."""
        return time.time() + self.offset

    def start(self):
        for f in (self.hear, self.linux, self.questions, self.beat):
            if f == self.linux and not self.kraken_url or f == self.hear and not self.run:
                continue
            t = threading.Thread(target=self.guard, args=(f,), daemon=True, name=f.__name__)
            t.start()
            self.threads.append(t)

    def guard(self, f):
        """A thread must not die of something unexpected and leave a page that looks alive."""
        said = None
        while not self.stop.is_set():
            try:
                return f()
            except Exception as e:
                if said != (said := f"{f.__name__}: {type(e).__name__}: {e}"):
                    print(said, flush=True)
                self.stop.wait(2)

    def close(self):
        self.stop.set()
        self.ask.set()
        for t in self.threads:
            t.join(3)
        with self.lock:
            for k in list(self.alarm.open):
                self.alarm.drop(k, self.now())
        self.replay.close()

    # ------------------------------------------------------------ to the pages
    def page(self):
        q = queue.Queue(maxsize=400)
        self.pages.append(q)
        if self.state:
            q.put(("state", self.state))
        return q

    def tell(self, kind, what):
        for q in list(self.pages):
            try:
                q.put_nowait((kind, what))
            except queue.Full:                      # a page that sleeps: it starts afresh when it wakes up
                self.pages.remove(q)
                q.dead = True

    # ------------------------------------------------------------ spectrum
    def line(self, band, mhz, rate, average, highest):
        t = self.now()
        self.tell("line", dict(band=band, t=round(t, 2), mhz=mhz, rate=rate, average=base64.b64encode(average).decode(), highest=base64.b64encode(highest).decode()))
        q = self.bands.get(band)
        if q is None or (q["mhz"], q["rate"]) != (mhz, rate):
            q = self.bands[band] = dict(mhz=mhz, rate=rate, t=t, highest=highest, average=average)
        q["heard"] = t
        q["highest"] = bytes(map(max, q["highest"], highest))
        if t - q["t"] >= replay.LINE or t < q["t"]:
            with self.lock:
                self.replay.line(t, band, mhz, rate, average, q["highest"])
            q.update(t=t, highest=bytes(len(highest)))

    def hear(self):
        path = self.run / "spectrum"
        path.unlink(missing_ok=True)
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
            s.bind(str(path))
            os.chmod(path, 0o600)
            s.settimeout(.5)
            while not self.stop.is_set():
                try:
                    q = s.recv(8192)
                except TimeoutError:
                    continue
                head, _, levels = q.partition(b"\n")
                try:
                    h = json.loads(head)
                    band, mhz, rate = str(h["band"])[:20], float(h["mhz"]), float(h["rate"])
                except (ValueError, KeyError, TypeError):
                    continue
                if len(levels) == 1024:
                    self.line(band, mhz, rate, levels[:512], levels[512:])
        path.unlink(missing_ok=True)

    # ------------------------------------------------------------ the Linux computer
    def linux(self):
        last, asked = None, 0.0
        while not self.stop.wait(.25 if self.kraken is not None else 2):
            if time.time() - asked > 2:
                asked = time.time()
                self.kraken = k = get(self.kraken_url + "/sled.json", 3)
                if k is None:
                    # the emulator's direction finder has no such file, but answers
                    self.kraken = {} if get(self.kraken_url + "/spectrum.json", 3) else None
            if self.kraken is None:
                continue
            j = get(self.kraken_url + "/spectrum.json", 3)
            if j and j.get("time") != last:
                last = j["time"]
                try:
                    a, h = base64.b64decode(j["average"]), base64.b64decode(j["highest"])
                    if len(a) == len(h) == 512:
                        self.line(KRAKEN, float(j["mhz"]), float(j["rate"]), a, h)
                except (KeyError, ValueError, TypeError):
                    pass

    # ------------------------------------------------------------ the two questions
    def questions(self):
        s, purged = Store(self.db), 0.0
        while not self.stop.is_set():
            t, now = time.monotonic(), self.now()
            self.follow = [dict(entity=q["entity"], key=q["key"], name=q["name"], spots=[list(p) for p in q["spots"]]) for q in followers(s, now - 7 * 86400, now + 60)]
            f = s.last_fix()
            self.back = [dict(entity=q["entity"], key=q["key"], name=q["name"]) for q in repeats(s, now - 7 * 86400, now + 60, f["lat"], f["lon"], kinds=("ble", "wifi", "sensor")) if not q["resident"]] if f else []
            if time.monotonic() - purged > 600:
                purged = time.monotonic()
                keep = self.keep_days()
                with self.lock:
                    self.replay.forget(now - keep * 86400 if keep else None, {q[0] for q in s.db.execute("select id from entity")}, replay.MOST)
            self.ask.wait(max(QUESTIONS, 20 * (time.monotonic() - t)))
            self.ask.clear()
        s.db.close()

    def keep_days(self):
        try:
            return tomllib.loads((self.run / "timeline.toml").read_text()).get("keep_days")
        except (OSError, TypeError, tomllib.TOMLDecodeError):
            return None

    # ------------------------------------------------------------ once a second
    def correct(self, s):
        """Follows the log's clock. When GPS shows that the computer's was off, what was recorded meanwhile moves too."""
        u = s.now(self.boot, mono())
        new = u - time.time() if u else 0.0
        if abs(new - self.offset) > 1:
            by, since = new - self.offset, self.began + self.offset
            with self.lock:
                self.replay.shift(since, by)
                self.alarm.moved(by)
            self.offset = new

    def beat(self):
        s, slow = Store(self.db), 0.0
        while not self.stop.is_set():
            t = time.monotonic()
            if t - slow > 5:
                slow = t
                self.correct(s)
            v = s.db.execute("pragma data_version").fetchone()[0]
            self.look(s)
            if v != self.version:
                self.version = v
                self.tell("log", {})
            self.stop.wait(max(.05, 1 - (time.monotonic() - t)))
        s.db.close()

    def look(self, s):
        now, wall = self.now(), time.time()
        d = self.dock = get(self.dock_url, 1.5) if self.dock_url else None
        plan = read(self.plan_file) if self.plan_file else None
        if plan and wall - plan.get("time", 0) > 60:            # from an earlier run
            plan = None
        q = read(self.run / "sources.json") if self.run else None
        fresh = bool(q) and wall - q["time"] < 30
        sources = q["sources"] if fresh else {}
        if d and d.get("answers"):
            if not self.trips or self.trips[-1][1] != d["trips"]:
                self.trips.append((wall, d["trips"]))
            self.trips = [x for i, x in enumerate(self.trips) if i == len(self.trips) - 1 or wall - self.trips[i + 1][0] < 600]
            self.linux_since = (self.linux_since or wall) if "LINUX_COMPUTER" in d["on"] else None
        cut = max(0, self.trips[-1][1] - self.trips[0][1]) if self.trips else 0
        fix = s.last_fix()
        b = s.db.execute("select o.bearing, o.t1 from obs o join entity e on e.id=o.entity where e.kind='bearing' and o.t1>? order by o.t1 desc limit 5", (now - 60,)).fetchall()
        found = alerts.look(dict(now=now, dock=d, trips=cut, sources=sources, plan=plan, kraken=self.kraken, kraken_expected=bool(self.kraken_url), linux_s=self.linux_since and wall - self.linux_since,
                                 fix=fix and now - fix["t"], north=None if not b else any(x[0] is not None for x in b), follow=self.follow, back=self.back,
                                 stale=bool(plan) and bool(plan.get("possible")) and not fresh and wall - self.began > 30))
        with self.lock:
            shown = self.alarm.step(found, now)
        live = {k: dict(mhz=x["mhz"], rate=x["rate"], heard=x["heard"]) for k, x in self.bands.items() if now - x["heard"] < 600}
        self.state = dict(now=round(now, 2), offset=round(self.offset, 1), dock=d, plan=plan and {k: plan.get(k) for k in ("devices", "missing", "settings", "possible", "names")}, sources=sources, collecting=fresh,
                          kraken=self.kraken, bands=live, fix=fix and dict(t=fix["t"], lat=fix["lat"], lon=fix["lon"], err=fix["err"]), alerts=shown, tuning=self.tuning,
                          can=dict(dock=bool(d), settings=bool(self.settings and plan), tune=bool(self.tune_cmd) and self.kraken is not None), boards=alerts.WORDS)
        self.tell("state", self.state)
        if now - self.recorded >= replay.STATE or now < self.recorded:
            self.recorded = now
            with self.lock:
                self.replay.state(now, {k: v for k, v in self.state.items() if k not in ("boards", "can", "tuning", "alerts")})

    # ------------------------------------------------------------ what the person asks for
    def do(self, what, value):
        """Raises ValueError for anything that is not one of these."""
        if what == "board":
            name, on = value["name"], bool(value["on"])
            if name not in alerts.WORDS or name in NOT_OFF:
                raise ValueError("this board cannot be switched")
            off = set((get(self.dock_url) or {}).get("off") or ()) if self.dock_url else set()
            self.post_dock(dict(off=sorted(off - {name} if on else off | {name})))
        elif what == "modem_silent":
            self.post_dock(dict(silent_modem=bool(value)))
        elif what == "source":
            name, on = value["name"], bool(value["on"])
            if name not in alerts.SOURCE:
                raise ValueError("no such source")
            now = self.current()
            off = set(now["off"]) - {name} if on else set(now["off"]) | {name}
            self.wish(off=sorted(off))
        elif what == "turns":                       # how the HackRF divides its time
            a, b = float(value["aircraft"]), float(value["sensors"])
            if not (5 <= a <= 600 and 5 <= b <= 600):
                raise ValueError("5 to 600 s each")
            self.wish(aircraft_seconds=round(a), sensors_seconds=round(b))
        elif what == "aprs_mhz":
            v = float(value)
            if not (.0005 <= v <= 31 or 60 <= v <= 260):
                raise ValueError("the Airspy HF+ hears 0.5 kHz to 31 MHz and 60 to 260 MHz")
            self.wish(aprs_mhz=v)
        elif what == "defaults":
            if self.settings:
                self.settings.unlink(missing_ok=True)
        elif what == "tune":
            v = float(value)
            if not FAR_HZ[0] <= v <= FAR_HZ[1]:
                raise ValueError("the KrakenSDR hears 24 to 1766 MHz")
            if not self.tune_cmd:
                raise ValueError("this direction finder cannot be tuned from here")
            if self.tuning and self.tuning.get("busy"):
                raise ValueError("still tuning")
            self.tuning = dict(mhz=v, busy=True)
            threading.Thread(target=self._tune, args=(v,), daemon=True).start()
        elif what == "mine":
            self.mark(int(value["entity"]), bool(value["on"]), value.get("label"))
        elif what == "seen":
            with self.lock:
                self.alarm.seen(str(value))
        else:
            raise ValueError("unknown wish")

    def current(self):
        plan = read(self.plan_file) if self.plan_file else None
        if not self.settings or not plan or "settings" not in plan:
            raise ValueError("the sled's programs do not run")
        return plan["settings"] | (read(self.settings) or {})

    def wish(self, **k):
        self.current()
        new = self.settings.with_suffix(".new")
        new.write_text(json.dumps((read(self.settings) or {}) | k, indent=1))
        os.replace(new, self.settings)

    def post_dock(self, what):
        if not self.dock_url:
            raise ValueError("there is no dock")
        q = urllib.request.Request(self.dock_url, json.dumps(what).encode(), {"Content-Type": "application/json"})
        try:
            urllib.request.urlopen(q, timeout=2).close()
        except OSError:
            raise ValueError("the dock's program does not answer") from None

    def _tune(self, mhz):
        try:
            r = subprocess.run([*self.tune_cmd, f"{mhz:g}"], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=20)
            self.tuning = dict(mhz=mhz, busy=False, error=None if r.returncode == 0 else (r.stderr.strip().splitlines() or ["it did not work"])[-1])
        except (OSError, subprocess.TimeoutExpired) as e:
            self.tuning = dict(mhz=mhz, busy=False, error=f"{type(e).__name__}")

    def mark(self, entity, on, label=None):
        db = sqlite3.connect(self.db, timeout=10)
        try:
            with db:
                n = db.execute("update entity set mine=?, label=ifnull(?, label) where id=?", (on, label if label is None else str(label)[:80], entity)).rowcount
        finally:
            db.close()
        if not n:
            raise ValueError("no such thing")
        if on:
            self.follow = [q for q in self.follow if q["entity"] != entity]
            self.back = [q for q in self.back if q["entity"] != entity]
            with self.lock:
                self.alarm.drop(f"follow:{entity}", self.now())
        self.ask.set()                              # look again at once
        self.tell("log", {})
