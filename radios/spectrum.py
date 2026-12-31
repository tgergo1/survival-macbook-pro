"""What a receiver hears, as a picture: the radio programs pass their samples through a Tap, and the app draws what it says.

A Tap turns every sample into 512 levels across the band and, four times a second, sends the average and the highest of each to a
local socket whose path is in $SLED_SPECTRUM. Without that, or with nobody listening, it does nothing: receiving never waits for it.

One message: a JSON line {"band", "mhz", "rate"}, then 512 bytes average and 512 bytes highest level, from low to high frequency.
A byte b stands for (b - 255) / 2 dB below full scale. The scale is the receiver's own, not dBm."""
import base64
import json
import os
import socket
import time

import numpy as np

N = 512
WINDOW = np.hanning(N).astype(np.float32)
SCALE = float(WINDOW.sum()) ** 2
EVERY = 0.25                                        # s


def levels(p):
    """Power, 1.0 for a tone at full scale, as bytes in half decibels."""
    return np.clip(np.round(255 + 20 * np.log10(np.maximum(np.fft.fftshift(p), 1e-13))), 0, 255).astype(np.uint8).tobytes()


class Sum:
    """Average and highest level per frequency of all samples since the last take()."""

    def __init__(self):
        self.rest = np.zeros(0, np.complex64)
        self.clear()

    def clear(self):
        self.total, self.top, self.n = np.zeros(N), np.zeros(N), 0

    def add(self, x):
        if len(self.rest):
            x = np.concatenate([self.rest, x])
        n = len(x) // N * N
        self.rest = x[n:].copy()
        if n:
            f = np.fft.fft(x[:n].reshape(-1, N) * WINDOW, axis=1)
            p = (f.real ** 2 + f.imag ** 2) / SCALE
            self.total += p.sum(0)
            self.top = np.maximum(self.top, p.max(0))
            self.n += len(p)

    def take(self):
        """(average, highest) as bytes, or None if there was nothing."""
        if not self.n:
            return None
        out = levels(self.total / self.n), levels(self.top)
        self.clear()
        return out


def eight_bit(q):
    """Signed bytes, I and Q in turn, as the HackRF gives them."""
    return (np.frombuffer(q[:len(q) // 2 * 2], np.int8).astype(np.float32) / 128).view(np.complex64)


class Tap:
    def __init__(self, band, mhz, rate, convert=None):
        self.path, self.convert = os.environ.get("SLED_SPECTRUM"), convert
        self.head = json.dumps(dict(band=band, mhz=mhz, rate=rate)).encode() + b"\n"
        self.sum, self.at = Sum(), time.monotonic()
        if self.path:
            self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
            self.sock.setblocking(False)

    def __call__(self, x):
        if not self.path:
            return
        self.sum.add(self.convert(x) if self.convert else x)
        if (now := time.monotonic()) - self.at >= EVERY and (got := self.sum.take()):
            self.at = now
            try:
                self.sock.sendto(self.head + got[0] + got[1], self.path)
            except OSError:                         # nobody listens, or not fast enough
                pass


def as_json(mhz, rate, got):
    """The same message for a receiver on another computer, fetched over HTTP."""
    return json.dumps(dict(time=time.time(), mhz=mhz, rate=rate, average=base64.b64encode(got[0]).decode(), highest=base64.b64encode(got[1]).decode()))
