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
RHO = 1.72e-8 / (F["trace_w"] * F["copper"] * 1e-6)
LTE = "LTE + GNSS modem (est., LTE active)"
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


def buck(name, vin, vout, nin, nout, L, dcr, cout, rds, f, switching, fci=40e3, fcv=8e3):
    """Synchronous buck: current loop inside a voltage loop. Switching or averaged."""
    wi, wv = 2 * math.pi * fci, 2 * math.pi * fcv
    s = f"""
B{name}err {name}e 0 V={vout}-V({nout})
G{name}int 0 {name}i {name}e 0 {cout * wv * wv / 5:.6g}
C{name}int {name}i 0 1 IC=0
R{name}int {name}i 0 1e9
B{name}iref {name}r 0 V=min(max({cout * wv:.6g}*V({name}e)+V({name}i),-5),25)
B{name}d {name}d 0 V=min(max((V({nout})+{L * wi:.6g}*(V({name}r)-I(V{name}l)))/max(V({nin}),1),0),1)
L{name} {name}sw {name}a {L} IC=0
V{name}l {name}a {name}b 0
R{name}l {name}b {nout} {dcr + rds}
C{name}o {nout} {name}oc {cout} IC={vout}
R{name}o {name}oc {name}od 0.003
L{name}o {name}od 0 {P['cout_esl']} IC=0
R{name}od {name}od 0 0.5
"""
    if switching:
        s += f"""V{name}t {name}t 0 PULSE(0 1 0 {0.499 / f:.6g} {0.499 / f:.6g} {0.002 / f:.6g} {1 / f:.6g})
B{name}sw {name}sw 0 V=V({nin})*(0.5+0.5*tanh((V({name}d)-V({name}t))*400))
B{name}in {nin} 0 I=I(V{name}l)*(0.5+0.5*tanh((V({name}d)-V({name}t))*400))
"""
    else:
        s += f"B{name}sw {name}sw 0 V=V({nin})*V({name}d)\nB{name}in {nin} 0 I=I(V{name}l)*V({name}d)\n"
    return s


def node(route):
    return "n" + "".join(ch for ch in route if ch.isalnum()).lower()


def network(src, off=(), lte_burst=False, t_off=None):
    """5 V flex network with constant-power boards. off: loads shed; t_off: moment they are shed."""
    s = ""
    for name, pts, n5, loads, parent in C.FFC_ROUTES:
        length = sum(math.dist(a, b) for a, b in zip(pts, pts[1:])) / 1000
        r = 2 * (RHO * length + 2 * F["contact_ohm"]) / n5
        n = node(name)
        s += f"R{n} {node(parent) if parent else src} {n} {r:.6g}\n"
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
    w = C.POWER_W["Dock board (TB controller, 2x xHCI, hub)"] + C.POWER_W["Blower (PWM)"]
    s += f"Bdock {src} 0 I={w}*min(1,V({src})/3)/max(V({src}),3)\n"
    return s


V5 = F["supply_v"]
ENDS = [node(r[0]) for r in C.FFC_ROUTES if not (r[4] is None and len(r[3]) > 1)]
NAMES = [r[3][0].split(" (")[0] for r in C.FFC_ROUTES if not (r[4] is None and len(r[3]) > 1)]


def sw_run(gsm):
    net = f"Vin vin 0 {48}\n" + buck("a", 48, V5, "vin", "rail", P["buck5_l"], P["buck5_dcr"], P["buck5_cout"], P["buck5_rds"],
                                     P["buck5_f"], True) + f"Ror rail bus {P['or_mohm']}\n" + network("bus", lte_burst=gsm)
    return spice(net, ["v(rail)", "v(bus)", "i(Val)"] + [f"v({n})" for n in ENDS], "0.05u 3.2m 0.8m 0.05u uic")


def battery_run(vmac):
    from power_plan import plan
    shed = plan(0)["shed"]
    rb = 0.03 + P["or_mohm"]            # bridge contacts, flex and switches
    net = f"Vmac m 0 {vmac}\nRb m bus {rb}\nCbus bus 0 {P['buck5_cout']} IC={vmac}\n" + network("bus", off=shed)
    return spice(net, ["v(bus)"] + [f"v({n})" for n in ENDS], "5u 6m 4m 5u uic"), shed


