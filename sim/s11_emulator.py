"""The complete virtual sled (emulator/) for five minutes of real time: a charger comes and goes, the radio silence switch, a covered
heading antenna, firmware that hangs. The timeline's log is then compared with what was really sent and what the hardware did.

    python sim/s11_emulator.py            the run and the comparison, 6 minutes; needs what emulator/README.md lists
    python sim/s11_emulator.py --again    the comparison only, on the last run"""
import os
import pickle
import sqlite3
import sys
import time

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")            # before numpy: idle threads of its sums would take the cores from the radios
import numpy as np

from common import RES, Report, plt
from params import ROOT

sys.path.insert(0, str(ROOT))
from emulator.world import World, globe  # noqa: E402
from timeline.store import metres  # noqa: E402

KEPT = ROOT / "emulator/run/s11.pickle"
PLAN = [(6, "charger", 240), (150, "charger", 0), (172, "charger", 65), (190, "silence", True), (205, "silence", False), (225, "heading", False), (250, "heading", True), (268, "hang", None)]
END = 310
AT = {(w, v): t for t, w, v in PLAN}
KINDS = dict(aircraft="aircraft", sensor="433 MHz sensors", aprs="APRS stations", bearing="walkie-talkie's direction", cell="LTE cell", mesh="LoRa mesh nodes", wifi="Wi-Fi networks", ble="Bluetooth", remote="remote controls", tag="tag")


def record():
    from emulator.sled import MAIN, Sled
    s = Sled()
    s.start()
    seen, air, todo = [], [], list(PLAN)
    try:
        while (t := time.time() - s.world.start) < END:
            if todo and t >= todo[0][0]:
                _, what, v = todo.pop(0)
                s.do(what, v)
            q = s.status()
            seen.append({k: q[k] for k in ("t", "draw", "limit", "plate", "amplifier", "charger", "silent", "linux", "mac_w", "modem_transmits", "slow", "path", "volts", "fans")} | {"on": [b["name"] for b in q["boards"] if b["on"]]})
            time.sleep(.2)
    finally:
        s.close()
    b = s.board
    air = s.modem.on_air
    db = sqlite3.connect(s.run / "timeline.db")
    db.row_factory = sqlite3.Row
    rows = [dict(r) for r in db.execute("select o.*, e.kind, e.key, e.name from obs o join entity e on e.id=o.entity order by o.t0")]
    fixes = [tuple(r) for r in db.execute("select t, lat, lon from fix order by t")]
    usb = {d: (s.run / f"usb_{d}.log").read_text() for d in ("hackrf", "airspy", "kraken")}
    KEPT.write_bytes(pickle.dumps(dict(start=s.world.start, seed=s.world.seed, rows=rows, fixes=fixes, seen=seen, notes=s.notes, air=air, peak=b.peak, events=b.events, resets=list(b.mcu.resets), used=b.mcu.used,
                                       power=[(t, MAIN.get(n, n), o) for t, n, o, _ in s.power_log], cut=[(at - next(a for on, a in s.thrown if on), MAIN.get(n, n)) for _, n, o, at in s.power_log if not o and any(on and 0 <= at - a < 1 for on, a in s.thrown)], mesh=s.mods[[n for n in s.mods if n.startswith("LoRa")][0]].said, remotes=s.mods[[n for n in s.mods if n.startswith("Flip")][0]].said,
                                       wifi=s.air.said, usb=usb)))


def compare(d, w):
    """Every logged thing against the world w. Returns what does not exist there, and errors in time, place and direction."""
    rel = lambda t: t - d["start"]
    ghosts, dt, near, turn, place = [], {}, [], [], []
    times = {}
    for b in w.bursts:
        times.setdefault((b.kind, b.key), []).append(b.t)
    times = {k: np.array(v) for k, v in times.items()}
    names = dict(mesh=set(w.nodes), wifi=set(w.networks), ble=set(w.tags), cell=set(w.cells), bearing={"446.006 MHz"}, remote={"Princeton 24 bit"}, tag={"04A1B2C3D4E5F6"})
    for r in d["rows"]:
        k, t0, t1 = r["kind"], rel(r["t0"]), rel(r["t1"])
        if k in names:
            if r["key"] not in names[k]:
                ghosts.append((k, r["key"]))
                continue
        elif (k, r["key"]) not in times:
            ghosts.append((k, r["key"]))
            continue
        else:
            q = times[k, r["key"]]
            for t in (t0, t1):
                dt.setdefault(k, []).append(float(np.min(np.abs(q - t))) if k != "aprs" else float(min(abs(t - q - .6))))
        if k == "aircraft" and r["own_lat"] is not None:
            la, lo = globe(*w.plane(int(r["key"], 16), t0)[:2])        # a row keeps the first position of its 10 s
            near.append(metres(la, lo, r["own_lat"], r["own_lon"]))
        if k == "bearing" and r["bearing"] is not None:
            turn.append((t1, (r["bearing"] - w.bearing(t1) + 180) % 360 - 180))
        if r["lat"] is not None:
            place.append(metres(*globe(*w.sled(t0)[:2]), r["lat"], r["lon"]))
    return ghosts, dt, near, turn, place


