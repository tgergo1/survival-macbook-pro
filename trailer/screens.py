"""Animated contents of the Mac's display for the trailer: a receiver session and a map. Both are invented screens."""
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from textures import display, font, inferno  # noqa: E402

W, H = 1728, 1117                       # half of the panel's own resolution
ACC, TXT, DIM = (88, 196, 255), (222, 228, 238), (126, 136, 152)
L, R, T = 18, 1235, 55
SX, SY0, SY1 = L + 50, T + 80, T + 380
N = R - L - 65
WY0, WY1 = SY1 + 28, 1084
CX, CY, RR = (1253 + W - 18) / 2, 280, 160
CARRIERS = [(-8.1, 38, .05, 1), (-6.4, 22, .16, 1), (-4.9, 46, .03, 0), (-3.2, 30, .35, 1), (-1.05, 26, .04, 0), (0, 58, .06, 1), (.62, 30, .05, 0),
            (2.4, 40, .8, 1), (4.6, 28, .05, 0), (5.3, 44, .04, 1), (7.2, 24, .22, 1), (8.7, 33, .05, 0)]
XS = np.linspace(-10, 10, N)
FLOOR = -98 + 3 * np.cos(XS / 10 * 1.3) + 1.5 * np.sin(XS * .7)
ROWS_PER_S = 60


def psd(on):
    p = 10 ** (FLOOR / 10)
    for (c, a, w, _), g in zip(CARRIERS, on):
        shape = 1 / (1 + ((XS - c) / w) ** 6) if w > .1 else np.exp(-((XS - c) / w) ** 2) + .003 / (1 + ((XS - c) / w) ** 2)
        p = p + g * 10 ** ((-98 + a) / 10) * shape
    return 10 * np.log10(p)


