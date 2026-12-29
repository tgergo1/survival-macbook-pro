"""Finds supply copper that tracks have cut into pieces, and joins the pieces with tracks of their own.

    python3 hardware/dock/join.py [look|rip]           after build_board.py, with KiCad's own Python; look: only list the pieces; rip: other tracks may move for it

The router takes a copper area as one piece. Where tracks or vias of others cut one, KiCad finds the parts unconnected only after the filling. This program
looks for such pieces, gives the router everything that is there as fixed, lets it join only the pieces, and adds what it finds to routes.txt.
"""
import math
import subprocess
import sys

import pcbnew

import build_board as BB
import routing as RT


def pieces(board):
    """Per net in more than one piece: its pieces, the biggest last, each a list of (kind, thing, layer)."""
    result, names = {}, {q: BB.LAYERS[q] for q in RT.ROUTED}
    zones = [z for z in board.Zones() if not z.GetIsRuleArea()]
    single = [*board.GetTracks(), *(p for f in board.GetFootprints() for p in f.Pads())]
    con = board.GetConnectivity()
    for code in {z.GetNetCode() for z in zones}:
        items = [q for q in single if q.GetNetCode() == code]
        islands = [(L, pcbnew.SHAPE_POLY_SET(z.GetFilledPolysList(L).Outline(o))) for z in zones if z.GetNetCode() == code for L in [z.GetLayer()] for o in range(z.GetFilledPolysList(L).OutlineCount())]
        index = {q.m_Uuid.AsString(): i for i, q in enumerate(items)}
        above = list(range(len(items) + len(islands)))

        def top(i):
            while above[i] != i:
                i = above[i]
            return i
        for i, q in enumerate(items):
            for r in (*con.GetConnectedTracks(q), *con.GetConnectedPads(q)):
                j = index.get(r.m_Uuid.AsString())
                if j is not None:
                    above[top(i)] = top(j)
        boxes = [(q.GetBoundingBox(), q) for q in items]
        for k, (L, poly) in enumerate(islands):
            b = poly.BBox()
            for i, (c, q) in enumerate(boxes):
                if q.IsOnLayer(L) and b.Intersects(c) and top(i) != top(len(items) + k) and poly.Collide(q.GetEffectiveShape(L)):
                    above[top(i)] = top(len(items) + k)
        sets = {}
        for i, q in enumerate(items):
            sets.setdefault(top(i), []).append(("item", q, None))
        for k, (L, poly) in enumerate(islands):
            sets.setdefault(top(len(items) + k), []).append(("copper", poly, L))
        sets = [s for s in sets.values() if any(kind == "item" for kind, *_ in s)]
        if len(sets) > 1:
            result[board.FindNet(code).GetNetname()] = sorted(sets, key=lambda s: (sum(q.Area() for kind, q, _ in s if kind == "copper"), len(s)))
    return result


def show(found):
    for net, sets in found.items():
        for s in sets[:-1]:
            q = next(q for kind, q, _ in s if kind == "item")
            pads = sorted(f"{q.GetParentFootprint().GetReference()}.{q.GetNumber()}" for kind, q, _ in s if kind == "item" and q.Type() == pcbnew.PCB_PAD_T)
            print(f"{net}: a piece of {len(s)} near {tuple(round(v, 2) for v in BB.xy(q.GetPosition()))}, pads {' '.join(pads[:8]) or 'none'}")


def outline(q, layer):
    """A pad, via or track as a polygon on one layer, in lid coordinates."""
    poly = pcbnew.SHAPE_POLY_SET()
    q.TransformShapeToPolygon(poly, layer, 0, 5000, pcbnew.ERROR_INSIDE)
    return corners(poly)


def corners(poly):
    chain = poly.Outline(0)
    return [BB.xy(chain.CPoint(k)) for k in range(chain.PointCount())]


