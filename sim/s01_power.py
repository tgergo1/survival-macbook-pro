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
BULK = C.POWER["bulk_f"]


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


def network(src, off=(), lte_burst=False, t_off=None, fan=1.0, t_on=None, back=(), ramp=0.0):
    """5 V flex network with constant-power boards. off: loads shed; t_off: moment they are shed; back: those that return at t_on.
    ramp: seconds over which the loads rise from nothing, as when the dock switches boards on one by one."""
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
        gate = "1" if not ramp else f"min(1,time/{ramp})"
        if k in off:
            gate = "0" if t_off is None else f"(time<{t_off}?1:0)"
            if k in back:
                gate = f"(time<{t_off}?1:(time<{t_on}?0:min(1,(time-{t_on})/{P['loadswitch_ms'] * 1e-3})))"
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


def port(n, volts, to, limit):
    """One of the Mac's ports: the bridge's resistance, then an eFuse that limits the current and never lets any back."""
    return f"Bp{n} 0 {to} I=max(0,min({limit:.4g},(({volts})-V({to}))/{0.03 + P['efuse_ohm']}))\n"


LIM_LO, LIM_HI = (C.POWER["port_limit_a"] * (1 + s * C.POWER["port_limit_tol"]) for s in (-1, 1))


def battery_run(v_data, v_charge):
    """The Mac's two ports (through the bridge) feed the 5.2 V converter; they never agree exactly on their voltage."""
    from power_plan import plan
    shed = plan(0, ports_w=(3 * v_data, 3 * v_charge))["shed"]                    # the dock budgets with the voltage it measures
    net = (port("a", v_data, "vin", LIM_LO) + port("b", v_charge, "vin", LIM_LO) + f"Cin vin 0 {BULK} IC={max(v_data, v_charge)}\n"
           + buckboost("a", 5.0, V5, "vin", "bus", switching=False, **CONV5) + network("bus", off=shed, fan=FAN_BAT, ramp=5e-3))
    q = spice(net, ["v(bus)", "v(vin)"] + [f"v({n})" for n in ENDS], "5u 16m 12m 5u uic")
    vin = q["v(vin)"][-200:].mean()
    return q, shed, [max(0.0, min(LIM_LO, (v - vin) / (0.03 + P["efuse_ohm"]))) for v in (v_data, v_charge)]


def mac_run(vch, vout, amps, sled_a):
    """A charger at vch volts, its cable, and the Mac's converter at its contract; switching."""
    net = (f"Vch ch 0 {vch}\nRc ch vin {P['cable_ohm']}\nCin vin 0 {BULK} IC={vch - 0.4}\nIsled vin 0 {sled_a:.4g}\n"
           + buckboost("a", vch, vout, "vin", "out", switching=True, **CONVM) + f"Rout out mac {P['convm_rout']}\nCmac mac 0 10u IC={vout}\nImac mac 0 {amps}\n")
    return spice(net, ["v(vin)", "v(mac)", "i(Val)"], "0.05u 3m 2.6m 0.05u uic")


PULL = 2e-3                                    # moment the charger is pulled


def unplug_run(volts, turn=20e-3, v_data=5.0):
    """A charger of `volts` pulled at PULL. The comparator stops the Mac's converter after mac_off_s() and cuts the big loads after shed_s,
    and the data port alone carries the rest. The charging port delivers `turn` seconds later (really up to gap_s: nothing changes in
    between), and 2 ms after that the KrakenSDR comes back."""
    from power_plan import mac_off_s, one_port, plan
    t0, one = PULL, one_port()["shed"]
    back = [k for k in one if k not in plan(0)["shed"]]
    mac = plan(next(w for w, v in C.POWER["charger_volts"].items() if v == volts and w in C.POWER["chargers_w"]))["mac_w"]
    net = (f"Vch ch 0 {volts}\nSch ch vin ctl 0 smod\nVctl ctl 0 PWL(0 1 {t0} 1 {t0 + 1e-6} 0)\n.model smod sw vt=0.5 vh=0 ron=0.05 roff=1e7\n"
           f"Cin vin 0 {BULK} IC={volts}\nBmac vin 0 I=(time<{t0 + mac_off_s(volts)[0]}?{mac / C.POWER['eff_mac']}/max(V(vin),10):0)\n"
           + port("a", v_data, "vin", LIM_LO) + port("b", f"(time<{t0 + turn}?0:{v_data})", "vin", LIM_LO)
           + buckboost("a", volts, V5, "vin", "bus", switching=False, **CONV5)
           + network("bus", off=one, t_off=t0 + C.POWER["shed_s"], fan=FAN_BAT, t_on=t0 + turn + 2e-3, back=back))
    return spice(net, ["v(vin)", "v(bus)"] + [f"v({n})" for n in ENDS], f"5u {t0 + turn + 12e-3} 0 5u uic")


