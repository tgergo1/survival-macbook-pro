"""Reference control logic for the dock board, written as it would run on its microcontroller.

One call to step() per 5 ms tick. It keeps every power limit while chargers come and go, shares the load between the
Mac's two ports, locks transmitters out while the HackRF listens on an antenna, obeys the radio silence switch, trades charging
speed for a cooler plate, and drives the fans. sim/s06_software.py runs it against a model of the charger, the Mac, the boards
and the plate. Policy (budget, contracts, shed order) comes from power_plan.py. Not yet run on real hardware.

In the cold it switches a board on only once the plate, warmed by the others, is inside that board's own range, and it leaves
the blowers still, which are not made for it either.

Two things do not wait for this program, because they are wired: a comparator opens the big loads' switches within 0.2 ms
of a charger's voltage falling (POWER["shed_s"]), and the radio silence switch holds the transmitters' switches open."""
from functools import lru_cache

from power_plan import FANS, plan
from sled_config import POWER as PS, POWER_W

KRAKEN = PS["hottest"]
LTE = "LTE + GNSS modem (est., LTE active)"
HACKRF = "HackRF (RX)"
WIFI = "Wi-Fi adapter"
DOCK = "Dock board (controllers, USB 2.0 hub)"
ALWAYS = DOCK, FANS
STARTUP = ('AT+QCFG="nwscanmode",3,1',)   # sent once to the modem: LTE only, so it never bursts in 2G (needs the exact reply checked)
VICTIMS = {HACKRF}                        # receivers a neighbour's transmitter can harm; their guard is the second line of defence
TX_RISK = {"Flipper Zero", "LoRa node (RX)", LTE, WIFI}      # the Wi-Fi card only listens unless it has asked, like the others
SILENCED = frozenset(PS["silenced"])      # boards the radio silence switch cuts
T_FAN, T_SHED, T_BACK = 40.0, 62.0, 52.0  # C at the plate: fan target, shed, allow again
T_TRIM, T_TRIM_BACK = 48.0, 45.0          # C: first the Mac charges slower, then the modem pauses; both come back below
T_STILL, T_AIR = 10.0, 15.0               # C: below, the blowers stand still (they are made for air of -10 C and up) and the sled warms itself; above, they turn
COLD_MIN, COLD_GAP = PS["cold_min_c"], 3.0       # C at the plate: coldest a board may be switched on at, and how much warmer than that before it is
BOTH = PS["mac_ports_w"]                  # both Mac ports deliver
HEAT_ORDER = [KRAKEN] + [n for n in PS["shed_order"] if n != KRAKEN]


@lru_cache(maxsize=None)
def target(charger_w, want, margin=True, lte_2g=False, ports_w=BOTH, mac_cap=None):
    """power_plan's answer for the boards in `want`. margin=False: no headroom on the Mac's ports. lte_2g: budget the
    modem at its 2G burst peak. ports_w: what each Mac port offers. mac_cap: most the Mac may get, W."""
    pol = dict(PS)
    if not margin:
        ports_w = tuple(w / (1 - PS["headroom"]) for w in ports_w)
    loads = {k: v for k, v in POWER_W.items() if k in want or k in ALWAYS}
    if lte_2g and LTE in loads:
        loads[LTE] = PS["lte_2g_peak_w"]
    p = plan(charger_w, pol, loads, ports_w, mac_cap)
    return frozenset(set(loads) - set(p["shed"])), p["mac_contract"]


