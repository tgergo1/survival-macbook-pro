"""Draw the image textures of the model: keyboard legends, the Mac's display, circuit boards.

Everything is drawn here from the numbers in sled_config.py, so no third-party artwork is stored in the
repo. Needs Pillow and NumPy. Files go to build/textures and are packed into the .blend.
"""
import math
import random
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "build/textures"
FONTS = {      # first match wins: Inter is close to the Mac's own typeface
    "ui": ["/usr/share/fonts/opentype/inter/Inter-Regular.otf", "/System/Library/Fonts/SFNS.ttf", "/System/Library/Fonts/Helvetica.ttc", "DejaVuSans.ttf"],
    "medium": ["/usr/share/fonts/opentype/inter/Inter-Medium.otf", "/System/Library/Fonts/SFNS.ttf", "/System/Library/Fonts/Helvetica.ttc", "DejaVuSans-Bold.ttf"],
    "mono": ["/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", "/System/Library/Fonts/Menlo.ttc", "DejaVuSansMono.ttf"],
    "symbol": ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/System/Library/Fonts/Apple Symbols.ttf", "DejaVuSans.ttf"],
}


def font(kind, px):
    for f in FONTS[kind]:
        try:
            return ImageFont.truetype(f, max(4, int(round(px))))
        except OSError:
            continue
    raise SystemExit(f"no font found for {kind}: add one to FONTS in textures.py")


# ------------------------------------------------------------------ MacBook keyboard (ANSI, 78 keys)
def keyboard(kb):
    """Every key as (x0, y0, x1, y1, legend) in mm from the well's front-left corner, y towards the hinge."""
    u, v, gap = kb["pitch"], kb["row"], kb["gap"]
    rows = [
        [("fn", 1), ("control", 1), ("option", 1), ("command", 1.25), ("", 5), ("command_r", 1.25), ("option_r", 1), ("arrows", 3)],
        [("shift", 2.25), *[(c, 1) for c in "ZXCVBNM"], ("<|,", 1), (">|.", 1), ("?|/", 1), ("shift_r", 2.25)],
        [("caps lock", 1.75), *[(c, 1) for c in "ASDFGHJKL"], (":|;", 1), ("\"|'", 1), ("return", 1.75)],
        [("tab", 1.5), *[(c, 1) for c in "QWERTYUIOP"], ("{|[", 1), ("}|]", 1), ("||\\", 1)],
        [("~|`", 1), *[(a + "|" + b, 1) for a, b in zip("!@#$%^&*()_+", "1234567890-=")], ("delete", 1.5)],
        [("esc", 1.5), *[(f"F{k}", 1) for k in range(1, 13)], ("touchid", 1)],
    ]
    keys = []
    for r, row in enumerate(rows):
        x = 0.0
        y0, y1 = r * v + gap / 2, (r + 1) * v - gap / 2
        for name, w in row:
            if name == "arrows":
                h = (y1 - y0 - 0.6) / 2
                for k, (n, a, b) in enumerate((("left", 0, h), ("down", 0, h), ("up", h + 0.6, 2 * h + 0.6), ("right", 0, h))):
                    cx = x + (0, 1, 1, 2)[k] * u
                    keys.append((cx + gap / 2, y0 + a, cx + u - gap / 2, y0 + b, n))
            else:
                keys.append((x + gap / 2, y0, x + w * u - gap / 2, y1, name))
            x += w * u
        assert abs(x - kb["units"] * u) < 1e-6, f"keyboard row {r} is {x / u} keys wide"
    assert len(keys) == 78, f"{len(keys)} keys, Apple lists 78 for the ANSI layout"
    return keys


SYM = {"control": "⌃", "option": "⌥", "command": "⌘", "option_r": "⌥", "command_r": "⌘"}


