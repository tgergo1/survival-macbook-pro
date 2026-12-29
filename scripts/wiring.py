"""The wiring plan: what every cable is, what each of its contacts carries, and how long it is.

    python scripts/wiring.py            writes docs/wiring_plan.md and hardware/cables.csv, hardware/pinouts.csv, hardware/antennas.csv (the antenna shopping list)

Routes, contact counts and loads come from sled_config.py; coax and lead lengths are measured by build_sled.py
(model/cable_lengths_mm.json). check_model.py runs problems() below against the finished model.

Contact numbers: a flat flex that is never folded swaps ends. Both connectors sit on top of their boards and face each
other, so contact 1 of the first meets the LAST contact of the second. Every pinout here gives both numbers.
"""
import csv
import json
import math
from pathlib import Path

from sled_config import (
    COVER_ELEMENTS, COVER_FEEDS, COVER_WHIPS, GNSS_PATCH, PRODUCTS, BOARDS, BRIDGE, FFC, FFC_PACKED, FFC_ROUTES, FPC_SIZES, FPC_TABS, HACKRF, HACKRF_HOLES, HEADING_JACK, INNER_LINKS, KRAKEN_RECT, LANES, LEADS, LINUX,
    LORA_STACK, PCB_Z0, BASE_T, POWER, POWER_W, COAX_BUY, COAX_BUY_COVER, COAX_SLACK, INCH, USB_PADS, USB_TAP_MAX, ffc_signals, ffc_ways, ffc_width,
)

ROOT = Path(__file__).resolve().parents[1]

# ------------------------------------------------------------------ signals
# Per cable: data pairs (name of the D-/D+ pair), then control wires. The order of the pairs lets them run on the dock board without crossing. "both ways" and directions are seen from the first board.
SIGNALS = {
    "Dock -> KrakenSDR": (["USB_KRAKEN"], []),
    "Dock -> HackRF": (["USB_HACKRF"], ["HACKRF_TX_EN"]),
    "Dock -> Linux": (["USB_KRAKEN_LX", "USB_LINUX", "USB_WIFI_LX"], ["HDG_TX", "HDG_RX", "LINUX_OFF_N"]),
    "Dock -> USB hub": (["USB_WIFI_LX", "USB_HUB"], ["I2C_SDA", "I2C_SCL", "SILENCE_N", "SHED_N", "HDG_TX", "HDG_RX"]),
    "Hub -> Airspy HF+": (["USB_AIRSPY"], []),
    "Hub -> LTE modem": (["USB_LTE"], []),
    "Hub -> Proxmark3": (["USB_PM3"], []),
    "Hub -> LoRa": (["USB_LORA"], []),
    "Hub -> Wi-Fi": (["USB_WIFI"], []),
    "Hub -> Flipper Zero": (["USB_FLIPPER"], []),
    "Hub -> BLE dongle": (["USB_BLE"], []),
    "Hub -> front end": ([("I2C_SDA", "I2C_SCL")], ["SILENCE_N"]),
    "Hub -> heading jack": ([("HDG_RX", "HDG_TX")], []),
}
MEANING = {
    "HACKRF_TX_EN": "high lets the HackRF transmit; the radio silence switch pulls it low by wire",
    "SILENCE_N": "low: the radio silence switch is on; opens the load switches of everything that transmits, without software",
    "SHED_N": "low: the charger is gone; opens the big loads' switches on the hub within 0.2 ms, without software",
    "I2C_SDA": "dock microcontroller to the hub's load switches, blower controller and the HackRF front end",
    "I2C_SCL": "clock of the same bus",
    "HDG_TX": "true-heading unit talks to the Linux computer (3.3 V serial, 115200)",
    "HDG_RX": "the Linux computer sets up the heading unit",
    "LINUX_OFF_N": "low asks the Linux computer to shut down before its power goes",
}
# what the design needs to arrive on each cable, whatever else changes
MUST_CARRY = {"Dock -> USB hub": {"SILENCE_N", "SHED_N", "I2C_SDA", "I2C_SCL", "HDG_TX", "HDG_RX"}, "Dock -> HackRF": {"HACKRF_TX_EN"},
              "Hub -> front end": {"SILENCE_N", "I2C_SDA", "I2C_SCL"}, "Hub -> heading jack": {"HDG_TX", "HDG_RX"}, "Dock -> Linux": {"HDG_TX", "HDG_RX"}}
