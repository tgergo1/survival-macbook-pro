"""The computer's side of the dock's serial line: says which boards should run, asks for permission to transmit, reads the state.

    python -m radios.dock /dev/cu.usbserial-XXXX --modem /dev/cu.usbmodemXXXX

The modem may only transmit in short windows, because its transmitter sits next to the HackRF: --share 12/60 asks for 12 s out
of 60. In between the modem is in flight mode (AT+CFUN=4), where its GNSS receiver goes on. If the dock does not give permission,
or stops answering, the modem stays in flight mode. On a Mac the modem has one command port only (its own USB has no driver
there), and the timeline needs it too: --modem-for PATH makes a second port at PATH, which may ask for position and cells and nothing
else. The dock has no wire to the modem's transmitter, so this program is the lock;
the HackRF's own input guard is the protection behind it.

State and wishes: http://127.0.0.1:8434 (GET: state as JSON; POST {"off": ["KRAKENSDR"], "silent_modem": true, "path": "1090",
"wifi_transmits": true}). path: the filter in front of the HackRF, which radios/hackrf_share.py sets for each of its jobs. wifi_transmits: the
Wi-Fi card is more than a listener. The HackRF's amplifier then stays off, because the card may send at any time."""
import argparse
import collections
import http.server
import json
import os
import pty
import re
import select
import signal
import termios
import threading
import time
import tty

# the order of the bits in the dock's firmware (firmware/dock/gen_config.py)
BOARDS = ("KRAKENSDR", "LINUX_COMPUTER", "LTE", "DOCK_BOARD", "HACKRF", "HACKRF_FRONT_END", "WI_FI_ADAPTER", "AIRSPY_HF_DISCOVERY", "FANS", "PROXMARK3_RDV4",
          "TRUE_HEADING_UNIT", "FLIPPER_ZERO", "LORA_NODE", "BLE_SNIFFER")
FIELDS = "charger_w offer_mv offer_ma on want hot trim plate_c100 fan_pm tx_ok amplifier silent port1_w port2_w i2c_errors trips gate_fault hackrf_usb hackrf_path".split()
PATHS = ("straight", "1090", "highpass")           # the ways through the HackRF's front end, as the firmware numbers them
HEX = {"on", "want", "hot", "tx_ok"}
SILENT_FOR = 3.0                                    # s without a word from the dock before nothing may transmit


def seal(body):
    x = 0
    for c in body.encode():
        x ^= c
    return f"${body}*{x:02X}\n".encode()


def parse(line):
    """A state line as a dict, or None if it is damaged."""
    body, star, given = line.strip().partition("*")
    if not body.startswith("$D,") or not star or seal(body[1:]).decode().strip()[-2:] != given.upper():
        return None
    v = body.split(",")[1:]
    if len(v) != len(FIELDS):
        return None
    try:
        return {k: int(q, 16 if k in HEX else 10) for k, q in zip(FIELDS, v)}
    except ValueError:
        return None


def names(mask):
    return [b for i, b in enumerate(BOARDS) if mask >> i & 1]


def mask(which):
    return sum(1 << BOARDS.index(b) for b in which)