def main():
    from power_plan import bulk_s, one_port, plan
    r = Report("s01_power", "Power and converters", "ngspice 42, switching and averaged circuits")
    m = plt()
    pulls = sorted({C.POWER["charger_volts"][w] for w in C.POWER["chargers_w"] if w})
    pairs = [(a, b) for a in P["mac_port_v"] for b in P["mac_port_v"] if a <= b]
    chargers = []
    for w_ in [c for c in C.POWER["chargers_w"] if c]:
        q, vin = plan(w_), C.POWER["charger_volts"][w_]
        for tag, vc in (("nominal", vin), ("5 % low", vin * (1 - P["pd_tol"]))):
            chargers.append((w_, tag, vc, *q["mac_contract"], q["sled_w"] / C.POWER["eff_5v"] / vc))
    with ThreadPoolExecutor(4) as ex:
        jobs = dict(**{f"pull{v}": ex.submit(unplug_run, v) for v in pulls}, sw=ex.submit(sw_run, False), gsm=ex.submit(sw_run, True),
                    **{f"bat{p}": ex.submit(battery_run, *p) for p in pairs}, **{f"mac{k}": ex.submit(mac_run, *c[2:]) for k, c in enumerate(chargers)})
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

    worst_b = None
    for pr in pairs:
        b, shed, amps = o[f"bat{pr}"]
        vs = {n: b[f"v({e})"][-1] for n, e in zip(NAMES, ENDS) if not any(k.startswith(n) for k in shed)}
        w = min(vs, key=vs.get)
        if worst_b is None or vs[w] < worst_b[0]:
            worst_b = (vs[w], w, pr, amps)
    r.add(verdict(worst_b[0]) if LIM_HI < 3.0 else "FAULT", f"on the Mac's two ports, every mix of {P['mac_port_v'][0]} to {P['mac_port_v'][-1]} V",
          f"{worst_b[0]:.2f} V at {worst_b[1]} at worst, {worst_b[3][0]:.2f} and {worst_b[3][1]:.2f} A from the ports", f"{F['min_v']} V design, 3 A from each port",
          "modem, HackRF and Wi-Fi shed, the Proxmark3 too if both ports are low; the port with the higher voltage gives most, its limiter hands the rest to the other")
    r.add("RISK", "15 W from both left ports at once", "not in Apple's documents, not measured by anyone we found", "15 W each",
          f"the dock plans with the current each port advertises; with one port it keeps {one_port()['sled_w']:.1f} W running, with the Linux computer but without the KrakenSDR")
    keep = [(n, e) for n, e in zip(NAMES, ENDS) if not any(k.startswith(n) for k in one_port()["shed"])]
    for v in pulls:
        q = o[f"pull{v}"]
        sel = q["t"] > PULL - 1e-4
        lo = {n: q[f"v({e})"][sel].min() for n, e in keep}
        n_ = min(lo, key=lo.get)
        r.add(verdict(lo[n_]), f"{v} V charger pulled: boards that stay on", f"never below {lo[n_]:.2f} V ({n_}); converter input down to {q['v(vin)'][sel].min():.1f} V", f"{F['min_v']} V design, {P['uvlo_5v']} V USB minimum",
              f"the data port already offers 5 V; the big loads are off after {C.POWER['shed_s'] * 1e3:.1f} ms, the capacitors alone would last {bulk_s(v) * 1e3:.1f} ms")
    r.add("RISK", "what a pulled charger still costs", f"the KrakenSDR restarts once the charging port has turned round (up to {C.POWER['gap_s']} s)", "", "the Linux computer, the Airspy and the Thunderbolt link keep running, because the data port never changes its direction; must be tried on the real Mac")
    r.value("pulled", {str(v): float(o[f"pull{v}"]["v(bus)"][o[f"pull{v}"]["t"] > PULL].min()) for v in pulls})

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
    for v in pulls:
        q = o[f"pull{v}"]
        ax[2].plot((q["t"] - PULL) * 1e3, q["v(vin)"], label=f"input, {v} V charger")
    ax[2].plot((q["t"] - PULL) * 1e3, q["v(bus)"], label="5.2 V rail", color="#1a8f6f")
    ax[2].axhline(P["uvlo_5v"], color="#888", ls="--", lw=.8)
    ax[2].axvline(20, color="#888", ls=":", lw=.8)
    ax[2].set(ylim=(0, 14), xlim=(-1, 32), title="Charger pulled at 0", xlabel="ms (dotted: the charging port delivers too)", ylabel="V")
    ax[2].legend(loc="upper right")
    fig.tight_layout()
    fig.savefig(RES / "power.png")
    r.save()


if __name__ == "__main__":
    main()
