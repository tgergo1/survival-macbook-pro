"""The antenna cover: a flat panel that carries every antenna (all of them products on sale), its hinge behind the Mac, and the rail that plugs it into the sled.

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
    ARRAY, COAX_D, COAX_R, COVER, COVER_ELEMENTS, COVER_FEEDS, COVER_PCB, COVER_WHIPS, D, FLEX_LEADS, FOOT_H, GNSS_PATCH, HEADING_JACK, LANES, LOOP_BAY, MAC_Z,
    PRODUCTS, RAIL, SMA_PLUG, UFL_MATED_H, INCH, COAX_BUY_COVER, SMA_W, W, WHIP, WHIP_SETTINGS, Z_HIGH, Z_SMA,
)

C = COVER
HY, HZ = C["hinge_y"], C["hinge_z"]
W0, W1 = C["w"]                          # inner and outer face, off the axis plane
(X0, X1), (V0, V1) = C["x"], C["v"]
YZX = mathutils.Matrix(((0, 0, 1, 0), (1, 0, 0, 0), (0, 1, 0, 0), (0, 0, 0, 1)))      # a prism's (u, v, height) -> (y, z, x)
RIM, SKIN = C["rim"], C["skin"]
CABLE_Z = -W1 + SKIN + COAX_R + 0.1      # the cables' layer, on the outer skin (all z here with the cover open, from the axis)
CORE = (-W0 - SKIN - 0.25 - 10.0, -W0 - SKIN - 0.25)          # a 10 mm sheet, as sold
NINE_R = 2.04                            # the same for the rail's nine cables
HARNESS_R = 2.45                         # 14 coax cables, loose, 1.13 mm each
BEND = 6.5                               # of the harness: its innermost cable still bends to 4 mm
DENSITY = {"Cover tray": 1.9, "Cover inner skin": 1.9, "Cover core": 0.075, "Cover hinge base": 2.7, "Cover bracket": 2.7, "Hinge pin": 7.9,
           "Cover rail board": 2.2, "Cover rail": 1.25, "Cover coax": 3.0, "Cover harness": 2.2, "Cover clamp": 1.4, "Cover foot": 1.1, "Cover pad": 0.3,
           "Cover board": 2.2, "Cover loop bay": 1.2, "Cover loop door": 1.9, "Antenna element": 1.6, "GNSS patch": 4.5}          # g/cm3
GRAMS = {"Cover jack": 3.0, "Cover socket": 0.05, "Cover plug": 3.2, "YouLoop cable": PRODUCTS["YouLoop"]["grams"] / 2, "YouLoop balun": 0.0, "YouLoop inverter": 0.0,
         **{f"Cover whip ({q[0]})": PRODUCTS[q[4]]["grams"] for q in COVER_WHIPS}}          # bought parts: shop or typical weights, not volumes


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

    # ---------------------------------------------------------------- antenna board, SMA jacks and whips. h = height over the outer face
    H = lambda h: h - W1
    pcb = COVER_PCB
    (px0, px1), (pv0, pv1), (pz0, pz1) = pcb["x"], pcb["v"], pcb["z"]
    zs = H(SMA_W)
    bay, (jx, jv) = LOOP_BAY, LOOP_BAY["jack"]
    ax, av = ARRAY["x"], ARRAY["v"]
    core = rbox("Cover core (rigid foam)", X0 + RIM, V0 + RIM, CORE[0], X1 - RIM, V1 - RIM, CORE[1], M["foam_white"], c_cov, r=C["r"] - RIM, seg=14)
    skin = rbox("Cover inner skin (glass fibre)", X0 + RIM, V0 + RIM, -W0 - SKIN, X1 - RIM, V1 - RIM, -W0, M["cover_in"], c_cov, r=C["r"] - RIM, seg=14)
    board = rbox("Cover board (0.8 mm antenna board)", px0, pv0, H(pz0), px1, pv1, H(pz1), M["pcb_black"], c_cov, r=3.0)
    for o in (core, skin, board):
        apply_tf(o)
    foam, slots, holes = [], [], []                                             # cutters: foam only, everything, board only

    def at(ob, x, v, deg):
        """Bake a part drawn along +x from its jack's flange onto the panel."""
        apply_tf(ob)
        ob.data.transform(mathutils.Matrix.Translation((x * MM, v * MM, zs * MM)) @ mathutils.Matrix.Rotation(math.radians(deg), 4, "Z"))
        return ob

    def turned(prof, seg, m):
        ob = lathe("w", prof, m, C_STAGE, seg=seg, closed=prof[0][0] > 0)
        ob.data.transform(mathutils.Vector((0, 0, 1)).rotation_difference(mathutils.Vector((1, 0, 0))).to_matrix().to_4x4())
        return ob

    def jack(name, x, v, deg):
        """Edge jack for a 0.8 mm board: flange 9.53 mm square, 1/4-36 thread, legs over and under the board."""
        q = [rbox("j", -1.6, -4.76, -4.76, 0, 4.76, 4.76, M["gold"], C_STAGE, bevel=0.2),
             turned([(1.0, -0.4), (WHIP["thread_r"], -0.4), (WHIP["thread_r"], WHIP["thread_l"]), (1.0, WHIP["thread_l"])], 32, M["gold"])]
        q += [rbox("j", -6.4, sgn * 4.0 - 0.7, z0, -1.5, sgn * 4.0 + 0.7, z0 + 1.0, M["gold"], C_STAGE) for sgn in (-1, 1) for z0 in (pz1 - SMA_W, pz0 - SMA_W - 1.0)]
        ob = at(join(q, f"Cover jack ({name})"), x, v, deg)
        link(ob, c_cov)
        turning(ob)
        holes.append(at(rbox("cut", -1.7, -4.95, -SMA_W, 0.1, 4.95, 6.0, None, C_STAGE), x, v, deg))         # the board ends at the flange's back
        foam.append(at(rbox("cut", -6.8, -5.2, 0.7 - SMA_W, 0.1, 5.2, 5.05, None, C_STAGE), x, v, deg))

    def whip(feed, product, up):
        """Nut, elbow and tubes, drawn from the jack's flange; up: height over the elbow, or None for folded."""
        e, total = WHIP["stud"] + WHIP["elbow"], PRODUCTS[product]["length"][0]
        nr, d = WHIP["nut_r"], WHIP["d"] / 2
        q = [turned([(3.6, WHIP["stud"]), (nr, WHIP["stud"]), (nr, WHIP["stud"] + WHIP["nut_l"]), (3.6, WHIP["stud"] + WHIP["nut_l"])], 6, M["gold"]),
             turned([(3.25, 8.9), (3.9, 8.9), (3.9, 10.3), (3.25, 10.3)], 32, M["gold"]), turned([(0, 9.56), (3.4, 9.56), (3.4, 10.9), (2.4, 11.2), (2.4, e), (0, e)], 28, M["steel"]),
             cyl("w", e, 0, 0, WHIP["knuckle_r"], 5.0, M["steel"], C_STAGE, axis="Y", verts=32)]
        apply_tf(q[-1])
        long_ = total - WHIP["elbow"]                                           # elbow to tip when closed
        n = 5
        if up is None:
            tubes = [turned([(0, e), (d, e), (d, e + long_ - 5), (d - 0.8, e + long_ - 5), (d - 0.8, e + long_ - 4), (d, e + long_ - 4), (d, e + long_ - 0.6), (d - 0.6, e + long_), (0, e + long_)], 28, M["chrome"])]
        else:
            tubes, z, k = [], 0.0, 0
            while z < up - 4.5 and k < n:
                step = min(long_ - 5, up - 4 - z) if k < n - 1 else up - 4 - z
                rr = d - 0.5 * k
                tubes.append(lathe("w", [(0, z), (rr, z), (rr, z + step - 0.4), (rr - 0.3, z + step), (0, z + step)], M["chrome"], C_STAGE, seg=28))
                z, k = z + step, k + 1
            tubes.append(lathe("w", [(0, up - 4), (2.3, up - 4), (2.3, up - 0.6), (1.7, up), (0, up)], M["chrome"], C_STAGE, seg=28))
            for o in tubes:
                o.data.transform(mathutils.Matrix.Translation((e * MM, 0, 0)))
        return join(q + tubes, "w"), e + long_

    c0 = -W0 + 1.0 - zs                                                         # slots are open to the inner face
    for feed, x, v, deg, product in COVER_WHIPS:
        e = WHIP["stud"] + WHIP["elbow"]
        a_ = math.radians(deg)
        fx, fv = x - e * math.cos(a_), v - e * math.sin(a_)
        jack(feed, fx, fv, deg)
        folded, tip = whip(feed, product, None)
        at(folded, fx, fv, deg).name = f"Cover whip ({feed})"
        link(folded, c_cov)
        turning(folded)
        height = {"HackRF": 240.0}.get(feed, WHIP_SETTINGS[434])
        raised, _ = whip(feed, product, height)
        at(raised, fx, fv, deg).name = f"Raised whip ({feed})"
        link(raised, c_up)
        turning(raised)
        slots.append(at(rbox("cut", 0.0, -WHIP["half"], 0.7 - SMA_W, tip + 0.8, WHIP["half"], c0, None, C_STAGE), fx, fv, deg))
        slots.append(at(cyl("cut", tip - 7.0, 0, (pz1 + 0.3 - SMA_W + c0) / 2, 7.5, c0 - (pz1 + 0.3 - SMA_W), None, C_STAGE, verts=40), fx, fv, deg))         # finger well at the tip
    jack("Airspy HF+", jx, jv, 0.0)
    holes.append(rbox("cut", jx, jv - 5.2, H(0.7), X1 + 1, jv + 5.2, H(pz1) + 1.4, None, C_STAGE))
    foam.append(rbox("cut", jx, jv - 5.2, H(0.7), X1 + 1, jv + 5.2, H(SMA_W + 5.05), None, C_STAGE))
    rim_hole = cyl("cut", X1, jv, zs, 4.95, 12.0, None, C_STAGE, axis="X", verts=40)          # the cable's nut goes in here
    apply_tf(rim_hole)
    boolean_cut(tray, rim_hole)
    boolean_cut(tray, rbox("cut", X1 - 6.0, jv - 4.95, zs, X1 + 6.0, jv + 4.95, 1.0, None, C_STAGE))          # open at the top: board and jack go in from above (assemble.py)

    # ---------------------------------------------------------------- stick-on antennas under the inner skin, their leads, the GNSS patch
    zt = -W0 - SKIN
    el = []
    for feed, x0, v0, x1, v1, _, _, product in COVER_ELEMENTS:
        el.append(rbox(f"Antenna element ({feed})", x0, v0, zt - PRODUCTS[product]["size"][2], x1, v1, zt, M["flex"], c_cov, r=1.0))
        vl, z0, z1 = FLEX_LEADS[feed], zt - PRODUCTS[product]["size"][2] - COAX_R - 0.02, H(pz1) + COAX_R + 0.02
        xs = [x1 - 3 + (px0 + 5 - x1) * k / 20 for k in range(21)]
        lead = [(x, vl, z0 + (z1 - z0) * ease(max(0.0, min(1.0, (x - x1) / (px0 - 2 - x1))))) for x in xs]
        turning(poly_curve(f"Cover coax (lead, {feed})", lead, M["coax"], c_cov, radius=COAX_R))
        foam.append(rbox("cut", x1 - 5, vl - 1.0, H(pz1), px0 + 6, vl + 1.0, 0, None, C_STAGE))
    g = PRODUCTS[GNSS_PATCH["product"]]["size"]
    gx, gv, gt = GNSS_PATCH["x"], GNSS_PATCH["v"], zt - 0.1
    el.append(rbox("GNSS patch (AP.12F.07.0045A)", gx - g[0] / 2, gv - g[1] / 2, gt - g[2], gx + g[0] / 2, gv + g[1] / 2, gt, M["can"], c_cov, bevel=0.2))
    apply_tf(el[-1])
    pat = rbox("t", gx - 6, gv - 6, gt - 3.5, gx + 6, gv + 6, gt - 0.01, M["ptfe"], C_STAGE)
    apply_tf(pat)
    for lst, m_ in ((holes, 0.6), (foam, 0.1)):
        lst.append(rbox("cut", gx - g[0] / 2 - m_, gv - g[1] / 2 - m_, gt - g[2], gx + g[0] / 2 + m_, gv + g[1] / 2 + m_, 0, None, C_STAGE))
    bpy.data.objects.remove(pat, do_unlink=True)
    zg = H(pz0) - COAX_R - 0.02
    turning(poly_curve("Cover coax (lead, GNSS)", [(gx, gv + g[1] / 2 + 0.1, zg), (gx, gv + g[1] / 2 + 14, zg)], M["coax"], c_cov, radius=COAX_R))
    foam.append(rbox("cut", gx - 1, gv, zg - 0.8, gx + 1, gv + g[1] / 2 + 15, H(pz0), None, C_STAGE))

    # ---------------------------------------------------------------- the YouLoop, rolled up under the board's middle
    ring = lathe("Cover loop bay (printed)", [(bay["r"], SKIN + 0.62), (bay["r"], pz0 - 0.05), (bay["r"] + bay["wall"], pz0 - 0.05), (bay["r"] + bay["wall"], SKIN), (bay["r"] - 1.0, SKIN), (bay["r"] - 1.0, SKIN + 0.62)],
                 shell, c_cov, seg=96, closed=True)
    door = cyl("Cover loop door", ax, av, H(SKIN / 2), bay["r"] - 0.1, SKIN, shell, c_cov, verts=96)
    ring.data.transform(mathutils.Matrix.Translation((ax * MM, av * MM, -W1 * MM)))
    way_in = cyl("cut", ax, av, H(SKIN / 2), bay["r"], SKIN + 0.4, None, C_STAGE, verts=96)
    for o in (door, way_in):
        apply_tf(o)
    boolean_cut(tray, way_in)
    turning(tray)
    foam.append(cyl("cut", ax, av, H((SKIN + pz0) / 2), bay["r"] + bay["wall"] + 0.02, pz0 - SKIN, None, C_STAGE, verts=96))
    foam.append(cyl("cut", ax, av, H(6.0 + 3.4), bay["pcb_r"], 6.8, None, C_STAGE, verts=64))
    holes.append(cyl("cut", ax, av, H(pz0), bay["pcb_r"], 6.0, None, C_STAGE, verts=64))
    cr = bay["coax_r"]
    pts, left, pitch = [], bay["metres"] * 1000 / 2, 2 * cr + 0.04
    ra, step = bay["coil_r"], math.radians(6)
    while left > 0:
        pts.append((ra, len(pts) * step))
        left -= ra * step
        ra -= pitch * step / (2 * math.pi)
    assert ra - cr > bay["core_r"], f"the loop's cable does not fit its bay (inner radius {ra - cr:.1f})"
    lay = lambda q, h: [(ax + r_ * math.cos(t), av + r_ * math.sin(t), H(h)) for r_, t in q]
    loop = [turning(poly_curve(f"YouLoop cable ({n_})", lay(pts, h), M["copper_coax"], c_cov, radius=cr)) for n_, h in (("lower layer", SKIN - 0.06 + cr), ("upper layer", SKIN - 0.17 + 3 * cr))]
    for name, lx_, lv_, h, dx, dv in bay["parts"]:
        o = rbox(f"YouLoop {name} (size assumed)", ax + dx - lx_ / 2, av + dv - lv_ / 2, H(SKIN + 0.05), ax + dx + lx_ / 2, av + dv + lv_ / 2, H(SKIN + 0.05 + h), M["plastic"], c_cov, r=2.0, bevel=0.5)
        apply_tf(o)
        turning(o)
    for o in (ring, door, *el):
        turning(o)

    # ---------------------------------------------------------------- cut foam, skin and board
    socket_x = [300.0, 289.0, 278.0, 267.0, 256.0, 245.0, 196.0, 185.0, 174.0, 163.0, 152.0, 141.0, 130.0, 119.0]          # the gap is for a whip's tip
    foam.append(rbox("cut", 114.0, 24.0, CORE[0] - 1, 305.0, 63.0, H(pz0), None, C_STAGE))
    foam.append(rbox("cut", px0 - 0.2, pv0 - 0.2, H(pz0), px1 + 0.2, pv1 + 0.2, H(pz1), None, C_STAGE))
    for o in (*foam, *holes, *slots):
        apply_tf(o)

    def twin(o):
        q = o.copy()
        q.data = o.data.copy()
        C_STAGE.objects.link(q)
        return q
    for o in foam + [twin(q) for q in slots]:
        boolean_cut(core, o)
    for o in [twin(q) for q in slots]:
        boolean_cut(skin, o)
    for o in holes + slots:
        boolean_cut(board, o)
    # The board lies in the middle of the foam, so one piece of foam could never be put round it: it is slit at the board's upper face
    # (assemble.py). Board and loop bay lie in the lower layer, the upper one closes them in.
    split = H(pz1) + 0.0
    upper = core.copy()
    upper.data = core.data.copy()
    c_cov.objects.link(upper)
    core.name, upper.name = "Cover core, lower layer (rigid foam)", "Cover core, upper layer (rigid foam)"
    boolean_cut(core, rbox("cut", X0 - 5, V0 - 5, split, X1 + 5, V1 + 5, CORE[1] + 5, None, C_STAGE))
    boolean_cut(upper, rbox("cut", X0 - 5, V0 - 5, CORE[0] - 5, X1 + 5, V1 + 5, split, None, C_STAGE))
    for o in (core, upper, skin, board):
        turning(o)
    pads = [(x, v) for x in (18.0, W - 7.7) for v in (60.0, 150.0, 225.0)]
    for k, (x, v) in enumerate(pads):
        turning(cyl(f"Cover pad {k + 1}", x, v, -W0 + (C["lid_gap"] - 0.1) / 2, 4.0, C["lid_gap"] - 0.1, M["foam"], c_cov, verts=40))
    for k, (x, v) in enumerate([(x, v) for x in (26.0, W - 26.0) for v in (52.0, V1 - 22.0)]):
        turning(cyl(f"Cover foot {k + 1}", x, v, -W1 - C["feet"] / 2, C["foot_r"], C["feet"], M["rubber"], c_cov, verts=40))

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
            rbox("cut", xi, HY - 5.2, dz0 + 0.6, W + 2.8, yb - 1.2, HZ + 3.7, None, C_STAGE),                            # up inside the lug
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

    # ---------------------------------------------------------------- rail: a board with one SMA plug per jack, cables in a trough below
    R, du, SP = RAIL, RAIL["duct"], SMA_PLUG
    rx0, rx1 = R["x"]
    t_, (y0_, y1_), (z0_, z1_), (pb0, pb1) = R["wall"], R["y"], R["z"], R["board"]
    rail = rbox("Cover rail (glass-filled nylon)", rx0, y0_, z0_, rx1, y1_, R["lip"], shell, c_cov, r=1.5, bevel=0.6)
    apply_tf(rail)
    for o in (rbox("b", R["box_x"], y0_, z0_ + 0.6, rx1, y1_, z1_, shell, C_STAGE, r=1.0), rbox("b", du["x"][0], y1_ - 2, du["z"][0], du["x"][1], D + 3.35, du["z"][1], shell, C_STAGE)):
        apply_tf(o)
        boolean(rail, o, op="UNION")
    slots_x, rows_z = (W + 10.2, W + 11.35, W + 12.5), (-1.23, -0.08, 1.07)
    seat, front = pb0, pb0 - SP["seat"]
    pockets = [rbox("cut", W + 9.3, y0_ + 1.0, z0_ + 0.6, W + 13.4, D + 9, 2.0, None, C_STAGE),                       # trough and duct
               rbox("cut", W + 9.3, y0_ + 1.0, z0_ + 0.6, R["box_x"] + 0.01, y1_ - 2.5, 6.0, None, C_STAGE),             # open under the nuts
               rbox("cut", R["box_x"] + t_, y0_ + 1.0, z0_ + 0.6, rx1 - t_, y1_ - 1.0, z1_ - 0.8, None, C_STAGE)]          # room for the board
    for y in LANES.values():
        q = SP["base"] / 2 + 0.3
        pockets.append(rbox("cut", R["box_x"] - 1, y - q, Z_SMA - q, R["box_x"] + t_ + 0.5, y + q, Z_SMA + q, None, C_STAGE))
    hj = HEADING_JACK
    pockets.append(cyl("cut", (rx0 + rx1) / 2, hj["y"], hj["z"], R["window_r"], rx1 - rx0 + 4, None, C_STAGE, axis="X", verts=48))
    for o in pockets:
        apply_tf(o)
        boolean_cut(rail, o)
    board_ = rbox("Cover rail board", pb0, y0_ + 1.3, 2.3, pb1, y1_ - 1.3, z1_ - 1.0, M["pcb"], c_cov)
    apply_tf(board_)
    boolean_cut(board_, cyl("cut", pb0, hj["y"], hj["z"], R["window_r"] + 0.3, 4.0, None, C_STAGE, axis="X", verts=48))
    bits, zk = [board_], Z_SMA + 0.9
    for y in R["sockets"].values():
        bits.append(rbox("p", pb0 - UFL_MATED_H, y - 1.5, zk - 1.5, pb0, y + 1.5, zk + 1.5, M["gold"], C_STAGE))
    link(join(bits, "Cover rail board"), c_cov)
    for name, y in LANES.items():
        q = SP["base"] / 2
        nut = prism("p", [(SP["af"] / 2 / math.cos(math.pi / 6) * math.cos(math.pi / 3 * k), SP["af"] / 2 / math.cos(math.pi / 6) * math.sin(math.pi / 3 * k)) for k in range(6)], 0, SP["nut_l"], M["gold"], C_STAGE)
        boolean(nut, cyl("cut", 0, 0, SP["front"] / 2 + 0.2, 3.25, SP["front"] + 0.6, None, C_STAGE, verts=36))                     # takes the jack's thread
        body = lathe("p", [(0, SP["nut_l"]), (SP["nose_r"] - 0.4, SP["nut_l"]), (SP["nose_r"] - 0.4, SP["seat"] - 1.8), (0, SP["seat"] - 1.8)], M["gold"], C_STAGE, seg=32)
        foot = rbox("p", -q, -q, SP["seat"] - 1.8, q, q, SP["seat"], M["gold"], C_STAGE)
        for o in (nut, body, foot):
            apply_tf(o)
            place(o, (front, y, Z_SMA), "+X")
        plug = join([nut, body, foot], f"Cover plug ({name})")
        link(plug, c_cov)
    cover_len, pieces, after = {}, {}, {}
    order = sorted(R["sockets"], key=lambda n: R["sockets"][n])
    for k, name in enumerate(order):
        ys, xs, zs = R["sockets"][name], slots_x[k % 3], rows_z[k // 3]
        x_, r_ = pb0 - UFL_MATED_H + COAX_R, 4.5
        side = lambda u: x_ + (xs - x_) * ease(min(1.0, max(0.0, u / 10.0)))                # from the socket down into the trough, drifting to its slot
        pts = [(x_, ys, zk - 1.6)] + [(side(r_ * math.sin(a_)), ys + r_ * (1 - math.cos(a_)), zs + r_ * (1 - math.sin(a_))) for a_ in [math.pi / 2 * q / 10 for q in range(11)]]
        pts = [(side(p[1] - ys), p[1], p[2]) for p in pts]
        pts += [(side(u), ys + u, zs) for u in (5.0, 6.0, 7.0, 8.0, 9.0, 10.0)] + [(xs, D - 2.05, zs)]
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
    to = V((0, 25.0, -W1 + 4.25)).normalized()
    m_ = [V((b[-1].x + 0.05, 0, 0))]
    m_ += [m_[-1] + q for q in arc((1, 0, 0), tuple(to), BEND)]
    m_.append(V((m_[-1].x, 25.0, -W1 + 4.25)))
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
    names = ["HackRF", "Flipper Zero Sub-GHz", "GNSS", "Airspy HF+", *[f"Kraken CH{i}" for i in (0, 1, 2, 3, 4)], "LoRa", "LTE", "Wi-Fi B", "BLE", "Wi-Fi A"]
    lane, sv, zp = 40.6, 60.0, H(pz0) - 1.25                                    # the sockets stand in a row on the board's underside
    for name, xe in zip(names, socket_x):
        r5 = 5.0
        pts = [(clamp_x - 2.05, lane, CABLE_Z), (xe + r5, lane, CABLE_Z)]
        pts += [(xe + r5 + q.x, lane + q.y, CABLE_Z) for q in arc((-1, 0, 0), (0, 1, 0), r5)]
        v0 = lane + r5 + 0.2
        pts += [(xe, v0 + (sv - 1.5 - v0) * k / 20, CABLE_Z + (zp + 0.6 - CABLE_Z) * ease(k / 20)) for k in range(21)]
        turning(poly_curve(f"Cover coax (panel, {name})", pts, M["coax"], c_cov, radius=COAX_R))
        turning(rbox(f"Cover socket ({name})", xe - 1.5, sv - 1.5, zp, xe + 1.5, sv + 1.5, H(pz0), M["gold"], c_cov))
        lead = PRODUCTS[next((q[7] for q in COVER_ELEMENTS if q[0] == name), GNSS_PATCH["product"])]["cable"] if name in COVER_FEEDS or name == "LTE" else 0.0
        cover_len[name] += polyline_length(pts) + hinge_len - (0 if name in LANES else polyline_length(a)) + COVER_PCB["trace"] + lead
        after[name] = COVER_PCB["trace"] + lead           # board trace and the antenna's own lead: part of the loss, not of the cable
        pieces[name] = pts
        lane -= COAX_D + 0.15
    # what is bought is longer than what is drawn: the rest lies in the foam. The five KrakenSDR cables are the same article, so equally long.
    slack = {}
    for name in cover_len:
        need = cover_len[name] - after[name] + (lengths[name] if name in COVER_FEEDS else 0.0)
        slack[name] = COAX_BUY_COVER[name][1] * INCH - need
        cover_len[name] += slack[name]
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
    return cover_len, {k: round(v, 1) for k, v in slack.items()}, after


def mass(path):
    """Weight of the whole cover from the model's volumes."""
    dg = bpy.context.evaluated_depsgraph_get()
    out = {}
    for o in bpy.data.collections["Antenna cover"].objects:
        if o.type not in ("MESH", "CURVE"):
            continue
        fixed = next((k for k in GRAMS if o.name.startswith(k)), None)
        if fixed:
            key = fixed.split(" (")[0]
            out[key] = out.get(key, 0) + GRAMS[fixed]
            continue
        key = next(k for k in DENSITY if o.name.startswith(k))
        me = o.evaluated_get(dg).to_mesh()
        bm = bmesh.new()
        bm.from_mesh(me)
        g = abs(bm.calc_volume()) * 1e6 * DENSITY[key]
        bm.free()
        out[key] = out.get(key, 0) + g
    r = dict(parts_g={k: round(v, 1) for k, v in out.items()}, total_g=round(sum(out.values())), closed_mm=round(HZ + W1 + C["feet"] + FOOT_H, 1))
    path.write_text(json.dumps(r, indent=1) + "\n")
    print("cover:", r)
