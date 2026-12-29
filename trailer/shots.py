"""Animate and render the feature trailer from model/osint_sled.blend with Cycles.

usage: python trailer/shots.py <out dir> <shot|all> [first:last:step] [--part i/n]
Each frame is written once as <out>/<shot>_<frame>.png, so a stopped run carries on where it was.
SAMPLES and PERCENT (environment) lower the quality for previews. Needs bpy 5.3, Pillow and NumPy."""
import math
import os
import sys
import tempfile
import time
from pathlib import Path

import bpy
import mathutils
import numpy as np
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "trailer")]
import screens  # noqa: E402
from sled_config import COVER, COVER_WHIPS, D, FOOT_H, PRODUCTS, SMA_W, W, WHIP  # noqa: E402

FPS, MM = 24, 0.001
OPEN = -108.0                                   # lid angle, degrees


# ---------------------------------------------------------------- easing
def clamp(x):
    return max(0.0, min(1.0, x))


def ease(t, a, b):
    """0 before a, 1 after b, smooth in between."""
    x = clamp((t - a) / (b - a))
    return x * x * x * (x * (6 * x - 15) + 10)


def out(t, a, b):
    """Fast start, long settle."""
    return 1 - (1 - clamp((t - a) / (b - a))) ** 4


def mix(a, b, f):
    if isinstance(a, (tuple, list)):
        return tuple(mix(p, q, f) for p, q in zip(a, b))
    return a + (b - a) * f


# ---------------------------------------------------------------- scene
bpy.ops.wm.open_mainfile(filepath=str(ROOT / "model/osint_sled.blend"))
scene = bpy.context.scene
OB, COL = bpy.data.objects, bpy.data.collections
for o in COL["Stage"].objects:
    o.hide_render = True
OPTIONAL = ("Reference - real assets", "Keep-out envelopes", "Cover whips raised", "Cover straps")
BASE = {o.name: o.matrix_world.copy() for o in OB if o.parent is None}


def shift(obs, x=0.0, y=0.0, z=0.0, turn=None):
    """Put root objects at their place in the model plus an offset in mm (and an optional turn applied first)."""
    m = Matrix.Translation(Vector((x, y, z)) * MM)
    for o in obs:
        if o.parent is None:
            o.matrix_world = m @ turn @ BASE[o.name] if turn else m @ BASE[o.name]


def roots(cname, *words):
    return [o for o in COL[cname].objects if o.parent is None and (not words or any(w in o.name for w in words))]


def rot(axis, deg, at):
    p = Vector(at) * MM
    return Matrix.Translation(p) @ Matrix.Rotation(math.radians(deg), 4, axis) @ Matrix.Translation(-p)


def lid(deg):
    OB["Lid hinge"].rotation_euler = (math.radians(deg), 0, 0)


class Whip:
    """A telescopic whip that stands up on its elbow. Drawn from the raised one: its tubes are turned and shortened in the mesh."""

    def __init__(self, feed, x, v, deg, product):
        self.me = OB[f"Raised whip ({feed})"].data
        co = np.empty(len(self.me.vertices) * 3, np.float32)
        self.me.vertices.foreach_get("co", co)
        self.co = co.reshape(-1, 3)
        chrome = [i for i, m in enumerate(self.me.materials) if m == bpy.data.materials[CHROME]]
        self.tube = np.unique([k for q in self.me.polygons if q.material_index in chrome for k in q.vertices])
        self.elbow = np.array((x, v, SMA_W - COVER["w"][1]), np.float32) * MM
        self.dir = np.array((math.cos(math.radians(deg)), math.sin(math.radians(deg)), 0), np.float32)
        up = self.co[self.tube] - self.elbow
        self.short = (PRODUCTS[product]["length"][0] - WHIP["elbow"]) * MM / up[:, 2].max()
        self.up = up

    def raise_(self, turn, pull):
        """turn: 0 = lying in its slot, 1 = upright. pull: 0 = pushed in, 1 = pulled out."""
        a, z = math.radians(90 * turn), np.array((0, 0, 1), np.float32)
        along, side = self.dir * math.cos(a) + z * math.sin(a), -self.dir * math.sin(a) + z * math.cos(a)       # images of "up" and of "back"
        cross = np.cross(z, self.dir)
        q, co = self.up, self.co.copy()
        co[self.tube] = self.elbow + (q[:, 2:] * mix(self.short, 1, pull)) * along - (q @ self.dir)[:, None] * side + (q @ cross)[:, None] * cross
        self.me.vertices.foreach_set("co", co.ravel())
        self.me.update()


