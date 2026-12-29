"""The two RFID coil boards: a printed 13.56 MHz spiral round an opening for the wire-wound 125 kHz coil. Writes coil_*.kicad_pcb.

    python3 hardware/boards/build_coils.py          KiCad's own Python

Outlines come from scripts/sled_config.py (RFID), the wires' places from LEADS there. 0.6 mm thick, two layers: the spiral on the front, its way
back out on the other side. The inductances are Neumann's formula for thin strips in open air. Ferrite above and aluminium around them change
them, so measure in place before choosing the capacitors.
"""
import json
import math
import sys
from pathlib import Path

import pcbnew

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "scripts"))
from sled_config import LEADS, RFID  # noqa: E402

nm = pcbnew.FromMM
MU0 = 4e-7 * math.pi
WIRE, LF_TURNS, LF_LAYERS = 0.23, 18, 2          # 0.2 mm enamelled wire over its lacquer
HF = {"Proxmark3": (3, 1.0, 0.6), "Flipper Zero": (3, 0.55, 0.35)}          # turns, pitch, width
EDGE, PADS = 0.8, 3.4                            # track centre to the board's edge; room for the pads on the right


def mutual(a, b, gmd, dz=0.0):
    """Mutual inductance of two parallel straight filaments (H), with sign; at right angles 0. gmd: distance to use for a piece with itself, dz: height between them."""
    (ax, ay), (bx, by) = a
    (cx, cy), (dx, dy) = b
    if (abs(ax - bx) > 1e-9) != (abs(cx - dx) > 1e-9):
        return 0.0
    if abs(ax - bx) > 1e-9:
        p, q, r, s, d = ax, bx, cx, dx, abs(ay - cy)
    else:
        p, q, r, s, d = ay, by, cy, dy, abs(ax - cx)
    d = max(math.hypot(d, dz), gmd)
    f = lambda u: u * math.asinh(u / d) - math.hypot(u, d)
    return MU0 / (4 * math.pi) * (f(s - p) - f(s - q) - f(r - p) + f(r - q)) * 1e-3


def inductance(paths):
    """paths: [(points, equivalent distance, height)] in series, mm. In henry."""
    segs = [(p, q, g, z) for pts, g, z in paths for p, q in zip(pts, pts[1:]) if math.dist(p, q) > 1e-6]
    return sum(mutual((a, b), (c, d), max(g, h), z - y) for a, b, g, z in segs for c, d, h, y in segs)


def spiral(w, h, turns, pitch, ya, yb):
    """From the right side at ya once round and inwards, turn by turn, to the right side at yb."""
    x1, pts = w - PADS, []
    pts.append((x1, ya))
    for k in range(turns):
        i, j = EDGE + k * pitch, EDGE + (k + 1) * pitch
        pts += [(x1 - k * pitch, i), (i, i), (i, h - i), (x1 - (k + 1) * pitch, h - i)]
    return pts + [(x1 - turns * pitch, yb)], (EDGE + turns * pitch, EDGE + turns * pitch, x1 - turns * pitch, h - EDGE - turns * pitch)


def lf(win):
    """Wire coil in the opening, wound from its edge inwards."""
    x0, y0, x1, y1 = win
    out = []
    for layer in range(LF_LAYERS):
        for k in range(LF_TURNS):
            i = 0.15 + WIRE * (k + .5)
            out.append(([(x0 + i, y0 + i), (x1 - i, y0 + i), (x1 - i, y1 - i), (x0 + i, y1 - i), (x0 + i, y0 + i)], 0.078, layer * WIRE))
    return out


