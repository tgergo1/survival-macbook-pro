"""Small parts and markings that make the boards and blowers look like the real things.

The boards' outlines, big parts, connectors and holes come from sled_config.py and are engineering data. What
is added here is for looks: chip leads, passives, laser marks, solder mask artwork. No maker publishes the
placement of these on most boards, so it is invented (from a fixed seed). check_model.py checks that none of it
touches anything, and leaves it out of every other rule.
"""
import math
import random

import bpy
import mathutils

import looks
import textures
from geom import MM, join, mesh_obj, prism, rbox
from sled_config import LEADS, PCB_T, PCB_TOP, PCB_Z0

# Laser marks: board -> one text per chip, in the order of `chips` in sled_config.py. Only part numbers the design names.
MARKS = {
    "Airspy HF+": ["ATSAM3U1C"],                                   # on the back
    "Wi-Fi": ["MT7612U"],
    "Proxmark3": ["XC2S30\nVQ100", "AT91SAM7\nS512"],
    "BLE sniffer": ["nRF52840"],
}
# The dock's parts by their names in the circuit diagram
DOCK_MARKS = {"U2": "TPS26750", "U6": "TPS26750", "U12": "TPS26750", "U15": "LM5177", "U17": "LM5177", "U20": "STM32\nG0B1", "U32": "USB2514B", "L1": "4.7 uH", "L2": "6.8 uH", "C14": "22 63V", "C96": "22 63V", "C97": "22 63V"}
CANS = {"KrakenSDR": [f"CH{i}" for i in range(5)], "LTE + GNSS": ["QUECTEL\nEG25-G"], "LoRa": ["RAK4630"]}
# The same for our small boards, by the start of the board's name
OWN_MARKS = {
    "USB 2.0 hub": {"U1": "USB HUB", "U4": "PCA9535", "U23": "EMC2303"}, "LTE + GNSS": {"U4": "USB2514B", "U5": "UART"},
    "Flipper Zero": {"U1": "STM32\nWB55RG", "U2": "CC1101", "U5": "ST25R\n3916B"},
    "HackRF front end": {"U1": "PE42442", "U2": "PE42442", "U5": "ADL5904", "U9": "HMC849A", "U10": "TCA9534A"},
}
_LAYOUT, _M = {}, {}


def _known(spec):
    return DOCK_MARKS if spec["name"].startswith("Dock") else _of(OWN_MARKS, spec["name"]) or {}


def _mats():
    if not _M:
        from geom import mat
        _M.update(
            cap=mat("Ceramic capacitor", looks.srgb(150, 112, 76), 0.0, 0.45), res=mat("Chip resistor", (0.012, 0.012, 0.013), 0.0, 0.3, coat=0.5),
            tin=mat("Tinned terminals", (0.72, 0.72, 0.70), 1.0, 0.32), ind=mat("Moulded inductor", (0.05, 0.05, 0.053), 0.25, 0.6),
            xtal=mat("Crystal lid", (0.66, 0.62, 0.54), 1.0, 0.24), ink=mat("Laser mark", (0.34, 0.34, 0.34), 0.0, 0.7),
            etch=mat("Laser mark on tin", (0.13, 0.13, 0.13), 0.4, 0.6), led=mat("LED", (0.85, 0.84, 0.72), 0.0, 0.25, coat=1.0),
            white=mat("White print", (0.75, 0.75, 0.75), 0.0, 0.6))
    return _M


def package(spec, key, k, M):
    """Material of a board's k-th part: ceramic capacitors and resistors look unlike chips where the layout says which is which."""
    ref = spec[key][k] if key in spec else "U"
    small = {"C": "cap", "R": "res", "D": "res", "T": "res", "L": "ind", "Y": "xtal"}.get(ref[0])
    return M["chip"] if not small or (ref in ("C14", "C96", "C97") and spec["name"].startswith("Dock")) else _mats()[small]


def _of(table, name):
    return next((v for k, v in table.items() if name.startswith(k)), [])


