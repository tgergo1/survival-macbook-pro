"""The checks for the first boards (hardware/review_pack, 20 of them), done on the virtual boards before anybody does them on real ones.

    python sim/s14_first_power.py        about 1.5 minutes, needs ngspice and what emulator/README.md lists

Every check of points.py is here, measured the way the bench check says: the same places, the same source, the same limit. What the virtual boards
cannot know (a real socket's shape, a real pad's resistance, noise that comes through the air) is marked as such and stays for the bench.
A check that passes here shows that the design as drawn does what it should. It does not show that a soldered board does."""
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "hardware/dock"), str(ROOT / "hardware/review_pack"), str(ROOT / "sim")]
from common import RES, Report  # noqa: E402
import json  # noqa: E402

BENCH = "only the bench can tell"


def tool(path):
    """Output of one of the hardware folder's own calculations."""
    return subprocess.run([sys.executable, str(ROOT / path)], capture_output=True, text=True, cwd=ROOT).stdout


def barriers():
    """1 kohm on each port, 48 V on the rail, first whole, then with one MOSFET bridged from drain to source."""
    import single_faults as F
    jobs = []
    for tag, port in (("GB", "VMACC"), ("GD", "VMACD")):
        ps, _ = F.way_back(tag, port)
        jobs.append((ps, port, ("whole", None, (), []), False, 48))
        for p in ps:
            if p["kind"] in ("NMOS", "PMOS"):
                jobs.append((ps, port, (p["ref"], p, (), [f"Rx {p['nets']['D']} {p['nets']['S']} {F.SHORT}"]), False, 48))
    with ThreadPoolExecutor(4) as ex:
        return [(j[1], what, up) for j, (what, up, _, _) in zip(jobs, ex.map(F.rest, jobs))]


def latch():
    """The 5 V rail raised slowly from 5.2 V: at how many volts is the charger let go, and for how long after the rail is back."""
    import single_faults as F
    import build_schematic as S
    ps = S.all_parts()
    find = lambda kind, *nets: next(p for p in ps if p["kind"] == kind and set(nets) <= set(p["nets"].values()))
    val = lambda *nets: F.ohm(find("R", *nets)["value"])
    out = []
    for name, up, down, ref, vth in (("usual", 1, 1, 2.495, 1.8), ("earliest", .99, 1.01, 2.47, 1.2), ("latest", 1.01, .99, 2.52, 2.5)):
        deck = ["5 V latch", "Vv v5 0 PWL(0 5.2 .5 7.5 .5001 5.12 9 5.12)", f"R1 v5 ref {val('OV5_REF', '+5V2') * up}", f"R2 ref 0 {val('OV5_REF', 'GND') * down}", "C1 ref 0 1n",
                f"Bk k 0 I=.05*(1+tanh(500*(V(ref)-{ref})))/2*(1+tanh(5*(V(k)-2.2)))/2", f"Rbe v5 b {val('OV5_B', '+5V2')}", f"Rb b k {val('OV5_B', 'OV5_K')}", "Qp ov b v5 pnp",
                f"Rh ov h {val('OV5', 'OV5_HOLD')}", "Ch h 0 1u", f"Rl h 0 {val('OV5_HOLD', 'GND')}", "Cg ov 0 100p", ".model pnp pnp(is=2e-14 bf=200 vaf=60 rc=2)", ".options reltol=1e-3 method=gear",
                ".control", "tran 1m 9 0 1m uic", f"meas tran trip find v(v5) when v(ov)={vth} rise=1", f"meas tran back when v(ov)={vth} fall=last", ".endc", ".end"]
        got = F.solve("\n".join(deck))
        out.append((name, float(got["trip"]), float(got["back"]) - .5))
    return out