HIGH_SPEED = {"Dock -> KrakenSDR", "Dock -> HackRF", "Dock -> Linux", "Dock -> USB hub", "Hub -> Airspy HF+", "Hub -> LTE modem", "Hub -> Wi-Fi"}

# which board each end must stand on: start of the board's name in BOARDS, or a plan rectangle
_RECT = {b["name"]: b["rect"] for b in BOARDS}
_hx = [h[0] for h in HACKRF_HOLES]
_hc = HACKRF["center"]
RECTS = {
    "Dock": next(r for n, r in _RECT.items() if n.startswith("Dock board")), "Hub": next(r for n, r in _RECT.items() if n.startswith("USB 2.0 hub")),
    "KrakenSDR": KRAKEN_RECT, "HackRF": (_hc[0] - 60, _hc[1] - 37.5, _hc[0] + 60, _hc[1] + 37.5), "Linux": LINUX["rect"], "USB hub": None,
    "Airspy HF+": next(r for n, r in _RECT.items() if n.startswith("Airspy")), "LTE modem": next(r for n, r in _RECT.items() if n.startswith("LTE")),
    "Proxmark3": next(r for n, r in _RECT.items() if n.startswith("Proxmark3")), "LoRa": next(r for n, r in _RECT.items() if n.startswith("LoRa")),
    "Wi-Fi": next(r for n, r in _RECT.items() if n.startswith("Wi-Fi")), "Flipper Zero": next(r for n, r in _RECT.items() if n.startswith("Flipper")),
    "BLE dongle": next(r for n, r in _RECT.items() if n.startswith("BLE")), "front end": next(r for n, r in _RECT.items() if n.startswith("HackRF front end")),
    "heading jack": HEADING_JACK["board"],
}
RECTS["USB hub"] = RECTS["Hub"]


def pinout(name, n5v):
    """Signals of a flex, contact 1 first: 5 V, as many grounds, a guard, each pair with a ground after it, control wires, spare grounds."""
    pairs, wires = SIGNALS[name]
    out = ["5V"] * n5v + ["GND"] * (n5v + (name not in FFC_PACKED))
    for p in pairs:
        out += [*(p if isinstance(p, tuple) else (p + "_N", p + "_P")), "GND"]
    out += wires
    return out + ["GND"] * (ffc_ways(n5v, name) - len(out))


def flex_length(pts):
    return sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))


def _inside(q, r, grow=0.0):
    return r[0] - grow <= q[0] <= r[2] + grow and r[1] - grow <= q[1] <= r[3] + grow


COVER_BUY = {(n if n in COVER_FEEDS else f"{n} (cover)"): q for n, q in COAX_BUY_COVER.items()}      # as the cables are called in the tables
FAR_END = ("Wi-Fi A", "Wi-Fi B")         # their radio has U.FL jacks, so the MHF4 end of the cable goes to the antenna board


def coax_spare(lengths, name):
    """How much longer than its route the bought cable is, mm."""
    if name in COVER_BUY:
        return lengths["cover_spare"][name.removesuffix(" (cover)")]
    return COAX_BUY[name][1] * INCH - lengths[name]