def layout(spec, holes, usbc_ports):
    """Places for the small parts on the chip side: [(kind, x, y, w, d, h, turned)], clear of chips, holes and the pocket wall."""
    name = spec["name"]
    if "refs" in spec:                       # its small parts are in the list of chips, each at its real place
        return []
    if name in _LAYOUT:
        return _LAYOUT[name]
    rnd = random.Random(name)
    x0, y0, x1, y1 = spec["rect"]
    taken = [(cx - w / 2 - 1.3, cy - d / 2 - 1.3, cx + w / 2 + 1.3, cy + d / 2 + 1.3) for cx, cy, w, d, _ in [*spec.get("chips", ()), *spec.get("cans", ())]]
    taken += [(hx - 3.4, hy - 3.4, hx + 3.4, hy + 3.4) for hx, hy in holes] + [tuple(v + s for v, s in zip(w, (-1, -1, 1, 1))) for w in spec.get("windows", ())]
    taken += [(min(e[0] for e in ends) - 0.7, min(e[1] for e in ends) - 0.7, max(e[0] for e in ends) + 0.7, max(e[1] for e in ends) + 0.7)   # coil leads come up here
              for q in LEADS if not q["conn"] for p, o in q["pts"][-1:] for ends in [[(p[0] + k * o[0], p[1] + k * o[1]) for k in range(q["n"])]]]
    if name.startswith("Kraken"):
        taken.append((x0, 191, x1, 215))                             # the isothermal bar runs here
    out = []

    def put(kind, x, y, w, d, h, gap=0.35):
        turned = rnd.random() < .5
        a, b = (d, w) if turned else (w, d)
        q = (x - a / 2 - gap, y - b / 2 - gap, x + a / 2 + gap, y + b / 2 + gap)
        if q[0] < x0 + 2.3 or q[2] > x1 - 2.3 or q[1] < y0 + 2.3 or q[3] > y1 - 2.3:
            return False
        if any(q[0] < t[2] and t[0] < q[2] and q[1] < t[3] and t[1] < q[3] for t in taken):
            return False
        taken.append(q)
        out.append((kind, x, y, w, d, h, turned))
        return True

    for i, (cx, cy, w, d, h) in enumerate(spec.get("chips", ())):    # decoupling capacitors and resistors round every chip
        if w < 3.4:
            continue
        for _ in range(int(9 * (w + d))):
            a = rnd.uniform(0, 2 * math.pi)
            r = rnd.uniform(1.0, 1.75)
            put(rnd.choice(("cap", "cap", "res")), cx + math.cos(a) * r * (w / 2 + 1.6), cy + math.sin(a) * r * (d / 2 + 1.6), 1.0, 0.5, 0.5)
        if w > 5:
            for _ in range(20):
                if put("xtal", cx + rnd.uniform(-1, 1) * (w + 5), cy + rnd.uniform(-1, 1) * (d + 5), 3.2, 2.5, 0.7):
                    break
    area = (x1 - x0) * (y1 - y0) * spec.get("density", 1.0)
    for kind, n, w, d, h in (("ind", area / 260, 3.0, 3.0, 0.9), ("soic", area / 420, 3.0, 1.6, 0.85), ("cap", area / 60, 1.6, 0.8, 0.8), ("led", 3, 1.6, 0.8, 0.6)):
        for _ in range(int(n) + 1):
            put(kind, rnd.uniform(x0, x1), rnd.uniform(y0, y1), w, d, h)
    for _ in range(int(area / 45)):                                  # rows of small passives
        x, y, k, along = rnd.uniform(x0, x1), rnd.uniform(y0, y1), rnd.choice((2, 3, 4, 6)), rnd.random() < .5
        kind = rnd.choice(("cap", "res"))
        for j in range(k):
            put(kind, x + (j * 1.9 if along else 0), y + (0 if along else j * 1.9), 1.0, 0.5, 0.45 if kind == "cap" else 0.35)
    _LAYOUT[name] = out
    return out