def cover(deg, up=None):
    """Antenna cover: 180 = closed on the lid, 0 = open behind the screen. up: None = whips in their slots, or (turn, pull) per whip."""
    OB["Cover hinge"].rotation_euler = (math.radians(deg), 0, 0)
    COL["Cover whips raised"].hide_render = up is None
    for o in FOLDED:
        o.hide_render = up is not None
    for w, u in zip(WHIPS, up or ()):
        w.raise_(*u)


CHROME = next(m.name for m in OB["Raised whip (HackRF)"].data.materials if "hrom" in m.name)
FOLDED = [o for o in COL["Antenna cover"].objects if o.name.startswith("Cover whip (")]
WHIPS = [Whip(*q) for q in COVER_WHIPS]
UP = [(1, 1)] * len(WHIPS)


# black studio: a dark mirror-like floor and softboxes that only exist as light and reflections
def principled(name, color, rough, metal=0.0, emit=None, strength=0.0):
    m = bpy.data.materials.new(name)
    p = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    p.inputs["Base Color"].default_value = (*color, 1)
    p.inputs["Roughness"].default_value = rough
    p.inputs["Metallic"].default_value = metal
    if emit:
        p.inputs["Emission Color"].default_value = (*emit, 1)
        p.inputs["Emission Strength"].default_value = strength
    return m


me = bpy.data.meshes.new("Studio floor")
me.from_pydata([(-6, -6, 0), (6, -6, 0), (6, 6, 0), (-6, 6, 0)], [], [(0, 1, 2, 3)])
me.materials.append(principled("Studio floor", (0.006, 0.0065, 0.008), 0.2))
floor = bpy.data.objects.new("Studio floor", me)
scene.collection.objects.link(floor)
floor.location.z = -FOOT_H * MM

nt = scene.world.node_tree
bg = next(n for n in nt.nodes if n.type == "BACKGROUND")
for l in list(bg.inputs["Color"].links):
    nt.links.remove(l)
bg.inputs["Color"].default_value = (0.35, 0.5, 0.9, 1)
scene.world.cycles_visibility.camera = False          # the studio stays black behind the sled

COOL, WARM, WHITE = (0.45, 0.68, 1.0), (1.0, 0.52, 0.22), (1.0, 0.97, 0.93)
RIG = {}


def lamp(name, loc, target, size, power, color=WHITE, spec=1.0):
    """A softbox. Places and sizes in mm. Calling it again moves the same lamp."""
    if name not in RIG:
        d = bpy.data.lights.new(name, "AREA")
        d.shape = "RECTANGLE"
        RIG[name] = bpy.data.objects.new(name, d)
        scene.collection.objects.link(RIG[name])
        RIG[name].visible_camera = False
    o = RIG[name]
    o.data.size, o.data.size_y = size[0] * MM, size[1] * MM
    o.data.energy, o.data.color, o.data.specular_factor = power, color, spec
    o.location = Vector(loc) * MM
    o.rotation_euler = (Vector(target) * MM - o.location).to_track_quat("-Z", "Y").to_euler()
    o.hide_render = power <= 0
    return o


cd = bpy.data.cameras.new("trailer")
cam = bpy.data.objects.new("trailer", cd)
scene.collection.objects.link(cam)
scene.camera = cam
cd.clip_start, cd.sensor_width = 0.002, 36


def camera(loc, target, lens, fstop=None, focus=None, roll=0.0, room=0.0):
    """room: how much of the frame's width the subject moves right, to leave place for a title."""
    cd.shift_x = -room
    cam.location = Vector(loc) * MM
    d = Vector(target) * MM - cam.location
    cam.rotation_euler = (d.to_track_quat("-Z", "Y") @ mathutils.Quaternion((0, 0, 1), math.radians(roll))).to_euler()
    cd.lens = lens
    cd.dof.use_dof = fstop is not None
    if fstop:
        cd.dof.aperture_fstop = fstop
        cd.dof.focus_distance = ((Vector(focus) * MM - cam.location) if focus else d).length


