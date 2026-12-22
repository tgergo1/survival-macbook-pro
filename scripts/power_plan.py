"""One-cable power plan: how the dock board shares the charger between the
sled and the Mac, and what it sheds when there is not enough.

usage: python3 scripts/power_plan.py      (also run as check 10 by check_model.py)

For each charger size in POWER["chargers_w"] the dock:
  1. powers the whole sled from the 5.2 V converter,
  2. offers the Mac the biggest USB PD contract that still fits under the
     charger's rating minus headroom (28 V EPR only from a >= 140 W charger),
  3. if even the sled alone does not fit, sheds boards in POWER["shed_order"].
With no charger, the Mac's Thunderbolt port (15 W) back-feeds the sled: the dock slows
the fans, keeps the same headroom, and sheds boards until the rest fits.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sled_config import HOLDUP_CELLS, POWER, POWER_W  # noqa: E402

FANS = "Fans (PWM)"


def plan(charger_w, p=POWER, loads=POWER_W):
    loads = dict(loads)
    shed = []
    if charger_w == 0:
        budget = p["mac_tb_source_w"] * (1 - p["headroom"]) * p["eff_backfeed"]
        if FANS in loads:
            loads[FANS] *= p["fan_battery"] ** 3
        for name in p["shed_order"]:
            if sum(loads.values()) <= budget:
                break
            if name not in loads:           # already switched off
                continue
            shed.append(name)
            loads.pop(name)
        sled = sum(loads.values())
        return dict(charger=0, source="Mac battery (Thunderbolt back-feed)", mac_contract=None, mac_w=0.0,
                    sled_w=sled, input_w=sled / p["eff_backfeed"], limit_w=p["mac_tb_source_w"] * (1 - p["headroom"]), shed=shed,
                    ok=sled <= budget)
    limit = charger_w * (1 - p["headroom"])
    while True:
        sled = sum(loads.values())
        avail = limit - p["overhead_w"] - sled / p["eff_5v"]
        if avail >= 0 or not [n for n in p["shed_order"] if n in loads]:
            break
        name = next(n for n in p["shed_order"] if n in loads)
        shed.append(name)
        loads.pop(name)
    contract = None
    for v in p["mac_voltages"]:             # highest voltage first; current set to what fits
        if v > 20 and charger_w < 140:
            continue                        # EPR 28 V only when the input is EPR too
        amax = 5.0 if v >= 20 else 3.0
        a = min(amax, int(avail * p["eff_mac"] / v * 20) / 20)    # PD current steps of 50 mA
        if a >= 1.0:
            contract = (v, a)
            break
    mac_w = min(contract[0] * contract[1], p["mac_max_w"]) if contract else 0.0
    input_w = p["overhead_w"] + sled / p["eff_5v"] + mac_w / p["eff_mac"]
    return dict(charger=charger_w, source=f"{charger_w} W USB-C PD charger", mac_contract=contract, mac_w=mac_w,
                sled_w=sled, input_w=input_w, limit_w=limit, shed=shed, ok=input_w <= limit + 1e-9)


def holdup(aged=True, h=HOLDUP_CELLS, p=POWER, step=1e-3):
    """Seconds the hold-up store runs the sled after the charger is gone: everything for the first 20 ms, then the
    boards the Mac's battery can run. The store is empty when the converter's input falls below vin_min."""
    n = len(h["strings_y0"])
    c = h["farad"] / h["series"] * n * (h["aged_c"] if aged else 1)
    r = h["ohm"] * h["series"] / n * (h["aged_r"] if aged else 1)
    v, t = h["volts"] * h["series"], 0.0
    full, low = sum(POWER_W.values()) / p["eff_5v"], plan(0)["sled_w"] / p["eff_5v"]
    while t < 60:
        w = full if t < 0.02 else low
        root = v * v - 4 * r * w
        if root < 0:
            return t                        # the cells' resistance alone eats the voltage
        i = (v - root ** 0.5) / (2 * r)
        if v - i * r < p["vin_min"]:
            return t
        v -= i * step / c
        t += step
    return t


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
    bat = plan(0)
    if not bat["ok"]:
        out.append("on the Mac's battery the sled cannot be shed below the Thunderbolt port's 15 W")
    for name, w in POWER["charger_volts"].items():
        if not POWER["vin_min"] <= w <= POWER["vin_max"]:
            out.append(f"a {name} W charger's {w} V is outside the converters' {POWER['vin_min']} to {POWER['vin_max']} V input range")
    t = holdup()
    if t < POWER["gap_s"]:
        out.append(f"aged hold-up cells run the sled for {t:.1f} s, the Mac's port may take {POWER['gap_s']} s to take over")
    return out


def table():
    rows = []
    for c in POWER["chargers_w"]:
        r = plan(c)
        con = f"{r['mac_contract'][0]} V {r['mac_contract'][1]:g} A" if r["mac_contract"] else "-"
        rows.append(f"  {r['source']:38s} Mac {r['mac_w']:5.0f} W ({con:9s})  sled {r['sled_w']:4.1f} W  "
                    f"draw {r['input_w']:5.1f}/{r['limit_w']:5.1f} W  shed: {', '.join(r['shed']) or 'nothing'}")
    rows.append(f"  hold-up after a pulled charger: {holdup(False):.1f} s new, {holdup():.1f} s at the end of the cells' life (needs {POWER['gap_s']} s)")
    return "\n".join(rows)


if __name__ == "__main__":
    print(table())
    errs = problems()
    for e in errs:
        print("FAIL", e)
    sys.exit(1 if errs else 0)