def unplug_run(gap):
    """Charger pulled at 2 ms. The Mac's 5 V arrives after `gap` seconds. The dock stops the 28 V buck
    50 us after the input falls and sheds the KrakenSDR and the modem 1 ms after the unplug."""
    from power_plan import plan
    t0 = 2e-3
    net = (f"Vch ch 0 48\nSch ch vin ctl 0 smod\nVctl ctl 0 PWL(0 1 {t0} 1 {t0 + 1e-6} 0)\n.model smod sw vt=0.5 vh=0 ron=0.05 roff=1e7\n"
           f"Cin vin 0 {P['cin48']} IC=48\nBmac vin 0 I=(time<{t0 + 50e-6}?{140 / .97}/max(V(vin),10):0)\n"
           + buck("a", 48, V5, "vin", "rail", P["buck5_l"], P["buck5_dcr"], P["buck5_cout"], P["buck5_rds"], P["buck5_f"], False)
           + f"Vmac m 0 PWL(0 0 {t0 + gap} 0 {t0 + gap + 20e-6} 5)\nBor bus 0 I=-(V(m)>V(bus)?(V(m)-V(bus))/{0.03 + P['or_mohm']}:0)\n"
           + f"Bor2 rail bus I=(V(rail)>V(bus)?(V(rail)-V(bus))/{P['or_mohm']}:0)\n"
           + network("bus", off=plan(0)["shed"], t_off=t0 + 1e-3))
    return spice(net, ["v(vin)", "v(bus)"], f"10u {t0 + 25e-3} 0 10u uic")