def main():
    if "--again" not in sys.argv:
        record()
    d = pickle.loads(KEPT.read_bytes())
    w = World(d["start"], d["seed"])
    r = Report("s11_emulator", "The whole sled as one virtual machine", "emulator/: the dock's firmware on an emulated microcontroller, the makers' radio programs on emulated USB radios, Ubuntu in QEMU, the real timeline")
    ok = lambda good, *a: r.add("OK" if good else "FAULT", *a)
    ghosts, dt, near, turn, place = compare(d, w)
    rows, rel = d["rows"], lambda t: t - d["start"]
    kinds = {k: len({q["key"] for q in rows if q["kind"] == k}) for k in KINDS}
    missing = [KINDS[k] for k, n in kinds.items() if not n]
    ok(not missing, "kinds of things that reached the log", f"{len(KINDS) - len(missing)} of {len(KINDS)}", "all", ", ".join(f"{n} {KINDS[k]}" for k, n in kinds.items()) + (f". Missing: {', '.join(missing)}" if missing else ""))
    ok(not ghosts, "logged things that were never sent", f"{len(ghosts)} of {len(rows)} rows", "0", "; ".join(f"{k} {q}" for k, q in ghosts[:4]))
    # the comparison itself: against another world it must complain
    other = compare(d, World(d["start"], d["seed"] + 1))
    ok(len(other[0]) > 20, "the same comparison against a different world finds strangers", f"{len(other[0])} rows", "more than 20", "a comparison that never fails proves nothing")
    r.add("OK" if len({q['key'] for q in rows if q['kind'] == 'aircraft'}) >= 6 else "FAULT", "aircraft found", f"{kinds['aircraft']} of {len(w.planes)}", "6", "dump1090 on the HackRF's samples")
    n95 = float(np.percentile(near, 95)) if near else 9e9
    ok(n95 < 1000, "aircraft plotted against where they were, 95 %", f"{n95:.0f} m", "1000 m", "at up to 250 m/s")
    ap = [b for b in w.during("aprs", 0, END) if b.t < END - 3]
    got = sum(q["n"] for q in rows if q["kind"] == "aprs")
    ok(got > .6 * len(ap), "APRS packets decoded by multimon-ng", f"{got} of {len(ap)}", "60 %", "sent on one frequency, so some collide")
    r.add("INFO", "433 MHz sensor messages decoded by rtl_433", f"{sum(q['n'] for q in rows if q['kind'] == 'sensor')} of {len([b for b in w.during('sensor', 0, END)])}", "", "the HackRF listens to them half of the time, and aircraft the other half")
    late = max(np.percentile(v, 95) for k, v in dt.items() if k == "aprs") if "aprs" in dt else 9e9
    ok(late < 2, "time of APRS packets in the log, 95 %", f"{late:.1f} s off", "2 s")
    p95 = float(np.percentile(place, 95)) if place else 9e9
    ok(p95 < 60, "the sled's own position in the log, 95 %", f"{p95:.0f} m off", "60 m", "the modem's GNSS answers, at 8 m/s")
    cover, open_ = AT["heading", False], AT["heading", True]
    e = np.array([abs(q) for _, q in turn])
    ok(len(e) > 10 and np.percentile(e, 95) < 6, "bearing to the walkie-talkie against the truth, 95 %", f"{np.percentile(e, 95) if len(e) else 0:.1f} deg off, {len(e)} rows", "6 deg", "five emulated RTL2832U on real Linux USB, real gpsd, scripts/heading_bridge.py; the direction finder is a stand-in for krakensdr_doa")
    wrong = [q for t, q in turn if cover + 5 < t < open_ and abs(q) > 6]
    blind = [q for q in rows if q["kind"] == "bearing" and q["bearing"] is None and cover < rel(q["t1"]) < open_ + 5]
    ok(not wrong and blind, "heading antenna covered: bearings are marked as unknown, never wrong", f"{len(blind)} rows without a true direction, {len(wrong)} wrong", "0 wrong")
    # the hardware
    ok(d["peak"] <= 1 and not d["events"], "most power asked of any source", f"{d['peak'] * 100:.0f} %", "100 %", "charger 240 W, 65 W and the Mac's two ports, start-up surges included")
    pull = AT["charger", 0]
    lost = sorted({n for t, n, o in d["power"] if pull - .1 < t < pull + 1 and not o})
    stay = {"Linux computer", "LoRa node", "Sub-GHz and tag board", "BLE sniffer", "Airspy HF+"}
    ok(not stay & set(lost), "charger pulled: boards that lose power", ", ".join(lost) or "none", "not the Linux computer or the small radios",
       "the heading unit is among them, and a real UM982 may need a minute to find its heading again")
    quiet, loud = AT["silence", True], AT["silence", False]
    tx = [t for t, on in d["air"] if on and quiet < t < loud]
    off = {n: at for at, n in d["cut"] if at < .2}           # on the dock's own clock: this computer may stand still for a moment
    ok(not tx and {"LoRa node", "Sub-GHz and tag board"} <= set(off), "radio silence switch", f"{len(off)} boards cut within {max(off.values(), default=0) * 1000:.0f} ms, no transmission until it was released", "all that can transmit", ", ".join(sorted(off)))
    air = d["air"]
    spans = [(t, next((u for u, on2 in air if u > t and not on2), END)) for t, on in air if on]
    amp = [q["t"] for q in d["seen"] if q["amplifier"] and any(a + .3 < q["t"] < b - .3 for a, b in spans)]
    ok(not amp, "HackRF's amplifier while the modem may transmit", f"off in all {len(spans)} windows", "off")
    amp_ever = np.mean([q["amplifier"] for q in d["seen"]])
    r.add("RISK" if amp_ever < .3 else "OK", "time the HackRF's amplifier is on", f"{amp_ever * 100:.0f} %", "30 %", "off while the modem has permission to transmit, and while the HackRF or its front end has no power")
    ways = {p: sum(q["path"] == p for q in d["seen"]) for p in ("straight", "1090", "highpass")}
    r.add("OK" if ways["1090"] > .15 * len(d["seen"]) and ways["straight"] else "FAULT", "HackRF's filters follow what it listens to", ", ".join(f"{k} {v / len(d['seen']):.0%}" for k, v in ways.items() if v), "both ways used", "the 1090 MHz filter for aircraft, the straight way for the sensors; the sharing program asks, the dock's firmware switches")
    dog = [t for t, why in d["resets"] if "watchdog" in why]
    ok(len(dog) == 1, "firmware hangs: restarts by the watchdog", f"{len(dog)}", "1", "; ".join(why for _, why in d["resets"]))
    hung = AT["hang", None]
    fell = {n for t, n, o in d["power"] if hung < t < hung + 1 and not o}
    r.add("RISK" if "Linux computer" in fell else "OK", "firmware hangs: what else goes off", f"{len(fell)} boards" + (", the Linux computer without a shutdown" if "Linux computer" in fell else ""), "",
          "a restarting microcontroller lets go of the load switches' enable lines. A capacitor holds the Linux computer's for 10 ms, and the restarted program takes it over")
    # what each fault costs
    back, stop = {}, {}
    for name, t in (("charger pulled", pull), ("firmware hung", AT["hang", None])):
        q = [rel(x["t0"]) for x in rows if x["kind"] == "bearing" and rel(x["t0"]) > t + 1] + [rel(x["t1"]) for x in rows if x["kind"] == "bearing" and rel(x["t0"]) < t + 1 < rel(x["t1"])]
        back[name] = min(q) - t if q else None
    first = min((rel(x["t0"]) for x in rows if x["kind"] == "bearing"), default=None)
    r.add("INFO", "first bearing after switching on", f"{first:.0f} s" if first else "none", "", "the emulated processor starts Linux several times slower than a real CM5")
    r.add("INFO", "next bearing after the charger is pulled", f"{back['charger pulled']:.0f} s" if back["charger pulled"] else "none before the end", "", "the KrakenSDR loses its power and is calibrated again")
    r.add("INFO" if d["seen"][-1]["slow"] < 1 else "RISK", "time by which this computer fell behind", f"{d['seen'][-1]['slow']:.1f} s", "", "samples lost by the emulated radios: " + (" ".join(" ".join(v.splitlines()[-1:]) for v in d["usb"].values()) .strip() or "none"))
    r.save()
    draw(d, rel)


