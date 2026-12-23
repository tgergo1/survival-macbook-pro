"""What is in the air around the virtual sled: aircraft, sensors, a walkie-talkie, APRS stations, networks, phones, mesh nodes.

Everything follows from a seed and the start time, so every emulated radio, in whatever process, hears the same world, and the
test can later compare the log with what was really sent. Signals for the software radios are waveforms at the antenna, in
square-root milliwatts. For the finished modules (modem, LoRa node, Wi-Fi card, Bluetooth) the world gives packets.

The world is busier than a real evening, so that a few minutes hold enough of everything. All of it is invented."""
import json
import os
from dataclasses import dataclass
from functools import cached_property

import numpy as np

HOME = 47.5, 19.05                          # an invented place in Budapest
M_LAT = 110574.0
M_LON = 111320.0 * np.cos(np.radians(HOME[0]))
LENGTH = 3600.0                             # s of world made in advance
KTB = -174.0                                # dBm/Hz
STATION = 146.0                             # height of the ground, m


def local(lat, lon):
    return (lon - HOME[1]) * M_LON, (lat - HOME[0]) * M_LAT


def globe(x, y):
    return HOME[0] + y / M_LAT, HOME[1] + x / M_LON


def path_loss(metres, mhz):
    return 32.44 + 20 * np.log10(np.maximum(metres, 1.0) / 1000) + 20 * np.log10(mhz)


# ---------------------------------------------------------------- how each transmitter codes its message
def crc24(bits):
    r = int("".join(map(str, bits)) + "0" * 24, 2)
    g = 0x1FFF409
    for i in range(len(bits) + 23, 23, -1):
        if r >> i & 1:
            r ^= g << i - 24
    return r


def cpr(lat, lon, odd):
    """Position as aircraft send it: 17 bits each, two alternating grids."""
    nl = lambda a: 1 if abs(a) >= 87 else int(np.floor(2 * np.pi / np.arccos(1 - (1 - np.cos(np.pi / 30)) / np.cos(np.radians(a)) ** 2)))
    dlat = 360 / (60 - odd)
    yz = int(np.floor(2**17 * ((lat % dlat) / dlat) + .5))
    rlat = dlat * (yz / 2**17 + np.floor(lat / dlat))
    dlon = 360 / max(nl(rlat) - odd, 1)
    return yz & 0x1FFFF, int(np.floor(2**17 * ((lon % dlon) / dlon) + .5)) & 0x1FFFF


def adsb(icao, me):
    d = [int(c) for c in f"{17:05b}{5:03b}{icao:024b}{me:056b}"]
    return d + [int(c) for c in f"{crc24(d):024b}"]


def me_position(lat, lon, feet, odd):
    n = int(round((feet + 1000) / 25))
    alt = (n >> 4) << 5 | 1 << 4 | (n & 15)
    y, x = cpr(lat, lon, odd)
    return 11 << 51 | alt << 36 | odd << 34 | y << 17 | x


def me_callsign(name):
    v = 0
    for c in f"{name:8.8s}":
        v = v << 6 | (ord(c) - 64 if c.isalpha() else ord(c))
    return 4 << 51 | v


def me_speed(east, north):
    f = lambda v: (int(v < 0) << 10) | (int(round(abs(v) / .514444)) + 1)
    return 19 << 51 | 1 << 48 | f(east) << 32 | f(north) << 21 | 1 << 11


def ax25(call, ssid, body):
    """An APRS packet as audio tones: the two-tone frequency (Hz) of every 1200 baud symbol."""
    def addr(c, s, last=0):
        return bytes(ord(q) << 1 for q in f"{c:6s}") + bytes([0x60 | s << 1 | last])
    f = addr("APRS", 0) + addr(call, ssid) + addr("WIDE1", 1, 1) + b"\x03\xf0" + body
    r = 0xFFFF
    for b in f:
        for i in range(8):
            r = (r >> 1) ^ (0x8408 if (r ^ b >> i) & 1 else 0)
    f += (r ^ 0xFFFF).to_bytes(2, "little")
    flag, bits, ones = [0, 1, 1, 1, 1, 1, 1, 0], [], 0
    for b in f:
        for i in range(8):
            q = b >> i & 1
            bits.append(q)
            ones = ones + 1 if q else 0
            if ones == 5:
                bits.append(0)
                ones = 0
    tone, out = 1, []
    for q in flag * 45 + bits + flag * 4:
        tone ^= 1 - q
        out.append(1200 if tone else 2200)
    return np.array(out, float)