def problem(found, names, tracks=None, vias=()):
    """The task for the router: each piece but a net's biggest wants to reach the biggest. With tracks: all copper of now is fixed. Without: every net takes part and starts from routes.txt."""
    layer_of = {L: RT.ROUTED.index(n) for n, L in BB.LAYERS.items() if n in RT.ROUTED}
    lines = (BB.WORK / "task.txt").read_text().splitlines()
    owner = {int(w[1]): int(w[6]) for w in map(str.split, lines) if w[0] == "net"}
    was = [q for q in lines if q.startswith("was ")]
    lines = [q for q in lines if not q.startswith("was ")]
    if tracks is not None:                        # nobody else routes, and nobody as a pair
        was, lines = [], [" ".join([*q.split()[:4], "0", "-1", *q.split()[6:]]) if q.startswith("net ") else q for q in lines if q.split()[0] not in ("target", "away")]
    number, joins, after, away = {n: k for k, n in enumerate(names)}, [], [], []
    for net, layer, a, b, width in tracks or ():
        d = math.dist(a, b) or 1
        ux, uy = (b[0] - a[0]) / d * width / 2, (b[1] - a[1]) / d * width / 2
        if a == b:
            ux, uy = width / 2, 0
        shape = [(a[0] - ux - uy, a[1] - uy + ux), (b[0] + ux - uy, b[1] + uy + ux), (b[0] + ux + uy, b[1] + uy - ux), (a[0] - ux + uy, a[1] - uy - ux)]
        lines.append(f"poly {owner[number[net]]} {1 << RT.ROUTED.index(layer)} 0 {RT.text(shape)}")
    for net, x, y, r, drill in vias:
        lines += [f"poly {owner[number[net]]} {RT.ALL} 0 {RT.text(RT.circle(x, y, r))}", f"novia 0.4 {RT.text(RT.circle(x, y, drill / 2))}"]
    for net, sets in found.items():
        for i, s in enumerate(sets[:-1]):
            k = len(names) + len(joins)
            joins.append(net)
            after.append(f"net {k} {net}#join{i} {RT.class_of(net)} 0 -1 {number[net]} 0.8")
            if tracks is None:                    # the router knows the net's main area, but this part of it is not joined to that
                away += [f"away {number[net]} {layer_of[L]} {RT.text(corners(q))}" for kind, q, L in s if kind == "copper" and L in layer_of]
            main = [] if i or net == "GND" else sets[-1] if tracks is not None else [] if net in RT.PLANES else [q for q in sets[-1] if q[0] == "copper"]
            for comp, group in ((0, s), (1, main)):
                for kind, q, L in group:
                    for layer in ([L] if kind == "copper" else [n for n in layer_of if q.IsOnLayer(n)]):
                        if layer in layer_of:
                            after.append(f"target {k} {comp} {layer_of[layer]} {RT.text(corners(q) if kind == 'copper' else outline(q, layer))}")
            after.append(f"target {k} 1 {-1 if net == 'GND' else -2} 0")
    return "\n".join(lines + after + away + was) + "\n", joins


FINISH = []                                       # what the small boards still do before the filling (build_layouts.py)


def fill(board):
    for step in FINISH:
        step(board)
    BB.save(board)
    board = pcbnew.LoadBoard(str(BB.PCB))
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    BB.save(board)
    board.BuildConnectivity()
    return board


def uneven_pairs(rows, every):
    """How much the two lines of a USB pair differ in length, in the worst pair."""
    length = {}
    for q in rows:
        if q[0] == "seg":
            x, y, u, v = map(float, q[3:7])
            length[every[int(q[1])]] = length.get(every[int(q[1])], 0) + math.hypot(u - x, v - y)
    return max((abs(a - length.get(n[:-1] + "N", 0)) for n, a in length.items() if n.startswith("USB_") and n.endswith("P")), default=0)


def compile_router():
    subprocess.run(["g++", "-O3", "-march=native", "-std=c++20", "-o", BB.WORK / "router", RT.HERE / "router.cpp"], check=True)


