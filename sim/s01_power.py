"""Power: switching converters, voltage at every board, GSM bursts, charger unplugged,
smaller chargers. Circuits are solved by ngspice; the network comes from FFC_ROUTES."""
import math
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from common import RES, Report, plt
from params import C, P

F = C.FFC
RHO = 1.72e-8 / (F["power_w"] * F["copper"] * 1e-6)
LTE = "LTE + GNSS modem (est., LTE active)"
AIRSPY = "Airspy HF+ Discovery"
KRAKEN = "KrakenSDR (5 tuners, onboard hub)"


def spice(netlist, vectors, tran):
    """Run one transient, return {name: array} on ngspice's own time points."""
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "o.txt"
        text = (f"* sled\n{netlist}\n.options method=gear reltol=1e-3 abstol=1e-7 vntol=1e-5\n.control\nset wr_singlescale\nset wr_vecnames\n"
                f"tran {tran}\nwrdata {out} {' '.join(vectors)}\nquit\n.endc\n.end\n")
        (Path(d) / "n.cir").write_text(text)
        r = subprocess.run(["ngspice", "-b", f"{d}/n.cir"], capture_output=True, text=True, timeout=300)
        if not out.exists():
            raise RuntimeError(r.stdout[-1500:] + r.stderr[-1500:])
        a = np.loadtxt(out, skiprows=1)
    return {"t": a[:, 0], **{v: a[:, i + 1] for i, v in enumerate(vectors)}}


DMAX = 0.92                                    # the input half-bridge's top duty; above it the output half-bridge starts to boost


def buckboost(name, vin, vout, nin, nout, L, dcr, cout, rds, f, switching, fci=30e3, fcv=5e3, imax=14.0):
    """Four-switch buck-boost: the coil sits between an input and an output half-bridge. Current loop inside a
    voltage loop. Switching or averaged. {name}d: share of the period the coil is on the input; {name}x: share it is off the output."""
    wi, wv = 2 * math.pi * fci, 2 * math.pi * fcv
    s = f"""
B{name}err {name}e 0 V={vout}-V({nout})
G{name}int 0 {name}i {name}e 0 {cout * wv * wv / 5:.6g}
C{name}int {name}i 0 1 IC=0
R{name}int {name}i 0 1e9
B{name}iref {name}r 0 V=min(max(({cout * wv:.6g}*V({name}e)+V({name}i))/(1-V({name}xf)),-5),{imax})
B{name}w {name}w 0 V=V({nout})+{L * wi:.6g}*(V({name}r)-I(V{name}l))
B{name}d {name}d 0 V=min(max(V({name}w)/max(V({nin}),1),0),{DMAX})
B{name}x {name}x 0 V=min(max((V({name}w)-{DMAX}*V({nin}))/max(V({nout}),1),0),0.75)
R{name}xf {name}x {name}xf 1k
C{name}xf {name}xf 0 20n IC=0
L{name} {name}sw {name}a {L} IC=0
V{name}l {name}a {name}b 0
R{name}l {name}b {name}out {dcr + 2 * rds}
C{name}o {nout} {name}oc {cout} IC={vout}
R{name}o {name}oc {name}od 0.003
L{name}o {name}od 0 {P['cout_esl']} IC=0
R{name}od {name}od 0 0.5
"""
    if switching:                               # both half-bridges run from one triangle: the boost pulse sits at its foot (its offset keeps it off while x is 0)
        on, off = (f"(0.5+0.5*tanh((V({name}{q})-V({name}{t}))*400))" for q, t in (("d", "t"), ("x", "u")))
        s += (f"V{name}t {name}t 0 PULSE(0 1 0 {0.499 / f:.6g} {0.499 / f:.6g} {0.002 / f:.6g} {1 / f:.6g})\n"
              f"B{name}u {name}u 0 V=V({name}t)+0.015\n")
    else:
        on, off = f"V({name}d)", f"V({name}x)"
    return s + (f"B{name}sw {name}sw 0 V=V({nin})*{on}\nB{name}in {nin} 0 I=I(V{name}l)*{on}\n"
                f"B{name}vo {name}out 0 V=V({nout})*(1-{off})\nB{name}io 0 {nout} I=I(V{name}l)*(1-{off})\n")


CONV5 = dict(L=P["conv5_l"], dcr=P["conv5_dcr"], cout=P["conv5_cout"], rds=P["conv5_rds"], f=P["conv5_f"], fci=50e3, fcv=10e3)
CONVM = dict(L=P["convm_l"], dcr=P["convm_dcr"], cout=P["convm_cout"], rds=P["convm_rds"], f=P["convm_f"])


def node(route):
    return "n" + "".join(ch for ch in route if ch.isalnum()).lower()