class Receiver:
    def __init__(self, seconds=20):
        self.base = display().resize((W, H), Image.LANCZOS)
        d = ImageDraw.Draw(self.base)
        d.rectangle((SX - 1, SY0, R - 14, SY1), fill=(17, 20, 27))
        for k in range(8):
            y = SY1 - (k * 10 + 4) / 76 * (SY1 - SY0)
            d.line((SX, y, R - 15, y), fill=(32, 38, 48))
        for k in range(11):
            d.line((SX + N * k / 10, SY0, SX + N * k / 10, SY1), fill=(32, 38, 48))
        d.rectangle((1258, 90, W - 24, 474), fill=(17, 20, 27))
        for q in (1, .75, .5, .25):
            d.ellipse((CX - RR * q, CY - RR * q, CX + RR * q, CY + RR * q), outline=(44, 52, 66))
        for a in range(0, 360, 10):
            t, q = math.radians(a - 90), .93 if a % 30 == 0 else .965
            d.line((CX + RR * q * math.cos(t), CY + RR * q * math.sin(t), CX + RR * math.cos(t), CY + RR * math.sin(t)), fill=DIM)
            if a % 90 == 0:
                d.text((CX + RR * 1.1 * math.cos(t), CY + RR * 1.1 * math.sin(t)), "NESW"[a // 90], font=font("ui", 15), fill=DIM, anchor="mm")
        d.rectangle((1640, 62, W - 30, 92), fill=(17, 20, 27))
        rng = np.random.default_rng(16)
        h = (WY1 - WY0) // 2
        n = h + int(seconds * ROWS_PER_S)
        rows, state = np.zeros((n, N), np.float32), [rng.random() < .6 for _ in CARRIERS]
        for r in range(n):
            for k, c in enumerate(CARRIERS):
                if c[3] and rng.random() < .03:
                    state[k] = not state[k]
            rows[r] = psd([1. if (s or not c[3]) else 0. for s, c in zip(state, CARRIERS)])
        self.clean = rows
        self.wf = inferno((rows + rng.normal(0, 2.4, rows.shape) + 103) / 52).astype(np.uint8)
        self.h, self.n = h, n

    def frame(self, t):
        im = self.base.copy()
        head = min(self.n - 1, self.h + int(t * ROWS_PER_S))
        im.paste(Image.fromarray(self.wf[head - self.h + 1:head + 1][::-1]).resize((N, self.h * 2), Image.BILINEAR), (SX, WY0))
        now = self.clean[max(0, head - 5):head + 1].mean(0) + np.random.default_rng(head).normal(0, 1.1, N)
        ys = np.clip(SY1 - (now + 104) / 76 * (SY1 - SY0), SY0, SY1)
        lay = Image.new("RGBA", (W, H))
        d = ImageDraw.Draw(lay)
        pts = [(SX + k, float(y)) for k, y in enumerate(ys)]
        d.polygon([(SX, SY1), *pts, (SX + N, SY1)], fill=(60, 150, 230, 80))
        d.line(pts, fill=(130, 212, 255, 255), width=2)
        b = 57 + 9 * math.sin(t * 1.3) + 3 * math.sin(t * 5.1)
        lobe = []
        for a in range(0, 361, 2):
            g = .12 + .82 * math.exp(-((((a - b + 180) % 360) - 180) / 13) ** 2) + .2 * math.exp(-((((a - 221 + 180) % 360) - 180) / 20) ** 2) + .03 * math.sin(a * .3 + t * 4)
            q = math.radians(a - 90)
            lobe.append((CX + RR * g * math.cos(q), CY + RR * g * math.sin(q)))
        d.polygon(lobe, fill=(88, 196, 255, 80))
        d.line(lobe, fill=(*ACC, 255), width=2)
        d.text((W - 38, 78), f"{b:03.0f}°", font=font("ui", 29), fill=(*ACC, 255), anchor="rm")
        im.paste(lay, (0, 0), lay)
        return im


class Map:
    """Everything the radios hear on one map, over one timeline."""
    KINDS = [("Aircraft", (88, 196, 255)), ("Direction finding", (255, 150, 80)), ("LoRa mesh", (170, 130, 255)), ("Wi-Fi", (80, 215, 140)),
             ("Bluetooth", (110, 150, 255)), ("Cell towers", (240, 205, 90)), ("Radio sensors", (240, 110, 140)), ("RFID tags", (200, 206, 216))]

    def __init__(self):
        rng = np.random.default_rng(4)
        self.cx, self.cy = 760, 440
        self.dots = [(k, *(np.array([self.cx, self.cy]) + r * np.array([math.cos(a), math.sin(a)]) * (1.5, 1)), t0)
                     for k in (2, 3, 4, 5, 6, 7) for _ in range(7) for r, a, t0 in [(rng.uniform(60, 330), rng.uniform(0, 6.3), rng.uniform(.1, 2.6))]]
        self.planes = [(rng.uniform(80, 1400), rng.uniform(90, 760), rng.uniform(0, 6.3), rng.uniform(26, 50)) for _ in range(9)]
        self.ticks = [[(x, h) for x, h in zip(np.sort(rng.random(n)), rng.uniform(.3, 1, n))] for n in (90, 26, 40, 70, 80, 22, 34, 12)]
        self.roads = [np.cumsum(np.vstack([[rng.uniform(0, W), rng.uniform(60, 800)], np.cumsum(rng.normal(0, 7, (60, 2)), 0) * .35 + rng.normal(0, 22, 2)]), 0) for _ in range(26)]

    def frame(self, t):
        im = Image.new("RGB", (W, H), (9, 12, 18))
        d = ImageDraw.Draw(im, "RGBA")
        for r in self.roads:
            d.line([tuple(p) for p in r], fill=(40, 52, 70, 255), width=2)
        for q in range(1, 6):
            d.ellipse((self.cx - q * 130, self.cy - q * 88, self.cx + q * 130, self.cy + q * 88), outline=(50, 70, 95, 150))
        sweep = (t * 95) % 360
        for k in range(36):
            d.pieslice((self.cx - 650, self.cy - 440, self.cx + 650, self.cy + 440), sweep - k - 1, sweep - k, fill=(60, 150, 230, int(52 * (1 - k / 36))))
        for x, y, a, v in self.planes:
            px, py = x + math.cos(a) * v * t, y + math.sin(a) * v * t * .7
            d.line((px - math.cos(a) * 90, py - math.sin(a) * 63, px, py), fill=(88, 196, 255, 130), width=2)
            c, s = math.cos(a), math.sin(a)
            d.polygon([(px + 13 * c, py + 13 * s), (px - 8 * c - 7 * s, py - 8 * s + 7 * c), (px - 8 * c + 7 * s, py - 8 * s - 7 * c)], fill=(88, 196, 255, 255))
        for k, x, y, t0 in self.dots:
            if t < t0:
                continue
            c, e = self.KINDS[k][1], t - t0
            ring = 7 + 40 * min(1, e / .7)
            d.ellipse((x - ring, y - ring, x + ring, y + ring), outline=(*c, int(200 * max(0, 1 - e / .7))), width=2)
            d.ellipse((x - 7, y - 7, x + 7, y + 7), fill=(*c, 255))
        tx, ty = 985, 250                                 # three bearings, taken along the sled's path, meet at the transmitter
        for k, (sx, sy) in enumerate(((330, 330), (1010, 690), (self.cx, self.cy))):
            g = min(1.0, max(0.0, (t - .5 * k) / .5))
            b, far = math.degrees(math.atan2(ty - sy, tx - sx)), math.hypot(tx - sx, ty - sy) * 1.12 * g
            for w, al in ((3, 38), (.7, 150)):
                d.pieslice((sx - far, sy - far, sx + far, sy + far), b - w, b + w, fill=(255, 150, 80, al))
            d.ellipse((sx - 6, sy - 6, sx + 6, sy + 6), fill=(255, 255, 255, 160))
        if t > 1.5:
            q = 16 + 5 * math.sin(t * 7)
            d.ellipse((tx - q, ty - q, tx + q, ty + q), outline=(255, 170, 100, 255), width=3)
            d.ellipse((tx - 5, ty - 5, tx + 5, ty + 5), fill=(255, 190, 130, 255))
        d.ellipse((self.cx - 13, self.cy - 13, self.cx + 13, self.cy + 13), fill=(255, 255, 255, 255))
        d.rectangle((0, 0, W, 37), fill=(20, 22, 29))
        d.text((30, 18), "Radio timeline", font=font("medium", 18), fill=TXT, anchor="lm")
        d.text((W - 30, 18), "Simulated data", font=font("ui", 18), fill=DIM, anchor="rm")
        d.rectangle((0, 812, W, H), fill=(14, 17, 24))
        for k, (name, c) in enumerate(self.KINDS):
            y = 838 + k * 34
            d.text((30, y), name, font=font("ui", 18), fill=TXT, anchor="lm")
            d.line((220, y + 13, W - 30, y + 13), fill=(34, 40, 52))
            for x, h in self.ticks[k]:
                if x < .15 + t / 4.5:
                    d.rectangle((220 + x * 1470, y + 13 - 22 * h, 224 + x * 1470, y + 13), fill=c)
        return im


if __name__ == "__main__":
    out = Path(sys.argv[1])
    Receiver().frame(3.0).save(out / "rx.png")
    Map().frame(2.5).save(out / "map.png")