def rip(log=print):
    """Where join finds no way: joins the pieces of the board as it is while every other track may move, too."""
    *_, task, solved = BB.start_routing(pcbnew.LoadBoard(str(BB.PCB)), lambda *_: None)
    found = {}                                    # a board whose parts have just moved has no copper yet: then this is the usual routing, with four seeds side by side
    if solved:                                    # without the tracks that join() added before: they are looked for anew
        BB.ROUTES.write_text("".join(q for q in BB.ROUTES.read_text().splitlines(True) if q.split()[1] not in RT.PLANES))
        board = pcbnew.LoadBoard(str(BB.PCB))
        BB.route(board, lambda *_: None)
        found = pieces(fill(board))
        show(found)
    _, _, names, _, _ = BB.start_routing(pcbnew.LoadBoard(str(BB.PCB)), lambda *_: None)
    text, joins = problem(found, names)
    every = [*names, *(None for _ in joins)]
    for q in text.splitlines():
        if q.startswith("net "):
            every[int(q.split()[1])] = q.split()[2]
    compile_router()
    for attempt in range(6):
        (BB.WORK / "join.txt").write_text(text)
        seeds = [4 * attempt + k for k in (5, 6, 7, 8)]
        runs = [subprocess.Popen([BB.WORK / "router", BB.WORK / "join.txt", BB.WORK / f"joined_{k}.txt", "300" if not attempt else "120", "400", "200", "2", "200", "2", str(k)], stderr=open(BB.WORK / f"join_{k}.log", "w")) for k in seeds]
        results = []
        for k, run in zip(seeds, runs):
            run.wait()
            rows = [q.split() for q in (BB.WORK / f"joined_{k}.txt").read_text().splitlines()]
            results.append((sum(q[0] == "fail" for q in rows), k, rows))
        uneven = [uneven_pairs(r[2], every) for r in results]
        failed, _, k, rows = min((r[0], u, r[1], r[2]) for r, u in zip(results, uneven))
        log(f"open connections with seeds {seeds}: {[r[0] for r in results]}; most uneven USB pair, mm: {[round(u, 1) for u in uneven]}")
        if not failed:
            back = {len(names) + i: names.index(net) for i, net in enumerate(joins)}
            (BB.WORK / "result.txt").write_text("".join(f"{q[0]} {back.get(int(q[1]), q[1])} {' '.join(q[2:])}\n" for q in rows))
            board = pcbnew.LoadBoard(str(BB.PCB))
            BB.route(board, log, solve=False)
            fill(board)
            return True
        # the best one so far is where the next four start
        text = "".join(q + "\n" for q in text.splitlines() if not q.startswith("was ")) + "".join(f"was {every[int(q[1])]} {q[0]} {' '.join(q[2:7] if q[0] == 'seg' else q[2:4])}\n" for q in rows if q[0] != "fail")
    return False


def join(log=print, rounds=6):
    """Until no copper is in pieces: routes.txt grows by the joining tracks, and the board is drawn again from it."""
    for _ in range(rounds):
        board = pcbnew.LoadBoard(str(BB.PCB))
        _, _, names, task, solved = BB.start_routing(board, lambda *_: None)
        assert solved, "routes.txt does not answer this board: run build_board.py route first"
        board = pcbnew.LoadBoard(str(BB.PCB))
        tracks, vias, _ = BB.route(board, lambda *_: None)
        found = pieces(fill(board))
        show(found)
        if not found:
            return True
        text, joins = problem(found, names, tracks, vias.all)
        (BB.WORK / "join.txt").write_text(text)
        compile_router()
        with open(BB.WORK / "join.log", "w") as err:
            subprocess.run([BB.WORK / "router", BB.WORK / "join.txt", BB.WORK / "joined.txt", "40", "200", "20", "2", "80", "1", "1"], check=True, stderr=err)
        more = []
        for w in map(str.split, (BB.WORK / "joined.txt").read_text().splitlines()):
            net = joins[int(w[1]) - len(names)] if int(w[1]) >= len(names) else None
            if w[0] == "fail":
                log(f"no way for a piece of {net}")
            elif net:
                more.append(f"was {net} {w[0]} {' '.join(w[2:7] if w[0] == 'seg' else w[2:4])}\n")
        if not more:
            return False
        BB.ROUTES.write_text(BB.ROUTES.read_text() + "".join(more))
        log(f"{len(more)} tracks and vias added")
    return False


if __name__ == "__main__":
    if sys.argv[1:] == ["look"]:
        b = pcbnew.LoadBoard(str(BB.PCB))
        b.BuildConnectivity()
        show(pieces(b))
    elif sys.argv[1:] == ["rip"]:
        sys.exit(not any(rip() and join() for _ in range(4)))
    else:
        sys.exit(not join())