def fn_icon(d, k, cx, cy, s):
    """Small line icons for the function row, drawn from scratch."""
    w = max(2, int(s * 0.12))
    if k in (1, 2):                                     # display brightness
        r = s * (0.22 if k == 1 else 0.3)
        d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=255, width=w)
        for a in range(8):
            t, q = math.pi * a / 4, r + s * 0.17
            d.line((cx + q * math.cos(t), cy + q * math.sin(t), cx + (q + s * (0.05 if k == 1 else 0.16)) * math.cos(t),
                    cy + (q + s * (0.05 if k == 1 else 0.16)) * math.sin(t)), fill=255, width=w)
    elif k == 3:                                        # window overview
        for q in ((-.6, -.4, -.05, .4), (.05, -.4, .6, -.05), (.05, .1, .6, .4)):
            d.rounded_rectangle([cx + q[0] * s, cy + q[1] * s, cx + q[2] * s, cy + q[3] * s], s * 0.07, outline=255, width=w)
    elif k == 4:                                        # search
        d.ellipse((cx - .42 * s, cy - .42 * s, cx + .2 * s, cy + .2 * s), outline=255, width=w)
        d.line((cx + .12 * s, cy + .12 * s, cx + .45 * s, cy + .45 * s), fill=255, width=w)
    elif k == 5:                                        # microphone
        d.rounded_rectangle((cx - .15 * s, cy - .5 * s, cx + .15 * s, cy + .12 * s), .15 * s, outline=255, width=w)
        d.arc((cx - .32 * s, cy - .3 * s, cx + .32 * s, cy + .32 * s), 0, 180, fill=255, width=w)
        d.line((cx, cy + .32 * s, cx, cy + .52 * s), fill=255, width=w)
    elif k == 6:                                        # moon
        im = Image.new("L", (int(2 * s), int(2 * s)), 0)
        q = ImageDraw.Draw(im)
        q.ellipse((s * .55, s * .55, s * 1.45, s * 1.45), fill=255)
        q.ellipse((s * .82, s * .42, s * 1.6, s * 1.2), fill=0)
        d.bitmap((int(cx - s), int(cy - s)), im, fill=255)
    elif k in (7, 9):                                   # previous, next track
        q = -1 if k == 7 else 1
        for o in (-.32, .12):
            d.polygon([(cx + q * o * s, cy - .3 * s), (cx + q * o * s, cy + .3 * s), (cx + q * (o + .42) * s, cy)], fill=255)
    elif k == 8:                                        # play, pause
        d.polygon([(cx - .5 * s, cy - .32 * s), (cx - .5 * s, cy + .32 * s), (cx, cy)], fill=255)
        for o in (.14, .36):
            d.rectangle((cx + o * s, cy - .3 * s, cx + (o + .1) * s, cy + .3 * s), fill=255)
    else:                                               # mute, volume down, volume up
        d.polygon([(cx - .5 * s, cy - .14 * s), (cx - .3 * s, cy - .14 * s), (cx - .04 * s, cy - .38 * s), (cx - .04 * s, cy + .38 * s),
                   (cx - .3 * s, cy + .14 * s), (cx - .5 * s, cy + .14 * s)], fill=255)
        for j in range({10: 0, 11: 1, 12: 3}[k]):
            r = (.2 + .16 * j) * s
            d.arc((cx - r, cy - r, cx + r, cy + r), -50, 50, fill=255, width=w)


