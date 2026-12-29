"""Prove that assemble.py notices a sled that cannot be built.        python scripts/test_assemble.py        (about 1.5 minutes)

Each case breaks one thing, in the 3D model or in the order of the steps, and expects the right complaint. The untouched model must go together."""
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def earlier(title, before):
    """Move a step in front of another one."""
    def f(steps):
        steps = list(steps)
        s = steps.pop(next(i for i, q in enumerate(steps) if q[0] == title))
        steps.insert(next(i for i, q in enumerate(steps) if q[0] == before), s)
        return steps
    return f


def only(title, ways):
    """A step that may only use these approaches."""
    return lambda steps: [(t, ways if t == title else how, *rest) for t, how, *rest in steps]


def block(x0, y0, z0, x1, y1, z1):
    """A lump of metal that belongs to the side walls."""
    def f():
        import bpy
        from geom import rbox
        ob = rbox("Side walls lump", x0, y0, z0, x1, y1, z1, None, bpy.data.collections["Sled chassis"])
        bpy.context.view_layer.update()
        return ob
    return f


def cases():
    import assemble as A
    return [
        ("untouched model", None, None, ""),
        ("heat pipes from above, as they were drawn", only("Heat pipes in their grooves", [A.UP]), None, "Heat pipe 1 (KrakenSDR bar) cannot get in"),
        ("silence switch in a closed slot, as it was drawn", None, block(82, .1, 7.2, 88, .9, 11.4), "Dock board: "),
        ("foam round the antenna board in one piece", earlier("Upper layer of the foam", "Antenna board with its jacks and whips"), None, "Cover board (0.8 mm antenna board) cannot get in"),
        ("top plate before the flat cables", earlier("Top plate", "Flat USB cables"), None, "cannot be laid in, Top plate"),
        ("boards before the antenna jacks", earlier("Radio boards, hub and modem", "Jacks in the right wall"), None, "SMA bulkhead (HackRF) cannot get in"),
        ("the Mac before the screws under it", earlier("The Mac on its four stud screws", "Jaw screws"), None, "no room for the driver over Screw M2x6"),
        ("hinge screws with the cover lying down", lambda s: s, "flat", "no room for the driver over Screw M2.5x12"),
        ("a step forgotten", lambda s: [q for q in s if q[0] != "Bridge screws"], None, "left on the bench: Screw M2x8 socket head (bridge"),
    ]


def one(k):
    sys.path.insert(0, str(ROOT / "scripts"))
    import assemble as A
    import bpy
    bpy.ops.wm.open_mainfile(filepath=str(ROOT / "model/osint_sled.blend"))
    _, change, breaks, _ = cases()[k]
    if breaks == "flat":
        A.TURN = 0
    elif breaks:
        breaks()
    print("\n".join("FAIL " + f for f in A.assemble(say=lambda *_: None, change=change)[1]) or "BUILT")


def main():
    sys.path.insert(0, str(ROOT / "scripts"))
    todo = cases()
    with ThreadPoolExecutor(4) as ex:
        outs = list(ex.map(lambda k: subprocess.run([sys.executable, __file__, str(k)], capture_output=True, text=True), range(len(todo))))
    wrong = 0
    for (name, _, _, expect), r in zip(todo, outs):
        hit = next((q for q in r.stdout.splitlines() if q.startswith("FAIL") and expect in q), "") if expect else ("BUILT" if "BUILT" in r.stdout else "")
        wrong += not hit
        print(f"{'ok  ' if hit else 'BAD '} {name:50s} {hit or (r.stdout[-300:] + r.stderr[-300:])}")
    print(f"{len(todo) - wrong} of {len(todo)} behaved as expected")
    return bool(wrong)


if __name__ == "__main__":
    sys.exit(one(int(sys.argv[1])) if len(sys.argv) > 1 else main())
