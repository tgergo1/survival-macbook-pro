"""Surfaces: the node materials that make the model look like metal, glass, solder mask and flex.

mat() in geom.py makes the plain ones. These need textures, patterns or object coordinates. Patterns are
sized in millimetres on the part itself, so they keep their real scale in every view.
"""
import bpy

import textures
from geom import MM


def _new(name):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    return m, nt, next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")


class N:
    """Short hand for wiring shader nodes."""

    def __init__(self, nt):
        self.nt = nt

    def node(self, kind, inputs=None, **props):
        n = self.nt.nodes.new(kind)
        for k, v in props.items():
            setattr(n, k, v)
        for k, v in (inputs or {}).items():
            self.set(n.inputs[k], v)
        return n

    def set(self, sock, v):
        if isinstance(v, bpy.types.NodeSocket):
            self.nt.links.new(v, sock)
        else:
            sock.default_value = v

    def math(self, op, a, b=0.0, c=0.0):
        n = self.node("ShaderNodeMath", operation=op)
        for s, v in zip(n.inputs, (a, b, c)):
            self.set(s, v)
        return n.outputs[0]

    def xyz(self):
        """Object coordinates in millimetres."""
        c = self.node("ShaderNodeTexCoord").outputs["Object"]
        s = self.node("ShaderNodeSeparateXYZ", {"Vector": c})
        return [self.math("MULTIPLY", s.outputs[k], 1000.0) for k in range(3)]

    def mix(self, f, a, b):
        n = self.node("ShaderNodeMix", data_type="RGBA")
        for i, v in ((0, f), (6, a), (7, b)):
            self.set(n.inputs[i], v)
        return n.outputs[2]

    def bump(self, h, strength, dist_mm, normal=None):
        n = self.node("ShaderNodeBump", {"Height": h, "Strength": strength, "Distance": dist_mm * MM})
        if normal:
            self.set(n.inputs["Normal"], normal)
        return n.outputs["Normal"]

    def noise(self, scale, detail=4.0, vec=None):
        n = self.node("ShaderNodeTexNoise", {"Scale": scale, "Detail": detail})
        self.set(n.inputs["Vector"], vec or self.node("ShaderNodeTexCoord").outputs["Object"])
        return n.outputs["Fac"]


def srgb(*c):
    """0-255 sRGB to the linear colour Blender wants."""
    return tuple((v / 255 / 12.92 if v / 255 <= .04045 else ((v / 255 + .055) / 1.055) ** 2.4) for v in c)


def anodised(name, rgb, rough=0.42, grain=9000.0, strength=0.16, smudge=0.05):
    """Bead-blasted, anodised aluminium: a metal whose colour sits in the oxide, with a fine satin grain."""
    m, nt, p = _new(name)
    n = N(nt)
    p.inputs["Base Color"].default_value = (*rgb, 1)
    p.inputs["Metallic"].default_value = 1.0
    r = n.node("ShaderNodeMapRange", {"Value": n.noise(14.0, 5.0), "From Min": .3, "From Max": .7, "To Min": rough - smudge, "To Max": rough + smudge})
    n.set(p.inputs["Roughness"], r.outputs["Result"])
    n.set(p.inputs["Normal"], n.bump(n.noise(grain, 2.0), strength, 0.012))
    return m


def milled(name, rgb, rough=0.24, stepover=6.0, feed=0.4, strength=0.8):
    """Aluminium straight off the mill: overlapping arcs of the cutter in lanes, seen on faces that look up or down."""
    m, nt, p = _new(name)
    n = N(nt)
    p.inputs["Base Color"].default_value = (*rgb, 1)
    p.inputs["Metallic"].default_value = 1.0
    x, y, _ = n.xyz()
    t = n.math("SUBTRACT", n.math("PINGPONG", x, stepover / 2), 0.0)
    R = stepover * 0.62
    arc = n.math("SQRT", n.math("SUBTRACT", R * R, n.math("MULTIPLY", t, t)))
    wave = n.math("SINE", n.math("MULTIPLY", n.math("SUBTRACT", y, arc), 6.2832 / feed))
    lane = n.math("SINE", n.math("MULTIPLY", n.math("FLOOR", n.math("DIVIDE", x, stepover)), 12.9))
    up = n.math("GREATER_THAN", n.math("ABSOLUTE", n.node("ShaderNodeSeparateXYZ", {"Vector": n.node("ShaderNodeNewGeometry").outputs["True Normal"]}).outputs[2]), 0.9)
    n.set(p.inputs["Normal"], n.bump(n.math("MULTIPLY", wave, up), strength, 0.006, n.bump(n.noise(4000.0), 0.1, 0.006)))
    n.set(p.inputs["Roughness"], n.math("ADD", rough, n.math("MULTIPLY", lane, 0.025)))
    p.inputs["Anisotropic"].default_value = 0.35
    return m