def keyboard_legends(kb, ppmm=26):
    keys = keyboard(kb)
    W, H = kb["units"] * kb["pitch"], 6 * kb["row"]
    im = Image.new("L", (int(W * ppmm), int(H * ppmm)), 0)
    d = ImageDraw.Draw(im)
    big, mid, small = font("ui", 5.6 * ppmm), font("ui", 4.3 * ppmm), font("ui", 2.7 * ppmm)
    sym = font("symbol", 3.7 * ppmm)
    for x0, y0, x1, y1, name in keys:
        cx, cy = (x0 + x1) / 2 * ppmm, (H - (y0 + y1) / 2) * ppmm
        L, R, T, B = x0 * ppmm, x1 * ppmm, (H - y1) * ppmm, (H - y0) * ppmm
        m = 1.7 * ppmm
        if name == "":
            continue
        if len(name) == 1:
            d.text((cx, cy), name, font=big, fill=255, anchor="mm")
        elif "|" in name[1:]:
            a, b = name[0], name[2]
            d.text((cx, cy - 3.0 * ppmm), a, font=mid, fill=255, anchor="mm")
            d.text((cx, cy + 3.0 * ppmm), b, font=mid, fill=255, anchor="mm")
        elif name[0] == "F" and name[1:].isdigit():
            fn_icon(d, int(name[1:]), cx, cy - 1.6 * ppmm, 3.9 * ppmm)
            d.text((cx, B - 2.6 * ppmm), name, font=font("ui", 2.1 * ppmm), fill=255, anchor="mm")
        elif name in ("left", "right", "up", "down"):
            s = 1.15 * ppmm
            q = {"left": [(-1, 0), (.8, -1), (.8, 1)], "right": [(1, 0), (-.8, -1), (-.8, 1)], "up": [(0, -1), (-1, .8), (1, .8)], "down": [(0, 1), (-1, -.8), (1, -.8)]}[name]
            d.polygon([(cx + a * s, cy + b * s) for a, b in q], fill=255)
        elif name == "touchid":
            continue
        elif name == "fn":
            d.text((R - m, T + m), "fn", font=small, fill=255, anchor="ra")
            r = 1.45 * ppmm
            gx, gy = L + m + r, B - m - r
            d.ellipse((gx - r, gy - r, gx + r, gy + r), outline=255, width=int(.24 * ppmm))
            d.ellipse((gx - r * .45, gy - r, gx + r * .45, gy + r), outline=255, width=int(.2 * ppmm))
            d.line((gx - r, gy, gx + r, gy), fill=255, width=int(.2 * ppmm))
        elif name in SYM:
            right = name.endswith("_r")
            d.text((L + m if right else R - m, T + m * .8), SYM[name], font=sym, fill=255, anchor="la" if right else "ra")
            d.text((L + m if right else R - m, B - m), name.replace("_r", ""), font=small, fill=255, anchor="ls" if right else "rs")
        else:
            right = name in ("shift_r", "return", "delete")
            d.text((R - m if right else L + m, B - m), name.replace("_r", ""), font=small, fill=255, anchor="rs" if right else "ls")
            if name == "caps lock":
                d.ellipse((L + m, T + m, L + m + .8 * ppmm, T + m + .8 * ppmm), fill=90)
    return im


# ------------------------------------------------------------------ the display: a wide-band receiver session
def inferno(t):
    """Dark blue to yellow colour ramp for the waterfall."""
    stops = np.array([[4, 6, 20], [18, 30, 92], [22, 92, 150], [48, 170, 150], [190, 214, 90], [255, 236, 150], [255, 255, 240]], float)
    t = np.clip(t, 0, 1) * (len(stops) - 1)
    i = np.minimum(t.astype(int), len(stops) - 2)
    f = (t - i)[..., None]
    return stops[i] * (1 - f) + stops[i + 1] * f


