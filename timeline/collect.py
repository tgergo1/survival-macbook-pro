"""Runs the radio programs and writes what they say into the log.

One thread per radio reads its output and notes the arrival time at once; one loop parses and writes. A program that
ends, or a USB device that disappears, is started again after a pause. Damaged lines are counted and dropped."""
import hashlib
import json
import os
import queue
import select
import signal
import socket
import subprocess
import sys
import termios
import threading
import time
import tomllib
import urllib.request

from . import adapters as A
from .clock import SETTLE, WINDOW, boot_id, mono

FLUSH = 5.0                     # s between writes
PAUSE = 2.0, 60.0               # s before a program is started again: first, longest
RETRY = 5.0                     # s, longest before a port or an address is tried again: that costs nothing, and the other side may just have started
STDERR = subprocess.DEVNULL
WAYS = ("command", "tcp", "url", "serial")


def load(path, empty=False):
    with open(path, "rb") as f:
        c = tomllib.load(f)
    for name, s in c.get("source", {}).items():
        if s.get("format") not in {*A.LINES, "pcap"}:
            raise SystemExit(f"{path}: source {name}: format must be one of {', '.join([*A.LINES, 'pcap'])}")
        if sum(k in s for k in WAYS) != 1:
            raise SystemExit(f"{path}: source {name}: give exactly one of {', '.join(WAYS)}")
        if s["format"] == "pcap" and "command" not in s:
            raise SystemExit(f"{path}: source {name}: captured frames can only come from a command")
    if not c.setdefault("source", {}) and not empty:
        raise SystemExit(f"{path}: no sources")
    return c


def end(proc, how):
    """Stop a program and everything it started: a shell line leaves the programs of its pipe behind otherwise."""
    try:
        os.killpg(proc.pid, how)
    except (ProcessLookupError, PermissionError):
        pass


