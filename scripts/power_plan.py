"""One-cable power plan: how the dock board shares the charger between the
sled and the Mac, and what it sheds when there is not enough.

usage: python3 scripts/power_plan.py      (also run as check 10 by check_model.py)

For each charger size in POWER["chargers_w"] the dock:
  1. powers the whole sled from the 5.2 V converter,
  2. offers the Mac the biggest USB PD contract that still fits under the
     charger's rating minus headroom (28 V EPR only from a >= 140 W charger),
  3. if even the sled alone does not fit, sheds boards in POWER["shed_order"].
With no charger, the Mac's two left ports (15 W each) feed the sled: the dock slows the fans, keeps the
same headroom, sheds boards until the rest fits, and brings back what still finds room. While the charging port turns
round after a pulled charger there is only the data port; the same rules then pick a smaller set.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sled_config import POWER, POWER_W  # noqa: E402

FANS = "Fans (PWM)"


def shed_to(loads, shed, budget, p, peak=None):
    """Switch boards off in shed_order until `loads` fits `budget`, then bring back what fits, last shed first. Changes both.
    peak: what the source gives at most; the biggest start-up surge must fit under it: a board and the companions that start with it."""
    def fits(q):
        surge = p["surge"] * max((w + sum(q.get(c, 0.0) for c, host in p["companions"].items() if host == n) for n, w in q.items() if n in p["shed_order"]), default=0.0)
        return sum(q.values()) <= budget and (peak is None or sum(q.values()) * (1 + p["ripple"]) + surge <= peak)
    def orphans():
        for name, host in p["companions"].items():
            if name in loads and host not in loads:
                shed.append(name)
                gone[name] = loads.pop(name)
    gone = {}
    orphans()
    for name in p["shed_order"]:
        if fits(loads):
            break
        if name in loads:                   # else already switched off
            shed.append(name)
            gone[name] = loads.pop(name)
            orphans()
    for name in reversed([n for n in p["shed_order"] if n in gone]):
        group = [name] + [c for c, host in p["companions"].items() if host == name and c in gone]
        if fits({**loads, **{g: gone[g] for g in group}}):
            for g in group:
                loads[g] = gone[g]
                shed.remove(g)


def plan(charger_w, p=POWER, loads=POWER_W, ports_w=None, mac_cap_w=None):
    """ports_w: what each of the Mac's ports offers now (default: both, 15 W each). mac_cap_w: give the Mac no more than this."""
    loads = dict(loads)
    shed = []
    if charger_w == 0:
        ports_w = p["mac_ports_w"] if ports_w is None else ports_w
        limit = sum(ports_w) * (1 - p["headroom"])
        if FANS in loads:
            loads[FANS] *= p["fan_battery"] ** 3
        shed_to(loads, shed, limit * p["eff_backfeed"], p, sum(ports_w) * p["eff_backfeed"])
        sled = sum(loads.values())
        return dict(charger=0, source=f"Mac battery, {len([w for w in ports_w if w])} port(s)", mac_contract=None, mac_w=0.0,
                    sled_w=sled, input_w=sled / p["eff_backfeed"], limit_w=limit, shed=shed, ok=sled / p["eff_backfeed"] <= limit + 1e-9)
    limit = charger_w * (1 - p["headroom"])
    shed_to(loads, shed, (limit - p["overhead_w"]) * p["eff_5v"], p)
    sled = sum(loads.values())
    avail = limit - p["overhead_w"] - sled / p["eff_5v"]
    most = min(p["mac_max_w"], mac_cap_w or 1e9)
    contract = None
    for v in p["mac_voltages"]:             # highest voltage first; current set to what fits
        if v > 20 and (charger_w < 140 or most <= 100):
            continue                        # EPR 28 V only when the input is EPR too, and only if it is needed
        amax = 5.0 if v >= 20 else 3.0
        a = min(amax, int(min(avail * p["eff_mac"], most) / v * 20 + 1e-9) / 20)    # PD current steps of 50 mA
        if a >= 1.0:
            contract = (v, a)
            break
    mac_w = min(contract[0] * contract[1], p["mac_max_w"]) if contract else 0.0
    input_w = p["overhead_w"] + sled / p["eff_5v"] + mac_w / p["eff_mac"]
    return dict(charger=charger_w, source=f"{charger_w} W USB-C PD charger", mac_contract=contract, mac_w=mac_w,
                sled_w=sled, input_w=input_w, limit_w=limit, shed=shed, ok=input_w <= limit + 1e-9)