def artwork(pcb, art, rect, mask, holes, z0, z1, parts_):
    """Solder mask, copper and print on both faces of a board (before anything is joined to it)."""
    mask = {"pcb": "green", "pcb_black": "black", "pcb_purple": "purple"}.get(mask, mask)
    x0, y0, x1, y1 = rect
    name, what = art
    w, h = x1 - x0, y1 - y0
    size = min(2.6, w / len(name) / 0.95, h / 5)
    ty = y1 - max(3.2, h * .2)
    silk = [((x0 + x1) / 2, ty, name, size), ((x0 + x1) / 2, ty - size * 1.5, what, size * .55)]
    pads, boxes = [], []
    for kind, x, y, a, b, _, turned in parts_:
        if turned:
            a, b = b, a
        if kind in ("cap", "res", "led"):
            e = .32
            pads += ([(x - a / 2 - .15, y - b / 2 - .05, x - a / 2 + e, y + b / 2 + .05), (x + a / 2 - e, y - b / 2 - .05, x + a / 2 + .15, y + b / 2 + .05)] if not turned
                     else [(x - a / 2 - .05, y - b / 2 - .15, x + a / 2 + .05, y - b / 2 + e), (x - a / 2 - .05, y + b / 2 - e, x + a / 2 + .05, y + b / 2 + .15)])
        else:
            boxes.append((x - a / 2 - .3, y - b / 2 - .3, x + a / 2 + .3, y + b / 2 + .3))
    seed = sum(map(ord, name))
    keep = [(x0, ty - size * 2.4, x1, ty + size)]
    back = looks.board(f"{name} back", textures.board_maps(rect, mask, holes, silk=silk, seed=seed), rect)
    front = looks.board(f"{name} chip side", textures.board_maps(rect, mask, holes, pads=pads, outlines=boxes, seed=seed + 1, mirror=True), rect, mirror=True)
    assign(pcb, back, front)


def assign(ob, back, front, zmin=None):
    me = ob.data
    k = len(me.materials)
    me.materials.append(back)
    me.materials.append(front)
    for f in me.polygons:
        if abs(f.normal.z) > 0.95:
            f.material_index = k if f.normal.z > 0 else k + 1


class Bag:
    """Collects boxes per material and turns each lot into one object."""

    def __init__(self):
        self.lots = {}

    def box(self, m, x0, y0, z0, x1, y1, z1):
        self.lots.setdefault(m, []).append((min(x0, x1), min(y0, y1), z0, max(x0, x1), max(y0, y1), z1))

    def flush(self, name, c, bevel=0.0):
        out = []
        for m, boxes in self.lots.items():
            vs, fs = [], []
            for a in boxes:
                k = len(vs)
                vs += [(a[i] * MM, a[j] * MM, a[q] * MM) for q in (2, 5) for i, j in ((0, 1), (3, 1), (3, 4), (0, 4))]
                fs += [tuple(k + i for i in f) for f in ((3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7))]
            me = bpy.data.meshes.new(f"{name} {m}")
            me.from_pydata(vs, [], fs)
            me.materials.append(_mats()[m])
            ob = bpy.data.objects.new(f"{name} {m}", me)
            c.objects.link(ob)
            ob["cosmetic"] = True
            out.append(ob)
        return out


