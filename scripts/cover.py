"""The antenna cover: a flat panel with every antenna in it, its hinge behind the Mac, and the rail that plugs it into the sled.

Called by build_sled.py. Everything that turns hangs on one empty at the hinge axis: rotation 0 = open (flat on the table behind
the screen), 180 degrees = closed (on the Mac's closed lid). Panel coordinates (x, v, w): see COVER in sled_config.py."""
import json
import math

import bpy  # must be imported before bmesh/mathutils
import bmesh
import mathutils

import parts
from geom import MM, apply_tf, boolean, boolean_cut, cut_many, cyl, join, lathe, link, mesh_obj, place, poly_curve, polyline_length, prism, rbox, rounded_rect, rounded_slab
from sled_config import (
    COAX_D, COAX_R, COVER, COVER_ELEMENTS, COVER_FEEDS, COVER_PRINTS, COVER_WHIPS, D, FOOT_H, GNSS_LNA, HEADING_JACK, HF_LOOP, LANES, MAC_Z, RAIL, SMA_X,
    W, WHIP, WHIP_SETTINGS, Z_HIGH, Z_SMA,
)

C = COVER
HY, HZ = C["hinge_y"], C["hinge_z"]
W0, W1 = C["w"]                          # inner and outer face, off the axis plane
(X0, X1), (V0, V1) = C["x"], C["v"]
YZX = mathutils.Matrix(((0, 0, 1, 0), (1, 0, 0, 0), (0, 1, 0, 0), (0, 0, 0, 1)))      # a prism's (u, v, height) -> (y, z, x)
RIM, SKIN = C["rim"], C["skin"]
CABLE_Z = -W1 + SKIN + COAX_R + 0.1      # the cables' layer, on the outer skin (all z here with the cover open, from the axis)
CORE = (-W1 + SKIN + C["cable_w"] - 0.7, -W0 - SKIN - 0.05)
NINE_R = 2.04                            # the same for the rail's nine cables
HARNESS_R = 2.45                         # 14 coax cables, loose, 1.13 mm each
BEND = 6.5                               # of the harness: its innermost cable still bends to 4 mm
DENSITY = {"Cover tray": 1.9, "Cover inner skin": 1.9, "Cover core": 0.075, "Cover whip": 7.5, "Cover hinge base": 2.7, "Cover bracket": 2.7, "Hinge pin": 7.9,
           "Cover rail": 1.25, "Cover plug": 8.0, "Cover coax": 3.0, "Cover harness": 2.2, "Cover clamp": 1.4, "Cover foot": 1.1, "Cover pad": 0.3,
           "Antenna element": 8.9, "HF loop": 8.9, "HF amplifier": 2.0, "GNSS amplifier": 2.0}          # g/cm3
WHIP_G = 7.0                             # a hollow telescopic whip with its knuckle (typical); the model draws it solid


def hull(pts):
    """Convex outline, counter-clockwise."""
    pts = sorted(set((round(a, 5), round(b, 5)) for a, b in pts))

    def half(q):
        out = []
        for p in q:
            while len(out) > 1 and (out[-1][0] - out[-2][0]) * (p[1] - out[-2][1]) - (out[-1][1] - out[-2][1]) * (p[0] - out[-2][0]) <= 1e-9:
                out.pop()
            out.append(p)
        return out[:-1]
    return half(pts) + half(pts[::-1])


def disc(y, z, r, n=48):
    return [(y + r * math.cos(2 * math.pi * k / n), z + r * math.sin(2 * math.pi * k / n)) for k in range(n)]


def box(y0, z0, y1, z1):
    return [(y0, z0), (y1, z0), (y1, z1), (y0, z1)]


def arc(p, q, r, n=10):
    """Points of a quarter circle that starts along unit vector p and ends along q, from the origin."""
    p, q = mathutils.Vector(p), mathutils.Vector(q)
    return [p * r * math.sin(math.pi / 2 * k / n) + q * r * (1 - math.cos(math.pi / 2 * k / n)) for k in range(1, n + 1)]


