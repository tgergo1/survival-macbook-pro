"""The sled's USB radios as devices on a bus: they answer the same control requests as the real ones and send samples of the
virtual air (emulator/world.py). The makers' own programs run against them, on this machine through usb/libusb_shim.c and in the
Linux computer through real Linux USB (usb/usbredir.py).

    python -m emulator.usb.devices hackrf|airspy|kraken --state run/state.json --usb run/usb [--qemu run/usb/redir]

What is modelled: the request codes, the registers that set frequency, rate and gain, the sample formats and block sizes, the
receiver's noise, clipping at full scale, samples lost if the computer does not fetch them. What is not: spurs, images,
imperfect filters, phase noise, the 125 us frames of USB. A request that a device does not know stalls, and is noted."""
import argparse
import os
import socket
import struct
import sys
import threading
import time
from pathlib import Path

import numpy as np

from ..world import KTB, Shared, World

SIM = Path(__file__).resolve().parents[2] / "sim"
DESCRIBE, CONTROL, IN, OUT = range(4)
STALL, GONE = -9, -4                        # libusb's PIPE and NO_DEVICE
NOISE = np.random.default_rng(99)
BANK = (NOISE.standard_normal(1 << 21, np.float32) + 1j * NOISE.standard_normal(1 << 21, np.float32)) / np.float32(np.sqrt(2))
KEEP = 0.4                                  # s of samples that wait in the device and the kernel before some are lost


