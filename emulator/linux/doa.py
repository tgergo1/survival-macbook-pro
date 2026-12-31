"""Direction finding with five RTL2832U receivers on one crystal: a stand-in for krakensdr_doa, which the emulation does not run.

It uses the same receivers through the same library (librtlsdr) and does the same steps: switch the board's noise source on,
measure each receiver's delay and phase against the first, switch it off, then MUSIC on the five channels. It serves the same
"Kraken App" line at the same address, calibrates again when the receivers have fallen out of step, and takes its heading from gpsd as krakensdr_doa does: direction of travel, above 2 m/s."""
import argparse
import ctypes as C
import http.server
import json
import socket
import sys
import threading
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "radios"))
import spectrum  # noqa: E402

RATE, N, KEEP = 250000, 1 << 15, 1 << 20
RADIUS = 0.35 / (2 * np.sin(np.pi / 5))                    # wavelengths: neighbours 0.35 apart
EVERY = 30.0                                               # s between calibrations
lib = C.CDLL("librtlsdr.so.2")
CALL = C.CFUNCTYPE(None, C.POINTER(C.c_ubyte), C.c_uint32, C.c_void_p)
lib.rtlsdr_read_async.argtypes = [C.c_void_p, CALL, C.c_void_p, C.c_uint32, C.c_uint32]


class Channel:
    def __init__(self, i, hz):
        self.dev, self.i = C.c_void_p(), i
        n = lib.rtlsdr_get_index_by_serial(str(1000 + i).encode())
        if n < 0 or lib.rtlsdr_open(C.byref(self.dev), C.c_uint32(n)):
            raise OSError(f"receiver {i} is not there")
        lib.rtlsdr_set_sample_rate(self.dev, C.c_uint32(RATE))
        lib.rtlsdr_set_center_freq(self.dev, C.c_uint32(int(hz)))
        lib.rtlsdr_set_tuner_gain_mode(self.dev, 1)
        lib.rtlsdr_set_tuner_gain(self.dev, 402)
        self.ring, self.n, self.ended = np.zeros(KEEP, np.complex64), 0, False
        self.cond = threading.Condition()
        self.cb = CALL(self.take)

    def run(self):
        lib.rtlsdr_reset_buffer(self.dev)
        lib.rtlsdr_read_async(self.dev, self.cb, None, 8, 32768)
        self.ended = True

    def take(self, p, n, _):
        x = np.ctypeslib.as_array(p, (n,)).astype(np.float32) - 127.4
        x = x[::2] + 1j * x[1::2]
        i = (self.n + np.arange(len(x))) % KEEP
        with self.cond:
            self.ring[i] = x
            self.n += len(x)

    def get(self, first, n):
        with self.cond:
            if first + KEEP < self.n or first < 0:
                raise LookupError("too old")
            return self.ring[(first + np.arange(n)) % KEEP] if first + n <= self.n else None


class Array:
    def __init__(self, hz):
        self.hz, self.ch = hz, [Channel(i, hz) for i in range(5)]
        for c in self.ch:
            threading.Thread(target=c.run, daemon=True).start()
        self.lag, self.fix, self.at = [0] * 5, np.ones(5, complex), -1e9

    def alive(self):
        if any(c.ended for c in self.ch):
            raise OSError("a receiver is gone")

    def collect(self, firsts, n):
        t = time.time()
        while True:
            self.alive()
            x = [c.get(f, n) for c, f in zip(self.ch, firsts)]
            if all(q is not None for q in x):
                return np.array(x)
            if time.time() - t > 10:
                raise OSError("the receivers have stopped")
            time.sleep(.02)


def music(x):
    """x: 5 channels. Angle clockwise from the front, confidence, and the spectrum over 360 degrees."""
    r = x @ x.conj().T / x.shape[1]
    _, v = np.linalg.eigh(r)
    a = np.radians(np.arange(360.0))
    s = np.exp(2j * np.pi * RADIUS * np.cos(a[None] - np.radians(72 * np.arange(5))[:, None]))
    p = 1 / np.maximum(np.sum(np.abs(v[:, :4].conj().T @ s) ** 2, 0), 1e-9)
    return int(np.argmax(p)), float(p.max() / p.mean()), p / p.max()