class Dock:
    def __init__(self, sequenced=True, interlock=True, lte_2g=False):
        self.sequenced, self.interlock = sequenced, interlock     # False: act at once / no transmit lock, to show what they are for
        self.lte_2g = lte_2g              # True if the modem may fall back to 2G: reserve its bursts
        self.on = set()                   # closed load switches
        self.offer = None                 # contract offered to the Mac: (V, A)
        self.charger = None
        self.ports = BOTH
        self.fan = 0.2
        self.integ = 0.0
        self.hot = set()
        self.cold = set()                 # boards that wait for a warmer plate
        self.still = False                # blowers at rest in the cold
        self.settle = 0
        self.wait = 0
        self.trim = 0                     # 0: nothing, 1: the Mac charges slower, 2: and the modem pauses
        self.trim_wait = 0
        self.tx_ok = set()
        self.amplifier = False            # the HackRF's preamplifier: only while no neighbour may transmit

    def step(self, charger_w, mac_accepted, want, plate_c, tx_requests, hackrf_exposed, ports_w=BOTH, silent=False):
        """charger_w: 0 if none. mac_accepted: contract the Mac now obeys. want: boards the user wants.
        ports_w: what the Mac's data port and charging port offer now, from the current each advertises; the charging port offers
        nothing until it has turned round. silent: the radio silence switch.
        Returns (switches on, offered contract, fan duty, transmitters allowed)."""
        if silent:
            want = want - SILENCED
            self.on -= SILENCED           # the switch has cut them already; this keeps the program's own picture true
        less = charger_w == 0 and sum(ports_w) < sum(self.ports)
        # a vanished charger or port is handled first, in this same tick
        if charger_w != self.charger or less:
            if charger_w == 0 or (self.charger and charger_w < self.charger):
                keep, _ = target(charger_w, frozenset(want - self.hot - self.cold), self.sequenced, self.lte_2g, ports_w)
                self.on &= keep
                self.offer = None
            self.charger, self.settle = charger_w, 40       # 200 ms before growing again
        self.ports = ports_w
        # heat: first comfort, then safety. The KrakenSDR goes first and comes back only once the plate has cooled
        if plate_c > T_TRIM:
            if self.trim < 2 and self.trim_wait == 0:
                self.trim += 1
                self.trim_wait = 24000    # give the plate 2 min to react
        elif plate_c < T_TRIM_BACK:
            self.trim, self.trim_wait = 0, 0
        self.trim_wait = max(0, self.trim_wait - 1)
        if plate_c > T_SHED:
            left = [b for b in HEAT_ORDER if b in self.on]
            if left and self.wait == 0:
                self.hot.add(left[0])
                self.wait = 6000          # give the plate 30 s to react before shedding the next board
        elif plate_c < T_BACK:
            self.hot.clear()
        self.wait = max(0, self.wait - 1)
        # cold: a board waits until the plate is warm enough for it
        for b, low in COLD_MIN.items():
            if plate_c < low:
                self.cold.add(b)
            elif plate_c >= low + COLD_GAP:
                self.cold.discard(b)
        off = self.hot | self.cold | ({LTE} if self.trim == 2 else set())
        goal, contract = target(charger_w, frozenset(want - off), self.sequenced, self.lte_2g, ports_w, PS["trim_mac_w"] if self.trim else None)
        self.on &= goal
        if self.settle:
            self.settle -= 1
        elif not self.sequenced:
            self.on, self.offer = set(goal), contract
        else:
            w = lambda c: c[0] * c[1] if c else 0.0
            new = goal - self.on
            if new and contract != self.offer and w(contract) < w(self.offer):
                self.offer = contract                 # shrink the Mac's share first ...
            elif new and (mac_accepted is None and contract is None or mac_accepted == self.offer):
                self.on.add(min(new, key=lambda b: (POWER_W[b], b)))       # ... then add one board at a time
                self.settle = 40                      # 200 ms: soft start and enumeration are over
            elif not new and contract != self.offer:
                self.offer = contract
        # fans: PI on the plate temperature; slower on the Mac's battery
        e = plate_c - T_FAN
        self.integ = min(1.0, max(0.0, self.integ + e * 5e-3 / 60))
        self.still = plate_c < T_STILL or (self.still and plate_c < T_AIR)
        self.fan = 0.0 if self.still else min(1.0 if charger_w else PS["fan_battery"], max(0.2, 0.08 * e + self.integ))
        exposed = self.interlock and hackrf_exposed and VICTIMS & self.on
        self.tx_ok = set() if exposed else {t for t in tx_requests if t in self.on}
        self.amplifier = HACKRF in self.on and not self.tx_ok
        return self.on, self.offer, self.fan, self.tx_ok
