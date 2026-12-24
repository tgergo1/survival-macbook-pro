"""Cut the rendered frames, titles and sound into the trailer.

usage: python trailer/edit.py <frames dir> <mix.wav> <out.mp4> [--stills t,t,...]
Frames that were not rendered (see HALF in shots.py) are filled in from their neighbours with optical flow.
--stills writes <out>_<t>.jpg for those times instead of the film. Needs ffmpeg, OpenCV, Pillow and NumPy."""
import math
import subprocess
import sys
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

FPS, W, H, FULL = 24, 1920, 804, 1080
FONT = "/usr/share/fonts/opentype/inter/InterDisplay-%s.otf"
CUT = [("sma", 0, 4), ("edge", 4, 4), ("open", 8, 4), ("screen", 12, 4), ("explode", 16, 6), ("kraken", 22, 2), ("hackrf", 24, 2), ("airspy", 26, 2),
       ("flipper", 28, 2), ("linux", 30, 2), ("wiring", 32, 4), ("cooling", 36, 4), ("blade", 40, 4), ("silence", 44, 4), ("assemble", 48, 4), ("map", 52, 4), ("hero", 56, 8)]
END = 71
EXPOSE = {"wiring": .86}          # bright shots, held back a little
# start, end, x, y of the first line's middle, anchor, [(text, size, weight, letter spacing, colour)]
WHITE, SOFT, BLUE = (255, 255, 255), (196, 204, 216), (120, 200, 255)


def two(big, small, size=64):
    return [*((line, size, "SemiBold", 2, WHITE) for line in big.split("\n")), (small, 32, "Medium", .5, (224, 230, 240))]


L, B = 104, 634
TITLES = [
    (1.0, 3.7, W / 2, 700, "m", [("THE AIR AROUND YOU IS FULL OF SIGNALS", 38, "Medium", 9, WHITE)]),
    (5.0, 7.7, W / 2, 700, "m", [("MOST MACHINES NEVER HEAR THEM", 38, "Medium", 9, WHITE)]),
    (12.9, 15.5, W / 2, 402, "m", [("THIS ONE LISTENS", 84, "Bold", 12, WHITE)]),
    (17.2, 21.8, L, 330, "l", [("NINE RADIOS.", 104, "Bold", 0, WHITE), ("ONE SLED.", 104, "Bold", 0, BLUE)]),
    (22.1, 23.95, L, B, "l", two("KrakenSDR", "Five receivers in step, to find where a signal comes from")),
    (24.1, 25.95, L, B, "l", two("HackRF Pro", "Wide-band radio with its own filters and amplifier")),
    (26.1, 27.95, L, B - 74, "l", two("Airspy HF+\nProxmark3", "Shortwave listening and RFID")),
    (28.1, 29.95, L, B - 74, "l", two("Flipper Zero circuits,\nWi-Fi, LoRa, BLE", "From remote controls to mesh networks", 56)),
    (30.1, 31.95, L, B - 74, "l", two("LTE and GNSS.\nA Linux computer.", "For the software macOS cannot run")),
    (32.3, 35.8, L, B, "l", two("33 cables", "Every one planned from end to end")),
    (36.3, 39.8, L, B, "l", two("Six heat pipes. Three blowers.", "The heat leaves at the front, the rear and the right")),
    (40.4, 43.8, L, 120, "l", two("Five antennas\nin one blade", "It folds flat when you travel")),
    (45.2, 47.8, L, B, "l", two("Radio silence", "One switch cuts every transmitter in the sled")),
    (50.1, 51.9, W - L, B, "r", two("One cable", "Powers the sled and charges the Mac")),
    (52.4, 55.8, L, B, "l", two("One map", "Everything the radios hear, on one timeline")),
    (64.15, 70.4, W / 2, 350, "m", [("SURVIVAL MACBOOK PRO", 104, "Bold", 7, WHITE)]),
    (65.6, 70.4, W / 2, 470, "m", [("The listening sled under your Mac", 36, "Regular", 1, SOFT)]),
    (66.6, 70.4, W / 2, 716, "m", [("Concept design, not yet built. Screens show simulated data. Independent project, not affiliated with Apple.", 22, "Regular", .3, (140, 148, 160))]),
]
FLASH = {8: .25, 16: .9, 48: .35, 56: .45, 64: 1.0}