def perforated(name, rgb, pitch, hole, rough=0.42):
    """A plate with a hexagonal field of small round holes (the Mac's speaker grilles)."""
    m, nt, p = _new(name)
    n = N(nt)
    x, y, _ = n.xyz()
    px, py = pitch, pitch * 1.7320508
    ds = []
    for o in (0.0, 0.5):                      # two rectangular lattices make one hexagonal one
        fx = n.math("SUBTRACT", n.math("FRACT", n.math("ADD", n.math("DIVIDE", x, px), o)), 0.5)
        fy = n.math("SUBTRACT", n.math("FRACT", n.math("ADD", n.math("DIVIDE", y, py), o)), 0.5)
        ds.append(n.math("SQRT", n.math("ADD", n.math("POWER", n.math("MULTIPLY", fx, px), 2.0), n.math("POWER", n.math("MULTIPLY", fy, py), 2.0))))
    d = n.math("MINIMUM", *ds)
    solid = n.node("ShaderNodeMapRange", {"Value": d, "From Min": hole / 2 - .03, "From Max": hole / 2 + .03}).outputs["Result"]
    n.set(p.inputs["Base Color"], n.mix(solid, (0.0015, 0.0015, 0.0015, 1), (*rgb, 1)))
    n.set(p.inputs["Metallic"], solid)
    n.set(p.inputs["Roughness"], n.math("SUBTRACT", 0.9, n.math("MULTIPLY", solid, 0.9 - rough)))
    n.set(p.inputs["Specular IOR Level"], n.math("MULTIPLY", solid, 0.5))
    n.set(p.inputs["Normal"], n.bump(solid, 0.6, 0.08))
    return m


def image(n, path, colour=True, vec=None, ext="CLIP"):
    im = bpy.data.images.load(str(path), check_existing=True)
    if not colour:
        im.colorspace_settings.name = "Non-Color"
    im.pack()
    t = n.node("ShaderNodeTexImage", image=im, extension=ext, interpolation="Cubic")
    if vec:
        n.set(t.inputs["Vector"], vec)
    return t


def planar(n, x0, y0, w, h, mirror=False):
    """Texture vector for a flat picture that covers x0, y0, w, h (mm, object coordinates)."""
    x, y, _ = n.xyz()
    u = n.math("DIVIDE", n.math("SUBTRACT", x, x0), w)
    if mirror:
        u = n.math("SUBTRACT", 1.0, u)
    return n.node("ShaderNodeCombineXYZ", {"X": u, "Y": n.math("DIVIDE", n.math("SUBTRACT", y, y0), h)}).outputs[0]


def keycaps(kb, x0, y0):
    """Black caps with a fine texture, white legends and the faint glow of the backlight."""
    m, nt, p = _new("Mac keycaps")
    n = N(nt)
    path = textures.save(textures.keyboard_legends(kb), "keyboard.png")
    ink = image(n, path, False, planar(n, x0, y0, kb["units"] * kb["pitch"], 6 * kb["row"])).outputs["Color"]
    up = n.math("GREATER_THAN", n.node("ShaderNodeSeparateXYZ", {"Vector": n.node("ShaderNodeNewGeometry").outputs["True Normal"]}).outputs[2], 0.8)
    f = n.math("MULTIPLY", ink, up)
    n.set(p.inputs["Base Color"], n.mix(f, (0.0065, 0.0065, 0.007, 1), (0.72, 0.73, 0.74, 1)))
    p.inputs["Roughness"].default_value = 0.5
    p.inputs["Emission Color"].default_value = (1, 1, 1, 1)
    n.set(p.inputs["Emission Strength"], n.math("MULTIPLY", f, 0.35))
    n.set(p.inputs["Normal"], n.bump(n.noise(7000.0, 2.0), 0.12, 0.01))
    return m


def display(w, h, strength=1.5):
    """The lit panel behind glossy glass. Coordinates: the panel object's own x (0..w) and y (0..h), in mm."""
    m, nt, p = _new("Mac display")
    n = N(nt)
    pic = image(n, textures.save(textures.display(), "display.png"), True, planar(n, 0, 0, w, h)).outputs["Color"]
    p.inputs["Base Color"].default_value = (0.002, 0.002, 0.002, 1)
    p.inputs["Roughness"].default_value = 0.035
    p.inputs["Specular IOR Level"].default_value = 0.2                # anti-reflective coating
    n.set(p.inputs["Emission Color"], pic)
    p.inputs["Emission Strength"].default_value = strength
    return m