def text(s, x, y, z, size, c, material, down=False, name="Mark", spin=0.0):
    """Flat lettering, `size` mm high capitals, 0.01 mm proud of a face at height z that looks up (or down)."""
    cu = bpy.data.curves.new(name, "FONT")
    cu.body = s
    cu.size = size * 1.38 * MM
    cu.align_x = cu.align_y = "CENTER"
    cu.space_line = 0.95
    for f in textures.FONTS["medium"]:
        try:
            cu.font = bpy.data.fonts.load(f, check_existing=True)
            break
        except RuntimeError:
            continue
    tmp = bpy.data.objects.new(name, cu)
    c.objects.link(tmp)
    me = bpy.data.meshes.new_from_object(tmp.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    bpy.data.objects.remove(tmp, do_unlink=True)
    m = mathutils.Matrix.Translation((x * MM, y * MM, (z - .01 if down else z + .01) * MM)) @ mathutils.Matrix.Rotation(spin, 4, "Z")
    if down:
        m = m @ mathutils.Matrix.Rotation(math.pi, 4, "Y")
    me.transform(m)
    me.materials.clear()
    me.materials.append(material)
    ob = bpy.data.objects.new(name, me)
    c.objects.link(ob)
    ob["cosmetic"] = True
    return ob


def fit(s, w, d):
    lines = s.split("\n")
    return min(w * .8 / max(len(q) for q in lines) / .78, d * .7 / (1.5 * len(lines)), 2.4)


def populate(board, spec, parts_, c, M, stage):
    """Leads, marks and passives of one board; they move with the board."""
    m, name, bag = _mats(), spec["name"], Bag()
    Z = PCB_Z0
    new = []
    for kind, x, y, a, b, h, turned in parts_:
        def q(m_, u0, v0, u1, v1, z0, z1):
            (bag.box(m_, x + v0, y + u0, z0, x + v1, y + u1, z1) if turned else bag.box(m_, x + u0, y + v0, z0, x + u1, y + v1, z1))
        if kind in ("cap", "res", "led"):
            e = a * .22
            q(kind, -a / 2 + e, -b / 2 + .01, a / 2 - e, b / 2 - .01, Z - h + .01, Z)
            q("tin", -a / 2, -b / 2, -a / 2 + e, b / 2, Z - h, Z)
            q("tin", a / 2 - e, -b / 2, a / 2, b / 2, Z - h, Z)
        elif kind == "soic":
            q("res", -a / 2, -b / 2 + .1, a / 2, b / 2 - .1, Z - h, Z - .08)
            for k in range(3):
                for s in (-1, 1):
                    q("tin", -a / 2 + .5 + k * .95 - .2, s * (b / 2 - .12), -a / 2 + .5 + k * .95 + .2, s * (b / 2 + .45), Z - .2, Z)
        else:
            q(kind, -a / 2, -b / 2, a / 2, b / 2, Z - h, Z - .05)
    refs, back = spec.get("refs"), spec.get("back_refs")
    marks = [_known(spec).get(r, "") for r in refs] if refs is not None else _of(MARKS, name)
    for i, (cx, cy, w, d, h) in enumerate(spec.get("chips", ())):
        quad = name.startswith("Proxmark3")                          # leaded quad flat packs: VQ100, LQFP-64
        if w >= 3.4 and not (w == 10 and h == 3.0) and (not refs or refs[i][0] == "U"):
            pitch, out = 0.5, (1.0 if quad else .0)
            for along, across, turn in ((w, d, 0), (d, w, 1)):
                n = int((along - (1.6 if quad else .9)) / pitch)
                for k in range(n + 1):
                    t = -n * pitch / 2 + k * pitch
                    for s in (-1, 1):
                        a0, a1 = s * (across / 2 - .05), s * (across / 2 + (out if quad else .06))
                        z0 = Z - (.2 if quad else .22)
                        u = (cx + t - .11, cy + a0, z0, cx + t + .11, cy + a1, Z) if not turn else (cx + a0, cy + t - .11, z0, cx + a1, cy + t + .11, Z)
                        bag.box("tin", *u)
        s = marks[i] if i < len(marks) else ""
        if s:
            new.append(text(s, cx, cy, Z - h, fit(s, w, d), c, m["ink"], True, f"Mark {s.split()[0]} ({name[:18]})"))
        if w >= 3.4 and (not refs or refs[i][0] == "U"):              # pin 1 dot
            r = min(.35, w * .05)
            bag.box("ink", cx + w / 2 - .6 - r, cy + d / 2 - .6 - r, Z - h - .01, cx + w / 2 - .6 + r, cy + d / 2 - .6 + r, Z - h)
    for i, (cx, cy, w, d, h) in enumerate(spec.get("back_chips", ())):    # leaded quad flat pack, 0.5 mm pitch: LQFP-100
        s = _known(spec).get(back[i], "") if back else marks[i]
        if s:
            new.append(text(s, cx, cy, PCB_TOP + h, fit(s, w, d), c, m["ink"], False, f"Mark {s.split()[0]} ({name[:18]})"))
        if back and not (back[i] == "U20" and name.startswith("Dock")):
            continue
        n = int((w - 1.6) / .5)
        for k in range(n + 1):
            t = -n * .25 + k * .5
            for s_ in (-1, 1):
                a0, a1 = s_ * (w / 2 - .05), s_ * (w / 2 + 1.0)
                bag.box("tin", cx + t - .11, cy + a0, PCB_TOP, cx + t + .11, cy + a1, PCB_TOP + .2)
                bag.box("tin", cx + a0, cy + t - .11, PCB_TOP, cx + a1, cy + t + .11, PCB_TOP + .2)
    for i, (cx, cy, w, d, h) in enumerate(spec.get("cans", ())):
        s = (_of(CANS, name) + [""] * 9)[i]
        if s:
            new.append(text(s, cx, cy, Z - h, min(fit(s, w, d), 2.6), c, m["etch"], True, f"Mark {s.split()[0]} ({name[:18]})"))
        k = -w / 2 + 1.5                                              # solder tabs round the foot of the can
        while k < w / 2 - 1:
            for s_ in (-1, 1):
                bag.box("tin", cx + k - .4, cy + s_ * (d / 2 - .02), Z - .12, cx + k + .4, cy + s_ * (d / 2 + .3), Z)
            k += 3.0
    new += bag.flush(f"Small parts ({name})", c)
    for o in new:
        o.parent = board
        o.matrix_parent_inverse = board.matrix_world.inverted()


def module_marks(ob, chips, z, c):
    """Part numbers on the Linux module's chips, which look down."""
    m = _mats()
    for mark, cx, cy, w, d, h in chips:
        o = text(mark, cx, cy, z - h, fit(mark, w, d), c, m["etch" if mark == "BCM2712" else "ink"], True, f"Mark {mark} (Linux module)")
        o.parent = ob
        o.matrix_parent_inverse = ob.matrix_world.inverted()


def hackrf_surfaces(ob, size, pcb_t):
    """The HackRF's KiCad model comes without surface data: say which materials are metal, and dress the bare laminate."""
    w, d = size
    rect = (-w / 2, -d / 2, w / 2, d / 2)
    look = {f"mat_{k}": (1, .3) for k in (0, 3, 11, 12, 13, 14, 23, 25, 26)}
    for m in ob.data.materials:
        p = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        for k in ("Metallic", "Roughness"):
            for l in list(p.inputs[k].links):
                m.node_tree.links.remove(l)
        p.inputs["Metallic"].default_value, p.inputs["Roughness"].default_value = look.get(m.name.split(".")[0], (0, .45))
    pcb = next(i for i, m in enumerate(ob.data.materials) if m.name.split(".")[0] == "mat_28")
    zt = max(v.co.z for v in ob.data.vertices)
    silk = [(0, -d / 2 + 9, "HackRF Pro", 3.0), (0, -d / 2 + 4.6, "Great Scott Gadgets", 1.5)]
    back = looks.board("HackRF back", textures.board_maps(rect, "green", silk=silk, seed=1, traces=60), rect)
    front = looks.board("HackRF chip side", textures.board_maps(rect, "green", seed=2, mirror=True), rect, mirror=True)
    k = len(ob.data.materials)
    ob.data.materials.append(back)
    ob.data.materials.append(front)
    for f in ob.data.polygons:
        if f.material_index == pcb and abs(f.normal.z) > .95:
            z = f.center.z
            if abs(z) < .05 * MM:
                f.material_index = k
            elif abs(z + pcb_t * MM) < .1 * MM:
                f.material_index = k + 1


def blower_marks(f, cx, cy, z_wheel, z_base, c, M, stage):
    """Label on the hub, screws at the corners of the housing and the lead."""
    m = _mats()
    r = f["inlet_r"] * .5
    maker, part = f["part"].split(" ", 1)
    text(maker.upper(), cx, cy + r * .32, z_wheel, r * .24, c, m["white"], name=f"Label ({f['name']})")
    text(part if len(part) < 9 else part[:9], cx, cy - r * .02, z_wheel, r * .15, c, m["white"], name=f"Label part ({f['name']})")
    text("5 V DC", cx, cy - r * .36, z_wheel, r * .15, c, m["white"], name=f"Label volts ({f['name']})")
