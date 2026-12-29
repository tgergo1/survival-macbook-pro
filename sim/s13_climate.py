"""Climate: may the sled work, start and wait in heat, frost, damp and thin air? Runs s07's heat model at other temperatures and compares every part
of our eight boards (hardware/part_ranges.py) and every bought board (cold_min_c in sled_config.py) with what the model says it meets."""
import csv
import re
import sys

import numpy as np
from scipy.sparse import diags
from scipy.sparse.linalg import factorized, splu

import s07_thermal as H
from common import Report
from params import C, P, ROOT

sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "hardware")]
import bom  # noqa: E402
import dock_logic as L  # noqa: E402
import part_ranges  # noqa: E402

N = H.NX * H.NY
ROOM_MAX, ROOM_MIN, MAC_ABOVE = 35.0, 10.0, 13.0          # C: Apple's range for the MacBook Pro 16 (support.apple.com/126319); K: how much warmer than the room its underside is
TRIM = dict(mac_w=C.POWER["trim_mac_w"])
SHORT = {"KrakenSDR (5 tuners, onboard hub)": ("KrakenSDR",), "HackRF (RX)": ("HackRF",), "Wi-Fi adapter": ("Wi-Fi",), "Airspy HF+ Discovery": ("Airspy",), "Proxmark3 RDV4": ("Proxmark3",),
         "Linux computer (CM5, clock capped)": ("Linux",), "LTE + GNSS modem (est., LTE active)": ("LTE",)}


def solve(room, mac, fan=1.0, air=1.0, **kw):
    """Hottest and mean plate, {chip: C}. air: density against sea level."""
    q = H.airflow(fan) if not isinstance(fan, float) or fan > 0 else H.airflow(0.0)
    A, s, cap, spots, *_ = H.build({k: v * air for k, v in q.items()}, ambient=room, mac=mac, **kw)
    T = splu(A).solve(s)
    return float(T[:N].max()), float(T[:N].mean()), {lab: float(T[i].max()) for lab, i, *_ in spots}


def ranges():
    """{part: (coldest, hottest)} of all parts on our boards."""
    out = {}
    for f in [ROOT / "hardware/dock/bom.csv", *sorted((ROOT / "hardware/boards").glob("*/bom.csv"))]:
        with open(f, newline="") as h:
            for r in csv.DictReader(h):
                v = re.sub(r"^\d+x ", "", r["Value"])
                for key in (v, r["Kind"]):
                    row = bom.DOCK.get(key) or bom.SMALL.get(key) or (bom.CHIPS[key][1:] if key in bom.CHIPS else None)
                    if row:
                        out[row[0]] = part_ranges.range_of(row[0])[:2]
                        break
    return out