def network(src, off=(), lte_burst=False, t_off=None, fan=1.0):
    """5 V flex network with constant-power boards. off: loads shed; t_off: moment they are shed."""
    s = ""
    for name, pts, n5, loads, parent in C.FFC_ROUTES:
        length = sum(math.dist(a, b) for a, b in zip(pts, pts[1:])) / 1000
        r = 2 * (RHO * length + 2 * F["contact_ohm"]) / n5
        n = node(name)
        s += f"R{n} {node(parent) if parent else src} {n + 'p' if loads == [AIRSPY] else n} {r:.6g}\n"
        if loads == [AIRSPY]:            # the filter coil on the hub, with the board's own capacitors behind it
            s += f"L{n}f {n}p {n}q {P['airspy_filter_l']} IC=0.2\nR{n}f {n}q {n} {P['airspy_filter_r']}\nC{n}f {n} 0 {P['airspy_filter_c']} IC=5.1\n"
        if parent is None and len(loads) > 1:
            continue
        k = loads[0]
        w = C.POWER_W[k]
        gate = "1"
        if k in off:
            gate = "0" if t_off is None else f"(time<{t_off}?1:0)"
        s += f"C{n} {n} {n}c {P['board_cin']} IC=5\nR{n}c {n}c {n}d {P['board_esr']}\nL{n}c {n}d 0 {P['board_esl']} IC=0\nR{n}d {n}d 0 1\n"
        if k == LTE and lte_burst:      # GSM: 577 us bursts every 4.615 ms on top of about 1 W
            pk = P["lte_burst_a"] * 3.8 / P["lte_conv_eff"]
            s += f"C{n}x {n} 0 {P['lte_conv_c']} IC=5\nVburst burst 0 PULSE(1 {pk:.4g} 1.5m 10u 10u 577u 4.615m)\n"
            s += f"B{n} {n} 0 I={gate}*V(burst)*min(1,V({n})/3)/max(V({n}),3)\n"
        else:
            s += f"B{n} {n} 0 I={gate}*{w}*min(1,V({n})/3)/max(V({n}),3)\n"
    w = C.POWER_W["Dock board (TB controller, 2x xHCI)"] + C.POWER_W["Fans (PWM)"] * fan
    s += f"Bdock {src} 0 I={w}*min(1,V({src})/3)/max(V({src}),3)\n"
    return s


V5 = F["supply_v"]
ENDS = [node(r[0]) for r in C.FFC_ROUTES if not (r[4] is None and len(r[3]) > 1)]
NAMES = [r[3][0].split(" (")[0] for r in C.FFC_ROUTES if not (r[4] is None and len(r[3]) > 1)]


FAN_BAT = C.POWER["fan_battery"] ** 3


def sw_run(gsm):
    net = f"Vin vin 0 48\n" + buckboost("a", 48, V5, "vin", "bus", switching=True, **CONV5) + network("bus", lte_burst=gsm)
    return spice(net, ["v(bus)", "i(Val)"] + [f"v({n})" for n in ENDS], "0.05u 3.2m 0.8m 0.05u uic")


def battery_run(vmac):
    """The Mac's port (through the bridge) feeds the 5.2 V converter."""
    from power_plan import plan
    shed = plan(0)["shed"]
    net = (f"Vmac m 0 {vmac}\nRb m vin {0.03 + P['or_ohm']}\nCin vin 0 {P['cin48']} IC={vmac}\n"
           + buckboost("a", vmac, V5, "vin", "bus", switching=False, **CONV5) + network("bus", off=shed, fan=FAN_BAT))
    return spice(net, ["v(bus)", "i(Vmac)"] + [f"v({n})" for n in ENDS], "5u 10m 6m 5u uic"), shed


def mac_run(vch, vout, amps, sled_a):
    """A charger at vch volts, its cable, and the Mac's converter at its contract; switching."""
    net = (f"Vch ch 0 {vch}\nRc ch vin {P['cable_ohm']}\nCin vin 0 {P['cin48']} IC={vch - 0.4}\nIsled vin 0 {sled_a:.4g}\n"
           + buckboost("a", vch, vout, "vin", "out", switching=True, **CONVM) + f"Rout out mac {P['convm_rout']}\nCmac mac 0 10u IC={vout}\nImac mac 0 {amps}\n")
    return spice(net, ["v(vin)", "v(mac)", "i(Val)"], "0.05u 3m 2.6m 0.05u uic")