def one_port(p=POWER):
    """While the charging port turns round: the data port alone."""
    return plan(0, p, ports_w=(p["mac_ports_w"][0],))


def mac_off_s(volts, p=POWER, loads=POWER_W):
    """(seconds until the Mac's converter is off after a charger of `volts` is pulled, the watts everything draws until then).
    The input capacitors first have to fall far enough for the comparator to see it."""
    w = (max(plan(c)["mac_w"] for c, v in p["charger_volts"].items() if c and v == volts) / p["eff_mac"]
         + sum(loads.values()) / p["eff_5v"])
    return 0.5 * p["bulk_f"] * volts ** 2 * (1 - (1 - p["shed_drop"]) ** 2) / w + p["shed_lag_s"], w


def bulk_s(volts, p=POWER, loads=POWER_W):
    """Seconds the input capacitors alone run the whole sled after a charger of `volts` is gone, down to vin_min. The Mac's
    converter draws on them too until mac_off_s(). The data port's help is not counted."""
    off, both_w = mac_off_s(volts, p, loads)
    left = 0.5 * p["bulk_f"] * (volts ** 2 - p["vin_min"] ** 2)
    both = min(off, left / both_w)
    return both + (left - both * both_w) / (sum(loads.values()) / p["eff_5v"])


def problems():
    """Design rules for the power path; returns a list of failure messages."""
    out = []
    full = plan(max(POWER["chargers_w"]))
    if full["shed"] or full["mac_w"] < POWER["mac_max_w"]:
        out.append(f"a {full['charger']} W charger should run everything and charge the Mac at "
                   f"{POWER['mac_max_w']:.0f} W, got {full['mac_w']:.0f} W, shed {full['shed']}")
    for c in POWER["chargers_w"]:
        r = plan(c)
        if not r["ok"]:
            out.append(f"{r['source']}: draws {r['input_w']:.1f} W, limit {r['limit_w']:.1f} W")
    bat, one = plan(0), one_port()
    if not one["ok"]:
        out.append(f"on the Mac's data port alone the sled cannot be shed below {POWER['mac_ports_w'][0]:.0f} W")
    for name in ("KrakenSDR (5 tuners, onboard hub)", "Linux computer (CM5, clock capped)"):
        if name in bat["shed"]:
            out.append(f"on the Mac's battery {name} is switched off: no direction finding")
    lim = POWER["port_limit_a"] * (1 + POWER["port_limit_tol"])
    if lim > 3.0:
        out.append(f"a Mac port's current limit can come out at {lim:.2f} A, the port gives 3 A")
    can = len(POWER["mac_ports_w"]) * POWER["port_limit_a"] * (1 - POWER["port_limit_tol"]) * 5.0
    if can < bat["input_w"]:
        out.append(f"the Mac ports' current limits let {can:.1f} W through, the sled needs {bat['input_w']:.1f} W")
    for name, w in POWER["charger_volts"].items():
        if not POWER["vin_min"] <= w <= POWER["vin_max"]:
            out.append(f"a {name} W charger's {w} V is outside the converters' {POWER['vin_min']} to {POWER['vin_max']} V input range")
        if bulk_s(w) < 2 * POWER["shed_s"]:
            out.append(f"pulling a {w} V charger: the input capacitors last {bulk_s(w) * 1e3:.2f} ms, less than twice the {POWER['shed_s'] * 1e3:.2f} ms it takes to shed")
    return out


def table():
    rows = []
    short = lambda names: ", ".join(n.split(" (")[0] for n in names) or "nothing"
    for r in [plan(c) for c in POWER["chargers_w"]] + [one_port()]:
        con = f"{r['mac_contract'][0]} V {r['mac_contract'][1]:g} A" if r["mac_contract"] else "-"
        rows.append(f"  {r['source']:24s} Mac {r['mac_w']:5.0f} W ({con:9s})  sled {r['sled_w']:4.1f} W  "
                    f"draw {r['input_w']:5.1f}/{r['limit_w']:5.1f} W  shed: {short(r['shed'])}")
    rows.append(f"  charger pulled: the input capacitors run everything for {min(map(bulk_s, POWER['charger_volts'].values())) * 1e3:.2f} ms at the lowest charger voltage, "
                f"the big loads are off after {POWER['shed_s'] * 1e3:.2f} ms")
    return "\n".join(rows)


if __name__ == "__main__":
    print(table())
    errs = problems()
    for e in errs:
        print("FAIL", e)
    sys.exit(1 if errs else 0)
