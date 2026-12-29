"""Do the small capacitors that matter stand at the pins they serve?

    python3 hardware/dock/check_close.py           with KiCad's own Python

The placement takes a capacitor's pins by their net. Where a net has several, a capacitor can end up at the wrong one, and nothing else notices: the circuit
is right, the tracks are there, and only the centimetres in between make the chip's supply ring. Measured pad to pad, straight. The limits are what is
usual for each kind of pin, loosened where the current is small and a resistor stands in front.
"""
import math
import sys
from pathlib import Path

import pcbnew

HERE = Path(__file__).resolve().parent
# (board, chip, net, most mm to the nearest capacitor on it)
RULES = [
    ("dock", "U1", "CHG_LDO", 5), ("dock", "U5", "MCC_LDO", 5), ("dock", "U11", "MCD_LDO", 5), ("dock", "U3", "CHG_LDO", 7), ("dock", "U7", "MCC_LDO", 5), ("dock", "U13", "MCD_LDO", 5),                  # companions and memories of the PD controllers
    ("dock", "U4", "GC_VCC", 5), ("dock", "U9", "GB_VCC", 6), ("dock", "U14", "GD_VCC", 5), ("dock", "U8", "GS_VCC", 11),          # gates: behind 100 ohm
    ("front_end", "U5", "TRIP_REF", 5),                                                                        # the guard's threshold of 49 mV
    ("modem", "U5", "MODEM_1V8", 5),
]


def nearest(board, chip, net):
    """The way from the farthest pin of a chip on this net to the capacitor next to it."""
    pads = [(f.GetReference(), pcbnew.ToMM(p.GetPosition().x), pcbnew.ToMM(p.GetPosition().y)) for f in board.GetFootprints() for p in f.Pads() if p.GetNetname() == net]
    pins, caps = [q for q in pads if q[0] == chip], [q for q in pads if q[0][0] == "C"]
    if not pins or not caps:
        return None
    return max(min((math.dist(p[1:], c[1:]), c[0]) for c in caps) for p in pins)


def main():
    bad, boards = 0, {}
    for name, chip, net, most in RULES:
        if name not in boards:
            boards[name] = pcbnew.LoadBoard(str(HERE / "dock.kicad_pcb" if name == "dock" else HERE.parent / "boards" / name / f"{name}.kicad_pcb"))
        found = nearest(boards[name], chip, net)
        fine = found is not None and found[0] <= most
        bad += not fine
        print(f"{'ok  ' if fine else 'FAIL'} {name} {chip} {net}: " + (f"{found[1]} is {found[0]:.1f} mm away, at most {most}" if found else "no such pin or no capacitor on it"))
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