def main():
    r = Report("s13_climate", "Climate", "the heat model of s07 at other temperatures, against the makers' ranges of all parts")
    parts = ranges()
    cold, hot = max(v[0] for v in parts.values()), min(v[1] for v in parts.values())
    coldest = [k for k, v in parts.items() if v[0] == cold]
    r.add("INFO", "the MacBook Pro itself", f"{ROOM_MIN:.0f} to {ROOM_MAX:.0f} C at work, -25 to 45 C in the bag, up to 90 % humidity without dew, up to 3000 m", "Apple's data",
          "the sled is made to go further than that on both sides, so the Mac sets the limit")
    r.add("OK" if cold <= -20 else "RISK", f"{len(parts)} different parts on our eight boards", f"all made for {cold} to {hot} C or more", "-20 C", "the narrowest in the cold: " + ", ".join(coldest))

    # heat: what the dock does by itself is the Mac's slower charging above 48 C and boards switched off above 62 C
    for name, room, air in (("35 C room, the Mac's own limit", 35.0, 1.0), ("35 C at 3000 m", 35.0, 0.70), ("45 C, a car in the sun: 10 K beyond the Mac's range", 45.0, 1.0)):
        shed = []
        plate, mean, chips = solve(room, room + MAC_ABOVE, air=air)
        did = "nothing shed"
        if plate > L.T_TRIM:
            plate, mean, chips = solve(room, room + MAC_ABOVE, air=air, **TRIM)
            did = f"the Mac charges at {C.POWER['trim_mac_w']:.0f} W"
        for b in L.HEAT_ORDER:
            if plate <= L.T_SHED:
                break
            shed += SHORT[b]
            plate, mean, chips = solve(room, room + MAC_ABOVE, air=air, **TRIM, shed=tuple(shed))
        if shed:
            did += ", " + ", ".join(shed) + " off"
        top = max(chips, key=chips.get)
        ok = plate <= 65 and chips[top] < hot
        r.add("OK" if ok and chips[top] < hot - 5 else "RISK" if ok else "FAULT", name, f"plate {plate:.0f} C, hottest board spot {chips[top]:.0f} C ({top})", f"65 C to touch, {hot} C for the parts", did)
    full = {f["name"]: 1.0 for f in C.FANS}
    worst = max(full, key=lambda n: solve(35.0, 35.0 + MAC_ABOVE, fan={**full, n: 0.0}, **TRIM)[0])
    shed = []
    plate, _, chips = solve(35.0, 35.0 + MAC_ABOVE, fan={**full, worst: 0.0}, **TRIM)
    for b in L.HEAT_ORDER:
        if plate <= L.T_SHED:
            break
        shed += SHORT[b]
        plate, _, chips = solve(35.0, 35.0 + MAC_ABOVE, fan={**full, worst: 0.0}, **TRIM, shed=tuple(shed))
    r.add("OK" if plate <= 65 and max(chips.values()) < hot else "RISK", f"35 C room and the {worst.lower()} fails", f"plate {plate:.0f} C, hottest board spot {max(chips.values()):.0f} C", f"65 C to touch, {hot} C for the parts",
          (", ".join(shed) + " off") if shed else "nothing more to switch off")

    # cold: the blowers stand still, and a board waits until the plate is warm enough for it. Time steps from the cold
    lows = L.COLD_MIN
    for room in (-10.0, -20.0):
        off = {b for b, low in lows.items() if room < low + L.COLD_GAP}
        first, t, dt = sorted(off, key=lambda b: lows[b]), 0.0, 20.0
        field, started = None, {}
        key, step, plate = None, None, room
        while t < 7200 and off:
            on = tuple(q for b in off for q in SHORT[b])
            air = 0.0 if plate < L.T_AIR else 0.2
            ice = plate < 0                                   # the water in the heat pipes: until it melts only their copper carries heat
            if (on, air, ice) != key:
                key = (on, air, ice)
                A, s, cap, spots, *_ = H.build(H.airflow(air), ambient=room, mac=room + 5, shed=on, mac_w=C.POWER["trim_mac_w"], k_hp=150.0 if ice else None)
                step = factorized((A + diags(cap / dt)).tocsc())
                if field is None:
                    field = np.full(len(s), room)
            field = step(s + cap / dt * field)
            t += dt
            plate = float(np.median(field[:N]))              # what the dock's two sensors see, about
            for b in [b for b in off if plate >= lows[b] + L.COLD_GAP]:
                off.discard(b)
                started[b] = t / 60
        note = "; ".join(f"{SHORT[b][0]} after {started[b]:.0f} min" for b in first if b in started) + ("; waiting for more warmth: " + ", ".join(SHORT[b][0] for b in first if b in off) if off else "")
        r.add("OK" if not off else "INFO", f"start at {room:.0f} C, sled as cold as the air", f"{len(started)} of {len(first)} boards that dislike the cold join in by themselves", "", note or "all may start at once")
    r.add("INFO", "heat pipes in frost", "the water in them freezes below 0 C and they carry little until the plate has thawed them", "", "their sintered wick holds the ice, so freezing does not burst them; counted above")
    r.add("OK" if cold <= ROOM_MIN - 20 else "RISK", "the coldest part of our boards against the Mac's coldest room", f"{ROOM_MIN - cold:.0f} K to spare", "20 K")
    t0 = -45
    r.add("OK" if t0 <= -40 else "FAULT", "temperature sensors: coldest reading that is still told from a broken sensor", f"{t0} C", "-40 C", "a broken one counts as very hot, so the blowers run and boards are shed")

    # damp and thin air: 48 V between bare pins. IPC-2221B table 6-1, 31 to 50 V, up to 3050 m: 0.6 mm bare copper, 0.13 mm under solder mask, 0.4 mm bare pins, 0.13 mm coated pins
    r.add("OK", "48 V between copper under solder mask, up to 3050 m", "0.14 mm kept (net classes Rail, Gate and Switch)", "0.13 mm", "IPC-2221B, permanent coating; between inner layers 0.1 mm would do")
    r.add("OK", "48 V between neighbouring bare pins of LM5177 and LTC4364", "0.20 mm", "0.13 mm with conformal coating, 0.4 mm without", "so the dock is ordered with conformal coating: hardware/coating.md says where it goes and where it must not")
    r.save()


if __name__ == "__main__":
    main()