def board(name, rect):
    x0, y0, x1, y1 = rect
    w, h = x1 - x0, y1 - y0
    ys = [p[0][1] - y0 + p[1][1] * k for p in [next(q for q in LEADS if q["name"].startswith(name))["pts"][0]] for k in range(4)]
    turns, pitch, width = HF[name]
    pts, inner = spiral(w, h, turns, pitch, ys[2], ys[3])
    g = width / 2 + 0.45
    win = (inner[0] - pitch + g, inner[1] - pitch + g, inner[2] - g, inner[3] + pitch - g)
    b = pcbnew.BOARD()
    b.SetCopperLayerCount(2)
    b.GetDesignSettings().SetBoardThickness(nm(0.6))
    at = lambda x, y: pcbnew.VECTOR2I(nm(100 + x), nm(100 + h - y))
    nets = {n: pcbnew.NETINFO_ITEM(b, n) for n in ("LF_A", "LF_B", "HF_COIL")}
    for n in nets.values():
        b.Add(n)

    def edge(x0, y0, x1, y1, r):
        s = pcbnew.PCB_SHAPE(b, pcbnew.SHAPE_T_RECT)
        s.SetStart(at(x0, y1)), s.SetEnd(at(x1, y0)), s.SetLayer(pcbnew.Edge_Cuts), s.SetWidth(nm(0.1))
        if hasattr(s, "SetCornerRadius"):
            s.SetCornerRadius(nm(r))
        b.Add(s)
    edge(0, 0, w, h, 2.0), edge(*win, 0.5)

    def track(a, c, layer):
        t = pcbnew.PCB_TRACK(b)
        t.SetStart(at(*a)), t.SetEnd(at(*c)), t.SetWidth(nm(width)), t.SetLayer(layer), t.SetNet(nets["HF_COIL"])
        b.Add(t)
    for p, q in zip(pts, pts[1:]):
        track(p, q, pcbnew.F_Cu)
    px = w - 1.3
    track((px, ys[2]), pts[0], pcbnew.F_Cu), track(pts[-1], (px, ys[3]), pcbnew.B_Cu)
    v = pcbnew.PCB_VIA(b)
    v.SetPosition(at(*pts[-1])), v.SetWidth(nm(0.6)), v.SetDrill(nm(0.3)), v.SetNet(nets["HF_COIL"])
    b.Add(v)
    f = pcbnew.FOOTPRINT(b)
    f.SetReference("AE1" if name == "Proxmark3" else "AE2"), f.SetValue(f"{name} coil board"), f.SetPosition(at(px, sum(ys) / 4))
    for q in (f.Reference(), f.Value()):
        q.SetLayer(pcbnew.F_Fab), q.SetVisible(False)
    b.Add(f)
    for n, y in zip(("LF_A", "LF_B", "HF_A", "HF_B"), ys):
        q = pcbnew.PAD(f)
        q.SetNumber(n), q.SetAttribute(pcbnew.PAD_ATTRIB_PTH), q.SetShape(pcbnew.PAD_SHAPE_OVAL), q.SetSize(pcbnew.VECTOR2I(nm(1.8), nm(1.05))), q.SetDrillSize(pcbnew.VECTOR2I(nm(0.5), nm(0.5)))
        q.SetLayerSet(q.PTHMask()), q.SetPosition(at(px, y)), q.SetNet(nets[n if n in nets else "HF_COIL"])
        f.Add(q)
        s = pcbnew.PCB_TEXT(b)
        s.SetText(n), s.SetPosition(at(w - 2.9, y + .74 if n == "LF_B" else y)), s.SetLayer(pcbnew.B_SilkS), s.SetMirrored(True), s.SetTextSize(pcbnew.VECTOR2I(nm(.6), nm(.6))), s.SetTextThickness(nm(.1))
    out = HERE / "coils" / f"coil_{name.split()[0].lower()}.kicad_pcb"
    pcbnew.SaveBoard(str(out), b, True)
    out.with_suffix(".kicad_pro").write_text(json.dumps({"board": {"design_settings": {"rules": {"min_copper_edge_clearance": 0.3}}}, "meta": {"filename": out.with_suffix(".kicad_pro").name, "version": 3}}, indent=1) + "\n")
    hf = inductance([(pts, 0.2235 * (width + .035), 0)]) * 1e6
    low = inductance(lf(win)) * 1e6
    metres = sum(math.dist(p, q) for t, *_ in lf(win) for p, q in zip(t, t[1:])) / 1000
    ohms = 1.72e-8 * metres / (math.pi * .0001 ** 2)
    print(f"{name}: {w:g} x {h:g} mm, opening {win[2] - win[0]:.1f} x {win[3] - win[1]:.1f} mm; printed coil {turns} turns, {hf:.2f} uH; wire coil {LF_LAYERS} x {LF_TURNS} turns, {low:.0f} uH, {ohms:.1f} ohm, all in open air")
    if min(win[2] - win[0], win[3] - win[1]) / 2 < .15 + WIRE * LF_TURNS:
        print(f"FAIL {name}: {LF_TURNS} turns side by side need {2 * (.15 + WIRE * LF_TURNS):.1f} mm")


if __name__ == "__main__":
    for name_, _, rect_ in RFID:
        board(name_, rect_)
