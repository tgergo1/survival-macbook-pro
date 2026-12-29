"""Compares every footprint of our boards with the one LCSC's part library (EasyEDA) has for the same part number. Needs the internet.

    python hardware/compare_library.py [folder with KiCad's footprints]

Two libraries drawn by different people seldom share a mistake. For each part with an LCSC number this lays the two footprints over each other in all four directions and
reports the largest distance between pads of the same number. It found the wrong order of the LXRW19V's pads. Left out are resistors and capacitors, and parts whose number
is only known at another shop: those of the list MORE are compared with the same chip under another order number.
"""
import json
import math
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "scripts"), str(HERE / "boards"), str(HERE / "dock")]
import bom  # noqa: E402
import build_schematic as S  # noqa: E402

KICAD = Path(sys.argv[1] if len(sys.argv) > 1 else "/usr/share/kicad/footprints")
URL = "https://easyeda.com/api/products/{}/components?version=6.4.19.5"
FAR = 0.45                                   # mm, some libraries make long pads: more than this apart, or pads that only one of them has, needs a look
MORE = {"TPS26750": "C9900183746", "LTC4364IDE": "C688304", "NMOS 100V 3mohm": "C22408528", "TVS3300": "C2868943", "USB2514BI-AEZG": "C633338", "USB2517I-JZX": "C478081",
        "SKY16602-632LF": "C4468124", "ADL5904": "C206813", "TSS2-53LNB+": "C30734237"}
# Looked at by hand: the pads agree, only the names or the number of pieces differ
SEEN = {"NMOS 80V 7mohm": "1 to 3 are S, 4 is G, 5 to 8 are D", "PMOS 80V 25mohm": "1 to 3 are S, 4 is G, 5 to 9 are D", "NMOS 100V 3mohm": "1 to 3 are S, 4 is G, 5 is D",
        "DF40C-100DS": "numbered in rows there; ours follow Raspberry Pi: odd on one side, even on the other", "NANO SIM 7P H1.37": "the shell's four pads have one name here",
        "TF-01A": "the shell's pads have one name here", "TLV1117LV33": "the tab is pin 2", "LC_FILTER": "2 and 4 are the ground in the middle", "TPS25947": "the corner pads are of two pieces here"}


def ours():
    """{(footprint, value): its FH34SRJ width or None} of all boards."""
    import build_boards as B
    dock = [p for *_, groups in S.SHEETS for _, parts in groups for p in parts]
    found = {(S.footprint(p), p["value"], p["kind"]) for p in dock}
    for name in bom.BOARDS:
        B.load(name)
        found |= {(S.footprint(p), p["value"], p["kind"]) for *_, groups in B.D.SHEETS for _, parts in groups for p in parts}
    return sorted(q for q in found if q[0] and q[2] not in ("R", "C"))


def number(value, kind):
    width = re.match(r"FH34SRJ-(\d+)S", kind)
    if width:
        return bom._FPC[int(width[1])]
    for table, k in ((bom.CHIPS, 2), (bom.SMALL, 1), (bom.DOCK, 1)):
        for name in (value, kind):
            if name in table and re.fullmatch(r"C\d+", table[name][k]):
                return table[name][k]
    return MORE.get(value) or MORE.get(kind)


def pads_here(footprint):
    lib, name = footprint.split(":")
    folder = {"dock": HERE / "dock/dock.pretty", "boards": HERE / "boards/boards.pretty"}.get(lib, KICAD / f"{lib}.pretty")
    out = {}
    for n, x, y in re.findall(r'\(pad "([^"]+)"\s+\w+\s+\w+\s+\(at (-?[\d.]+) (-?[\d.]+)', (folder / f"{name}.kicad_mod").read_text()):
        out.setdefault(n, set()).add((float(x), float(y)))
    return out


def pads_there(lcsc):
    file = Path(tempfile.gettempdir()) / "easyeda" / f"{lcsc}.json"
    file.parent.mkdir(exist_ok=True)
    if not file.exists():
        subprocess.run(["curl", "-sSf", "--max-time", "30", "-o", str(file), URL.format(lcsc)], check=True)
    out = {}
    for shape in json.loads(file.read_text())["result"]["packageDetail"]["dataStr"]["shape"]:
        f = shape.split("~")
        if f[0] == "PAD":
            out.setdefault(f[8], set()).add((float(f[2]) * 0.254, float(f[3]) * 0.254))          # in units of 10 mil
    return out


def apart(a, b):
    """The largest distance between pads of the same number, in the best of four directions, and that number."""
    both, best = [n for n in a if n in b and len(a[n]) == len(b[n]) == 1], (math.inf, "")
    for turn in range(4 if len(both) > 1 else 0):
        rows = []
        for n in both:
            (x, y), = a[n]
            for _ in range(turn):
                x, y = y, -x
            (u, v), = b[n]
            rows.append((u - x, v - y, n))
        mx, my = (sum(r[k] for r in rows) / len(rows) for k in (0, 1))
        best = min(best, max((math.hypot(r[0] - mx, r[1] - my), r[2]) for r in rows))
    return (*best, len(both))


def main():
    done, look = 0, 0
    for footprint, value, kind in ours():
        lcsc = number(value, kind)
        if not lcsc:
            continue
        a, b = pads_here(footprint), pads_there(lcsc)
        far, worst, both = apart(a, b)
        done += 1
        if far > FAR or both < min(len(a), len(b)) - 1:
            seen = SEEN.get(value) or SEEN.get(kind)
            look += not seen
            print(f"{'     ' if seen else 'LOOK '}{value:26}{lcsc:12}{footprint.split(':')[1]:46}{both} of {len(a)} pads compared, {far:.2f} mm apart at {worst or 'none'}{': ' + seen if seen else ''}")
    print(f"{done} parts compared, {look} to look at")
    return bool(look)


if __name__ == "__main__":
    sys.exit(main())
