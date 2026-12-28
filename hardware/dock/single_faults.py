"""What does the Mac get when one part of the dock breaks? python3 hardware/dock/single_faults.py        (needs ngspice, about a minute)

Takes the circuit from build_schematic.py and breaks one thing at a time: every resistor, capacitor, diode and MOSFET open and short in every way, and every chip
between any two of its pins, as a burnt chip or a splash of solder does. ngspice then lets the rail rise from the Mac's 5 V to the charger's 48 V
and looks at the ports when all is at rest.
Asked for each of the Mac's two ports: how high does it go with nothing but a load of 1 kohm on it, and how much current is pushed into a Mac that holds it at 5 V itself.
A healthy LTC4364 is modelled by what it does (its diode MOSFET shuts when the output is higher than the input), a broken one by the short.

Second question: a converter that has lost control. Its upper MOSFET or its feedback fails, and the 5 V rail wants to follow the charger. How high does it get?
"""
import itertools
import re
import subprocess
import sys
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_schematic as S  # noqa: E402

VOLTS = 50.4                                             # the charger's highest voltage
LIMIT, PUSH = 6.0, .010                                  # V that a port may show, A that may be pushed into a Mac holding 5 V
SHORT, OPEN = .05, 1e9
MODELS = f"""
.model n80 nmos(level=1 vto=2.6 kp=60 rd=3m lambda=0)
.model n60 nmos(level=1 vto=1.6 kp=.25 rd=1 lambda=0)
.model p80 pmos(level=1 vto=-2 kp=15 rd=12m lambda=0)
.model bc npn(is=2e-14 bf=290 vaf=60)
.model body d(is=1e-9 n=1.2 rs=5m)
.model z4v7 d(is=1e-14 bv=4.7 ibv=5m rs=10)
.model z15 d(is=1e-14 bv=15 ibv=5m rs=10)
.model tvs33 d(is=1e-14 bv=35 ibv=1m rs=.05)
.model tvs52 d(is=1e-14 bv=57 ibv=1m rs=.05)
.options gmin=1e-12 abstol=1e-9 reltol=1e-3 itl1=2000 rshunt=1e10
"""
ohm = lambda s: float(re.sub(r"[kRM]", ".", s)) * (1e3 if "k" in s else 1e6 if "M" in s else 1)
milli = lambda s: float(s.split()[0].replace("m", ".").rstrip(".")) * 1e-3


def way_back(tag, port):
    """The parts that hang on a way from VSYS to a port, up to the nets that others hold."""
    ends = None
    parts = [p for p in S.all_parts() if any(n.startswith(tag + "_") for n in p["nets"].values()) and p["kind"] != "STM32G0B1CBT"]          # its pins hang behind 270 kohm
    parts += [p for p in S.all_parts() if p["kind"].startswith("TVS") and port in p["nets"].values()]
    return parts, ends


def net(p, name):
    pins = S.SYM[p["kind"]]["left"] + S.SYM[p["kind"]]["right"]
    return next(p["nets"].get(n, f"nc_{p['ref']}_{n}") for n, label, _ in pins if label == name)


def lines(p, skip=()):
    """ngspice lines of one healthy part. skip: pins that have come off."""
    r, k = p["ref"], p["kind"]
    n = {pin: (f"off_{r}_{pin}" if pin in skip else ("0" if q == "GND" else q)) for pin, q in p["nets"].items()}
    if k in ("R", "RS"):
        return [f"R{r} {n['1']} {n['2']} {ohm(p['value']) if k == 'R' else milli(p['value'])}"]
    if k == "C":
        return []                                        # at rest
    if k in ("NMOS", "PMOS"):
        d, g, s = n["D"], n["G"], n["S"]
        return [f"M{r} {d} {g} {s} {s} {'n80' if k == 'NMOS' else 'p80'}", f"D{r} {s if k == 'NMOS' else d} {d if k == 'NMOS' else s} body", f"Rg{r} {g} {s} 1e8"]
    if k == "2N7002KDW":
        return [q for g, s, d in (("2", "1", "6"), ("5", "4", "3")) if d in n for q in (f"M{r}{g} {n[d]} {n[g]} {n[s]} {n[s]} n60", f"D{r}{g} {n[s]} {n[d]} body")]
    if k == "2N7002K":
        return [f"M{r} {n['3']} {n['1']} {n['2']} {n['2']} n60", f"D{r} {n['2']} {n['3']} body"]
    if k == "BC846B":
        return [f"Q{r} {n['3']} {n['1']} {n['2']} bc"]
    if k == "D":
        return [f"D{r} {n['2']} {n['1']} {'z15' if '15' in p['value'] else 'z4v7'}"]
    if k.startswith("TVS"):
        a = next(q for q in n.values() if q != "0")
        return [f"D{r} 0 {a} {'tvs33' if '33' in k else 'tvs52'}"]
    if k == "LTC4364IDE":
        out, sense, dg, src, hg, vcc = (n[q] for q in "123456")
        on = "1" if tag_on(p) else "0"                   # HGATE: 10 V above SOURCE when the chip has a supply and may run. DGATE: the same while the output is not higher
        return [f"Bh{r} h{r} 0 V={on}*(V({vcc})>4 ? min(V({src})+10, V({src})+2*V({vcc})) : V({src}))", f"Rh{r} h{r} {hg} 10k",
                f"Bd{r} d{r} 0 V=V({src})+{on}*(V({vcc})>4 ? 5 : 0)*(1+tanh(200*(V({src})-V({out})-.02)))", f"Rd{r} d{r} {dg} 10k",
                f"Rs{r} {sense} 0 1e6", f"Ro{r} {out} 0 500k", f"Ri{r} {vcc} 0 20k", f"Rq{r} {src} 0 200k"]
    raise ValueError(k)


