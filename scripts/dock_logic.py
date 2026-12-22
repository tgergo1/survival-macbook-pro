"""Reference control logic for the dock board, written as it would run on its microcontroller.

One call to step() per 5 ms tick. It keeps every power limit while chargers come and go, charges the
hold-up store, locks transmitters out while the HackRF listens on an antenna, and drives the fans.
sim/s06_software.py runs it against a model of the charger, the Mac, the boards and the plate.
Policy (budget, contracts, shed order) comes from power_plan.py. Not yet run on real hardware."""
from functools import lru_cache

from power_plan import FANS, plan
from sled_config import HOLDUP_CELLS, POWER as PS, POWER_W

KRAKEN = PS["shed_order"][0]
LTE = "LTE + GNSS modem (est., LTE active)"
DOCK = "Dock board (TB controller, 2x xHCI)"
ALWAYS = DOCK, FANS
STARTUP = ('AT+QCFG="nwscanmode",3,1',)   # sent once to the modem: LTE only, so it never bursts in 2G (needs the exact reply checked)
VICTIMS = {"HackRF (RX)"}                 # receivers a neighbour's transmitter can harm; their guard is the second line of defence
TX_RISK = {"Flipper Zero", "LoRa node (RX)", LTE}
T_FAN, T_SHED, T_BACK = 40.0, 62.0, 52.0  # C at the plate: fan target, shed, allow again
STORE_FULL = HOLDUP_CELLS["volts"] * HOLDUP_CELLS["series"]
STORE_W = 10.0                            # taken from the charger while the hold-up store fills


@lru_cache(maxsize=None)
def target(charger_w, want, margin=True, lte_2g=False, filling=False):
    """power_plan's answer for the boards in `want`. margin=False: no headroom on the Mac's 15 W port. lte_2g: budget the
    modem at its 2G burst peak. filling: keep STORE_W back for the hold-up store."""
    pol = dict(PS)
    if not margin:
        pol["mac_tb_source_w"] /= 1 - PS["headroom"]
    if filling:
        pol["overhead_w"] += STORE_W
    loads = {k: v for k, v in POWER_W.items() if k in want or k in ALWAYS}
    if lte_2g and LTE in loads:
        loads[LTE] = PS["lte_2g_peak_w"]
    p = plan(charger_w, pol, loads)
    return frozenset(set(loads) - set(p["shed"])), p["mac_contract"]


class Dock:
    def __init__(self, sequenced=True, interlock=True, lte_2g=False):
        self.sequenced, self.interlock = sequenced, interlock     # False: act at once / no transmit lock, to show what they are for
        self.lte_2g = lte_2g              # True if the modem may fall back to 2G: reserve its bursts
        self.on = set()                   # closed load switches
        self.offer = None                 # contract offered to the Mac: (V, A)
        self.charger = None
        self.fan = 0.2
        self.integ = 0.0
        self.hot = set()
        self.settle = 0
        self.wait = 0
        self.tx_ok = set()
        self.filling = False              # the store's charger runs

    def step(self, charger_w, mac_accepted, want, plate_c, tx_requests, hackrf_exposed, store_v=STORE_FULL):
        """charger_w: 0 if none. mac_accepted: contract the Mac now obeys. want: boards the user wants.
        store_v: voltage of the hold-up store, which feeds the sled by itself while the Mac's port turns round.
        Returns (switches on, offered contract, fan duty, transmitters allowed)."""
        # a vanished charger is handled first, in this same tick: the store should not carry the big loads for long
        if charger_w != self.charger:
            if charger_w == 0 or (self.charger and charger_w < self.charger):
                keep, _ = target(charger_w, frozenset(want - self.hot), self.sequenced, self.lte_2g)
                self.on &= keep
                self.offer = None
            self.charger, self.settle = charger_w, 40       # 200 ms before growing again
            self.filling = bool(charger_w) and store_v < STORE_FULL - 0.3
        if store_v >= STORE_FULL - 0.02:
            self.filling = False
        # heat: the KrakenSDR goes first and comes back only once the plate has cooled
        if plate_c > T_SHED:
            left = [b for b in PS["shed_order"] if b in self.on]
            if left and self.wait == 0:
                self.hot.add(left[0])
                self.wait = 6000          # give the plate 30 s to react before shedding the next board
        elif plate_c < T_BACK:
            self.hot.clear()
        self.wait = max(0, self.wait - 1)
        goal, contract = target(charger_w, frozenset(want - self.hot), self.sequenced, self.lte_2g, self.filling)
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
        self.fan = min(1.0 if charger_w else PS["fan_battery"], max(0.2, 0.08 * e + self.integ))
        exposed = self.interlock and hackrf_exposed and VICTIMS & self.on
        self.tx_ok = set() if exposed else {t for t in tx_requests if t in self.on}
        return self.on, self.offer, self.fan, self.tx_ok
