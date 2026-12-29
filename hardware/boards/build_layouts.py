"""Board layouts of the seven small boards, from the parts and nets in build_boards.py and the places in placement.py.

Runs with the Python that KiCad 9 brings along (it needs the module pcbnew):
    python3 hardware/boards/build_layouts.py lora            one board: parts, tracks and copper areas
    python3 hardware/boards/build_layouts.py lora place      the parts only, and places.json for the 3D model
    python3 hardware/boards/build_layouts.py lora route      the copper only, starting from routes.txt, the last routing that worked

The work is done by the dock's programs (hardware/dock/build_board.py, routing.py, router.cpp); this file only sets their figures to each board.
"""
import math
import sys
from pathlib import Path

import pcbnew

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "dock")]
import build_boards as BOARDS  # noqa: E402
import build_board as BB  # noqa: E402
import routing as RT  # noqa: E402
from boards_placement import PLACES  # noqa: E402

SCH = BOARDS.D
FOUR = {"lid": pcbnew.F_Cu, "gnd1": pcbnew.In1_Cu, "mid": pcbnew.In2_Cu, "pocket": pcbnew.B_Cu}
SIX = {"lid": pcbnew.F_Cu, "gnd1": pcbnew.In1_Cu, "mid": pcbnew.In2_Cu, "deep": pcbnew.In3_Cu, "gnd2": pcbnew.In4_Cu, "pocket": pcbnew.B_Cu}
TWO = {"lid": pcbnew.F_Cu, "pocket": pcbnew.B_Cu}
CORNER = 1.5
BB.BODY |= {"SIM_nano": (13.72, 13.72, 1.37), "microSD_HYC": (14.8, 14.5, 1.85), "3528-21": (3.5, 2.8, 2.1), "RAK4630": (23, 15, 3.0), "EG25-G": (32, 29, 2.4), "QFN-64": (9, 9, 0.9), "QFN-68": (8, 8, 1.0), "QFN-32": (5, 5, 1.0), "QFN-20": (4, 4, 0.9), "QFN-24": (4, 4, 0.9),
            "LFCSP-16-1EP_3x3": (3, 3, 0.8), "LFCSP-16-1EP_4x4": (4, 4, 0.9), "MC3007": (2, 2, 0.9), "SKY16602": (2.3, 2.3, 0.8), "VQFN-12": (4, 4, 0.9), "TSSOP-24": (4.4, 7.8, 1.2), "TSSOP-16": (4.4, 5.0, 1.2), "SOT-223": (6.5, 3.5, 1.8),
            "SOT-583": (1.6, 2.1, 0.6), "VSSOP-8": (3, 3, 1.1), "SOT-23-6": (1.6, 2.9, 1.45), "SWPA4020": (4, 4, 2.0), "SWPA4018": (4, 4, 1.8), "L_0402": (1.0, 0.5, 0.55), "L_0603": (1.6, 0.8, 0.9), "L_0805": (2.0, 1.25, 1.25),
            "SAW-6": (3.8, 3.8, 1.3), "FV1206": (3.2, 1.6, 1.0), "HHM1591": (2.0, 1.25, 0.7), "SMD_2016": (2.0, 1.6, 0.6), "SMD_3215": (3.2, 1.5, 0.9), "D_SOD-323": (1.7, 1.25, 1.0), "D_SOD-882": (1.0, 0.6, 0.4), "D_SOD-123F": (2.7, 1.7, 1.1), "LXRW19V": (1.3, 0.9, 0.6), "Harwin_S7101": (4.05, 2.5, 3.0)}
DRAWN = ("Hirose", "IPEX", "SWD", "Pads", "Molex", "MountingHole")          # the 3D model draws these itself, or they are bare copper


class Placer(BB.Placer):
    """Small parts on a plain rectangle."""
    def __init__(self, board, parts, fps):
        self.board, self.parts, self.f = board, {p["ref"]: p for p in parts}, fps
        self.placed, self.boxes, self.pads = set(), {}, BB.defaultdict(list)
        p = BB.P
        self.sides = p.SIDES
        self.no = {"lid": [(x - 2.15, y - 2.15, x + 2.15, y + 2.15) for x, y in p.HOLES] + list(p.NO.get("lid", ())),
                   "pocket": [(x - 2.45, y - 2.45, x + 2.45, y + 2.45) for x, y in p.HOLES] + list(p.NO.get("pocket", ()))}

    def inside(self, side, x0, y0, x1, y1):
        m, (a, b, c, d) = BB.P.RIM + 0.1 if side == "pocket" else 0.4, BB.P.RECT
        return (x0 >= a + m) & (x1 <= c - m) & (y0 >= b + m) & (y1 <= d - m)