def unplug_run(gap, aged):
    """Charger pulled at 2 ms, no fast role swap: the Mac's 5 V arrives after `gap` seconds. The dock stops the Mac's
    converter 50 us after the input falls and sheds what the battery cannot carry 1 ms later. The hold-up store feeds the
    same converter through its own ideal diode."""
    from power_plan import plan
    t0, h = 2e-3, C.HOLDUP_CELLS
    n = len(h["strings_y0"])
    cs, rs = h["farad"] / h["series"] * n * (h["aged_c"] if aged else 1), h["ohm"] * h["series"] / n * (h["aged_r"] if aged else 1)
    vs = h["volts"] * h["series"]
    ro = P["or_ohm"]
    net = (f"Vch ch 0 48\nSch ch vin ctl 0 smod\nVctl ctl 0 PWL(0 1 {t0} 1 {t0 + 1e-6} 0)\n.model smod sw vt=0.5 vh=0 ron=0.05 roff=1e7\n"
           f"Cin vin 0 {P['cin48']} IC=48\nBmac vin 0 I=(time<{t0 + 50e-6}?{C.POWER['mac_max_w'] / C.POWER['eff_mac']}/max(V(vin),10):0)\n"
           f"Cs s sx {cs} IC={vs}\nRsx sx 0 1e-4\nBst s vin I=(V(s)>V(vin)?(V(s)-V(vin))/{rs + ro}:0)\n"
           f"Vmac m 0 PWL(0 0 {t0 + gap} 0 {t0 + gap + 50e-6} 5)\nBor m vin I=(V(m)>V(vin)?(V(m)-V(vin))/{0.03 + ro}:0)\n"
           + buckboost("a", 48, V5, "vin", "bus", switching=False, **CONV5) + network("bus", off=plan(0)["shed"], t_off=t0 + 1e-3, fan=FAN_BAT))
    return spice(net, ["v(vin)", "v(bus)", "v(s)"], f"20u {t0 + gap + 0.05} 0 20u uic")