def problems():
    """Everything about the wiring that can be checked from the numbers alone."""
    bad = []
    for name, pts, n5, _, _ in FFC_ROUTES:
        a, b = name.split(" -> ")
        if name not in SIGNALS:
            bad.append(f"{name}: nobody said what its contacts carry")
            continue
        n_pairs, wires = len(SIGNALS[name][0]), SIGNALS[name][1]
        want = 2 * n5 + (name not in FFC_PACKED) + 3 * n_pairs + len(wires)
        if want != ffc_signals(n5, name):
            bad.append(f"{name}: {want} signals planned, but the cable is drawn for {ffc_signals(n5, name)}")
        if ffc_ways(n5, name) not in FPC_SIZES:
            bad.append(f"{name}: no {ffc_ways(n5, name)}-contact connector is sold")
        missing = MUST_CARRY.get(name, set()) - set(pinout(name, n5))
        if missing:
            bad.append(f"{name}: does not carry {', '.join(sorted(missing))}")
        for q, where in ((pts[0], a), (pts[-1], b)):
            if not _inside(q, RECTS[where]):
                bad.append(f"{name}: its connector is not on the {where} board")
        for pad in USB_PADS.get(name, ()):
            d = max(0.0, math.dist(pts[-1], pad))
            if d > USB_TAP_MAX:
                bad.append(f"{name}: ends {d:.0f} mm from the board's USB socket, more than {USB_TAP_MAX:.0f} mm")
    volts, amps = POWER["mac_voltages"][0], POWER["mac_max_w"] / POWER["mac_voltages"][0]
    for sled_port, _ in BRIDGE["links"]:
        v, a, _ = BRIDGE.get("emarkers", {}).get(sled_port, (0, 0, 0))
        if "140 W" in sled_port and (v < volts or a < amps):
            bad.append(f"bridge: the charging link's marker chip allows {v} V {a} A, the Mac's charger needs {volts} V {amps:.0f} A")
    lengths = json.loads((ROOT / "model/cable_lengths_mm.json").read_text())
    for name in [n for n, *_ in INNER_LINKS] + list(LANES) + list(COVER_BUY):      # every coax is bought at a stock length
        spare = coax_spare(lengths, name)
        if spare < COAX_SLACK:
            bad.append(f"coax {name}: the bought cable is only {spare:.1f} mm longer than its route, it needs {COAX_SLACK:g}")
    room = PCB_Z0 - BASE_T
    if LORA_STACK["module"] + LORA_STACK["clear"] > room:
        bad.append(f"LoRa module: {LORA_STACK['module']} mm does not fit the {room:.1f} mm pocket")
    can = next(b for b in BOARDS if b["name"].startswith("LoRa"))["cans"][0][4]
    if can < LORA_STACK["module"]:
        bad.append(f"LoRa module: drawn {can} mm high, its data sheet says {LORA_STACK['module']} mm")
    return bad


# ------------------------------------------------------------------ documents


def cables():
    """One row per cable: id, name, kind, ends, length to order, bends."""
    lengths = json.loads((ROOT / "model/cable_lengths_mm.json").read_text())
    rows = []
    for k, (name, pts, n5, loads, _) in enumerate(FFC_ROUTES, 1):
        a, b = name.split(" -> ")
        n = ffc_ways(n5, name)
        rows.append(dict(id=f"F{k:02d}", name=name, kind="flat flex, 2 layers", start=f"{a} board, FH34SRJ-{n}S-0.5SH(50)",
                         end=(f"FH34SRJ-{n}S-0.5SH(50) {'on a glued tab on' if name in FPC_TABS else 'on'} the {b} board"),
                         length=flex_length(pts), detail=f"{n} contacts, {0.5 * (n + 1):.1f} mm wide",
                         bends=f"{len(pts) - 2} L-corner" + ("s" if len(pts) - 2 != 1 else "") + ", not folded", amps=sum(POWER_W[q] for q in loads) / 5))
    k = 0
    for name in [n for n, *_ in INNER_LINKS] + list(LANES) + list(COVER_FEEDS):
        k += 1
        inner, cover = any(name == q[0] for q in INNER_LINKS), name in COVER_FEEDS
        what, inch = COVER_BUY[name] if cover else COAX_BUY[name]
        near, far = ("U.FL", "MHF4") if name in FAR_END else ("MHF4", "U.FL")
        tab = " on a glued tab" if any(name in b.get("ufl", {}) and b.get("retermination") for b in BOARDS) or name in HACKRF["ufl"] else ""
        rows.append(dict(id=f"C{k:02d}", name=name, kind=f"{what}, {inch} in", start=f"{near} plug{tab}",
                         end="MHF4 plug (front end)" if inner else f"through rear wall, hinge and cover: {far} plug on the antenna board" if cover else f"SMA bulkhead jack, y = {LANES[name]:g} mm",
                         length=inch * INCH - coax_spare(lengths, name), buy=inch * INCH, detail="five of the same article" if name.startswith("Kraken") else "",
                         bends=f"{'8 bends' if cover else '1 bend'} of {INNER_LINKS[0][3] if inner else 5:g} mm" if cover or inner else "1 bend of 5 mm, S-bend into the jack", amps=0))
    whips, elements = {q[0]: q[4] for q in COVER_WHIPS}, {q[0]: q[7] for q in COVER_ELEMENTS}
    for name in LANES:                                       # from the rail that screws onto the SMA jacks, through the hinge, into the cover
        k += 1
        what, inch = COVER_BUY[f"{name} (cover)"]
        end = "MHF4 plug on the antenna board, whose trace leads to " + (f"the {whips[name]}'s SMA jack" if name in whips else "the YouLoop's SMA jack" if name == "Airspy HF+" else f"the {elements[name]}'s own plug")
        rows.append(dict(id=f"C{k:02d}", name=f"{name} (cover)", kind=f"{what}, {inch} in", start=f"U.FL plug on the rail's board, whose trace leads to the SMA plug at y = {LANES[name]:g} mm", end=end,
                         length=inch * INCH - coax_spare(lengths, f"{name} (cover)"), buy=inch * INCH, detail="five of the same article" if name.startswith("Kraken") else "", bends="through the hinge pin, none under 4 mm", amps=0))
    for k, q in enumerate(LEADS, 1):
        rows.append(dict(id=f"W{k:02d}", name=q["name"], kind=f"{q['n']} loose wires, {q['od']} mm over insulation",
                         start="Pico-EZmate plug, 4 contacts, on the hub" if q["conn"] else "soldered to the coil board",
                         end="the blower's own leads, cut to length" if q["conn"] else f"soldered to the {q['name'].replace(' coil', '')} board's antenna pads",
                         length=lengths["leads"][q["name"]], detail=", ".join(q["signals"]), bends="free, no sharp folds", amps=0))
    return rows


