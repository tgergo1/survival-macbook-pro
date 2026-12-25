"""Strength and stiffness: the sled as a box of shells (base, top plate, walls, pocket ribs) in
CalculiX, with the Mac's weight on its four studs; the antenna cover, bolts and studs by hand formulas."""
import math
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from common import RES, Report, plt
from params import C, P

G = 9.81
RHO = 2.7e-9                                   # t/mm3
BOARDS_KG = 0.40                               # boards, pipes, fins, blowers, cells, cables, screws: volumes from the .blend x density
Z_B, Z_M, Z_T = C.BASE_T / 2, 6.4, C.TOP_Z0 + .5


def mesh(step=6.0, ribs=True):
    nx, ny = round(C.W / step), round(C.D / step)
    xs, ys = np.linspace(1.5, C.W - 1.5, nx + 1), np.linspace(1.5, C.D - 1.5, ny + 1)
    nid, nodes = {}, []

    def node(i, j, k):
        if (i, j, k) not in nid:
            nid[i, j, k] = len(nodes) + 1
            nodes.append((xs[i], ys[j], (Z_B, Z_M, Z_T)[k]))
        return nid[i, j, k]
    sets = {"BASE": [], "TOP": [], "WALL": [], "RIB": []}
    holes = [w for _, w, _ in C.RFID] + [(cx - q, cy - q, cx + q, cy + q) for f in C.FANS      # a grille of half-open area counts as a hole of that size
                                          for cx, cy, q in [((f["rect"][0] + f["rect"][2]) / 2, (f["rect"][1] + f["rect"][3]) / 2, f["inlet_r"] * .65)]]
    for i in range(nx):
        for j in range(ny):
            cx, cy = (xs[i] + xs[i + 1]) / 2, (ys[j] + ys[j + 1]) / 2
            if not any(h[0] < cx < h[2] and h[1] < cy < h[3] for h in holes):
                sets["BASE"].append([node(i, j, 0), node(i + 1, j, 0), node(i + 1, j + 1, 0), node(i, j + 1, 0)])
            sets["TOP"].append([node(i, j, 2), node(i + 1, j, 2), node(i + 1, j + 1, 2), node(i, j + 1, 2)])
    up = lambda a, b, k: [node(*a, k), node(*b, k), node(*b, k + 1), node(*a, k + 1)]
    for i in range(nx):
        for j in (0, ny):
            if j == ny and C.EXHAUST["x0"] < xs[i] < C.EXHAUST["x1"]:        # exhaust slot: wall missing above the base
                continue
            if j == 0 and C.EXHAUST_FRONT["x0"] < xs[i] < C.EXHAUST_FRONT["x1"]:
                continue
            for k in (0, 1):
                sets["WALL"].append(up((i, j), (i + 1, j), k))
    for j in range(ny):
        for i in (0, nx):
            for k in (0, 1):
                sets["WALL"].append(up((i, j), (i, j + 1), k))
    if ribs:
        ix, iy = lambda v: int(np.argmin(abs(xs - v))), lambda v: int(np.argmin(abs(ys - v)))
        seen = set()
        for q in [b["rect"] for b in C.BOARDS] + [C.HACKRF["rect"]]:
            a, b, c, d = ix(q[0]), iy(q[1]), ix(q[2]), iy(q[3])
            for e in [((i, j), (i + 1, j)) for i in range(a, c) for j in (b, d)] + [((i, j), (i, j + 1)) for j in range(b, d) for i in (a, c)]:
                if e not in seen and (e[0] + (0,)) in nid and (e[1] + (0,)) in nid:
                    seen.add(e)
                    sets["RIB"].append(up(*e, 0))
    return xs, ys, nid, nodes, sets