def open_port(path, baud):
    fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    a = termios.tcgetattr(fd)
    a[0] = a[1] = a[3] = 0
    a[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
    a[4] = a[5] = getattr(termios, f"B{baud}")
    a[6][termios.VMIN], a[6][termios.VTIME] = 0, 0
    termios.tcsetattr(fd, termios.TCSANOW, a)
    return fd


class Line:
    """A serial port that may come and go."""

    def __init__(self, path, baud):
        self.path, self.baud, self.fd, self.rest, self.fresh = path, baud, None, b"", False

    def lines(self):
        try:
            if self.fd is None:
                self.fd, self.rest, self.fresh = open_port(self.path, self.baud), b"", True
            if select.select([self.fd], [], [], 0)[0]:
                q = os.read(self.fd, 4096)
                if not q:
                    raise OSError
                *done, self.rest = (self.rest + q).replace(b"\r", b"\n").split(b"\n")
                return [d.decode("ascii", "replace") for d in done if d]
        except (OSError, termios.error):
            self.close()
        return []

    def close(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None

    def write(self, b):
        try:
            if self.fd is not None:
                os.write(self.fd, b)
        except OSError:
            self.close()


class SharedModem:
    """The modem's one port for two users: this program, and the timeline on a port made here at `path`. One command is under way at a
    time and its answer goes to who asked. This program's commands go first. The guest gets ERROR for all that is not a question."""
    GUEST = re.compile(r"AT(E0|\+QGPS[A-Z]*(=.*|\?)?|\+QENG=.*|\+CSQ)?$", re.I)
    LAST = re.compile(r"(OK|ERROR|\+CM[ES] ERROR:.*)$")
    LONGEST = 15.0                                      # s: what the manual allows AT+CFUN

    def __init__(self, line, path):
        self.line, self.path = line, path
        self.host, self.guest = collections.deque(), collections.deque()
        self.busy, self.since, self.rest = None, 0.0, b""
        self.end, self.other = pty.openpty()            # `other` stays open here, so that the guest may come and go
        tty.setraw(self.other)
        os.set_blocking(self.end, False)
        new = path + ".new"
        if os.path.lexists(new):
            os.unlink(new)
        os.symlink(os.ttyname(self.other), new)
        os.replace(new, path)
        self.fresh = False

    @property
    def fd(self):
        return self.line.fd

    def write(self, b):
        self.host.extend(q for q in b.split(b"\r") if q)

    def tell(self, text):
        try:
            os.write(self.end, b"\r\n" + text.encode() + b"\r\n")
        except BlockingIOError:                         # nobody reads there
            termios.tcflush(self.other, termios.TCIFLUSH)

    def lines(self):
        now = time.monotonic()
        for q in self.line.lines():
            who, asked = self.busy or (None, "")
            if q == asked:                              # an echo
                continue
            if who is None or who is self.guest:        # without a question: the modem's own reports, for the timeline
                self.tell(q)
            if who is not None and self.LAST.match(q):
                self.busy = None
        if self.line.fresh:
            self.line.fresh, self.fresh, self.busy = False, True, None
            self.host.clear()
            self.guest.clear()
            self.guest.extend((b"ATE0", b"AT+QGPS=1"))  # the timeline does not see that the modem was off, so its GNSS is started here
        try:
            *done, self.rest = (self.rest + os.read(self.end, 4096)).split(b"\r")
            self.rest = self.rest[-1000:]
            for q in done:
                if self.fd is not None and self.GUEST.match(q.decode("ascii", "replace").strip()) and len(self.guest) < 20:
                    self.guest.append(q.strip())
                elif q.strip():
                    self.tell("ERROR")
        except (BlockingIOError, OSError):
            pass
        if self.busy and now - self.since > self.LONGEST:
            self.busy = None
        if self.busy is None and self.fd is not None:
            for who in (self.host, self.guest):
                if who:
                    q = who.popleft()
                    self.busy, self.since = (who, q.decode()), now
                    self.line.write(q + b"\r")
                    break
        return []

    def finish(self, seconds=LONGEST + 5):
        """Waits until what was written has gone out and was answered. A command that is still under way comes first."""
        t = time.monotonic()
        while (self.busy or self.host) and self.fd is not None and time.monotonic() - t < seconds:
            self.lines()
            time.sleep(.02)


class Keeper:
    """What to say to the dock and to the modem. step() is called about ten times a second."""

    def __init__(self, dock, modem=None, share=(12, 60)):
        self.dock, self.modem, self.share = dock, modem, share
        self.off, self.state, self.heard, self.said = set(), None, -1e9, -1e9
        self.path, self.path_said, self.wifi_transmits = 0, None, False
        self.radio, self.asked = None, -1e9               # radio: what the modem was last told

    def wish(self, now):
        return self.share[0] > 0 and now % self.share[1] < self.share[0]

    def step(self, now):
        for q in self.dock.lines():
            if d := parse(q):
                self.state, self.heard = d, now
        wish = self.wish(now)
        if now - self.said > 1:
            self.said = now
            self.dock.write(seal(f"W,{mask(set(BOARDS) - self.off):x}"))
            self.dock.write(seal("L,1"))
            may_send = mask(["LTE"] * wish + ["WI_FI_ADAPTER"] * self.wifi_transmits)
            self.dock.write(seal(f"T,{may_send:x},{int(not may_send)}"))
            self.path_said = None
        if self.path != self.path_said:                     # a new way at once, and then once a second with the rest
            self.path_said = self.path
            self.dock.write(seal(f"P,{self.path}"))
        if self.modem:
            self.modem.lines()
            if self.modem.fresh:                    # it starts with its transmitter on: first of all, LTE only and flight mode
                self.modem.fresh, self.radio = False, None
            may = wish and now - self.heard < SILENT_FOR and bool(self.state["tx_ok"] & mask(["LTE"]))
            if self.modem.fd is not None and (may != self.radio or now - self.asked > 10):
                if self.radio is None:
                    self.modem.write(b'AT+CFUN=4\rAT+QCFG="nwscanmode",3,1\r')
                self.modem.write(b"AT+CFUN=1\r" if may else b"AT+CFUN=4\r")
                self.radio, self.asked = may, now

    def show(self, now):
        s = self.state
        if s is None or now - self.heard > SILENT_FOR:
            return dict(answers=False, off=sorted(self.off), modem_silenced=not self.share[0])
        return dict(s, answers=True, on=names(s["on"]), want=names(s["want"]), hot=names(s["hot"]), tx_ok=names(s["tx_ok"]), off=sorted(self.off), hackrf_path=PATHS[s["hackrf_path"]], modem_transmits=bool(self.radio), modem_silenced=not self.share[0])


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("port")
    p.add_argument("--modem")
    p.add_argument("--modem-for", metavar="PATH", help="make a second port for the modem at PATH")
    p.add_argument("--share", default="12/60")
    p.add_argument("--http", type=int, default=8434)
    a = p.parse_args()
    modem = Line(a.modem, 115200) if a.modem else None
    if modem and a.modem_for:
        modem = SharedModem(modem, a.modem_for)
    k = Keeper(Line(a.port, 9600), modem, tuple(float(q) for q in a.share.split("/")))

    class Web(http.server.BaseHTTPRequestHandler):
        def answer(self, code, what):
            b = json.dumps(what).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            self.answer(200, k.show(time.monotonic()))

        def do_POST(self):
            # JSON only: a web page elsewhere cannot send that without asking first
            if self.headers.get("Content-Type") != "application/json":
                return self.answer(415, {})
            try:
                j = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 4096)))
                off = set(j.get("off", k.off))
                if not off <= set(BOARDS):
                    raise ValueError("unknown board")
                path = PATHS.index(j["path"]) if "path" in j else k.path
            except (ValueError, AttributeError, TypeError) as e:
                return self.answer(400, {"error": str(e)})
            k.off, k.path = off, path
            k.wifi_transmits = bool(j.get("wifi_transmits", k.wifi_transmits))
            if j.get("silent_modem") is not None:
                k.share = (0, 60) if j["silent_modem"] else tuple(float(q) for q in a.share.split("/"))
            self.answer(200, {})

        def log_message(self, *q):
            pass
    threading.Thread(target=http.server.ThreadingHTTPServer(("127.0.0.1", a.http), Web).serve_forever, daemon=True).start()

    def stop(*q):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, stop)                 # stopped by the system: the modem goes to flight mode as after Ctrl-C
    try:
        while True:
            k.step(time.monotonic())
            wait = [modem.fd, modem.end] if isinstance(modem, SharedModem) and modem.fd is not None else []
            select.select(wait, [], [], .1)             # an answer is passed on at once: its arrival is what the timeline measures
    except KeyboardInterrupt:
        pass
    finally:
        for q in (signal.SIGTERM, signal.SIGINT):           # a second one must not cut this short
            signal.signal(q, signal.SIG_IGN)
        if k.modem:
            k.modem.write(b"AT+CFUN=4\r")
            if isinstance(modem, SharedModem):
                modem.finish()


if __name__ == "__main__":
    main()
