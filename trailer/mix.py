"""Mix the trailer's sound: python trailer/mix.py <folder with the mp3 files> <out.wav>. Needs ffmpeg and NumPy.

The music was made at 120 BPM, so everything is cut on a two-second grid that matches the shots."""
import subprocess
import sys
from pathlib import Path

import numpy as np

SR, LENGTH = 48000, 71.0
src, dst = Path(sys.argv[1]), Path(sys.argv[2])


def load(name, filt=None):
    cmd = ["ffmpeg", "-v", "error", "-i", str(src / f"{name}.mp3"), *(["-af", filt] if filt else []), "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"]
    return np.frombuffer(subprocess.run(cmd, check=True, capture_output=True).stdout, np.float32).reshape(-1, 2).copy()


def db(v):
    return 10 ** (v / 20)


def put(bus, clip, at, gain=0.0, a=0.0, b=None, fade_in=.01, fade_out=.03):
    """Lay clip[a:b] (seconds) on the bus at a time in the film, with short fades."""
    c = clip[int(a * SR):None if b is None else int(b * SR)].copy() * db(gain)
    for n, e in ((int(fade_in * SR), c), (int(fade_out * SR), c[::-1])):
        n = min(n, len(c))
        e[:n] *= np.linspace(0, 1, n)[:, None]
    i = int(at * SR)
    c = c[:len(bus) - i]
    bus[i:i + len(c)] += c


bus = {k: np.zeros((int(LENGTH * SR), 2), np.float32) for k in ("music", "voice", "fx")}
m1 = load("music1")
m2 = load("music2", "asetrate=48000*2^(1/12),aresample=48000,atempo=2^(-1/12)")        # up a semitone, into the first take's key

M = bus["music"]
put(M, m1, 0, -7, 0, 16, fade_out=.05)
put(M, m2, 16, 0, 36.09, 52.09)
put(M, m2, 32, 0, 40.09, 52.09)
put(M, m1, 44, -1, 44.18, 47.9, fade_out=.8)
put(M, m1, 48, 1, 36.1, 44.1)
put(M, m1, 56, 1, 52.1, 66, fade_out=1.0)

F = bus["fx"]
radio, whoosh, impact, click, lock = (load(n) for n in ("radio", "whoosh", "impact", "click", "lock"))
put(F, radio, 0, -4, fade_in=1.5, fade_out=2)
put(F, radio, 12, -7, 2, 6, fade_in=.5, fade_out=.3)
put(F, radio, 52, -13, 6, 10, fade_in=.3, fade_out=.6)
for cut in (22, 24, 26, 28, 30, 32, 36, 40):
    put(F, whoosh, cut - .55, -11)
for t, g in ((8, -6), (16, 0), (56, -4), (64, 0)):
    put(F, impact, t - .03, g, fade_out=.5)
put(F, click, 45 - .113, 4)
put(F, lock, 48.2, -3)

V = bus["voice"]
v1, v2 = load("voice1"), load("voice2")
for clip, a, b, at in ((v1, .05, 3.6, 1.0), (v1, 4.36, 7.1, 5.0), (v1, 7.9, 9.36, 12.9), (v2, .2, 3.1, 17.2), (v2, 3.85, 7.7, 44.05),
                       (v2, 8.3, 9.45, 50.1), (v2, 9.46, 10.5, 52.5), (v2, 10.5, 11.9, 54.0), (v2, 12.2, 14.88, 64.9)):
    put(V, clip, at, 3, a, b, .02, .06)
rng = np.random.default_rng(1)                                     # a large dark hall behind the voice
n = int(1.6 * SR)
ir = rng.normal(0, 1, (n, 2)) * np.exp(-np.arange(n) / SR / .32)[:, None]
size = len(V) + n
wet = np.stack([np.fft.irfft(np.fft.rfft(V[:, k], size) * np.fft.rfft(np.convolve(ir[:, k], np.ones(12) / 12, "same"), size), size)[:len(V)] for k in (0, 1)], 1)
wet *= .16 * np.abs(V).max() / np.abs(wet).max() * 1.6
env = np.abs(V).max(1)
k = int(.18 * SR)
env = np.convolve(np.convolve(env > .02, np.ones(k) / k, "same"), np.ones(k) / k, "same").clip(0, 1)
duck = (1 - (1 - db(-7)) * env)[:, None]
mix = (M * .8 * duck + F * .8 * (1 - .35 * env[:, None]) + (V + wet) * 1.1).astype(np.float32)


def master(gain, *out):
    cmd = ["ffmpeg", "-hide_banner", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", "-", "-af",
           f"highpass=f=28,acompressor=threshold=-16dB:ratio=2:attack=12:release=180,volume={gain}dB,"
           "aresample=192000,alimiter=limit=0.84:attack=3:release=60:level=false,aresample=48000,ebur128=peak=true", *out]
    log = subprocess.run(cmd, input=mix.tobytes(), capture_output=True, check=True).stderr.decode()
    return float(log.rsplit("I:", 1)[1].split()[0])


gain = 0.0
for _ in range(3):                                                 # aim for -14 LUFS, the level video sites play at
    gain += -14 - master(gain, "-f", "null", "-")
print("wrote", dst, f"{master(gain, '-c:a', 'pcm_s16le', str(dst)):.1f} LUFS")