def display():
    """3456 x 2234, the panel's own resolution. An invented screen: spectrum, waterfall, bearing, device list."""
    W, H = 3456, 2234
    rng = np.random.default_rng(16)
    im = Image.new("RGB", (W, H), (12, 14, 19))
    d = ImageDraw.Draw(im)
    f = {s: font("ui", s) for s in (26, 30, 36, 44, 58, 84)}
    fm = {s: font("medium", s) for s in (30, 36, 44, 58)}
    mono = font("mono", 27)
    dim, txt, acc, line = (126, 136, 152), (222, 228, 238), (88, 196, 255), (40, 46, 58)
    d.rectangle((0, 0, W, 74), fill=(20, 22, 29))                               # menu bar, 74 px beside the notch
    x = 60
    for k, s in enumerate(("Receiver", "File", "Edit", "Source", "Demodulate", "Record", "Window", "Help")):
        d.text((x, 37), s, font=fm[36] if k == 0 else f[36], fill=txt, anchor="lm")
        x += d.textlength(s, font=fm[36] if k == 0 else f[36]) + 48
    d.text((W - 60, 37), "Tue 22 Dec  18:42", font=f[36], fill=txt, anchor="rm")
    L, R, T = 36, 2470, 110
    # spectrum
    d.rounded_rectangle((L, T, R, 2198), 22, fill=(17, 20, 27), outline=line, width=2)
    d.text((L + 40, T + 58), "433.920 000", font=f[84], fill=txt, anchor="lm")
    d.text((L + 560, T + 66), "MHz", font=f[44], fill=dim, anchor="lm")
    for k, (a, b) in enumerate((("Mode", "NFM"), ("Bandwidth", "12.5 kHz"), ("Sample rate", "20 MS/s"), ("LNA", "24 dB"), ("VGA", "20 dB"))):
        d.text((L + 860 + k * 300, T + 40), a, font=f[30], fill=dim, anchor="lm")
        d.text((L + 860 + k * 300, T + 80), b, font=fm[36], fill=txt, anchor="lm")
    n = R - L - 130
    xs = np.linspace(-10, 10, n)
    carriers = [(-8.1, 38, .05, 1), (-6.4, 22, .16, 1), (-4.9, 46, .03, 0), (-3.2, 30, .35, 1), (-1.05, 26, .04, 0), (0, 58, .06, 1), (.62, 30, .05, 0), (2.4, 40, .8, 1),
                (4.6, 28, .05, 0), (5.3, 44, .04, 1), (7.2, 24, .22, 1), (8.7, 33, .05, 0)]
    floor = -98 + 3 * np.cos(xs / 10 * 1.3) + 1.5 * np.sin(xs * .7)
    def psd(on):
        p = 10 ** (floor / 10)
        for (c, a, w, _), g in zip(carriers, on):
            shape = 1 / (1 + ((xs - c) / w) ** 6) if w > .1 else np.exp(-((xs - c) / w) ** 2) + .003 / (1 + ((xs - c) / w) ** 2)
            p = p + g * 10 ** ((-98 + a) / 10) * shape
        return 10 * np.log10(p)
    sx, sy0, sy1 = L + 100, T + 160, T + 760
    for db in range(-100, -29, 10):
        yy = sy1 - (db + 104) / 76 * (sy1 - sy0)
        d.line((sx, yy, R - 30, yy), fill=(32, 38, 48), width=2)
        d.text((sx - 14, yy), str(db), font=f[26], fill=dim, anchor="rm")
    for k in range(11):
        xx = sx + n * k / 10
        d.line((xx, sy0, xx, sy1), fill=(32, 38, 48), width=2)
        d.text((min(xx, R - 90), sy1 + 26), f"{423.92 + 2 * k:.2f}", font=f[26], fill=dim, anchor="mm")
    now = psd([1] * len(carriers)) + rng.normal(0, 1.1, n)
    ys = sy1 - (now + 104) / 76 * (sy1 - sy0)
    fill = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(fill).polygon([(sx, sy1), *[(sx + k, float(y)) for k, y in enumerate(ys)], (sx + n, sy1)], fill=(60, 150, 230, 70))
    im.paste(fill, (0, 0), fill)
    d.line([(sx + k, float(y)) for k, y in enumerate(ys)], fill=(130, 212, 255), width=3)
    d.rectangle((sx + n / 2 - 26, sy0, sx + n / 2 + 26, sy1), outline=(255, 120, 90), width=2)
    # waterfall
    wy0, wy1 = sy1 + 56, 2168
    h = wy1 - wy0
    rows = np.zeros((h // 2, n))
    state = [rng.random() < .6 for _ in carriers]
    for r in range(h // 2):
        for k, c in enumerate(carriers):
            if c[3] and rng.random() < .025:
                state[k] = not state[k]
        rows[r] = psd([1.0 if (s or not c[3]) else 0.0 for s, c in zip(state, carriers)])
    rows += rng.normal(0, 2.4, rows.shape)
    wf = Image.fromarray(inferno((rows + 103) / 52).astype(np.uint8)).resize((n, h), Image.BILINEAR)
    im.paste(wf, (sx, wy0))
    # right column: bearing, devices, log
    X0, X1 = 2506, W - 36
    def panel(y0, y1, title):
        d.rounded_rectangle((X0, y0, X1, y1), 22, fill=(17, 20, 27), outline=line, width=2)
        d.text((X0 + 36, y0 + 46), title, font=fm[36], fill=txt, anchor="lm")
    panel(110, 960, "Bearing")
    cx, cy, rr = (X0 + X1) / 2, 560, 320
    for q in (1, .75, .5, .25):
        d.ellipse((cx - rr * q, cy - rr * q, cx + rr * q, cy + rr * q), outline=(44, 52, 66), width=2)
    for a in range(0, 360, 10):
        t = math.radians(a - 90)
        q = .93 if a % 30 == 0 else .965
        d.line((cx + rr * q * math.cos(t), cy + rr * q * math.sin(t), cx + rr * math.cos(t), cy + rr * math.sin(t)), fill=dim, width=2)
        if a % 90 == 0:
            d.text((cx + rr * 1.09 * math.cos(t), cy + rr * 1.09 * math.sin(t)), "NESW"[a // 90], font=f[30], fill=dim, anchor="mm")
    lobe = []
    for a in range(361):
        g = .12 + .82 * math.exp(-((((a - 57 + 180) % 360) - 180) / 13) ** 2) + .2 * math.exp(-((((a - 221 + 180) % 360) - 180) / 20) ** 2) + .03 * math.sin(a * .3)
        t = math.radians(a - 90)
        lobe.append((cx + rr * g * math.cos(t), cy + rr * g * math.sin(t)))
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(lay).polygon(lobe, fill=(88, 196, 255, 80))
    im.paste(lay, (0, 0), lay)
    d.line(lobe, fill=acc, width=4)
    d.text((X1 - 40, 156), "057°", font=f[58], fill=acc, anchor="rm")
    panel(996, 1580, "Receivers")
    for k, (a, b) in enumerate((("KrakenSDR", "5 channels, coherent"), ("HackRF One", "20 MS/s"), ("Airspy HF+", "768 kS/s"), ("EG25-G", "LTE, GNSS fix"), ("Proxmark3", "idle"), ("SX1262", "868.1 MHz"))):
        y = 1096 + k * 78
        d.ellipse((X0 + 40, y - 9, X0 + 58, y + 9), fill=(80, 210, 130) if b != "idle" else (120, 126, 138))
        d.text((X0 + 84, y), a, font=f[36], fill=txt, anchor="lm")
        d.text((X1 - 40, y), b, font=f[30], fill=dim, anchor="rm")
    panel(1616, 2198, "Log")
    for k, s in enumerate(("18:42:07  433.92 MHz  OOK   temperature sensor", "18:42:05  868.10 MHz  LoRa  SF7 BW125", "18:41:58  1090 MHz    ADS-B squitter",
                           "18:41:51  433.42 MHz  FSK   burst 41 ms", "18:41:44  Wi-Fi ch 6  beacon", "18:41:40  bearing     057 deg  conf 0.94",
                           "18:41:33  433.92 MHz  OOK   temperature sensor", "18:41:29  145.80 MHz  NFM   squelch open", "18:41:21  GNSS        11 satellites")):
        d.text((X0 + 40, 1716 + k * 50), s, font=mono, fill=(160, 172, 190) if k else txt, anchor="lm")
    return im


# ------------------------------------------------------------------ circuit boards
MASKS = {     # solder mask colour over bare laminate, and over copper (sRGB)
    "green": ((10, 58, 32), (16, 84, 46)), "black": ((11, 11, 13), (31, 31, 35)), "purple": ((44, 16, 66), (66, 26, 96)),
    "green_bright": ((12, 96, 44), (22, 122, 60)),                   # the Airspy's, from RigPix's photos
    "blue": ((10, 30, 74), (16, 48, 108)), "white": ((206, 208, 206), (226, 228, 226)),
}


def board_maps(rect, mask, holes=(), pads=(), silk=(), outlines=(), windows=(), seed=0, ppmm=26, traces=None, mirror=False):
    """Colour map and material map of one side of a board.

    rect: board outline in mm. pads: (x0, y0, x1, y1) of exposed, gold-plated copper. silk: (x, y, text, height, angle).
    outlines: silkscreen boxes. The material map holds R = exposed metal, G = height, B = silkscreen."""
    x0, y0, x1, y1 = rect
    W, H = int(round((x1 - x0) * ppmm)), int(round((y1 - y0) * ppmm))
    rnd = random.Random(seed)
    P = lambda x, y: (((x1 - x) if mirror else (x - x0)) * ppmm, (y1 - y) * ppmm)
    cu = Image.new("L", (W, H), 255)               # copper under the mask: a ground pour ...
    d = ImageDraw.Draw(cu)
    tw, clear = .16 * ppmm, .42 * ppmm
    nets = []
    G = 2.0                                         # coarse occupancy grid, cells per mm: bundles never cross
    busy = np.zeros((int((y1 - y0) * G) + 2, int((x1 - x0) * G) + 2), bool)
    for q in outlines:
        busy[max(0, int((q[1] - y0) * G)):int((q[3] - y0) * G) + 1, max(0, int((q[0] - x0) * G)):int((q[2] - x0) * G) + 1] = True
    n = traces if traces is not None else int((x1 - x0) * (y1 - y0) / 6)
    for _ in range(n):                              # ... with bundles of parallel traces cut into it
        ax, ay = rnd.uniform(x0 + 3, x1 - 3), rnd.uniform(y0 + 3, y1 - 3)
        m, step = rnd.choice((1, 1, 2, 3, 5, 8)), .34
        horiz = rnd.random() < .5
        l1, dg, l2 = rnd.uniform(3, 16), rnd.uniform(1, 5), rnd.uniform(2, 12)
        s1, s2 = rnd.choice((-1, 1)), rnd.choice((-1, 1))
        bundle, cells = [], set()
        for k in range(m):
            o = k * step
            pts = [(0, o), (s1 * (l1 - s1 * s2 * o * .4), o), (s1 * (l1 - s1 * s2 * o * .4 + dg), o + s2 * dg), (s1 * (l1 + dg + l2), o + s2 * dg)]
            pts = [(ax + (a if horiz else b), ay + (b if horiz else a)) for a, b in pts]
            pts = [(min(max(a, x0 + 1.2), x1 - 1.2), min(max(b, y0 + 1.2), y1 - 1.2)) for a, b in pts]
            bundle.append([P(*q) for q in pts])
            for (a, b), (e, g) in zip(pts, pts[1:]):
                steps = int(max(abs(e - a), abs(g - b)) * G * 1.5) + 1
                cells |= {(int((b + (g - b) * t / steps - y0) * G), int((a + (e - a) * t / steps - x0) * G)) for t in range(steps + 1)}
        if any(busy[c] for c in cells):
            continue
        for c in cells:
            busy[c] = True
        nets += bundle
    for q in nets:
        d.line(q, fill=0, width=int(tw + clear), joint="curve")
    for q in nets:
        d.line(q, fill=255, width=max(2, int(tw)), joint="curve")
    via = Image.new("L", (W, H), 0)
    dv = ImageDraw.Draw(via)
    r1, r0 = .3 * ppmm, .13 * ppmm
    spots = [q[0] for q in nets] + [q[-1] for q in nets]
    k = x0 + 1.6                                    # stitching vias along the edges and across the pour
    while k < x1 - 1:
        spots += [P(k, y0 + 1.0), P(k, y1 - 1.0)]
        k += 2.4
    k = y0 + 1.6
    while k < y1 - 1:
        spots += [P(x0 + 1.0, k), P(x1 - 1.0, k)]
        k += 2.4
    spots += [P(rnd.uniform(x0 + 2, x1 - 2), rnd.uniform(y0 + 2, y1 - 2)) for _ in range(int((x1 - x0) * (y1 - y0) / 14))]
    for a, b in spots:
        d.ellipse((a - r1, b - r1, a + r1, b + r1), fill=255)
        dv.ellipse((a - r0, b - r0, a + r0, b + r0), fill=255)
    gold = Image.new("L", (W, H), 0)
    dg_ = ImageDraw.Draw(gold)
    for hx, hy, *hr in holes:                       # annular rings round the mounting holes
        a, b = P(hx, hy)
        r = (hr[0] if hr else 2.1) * ppmm
        d.ellipse((a - r, b - r, a + r, b + r), fill=255)
        dg_.ellipse((a - r, b - r, a + r, b + r), fill=255)
    for q in pads:
        (a0, b0), (a1, b1) = P(q[0], q[1]), P(q[2], q[3])
        dg_.rounded_rectangle((min(a0, a1), min(b0, b1), max(a0, a1), max(b0, b1)), .06 * ppmm, fill=255)
    for _ in range(int((x1 - x0) * (y1 - y0) / 130)):    # test points
        tx, ty = rnd.uniform(x0 + 3, x1 - 3), rnd.uniform(y0 + 3, y1 - 3)
        if any(q[0] - 1 < tx < q[2] + 1 and q[1] - 1 < ty < q[3] + 1 for q in outlines) or any(abs(q[0] - tx) < len(q[2]) * q[3] * .5 + 1 and abs(q[1] - ty) < q[3] + 1 for q in silk):
            continue
        a, b = P(tx, ty)
        r = .45 * ppmm
        dg_.ellipse((a - r, b - r, a + r, b + r), fill=255)
    sk = Image.new("L", (W, H), 0)
    ds = ImageDraw.Draw(sk)
    lw = max(2, int(.15 * ppmm))
    for q in outlines:
        (a0, b0), (a1, b1) = P(q[0], q[1]), P(q[2], q[3])
        ds.rectangle((min(a0, a1), min(b0, b1), max(a0, a1), max(b0, b1)), outline=255, width=lw)
    for sx_, sy_, s, h, *ang in silk:
        fnt = font("medium", h * 1.35 * ppmm)
        bb = fnt.getbbox(s)
        t = Image.new("L", (bb[2] + 8, bb[3] + 8), 0)
        ImageDraw.Draw(t).text((4, 4), s, font=fnt, fill=255)
        if ang and ang[0]:
            t = t.rotate(ang[0], expand=True)
        a, b = P(sx_, sy_)
        sk.paste(255, (int(a - t.width / 2), int(b - t.height / 2)), t)
    c0, c1 = (np.array(c, float) for c in MASKS[mask])
    cuf = np.asarray(cu.filter(ImageFilter.GaussianBlur(.03 * ppmm)), np.float32)[..., None] / 255
    out = c0 * (1 - cuf) + c1 * cuf
    out *= (1 - .55 * np.asarray(via, np.float32)[..., None] / 255)
    g = np.asarray(gold, np.float32)[..., None] / 255
    s = np.asarray(sk, np.float32)[..., None] / 255 * (1 - g)
    ink = np.array((228, 229, 224) if mask != "white" else (20, 20, 22), float)
    out = out * (1 - g) + np.array((196, 196, 190) if mask == "green_bright" else (214, 170, 92), float) * g      # tinned or gold pads
    out = out * (1 - s) + ink * s
    height = np.clip(cuf[..., 0] * 150 + s[..., 0] * 60 - g[..., 0] * 30 - np.asarray(via, np.float32) / 255 * 90, 0, 255)
    data = np.stack([g[..., 0] * 255, height, s[..., 0] * 255], -1)
    return Image.fromarray(out.astype(np.uint8)), Image.fromarray(data.astype(np.uint8))


def cell_sleeve(length, ppmm=40):
    """Print on a supercapacitor's sleeve, unrolled: the length runs left to right, the girth top to bottom."""
    W, H = int(length * ppmm), int(8 * math.pi * ppmm)
    im = Image.new("RGB", (W, H), (22, 34, 74))
    d = ImageDraw.Draw(im)
    for k in (0, 1):
        y = H * (.25 + .5 * k)
        d.text((W * .5, y - 1.5 * ppmm), "2.7V 4F", font=font("medium", 3.0 * ppmm), fill=(226, 228, 232), anchor="mm")
        d.text((W * .5, y + 1.6 * ppmm), "HVH Supercapacitors", font=font("ui", 1.35 * ppmm), fill=(226, 228, 232), anchor="mm")
    d.rectangle((0, H * .46, W, H * .54), fill=(206, 208, 212))
    for k in range(5):
        x = W * (k + .5) / 5
        d.rectangle((x - .8 * ppmm, H * .5 - .18 * ppmm, x + .8 * ppmm, H * .5 + .18 * ppmm), fill=(22, 34, 74))
    return im


def save(im, name):
    OUT.mkdir(parents=True, exist_ok=True)
    p = OUT / name
    im.save(p, compress_level=3)
    return p


if __name__ == "__main__":
    from sled_config import MAC_KEYBOARD
    save(keyboard_legends(MAC_KEYBOARD), "keyboard.png")
    save(display(), "display.png")
    a, b = board_maps((0, 0, 60, 40), "black", holes=[(4, 4)], pads=[(20, 20, 22, 21)], silk=[(30, 34, "TEST 1", 2)], outlines=[(18, 18, 25, 25)])
    save(a, "test_board.png")