def draw(d, rel):
    m = plt()
    f, (a, b) = m.subplots(2, 1, figsize=(9, 6.2), sharex=True, height_ratios=[2, 1])
    ks = list(KINDS)
    for i, k in enumerate(ks):
        for q in d["rows"]:
            if q["kind"] == k:
                a.plot([rel(q["t0"]), max(rel(q["t1"]), rel(q["t0"]) + .8)], [i, i], color="#2a78d6", lw=5, solid_capstyle="butt", alpha=.75)
    a.set_yticks(range(len(ks)), [KINDS[k] for k in ks])
    a.invert_yaxis()
    a.set_title("What reached the timeline")
    t = [q["t"] for q in d["seen"]]
    b.step(t, [q["limit"] for q in d["seen"]], label="the source can give", color="#8a8a85")
    b.step(t, [q["draw"] for q in d["seen"]], label="drawn", color="#d9622b")
    b.set_ylabel("W")
    b.set_xlabel("s")
    b.set_title("Power")
    b.legend(loc="upper right")
    for at, text in ((6, "240 W"), (150, "pulled"), (172, "65 W"), (190, "silence"), (225, "heading covered"), (268, "firmware hangs")):
        for x in (a, b):
            x.axvline(at, color="#c23b6b", lw=.8, ls=":")
        a.text(at + 1, -.62, text, fontsize=7.5, color="#c23b6b", va="bottom")
    a.set_title("What reached the timeline", pad=14)
    f.savefig(RES / "s11_emulator.png")


if __name__ == "__main__":
    main()
