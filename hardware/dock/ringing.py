"""The first nanoseconds after a switch closes in the dock's two converters: python3 hardware/dock/ringing.py        (needs ngspice)

When one MOSFET of a pair takes over the coil's current, the copper's few nanohenries and the other MOSFET's capacitance ring. Asked here: how high
does the ringing go against the MOSFETs' 80 V, how much of it is left 40 ns later, when a radio on the next board would hear it, do both
MOSFETs ever conduct at once, how much heat does the pair make.
MOSFET values are from the data sheet of the BSZ070N08LS5 (Infineon), drivers from TI SNVSBU4. The copper's inductance is an estimate for the
layout: 100 nF beside each pair, ground on the next layer. Each case therefore runs with that and with twice as much.
"""
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_schematic as S  # noqa: E402

RATED, SAFE = 80.0, .85                                  # V; how much of it the peak may use
QUIET = 1.0                                              # A, peak to peak: ringing left in the resting MOSFET 40 ns after the edge
ON, OFF = {"H": 1.3, "L": 1.6}, {"H": .7, "L": .6}       # ohm inside the driver
FS = 400e3
NET = """dock converter, one switching edge
.model fet vdmos(vto={vto} kp=80 rd=2.0m rs=0.5m cgs=1.79n cgdmax=2.0n cgdmin=2p a=0.7 cjo=1.95n vj=0.8 m=0.5 is=2p rb=2.5m tt=3n bv=84)
* supply behind the bulk capacitors, the 100 nF beside the pair, the larger capacitors a little further
Vin in 0 {volts}
Lbulk in b1 2n
Rbulk b1 rail 3m
Csmall rail c1 60n ic={volts}
Lc1 c1 c2 {lcap}n
Rc1 c2 pgnd 12m
Rgnd pgnd 0 0.1m
Ld rail dh {lpath}n
Rgh gh ghi 1.3
Mhigh dh ghi sh fet
Lsh sh sw {lsrc}n
Ldl sw dl {lsrc}n
Rgl gl gli 1.3
Mlow dl gli sl fet
Lsl sl pgnd {lpath}n
* the coil holds its current during an edge
Icoil {coil} dc {amps}
* drivers: 5 V, 20 ns between one gate's end and the other's start
Bhi ghd sw v=5*(time>50n ? (time<350n ? min((time-50n)/3n,1) : max(1-(time-350n)/3n,0)) : 0)
Rho ghd gh r='time<350n ? {rhigh} : {rhoff}'
Blo gld 0 v=5*(time<30n ? 1 : (time<33n ? 1-(time-30n)/3n : (time<370n ? 0 : min((time-370n)/3n,1))))
Rlo gld gl r='time<200n ? {rloff} : {rlow}'
Rsn sw sn {rsn}
Csn sn pgnd {csn}p ic=0
.ic v(gl)=5 v(gli)=5 v(gh)=0 v(ghi)=0 v(sw)=0
.options method=gear reltol=1e-4
.tran 0.05n 600n 0 0.1n uic
.control
run
let vlow = v(dl)-v(sl)
let vhigh = v(dh)-v(sh)
let glow = v(gli)-v(sl)
let ghigh = v(ghi)-v(sh)
meas tran a MAX vlow from=50n to=340n
meas tran b MAX vhigh from=350n to=600n
meas tran c MAX glow from=52n to=120n
meas tran d MAX ghigh from=372n to=440n
meas tran hi MAX {rests} from={late}n to={end}n
meas tran lo MIN {rests} from={late}n to={end}n
let heat = vhigh*i(Ld)+vlow*i(Lsl)
meas tran e INTEG heat from=45n to=600n
quit
.endc
.end
"""


ohm = lambda text: float(text.split()[0].replace("R", "."))


def resistor(net_a, net_b):
    return next((ohm(p["value"]) for p in S.all_parts() if p["kind"] == "R" and set(p["nets"].values()) == {net_a, net_b}), 0.0)


def snubber(sw):
    """(ohm, pF) of the series pair from a switching node to ground, if there is one."""
    for p in S.all_parts():
        if p["kind"] == "R" and sw in p["nets"].values() and f"{sw}_SN" in p["nets"].values():
            c = next(q for q in S.all_parts() if q["kind"] == "C" and f"{sw}_SN" in q["nets"].values())
            m = re.match(r"(\d+)([pn])(\d*)", c["value"])
            return ohm(p["value"]), float(f"{m[1]}.{m[3] or 0}") * (1000 if m[2] == "n" else 1)
    return 1e6, 1.0


def edge(volts, amps, gates, snub, copper, boost, vto=2.0):
    """boost: the lower MOSFET is the one that takes the current over, so the coil feeds the node instead of drawing from it.
    gates: ohm outside the driver: upper MOSFET on, upper off, lower on, lower off."""
    net = NET.format(vto=vto, volts=volts, amps=amps, coil="0 sw" if boost else "sw 0", lcap=.35 * copper, lpath=.35 * copper, lsrc=.25 * copper, rhigh=ON["H"] + gates[0], rhoff=OFF["H"] + gates[1], rlow=ON["L"] + gates[2], rloff=OFF["L"] + gates[3], late=410 if boost else 90, end=460 if boost else 140, rests="i(Ld)" if boost else "i(Lsl)", rsn=snub[0], csn=snub[1])
    with tempfile.NamedTemporaryFile("w", suffix=".cir") as f:
        f.write(net)
        f.flush()
        out = subprocess.run(["ngspice", "-b", f.name], capture_output=True, text=True, timeout=100).stdout
    g = {k: float(m[1]) if (m := re.search(rf"^{k}\s*=\s*([-+.\de]+)", out, re.M)) else None for k in ("a", "b", "c", "d", "hi", "lo", "e")}
    if g["a"] is None:
        raise SystemExit(out)
    return g


def cases():
    for t, side, volts, amps in (("C5", 1, 50.4, 13), ("C5", 2, 5.3, 13), ("CM", 1, 50.4, 8), ("CM", 2, 29.4, 8), ("CM", 2, 29.4, 13)):
        both = lambda a: resistor(f"{t}_{a}{side}", f"{t}_{a}{side}G")
        boot = resistor(f"{t}_HB{side}", f"{t}_BT{side}")                      # in the boot capacitor's line: slows only the closing
        gates = (both("HO") + boot, both("HO"), both("LO"), both("LO"))
        for copper in (1, 2):
            yield f"{t}_SW{side}", volts, amps, gates, snubber(f"{t}_SW{side}"), copper, side == 2


if __name__ == "__main__":
    bad = 0
    print("node      volts  amps copper  lower MOSFET  upper MOSFET  left after 40 ns  heat of the pair  with the lowest threshold")
    todo = list(cases())
    with ThreadPoolExecutor(4) as ex:
        weak = ex.map(lambda c: edge(*c[1:], vto=1.4)["e"] * FS, todo)      # a MOSFET that opens at the least voltage its data sheet allows
        for c, g, warm in zip(todo, ex.map(lambda c: edge(*c[1:]), todo), weak):
            left, watts = g["hi"] - g["lo"], g["e"] * FS
            faults = [t for t, x in (("too high", max(g["a"], g["b"]) > RATED * SAFE), ("rings", left > QUIET), ("both conduct", warm > 1.35 * watts)) if x]
            print(f"{c[0]:8} {c[1]:5.1f}V {c[2]:4}A x{c[5]} {g['a']:12.1f}V {g['b']:12.1f}V {left:12.2f}A {watts:15.2f}W {warm:15.2f}W  {', '.join(faults)}")
            bad += bool(faults)
    sys.exit(bool(bad))