def board(name, maps, rect, mirror=False, gloss=0.3):
    """Solder mask, exposed gold and silkscreen from textures.board_maps, for one side of a board."""
    m, nt, p = _new(name)
    n = N(nt)
    col, dat = maps
    x0, y0, x1, y1 = rect
    safe = "".join(c if c.isalnum() else "_" for c in name)
    vec = planar(n, x0, y0, x1 - x0, y1 - y0, mirror)
    n.set(p.inputs["Base Color"], image(n, textures.save(col, safe + "_colour.png"), True, vec, "EXTEND").outputs["Color"])
    s = n.node("ShaderNodeSeparateColor", {"Color": image(n, textures.save(dat, safe + "_data.png"), False, vec, "EXTEND").outputs["Color"]})
    metal, height, ink = (s.outputs[k] for k in range(3))
    n.set(p.inputs["Metallic"], metal)
    n.set(p.inputs["Roughness"], n.math("ADD", gloss, n.math("MULTIPLY", ink, 0.25)))
    n.set(p.inputs["Normal"], n.bump(height, 0.5, 0.035))
    p.inputs["Coat Weight"].default_value = 0.25
    p.inputs["Coat Roughness"].default_value = 0.12
    return m


def flex(name):
    """Polyimide flex with copper conductors at 0.5 mm pitch; needs a UV map in mm across the strip."""
    m, nt, p = _new(name)
    n = N(nt)
    uv = n.node("ShaderNodeSeparateXYZ", {"Vector": n.node("ShaderNodeUVMap", uv_map="strip").outputs[0]})
    c = n.math("ABSOLUTE", n.math("SUBTRACT", n.math("FRACT", n.math("DIVIDE", uv.outputs[0], 0.5)), 0.5))
    cu = n.node("ShaderNodeMapRange", {"Value": c, "From Min": .27, "From Max": .33, "To Min": 1.0, "To Max": 0.0}).outputs["Result"]
    n.set(p.inputs["Base Color"], n.mix(cu, (*srgb(158, 96, 34), 1), (*srgb(214, 150, 78), 1)))
    n.set(p.inputs["Metallic"], n.math("MULTIPLY", cu, 0.55))
    p.inputs["Roughness"].default_value = 0.34
    p.inputs["Coat Weight"].default_value = 0.6
    p.inputs["Coat Roughness"].default_value = 0.1
    n.set(p.inputs["Normal"], n.bump(cu, 0.4, 0.02))
    return m


def wood(path_dir, name, size_mm):
    """Table top from a Poly Haven texture set (CC0), at its real size."""
    m, nt, p = _new("Table " + name)
    n = N(nt)
    x, y, _ = n.xyz()
    vec = n.node("ShaderNodeCombineXYZ", {"X": n.math("DIVIDE", x, size_mm), "Y": n.math("DIVIDE", y, size_mm)}).outputs[0]
    n.set(p.inputs["Base Color"], image(n, path_dir / f"{name}_diff_4k.jpg", True, vec, "REPEAT").outputs["Color"])
    n.set(p.inputs["Roughness"], image(n, path_dir / f"{name}_rough_4k.jpg", False, vec, "REPEAT").outputs["Color"])
    nm = n.node("ShaderNodeNormalMap", {"Strength": 0.6})
    n.set(nm.inputs["Color"], image(n, path_dir / f"{name}_nor_gl_4k.jpg", False, vec, "REPEAT").outputs["Color"])
    n.set(p.inputs["Normal"], nm.outputs[0])
    return m


def sleeve(name, length):
    """Shrink sleeve of a supercapacitor cell: printed all round, with a stripe on the negative side."""
    m, nt, p = _new(name)
    n = N(nt)
    x, y, z = n.xyz()
    u = n.math("ADD", n.math("DIVIDE", n.math("ARCTAN2", y, x), 6.283185), 0.5)
    v = n.math("ADD", n.math("DIVIDE", z, length), 0.5)
    vec = n.node("ShaderNodeCombineXYZ", {"X": n.math("SUBTRACT", 1.0, v), "Y": u}).outputs[0]
    n.set(p.inputs["Base Color"], image(n, textures.save(textures.cell_sleeve(length), "cell_sleeve.png"), True, vec, "EXTEND").outputs["Color"])
    p.inputs["Roughness"].default_value = 0.3
    p.inputs["Coat Weight"].default_value = 0.4
    n.set(p.inputs["Normal"], n.bump(n.noise(160.0, 2.0), 0.15, 0.1))
    return m
