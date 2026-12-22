"""Reference control logic for the dock board, written as it would run on its microcontroller.

The repository has no firmware: this is a proposal, tested by s06_software.py against a
model of the charger, the Mac, the boards and the plate. One call to step() per 5 ms tick.
Policy (budget, contracts, shed order) comes from scripts/power_plan.py."""
from functools import lru_cache

from params import C, P
from power_plan import plan

PS = C.POWER
KRAKEN = PS["shed_order"][0]
LTE = "LTE + GNSS modem (est., LTE active)"
GSM_PEAK_W = P["lte_burst_a"] * 3.8 / P["lte_conv_eff"]      # drawn for 0.6 ms at a time while it transmits in 2G
ALWAYS = "Dock board (TB controller, 2x xHCI, hub)", "Blower (PWM)"
VICTIMS = {"HackRF (RX)"}                 # receivers a neighbour's transmitter can destroy
TX_RISK = {"Flipper Zero", "LoRa node (RX)", LTE}
T_FAN, T_SHED, T_BACK = 40.0, 62.0, 52.0  # C at the plate: fan target, shed, allow again


@lru_cache(maxsize=None)
def target(charger_w, want, margin=True, gsm=False):
    """power_plan's answer, with the same headroom on the Mac's 15 W port as on a charger
    (power_plan.py itself leaves none there, so a start-up surge would overdraw the port). gsm: budget the modem at its 2G burst peak."""
    pol = dict(PS, mac_tb_source_w=PS["mac_tb_source_w"] * (1 - PS["headroom"])) if margin else PS
    loads = {k: v for k, v in C.POWER_W.items() if k in want or k in ALWAYS}
    if gsm and LTE in loads:
        loads[LTE] = GSM_PEAK_W
    p = plan(charger_w, pol, loads)
    return frozenset(set(loads) - set(p["shed"])), p["mac_contract"]


class Dock:
    def __init__(self, sequenced=True, interlock=True, gsm=False):
        self.sequenced, self.interlock = sequenced, interlock     # False: act at once, as the README words it
        self.gsm = gsm                    # True if the modem may fall back to 2G: reserve its bursts
        self.on = set()                   # closed load switches
        self.offer = None                 # contract offered to the Mac: (V, A)
        self.pending = None               # contract we are waiting for the Mac to accept
        self.charger = None
        self.fan = 0.2
        self.integ = 0.0
        self.hot = set()
        self.settle = 0
        self.wait = 0
        self.tx_ok = set()

    def step(self, charger_w, mac_accepted, want, plate_c, tx_requests, hackrf_exposed):
        """charger_w: 0 if none. mac_accepted: contract the Mac now obeys. want: boards the user wants.
        Returns (switches on, offered contract, fan duty, transmitters allowed)."""
        # a vanished charger is handled first, in this same tick: hold-up is only a few ms
        if charger_w != self.charger:
            if charger_w == 0 or (self.charger and charger_w < self.charger):
                keep, _ = target(charger_w, frozenset(want - self.hot), self.sequenced, self.gsm)
                self.on &= keep
                self.offer = None
            self.charger, self.pending, self.settle = charger_w, None, 40       # 200 ms before growing again
        # heat: the KrakenSDR goes first and comes back only once the plate has cooled
        if plate_c > T_SHED:
            left = [b for b in PS["shed_order"] if b in self.on]
            if left and self.wait == 0:
                self.hot.add(left[0])
                self.wait = 6000          # give the plate 30 s to react before shedding the next board
        elif plate_c < T_BACK:
            self.hot.clear()
        self.wait = max(0, self.wait - 1)
        goal, contract = target(charger_w, frozenset(want - self.hot), self.sequenced, self.gsm)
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
                self.on.add(min(new, key=lambda b: (C.POWER_W[b], b)))       # ... then add one board at a time
                self.settle = 40                      # 200 ms: soft start and enumeration are over
            elif not new and contract != self.offer:
                self.offer = contract
        # fan: PI on the plate temperature
        e = plate_c - T_FAN
        self.integ = min(1.0, max(0.0, self.integ + e * 5e-3 / 60))
        self.fan = min(1.0, max(0.2, 0.08 * e + self.integ))
        exposed = self.interlock and hackrf_exposed and VICTIMS & self.on
        self.tx_ok = set() if exposed else {t for t in tx_requests if t in self.on}
        return self.on, self.offer, self.fan, self.tx_ok