def outline():
    x0, y0, x1, y1 = BB.P.RECT
    r, n = CORNER, 6
    return [(cx + r * math.cos(math.radians(a + 90 * k / n)), cy + r * math.sin(math.radians(a + 90 * k / n)))
            for cx, cy, a in ((x1 - r, y1 - r, 0), (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180), (x1 - r, y0 + r, 270)) for k in range(n + 1)]


def rim():
    (x0, y0, x1, y1), m = BB.P.RECT, BB.P.RIM
    return [(x0, y0, x1, y0 + m), (x0, y1 - m, x1, y1), (x0, y0, x0 + m, y1), (x1 - m, y0, x1, y1)] if m else []


def in_rim(x, y):
    (x0, y0, x1, y1), m = BB.P.RECT, BB.P.RIM + 0.25
    return bool(BB.P.RIM) and not (x0 + m < x < x1 - m and y0 + m < y < y1 - m)


def use(name):
    """Sets the dock's programs to one of these boards."""
    BOARDS.load(name)
    p = PLACES[name]
    x0, y0, x1, y1 = p.RECT
    layers = {2: TWO, 4: FOUR, 6: SIX}[p.LAYERS]
    for *_, groups in SCH.SHEETS:                          # what stands on other boards
        for _, parts in groups:
            parts[:] = [q for q in parts if q["ref"] not in p.ELSEWHERE]
    folder = HERE / name
    RT.LAYERS = BB.LAYERS = layers
    RT.ROUTED = [q for q in layers if not q.startswith("gnd")]
    RT.ALL, RT.LID, RT.POCKET = 2 ** len(RT.ROUTED) - 1, 1, 2 ** (len(RT.ROUTED) - 1)
    RT.OX, RT.OY = 100 - x0, 100 + y1                      # the board's top left corner lies at 100, 100 on KiCad's sheet
    RT.P = BB.P = p
    RT.CLASS, RT.PLANES, RT.THROUGH = list(SCH.CLASSES), ("GND", *p.PLANES), set(p.PLANES)
    RT.POUR_COST = dict(lid=5, pocket=6, mid=3, deep=3) | p.POUR_COST
    RT.LID_ONLY = p.LID_ONLY
    RT.OUTSIDE, RT.COVERED, RT.PAIRS, RT.PAIR_VIA = p.OUTSIDE, {}, (4, 4), 4.0
    RT.STITCH = (((x0 + .5, y0 + .5, x1, y1), p.STITCH),) if p.STITCH else ()
    RT.rim, RT.in_rim = rim, in_rim
    BB.outline, BB.PLACER, BB.HERE, BB.OWN = outline, Placer, folder, HERE / "boards.pretty"
    BB.PARTS = file if (file := folder / "parts.txt").exists() else None        # a board that has this file keeps its small parts where they are
    BB.PCB, BB.ROUTES, BB.WORK = folder / f"{name}.kicad_pcb", folder / "routes.txt", Path(f"/tmp/route_{name}")
    BB.SOLVE = p.SOLVE
    BB.PLANES, BB.CROWDED, BB.DRAWN = {"GND", *p.PLANES, *p.WIDE}, p.CROWDED, DRAWN
    if not p.STITCH:                                       # no ground on this board
        BB.zones = lambda board: None
    return p