_on = {}
def tag_on(p):
    return _on.get(p["ref"], True)


def faults(parts):
    """(text, parts to leave out, pins that come off, extra lines)."""
    yield "nothing broken", None, (), []
    for p in parts:
        r, k = p["ref"], p["kind"]
        pins = {}
        for pin, q in p["nets"].items():
            pins.setdefault(q, pin)                      # one pin for each net
        name = lambda q: f"{r} {k if k not in ('R', 'C') else p['value']}"
        for a, b in itertools.combinations(sorted(pins), 2):
            yield f"{name(r)}: {a} shorted to {b}", p, (), [f"Rx {a if a != 'GND' else 0} {b if b != 'GND' else 0} {SHORT}"]
        for q, pin in pins.items():
            if k != "C":
                yield f"{name(r)}: {q} came off", p, tuple(x for x, y in p["nets"].items() if y == q), []
        if len(pins) > 2:                                # burnt through: every pin of a chip on every other
            first, *rest = sorted(pins)
            yield f"{name(r)}: all pins shorted", p, (), [f"Rx{i} {first if first != 'GND' else 0} {q if q != 'GND' else 0} {SHORT}" for i, q in enumerate(rest)]


def solve(deck):
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "a.cir"
        f.write_text(deck)
        out = subprocess.run(["ngspice", "-b", str(f)], capture_output=True, text=True).stdout
    got = dict(re.findall(r"^(\w+)\s*=\s*(\S+)", out, re.M))
    return got


def rest(job):
    parts, port, (what, broken, off, extra), mac, volts = job
    deck = ["one part broken"]
    for p in parts:
        deck += lines(p, off if p is broken else ())
    deck += extra
    nets = sorted({q for p in parts for q in p["nets"].values()} - {"GND", "VSYS"})
    deck += [f"Cn{i} {q} 0 {'10u' if q == port else '100p'}" for i, q in enumerate(nets)]
    deck += [f"Vsys src 0 PWL(0 0 1m 5 5m 5 15m {volts})", "Rsys src VSYS 20m", "V3 r3 0 3.3", "Rf r3 GATE_FLT_N 10k", f"Rp {port} 0 {1e3 if not mac else 1e6}"]
    if mac:
        deck += ["Vmac m 0 PWL(0 0 1m 5)", f"Rmac m {port} .1"]
    deck += [MODELS, ".control", "tran 20u 60m 40m 100u uic", f"meas tran up max v({port}) from=50m to=60m"] + (["let push = i(vmac)", "meas tran pushed avg push from=50m to=60m"] if mac else [])
    deck += ["meas tran flt min v(gate_flt_n) from=50m to=60m", ".endc", ".end"]
    got = solve("\n".join(deck))
    if "up" not in got:
        return what, None, None, None
    return what, float(got["up"]), float(got.get("pushed", 0)), float(got["flt"])