def nexus(ident, channel, celsius, humidity):
    """The on-times and gaps (us) of a cheap 433 MHz thermometer, twelve times the same 36 bits."""
    bits = f"{ident:08b}10{channel - 1:02b}{int(round(celsius * 10)) & 0xFFF:012b}1111{humidity:08b}"
    one = [v for b in bits for v in (500, 2000 if b == "1" else 1000)] + [500, 4000]
    return one * 12


@dataclass
class Burst:
    t: float                                # s after the start of the world
    kind: str
    key: str
    mhz: float
    long: float                             # s
    eirp: float                             # dBm
    where: tuple                            # x, y, height above the sled, m
    data: object


class World:
    def __init__(self, start, seed=7):
        self.start, self.seed = start, seed
        r = np.random.default_rng(seed)
        # the sled goes round a block, 600 by 400 m, at 8 m/s, and stops 20 s at every corner
        self.corners = [(0, 0), (0, 400), (600, 400), (600, 0)]
        self.planes = {}
        for i in range(7):
            icao, a, v = int(r.integers(0x440000, 0x44FFFF)), r.uniform(0, 2 * np.pi), r.uniform(190, 250)
            self.planes[icao] = dict(name=f"SIM{100 + i}", x=r.uniform(-45e3, 45e3), y=r.uniform(-45e3, 45e3), vx=v * np.sin(a), vy=v * np.cos(a), feet=int(r.integers(80, 380)) * 100)
        self.talker = (1500.0, 1100.0)      # a walkie-talkie on 446.006 MHz: the one the KrakenSDR should point at
        self.sensors = {f"Nexus-TH/{i}/{c}": (i, c, x, y, tc, h) for i, c, x, y, tc, h in ((101, 1, 60, 30, 21.4, 44), (87, 2, 250, 460, -3.2, 81), (203, 3, 640, 200, 5.6, 67))}
        self.stations = {f"HG5SIM-{i}": (i, *map(float, r.uniform(-9000, 9000, 2))) for i in (1, 4, 7)}
        mac = lambda first: ":".join(f"{b:02x}" for b in [first, *map(int, r.integers(0, 256, 5))])
        self.networks = {mac(4 * int(r.integers(0, 60))): dict(name=n, mhz=f, x=x, y=y) for n, f, x, y in
                         (("Block-cafe", 2412, 20, 380), ("Corner-shop", 2437, 580, 420), ("Garage", 2462, 620, 10), ("Flat-12", 2437, 15, 60), ("Office-5G", 5180, 300, 410))}
        self.tags = {mac(0xC4): dict(name="TAG-RED", x=None, y=None), mac(0xE8): dict(name="Lamp", x=590, y=395), mac(0xD0): dict(name="Van-7", x=5, y=395)}     # x None: travels with the sled
        self.nodes = {f"!{0xA1B20000 + i:08x}": dict(num=0xA1B20000 + i, x=float(x), y=float(y)) for i, (x, y) in enumerate(((1800, -700), (-2500, 900), (900, 3100)))}
        self.cells = {"216-30-136247248": (0x81EF7D0, 100, 300), "216-30-136247457": (0x81EF8A1, 700, 100)}
        self.rng = r

    def __reduce__(self):
        return World, (self.start, self.seed)

    # ---- where things are
    def sled(self, t):
        """x, y, heading (deg from north), speed (m/s) at t seconds after the start."""
        c, legs = self.corners, []
        for i in range(4):
            a, b = c[i], c[(i + 1) % 4]
            legs.append((a, b, abs(b[0] - a[0]) + abs(b[1] - a[1])))
        t = t % (sum(q[2] for q in legs) / 8 + 80)
        for a, b, m in legs:
            h = float(np.degrees(np.arctan2(b[0] - a[0], b[1] - a[1])) % 360)
            if t < 20:
                return *map(float, a), h, 0.0
            t -= 20
            if t < m / 8:
                k = 8 * t / m
                return a[0] + k * (b[0] - a[0]), a[1] + k * (b[1] - a[1]), h, 8.0
            t -= m / 8
        return *map(float, c[0]), 0.0, 0.0

    def plane(self, icao, t):
        p = self.planes[icao]
        return p["x"] + p["vx"] * t, p["y"] + p["vy"] * t, p["feet"] * .3048

    def distance(self, where, t):
        x, y = self.sled(t)[:2]
        return float(np.hypot(np.hypot(where[0] - x, where[1] - y), where[2]))

    def level(self, b):
        """dBm at the sled's antenna."""
        return b.eirp - path_loss(self.distance(b.where, b.t), b.mhz)

    def bearing(self, t):
        x, y = self.sled(t)[:2]
        return float(np.degrees(np.arctan2(self.talker[0] - x, self.talker[1] - y)) % 360)

    def talking(self, t):
        """The walkie-talkie is held down 9 s, then released for 4."""
        return np.mod(t, 13.0) < 9.0

    # ---- what is sent
    @cached_property
    def bursts(self):
        r, out = np.random.default_rng(self.seed + 1), []
        for icao, p in self.planes.items():
            t, n = r.uniform(0, 1), 0
            while t < LENGTH:
                x, y, z = self.plane(icao, t)
                me = me_callsign(p["name"]) if n % 10 == 4 else me_speed(p["vx"], p["vy"]) if n % 5 == 2 else me_position(*globe(x, y), p["feet"], n % 2)
                out.append(Burst(t, "aircraft", f"{icao:06X}", 1090.0, 120e-6, 54.0, (x, y, z), (icao, me)))
                t, n = t + r.uniform(.4, .6), n + 1
        for key, (i, c, x, y, tc, h) in self.sensors.items():
            t = r.uniform(1, 8)
            while t < LENGTH:
                out.append(Burst(t, "sensor", key, 433.92, sum(nexus(i, c, tc, h)) / 1e6, 5.0 - 12, (x, y, 5.0), nexus(i, c, tc + .1 * round(np.sin(t / 200) * 5), h)))      # 12 dB: walls and small antennas
                t += r.uniform(9, 13)
        for call, (i, x, y) in self.stations.items():
            la, lo = globe(x, y)
            t = r.uniform(1, 10) + 3 * i
            while t < LENGTH:
                dm = lambda v, w: f"{int(v):0{w}d}{v % 1 * 60:05.2f}"
                tones = ax25("HG5SIM", i, f"!{dm(la, 2)}N/{dm(lo, 3)}E>virtual".encode())
                out.append(Burst(t, "aprs", call, 144.8, len(tones) / 1200, 40.0 - 20, (x, y, 10.0), tones))
                t += r.uniform(14, 20)
        return sorted(out, key=lambda q: q.t)

    @cached_property
    def _times(self):
        return {k: (np.array([b.t for b in self.bursts if b.kind == k]), [b for b in self.bursts if b.kind == k]) for k in ("aircraft", "sensor", "aprs")}

    def during(self, kind, a, b):
        t, l = self._times[kind]
        return l[np.searchsorted(t, a - 3.0):np.searchsorted(t, b)]

    # ---- the waveform at one antenna
    def air(self, hz, rate, first, n):
        """Samples first .. first + n of a receiver tuned to hz that counts samples from the start of the world."""
        out = np.zeros(n, np.complex64)
        t0, near = first / rate, lambda mhz, wide=0: abs(mhz * 1e6 - hz) < rate / 2 + wide
        for kind, mhz in (("aircraft", 1090.0), ("sensor", 433.92), ("aprs", 144.8)):
            if not near(mhz):
                continue
            for b in self.during(kind, t0, t0 + n / rate):
                i0 = int(np.ceil(b.t * rate)) - first
                k = np.arange(max(i0, 0), min(i0 + int(b.long * rate), n))
                if not len(k):
                    continue
                t = (k + first) / rate - b.t
                amp = 10 ** (self.level(b) / 20)
                if kind == "aircraft":
                    env = self._pulses(b, rate, t)
                    ph = np.zeros(len(k)) + (b.t * 1e7) % 6.28
                elif kind == "sensor":
                    edges = np.cumsum([0, *b.data]) / 1e6
                    env = (np.searchsorted(edges, t, "right") % 2).astype(float)
                    ph = np.zeros(len(k))
                else:
                    env = 1.0
                    # the phase is the integral of the tones, so that a packet has no jump where two blocks of samples meet
                    i, f = np.minimum((t * 1200).astype(int), len(b.data) - 1), b.data
                    start = 2 * np.pi * np.concatenate([[0], np.cumsum(f / 1200)])
                    part = (np.cos(start[:-1]) - np.cos(start[1:])) / f
                    sofar = np.concatenate([[0], np.cumsum(part)])
                    ph = 3000 * (sofar[i] + (np.cos(start[i]) - np.cos(start[i] + 2 * np.pi * f[i] * (t - i / 1200))) / f[i])      # 3 kHz deviation
                f = mhz * 1e6 - hz + {"aircraft": 0, "sensor": 7e3 * (hash_small(b.key) - .5), "aprs": 300 * (hash_small(b.key) - .5)}[kind]
                out[k] += (amp * env * np.exp(1j * (ph + 2 * np.pi * f * t))).astype(np.complex64)
        if near(446.00625):
            out += self.talk(hz, rate, first, n)
        return out

    def talk(self, hz, rate, first, n):
        t = (first + np.arange(n)) / rate
        on = self.talking(t)
        if not on.any():
            return np.zeros(n, np.complex64)
        amp = 10 ** ((27 - 15 - path_loss(self.distance((*self.talker, 1.5), t[0]), 446.0)) / 20)      # half a watt, 15 dB of town
        ph = 2.5 * np.sin(2 * np.pi * 440 * t) + 1.5 * np.sin(2 * np.pi * 710 * t + 1)
        return (amp * on * np.exp(1j * (ph + 2 * np.pi * np.mod((446.00625e6 - hz) * t, 1)))).astype(np.complex64)

    @staticmethod
    def _pulses(b, rate, t):
        """Pulses of 0.5 us. A sample is the average over its own length, as after the receiver's filter."""
        if not hasattr(b, "chips"):
            c = np.zeros(240)
            c[[0, 2, 7, 9]] = 1
            for i, v in enumerate(adsb(*b.data)):
                c[16 + 2 * i + (0 if v else 1)] = 1
            b.chips = np.concatenate([[0], np.cumsum(c)])
        at = lambda q: np.interp(q * 2e6, np.arange(241), b.chips)
        w = 1 / rate
        return (at(t + w / 2) - at(t - w / 2)) / (w * 2e6)


def hash_small(text):
    return sum(ord(c) * (i + 3) for i, c in enumerate(text)) % 97 / 97


# ---------------------------------------------------------------- what the processes of one virtual sled share
class Shared:
    """A small file with the state that the hardware side sets and the radios read: which boards have power, amplifier, silence."""

    def __init__(self, path):
        self.path, self.last, self.seen = str(path), {}, None

    def write(self, **state):
        self.last = {**self.last, **state}
        with open(self.path + ".new", "w") as f:
            json.dump(self.last, f)
        os.replace(self.path + ".new", self.path)

    def read(self):
        try:
            m = os.stat(self.path).st_mtime_ns
            if m != self.seen:
                with open(self.path) as f:
                    self.last, self.seen = json.load(f), m
        except (OSError, ValueError):
            pass
        return self.last