class Source(threading.Thread):
    def __init__(self, name, conf, out, stop):
        super().__init__(daemon=True, name=name)
        self.conf, self.out, self.halt = conf, out, stop
        self.began = time.time()
        self.parser, self.proc = conf["format"], None
        self.good = self.bad = self.starts = 0
        self.state, self.heard = "starting", None

    def run(self):
        pause = PAUSE[0]
        while not self.halt.is_set():
            t = mono()
            self.starts += 1
            try:
                self.state = "running"
                getattr(self, next(k for k in WAYS if k in self.conf))()
                self.state = "ended, waiting to start it again"
            except (OSError, ValueError, subprocess.SubprocessError, termios.error) as e:
                self.state = f"{type(e).__name__}: {e}"
            finally:
                if self.proc:
                    end(self.proc, signal.SIGKILL)
                    self.proc.wait()
                    self.proc.stdout.close()
                    self.proc = None
            pause = PAUSE[0] if mono() - t > 60 else min(pause * 2, PAUSE[1] if "command" in self.conf else RETRY)
            self.halt.wait(pause)

    def put(self, item):
        self.out.put((self, mono(), item))

    def lines(self, read):
        buf = b""
        while not self.halt.is_set():
            q = read()
            if not q:
                return
            *done, buf = (buf + q).replace(b"\r", b"\n").split(b"\n")
            for ln in done:
                if ln:
                    self.put(ln)
            if len(buf) > 65536:                                    # no line end in sight: noise
                self.bad, buf = self.bad + 1, b""

    def command(self):
        # an argument list, never a shell line
        self.proc = subprocess.Popen(self.conf["command"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=STDERR, start_new_session=True)
        fd = self.proc.stdout.fileno()
        if self.parser == "pcap":
            for frame in A.pcap(lambda n: os.read(fd, n)):
                self.put(frame)
        else:
            self.lines(lambda: os.read(fd, 65536))
        self.proc.wait(5)

    def tcp(self):
        host, port = self.conf["tcp"].rsplit(":", 1)
        with socket.create_connection((host, int(port)), 5) as s:
            s.settimeout(120)                                       # dump1090 sends a heartbeat every minute
            self.lines(lambda: s.recv(65536))

    def url(self):
        last = None
        while not self.halt.is_set():
            with urllib.request.urlopen(self.conf["url"], timeout=5) as r:
                body = r.read(1 << 20)
            if body != last:                                        # the file is rewritten in place for every new measurement
                last = body
                for ln in body.split(b"\n"):
                    if ln.strip():
                        self.put(ln)
            self.halt.wait(self.conf.get("every", 0.2))

    def serial(self):
        fd = os.open(self.conf["serial"], os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        try:
            a = termios.tcgetattr(fd)
            baud = getattr(termios, f"B{self.conf.get('baud', 115200)}")
            a[0] = a[1] = a[3] = 0
            a[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
            a[4] = a[5] = baud
            a[6][termios.VMIN], a[6][termios.VTIME] = 0, 0
            termios.tcsetattr(fd, termios.TCSANOW, a)
            for s in self.conf.get("start", []):
                os.write(fd, s.encode() + b"\r")
                self.halt.wait(.3)
            ask = [[s, float(every), 0.0] for s, every in self.conf.get("ask", {}).items()]

            def read():
                while not self.halt.is_set():
                    for q in ask:
                        if mono() >= q[2]:
                            os.write(fd, q[0].encode() + b"\r")
                            q[2] = mono() + q[1]
                    if select.select([fd], [], [], .05)[0]:
                        got = os.read(fd, 4096)
                        if not got:
                            raise OSError("serial port closed")
                        return got
                return b""
            self.lines(read)
        finally:
            os.close(fd)


def parse(parser, item):
    """A line or a frame -> (parser that did it, records)."""
    if parser != "pcap":
        return parser, A.LINES[parser](item.decode("utf-8", "replace") if isinstance(item, bytes) else item)
    link, stamp, frame = item
    f = A.FRAMES.get(link)
    if f is None:
        raise ValueError(f"link type {link} is not supported (127 Wi-Fi radiotap, 272 nRF Sniffer)")
    return f.__name__, f(frame, stamp)


class Session:
    """Everything between a report's arrival and the log. The simulation drives this same object with a simulated clock."""

    def __init__(self, store, boot, keep_days=None):
        self.store, self.boot, self.keep = store, boot, keep_days
        self.wrote = self.full = -1e9
        self.purged = None

    def take(self, source, parser, m, item, utc):
        """One line or frame that arrived at m, while the computer's clock said utc. Raises one of adapters.BAD if damaged."""
        p, recs = parse(parser, item)
        for r in recs:
            self.store.add(source, p, r, self.boot, m, utc)

    def beat(self, m, utc, every=FLUSH, last=False):
        """Call often: writes and re-times when it is due. True if it did."""
        if m - self.wrote < every and not last:
            return False
        self.store.system_clock(self.boot, m, utc)
        hourly = last or m - self.full > 3600
        self.store.flush(self.boot, None if hourly else m - WINDOW - 2 * SETTLE)
        self.wrote = m
        if hourly:
            self.full = m
        # old reports go once an hour and at the end, never at the start: GPS must have had its chance to correct the clock
        if self.purged is None:
            self.purged = m
        if self.keep and (last or m - self.purged > 3600):
            self.purged = m
            self.store.forget(self.store.now(self.boot, m) - self.keep * 86400, boot=self.boot)
        return True


def halt(srcs):
    """Ends these sources and their programs: politely, and for good after two seconds."""
    for s in srcs:
        s.halt.set()
        if p := s.proc:
            end(p, signal.SIGTERM)
    for s in srcs:
        s.join(2)
        if s.is_alive() and (p := s.proc):
            end(p, signal.SIGKILL)
            s.join(2)


def run(store, conf, stop=None, status=None, reload=None):
    """Collect until `stop` is set. status(sources) is called at every write. reload() is asked twice a second for new settings, or
    None: only the sources that they change are started again, and the others do not notice."""
    stop, out = stop or threading.Event(), queue.Queue(maxsize=100000)
    ses = Session(store, boot_id(), conf.get("keep_days"))
    srcs, asked = [], mono()

    def add(conf, names):
        new = [Source(n, conf["source"][n], out, threading.Event()) for n in names]
        srcs.extend(new)
        for s in new:
            s.start()
    add(conf, conf["source"])
    try:
        while not stop.is_set():
            if reload and mono() - asked > .5:
                asked = mono()
                if new := reload():
                    ses.keep = new.get("keep_days")
                    gone = [s for s in srcs if new["source"].get(s.name) != s.conf]
                    halt(gone)
                    srcs[:] = [s for s in srcs if s not in gone]
                    add(new, [n for n in new["source"] if n not in {s.name for s in srcs}])
            try:
                s, m, item = out.get(timeout=.5)
            except queue.Empty:
                pass
            else:
                try:
                    ses.take(s.name, s.parser, m, item, time.time())
                    s.good += 1
                    s.heard = time.time()
                except A.BAD:
                    s.bad += 1
            if ses.beat(mono(), time.time()) and status:
                status(srcs)
    finally:
        stop.set()
        halt(srcs)
        ses.beat(mono(), time.time(), last=True)
    return srcs


def import_file(store, path, fmt):
    """A recorded file whose reports carry their own time. Returns (records, damaged), or None if it was imported before."""
    with open(path, "rb") as f:
        sha = hashlib.file_digest(f, "sha256").hexdigest()
        if store.db.execute("select 1 from imported where sha=?", (sha,)).fetchone():
            return None
        f.seek(0)
        good = bad = 0
        for item in A.pcap(f.read) if fmt == "pcap" else f:
            try:
                p, recs = parse(fmt, item)
                for r in recs:
                    store.add(os.path.basename(path), p, r, "file:" + sha[:16])
                    good += 1
            except A.BAD as e:
                if "without a time" in str(e):
                    raise SystemExit(f"{path}: {e}") from None
                bad += 1
    store.db.execute("insert into imported values(?)", (sha,))
    store.flush("file:" + sha[:16])
    # fixes from a file also place what was logged before
    store.place([(q[0], q[1]) for q in store.db.execute("select id,t0 from obs where lat is null")])
    store.db.commit()
    return good, bad


class Reload:
    """The settings file, when it has changed. A damaged one is ignored until it is whole again."""

    def __init__(self, path):
        self.path, self.seen = path, self.stamp(path)

    @staticmethod
    def stamp(path):
        try:
            q = os.stat(path)
            return q.st_mtime_ns, q.st_size, q.st_ino
        except FileNotFoundError:
            return None

    def __call__(self):
        now = self.stamp(self.path)
        if now is None or now == self.seen:
            return None
        self.seen = now
        try:
            return load(self.path, empty=True)               # all switched off for now
        except (SystemExit, tomllib.TOMLDecodeError, OSError) as e:
            print(e, file=sys.stderr)
            return None


def write_state(srcs, path):
    """What every source does, for the app."""
    new = f"{path}.new"
    with open(os.open(new, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600), "w") as f:
        json.dump(dict(time=time.time(), sources={s.name: dict(state=s.state, good=s.good, bad=s.bad, heard=s.heard, starts=s.starts, began=s.began) for s in srcs}), f)
    os.replace(new, path)


def report(srcs, to=sys.stderr):
    for s in srcs:
        ago = "nothing yet" if s.heard is None else f"last {time.time() - s.heard:.0f} s ago"
        print(f"  {s.name:14s} {s.state:34.34s} {s.good:7d} read, {s.bad} damaged, {ago}", file=to)