def round_up(x, step=5):
    return int(math.ceil(x / step) * step)


HEAD = """# Wiring plan

Generated by `scripts/wiring.py` from the 3D model's numbers. Do not edit by hand.

**Status: a plan to order and build from, with nothing built yet.** Lengths and routes are measured on the 3D model. What has to be
measured or confirmed on real parts first is listed under [Before you order](#before-you-order). The dock board's circuit diagram is in
[`hardware/dock/`](../hardware/dock/README.md).

## How to read it

- Coordinates are in mm from the sled's front left corner: x to the right, y to the rear.
- **Drawn** is the length of the route. **Order** adds what the ends need: 1 mm per flex end and 25 mm for loose wires.
  Every coax is a ready-made cable from [Data Alliance](https://www.data-alliance.net/) in the next stock length, so nothing is crimped. What is too long
  is laid flat under the boards or in the cover's foam. The five KrakenSDR cables are one article, and so are their five in the cover. The shop does not
  promise how equal they are, so the KrakenSDR's own calibration has to take out the rest.
- **Contact numbers swap on every flat flex.** It is never folded, and its two connectors face each other, so contact 1 at the start is the last
  contact at the end. The pinouts give both numbers. Lay out the boards from these tables, not by copying contact numbers across.
- All flex contacts face down, towards the boards. The ground plane is on the upper face, towards the top plate. The ends need a stiffener that
  makes them 0.3 mm thick, which is what the FH34SRJ connector takes.
"""

BEFORE = """## Before you order

| Check | Why |
|---|---|
| Measure the KrakenSDR board: outline, and where its power and data USB-C sockets are | The board is not published. F01 ends midway between the two sockets on KrakenRF's case drawing |
| Measure the USB socket on your Airspy, Wi-Fi adapter, Proxmark3, Flipper Zero and nRF52840 Dongle | The glued tabs should sit next to it. Only the Airspy's place was read from photos; the others are not measured |
| Fit both blower samples | Neither data sheet says where the leads come out or how long they are, and the outlet shape is not confirmed |
| Confirm the Pico-EZmate plug and its mating header, and their height with the wires in | The model leaves 7.0 x 5.0 x 1.55 mm for each of the three |
| Print a paper template of the flexes at 1:1 and lay it in the milled base | Cheapest way to catch a mirrored contact order |
| Buy one ANT700, one ANT500 and the YouLoop and measure them: tube and elbow diameters, distance from the SMA nut to the elbow, the loop's two boxes | Their makers publish none of it. The slots leave room for 10.6 mm across and an elbow 15 mm behind the nut |
| Put 3 V on the GNSS coax at the modem carrier (bias tee) | The bought patch has its amplifier inside and draws about 9 mA through the cable |
| Plug one MHF4 end into each board's own coax jack | Several makers sell this size under several names (MHF4, MHF 4L, W.FL2); they are meant to mate, but nobody guarantees every pair |

"""