@lru_cache(None)
def title(k):
    """The title as a straight RGB picture and its alpha, with a soft dark halo so it reads on bright parts."""
    _, _, x, y, anchor, lines = TITLES[k]
    im = Image.new("RGBA", (W, H))
    d = ImageDraw.Draw(im)
    for text, size, weight, space, color in lines:
        f = ImageFont.truetype(FONT % weight, size)
        width = sum(d.textlength(c, font=f) + space for c in text) - space if space >= 2 else d.textlength(text, font=f)
        px = x - (width / 2 if anchor == "m" else width if anchor == "r" else 0)
        if space >= 2:                                    # letter spacing, drawn letter by letter
            for c in text:
                d.text((px, y), c, font=f, fill=(*color, 255), anchor="lm")
                px += d.textlength(c, font=f) + space
        else:
            d.text((px, y), text, font=f, fill=(*color, 255), anchor="lm")
        y += size * .62 + 38 if size < 100 else size * 1.06
    a = np.asarray(im)
    alpha = a[..., 3]
    small = cv2.resize(alpha, (W // 4, H // 4), interpolation=cv2.INTER_AREA)
    halo = np.clip(cv2.GaussianBlur(small, (0, 0), 16).astype(np.float32) * 3.0 + cv2.GaussianBlur(small, (0, 0), 3) * .9, 0, 190).astype(np.uint8)
    return a[..., :3].copy(), alpha, cv2.resize(halo, (W, H), interpolation=cv2.INTER_LINEAR)


def shifted(a, dx):
    return cv2.warpAffine(a, np.float32([[1, 0, dx], [0, 1, 0]]), (W, H)) if abs(dx) > .05 else a


def scale(img, mask):
    """img * mask / 255 for uint8 pictures."""
    return cv2.multiply(img, cv2.merge([mask] * 3), scale=1 / 255)


def add_titles(img, t):
    for k, (a, b, *_) in enumerate(TITLES):
        if a <= t < b:
            u = min(1, (t - a) / .45)
            v = min(1, (b - t) / .3)
            o = (1 - (1 - u) ** 3) * v
            rgb, alpha, halo = title(k)
            dx = -26 * (1 - u) ** 3 + 5 * (t - a) / (b - a)
            if TITLES[k][4] == "r":
                dx = -dx
            if TITLES[k][4] == "m":
                dx = 0
            al = cv2.convertScaleAbs(shifted(alpha, dx), alpha=o)
            img = scale(img, 255 - cv2.convertScaleAbs(halo, alpha=o))
            img = cv2.add(scale(img, 255 - al), scale(shifted(rgb, dx), al))
    return img


class Shot:
    def __init__(self, folder, name, seconds):
        self.dir, self.name, self.n = Path(folder), name, seconds * FPS
        self.flow = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)

    def path(self, k):
        return self.dir / f"{self.name}_{k:04d}.png"

    @lru_cache(3)
    def read(self, k):
        im = cv2.imread(str(self.path(k)))
        if im is None:
            raise SystemExit(f"missing or broken frame: {self.path(k)}")
        return cv2.cvtColor(im, cv2.COLOR_BGR2RGB)

    def frame(self, k):
        if self.path(k).exists():
            im = self.read(k)
        else:
            im = self.between(self.read(k - 1), self.read(k + 1))
        return cv2.resize(im, (W, H), interpolation=cv2.INTER_CUBIC) if im.shape[1] != W else im

    def between(self, a, b):
        ga, gb = (cv2.cvtColor(x, cv2.COLOR_RGB2GRAY) for x in (a, b))
        h, w = ga.shape
        f, g = self.flow.calc(ga, gb, None), self.flow.calc(gb, ga, None)
        gx, gy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
        wa = cv2.remap(a, gx - f[..., 0] / 2, gy - f[..., 1] / 2, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        wb = cv2.remap(b, gx - g[..., 0] / 2, gy - g[..., 1] / 2, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        return cv2.addWeighted(wa, .5, wb, .5, 0)


yy, xx = np.mgrid[0:H, 0:W]
VIGNETTE = (255 * (1 - .42 * np.clip(((xx - W / 2) / (W * .56)) ** 2 + ((yy - H / 2) / (H * .72)) ** 2 - .25, 0, 1))).astype(np.uint8)
_r = np.random.default_rng(3)
GRAIN = [cv2.GaussianBlur(_r.normal(0, 7.5, (H + 64, W + 64)).astype(np.float32), (0, 0), .7) for _ in range(2)]
GRAIN = [(np.clip(g, 0, 255).astype(np.uint8), np.clip(-g, 0, 255).astype(np.uint8)) for g in GRAIN]


def grade(img):
    small = cv2.resize(img, (W // 4, H // 4), interpolation=cv2.INTER_AREA)
    hot = cv2.subtract(small, (140, 140, 140, 0))                                  # glow around the brightest parts
    glow = cv2.addWeighted(cv2.GaussianBlur(hot, (0, 0), 5), .26, cv2.GaussianBlur(hot, (0, 0), 24), .3, 0)
    img = cv2.add(img, cv2.resize(glow, (W, H), interpolation=cv2.INTER_LINEAR))
    return scale(img, VIGNETTE)


def film(t, shots):
    k = int(round(t * FPS))
    img = np.zeros((H, W, 3), np.uint8)
    for name, start, length in CUT:
        if start * FPS <= k < (start + length) * FPS:
            img = shots[name].frame(k - start * FPS)
            if name in EXPOSE:
                img = cv2.convertScaleAbs(img, alpha=EXPOSE[name])
            img = grade(img)
    if t < .8:
        img = cv2.convertScaleAbs(img, alpha=t / .8)
    if 15.5 <= t < 16:                                                             # one breath of black before the drop
        img = cv2.convertScaleAbs(img, alpha=max(0, 1 - (t - 15.5) / .12))
    for at, s in FLASH.items():
        if 0 <= t - at < .6:
            v = s * math.exp(-(t - at) * 9)
            img = cv2.addWeighted(img, 1 - .5 * v, np.full_like(img, (225, 238, 255)), .8 * v, 0)
    img = add_titles(img, t)
    if t > END - .6:
        img = cv2.convertScaleAbs(img, alpha=max(0, (END - t) / .6))
    p, m = GRAIN[k % 2]
    oy, ox = (k * 37) % 64, (k * 53) % 64
    p, m = (cv2.merge([g[oy:oy + H, ox:ox + W]] * 3) for g in (p, m))
    img = cv2.subtract(cv2.add(img, cv2.multiply(p, img, scale=1 / 200)), cv2.multiply(m, img, scale=1 / 200))
    out = np.zeros((FULL, W, 3), np.uint8)
    out[(FULL - H) // 2:(FULL + H) // 2] = img
    return out


def main():
    folder, sound, out = sys.argv[1:4]
    shots = {n: Shot(folder, n, s) for n, _, s in CUT}
    if "--stills" in sys.argv:
        for t in sys.argv[sys.argv.index("--stills") + 1].split(","):
            Image.fromarray(film(float(t), shots)).save(f"{out}_{float(t):05.1f}.jpg", quality=92)
        return
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{FULL}", "-r", str(FPS), "-i", "-", "-i", sound,
                            "-vf", "scale=out_color_matrix=bt709:out_range=tv", "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p",
                            "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-c:a", "aac", "-b:a", "256k", "-t", str(END),
                            "-movflags", "+faststart", out], stdin=subprocess.PIPE)
    for k in range(END * FPS):
        enc.stdin.write(film(k / FPS, shots).tobytes())
    enc.stdin.close()
    if enc.wait():
        raise SystemExit("ffmpeg failed")
    print("wrote", out)


main()