def ease(t):
    return (1 - math.cos(math.pi * t)) / 2


def build(M, coll, C_FAST, C_STAGE, screw, T, lengths):
    c_cov = coll("Antenna cover")
    c_up = coll("Cover whips raised")
    c_shut = coll("Cover straps")
    hinge = bpy.data.objects.new("Cover hinge", None)
    c_cov.objects.link(hinge)
    hinge.location = (0, HY * MM, HZ * MM)

    def solid(name, prof, x0, x1, m, c=C_STAGE):
        """(y, z) outline, extruded along x."""
        ob = prism(name, prof, x0, x1, m, c)
        ob.data.transform(YZX)
        return ob

    def turning(ob):
        ob.parent = hinge
        return ob

    shell = M["cover"]
    # ---------------------------------------------------------------- tray: outer skin, rim, the two hinge ears
    tray = rounded_slab("Cover tray (glass fibre)", X0, V0, X1, V1, -W1, -W0, C["r"], 1.6, 0.5, shell, c_cov, seg=14)
    for (e0, e1), tab in zip(C["ear_x"], ((C["ear_x"][0][0], 20.0), (W - 20.0, C["ear_x"][1][1]))):
        ear = solid("ear", hull(disc(0, 0, C["ear_r"]) + box(V0, -W1 + 0.6, 32.0, -W0 - 0.3)), e0, e1, shell)
        boolean(tray, ear, op="UNION")
        tab_ = rbox("tab", tab[0], V0 + 0.4, -W1, tab[1], C["ear_v"], -W0, shell, C_STAGE, r=5.0)
        apply_tf(tab_)
        boolean(tray, tab_, op="UNION")
    ex0, ex1 = C["ear_x"][1]
    far = [p for p in rounded_rect(X0 + RIM, V0 + RIM, X1 - RIM, V1 - RIM, C["r"] - RIM, 14) if p[1] > (V0 + V1) / 2]
    inside = prism("cut", [(X0 + RIM, V0 + RIM), (X1 - RIM, V0 + RIM)] + far, -W1 + SKIN, 0, None, C_STAGE)          # square next to the ears, where the cables turn
    way = rbox("cut", W - 6.0, 21.6, -W1 + SKIN, ex1 - 1.0, 42.0, CORE[0] - 0.1, None, C_STAGE)                      # the cables' way from the ear into the panel
    ear_in = solid("cut", hull(disc(0, 0, C["ear_r"] - 1.0) + box(21.6, -W1 + SKIN, 30.9, -W0 - 1.2)), ex0 + 1.2, ex1 - 0.7, None)
    bore = cyl("cut", ex0, 0, 0, C["pin"][0] + 0.02, 6.0, None, C_STAGE, axis="X", verts=48)
    px = C["pin_left"]
    bore_l = cyl("cut", (px[1] - 0.02 + 0.0) / 2, 0, 0, px[0] + 0.02, 0.0 - px[1] + 0.02, None, C_STAGE, axis="X", verts=40)
    for o in (inside, way, bore, bore_l):
        apply_tf(o)
    for o in (inside, way, ear_in, bore, bore_l):
        boolean_cut(tray, o)
    turning(tray)

    # ---------------------------------------------------------------- foam core and printed inner skin, with a trough for every whip
    core = rbox("Cover core (rigid foam)", X0 + RIM, V0 + RIM, CORE[0], X1 - RIM, V1 - RIM, CORE[1], M["foam_white"], c_cov, r=C["r"] - RIM, seg=14)
    skin = rbox("Cover inner skin (printed)", X0 + RIM, V0 + RIM, -W0 - SKIN, X1 - RIM, V1 - RIM, -W0, M["cover_in"], c_cov, r=C["r"] - RIM, seg=14)
    for o in (core, skin):
        apply_tf(o)
    kr, half, floor_ = WHIP["knuckle_r"] + WHIP["room"], WHIP["d"] / 2 + WHIP["room"], -W0 - WHIP["trough"]
    DIRS = {"+x": (1, 0), "-x": (-1, 0), "-v": (0, -1), "+v": (0, 1)}
    cuts, whips = [], []
    zc = -W0 - 0.35 - WHIP["d"] / 2
    for feed, x, v, way_ in COVER_WHIPS:
        dx, dv = DIRS[way_]
        L = WHIP["closed"] + WHIP["room"]
        x2, v2 = x + dx * L, v + dv * L
        for z0, z1 in ((floor_, -W0 + 1),):
            a_ = rbox("cut", min(x, x2) - abs(dv) * half, min(v, v2) - abs(dx) * half, z0, max(x, x2) + abs(dv) * half, max(v, v2) + abs(dx) * half, z1, None, C_STAGE)
            b_ = cyl("cut", x, v, (z0 + z1) / 2, kr, z1 - z0, None, C_STAGE, verts=40)
            g_ = cyl("cut", x + dx * (L - 8), v + dv * (L - 8), (z0 + z1) / 2, 8.0, z1 - z0, None, C_STAGE, verts=40)       # finger well at the tip
            for o in (a_, b_, g_):
                apply_tf(o)
                cuts.append(o)
        # folded: foot, knuckle and the closed tube, lying in the trough
        foot = lathe("w", [(0, floor_), (WHIP["knuckle_r"], floor_), (WHIP["knuckle_r"], floor_ + 1.0), (0, floor_ + 1.0)], M["steel"], C_STAGE, seg=32)
        foot.data.transform(mathutils.Matrix.Translation((x * MM, v * MM, 0)))
        ball = cyl("w", x, v, zc, 2.3, WHIP["knuckle_r"] * 1.6, M["steel"], C_STAGE, axis="Y" if dx else "X", verts=28)
        apply_tf(ball)
        n = WHIP["closed"]
        tube = lathe("w", [(0, 0), (2.3, 0), (2.5, 0.4), (2.5, n - 7), (2.2, n - 6.6), (2.2, n - 5), (2.5, n - 4.6), (2.5, n - 0.6), (1.9, n), (0, n)], M["chrome"], C_STAGE, seg=28)
        tube.data.transform(mathutils.Vector((0, 0, 1)).rotation_difference(mathutils.Vector((dx, dv, 0))).to_matrix().to_4x4())
        tube.data.transform(mathutils.Matrix.Translation((x * MM, v * MM, zc * MM)))
        w_ = join([foot, ball, tube], f"Cover whip ({feed})")
        link(w_, c_cov)
        whips.append(turning(w_))
        # raised, at its 434 MHz setting
        h = WHIP_SETTINGS[434] if feed != "HackRF" else 200.0
        base = zc
        up = [lathe("w", [(0, floor_), (WHIP["knuckle_r"], floor_), (WHIP["knuckle_r"], floor_ + 1.0), (0, floor_ + 1.0)], M["steel"], C_STAGE, seg=32),
              cyl("w", 0, 0, zc, 2.3, WHIP["knuckle_r"] * 1.6, M["steel"], C_STAGE, axis="Y" if dx else "X", verts=28)]
        apply_tf(up[1])
        z, left, rr = base, h, 2.5
        for k in range(5):
            seg = min(left, 100.0 if k == 0 else 93.0) if k < 4 else left
            if k == 0 and h > WHIP["closed"]:
                seg = 100.0
            if seg <= 0.5:
                break
            up.append(lathe("w", [(0, z), (rr, z), (rr, z + seg - 0.4), (rr - 0.3, z + seg), (0, z + seg)], M["chrome"], C_STAGE, seg=28))
            z, left, rr = z + seg, left - seg, rr - 0.4
        up.append(lathe("w", [(0, z), (2.4, z), (2.4, z + 4), (1.8, z + 5), (0, z + 5)], M["chrome"], C_STAGE, seg=28))
        u_ = join(up, f"Raised whip ({feed})")
        u_.data.transform(mathutils.Matrix.Translation((x * MM, v * MM, 0)))
        link(u_, c_up)
        turning(u_)

    # ---------------------------------------------------------------- printed antennas, between the inner skin and the foam
    zt = -W0 - SKIN
    el = []
    for q in COVER_ELEMENTS:
        el.append(rbox(f"Antenna element ({q[0]})", q[1], q[2], zt - 0.04, q[3], q[4], zt, M["copper"], c_cov))
    for feed, x0, v0, x1, v1, _ in COVER_PRINTS:
        if feed == "LTE":
            xc, vc = (x0 + x1) / 2, (v0 + v1) / 2
            tie = [prism("e", p, zt - 0.04, zt, M["copper"], C_STAGE) for p in ([(x0, v0), (xc - 1.5, vc - 2.5), (xc - 1.5, vc + 2.5), (x0, v1)], [(xc + 1.5, vc - 2.5), (x1, v0), (x1, v1), (xc + 1.5, vc + 2.5)])]
            ob = join(tie, f"Antenna element ({feed})")
            link(ob, c_cov)
        else:
            ob = rbox(f"Antenna element ({feed})", x0, v0, zt - 0.04, x1, v1, zt, M["copper"], c_cov)
        el.append(ob)
    (lx0, lx1), (lv0, lv1), tw = HF_LOOP["x"], HF_LOOP["v"], HF_LOOP["trace"]
    loop = rbox("HF loop (Airspy HF+)", lx0, lv0, zt - 0.04, lx1, lv1, zt, M["copper"], c_cov, r=10.0, seg=12)
    apply_tf(loop)
    hole = rbox("cut", lx0 + tw, lv0 + tw, zt - 1, lx1 - tw, lv1 - tw, zt + 1, None, C_STAGE, r=10.0 - tw, seg=12)
    apply_tf(hole)
    boolean_cut(loop, hole)
    gap_ = rbox("cut", 332.0, lv0 - 1, zt - 1, 334.0, lv0 + tw + 1, zt + 1, None, C_STAGE)
    apply_tf(gap_)
    boolean_cut(loop, gap_)
    g = next(q for q in COVER_ELEMENTS if q[0] == "GNSS")
    gl, gd, gh = GNSS_LNA["size"]
    chips = [("GNSS amplifier (SKY65943-11)", (g[1] - 1.0 - gl, g[2] + 4.0, g[1] - 1.0, g[2] + 4.0 + gd), gh), ("HF amplifier", (327.0, 47.0, 339.0, 55.0), 1.2)]
    for name, (a0, b0, a1, b1), h in chips:
        el.append(rbox(name, a0, b0, zt - h, a1, b1, zt, M["chip"], c_cov))
        cuts.append(rbox("cut", a0 - 0.3, b0 - 0.3, zt - h - 0.2, a1 + 0.3, b1 + 0.3, zt - 0.02, None, C_STAGE))
        apply_tf(cuts[-1])
    tool = join(cuts, "cutters")
    whole = tool.copy()
    whole.data = tool.data.copy()
    C_STAGE.objects.link(whole)
    boolean_cut(core, tool)
    boolean_cut(skin, whole)
    for o in (core, skin, loop, *el):
        turning(o)
    pads = [(x, v) for x in (18.0, W - 18.0) for v in (60.0, 150.0, 225.0)]
    for k, (x, v) in enumerate(pads):
        turning(cyl(f"Cover pad {k + 1}", x, v, -W0 + (C["lid_gap"] - 0.1) / 2, 4.0, C["lid_gap"] - 0.1, M["foam"], c_cov, verts=40))
    for k, (x, v) in enumerate([(x, v) for x in (26.0, W - 26.0) for v in (52.0, V1 - 22.0)]):
        turning(cyl(f"Cover foot {k + 1}", x, v, -W1 - C["feet"] / 2, 6.0, C["feet"], M["rubber"], c_cov, verts=40))

    # ---------------------------------------------------------------- hinge: right-hand base, lug and hollow pin
    lx = C["lug_x"][1]
    x0, y0, z0, x1, y1, z1 = C["base"]
    base = rbox("Cover hinge base (6061, black anodised)", x0, y0, z0, x1, y1, z1, M["alu_dark"], c_cov, bevel=0.3)
    dz0, dz1 = RAIL["z"][0], RAIL["duct"]["z"][1]
    yb = HY + 5.2
    more = [rbox("b", W - 24.0, y0 + 2.0, 7.3, x1, yb, z1, M["alu_dark"], C_STAGE),
            rbox("b", W - 17.0, y0 + 2.0, z0, x1, yb, z1, M["alu_dark"], C_STAGE),
            rbox("b", lx[0], y0 + 3.4, dz0, RAIL["duct"]["x"][1], yb, dz1, M["alu_dark"], C_STAGE, r=2.0),          # elbow: takes the rail's cables round to the hinge
            solid("b", hull(disc(HY, HZ, 7.2) + box(HY - 7.2, dz0, HY + 7.2, 3.0)), *lx, M["alu_dark"])]
    apply_tf(base)
    for o in more[:3]:
        apply_tf(o)
    for o in more:
        boolean(base, o, op="UNION")
    xi = W - 5.5
    room = [rbox("cut", x0 + 1.2, D - 1, 9.1, 346.0, y1 - 1.2, 11.1, None, C_STAGE),                                 # from the rear-wall notch
            rbox("cut", W - 22.8, y0 + 3.4, 9.1, W - 10.0, yb - 1.2, 11.1, None, C_STAGE),
            rbox("cut", W - 16.4, y0 + 3.4, 3.2, W - 0.4, yb - 1.2, 11.0, None, C_STAGE),
            rbox("cut", xi, HY - 5.2, dz0 + 0.6, W + 2.8, yb - 1.2, 23.4, None, C_STAGE),                            # up inside the lug
            rbox("cut", xi, y0 + 4.6, dz0 + 0.6, RAIL["duct"]["x"][1] - 0.9, yb - 1.2, dz1 - 0.5, None, C_STAGE),
            rbox("cut", RAIL["duct"]["x"][0] + 0.9, y0 + 2.0, dz0 + 0.6, RAIL["duct"]["x"][1] - 0.9, y0 + 6.0, dz1 - 0.5, None, C_STAGE),
            cyl("cut", lx[1], HY, HZ, C["pin"][0], 2 * (lx[1] - C["pin_x"][0]), None, C_STAGE, axis="X", verts=48)]
    sy = C["screw_y"]
    for x, z in C["screws"]:
        room.append(cyl("cut", x, (D - 1 + sy) / 2, z, T["M2.5"]["clr"] / 2, sy - D + 2, None, C_STAGE, axis="Y", verts=24))
        room.append(cyl("cut", x, (sy + y1 + 1) / 2, z, 2.5, y1 + 1 - sy, None, C_STAGE, axis="Y", verts=24))
    for o in room:
        apply_tf(o)
        boolean_cut(base, o)
    for k, (x, z) in enumerate(C["screws"]):
        screw("shcs", "M2.5", C["screw_len"], (x, sy, z), "+Y", C_FAST, f"Screw M2.5x{C['screw_len']} (cover hinge #{k + 1})", into="rear wall + boss", grip=sy - D)
    (po, pi_), (p0, p1) = C["pin"], C["pin_x"]
    pin = lathe("Hinge pin (right, hollow, stainless)", [(pi_, 0), (po, 0), (po, p1 - p0), (pi_, p1 - p0)], M["steel"], c_cov, seg=48, closed=True)
    place(pin, (p0, HY, HZ), "+X")

    # left-hand bracket on the sled's side wall, with a solid pin
    b0, b1 = C["lug_x"][0]
    ly0, ly1 = C["left_y"]
    bracket = solid("Cover bracket (6061, black anodised)", box(ly0, 0.0, 254.0, 11.4), b0, b1, M["alu_dark"], c_cov)
    boolean(bracket, solid("b", hull(disc(HY, HZ, 7.2) + box(252.2, 0.0, 262.0, 11.4)), b0, b1, M["alu_dark"]), op="UNION")
    cx = C["left_cbore_x"]
    lc = [cyl("cut", (b0 + b1) / 2, HY, HZ, px[0], 8.0, None, C_STAGE, axis="X", verts=40)]
    for y, z in C["left_screws"]:
        lc += [cyl("cut", (b0 - 0.1 + cx) / 2, y, z, 2.1, cx - b0 + 0.2, None, C_STAGE, axis="X", verts=24),
               cyl("cut", (cx + b1) / 2, y, z, T["M2"]["clr"] / 2, b1 - cx + 0.4, None, C_STAGE, axis="X", verts=20)]
    cut_many(bracket, lc)
    for k, (y, z) in enumerate(C["left_screws"]):
        screw("shcs", "M2", 8, (cx, y, z), "-X", C_FAST, f"Screw M2x8 socket head (cover bracket #{k + 1})", into="left wall + boss", grip=-cx)
    pl = cyl("Hinge pin (left, stainless)", (px[1] + px[2]) / 2, HY, HZ, px[0], px[2] - px[1], M["steel"], c_cov, axis="X", verts=40)
    apply_tf(pl)

    # ---------------------------------------------------------------- rail: one push-on plug per SMA jack, cables in a trough below
    R, du = RAIL, RAIL["duct"]
    rx0, rx1 = R["x"]
    rail = rbox("Cover rail (glass-filled nylon)", rx0, R["y"][0], R["z"][0], rx1, R["y"][1], R["z"][1], shell, c_cov, r=1.5, bevel=0.6)
    apply_tf(rail)
    dct = rbox("b", du["x"][0], R["y"][1] - 6, du["z"][0], du["x"][1], D + 3.35, du["z"][1], shell, C_STAGE)
    apply_tf(dct)
    boolean(rail, dct, op="UNION")
    slots_x, rows_z = (W + 12.5, W + 11.35, W + 10.2), (-0.93, 0.22, 1.37)
    trough = rbox("cut", W + 9.3, R["y"][0] + 1.0, R["z"][0] + 0.6, rx1 - 0.9, D + 9, 2.3, None, C_STAGE)
    pockets = [trough]
    pr, (q0, q1) = R["plug_r"], R["plug_x"]
    for y in LANES.values():
        pockets.append(cyl("cut", (rx0 - 1 + q1 + 0.2) / 2, y, Z_SMA, pr + 0.4, q1 + 0.2 - rx0 + 1, None, C_STAGE, axis="X", verts=40))
        pockets.append(rbox("cut", q1 - 0.3, y - 2.8, 1.9, rx1 - 1.0, y + 2.8, 9.2, None, C_STAGE))
        pockets.append(rbox("cut", W + 9.3, y + 2.0, 1.9, rx1 - 1.0, y + 9.5, 4.2, None, C_STAGE))
    hj = HEADING_JACK
    pockets.append(cyl("cut", (rx0 + rx1) / 2, hj["y"], hj["z"], R["window_r"], rx1 - rx0 + 4, None, C_STAGE, axis="X", verts=48))
    for o in pockets:
        apply_tf(o)
        boolean_cut(rail, o)
    cover_len, pieces = {}, {}
    order = sorted(LANES, key=lambda n: LANES[n])
    for k, name in enumerate(order):
        y, xs, zs = LANES[name], slots_x[k % 3], rows_z[k // 3]
        shell_ = lathe("p", [(3.25, 0), (pr, 0), (pr, q1 - q0 - 2.4), (3.25, q1 - q0 - 2.4)], M["gold"], C_STAGE, seg=36, closed=True)
        end_ = lathe("p", [(0, q1 - q0 - 2.4), (pr, q1 - q0 - 2.4), (pr, q1 - q0), (0, q1 - q0)], M["gold"], C_STAGE, seg=36)
        for o in (shell_, end_):
            place(o, (q0, y, Z_SMA), "+X")
        elbow = rbox("p", q1, y - 2.5, 2.2, rx1 - 1.3, y + 2.5, 8.8, M["gold"], C_STAGE, bevel=0.3)
        plug = join([shell_, end_, elbow], f"Cover plug ({name})")
        link(plug, c_cov)
        ya, drop = y + 2.5, 3.4 - zs
        L = max(7.0, math.pi * math.sqrt(4.1 * drop / 2))
        pts = [(xs, ya, 3.4)] + [(xs, ya + 0.3 + L * q / 16, 3.4 - drop * ease(q / 16)) for q in range(17)] + [(xs, D - 2.05, zs)]
        poly_curve(f"Cover coax (rail, {name})", pts, M["coax"], c_cov, radius=COAX_R)
        cover_len[name] = polyline_length(pts)
        pieces[name] = pts

    # ---------------------------------------------------------------- cables through the hinge
    V = mathutils.Vector
    zr, xm = rows_z[1], slots_x[1]
    p = V((xm, D - 2.0, zr))                                                     # the rail's nine, as one bundle, round the elbow
    a = [p, V((p.x, HY - 0.6 - BEND, zr))]
    a += [a[-1] + q for q in arc((0, 1, 0), (-1, 0, 0), BEND)]
    end = V((W - 2.9, HY - 0.6, zr + BEND + 0.6))
    s0 = V((end.x + BEND, a[-1].y, zr))
    n = 8
    a += [a[-1].lerp(s0, q / n) for q in range(1, n + 1)]
    a += [s0 + q for q in arc((-1, 0, 0), (0, 0, 1), BEND)]
    poly_curve("Cover harness (rail to hinge, 9 coax)", a, M["coax"], c_cov, radius=NINE_R)
    b = [a[-1] + V((0, 0, 0.05)), V((W - 2.9, HY, HZ - BEND))]                    # up inside the lug, through the pin, round into the ear
    b += [b[-1] + q for q in arc((0, 0, 1), (1, 0, 0), BEND)]
    b.append(V((ex1 - 3.2 - BEND, HY, HZ)))
    fixed = b[:]
    to = V((0, 25.0, -17.45)).normalized()
    m_ = [V((b[-1].x + 0.05, 0, 0))]
    m_ += [m_[-1] + q for q in arc((1, 0, 0), tuple(to), BEND)]
    m_.append(V((m_[-1].x, 25.0, -17.45)))
    poly_curve("Cover harness (in the hinge, 14 coax)", fixed, M["coax"], c_cov, radius=HARNESS_R)
    turning(poly_curve("Cover harness (in the ear, 14 coax)", m_, M["coax"], c_cov, radius=HARNESS_R))
    clamp_x = m_[-1].x - HARNESS_R - 0.05
    turning(rbox("Cover clamp (strain relief)", clamp_x - 2.0, 21.8, -W1 + SKIN + 0.05, clamp_x, 41.4, CORE[0] - 0.2, M["pom"], c_cov))
    hinge_len = polyline_length(a) + polyline_length(fixed) + polyline_length(m_)
    for k, (name, (_, col)) in enumerate(sorted(COVER_FEEDS.items(), key=lambda f: -f[1][1])):      # the five that come out of the rear wall
        yy = D + 5.4 + 1.4 * k
        r5 = 5.0
        pts = [(col, D + 0.1, Z_HIGH), (col, yy - r5, Z_HIGH)]
        pts += [(col + q.x, yy - r5 + q.y, Z_HIGH) for q in arc((0, 1, 0), (1, 0, 0), r5)]
        xa, xm_, xb = 333.0, W - 16.2, W - 5.4                                      # side by side, then fanned out down the bundle's height
        for q in range(25):
            x = xa + (xb - xa) * q / 24
            ph = math.radians(60) * ease(max(0.0, (x - xm_) / (xb - xm_)))
            yc = D + 5.4 + 7.4 * ease(q / 24)
            pts.append((x, yc + 1.4 * k * math.cos(ph), Z_HIGH - 1.4 * k * math.sin(ph)))
        poly_curve(f"Cover coax (hinge, {name})", pts, M["coax"], c_cov, radius=COAX_R)
        cover_len[name] = polyline_length(pts)
        pieces[name] = pts

    # ---------------------------------------------------------------- cables in the panel: one layer. The cable that goes furthest
    # to the left takes the lane next to the hinge, so none ever crosses another
    ends = {f: (x + {"Kraken CH1": 4.6, "Kraken CH2": 4.6, "Kraken CH3": 4.0, "Kraken CH4": -2.0}.get(f, 0.0), v) for f, x, v, _ in COVER_WHIPS}
    ends.update({q[0]: ((q[1] + q[3]) / 2, q[2] + 5) for q in COVER_ELEMENTS})
    ends["GNSS"] = (g[1] - 2.2, g[2] + 5)
    ends["LTE"] = (177.5, 67.0)
    ends["Flipper Zero Sub-GHz"] = (173.0, 250.5)
    ends["Airspy HF+"] = (336.5, 52.0)
    ends["Wi-Fi A"] = (322.0, 210.0)
    lane = 40.6
    for name in sorted(ends, key=lambda q: -ends[q][0]):
        xe, ve = ends[name]
        r5 = 5.0
        pts = [(clamp_x - 2.05, lane, CABLE_Z), (xe + r5, lane, CABLE_Z)]
        pts += [(xe + r5 + q.x, lane + q.y, CABLE_Z) for q in arc((-1, 0, 0), (0, 1, 0), r5)]
        pts.append((xe, ve, CABLE_Z))
        turning(poly_curve(f"Cover coax (panel, {name})", pts, M["coax"], c_cov, radius=COAX_R))
        cover_len[name] += polyline_length(pts) + hinge_len - (0 if name in LANES else polyline_length(a))
        pieces[name] = pts
        lane -= COAX_D + 0.15
    longest = max(cover_len[f"Kraken CH{i}"] + lengths[f"Kraken CH{i}"] for i in range(5))
    slack = {f"Kraken CH{i}": longest - cover_len[f"Kraken CH{i}"] - lengths[f"Kraken CH{i}"] for i in range(5)}
    for name, s in slack.items():
        cover_len[name] += s                     # cut to one length; the spare lies folded in the foam
    print("cover: spare cable to lay in the foam, mm:", {k: round(v) for k, v in slack.items()})

    # ---------------------------------------------------------------- closed: two straps hook under the front latch blocks
    top = MAC_Z + 16.8 + C["lid_gap"]
    for tag, xc in (("left", 23.0), ("right", W - 23.0)):
        s_ = [rbox("s", xc - 7, -7.9, -0.8, xc + 7, -6.7, top + 5.0, M["tpu"], C_STAGE), rbox("s", xc - 7, -7.9, -0.8, xc + 7, -2.0, 0.35, M["tpu"], C_STAGE),
              rbox("s", xc - 7, -7.9, top + 3.8, xc + 7, HY - V1 + 0.1, top + 5.0, M["tpu"], C_STAGE)]
        for o in s_:
            apply_tf(o)
        for o in s_[1:]:
            boolean(s_[0], o, op="UNION")
        s_[0].name = f"Cover strap ({tag})"
        link(s_[0], c_shut)
    return cover_len, {k: round(v, 1) for k, v in slack.items()}


def mass(path):
    """Weight of the whole cover from the model's volumes."""
    dg = bpy.context.evaluated_depsgraph_get()
    out = {}
    for o in bpy.data.collections["Antenna cover"].objects:
        if o.type not in ("MESH", "CURVE"):
            continue
        key = next(k for k in DENSITY if o.name.startswith(k))
        me = o.evaluated_get(dg).to_mesh()
        bm = bmesh.new()
        bm.from_mesh(me)
        g = WHIP_G if key == "Cover whip" else abs(bm.calc_volume()) * 1e6 * DENSITY[key]
        bm.free()
        out[key] = out.get(key, 0) + g
    r = dict(parts_g={k: round(v, 1) for k, v in out.items()}, total_g=round(sum(out.values())), closed_mm=round(HZ + W1 + C["feet"] + FOOT_H, 1))
    path.write_text(json.dumps(r, indent=1) + "\n")
    print("cover:", r)
