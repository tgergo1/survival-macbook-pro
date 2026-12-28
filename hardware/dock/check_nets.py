"""Compare the finished board with the circuit diagram, pin by pin: python3 hardware/dock/check_nets.py (KiCad's own Python, kicad-cli)

KiCad's "schematic parity" check says the same, but stops counting at 199 and also lists every net name that carries its sheet's name in front.
"""
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

import pcbnew

HERE = Path(__file__).resolve().parent


def compare(name, folder=HERE, elsewhere=()):
    """elsewhere: parts of the diagram that are not on this board."""
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["kicad-cli", "sch", "export", "netlist", "--format", "kicadxml", "-o", f"{tmp}/n.xml", str(folder / f"{name}.kicad_sch")], check=True, capture_output=True)
        root = ET.parse(f"{tmp}/n.xml").getroot()
    drawn = {(q.get("ref"), q.get("pin")): n.get("name") for n in root.iter("net") for q in n.iter("node") if q.get("ref") not in elsewhere}
    board, bad = {}, []
    for f in pcbnew.LoadBoard(str(folder / f"{name}.kicad_pcb")).GetFootprints():
        for p in f.Pads():
            if p.GetNumber():
                board.setdefault((f.GetReference(), p.GetNumber()), set()).add(p.GetNetname())
    for pin, net in drawn.items():
        want = "" if net.startswith("unconnected-") else net.rsplit("/", 1)[-1]
        if board.get(pin, {""} if not want else {"no pad"}) != {want}:
            bad.append((pin, net, board.get(pin)))
    bad += [(pin, "not in the diagram", nets) for pin, nets in board.items() if pin not in drawn and nets != {""}]
    bad += [(c.get("ref"), "not on the board") for c in root.iter("comp") if c.get("ref") not in elsewhere and not any(r == c.get("ref") for r, _ in board)]
    for b in bad:
        print("FAIL", *b)
    print(f"{len(drawn)} pins compared, {len(bad)} differences")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(compare("dock"))