def steps():
    """The port's highest voltage at each contract: spread over 4000 sets of parts, 1 % resistors and the LTC4364's 1.25 V within 2.4 %."""
    import build_schematic as S
    by = S.defaultdict(list)
    for p in S.all_parts():
        by[p["kind"]].append(p)
    rng = np.random.default_rng(14)
    out = []
    for volts, high in ((5, ()), (9, ("MCC_9V",)), (15, ("MCC_15V",)), (20, ("MCC_20V",)), (28, ("MCC_EPR_EN",))):
        v = S.clamp_volts(by, high)
        n = 4000                                    # v = ref (1 + top x low): the two resistors err on their own
        ref, top, low = 1 + .024 * rng.uniform(-1, 1, n), 1 + .01 * rng.uniform(-1, 1, n), 1 + .01 * rng.uniform(-1, 1, n)
        spread = 1.25 * ref * (1 + (v / 1.25 - 1) * top / low)
        out.append((volts, v, float(np.quantile(spread, .001)), float(np.quantile(spread, .999))))
    return out


def running():
    """The dock with its firmware: a 20 V charger pulled at full load, the HackRF asked for while charging, two minutes of ordinary use with every charger."""
    from emulator.circuit import HACKRF, Board
    from emulator.test_firmware import Wire
    from radios.dock import Keeper
    subprocess.run(["make", "-s", "-C", str(ROOT / "firmware/dock")], check=True)            # never an old or a missing program
    b = Board(seed=14)
    k = Keeper(Wire(b))
    said = -1.0

    def go(seconds, until=lambda: False):
        nonlocal said
        t0 = b.t
        while b.t - t0 < seconds and not until():
            b.step()
            if b.t - said >= .1:
                said = b.t
                k.step(b.t)
        return b.t - t0
    r = {}
    b.refusals = 2
    b.plug(240)
    r["host_s"] = go(12, lambda: b.usb_side(HACKRF) == "mac" and b.v["VMACC"] > 9)
    go(3)
    r["boards"] = len(b.powered)
    r["host"] = b.usb_side(HACKRF)
    r["host_line"] = k.state.get("hackrf_usb") if isinstance(getattr(k, "state", None), dict) else None
    offers, faults = [], set()
    for watts in (240, 140, 100, 65):
        b.plug(0)
        go(3)
        b.plug(watts)
        go(10)
        for _ in range(20):
            go(1)
            s = getattr(k, "state", {}) or {}
            faults.add(str(s.get("gate_fault", "")))
        mcc = b.pd["MCC"]
        offers.append((watts, mcc.pdo[0] if mcc.pdo else 0, b.v["VMACC"]))
    r["offers"], r["gate_faults"] = offers, faults
    pulls = []
    for watts in (100, 65):
        b.plug(0)
        go(3)
        b.plug(watts)
        go(12)
        b.plug(0)
        pulls.append((watts, b.shed_us, b.min_vsys))
        five = 9.0
        for _ in range(400):
            b.step()
            five = min(five, b.v["+5V2"])
        pulls[-1] += (five,)
    r["pulls"], r["events"], r["mac_max"] = pulls, list(b.events), dict(b.mac_max)
    return r


def hub_shorts():
    """Every output of the USB hub shorted in turn: its switch limits, and the dock's fuse for the hub still carries that and everything else."""
    from emulator.whole import Whole, value
    w = Whole()
    import build_schematic as S
    fuse = next(p for p in S.all_parts() if p["kind"] == "TPS25947" and "5V_HUB" in p["nets"].values())
    ilm = next(p for p in S.all_parts() if p["kind"] == "R" and fuse["nets"]["9"] in p["nets"].values())
    feed = 3334 / value(ilm["value"]) * .912                                       # A the fuse carries at least: TPS25947 data sheet, 8.8 % low
    out = []
    sw = [p for p in w.parts if p["board"] == "usb_hub" and p["kind"] in ("TPS2553", "TPS25221")]
    usual = dict(LTE=.6, WIFI=.4, PM3=.16, AIRSPY=.2, FRONT=.2, FLIPPER=.2, LORA=.1, BLE=.02, HDG=.1)
    for p in sw:
        k = value(next(q for q in w.parts if q["board"] == "usb_hub" and q["kind"] == "R" and p["nets"]["5"] in q["nets"].values())["value"]) / 1e3
        most = 23.2 / k ** .94 if p["kind"] == "TPS2553" else 58.0 / k                    # curves through the data sheets' tables (build_boards.py)
        name = p["nets"]["5"].removesuffix("_ILIM")
        others = sum(v for n, v in usual.items() if n != name) + .5                       # .5 A: the hub board itself and the blowers
        out.append((name, most, others, most + others < feed))
    return feed, out


