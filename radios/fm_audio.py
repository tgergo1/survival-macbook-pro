"""FM audio for multimon-ng from an Airspy HF+: complex floats on standard input, 16-bit mono at 22050 Hz on standard output.

    airspyhf_rx -f 144.8 -a 192000 -r stdout | python -m radios.fm_audio 192000 144.8 | multimon-ng -q -a AFSK1200 -A -t raw -

The frequency is only for the app's picture of the band and may be left out."""
import sys

import numpy as np

from .spectrum import Tap


class Demod:
    """Low pass to +-8 kHz, angle between neighbours, low pass to 4 kHz and a new rate. Any block sizes give the same audio."""

    def __init__(self, rate, out=22050, deviation=5000.0):
        self.step = max(round(rate / 48000), 1)
        self.mid = rate / self.step
        self.ratio, self.scale = self.mid / out, self.mid / (2 * np.pi * deviation) * 20000
        low = lambda cut, r, n: np.hamming(n) * np.sinc(2 * cut / r * (np.arange(n) - (n - 1) / 2)) * 2 * cut / r
        self.h1, self.h2 = low(8000, rate, 16 * self.step + 1).astype(np.float32), low(4000, self.mid, 33).astype(np.float32)
        self.x, self.last, self.y = np.zeros(len(self.h1) - 1, np.complex64), 1 + 0j, np.zeros(len(self.h2) - 1, np.float32)
        self.skip, self.at, self.tail = 0, 0.0, np.zeros(1, np.float32)

    def __call__(self, iq):
        x = np.concatenate([self.x, iq])
        self.x = x[-(len(self.h1) - 1):]
        z = np.convolve(x, self.h1, "valid")
        w = z[self.skip::self.step]
        self.skip = (self.skip - len(z)) % self.step
        if not len(w):
            return b""
        a = np.angle(w * np.conj(np.concatenate([[self.last], w[:-1]])))
        self.last = w[-1]
        y = np.concatenate([self.y, a.astype(np.float32)])
        self.y = y[-(len(self.h2) - 1):]
        v = np.concatenate([self.tail, np.convolve(y, self.h2, "valid")])
        t = np.arange(self.at, len(v) - 1, self.ratio)
        self.at = (t[-1] + self.ratio if len(t) else self.at) - (len(v) - 1)
        self.tail = v[-1:]
        return np.clip(np.interp(t, np.arange(len(v)), v) * self.scale, -32768, 32767).astype("<i2").tobytes()


def main():
    d, rest = Demod(float(sys.argv[1])), b""
    tap = Tap("aprs", float(sys.argv[2]), float(sys.argv[1])) if len(sys.argv) > 2 else lambda x: None
    while q := sys.stdin.buffer.read1(1 << 16):
        q = rest + q
        n = len(q) // 8 * 8
        rest = q[n:]
        x = np.frombuffer(q[:n], np.complex64)
        sys.stdout.buffer.write(d(x))
        sys.stdout.buffer.flush()
        tap(x)


if __name__ == "__main__":
    main()