class Heading(threading.Thread):
    """gpsd's direction of travel, position and time."""

    def __init__(self):
        super().__init__(daemon=True)
        self.heading, self.lat, self.lon = 0.0, 0.0, 0.0
        self.start()

    def run(self):
        while True:
            try:
                with socket.create_connection(("127.0.0.1", 2947), 5) as s:
                    s.sendall(b'?WATCH={"enable":true,"json":true}\n')
                    for line in s.makefile():
                        j = json.loads(line)
                        if j.get("class") == "TPV":
                            if j.get("mode", 0) < 2:
                                self.heading = 0.0
                            else:
                                self.lat, self.lon = j.get("lat", 0.0), j.get("lon", 0.0)
                                if j.get("speed", 0) > 2:
                                    self.heading = j.get("track", 0.0)
            except (OSError, ValueError):
                pass
            time.sleep(1)


PAGE = {"text": b"", "samples": None, "spectrum": b"{}"}


def picture():
    """Worked out only when asked for, and once for each piece of samples: this processor has little to spare."""
    new, PAGE["samples"] = PAGE["samples"], None
    if new:
        band = spectrum.Sum()
        band.add((new[1] / 128).astype(np.complex64))
        PAGE["spectrum"] = spectrum.as_json(new[0], RATE, band.take()).encode()
    return PAGE["spectrum"]


class Web(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        b = picture() if self.path == "/spectrum.json" else b'{"problem":null,"lid":null}' if self.path == "/sled.json" else PAGE["text"]
        self.send_response(200)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def log_message(self, *a):
        pass


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--mhz", type=float, required=True)
    a = p.parse_args()
    hz = a.mhz * 1e6
    web = http.server.ThreadingHTTPServer(("0.0.0.0", 8081), Web)
    threading.Thread(target=web.serve_forever, daemon=True).start()
    gps, arr = Heading(), Array(hz - 25e3)                 # beside the middle, where the receiver has its own spike
    win = np.hanning(N)
    f = np.fft.fftfreq(N, 1 / RATE)
    keep = np.abs(f - 25e3) < 6e3
    while True:
        if time.time() - arr.at > EVERY:
            ok = calibrate(arr)
            print("calibrated" if ok else "calibration failed", "delays", arr.lag, "phases", np.round(np.degrees(np.angle(arr.fix))), flush=True)
            if not ok:
                arr.at = -1e9
                continue
        first = arr.ch[0].n - N // 2
        t = time.time()
        x = arr.collect([first + q for q in arr.lag], N)
        PAGE["samples"] = (hz - 25e3) / 1e6, x[0]
        s = (np.fft.fft(x * win) / N)[:, keep] * arr.fix[:, None]
        rest = np.median(np.abs(np.fft.fft(x[0] * win) / N) ** 2) * keep.sum()
        db = 10 * np.log10(np.sum(np.abs(s[0]) ** 2) / rest)
        if db > 10:                                        # squelch
            deg, conf, spec = music(s)
            if conf < 5:                                   # one receiver lost samples, so the five no longer fit together
                print("out of step, calibrating again", flush=True)
                arr.at = -1e9
                continue
            ms = int((t + N / RATE / 2) * 1000)
            PAGE["text"] = (f"{ms}, {deg}, {conf:.2f}, {db - 90:.1f}, {int(hz)}, UCA, {int(N / RATE * 1000)}, sled, {gps.lat}, {gps.lon}, {gps.heading}, {gps.heading}, GPS, R, R, R, R, "
                            + ", ".join(f"{q:.2f}" for q in spec) + "\n").encode()
            print(deg, round(conf, 1), round(db), gps.heading, flush=True)
        time.sleep(.6)


def calibrate(arr):
    """Noise source on, delay from the peak of the correlation with the first receiver, phase from its angle, noise source off."""
    m = 1 << 17
    lib.rtlsdr_set_bias_tee(arr.ch[0].dev, 1)
    time.sleep(1.0)                                        # let the samples from before run out
    marks = [c.n for c in arr.ch]
    try:
        x = arr.collect(marks, m)
    finally:
        lib.rtlsdr_set_bias_tee(arr.ch[0].dev, 0)
    f, good = np.fft.fft(x, 2 * m), True
    for i in range(5):
        r = np.fft.ifft(f[i] * np.conj(f[0]))
        k = int(np.argmax(np.abs(r)))
        good &= bool(np.abs(r[k]) > 20 * np.median(np.abs(r)))
        # sample marks[i] + n + k of receiver i is the same moment as sample marks[0] + n of the first
        arr.lag[i] = marks[i] - marks[0] + (k - 2 * m if k > m else k)
        arr.fix[i] = np.exp(-1j * np.angle(r[k]))
    arr.at = time.time()
    time.sleep(1.0)
    return good


if __name__ == "__main__":
    main()