def orbit(center, radius, az, height):
    a = math.radians(az)
    return (center[0] + radius * math.cos(a), center[1] + radius * math.sin(a), height)


# the Mac's display: one picture per frame
disp = bpy.data.materials["Mac display"]
disp_p = next(n for n in disp.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
disp_img = next(n for n in disp.node_tree.nodes if n.type == "TEX_IMAGE")
RX = MAP = None
TMP = tempfile.TemporaryDirectory()


def screen(kind, t, strength=1.5):
    global RX, MAP
    if kind == "rx":
        RX = RX or screens.Receiver()
        im = RX.frame(t)
    else:
        MAP = MAP or screens.Map()
        im = MAP.frame(t)
    old = disp_img.image                # a new picture every frame: Cycles keeps showing a reloaded one unchanged
    f = Path(TMP.name) / f"{time.time_ns()}.png"
    im.save(f, compress_level=1)
    disp_img.image = bpy.data.images.load(str(f))
    if old.filepath.startswith(TMP.name):
        Path(old.filepath).unlink(missing_ok=True)
        bpy.data.images.remove(old)
    disp_p.inputs["Emission Strength"].default_value = strength


BLOWERS = [("Front", (148, 88)), ("Rear", (304.4, 229.4)), ("Right", (312.4, 198.4))]


def spin(t, rps=3.3):
    for (n, _), k in zip(BLOWERS, (1, 1.27, 1.21)):
        o = OB[f"{n} blower impeller"]
        c = IMP[n]
        shift([o], turn=Matrix.Translation(c) @ Matrix.Rotation(-t * rps * k * 2 * math.pi, 4, "Z") @ Matrix.Translation(-c))


IMP = {}
for n_, _ in BLOWERS:
    o_ = OB[f"{n_} blower impeller"]
    vs = [o_.matrix_world @ Vector(c) for c in o_.bound_box]
    IMP[n_] = sum(vs, Vector()) / 8


def glow(mat_name, color, strength):
    p = next(n for n in bpy.data.materials[mat_name].node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    p.inputs["Emission Color"].default_value = (*color, 1)
    p.inputs["Emission Strength"].default_value = strength


lm = principled("Silence light", (.02, .02, .02), .3, emit=(1, .02, .01), strength=0)
lp = OB["Radio silence light pipe"]
lp.data = lp.data.copy()
lp.data.materials.clear()
lp.data.materials.append(lm)


def light_on(strength):
    """The red light of the radio silence switch."""
    next(n for n in lm.node_tree.nodes if n.type == "BSDF_PRINCIPLED").inputs["Emission Strength"].default_value = strength


def reset(hidden=(), env=0.012):
    for c in COL:
        if c.name != "Stage":
            c.hide_render = c.name in hidden or c.name in OPTIONAL
    for o in OB:
        if o.name in HIDDEN:
            o.hide_render = False
    HIDDEN.clear()
    for n, m in BASE.items():
        if n in OB:
            OB[n].matrix_world = m
    lid(OPEN)
    cover(0)
    light_on(0)
    floor.hide_render = False
    bg.inputs["Strength"].default_value = env
    for o in RIG.values():
        o.hide_render, o.visible_glossy = True, True


HIDDEN = set()


def hide_obs(obs):
    for o in obs:
        o.hide_render = True
        HIDDEN.add(o.name)


def fasteners(*words):
    return [o for o in COL["Fasteners"].objects if any(w in o.name for w in words)]


def no_cover():
    """The sled on its own, as in the close-ups of the README."""
    COL["Antenna cover"].hide_render = True
    hide_obs(fasteners("cover hinge", "cover bracket"))


OUTER = ("MacBook Pro 16", "Top plate", "Mount", "External cables", "Bridge")
C = (W / 2, D / 2, 10)


# ---------------------------------------------------------------- shots: (seconds, set-up, per-frame)
def s_sma():
    reset(("External cables", "Bridge"))
    no_cover()

    def f(t):
        camera((W + 62, mix(-10, 12, t / 4), 24), (W + 4, mix(48, 66, t / 4), 6), 56, 8, (W + 6, mix(31, 53, t / 4), 7))
        lamp("top", (W + 90, mix(-220, 330, ease(t, .3, 4)), 170), (W, mix(-20, 150, ease(t, .3, 4)), 6), (60, 240), 1.5 * ease(t, .2, 1.4), WARM)
        lamp("rim", (W + 30, 420, 60), (W, 90, 8), (200, 60), .9 * ease(t, 1.2, 3), COOL)
        screen("rx", t, 0)
    return f


def s_edge():
    reset(("External cables",))

    def f(t):
        lid(0)
        cover(180)
        x = mix(-120, -70, t / 4)
        camera((x, -170, 30), (mix(40, 90, t / 4), 0, 13), 62, 5.6, (20, -4, 12))
        lamp("top", (mix(-300, 500, ease(t, 0, 4)), -40, 260), (mix(-60, 240, ease(t, 0, 4)), 40, 20), (90, 500), 4.2, WHITE)
        lamp("rim", (-260, 260, 60), (0, 100, 14), (60, 300), 1.6, COOL)
        lamp("front", (mix(420, 120, t / 4), -330, 60), (mix(260, 60, t / 4), 0, 10), (90, 60), .22, WARM)
        screen("rx", t, 0)
    return f


def s_open():
    reset(("External cables",))

    def f(t):
        k = ease(t, 1.3, 3.8)
        cover(180 * (1 - ease(t, .1, 2.0)))
        lid(OPEN * k)
        camera(mix((W / 2 - 90, -640, 64), (W / 2, -560, 150), ease(t, -.5, 4.3)), (W / 2, 100, mix(46, 118, k)), 35, 8, (W / 2, 120, 60))
        lamp("rim", (W / 2, 560, 420), (W / 2, 140, 60), (700, 60), 7 * ease(t, 0, 1), COOL)
        lamp("left", (-380, 60, 120), (60, 80, 20), (40, 400), 1.6, WARM)
        lamp("front", (W / 2 + 160, -700, 30), (W / 2, 0, 12), (420, 40), 2.2 * ease(t, 0, 1.5), WHITE)
        screen("rx", t, 1.9 * ease(t, 1.9, 3.0))
    return f


def s_screen():
    reset(("External cables",))

    def f(t):
        k = (t / 4) ** 1.7
        camera(mix((W / 2 + 130, -190, 210), (W / 2 - 40, 150, 140), k), mix((W / 2, 290, 120), (W / 2 - 34, 300, 112), k), 40, 4, (W / 2, 295, 120))
        lamp("rim", (W / 2, 560, 420), (W / 2, 140, 60), (700, 60), 5, COOL)
        screen("rx", 4 + t, 1.7)
    return f


def explode(k, km):
    """k: how far the sled is apart, km: how far the Mac is lifted."""
    shift(roots("MacBook Pro 16"), z=430 * km)
    shift(roots("Top plate"), y=165 * k, z=165 * k)
    shift(roots("USB wiring"), z=112 * k)
    shift(roots("Boards"), z=58 * k)
    shift(roots("RF pigtails"), z=66 * k)
    shift(roots("Bridge"), x=-80 * k)
    shift(roots("External cables"), x=-260 * k)
    for o in roots("Mount"):
        shift([o], z=0 if "Latch" in o.name else 190 * k, y=-45 * k if "Latch" in o.name else 165 * k)
    for o in roots("Fasteners"):
        n = o.name
        d = ((0, 165, 182) if "top plate" in n else (0, 165, 212) if "countersunk" in n else (-105, 0, 0) if "bridge" in n
             else (0, 0, 0) if "stud bolt" in n or "cover" in n else (0, -66, 0) if "latch" in n else (0, 0, 78))
        shift([o], *(v * k for v in d))


def glare(on):
    """Whether the front and left softboxes show as reflections (in the display's glass and on the floor)."""
    lamp("front", C, (0, 0, 0), (1, 1), 0)
    lamp("left", C, (0, 0, 0), (1, 1), 0)
    RIG["front"].visible_glossy = RIG["left"].visible_glossy = on


def big_rig(t, gain=1.0):
    lamp("top", (W / 2, D / 2 - 40, 900), (W / 2, D / 2, 0), (700, 260), 3.6 * gain, WHITE)
    lamp("rim", (W / 2 + 200, 760, 420), (W / 2, D / 2, 60), (900, 120), 10 * gain, COOL)
    lamp("left", (-620, 60, 260), (W / 2, D / 2, 50), (120, 620), 5 * gain, WARM)
    lamp("front", (W / 2 + 420, -620, 340), (W / 2, D / 2, 40), (520, 160), 4.5 * gain, WHITE)


def s_explode():
    reset()
    no_cover()

    def f(t):
        k, km = out(t, .45, 3.6), out(t, 0, 3.2) ** 1.6
        explode(k, km)
        camera(orbit((172, 130), mix(640, 700, out(t, 0, 3)), mix(-122, -58, t / 6), mix(200, 430, out(t, 0, 4))), (178, 140, mix(50, 78, out(t, 0, 3))), 33, 11, room=.12 * ease(t, .2, 2.5))
        big_rig(t)
        spin(t)
        screen("rx", 8 + t, 1.6)
    return f


def board_shot(names, center, azs, radius, lens, lookz=60, seconds=2, tilt=(62, 40), places=None, light=1.0):
    """A board floats chip side up in the dark while the light runs over it."""
    def setup():
        reset([c.name for c in COL if c.name not in ("Boards", "Board detail")], .012)
        floor.hide_render = True
        keep = [o for o in COL["Boards"].objects if any(o.name.startswith(n) for n in names)]
        hide_obs([o for o in COL["Boards"].objects if o not in keep and o.parent is None])
        hide_obs([o for o in COL["Board detail"].objects if o.parent and o.parent not in keep])
        cx, cy = center

        def f(t):
            u = t / seconds
            turn = rot("X", mix(16, 4, u), (cx, cy, 0)) @ rot("Y", 180, (cx, cy, 7))
            for o in keep:
                p = next((q for n, q in (places or {}).items() if o.name.startswith(n)), None)
                shift([o], z=lookz, turn=turn)
                if p:                              # its own place on the stage, instead of the one in the sled
                    b = sum((BASE[o.name] @ Vector(c) for c in o.bound_box), Vector()) / 8 / MM
                    shift([o], z=lookz, turn=turn @ Matrix.Translation(Vector((p[0] - b.x, p[1] - b.y, 0)) * MM))
            camera(orbit((cx, cy), radius, mix(*azs, out(t, 0, seconds * 1.2)), lookz + radius * math.tan(math.radians(mix(*tilt, u)))), (cx, cy, lookz), lens, 5.6, room=.13)
            q = ease(t, -.3, seconds)
            lamp("top", (cx + mix(-260, 260, q), cy + 60, lookz + 260), (cx + mix(-60, 60, q), cy, lookz), (50, 420), 1.7 * light, WHITE)
            lamp("rim", (cx, cy + 420, lookz + 120), (cx, cy, lookz), (560, 60), 3.2, COOL)
            lamp("left", (cx - 330, cy - 160, lookz + 90), (cx, cy, lookz), (60, 300), 1.3, WARM)
        return f
    return setup


def s_wiring():
    reset(OUTER)
    no_cover()
    hide_obs(fasteners("top plate", "countersunk", "bridge", "latch"))

    def f(t):
        u = ease(t, -.8, 4.6)
        camera(mix((-40, -110, 120), (300, 0, 150), u), mix((70, 60, 0), (232, 150, 0), u), 32, 5.6)
        q = t / 4
        lamp("top", (mix(-160, 520, q), 120, 300), (mix(-20, 380, q), 124, 5), (70, 600), 1.7, WHITE)
        lamp("rim", (W / 2, 620, 240), (W / 2, 120, 8), (800, 70), 3.6, COOL)
        lamp("left", (-360, 40, 120), (60, 80, 8), (60, 420), 1.2, WARM)
        spin(t)
    return f


def s_cooling():
    reset((*OUTER, "Boards", "Board detail", "RF pigtails", "Fasteners", "USB wiring"))
    no_cover()

    def f(t):
        u = ease(t, -.8, 4.8)
        camera(mix((250, -120, 120), (30, -90, 170), u), mix((140, 80, 4), (110, 95, 4), u), 36, 5.6)
        g = ease(t, .4, 2.2)
        glow("Copper heat pipe", (1.0, .16, .02), 0.7 * g * (.85 + .15 * math.sin(t * 5)))
        lamp("top", (mix(420, -100, t / 4), 80, 320), (mix(260, 40, t / 4), 90, 5), (60, 500), .3, WHITE)
        lamp("rim", (W / 2, 640, 240), (W / 2, 120, 8), (800, 70), .7, COOL)
        spin(t, 2.6)
    return f


def s_cover():
    reset(("External cables",))
    glare(False)

    def f(t):
        cover(mix(48, 0, out(t, -.2, 1.0)), [(ease(t, .55 + .16 * k, 1.35 + .16 * k), ease(t, 1.1 + .16 * k, 2.0 + .16 * k)) for k in range(len(WHIPS))])
        camera(orbit((178, 330), mix(800, 740, ease(t, -.5, 4.5)), mix(24, 50, ease(t, -1, 5)), mix(400, 270, ease(t, -.5, 4.5))), (178, 330, mix(50, 64, ease(t, 0, 3))), 30, 11, room=.14)
        lamp("top", (120, 420, 900), (178, 330, 0), (600, 300), 5, WHITE)
        lamp("rim", (-320, -160, 420), (178, 330, 60), (700, 160), 9, COOL)
        lamp("edge", (720, 60, 260), (240, 330, 60), (60, 500), 4, WARM)
        screen("rx", 9 + t, 1.5)
    return f


def s_silence():
    reset(("External cables",))
    sw = OB["Radio silence switch"]

    def f(t):
        k = out(t, 1.0, 1.16)
        shift([sw], x=1.8 * k)
        light_on(9 * k)
        lamp("led", (92.5, -5, 7.5), (92.5, 0, 7.5), (2, 2), .0011 * k, (1, .03, .01))
        camera(mix((60, -78, 22), (72, -60, 17), t / 4), mix((88, 0, 8.5), (89, 0, 8), t / 4), 64, 8, (88, -1, 7))
        lamp("top", (60, -120, 160), (90, 0, 6), (260, 24), mix(.75, .28, k), WHITE)
        lamp("rim", (-180, -60, 40), (80, 0, 8), (30, 200), mix(.8, .3, k), COOL)
        screen("rx", 9, mix(1.2, .15, k))
    return f


def s_assemble():
    reset()
    glare(False)

    def f(t):
        k = 1 - ease(t, 0, 1.75) ** 1.5
        explode(k, 1 - ease(t, .35, 2.0) ** 1.6)
        shift(roots("External cables"), x=-170 * (1 - out(t, 2.1, 2.9)))
        shift(roots("Antenna cover"), y=300 * (1 - out(t, 1.9, 2.9)))
        s = math.exp(-max(0, t - 2) * 7) * math.sin(max(0, t - 2) * 60) * 1.2 if t > 2 else 0
        camera(orbit((172, 118), mix(700, 600, ease(t, 0, 3)), mix(-150, -128, t / 4), mix(380, 190, ease(t, 0, 2.6)) + s), (165, 108, mix(105, 84, ease(t, 0, 2.2)) + s), 31, 11)
        big_rig(t)
        lamp("edge", (W / 2 + 640, -480, 34), (W / 2, 0, 10), (700, 50), 2.4, WHITE)
        screen("rx", 10 + t, 1.6)
    return f


def s_map():
    reset(("External cables",))

    def f(t):
        u = ease(t, -1, 5)
        camera(mix((W / 2 - 190, -20, 190), (W / 2 + 60, -130, 190), u), mix((W / 2 - 30, 300, 168), (W / 2, 300, 146), u), 33, 5.6)
        lamp("rim", (W / 2, 560, 420), (W / 2, 140, 60), (700, 60), 5, COOL)
        screen("map", t, 1.7)
    return f


def s_hero():
    reset()
    glare(False)

    def f(t):
        cover(0, UP)
        u = ease(t, -1.5, 8.5)
        camera(orbit((190, 120), mix(560, 980, u), mix(-66, -30, u), mix(120, 300, u)), (mix(180, 215, u), mix(120, 190, u), mix(82, 95, u)), 36, 11)
        g = ease(t, 0, .25) * (1 + 1.2 * math.exp(-max(0, t - 4) * 4) * (t >= 4))
        big_rig(t, 1.15 * g)
        lamp("edge", (-330, -640, 34), (W / 2, 0, 10), (800, 50), 2.8 * g, WHITE)
        lamp("sweep", (mix(-500, 900, ease(t, .4, 4.2)), -60, 520), (mix(-60, 420, ease(t, .4, 4.2)), 100, 20), (60, 700), 7, WHITE).visible_glossy = False   # else a white bar crosses the display
        screen("rx", 11 + t, 1.7)
    return f


SHOTS = {            # name: (start in the film, length), seconds
    "sma": (0, 4, s_sma), "edge": (4, 4, s_edge), "open": (8, 4, s_open), "screen": (12, 4, s_screen),
    "explode": (16, 6, s_explode),
    "kraken": (22, 2, board_shot(["KrakenSDR"], (89, 168), (-118, -80), 215, 38)),
    "hackrf": (24, 2, board_shot(["HackRF Pro PCB"], (235, 176), (-62, -96), 150, 38)),
    "airspy": (26, 2, board_shot(["Airspy", "Proxmark3"], (222, 58), (-122, -86), 150, 36)),
    "flipper": (28, 2, board_shot(["Flipper Zero", "BLE", "LoRa", "Wi-Fi adapter"], (294, 94), (-66, -98), 158, 36, places={"Flipper Zero": (265, 76), "Wi-Fi": (265, 114), "LoRa": (324, 76), "BLE": (324, 108)})),
    "linux": (30, 2, board_shot(["Linux", "LTE + GNSS"], (62, 86), (-118, -82), 118, 38, light=.45)),
    "wiring": (32, 4, s_wiring), "cooling": (36, 4, s_cooling), "cover": (40, 4, s_cover), "silence": (44, 4, s_silence),
    "assemble": (48, 4, s_assemble), "map": (52, 4, s_map), "hero": (56, 8, s_hero),
}


def main():
    argv = sys.argv[1:]
    part, parts = 0, 1
    if "--part" in argv:
        i = argv.index("--part")
        part, parts = (int(v) for v in argv[i + 1].split("/"))
        del argv[i:i + 2]
    outdir = Path(argv[0])
    outdir.mkdir(parents=True, exist_ok=True)
    names = list(SHOTS) if argv[1] == "all" else argv[1].split(",")
    r, cy = scene.render, scene.cycles
    r.engine = "CYCLES"
    cy.samples = int(os.environ.get("SAMPLES", "16"))
    cy.use_adaptive_sampling, cy.adaptive_threshold = True, float(os.environ.get("NOISE", "0.05"))
    cy.adaptive_min_samples = 8
    cy.use_denoising, cy.denoiser = True, "OPENIMAGEDENOISE"
    cy.denoising_input_passes, cy.denoising_prefilter = "RGB_ALBEDO_NORMAL", "FAST"
    cy.denoising_quality = os.environ.get("DENOISE", "BALANCED")
    cy.max_bounces, cy.diffuse_bounces, cy.glossy_bounces = 5, 1, 3
    cy.transmission_bounces, cy.transparent_max_bounces = 4, 8
    cy.caustics_reflective = cy.caustics_refractive = False
    cy.sample_clamp_indirect = 3
    r.use_persistent_data = True
    r.use_motion_blur = False
    r.threads_mode, r.threads = "FIXED", int(os.environ.get("THREADS", os.cpu_count()))
    r.resolution_x, r.resolution_y = 1920, 804
    r.resolution_percentage = int(os.environ.get("PERCENT", "100"))
    r.image_settings.file_format, r.image_settings.compression = "PNG", 15
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.view_settings.exposure = float(os.environ.get("EXPO", "0.6"))
    for name in names:
        _, seconds, setup = SHOTS[name]
        a, b, st = 0, seconds * FPS, 1
        if len(argv) > 2:
            v = [int(x) for x in argv[2].split(":")]
            a, b, st = v[0], min(b, v[1]), v[2] if len(v) > 2 else 1
        todo = [k for k in range(a, b, st)[part::parts] if not (outdir / f"{name}_{k:04d}.png").exists()]
        if not todo:
            continue
        frame = setup()
        for k in todo:
            t0 = time.time()
            frame(k / FPS)
            cy.seed = k
            tmp = outdir / f"_{name}_{k:04d}.png"
            r.filepath = str(tmp)
            bpy.ops.render.render(write_still=True)
            tmp.rename(outdir / f"{name}_{k:04d}.png")
            print(f"DONE {name} {k} {time.time() - t0:.1f}s", flush=True)


main()