def solve(case, step=6.0, freq=False):
    """case: dict(fix=[(x, y)], g=multiple of gravity, dirz=-1, mac=share per stud point list). Returns max von Mises, max deflection."""
    xs, ys, nid, nodes, sets = mesh(step)
    near = lambda x, y, k: nid[int(np.argmin(abs(xs - x))), int(np.argmin(abs(ys - y))), k]
    t = dict(BASE=C.BASE_T, TOP=1.0, WALL=C.WALL_T, RIB=1.5)
    out = ["*NODE, NSET=NALL"] + [f"{i + 1},{x:.4f},{y:.4f},{z:.4f}" for i, (x, y, z) in enumerate(nodes)]
    e = 0
    for s, els in sets.items():
        if not els:
            continue
        out.append(f"*ELEMENT, TYPE=S4, ELSET={s}")
        for q in els:
            e += 1
            out.append(f"{e}," + ",".join(map(str, q)))
    out += ["*MATERIAL, NAME=AL", "*ELASTIC", f"{P['E_al']},0.33", "*DENSITY", f"{RHO}"]
    extra = BOARDS_KG * 1e-3 / (C.W * C.D * C.BASE_T)                     # boards smeared over the base
    out += ["*MATERIAL, NAME=ALB", "*ELASTIC", f"{P['E_al']},0.33", "*DENSITY", f"{RHO + extra:.6g}"]
    for s in sets:
        if sets[s]:
            out += [f"*SHELL SECTION, ELSET={s}, MATERIAL={'ALB' if s == 'BASE' else 'AL'}", f"{t[s]}"]
    fix = [near(x, y, 0) for x, y in case["fix"]]
    out += ["*BOUNDARY"] + [f"{n},1,{case.get('dof', 3)}" for n in dict.fromkeys(fix)]
    if freq:
        out += ["*STEP", "*FREQUENCY", "4", "*END STEP"]
    else:
        f = C.MAC["mass_kg"] * G * case["g"] / 4
        out += ["*STEP", "*STATIC", "*CLOAD"]
        for x, y in C.MAC_STUDS:                                    # the studs' columns tie base and top plate together
            out += [f"{near(x, y, 0)},3,{-f / 2:.4f}", f"{near(x, y, 2)},3,{-f / 2:.4f}"]
        out += ["*DLOAD"] + [f"{s},GRAV,{G * 1000 * case['g']:.1f},0,0,-1" for s in sets if sets[s]]
        out += ["*NODE PRINT, NSET=NALL", "U"] + [q for s in ("BASE", "TOP", "WALL") for q in (f"*EL PRINT, ELSET={s}", "S")] + ["*END STEP"]
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "m.inp").write_text("\n".join(out) + "\n")
        run = subprocess.run(["ccx", "m"], cwd=d, capture_output=True, text=True, timeout=200, env={"OMP_NUM_THREADS": "1", "PATH": "/usr/bin:/bin"})
        dat = (Path(d) / "m.dat").read_text()
    if freq:
        rows = [ln.split() for ln in dat.splitlines()]
        return [float(q[3]) for q in rows if len(q) == 5 and q[0].isdigit()][:4]
    if "displacements" not in dat:
        raise RuntimeError(run.stdout[-1500:])
    U, S = {}, {}
    mode = None
    for ln in dat.splitlines():
        if "displacements" in ln:
            mode = "U"
        elif "stresses" in ln:
            mode = "S"
        else:
            q = ln.split()
            if mode == "U" and len(q) == 4:
                U[int(q[0])] = tuple(map(float, q[1:]))
            elif mode == "S" and len(q) >= 8:
                a = list(map(float, q[2:8]))
                S.setdefault(int(q[0]), []).append(math.sqrt(.5 * ((a[0] - a[1]) ** 2 + (a[1] - a[2]) ** 2 + (a[2] - a[0]) ** 2) + 3 * (a[3] ** 2 + a[4] ** 2 + a[5] ** 2)))
    nb = len(sets["BASE"])
    # drop the elements touching a support or a stud: point loads there are not real stresses
    bad = set(fix) | {near(x, y, k) for x, y in C.MAC_STUDS for k in (0, 2)}
    els = [q for s in ("BASE", "TOP", "WALL") for q in sets[s]]
    vm = {i: max(v) for i, v in S.items() if i <= len(els) and not bad & set(els[i - 1])}
    uz = np.array([U[i + 1] for i in range(len(nodes))])
    base = np.full((len(ys), len(xs)), np.nan)
    for (i, j, k), n in nid.items():
        if k == 0:
            base[j, i] = uz[n - 1, 2]
    return max(vm.values()), float(np.linalg.norm(uz, axis=1).max()), base, nb