def shopping():
    """The bought antennas and their sockets, one row per product."""
    use = {}
    for feed, *_, product in COVER_WHIPS + COVER_ELEMENTS + [("GNSS", GNSS_PATCH["product"]), ("Airspy HF+", "YouLoop")]:
        use.setdefault(product, []).append(feed)
    use["142-0701-881"] = [q[0] for q in COVER_WHIPS] + ["YouLoop"]
    return [[len(v), PRODUCTS[k]["maker"], k, PRODUCTS[k]["what"], ", ".join(v), PRODUCTS[k]["price"], PRODUCTS[k]["stock"], PRODUCTS[k]["url"]] for k, v in use.items()]


def write_docs():
    rows = cables()
    extra = {"F": 2, "W": 25}
    out = [HEAD]
    for letter, title, intro in (
            ("F", "Flat flexes (USB, 5 V, control)", "0.5 mm pitch, two copper layers of 35 um, 0.15 mm thick. All 13 fit one flex-board order."),
            ("C", "Coax", "50 ohm micro-coax, 1.13 mm, bought ready-made with both ends on. \"On a glued tab\" means the bought board has no such connector: a 5 x 5 mm board with one is soldered to its freed antenna pads. "
             "The rows marked (cover) run from the rail on the SMA jacks to the antennas in the cover. All 14 coax cables of the cover pass through the hollow hinge pin and turn 180 degrees with it: test one hinge for wear first."),
            ("W", "Loose wires", "The first three belong to the blowers, the last two to the RFID coils under the base plate.")):
        out += [f"## {title}", "", intro, "", "| No. | Cable | From | To | Drawn, mm | Order, mm | Bends | Notes |", "|---|---|---|---|---|---|---|---|"]
        for r in [q for q in rows if q["id"][0] == letter]:
            r["order"] = round(r["buy"]) if letter == "C" else round(r["length"] + extra[letter], 1) if letter == "F" else round_up(r["length"] + extra[letter])
            note = r["detail"] + (f", {r['amps']:.2f} A" if r["amps"] else "")
            out.append(f"| {r['id']} | {r['name']} | {r['start']} | {r['end']} | {r['length']:.1f} | {r['order']} | {r['bends']} | {note} |")
        out.append("")
    out += ["## Flex routes and pinouts", "", "5 V contacts carry at most 0.35 A each.", ""]
    pins = []
    for k, (name, pts, n5, _, _) in enumerate(FFC_ROUTES, 1):
        p, n = pinout(name, n5), ffc_ways(n5, name)
        out += [f"### F{k:02d} {name}", "", f"Route (centre line): {' → '.join(f'({x:g}, {y:g})' for x, y in pts)}. Width {ffc_width(n5, name):.1f} mm"
                + (". 480 Mbit/s pairs: 90 ohm, 0.10 mm traces." if name in HIGH_SPEED else "."), "", "| Contact at the start | Contact at the end | Signal |", "|---|---|---|"]
        i = 0
        while i < n:                                         # runs of equal contacts on one line
            j = i
            while j + 1 < n and p[j + 1] == p[i]:
                j += 1
            a, b = (f"{i + 1}", f"{n - i}") if i == j else (f"{i + 1} to {j + 1}", f"{n - i} to {n - j}")
            out.append(f"| {a} | {b} | {p[i]}" + (f": {MEANING[p[i]]}" if p[i] in MEANING else "") + " |")
            i = j + 1
        out.append("")
        pins += [(f"F{k:02d}", name, q + 1, n - q, s) for q, s in enumerate(p)]
    out += ["## Wires from a glued tab to a bought board", "",
            "The tab is a 0.4 mm board with the FH34SRJ connector, glued to the back of the bought board. Four wires go from it to the pads of the removed USB socket:",
            "VBUS, ground (both at least 0.2 mm2 on the KrakenSDR, 0.08 mm2 elsewhere), D- and D+ as a tight twisted pair.", "",
            "| Board | Tab at | Longest wire, mm | Speed |", "|---|---|---|---|"]
    for name, pts, *_ in FFC_ROUTES:
        if name in FPC_TABS:
            d = max((math.dist(pts[-1], q) for q in USB_PADS.get(name, ())), default=None)
            out.append(f"| {name.split(' -> ')[1]} | ({pts[-1][0]:g}, {pts[-1][1]:g}) | {f'{d:.0f}' if d else 'not measured'} | {'480 Mbit/s, keep under 20 mm' if name in HIGH_SPEED else '12 Mbit/s, up to 45 mm is fine'} |")
    out += ["", "The KrakenSDR has two sockets: 5 V and ground go to the power one, D-, D+ and ground to the data one. On the HackRF, HACKRF_TX_EN is one more wire; where it "
            "attaches has to be taken from the HackRF's own circuit diagram.", "",
            "## The bridge", "", "To both ports the bridge is a USB-C cable, so it has to behave like one:", "", "| Link | Conductors | Marker chip must declare |", "|---|---|---|"]
    for sled_port, mac_port in BRIDGE["links"]:
        v, a, _ = BRIDGE["emarkers"].get(sled_port, (0, 0, 0))
        out.append(f"| {sled_port} → {mac_port} | VBUS, GND, CC" + (", VCONN, D+, D- (the HackRF's USB) | " if v else ", D+, D- (all other radios' USB) | ")
                   + (f"{v} V, {a} A, USB 2.0, EPR" if v else "nothing: 5 V, 3 A and USB 2.0 need no marker chip") + " |")
    out += ["", "Without the marker chip (Hynetek HUSB332) the Mac would charge at 20 V and 3 A at most. Both links are plain USB 2.0. The Mac must stay the USB host on the port that charges it, so the dock's PD controller asks for a data role swap there. If the Mac does not agree, the dock moves the HackRF to the hub on the data port. Try on the real Mac which of the two happens.", "",
            "## Heading jack and radio silence switch", "", "Heading jack, 3.5 mm 4 pole: tip 5 V, ring 1 HDG_TX, ring 2 HDG_RX, sleeve ground. The plug shorts neighbouring contacts "
            "as it slides in, so its 5 V has a 0.5 A current limit of its own on the hub. Plug it in with the sled switched off.", "",
            "The radio silence switch and its LED sit on a tongue of the dock board, so they have no cable.", "", BEFORE,
            "## Why the LoRa radio is a bare module", "", f"The pocket under a board is {PCB_Z0 - BASE_T:.1f} mm deep. The RAK4630 module is {LORA_STACK['module']:.1f} mm high "
            "([data sheet](https://docs.rakwireless.com/product-categories/wisduo/rak4630-module/datasheet/)), so soldered to our own 35 x 30 mm carrier it leaves "
            f"{PCB_Z0 - BASE_T - LORA_STACK['module']:.1f} mm. The RAK4631 as sold puts a second board and a plug-in connector under the same module. Even with the thinnest usual "
            f"board ({LORA_STACK['plug_in'][1]} mm) and the lowest connector made ({LORA_STACK['plug_in'][2]} mm) that is {sum(LORA_STACK['plug_in']):.1f} mm, so it cannot fit. RAK does not state its real height in text; "
            "it can only be more. The carrier needs a 3.3 V regulator, USB on module pins 1 to 3, a programming header on pins 17 to 19 and an MHF 4L jack on pin 37.", ""]
    (ROOT / "docs/wiring_plan.md").write_text("\n".join(out))
    (ROOT / "hardware").mkdir(exist_ok=True)
    with open(ROOT / "hardware/cables.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["No.", "Cable", "Kind", "From", "To", "Drawn mm", "Order mm", "Bends", "Notes"])
        w.writerows([r["id"], r["name"], r["kind"], r["start"], r["end"], f"{r['length']:.1f}", r["order"], r["bends"], r["detail"]] for r in rows)
    with open(ROOT / "hardware/pinouts.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["No.", "Cable", "Contact at the start", "Contact at the end", "Signal"])
        w.writerows(pins)
    with open(ROOT / "hardware/antennas.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Quantity", "Maker", "Part number", "What", "For", "Price each, untaxed", "Stock when checked", "Shop or maker's page"])
        w.writerows(shopping())
    return rows


if __name__ == "__main__":
    rows_ = write_docs()
    for p_ in problems():
        print("FAIL", p_)
    print(f"{len(rows_)} cables written to docs/wiring_plan.md, hardware/cables.csv, hardware/pinouts.csv and hardware/antennas.csv")