def main():
    from power_plan import holdup, plan
    r = Report("s01_power", "Power and converters", "ngspice 42, switching and averaged circuits")
    m = plt()
    gap = C.POWER["gap_s"]
    chargers = []
    for w_ in [c for c in C.POWER["chargers_w"] if c]:
        q, vin = plan(w_), C.POWER["charger_volts"][w_]
        for tag, vc in (("nominal", vin), ("5 % low", vin * (1 - P["pd_tol"]))):
            chargers.append((w_, tag, vc, *q["mac_contract"], q["sled_w"] / C.POWER["eff_5v"] / vc))
    with ThreadPoolExecutor(4) as ex:
        jobs = dict(new=ex.submit(unplug_run, gap, False), old=ex.submit(unplug_run, gap, True), sw=ex.submit(sw_run, False), gsm=ex.submit(sw_run, True),
                    **{f"bat{v}": ex.submit(battery_run, v) for v in P["mac_port_v"]}, **{f"mac{k}": ex.submit(mac_run, *c[2:]) for k, c in enumerate(chargers)})
        o = {k: j.result() for k, j in jobs.items()}

    sw = o["sw"]
    late = sw["t"] > 2e-3
    rip = np.ptp(sw["v(bus)"][late]) * 1e3
    ipk = sw["i(Val)"][late].max()
    r.add("OK" if rip < 50 else "RISK", "5.2 V rail ripple at full load, 48 V charger", f"{rip:.0f} mV peak to peak", "50 mV")
    r.add("OK" if ipk < P["conv5_isat"] * .9 else "RISK", "5.2 V converter inductor peak current", f"{ipk:.1f} A", f"{P['conv5_isat']} A saturation")
    ends = {n: sw[f"v({e})"][late].min() for n, e in zip(NAMES, ENDS)}
    worst = min(ends, key=ends.get)
    verdict = lambda v: "OK" if v > F["min_v"] else ("RISK" if v > P["uvlo_5v"] else "FAULT")
    r.add(verdict(ends[worst]), "lowest board voltage on charger power", f"{ends[worst]:.2f} V at {worst}", f"{F['min_v']} V design, {P['uvlo_5v']} V USB minimum",
          "the converter senses behind the load switches")
    r.value("board_voltage_charger", ends)
    # spectrum of the 5 V ripple, for s04
    t = np.linspace(2e-3, 3.2e-3, 2 ** 16, endpoint=False)
    ends_hf = "v(" + ENDS[NAMES.index("Airspy HF+ Discovery")] + ")"
    for key, sig in (("rail", "v(bus)"), ("airspy", ends_hf)):
        y = np.interp(t, sw["t"], sw[sig])
        sp = np.abs(np.fft.rfft((y - y.mean()) * np.hanning(len(y)))) * 4 / len(y)
        fr = np.fft.rfftfreq(len(y), t[1] - t[0])
        r.value(f"harmonics_{key}_v", {int(k): float(sp[(fr > k * P["conv5_f"] - 3e3) & (fr < k * P["conv5_f"] + 3e3)].max()) for k in range(1, 26)})

    g = o["gsm"]
    ml = g[f"v({ENDS[NAMES.index('LTE + GNSS modem')]})"]
    sel = g["t"] > 1.4e-3
    low = {n: g[f"v({e})"][sel].min() for n, e in zip(NAMES, ENDS)}
    r.add(verdict(ml[sel].min()), "voltage at the modem during a 2 A burst in 2G", f"{ml[sel].min():.2f} V", f"{F['min_v']} V",
          "the dock locks the modem to LTE, so this is the case where the lock is not set")
    other = min((v, n) for n, v in low.items() if "LTE" not in n)
    r.add(verdict(other[0]), "lowest neighbour voltage during the burst", f"{other[0]:.2f} V at {other[1]}", f"{F['min_v']} V")

    for v in P["mac_port_v"]:
        b, shed = o[f"bat{v}"]
        vs = {n: b[f"v({e})"][-1] for n, e in zip(NAMES, ENDS) if not any(k.startswith(n) for k in shed)}
        w = min(vs, key=vs.get)
        amps = -b["i(Vmac)"][-200:].mean()
        r.add(verdict(vs[w]) if amps < 3.0 else "FAULT", f"on the Mac's battery, Mac port at {v} V", f"{vs[w]:.2f} V at {w}, {amps:.2f} A from the port", f"{F['min_v']} V design, 3 A from the port",
              "KrakenSDR and modem shed; the converter lifts the Mac's 5 V to 5.2 V")

    nw, od = o["new"], o["old"]
    for tag, q, life in (("new cells", nw, False), ("cells at the end of their life", od, True)):
        lo, left = q["v(bus)"][q["t"] > 1.9e-3].min(), q["v(s)"][np.searchsorted(q["t"], 2e-3 + gap) - 1]
        r.add("OK" if lo > F["min_v"] else ("RISK" if lo > P["uvlo_5v"] else "FAULT"), f"charger pulled, Mac's port takes {gap} s to turn round, {tag}",
              f"5.2 V rail never below {lo:.2f} V; the store ends at {left:.1f} V", f"{P['uvlo_5v']} V", f"the store lasts {holdup(life):.1f} s by the energy sum")
    r.add("RISK", "what the store cannot save: the USB link to the Mac", "boards stay powered, but the Mac may drop and find them again", "", "without fast role swap in the Mac's port, a pulled charger can restart the Thunderbolt link; must be tried on the real Mac")
    r.value("holdup_s", dict(new=holdup(False), aged=holdup()))

    for k, (w_, tag, vc, vo, ia, _) in enumerate(chargers):
        q = o[f"mac{k}"]
        v_, pk = q["v(mac)"], q["i(Val)"].max()
        ok = abs(v_.mean() / vo - 1) < P["pd_tol"] and np.ptp(v_) < .2 and pk < P["convm_isat"]
        r.add("OK" if ok else "FAULT", f"{w_} W charger, {vc:.1f} V in ({tag}): {vo} V {ia:g} A for the Mac", f"{v_.mean():.2f} V, {np.ptp(v_) * 1e3:.0f} mV ripple, coil peaks at {pk:.1f} A",
              f"{vo} V +-5 %, {P['convm_isat']} A", "steps down" if vc > vo / DMAX else "steps up and down")

    fig, ax = m.subplots(1, 3, figsize=(12, 3.1))
    ax[0].plot((sw["t"][late] - 2e-3) * 1e6, (sw["v(bus)"][late] - V5) * 1e3, lw=.9)
    ax[0].set(xlim=(0, 20), title="5.2 V rail ripple, full load", xlabel="us", ylabel="mV from 5.2 V")
    for k in [i for i, c in enumerate(chargers) if c[1] != "nominal"]:
        w_, _, vc, vo, *_ = chargers[k]
        ax[1].plot((o[f"mac{k}"]["t"] - 2.6e-3) * 1e6, o[f"mac{k}"]["v(mac)"], label=f"{w_} W: {vc:.1f} V in", lw=1)
    ax[1].set(xlim=(0, 40), ylim=(0, 34), title="The Mac's supply, every charger 5 % low", xlabel="us", ylabel="V at the Mac")
    ax[1].legend(ncols=2, loc="lower left")
    for q, n in ((nw, "new"), (od, "end of life")):
        ax[2].plot(q["t"] - 2e-3, q["v(s)"], label=f"hold-up store, {n}")
    ax[2].plot(od["t"] - 2e-3, od["v(bus)"], label="5.2 V rail, end of life", color="#1a8f6f")
    ax[2].axhline(P["uvlo_5v"], color="#888", ls="--", lw=.8)
    ax[2].axvline(gap, color="#888", ls=":", lw=.8)
    ax[2].set(ylim=(0, 11), title="Charger pulled at 0 s", xlabel="s (dotted: the Mac takes over)", ylabel="V")
    ax[2].legend(loc="lower left")
    fig.tight_layout()
    fig.savefig(RES / "power.png")
    r.save()


if __name__ == "__main__":
    main()