def main():
    r = Report("s08_mechanics", "Strength", "CalculiX shells; hand formulas for the antenna cover and fasteners")
    m = plt()
    alu = {"base": C.W * C.D * C.BASE_T * .9, "top": C.W * C.D, "walls": 25144 + 14000}
    sled = sum(alu.values()) * 2.7e-6 + BOARDS_KG
    r.add("INFO", "sled mass", f"{sled:.2f} kg, {sled + C.MAC['mass_kg']:.2f} kg with the Mac", "", "volumes from the model")
    corner = [(x, y) for x in range(0, 60, 6) for y in range(0, 40, 6)]
    side = [(x, y) for x in range(0, 25, 6) for y in range(80, 170, 6)]
    cases = dict(corner=dict(fix=corner, g=1.0), side=dict(fix=side, g=1.0), bump=dict(fix=C.SLED_FEET, g=P["drop_g"]))
    with ThreadPoolExecutor(4) as ex:
        o = {k: ex.submit(solve, c) for k, c in cases.items()}
        fr = ex.submit(solve, dict(fix=C.SLED_FEET, dof=3), 6.0, True)
        fine = ex.submit(solve, cases["corner"], 4.5)
        o = {k: v.result() for k, v in o.items()}
        fr, fine = fr.result(), fine.result()
    r.add("OK" if o["corner"][0] < P["yield_al"] / 2 else "RISK", "picked up by one front corner with the Mac bolted on", f"{o['corner'][0]:.0f} MPa, far corner sags {o['corner'][1]:.1f} mm",
          f"{P['yield_al'] / 2:.0f} MPa", f"finer mesh: {fine[0]:.0f} MPa, {fine[1]:.1f} mm; the Mac's own stiffness is left out, so the truth is better")
    r.add("OK" if o["side"][0] < P["yield_al"] / 2 else "RISK", "held by one side", f"{o['side'][0]:.0f} MPa, {o['side'][1]:.1f} mm", f"{P['yield_al'] / 2:.0f} MPa")
    r.add("OK" if o["bump"][0] < P["yield_al"] else "FAULT", f"bumped down on its feet at {P['drop_g']:.0f} g", f"{o['bump'][0]:.0f} MPa, {o['bump'][1]:.1f} mm", f"{P['yield_al']:.0f} MPa",
          f"the RFID tubs, {C.FOOT_H + C.RFID_Z['window'][0]:.1f} mm above the desk, touch it first and take part of the blow")
    r.add("OK" if fr[0] > 40 else "RISK", "lowest natural frequency on its feet", f"{fr[0]:.0f} Hz without the Mac", "40 Hz")
    # studs
    lift = (C.MAC["mass_kg"] * G * P["drop_g"]) / 4
    r.add("OK" if lift < P["m2_a2_70_n"] * .8 else "FAULT", f"stud bolt load at {P['drop_g']:.0f} g", f"{lift:.0f} N each", f"{P['m2_a2_70_n'] * .8:.0f} N")
    s = C.STOCK_SCREW["front"]
    pull = math.pi * s["thread_d"] * s["thread_len"] * .5 * 130
    r.add("OK" if lift < pull / 2 else "RISK", "the Mac's own screw threads in that bump", f"{lift:.0f} N on a thread that strips at about {pull:.0f} N", f"{pull / 2:.0f} N (half)", "thread size measured from photos, 130 MPa shear assumed")
    need = .2 * 2.0 * P["m2_a2_70_n"] * .6 / 1000
    r.add("INFO", "tightening torque for the M2 stud bolts", f"{need:.2f} N m", "", "hold the stud's flats, or this torque reaches the Mac's thread")
    grow = 23.6e-6 * C.W * 25
    r.add("OK" if grow / 2 < C.MOUNT_TOL else "FAULT", "sled 25 K warmer than the Mac", f"grows {grow:.2f} mm across its width", f"{2 * C.MOUNT_TOL} mm of float", "both are aluminium")
    # antenna cover closed: a sandwich plate on its pads, pressed in the middle
    c = C.COVER
    span, long_ = c["v"][1] - c["v"][0], c["x"][1] - c["x"][0]
    arm = c["t"] - c["skin"]                                      # between the middles of the two skins
    D = P["E_gf"] * c["skin"] / 2 * arm ** 2 / 2 / (1 - .15 ** 2)  # the inner skin counts half: the whip slots cut it
    push = 100.0
    bend = .0152 * push * span ** 2 / D                           # simply supported, sides 1 : 1.46
    shear = push / (2 * math.pi * P["G_foam"] * arm) * math.log(span / 2 / 15)      # hand of 30 mm across
    r.add("OK" if bend + shear < c["lid_gap"] else "RISK", "closed cover pressed in the middle with 100 N", f"sinks {bend + shear:.2f} mm", f"{c['lid_gap']} mm to the lid",
          f"touches the lid at about {push * c['lid_gap'] / (bend + shear):.0f} N; {long_:.0f} x {span:.0f} mm plate on pads, slots counted as half the inner skin")
    # the whole machine picked up by the open cover: half the weight at each hinge, 2 g
    kg = sled + C.MAC["mass_kg"]
    f = kg * G * 2 / 2
    (y1, z1), (y2, _) = c["left_screws"]
    left = f * (c["hinge_y"] - (y1 + y2) / 2) / (y2 - y1) + f / 2          # couple of the two screws in the bracket, no friction counted
    r.add("OK" if left < P["m2_a2_70_n"] * .6 else "FAULT", "machine lifted by its cover, 2 g: left bracket's M2 screws", f"{left:.0f} N of shear each", f"{P['m2_a2_70_n'] * .6:.0f} N",
          "it holds, but it is not a handle")
    (x1, zs), (x2, _) = c["screws"]
    base = c["base"]
    pull = f * (c["hinge_y"] - base[1]) / (zs - base[2]) / 2
    side = f * ((c["lug_x"][1][0] + c["lug_x"][1][1]) / 2 - (x1 + x2) / 2) / (x2 - x1) + f / 2
    both = math.hypot(pull, side / .6)
    r.add("OK" if both < 3.39 * 450 * .8 else "FAULT", "the same: right hinge base's M2.5 screws", f"{pull:.0f} N of pull and {side:.0f} N of shear each", f"{3.39 * 450 * .8:.0f} N combined")
    # the longest whip (ANT500) drawn out fully and pushed at its tip: five tubes, the thickest at the bottom
    w, long_, n = C.WHIP, C.PRODUCTS["ANT500"]["length"][1] - C.WHIP["elbow"], 5
    tip = min(math.pi / 32 * (d ** 4 - max(d - .5, 0) ** 4) / d * P["yield_whip"] / (long_ * (1 - k / n)) for k, d in enumerate(np.linspace(w["d"], 1.8, n)))
    r.add("RISK", "sideways push at the tip that bends a fully drawn ANT500", f"{tip:.1f} N ({1000 * tip / G:.0f} g)", "", "tubes from 6 mm down, 0.25 mm walls, all assumed; fold the whips before you move the machine")

    fig, ax = m.subplots(1, 2, figsize=(10, 3.2))
    for a, k, ti in ((ax[0], "corner", "Held by the front-left corner: sag, mm"), (ax[1], "bump", f"{P['drop_g']:.0f} g bump: base plate movement, mm")):
        im = a.imshow(-o[k][2], origin="lower", extent=(0, C.W, 0, C.D), cmap="viridis")
        a.grid(False)
        a.set(title=ti)
        fig.colorbar(im, ax=a, shrink=.8)
    fig.tight_layout()
    fig.savefig(RES / "mechanics.png")
    r.save()


if __name__ == "__main__":
    main()