def main():
    from points import CHECKS
    title = {key: name for _, _, rows in CHECKS for key, name, *_ in rows}
    want = {key: text[2] for _, _, rows in CHECKS for key, *text in rows}
    r = Report("s14_first_power", "First power-up of the boards, on the virtual ones", "ngspice, the converters' own simulations and the dock with its real firmware, bench check by bench check")
    done = []

    def add(key, verdict, result, note=""):
        done.append(key)
        r.add(verdict, title[key], result, want[key], note)
    with ThreadPoolExecutor(4) as ex:
        jobs = {n: ex.submit(tool, p) for n, p in (("conv", "hardware/dock/converters.py"), ("ring", "hardware/dock/ringing.py"), ("limit", "hardware/boards/limiter.py"))}
        got = barriers()
        lat, st, run, (feed, shorts) = latch(), steps(), running(), hub_shorts()
        text = {n: j.result() for n, j in jobs.items()}
    add("socket", "INFO", BENCH, "footprint and drawing agree (hardware/compare_library.py); the socket itself has to be laid on")
    add("events", "INFO", BENCH, "the firmware and the clamp were run with these events; the controller's own firmware is TI's")
    add("pads", "INFO", BENCH)
    worst = max(got, key=lambda q: q[2])
    add("barriers", "OK" if worst[2] < 6 else "FAULT", f"{len(got)} cases, highest {worst[2]:.1f} V ({worst[0]}, {worst[1]})", "single_faults.py breaks the other parts too")
    lo, hi, hold = min(q[1] for q in lat), max(q[1] for q in lat), min(q[2] for q in lat)
    add("latch", "OK" if lo >= 6.2 and hi <= 6.8 and hold > .5 else "FAULT", f"off at {lat[0][1]:.2f} V ({lo:.2f} to {hi:.2f} V over the parts' spread), stays off {lat[0][2]:.1f} s ({hold:.1f} s at least)")
    add("steps", "OK" if all(abs(b / v - 1) < .04 and abs(a / v - 1) < .04 for _, v, a, b in st) else "RISK", ", ".join(f"{v:.1f} V" for _, v, _, _ in st), "999 of 1000 boards within " + f"{max(max(b / v - 1, 1 - a / v) for _, v, a, b in st):.1%}")
    add("weak", "RISK", "0.23 V at 3 A by calculation", "the gate chip's drive at 5 V is a typical curve, not a guaranteed one, so this one has to be measured")
    rows = [q.split() for q in text["conv"].splitlines() if re.match(r"\s+[\d.]+V\s", q)]
    pm = min(float(q[q.index("deg") - 1]) for q in rows)
    five = [q for q in rows if q[1] == "5.12V" and float(q[2][:-1]) >= 5]
    mac = [q for q in rows if q[1] in ("20.00V", "28.00V")]
    move = lambda q: max(abs(float(x.strip("+%"))) for x in q if x.endswith("%"))
    m5, mm = max(map(move, five)), max(map(move, mac))
    add("loop", "OK" if pm >= 40 and m5 < 5 and mm < 6 else "FAULT", f"5 V move by {m5:.1f} %, the Mac's by {mm:.1f} %, phase margin {pm:.0f} degrees or more", f"{len(rows)} supplies and loads")
    peaks = [float(x[:-1]) for q in text["ring"].splitlines() if re.match(r"C[5M]_SW", q) for x in q.split()[4:6]]
    add("ringing", "OK" if peaks and max(peaks) < 64 else "FAULT", f"{max(peaks):.0f} V at the highest", "with twice the copper that hot_loops.py measures on the layout")
    ok = all(us is not None and us < 250 and five_ > 4.75 for _, us, _, five_ in run["pulls"])
    add("pull", "OK" if ok else "FAULT", "; ".join(f"{w_} W: big loads off after {us:.0f} us, 5 V never below {five_:.2f} V" for w_, us, _, five_ in run["pulls"]))
    chips = json.loads((RES / "s07_thermal.json").read_text())["values"]["chips"]
    dock = {k: v for k, v in chips.items() if "ock" in k}
    add("heat", "OK" if max(dock.values()) < 75 else "FAULT", f"{max(dock.values()) - 25:.0f} °C above the room under the hottest of {len(dock)} places on the dock", "s07, room at 25 °C, everything on, the Mac at 140 W; the parts themselves are some degrees hotter than the board under them")
    add("host", "OK" if run["host"] == "mac" and run["host_s"] < 10 else "FAULT", f"the Mac is charging and sees the HackRF {run['host_s']:.1f} s after the charger went in", "a Mac that says no twice before it becomes the host")
    eye = json.loads((RES / "s02_usb.json").read_text())["values"]["eyes_v"]["Dock -> USB hub"][1]
    add("usb", "RISK", f"the eye after the longest way to the hub is open by {eye * 1000:.0f} mV of the 150 mV needed", "the protection chip's switches are in the wiring that was traced; ten minutes without an error need a real Mac")
    follow = all(abs(vb - (v or 0)) < 1.0 for _, v, vb in run["offers"])
    clean = not run["events"] and run["gate_faults"] <= {"0", ""}
    add("hour", "OK" if follow and clean else "FAULT", "contracts " + ", ".join(f"{w_} W: {v:.0f} V" for w_, v, _ in run["offers"]) + ("; no gate fault, no restart" if clean else f"; {run['events']} {run['gate_faults']}"), "two minutes with four chargers instead of an hour; the full run is s11")
    quiet = [float(x[:-1]) for q in text["ring"].splitlines() if re.match(r"C[5M]_SW", q) for x in q.split()[6:7]]
    add("noise", "INFO", BENCH, f"the ringing that feeds it is down to {max(quiet):.1f} A after 40 ns" if quiet else "")
    tight = max(shorts, key=lambda q: q[1] + q[2])
    add("hub", "OK" if all(q[3] for q in shorts) else "RISK", f"{len(shorts)} outputs: with {tight[0]} shorted the hub draws {tight[1] + tight[2]:.1f} A, its fuse carries {feed:.1f} A", "each switch at the top of its range, the others at their usual load")
    add("contact", "INFO", BENCH)
    from s04_interference import front_end
    gain = [front_end(m, True)[0] - front_end(m, False)[0] for m in (500, 1000, 1500)]
    add("stable", "INFO", f"{min(gain):.0f} to {max(gain):.0f} dB from the data sheets; whether it makes a tone of its own, {BENCH}")
    lim = [float(m[1]) for m in re.finditer(r"\+6 dBm\s+\d+ MHz\s+(-[\d.]+) dBm", text["limit"])]
    add("guard", "OK" if lim and max(lim) <= -5 else "RISK", f"{max(lim):.1f} dBm at the HackRF until the switch opens, less than -5 dBm after it" if lim else "no answer", "0.16 us; with every part at its worst 1.4 dB over the limit for that time")
    add("coils", "INFO", BENCH, "coil_tuning.py: the bridges reach 12 % below and 19 % above the calculated coil")
    assert set(done) == set(title), f"checks without an answer: {set(title) - set(done)}"
    r.value("order", done)
    r.save()


if __name__ == "__main__":
    main()
