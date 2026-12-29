"""Checks the finished layouts of the seven small boards: KiCad's rules, every pin against the diagram, and the supply copper.

    python3 hardware/boards/check_layouts.py [board ...]          KiCad's own Python with numpy and scipy, kicad-cli

The supply copper is worked out as for the dock (hardware/dock/check_copper.py), here with the tracks and on a 0.1 mm net, with 35 um on the two
faces and 17 um inside, which is what a factory gives unless asked. Currents are peaks: watts from scripts/sled_config.py at 5 V, or the part's limit.
"""
import json
import re
import subprocess
import sys

import pcbnew

import build_layouts as BL
import check_copper as CC
import check_nets as CN
import crosstalk

DROP = 0.10                                 # V, most that a rail may lose on one of these boards
VIA, WIDTH = 1.8, 9.0                       # A in one via at the peak (6 mW in it; the dock has 2.1 A), A per mm of copper
MODEM, WIFI, PM3, AIRSPY, FRONT, FLIPPER, LORA, BLE = (BL.BOARDS.PEAK_A[q] for q in "LTE WIFI PM3 AIRSPY FRONT FLIPPER LORA BLE".split())
HEADING, FANS, HUB = 0.5, (0.45, 0.1, 0.1), 0.4                        # the heading jack at its limit: its cable leaves the sled
OUT = {"U14": ("5V_LTE", "J3", "1 2 3 4 5 6", MODEM), "U15": ("5V_FRONT", "J9", "1 2", FRONT), "U16": ("5V_WIFI", "J6", "1 2", WIFI), "U18": ("5V_PM3", "J4", "1 2", PM3), "U19": ("5V_FLIPPER", "J7", "1 2", FLIPPER),
       "U20": ("5V_LORA", "J5", "1 2", LORA), "U21": ("5V_BLE", "J8", "1 2", BLE), "U22": ("5V_HDG", "J10", "1", HEADING)}
TAKES = [(u, "1", a) for u, (_, _, _, a) in OUT.items()] + [("U17", "1", AIRSPY), ("U3", "3", HUB), *[(f"J{11 + k}", "1", a) for k, a in enumerate(FANS)]]
TOTAL = sum(a for *_, a in TAKES)
RAILS = {          # board: [(net, what, A, from, to with its share)]
    "usb_hub": [("5V", "dock's flex to all switches, blowers, 3.3 V, everything at once", TOTAL, [("J1", "24 25 26 27 28 29 30 31 32 33 34", 1)], [(u, p, a / TOTAL) for u, p, a in TAKES]),
                *[(net, f"switch to {j}", a, [(u, "6", 1)], [(j, pins, 1)]) for u, (net, j, pins, a) in OUT.items()],
                ("AIRSPY_RAW", "switch to coil", AIRSPY, [("U17", "6", 1)], [("L1", "1", 1)]), ("5V_AIRSPY", "coil to J2", AIRSPY, [("L1", "2", 1)], [("J2", "1 2", 1)]),
                ("+3V3", "regulator to the USB hub", HUB, [("L2", "2", 1)], [("U1", "5 10 13 24 46 52 57 64", 1)])],
    "modem": [("5V", "flex to converter", MODEM, [("J1", "11 12 13 14 15 16", 1)], [("U1", "3", 1)]), ("BUCK_SW", "converter to coil", 2.0, [("U1", "5", 1)], [("L1", "1", 1)]),
              ("VBAT", "coil to modem", 2.0, [("L1", "2", 1)], [("U2", "57 58", .7), ("U2", "59 60", .3)])],
    "lora": [("5V", "flex to regulator", LORA, [("J1", "7 8", 1)], [("U2", "1", 1)]), ("+3V3", "regulator to module", LORA, [("U2", "5", 1)], [("U1", "20", 1)])],
    "linux": [("5V", "flex to computer", 2.0, [("J1", "19 20 21 22", 1)], [("J2", "77 79 81 83 85 87", 1)])],
    "front_end": [("5V", "flex to amplifier coil and regulator", FRONT, [("J1", "9 10", 1)], [("L2", "1", .6), ("U17", "1", .4)]), ("+3V3", "regulator to the last switch", 0.1, [("U17", "5", 1)], [("U10", "16", 1)])],
    "flipper": [("5V", "flex to regulator", FLIPPER, [("J1", "7 8", 1)], [("U14", "3", 1)]), ("+3V3", "regulator to processor and card reader", FLIPPER, [("U14", "2", 1)], [("U1", "14", .3), ("U5", "8", .7)])],
    "coils": [],
}
HARMLESS = {"connection_width"}             # thin joints between ground islands that have vias of their own