def ways_back():
    bad, count = [], Counter()
    for tag, port in (("GB", "VMACC"), ("GD", "VMACD")):
        parts, _ = way_back(tag, port)
        jobs = [(parts, port, f, mac, VOLTS) for f in faults(parts) for mac in (False, True)]
        with ThreadPoolExecutor(4) as pool:
            for (what, up, push, flt), job in zip(pool.map(rest, jobs), jobs):
                count[tag] += 1
                if up is None:
                    bad.append(f"{tag}: {what}: no answer from ngspice")
                elif up > LIMIT or push > PUSH:
                    bad.append(f"{tag}: {what}: {port} at {up:.1f} V" + (f", {push * 1e3:.0f} mA into the Mac" if job[3] else " with 1 kohm on it"))
    return bad, count


def runaway():
    """The 5 V converter's upper MOSFET shorted, or its feedback torn off. What holds the rail: the surge diode, until TL431, PNP and MOSFETs have taken off the
    charger and the converter. Worst values throughout: 1 % and the highest threshold in the chain, a coil at half its inductance, no load on the rail."""
    by = {p["ref"]: p for p in S.all_parts()}
    find = lambda kind, *nets: next(p for p in by.values() if p["kind"] == kind and set(nets) <= set(p["nets"].values()))
    top, low = (ohm(find("R", "OV5_REF", q)["value"]) for q in ("+5V2", "GND"))
    trip = [f"R1 v5 ref {top * 1.01}", f"R2 ref 0 {low * .99}", "C1 ref 0 1n", "Bk k 0 I=.05*(1+tanh(500*(V(ref)-2.52)))/2*(1+tanh(5*(V(k)-2.2)))/2",
            f"Rbe v5 b {ohm(find('R', 'OV5_B', '+5V2')['value'])}", f"Rb b k {ohm(find('R', 'OV5_B', 'OV5_K')['value'])}", "Qp ov b v5 pnp", f"Rh ov h {ohm(find('R', 'OV5', 'OV5_HOLD')['value'])}", "Ch h 0 1u", "Rl h 0 1e6", "Cg ov 0 100p"]
    rail = ["Cm v5 m 240u ic=5.12", "Rm m 0 1m", "Cp v5 p 660u ic=5.12", "Rp p 0 7m", "Dt 0 v5 smbj", "Bon on 0 V=(1-tanh(20*(V(slow)-2.5)))/2", "Rsl ov slow 1k", "Csl slow 0 {lag}"]
    model = [".model pnp pnp(is=2e-14 bf=200 vaf=60 rc=2)", ".model smbj d(is=1e-14 bv=7.0 ibv=10m rs=.025)", ".model body d(is=1e-9 n=1.1 rs=3m)"]
    short = ["Cs sys a 128u ic=50.4", "Ra a 0 8m", "Bc 0 sys I=6.2*V(on)*(1+tanh(20*(50.3-V(sys))))/2", "Rf sys sw1 9m", "L1 sw1 sw2 1.1u ic=0", "D3 sw2 v5 body"]
    torn = ["Bc 0 v5 I=24.6*V(on)"]
    out = []
    for what, src, lag in (("upper MOSFET shorted, 48 V on the rail", short, "100n"), ("feedback torn off", torn, "5n")):
        deck = ["the 5 V converter has lost control", *trip, *(q.format(lag=lag) for q in rail), *src, *model, ".options reltol=1e-3 method=gear", ".control", "tran .2u 20m 0 1u uic",
                "meas tran top max v(v5) from=1u to=20m", "meas tran at when v(on)=.5 fall=1", "meas tran rest max v(v5) from=10m to=20m", "let w=v(v5)*i(vd)", ".endc", ".end"]
        deck = [q.replace("Dt 0 v5", "Vd dx 0 0\nDt dx v5") for q in deck]
        deck.insert(-2, "meas tran joule integ w from=0 to=20m")
        got = solve("\n".join(deck))
        out.append((what, float(got["top"]), float(got["at"]) * 1e6, abs(float(got["joule"])) * 1e3, float(got["rest"])))
    return out


if __name__ == "__main__":
    bad, count = ways_back()
    print(f"{sum(count.values())} cases of one broken part between VSYS and a port of the Mac, {VOLTS} V on the rail")
    print("\n".join(bad) or f"none of them puts more than {LIMIT:.0f} V on a port, or pushes more than {PUSH * 1e3:.0f} mA into the Mac")
    for what, top, at, mj, end in runaway():
        print(f"5 V converter, {what}: the rail reaches {top:.1f} V, charger and converter are off after {at:.0f} us, the surge diode takes {mj:.0f} mJ; {end:.1f} V afterwards")
        if top > 12 or mj > 300:
            bad.append(what)
    sys.exit(bool(bad))
