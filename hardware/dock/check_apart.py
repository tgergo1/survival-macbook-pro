"""How far is the charger's 48 V from everything that touches the Mac, in copper: python3 hardware/dock/check_apart.py     (KiCad's own Python)

The circuit keeps them apart with two barriers (single_faults.py). A drop of water or a solder ball knows no circuit: here every track, via, pad and area
that carries the charger's voltage is measured against every one that leads to a contact of the Mac's two sockets, on every layer. 0.2 mm bare copper stands
50 V (IPC-2221B asks for 0.1 mm inside and 0.13 mm outside under the coating), and the pins of the USB socket's guard chip stand 0.4 mm apart anyway.
"""
import sys
from pathlib import Path

import pcbnew

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from routing import LAYERS, xy  # noqa: E402

HOT = ("VCHG", "VSYS", "GC_SRC", "GC_SNS")
MAC = ("VMACC", "VMACD", "GB_SRC", "GD_SRC", "GS_SNS")
LIMIT = 0.2          # mm


def main():
    board = pcbnew.LoadBoard(str(HERE / "dock.kicad_pcb"))
    ports = {p.GetNetname() for f in board.GetFootprints() if f.GetReference() in ("J2", "J3") for p in f.Pads()} - {"", "GND"}
    sides = {**{n: 0 for n in HOT}, **{n: 1 for n in (*MAC, *ports)}}
    things = {layer: ([], []) for layer in LAYERS.values()}
    items = [*board.GetTracks(), *(p for f in board.GetFootprints() for p in f.Pads()), *(z for z in board.Zones() if not z.GetIsRuleArea())]
    for q in items:
        side = sides.get(q.GetNetname())
        if side is None:
            continue
        for layer, both in things.items():
            if q.IsOnLayer(layer):
                both[side].append((q.GetFilledPolysList(layer) if isinstance(q, pcbnew.ZONE) else q.GetEffectiveShape(layer), q))
    worst = (9.0, "")
    for name, layer in LAYERS.items():
        for a, qa in things[layer][0]:
            for b, qb in things[layer][1]:
                d = next((k / 50 for k in range(0, 26) if a.Collide(b, pcbnew.FromMM(k / 50))), None)
                if d is not None and d < worst[0]:
                    worst = d, f"{qa.GetNetname()} and {qb.GetNetname()} on {name} near {[round(v, 1) for v in xy(qb.GetPosition())]}"
    n = sum(len(both[0]) * len(both[1]) for both in things.values())
    bad = worst[0] < LIMIT
    print(f"{'FAIL' if bad else 'ok  '} {n} pairs of copper: the charger's voltage stays " + (f"{worst[0]:.2f} mm from what touches the Mac ({worst[1]})" if worst[1] else "more than 0.5 mm from what touches the Mac"))
    return int(bad)


if __name__ == "__main__":
    sys.exit(main())