def rules(pcb, report):
    subprocess.run(["kicad-cli", "pcb", "drc", "--severity-all", "--all-track-errors", "-o", str(report), str(pcb)], check=True, capture_output=True)
    text = report.read_text()
    kinds = re.findall(r"^\[(\w+)\]", text, re.M)
    return kinds, int(re.search(r"Found (\d+) unconnected", text)[1])


def copper(name):
    p = BL.use(name)
    CC.LAYERS, CC.xy, CC.H, CC.TRACKS, CC.INNER = BL.RT.LAYERS, BL.RT.xy, 0.1, True, 0.017
    x0, y0, x1, y1 = p.RECT
    CC.X0, CC.Y0, CC.NX, CC.NY = x0, y0, round((x1 - x0) * 10) + 1, round((y1 - y0) * 10) + 1
    CC.DEPTH = {q: p.THICK * k / (len(CC.LAYERS) - 1) for k, q in enumerate(CC.LAYERS)}
    board, rows = pcbnew.LoadBoard(str(BL.BB.PCB)), []
    for net, what, amps, sources, sinks in RAILS[name]:
        r = CC.solve(board, net, amps, sources, sinks)
        if r is None:
            print(f"FAIL {name} {net}: the copper is in pieces")
            rows.append(dict(net=net, bad=True))
            continue
        drop, loss, dense, via, _ = r
        bad = bool(drop > DROP or dense > WIDTH or via > VIA)
        rows.append(dict(net=net, what=what, amps=round(amps, 2), drop_mv=round(drop * 1000, 1), loss_mw=round(loss * 1000), a_per_mm=round(dense, 1), via_a=round(via, 2), bad=bad))
        print(f"{'FAIL' if bad else '    '} {name:10}{net:12}{what:66}{amps:5.2f} A {drop * 1000:6.1f} mV {loss * 1000:5.0f} mW  at most {dense:4.1f} A/mm, {via:4.2f} A in a via")
    return rows


def main(names):
    bad = 0
    for name in names:
        folder = BL.HERE / name
        kinds, loose = rules(folder / f"{name}.kicad_pcb", folder / "drc.txt")
        wrong = [k for k in kinds if k not in HARMLESS]
        print(f"{'FAIL' if wrong or loose else 'ok  '} {name}: KiCad finds {loose} open connections, {len(wrong)} faults {wrong or ''}, {len(kinds) - len(wrong)} thin ground joints")
        if name == "coils":
            for q in sorted(folder.glob("coil_*.kicad_pcb")):
                k, n = rules(q, folder / f"drc_{q.stem}.txt")
                print(f"{'FAIL' if k or n else 'ok  '} {q.stem}: {len(k)} faults, {n} open connections")
                bad += bool(k or n)
        if name == "front_end":
            most, _ = crosstalk.loop(pcbnew.LoadBoard(str(folder / "front_end.kicad_pcb")))
            most = max(db for _, db in most)
            print(f"{'FAIL' if most > crosstalk.LIMIT else 'ok  '} front_end: what leaks from behind the amplifier to before it comes back at {most:.0f} dB at most, limit {crosstalk.LIMIT:.0f} dB")
            bad += most > crosstalk.LIMIT
        rows = copper(name)
        bad += bool(wrong or loose) + CN.compare(name, folder, BL.PLACES[name].ELSEWHERE) + sum(r["bad"] for r in rows)
        if rows:
            (folder / "copper.json").write_text(json.dumps(rows, indent=1) + "\n")
    print("all checks passed" if not bad else f"{bad} FAILED")
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:] or list(RAILS)))