class Radio:
    """A receiver with one stream. Subclasses turn requests into hz, rate, gain and nf."""
    vid = pid = 0
    bcd, maker, product, serial = 0x0100, "", "", ""
    packet = 512
    block = 1                               # bytes per sample pair

    def __init__(self, world, state):
        self.world, self.state = world, state
        self.hz, self.rate, self.on = 100e6, 2.4e6, False
        self.first = self.sent = self.lost = 0
        self.lock, self.rest = threading.RLock(), b""
        self.unknown = set()

    # ---- descriptors
    def device(self):
        return struct.pack("<BBHBBBBHHHBBBB", 18, 1, 0x200, 0, 0, 0, 64, self.vid, self.pid, self.bcd, 1, 2, 3, 1)

    def config(self):
        ends = [bytes([7, 5, 0x81, 2]) + struct.pack("<HB", self.packet, 0)]
        if self.pid == 0x6089:
            ends.append(bytes([7, 5, 0x02, 2]) + struct.pack("<HB", self.packet, 0))
        body = bytes([9, 4, 0, 0, len(ends), 0xFF, 0xFF, 0xFF, 0]) + b"".join(ends)
        return struct.pack("<BBHBBBBB", 9, 2, 9 + len(body), 1, 1, 0, 0x80, 250) + body

    def strings(self):
        return self.maker, self.product, self.serial

    def standard(self, typ, req, value, length):
        """The requests every USB device answers. None: not one of these."""
        if typ == 0x80 and req == 6:
            kind, i = value >> 8, value & 255
            if kind == 3:
                if i > 3:
                    return STALL
                b = b"\x09\x04" if i == 0 else self.strings()[i - 1].encode("utf-16-le")
                b = bytes([len(b) + 2, 3]) + b
            else:
                b = {1: self.device, 2: self.config}.get(kind, lambda: None)()
            return STALL if b is None else b[:length]
        if typ == 0x80 and req == 0:
            return b"\0\0"[:length]
        if typ in (0, 1, 2) and req in (1, 3, 9, 11):
            return b""
        return None

    def control(self, typ, req, value, index, data, length):
        r = self.standard(typ, req, value, length)
        if r is None:
            with self.lock:
                r = self.vendor(typ, req, value, index, data, length)
        if r is None:
            self.unknown.add((hex(typ), req, hex(value), hex(index)))
            return STALL
        return r[:length] if isinstance(r, bytes) else r

    # ---- samples
    def now(self):
        return time.time() - self.world.start

    def start(self):
        self.first, self.sent, self.on, self.rest = int(self.now() * self.rate), 0, True, b""

    def stop(self):
        self.on, self.rest = False, b""

    def noise(self, n):
        i = int(NOISE.integers(0, len(BANK) - n))
        return BANK[i:i + n]

    def antenna(self, n):
        return self.world.air(self.hz, self.rate, self.first + self.sent, n)

    def bulk(self, length, gone=lambda: False):
        """The next `length` bytes, when their time has come."""
        while not self.on:                  # a real device answers NAK until it is started
            if gone():
                return GONE
            time.sleep(.005)
        with self.lock:
            while len(self.rest) < length:
                n = max(length // self.block, 4096)
                n = min(n, len(BANK) // 2)
                late = self.now() - (self.first + self.sent + n) / self.rate
                if late > KEEP:
                    skip = int((late - .02) * self.rate)
                    self.sent, self.lost = self.sent + skip, self.lost + skip
                elif late < 0:
                    self.lock.release()
                    try:
                        time.sleep(-late)
                    finally:
                        self.lock.acquire()
                    if gone():
                        return GONE
                    if not self.on:
                        return b"\0" * length
                x = self.antenna(n) + self.noise(n) * np.float32(10 ** ((KTB + 10 * np.log10(self.rate) + self.nf()) / 20))
                self.sent += n
                self.rest += self.code(x * np.float32(10 ** (-self.full() / 20)))
            out, self.rest = self.rest[:length], self.rest[length:]
            return out


class HackRF(Radio):
    vid, pid, bcd, maker, product, serial = 0x1D50, 0x6089, 0x0104, "Great Scott Gadgets", "HackRF One", "0000000000000000534c4544454d5531"
    block = 2

    def __init__(self, world, state):
        super().__init__(world, state)
        self.lna, self.vga, self.amp, self.mode, self.sent_out = 16, 20, 0, 0, 0
        self.ways = {}

    def front(self):
        """What the front end does at this frequency, with the way and the amplifier that the dock has set: sim/s04_interference.py's sum."""
        s = self.state.read()
        key = round(self.hz / 1e6), bool(s.get("amplifier")), s.get("path")
        if key not in self.ways:
            if str(SIM) not in sys.path:
                sys.path.append(str(SIM))
            from s04_interference import front_end
            hear, way = front_end(key[0], key[1], {"1090": "saw_1090", "highpass": "highpass"}.get(key[2], "straight")), key[2]
            self.ways[key] = hear if way in ("straight", "1090", "highpass") else (hear[0] - 50, hear[1] - 50, hear[2] + 50)      # switches open, or its power off
        return self.ways[key]

    def nf(self):
        """At the antenna jack, from the simulation of the receive chain (sim/results/summary.md)."""
        return self.front()[2]

    def full(self):
        return 10 - self.lna - self.vga - 11 * self.amp - self.front()[1]

    def code(self, x):
        return np.clip(np.round(x.view(np.float32) * 127), -128, 127).astype(np.int8).tobytes()

    def vendor(self, typ, req, value, index, data, length):
        if typ == 0xC0:
            if req == 14:
                return b"\x02"
            if req == 15:
                return b"2023.01.1"
            if req == 18:
                return struct.pack("<6I", 0xA000CB3C, 0x00614F64, *(int(self.serial[i:i + 8], 16) for i in range(0, 32, 8)))
            if req == 19 and index <= 40:
                self.lna = index & ~7
                return b"\x01"
            if req == 20 and index <= 62:
                self.vga = index & ~1
                return b"\x01"
            if req == 21:
                return b"\x01"
        elif typ == 0x40:
            if req == 1 and value < 3:
                self.mode = value
                self.start() if value else self.stop()
            elif req == 16:
                m, h = struct.unpack("<II", data)
                self.hz = m * 1e6 + h
            elif req == 6:
                f, d = struct.unpack("<II", data)
                self.rate = f / d
                if self.on:
                    self.start()
            elif req == 17:
                self.amp = value
            elif req not in (7, 23, 29):
                return None
            return b""
        return None

    def out(self, data):
        """Transmit samples: taken at the pace of the sample clock. Where they go is the front end's business."""
        self.sent_out += len(data)
        time.sleep(len(data) / 2 / self.rate)
        return len(data)


class Airspy(Radio):
    vid, pid, maker, product, serial = 0x03EB, 0x800C, "www.airspy.com", "AIRSPY HF+ Discovery", "AIRSPYHF SN:534C4544454D5532"
    rates = 768000, 384000, 256000, 192000
    block = 4                               # Q first, then I

    def __init__(self, world, state):
        super().__init__(world, state)
        self.rate = self.rates[0]

    def nf(self):
        return 5.0

    def full(self):
        return -40.0

    def code(self, x):
        return np.clip(np.round(x.view(np.float32).reshape(-1, 2)[:, ::-1] * 32767), -32768, 32767).astype("<i2").tobytes()

    def vendor(self, typ, req, value, index, data, length):
        if typ == 0xC0:
            if req == 3:
                return struct.pack("<I", len(self.rates)) if index == 0 else struct.pack("<4I", *self.rates)[:4 * index]
            if req == 14:                   # 0: zero IF for every rate
                return struct.pack("<I", 0) if index == 0 else bytes(index)
            if req == 5:
                return b"\xff" * 256
            if req == 7:
                return struct.pack("<5I", 1, *(int(self.serial.split(":")[1][i:i + 8], 16) for i in (0, 8)), 0, 0)
            if req == 9:
                return b"R3.0.7-CD\0"
            if req == 15:
                return b"\0"
        elif typ == 0x40:
            if req == 1:
                self.start() if value else self.stop()
            elif req == 2:
                self.hz = int.from_bytes(data, "big") * 1e3
            elif req == 4:
                if index >= len(self.rates):
                    return None
                self.rate = self.rates[index]
                if self.on:
                    self.start()
            elif req not in (10, 11, 12, 13):
                return None
            return b""
        return None


XTAL = 28.8e6
REV = bytes(int(f"{i:08b}"[::-1], 2) for i in range(256))


class Tuner(Radio):
    """One of the KrakenSDR's five receivers: an RTL2832U with an R820T2. All five count one crystal, but each starts at its own
    moment and with its own phase, which is what the noise source on the board is there to measure."""
    vid, pid, maker, product = 0x0BDA, 0x2838, "Realtek", "RTL2838UHIDIR"
    block = 2

    def __init__(self, world, state, i, board):
        super().__init__(world, state)
        self.i, self.serial, self.board = i, str(1000 + i), board
        self.demod, self.sys, self.r = {}, {}, bytearray(32)
        self.pointer, self.phase, self.count = 0, 1.0 + 0j, 0

    def nf(self):
        return 6.5                          # after the noise source's switch and the splitter

    def full(self):
        return -60.0

    def code(self, x):
        if self.demod.get((0, 0x19)) == 3:  # the chip's test mode: a counter instead of samples
            last, self.count = self.count, self.count + 2 * len(x)
            return (np.arange(last, self.count) & 255).astype(np.uint8).tobytes()
        return np.clip(np.round(x.view(np.float32) * 127 + 127.4), 0, 255).astype(np.uint8).tobytes()

    def tune(self):
        """The frequency that the registers amount to: synthesizer minus intermediate frequency."""
        div = 2 << (self.r[0x10] >> 5)
        n = 4 * (self.r[0x14] & 63) + (self.r[0x14] >> 6) + 13
        frac = 0 if self.r[0x12] & 8 else (self.r[0x16] << 8 | self.r[0x15]) / 65536
        inter = (self.demod.get((1, 0x19), 0) & 63) << 16 | self.demod.get((1, 0x1A), 0) << 8 | self.demod.get((1, 0x1B), 0)
        inter = -(inter - (1 << 22) if inter >> 21 else inter) * XTAL / (1 << 22)
        hz = 2 * XTAL * (n + frac) / div - inter
        if hz != self.hz:
            self.hz, self.phase = hz, np.exp(2j * np.pi * NOISE.random())

    def resample(self):
        q = [self.demod.get((1, a), 0) for a in range(0x9F, 0xA3)]
        ratio = int.from_bytes(bytes(q), "big") & 0x0FFFFFFC
        if ratio:
            self.rate = XTAL * (1 << 22) / (ratio | (ratio & 0x08000000) << 1)

    def vendor(self, typ, req, value, index, data, length):
        if req or typ not in (0x40, 0xC0):
            return None
        block, write = index >> 8, typ == 0x40
        if block == 0:
            page, addr = index & 15, value >> 8
            if write:
                for k, b in enumerate(data):
                    self.demod[page, addr + k] = b
                if page == 1 and 0x19 <= addr <= 0x1B:
                    self.tune()
                if page == 1 and 0x9F <= addr <= 0xA2:
                    self.resample()
                return b""
            return bytes(self.demod.get((page, addr + k), 0) for k in range(length))
        if block == 6:
            if value != 0x34:
                return STALL                # nobody answers at this address
            if write:
                self.pointer = data[0]
                for k, b in enumerate(data[1:]):
                    self.r[(data[0] + k) % 32] = b
                if len(data) > 1:
                    self.tune()
                return b""
            ids = [0x96, 0, 0x40, 0x07, 0x25] + [0] * 27        # locked; fine tune 2; calibration code 5. Sent with the last bit first
            return bytes(REV[ids[(self.pointer + k) % 32]] for k in range(length))
        if block in (1, 2):
            if write:
                for k, b in enumerate(data):
                    self.sys[block, value + k] = b
                if (block, value) == (1, 0x2148):               # endpoint reset: 0x1002 stops the stream, 0 starts it
                    self.stop() if data[0] else self.start()
                if (block, value) == (2, 0x3001) and self.i == 0:
                    self.board.cal = bool(data[0] & 1)          # GPIO 0 of the first receiver switches the noise source on
                return b""
            return bytes(self.sys.get((block, value + k), 0) for k in range(length))
        return None

    def antenna(self, n):
        first = self.first + self.sent
        if self.board.cal:                                      # the same noise in all five, the antennas cut off
            return np.take(BANK, np.arange(first, first + n) % len(BANK)) * np.complex64(10 ** (-85 / 20) * self.phase)
        w, t = self.world, first / self.rate
        off = {} if abs(self.hz - 446.00625e6) > self.rate / 2 else {"talk": 1}
        if not off:
            return w.air(self.hz, self.rate, first, n) * np.complex64(self.phase)
        # element k of the circle hears the wave earlier the nearer it is to the transmitter
        a = np.radians(w.bearing(t) - w.sled(t)[2] - 72 * self.i)
        early = np.exp(2j * np.pi * self.board.radius * np.cos(a) * self.hz / 299792458)
        return w.talk(self.hz, self.rate, first, n) * np.complex64(self.phase * early)


class Kraken:
    radius = 0.35 * 299792458 / 446e6 / (2 * np.sin(np.pi / 5))      # neighbours 0.35 wavelengths apart
    cal = False

    def __init__(self, world, state):
        self.tuners = [Tuner(world, state, i, self) for i in range(5)]


# ---------------------------------------------------------------- the plug
class Plug:
    """One device on the shim's bus: a socket that exists while the board has power."""

    def __init__(self, radio, path):
        self.radio, self.path, self.up, self.links = radio, str(path), False, []
        self.server = None

    def insert(self):
        Path(self.path).unlink(missing_ok=True)
        self.server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.server.bind(self.path)
        self.server.listen(16)
        self.up = True
        threading.Thread(target=self._accept, args=(self.server,), daemon=True).start()

    def pull(self):
        self.up = False
        Path(self.path).unlink(missing_ok=True)
        for s in [self.server, *self.links]:
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            s.close()
        self.links = []
        self.radio.stop()

    def _accept(self, server):
        while True:
            try:
                s, _ = server.accept()
            except OSError:
                return
            self.links.append(s)
            threading.Thread(target=self._serve, args=(s,), daemon=True).start()

    def _serve(self, s):
        def exactly(n):
            b = b""
            while len(b) < n:
                q = s.recv(n - len(b))
                if not q:
                    raise OSError
                b += q
            return b
        r = self.radio
        try:
            while True:
                op, typ, req, _, value, index, length = struct.unpack("<BBBBHHI", exactly(12))
                if op == DESCRIBE:
                    a = r.device() + b"".join(q.encode()[:63].ljust(64, b"\0") for q in r.strings())
                elif op == CONTROL:
                    data = exactly(length) if not typ & 0x80 and length else b""
                    a = r.control(typ, req, value, index, data, length if typ & 0x80 else 1 << 16)
                    a = length if a == b"" and not typ & 0x80 else a
                elif op == IN:
                    a = r.bulk(length, lambda: not self.up)
                else:
                    a = r.out(exactly(length)) if hasattr(r, "out") else STALL
                s.sendall(struct.pack("<i", a) if isinstance(a, int) else struct.pack("<i", len(a)) + a)
        except OSError:
            pass
        finally:
            s.close()
            if s in self.links:
                self.links.remove(s)


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("what", choices=["hackrf", "airspy", "kraken"])
    p.add_argument("--state", required=True)
    p.add_argument("--usb", required=True)
    p.add_argument("--qemu", help="KrakenSDR: also plug it into the Linux computer, through the sockets of this name with 0 to 4 behind it")
    a = p.parse_args()
    state = Shared(a.state)
    while "start" not in state.read():
        time.sleep(.05)
    w = World(state.last["start"], state.last.get("seed", 7))
    w.bursts
    os.makedirs(a.usb, exist_ok=True)
    if a.what == "kraken":
        from .usbredir import Redir
        k = Kraken(w, state)
        plugs = [Redir(t, f"{a.qemu}{i}") if a.qemu else Plug(t, Path(a.usb) / f"kraken{i}.sock") for i, t in enumerate(k.tuners)]
        name = "KrakenSDR"
    else:
        plugs, name = [Plug({"hackrf": HackRF, "airspy": Airspy}[a.what](w, state), Path(a.usb) / f"{a.what}.sock")], {"hackrf": "HackRF", "airspy": "Airspy HF+"}[a.what]
    was, said = False, None
    while not state.read().get("stop"):
        on = bool(state.last.get("usb", {}).get(name))
        if on != was:
            for q in plugs:
                q.insert() if on else q.pull()
            was = on
        now = [(q.radio.lost, sorted(q.radio.unknown)) for q in plugs]
        if now != said and any(l or u for l, u in now):
            said = now
            print(f"{name}: samples lost {[l for l, _ in now]}, unknown requests {[u for _, u in now]}", file=sys.stderr, flush=True)
        time.sleep(.05)
    for q in plugs:
        if was:
            q.pull()


if __name__ == "__main__":
    main()