def twins(board):
    """A second via beside each one listed in TWIN (net, x, y), where one alone carries most. Both ends are joined on the lid; inside lies an area of the net."""
    nm, layers = pcbnew.FromMM, list(RT.LAYERS.values())
    for net, x, y in BB.P.TWIN:
        at = RT.pt(x, y)
        first = next(t for t in board.GetTracks() if t.GetClass() == "PCB_VIA" and t.GetNetname() == net and t.GetPosition() == at)
        others = [q for q in [*board.GetTracks(), *(p for f in board.GetFootprints() for p in f.Pads()), *(d for d in board.GetDrawings() if d.GetLayer() == pcbnew.Edge_Cuts)] if q is not first]

        def free(item, faces):
            own = item.GetClass() != "PCB_VIA"
            return not any(q.IsOnLayer(k) and q.GetEffectiveShape(k).Collide(item.GetEffectiveShape(k), nm(0.15)) for q in others if not (own and getattr(q, "GetNetname", str)() == net)
                           for k in faces) and all(q.GetClass() != "PCB_VIA" or own or (q.GetPosition() - item.GetPosition()).EuclideanNorm() > nm(0.6) for q in others)
        for k in range(960):
            r, a = 0.6 + 0.05 * (k // 48), math.radians(7.5 * (k % 48))
            v, t = first.Duplicate(), pcbnew.PCB_TRACK(board)
            v.SetPosition(RT.pt(x + r * math.cos(a), y + r * math.sin(a)))
            t.SetStart(at), t.SetEnd(v.GetPosition()), t.SetWidth(nm(0.5)), t.SetLayer(pcbnew.F_Cu), t.SetNet(first.GetNet())
            if free(v, layers) and free(t, [pcbnew.F_Cu]):
                board.Add(v), board.Add(t)
                break
        else:
            print(f"no room for a second via at {net} {x} {y}")


def joints(board):
    """Splits a track where another one of its net begins or ends on it: KiCad calls very short branches loose otherwise."""
    tracks = [t for t in board.GetTracks() if t.GetClass() == "PCB_TRACK"]
    ends = {(t.GetNetname(), t.GetLayer(), q.x, q.y) for t in tracks if t.GetLength() < pcbnew.FromMM(0.25) for q in (t.GetStart(), t.GetEnd())}
    for t in tracks:
        a, b = t.GetStart(), t.GetEnd()
        for net, layer, x, y in ends:
            if net == t.GetNetname() and layer == t.GetLayer() and (x, y) not in ((a.x, a.y), (b.x, b.y)) and min(a.x, b.x) <= x <= max(a.x, b.x) and min(a.y, b.y) <= y <= max(a.y, b.y):
                if abs((b.x - a.x) * (y - a.y) - (b.y - a.y) * (x - a.x)) < 2000 * max(t.GetLength(), 1):
                    other = t.Duplicate()
                    t.SetEnd(pcbnew.VECTOR2I(x, y)), other.SetStart(pcbnew.VECTOR2I(x, y))
                    board.Add(other)
                    break


def connectors(board):
    """Adds the places of plugs and solder pads to places.json: scripts/check_model.py compares them with the ends of the sled's cables."""
    file = BB.HERE / "places.json"
    rows = [[f.GetReference(), *(round(v, 2) for v in RT.xy(f.GetPosition()))] for f in sorted(board.GetFootprints(), key=lambda f: f.GetReference()) if str(f.GetFPID().GetLibItemName()).startswith(DRAWN[:-1])]
    file.write_text(file.read_text().rstrip()[:-1].rstrip() + ',\n "connectors": ' + BB.json.dumps(rows) + "}\n")


def main(name, what):
    p = use(name)
    if "place" in what:
        board, parts, fps = BB.build()
        board.GetDesignSettings().SetBoardThickness(pcbnew.FromMM(p.THICK))
        BB.place(board, parts, fps)
        BB.save(board)
        BB.bodies(board)
        connectors(board)
    if "route" in what or "draw" in what:
        board, bad = pcbnew.LoadBoard(str(BB.PCB)), None
        *_, bad = BB.route(board, solve="route" in what)
        twins(board)
        joints(board)
        BB.save(board)
        board = pcbnew.LoadBoard(str(BB.PCB))
        pcbnew.ZONE_FILLER(board).Fill(board.Zones())
        BB.save(board)
        if bad:
            return True
    if {"join", "rip"} & set(what):                        # copper that tracks have cut into pieces (hardware/dock/join.py)
        import join
        join.FINISH[:] = [twins, joints]
        return not (any(join.rip() and join.join() for _ in range(3)) if "rip" in what else join.join())
    return False


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2:] or ["place", "route"]))