def main():
    r = Report("s01_power", "Power and converters", "ngspice 42, switching and averaged circuits")
    m = plt()
    with ThreadPoolExecutor(4) as ex:
        jobs = dict(sw=ex.submit(sw_run, False), gsm=ex.submit(sw_run, True), frs=ex.submit(unplug_run, P["frs_us"]),
                    nofrs=ex.submit(unplug_run, P["no_frs_s"]), **{f"bat{v}": ex.submit(battery_run, v) for v in P["mac_port_v"]})
        o = {k: j.result() for k, j in jobs.items()}

    sw = o["sw"]
    late = sw["t"] > 2e-3
    rip = np.ptp(sw["v(rail)"][late]) * 1e3
    ipk = sw["i(Val)"][late].max()
    r.add("OK" if rip < 50 else "RISK", "5 V rail ripple at full load", f"{rip:.0f} mV peak to peak", "50 mV")
    r.add("OK" if ipk < P["buck5_isat"] else "FAULT", "5 V buck inductor peak current", f"{ipk:.1f} A", f"{P['buck5_isat']} A saturation")
    ends = {n: sw[f"v({e})"][late].min() for n, e in zip(NAMES, ENDS)}
    worst = min(ends, key=ends.get)
    rail = sw["v(rail)"][late].mean() - sw["v(bus)"][late].mean()
    r.add("OK" if ends[worst] > F["min_v"] else ("RISK" if ends[worst] > P["uvlo_5v"] else "FAULT"), "lowest board voltage on charger power",
          f"{ends[worst]:.2f} V at {worst}", f"{F['min_v']} V design, {P['uvlo_5v']} V USB minimum",
          f"the design check leaves out the {rail * 1e3:.0f} mV lost in the OR and load switches (assumed {P['or_mohm'] * 1e3:.0f} mohm)")
    r.value("board_voltage_charger", ends)
    # spectrum of the 5 V ripple, for s04
    t = np.linspace(2e-3, 3.2e-3, 2 ** 16, endpoint=False)
    ends_hf = "v(" + ENDS[NAMES.index("Airspy HF+ Discovery")] + ")"
    for key, sig in (("rail", "v(rail)"), ("airspy", ends_hf)):
        y = np.interp(t, sw["t"], sw[sig])
        sp = np.abs(np.fft.rfft((y - y.mean()) * np.hanning(len(y)))) * 4 / len(y)
        fr = np.fft.rfftfreq(len(y), t[1] - t[0])
        r.value(f"harmonics_{key}_v", {int(k): float(sp[(fr > k * P["buck5_f"] - 3e3) & (fr < k * P["buck5_f"] + 3e3)].max()) for k in range(1, 26)})

    g = o["gsm"]
    ml = g[f"v({ENDS[NAMES.index('LTE + GNSS modem')]})"]
    sel = g["t"] > 1.4e-3
    low = {n: g[f"v({e})"][sel].min() for n, e in zip(NAMES, ENDS)}
    r.add("OK" if ml[sel].min() > F["min_v"] else ("RISK" if ml[sel].min() > P["lte_conv_vin"] else "FAULT"),
          "voltage at the modem during a 2 A GSM burst", f"{ml[sel].min():.2f} V", f"{F['min_v']} V design, {P['lte_conv_vin']} V for its 3.8 V converter",
          "2G fallback only; LTE does not burst like this")
    other = min((v, n) for n, v in low.items() if "LTE" not in n)
    r.add("OK" if other[0] > F["min_v"] else "RISK", "lowest neighbour voltage during the burst", f"{other[0]:.2f} V at {other[1]}", f"{F['min_v']} V")

    for v in P["mac_port_v"]:
        b, shed = o[f"bat{v}"]
        vs = {n: b[f"v({e})"][-1] for n, e in zip(NAMES, ENDS) if not any(k.startswith(n) for k in shed)}
        w = min(vs, key=vs.get)
        verdict = "OK" if vs[w] > F["min_v"] else ("RISK" if vs[w] > P["uvlo_5v"] else "FAULT")
        r.add(verdict, f"on the Mac's battery, Mac port at {v} V", f"{vs[w]:.2f} V at {w}", f"{F['min_v']} V design, {P['uvlo_5v']} V USB minimum",
              "KrakenSDR and modem shed")
    f_, n_ = o["frs"], o["nofrs"]
    lo = f_["v(bus)"][f_["t"] > 1.9e-3].min()
    dead = n_["t"][(n_["t"] > 2e-3) & (n_["v(bus)"] < P["uvlo_5v"])]
    hold = (dead[0] - 2e-3) * 1e3 if len(dead) else float("inf")
    r.add("OK" if lo > P["uvlo_5v"] else "FAULT", "charger pulled, Mac takes over within 150 us (fast role swap)", f"5 V rail dips to {lo:.2f} V", f"{P['uvlo_5v']} V")
    need = 12.5 * P["no_frs_s"]
    r.add("FAULT", "charger pulled, no fast role swap", f"5 V rail holds {hold:.1f} ms, then every radio resets", f"{P['no_frs_s'] * 1e3:.0f} ms gap",
          f"riding through needs about {need:.0f} J of storage; whether the Mac's port does fast role swap must be tested")
    r.value("holdup_ms", hold)

    # smaller chargers: the charger voltage is no higher than what the Mac is offered
    from power_plan import plan
    for w_, vin in ((240, 48.0), (140, 28.0), (100, 20.0), (65, 20.0)):
        q = plan(w_)
        vo, ia = q["mac_contract"]
        iin = q["input_w"] / vin
        for tag, vc in (("nominal", vin), ("lowest allowed", vin * (1 - P["pd_tol"]))):
            top = vc - iin * P["cable_ohm"] - ia * P["buck28_rpath"]        # 100 % duty: the most a buck can give
            floor = vo * (1 - P["pd_tol"])
            if tag == "nominal":
                nom = top
        if vin > vo:
            r.add("OK", f"{w_} W charger ({vin:.0f} V in, {vo} V out)", f"buck runs at {vo / vin * 100:.0f} % duty", "below 95 %")
        else:
            r.add("FAULT", f"{w_} W charger ({vin:.0f} V in, {vo} V out)",
                  f"a buck cannot regulate this: {nom:.1f} V at the Mac at best, {top:.1f} V with a low charger", f"{floor:.1f} V",
                  "a buck only steps down; needs a buck-boost stage or a pass-through switch")

    fig, ax = m.subplots(1, 3, figsize=(12, 3.1))
    ax[0].plot((sw["t"][late] - 2e-3) * 1e6, sw["v(rail)"][late] * 1e3 - 5100, lw=.9)
    ax[0].set(xlim=(0, 20), title="5 V rail ripple, full load", xlabel="us", ylabel="mV from 5.1 V")
    for n in ("LTE + GNSS modem", "Wi-Fi adapter", "KrakenSDR"):
        ax[1].plot(g["t"] * 1e3, g[f"v({ENDS[NAMES.index(n)]})"], label=n, lw=1)
    ax[1].axhline(F["min_v"], color="#888", ls="--", lw=.8)
    ax[1].set(xlim=(1.2, 3.2), title="GSM transmit burst", xlabel="ms", ylabel="V at the board")
    ax[1].legend()
    ax[2].plot(f_["t"] * 1e3 - 2, f_["v(bus)"], label="with fast role swap")
    ax[2].plot(n_["t"] * 1e3 - 2, n_["v(bus)"], label="without")
    ax[2].axhline(P["uvlo_5v"], color="#888", ls="--", lw=.8)
    ax[2].set(xlim=(-1, 15), title="Charger pulled at 0 ms", xlabel="ms", ylabel="5 V rail, V")
    ax[2].legend()
    fig.tight_layout()
    fig.savefig(RES / "power.png")
    r.save()


if __name__ == "__main__":
    main()
