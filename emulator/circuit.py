"""The dock board and the hub around the microcontroller: chargers, the Mac's two ports, converters, gates, load switches,
fast shut-off, temperatures and blowers.

The dock is wired from hardware/dock/build_schematic.py: which pin drives which gate, every pull-up, every divider. Change
the diagram and this board changes with it. Everything beyond the dock's connectors is whole.py: the other boards' diagrams,
joined through the cables. The three USB PD controllers answer on I2C like TI's (SLVUCR7); their behaviour towards a charger or a Mac is a model."""
import math
import random
import re
import sys

from .mcu import FW, Mcu
from .whole import Whole

ROOT = FW.parents[1]
sys.path[:0] = [str(q) for q in (ROOT / "scripts", ROOT / "hardware/dock", FW) if str(q) not in sys.path]
import build_schematic as S  # noqa: E402
import gen_config as G  # noqa: E402
from power_plan import FANS  # noqa: E402
from sled_config import POWER as PW, POWER_W, THERMAL  # noqa: E402

SHORT = {G.SHORT[n]: n for n in G.BOARDS}
KRAKEN, HACKRF, LINUX, LTE, WIFI = (SHORT[q] for q in ("KRAKENSDR", "HACKRF", "LINUX_COMPUTER", "LTE", "WI_FI_ADAPTER"))
CABLE = {SHORT[k]: v for k, v in dict(KRAKENSDR="KrakenSDR", HACKRF="HackRF", LINUX_COMPUTER="Linux", LTE="LTE modem", WI_FI_ADAPTER="Wi-Fi", AIRSPY_HF_DISCOVERY="Airspy HF+", PROXMARK3_RDV4="Proxmark3", TRUE_HEADING_UNIT="heading jack",
                                      FLIPPER_ZERO="Flipper Zero", LORA_NODE="LoRa", BLE_SNIFFER="BLE dongle", HACKRF_FRONT_END="front end").items()}          # board -> its name in the cable list
PDO_OF = {240: (48, 5), 140: (28, 5), 100: (20, 5), 65: (20, 3.25), 45: (20, 2.25), 15: (5, 3)}          # best contract of each charger
UNIT = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3, "k": 1e3, "M": 1e6, "": 1.0}


def ohms(text):
    m = re.match(r"(\d+)([kMm]?)(\d*)", text)
    return float(f"{m[1]}.{m[3] or 0}") * UNIT[m[2]] if m else None          # "4k7" and "270k"; TBD gives None


class Netlist:
    """The part of the diagram that decides levels: logic gates, comparator, switch, resistors, thermistors."""

    def __init__(self):
        parts = S.all_parts()
        self.mcu = {v: k for k, v in G.pins().items()}                         # (port, pin) -> net
        inputs = {"74LVC1G08": "12", "74LVC1G00": "12", "74LVC1G11": "136"}
        self.gates = [(q["kind"], [q["nets"][n] for n in inputs[q["kind"]]], q["nets"]["4"]) for q in parts if q["kind"] in inputs]
        self.comparators = [(q["nets"]["1"], q["nets"]["3"], q["nets"]["4"]) for q in parts if q["kind"] == "LMV331"]
        self.res = {}
        for q in parts:
            if q["kind"] in ("R", "NTC") and (r := ohms(q["value"].replace("10k NTC", "10k"))):
                a, b = q["nets"]["1"], q["nets"]["2"]
                for x, y in ((a, b), (b, a)):
                    self.res.setdefault(x, []).append((y, r, q["kind"] == "NTC"))
        self.switch = {q["nets"]["5"]: None for q in ()}
        # load switches and gates by the net that enables them
        self.load_switch = {q["nets"]["6"]: q["nets"]["1"] for q in parts if q["kind"] == "TPS25947"}              # output -> enable
        # a capacitor on such a net holds it up while the microcontroller restarts and lets go of it: net -> the pin's net, and the seconds in which it falls to a third
        farads = {q["nets"]["1"]: float(m[1]) * {"n": 1e-9, "u": 1e-6}[m[2]] for q in parts if q["kind"] == "C" and q["nets"]["2"] == "GND" and (m := re.match(r"(\d+)([nu]) ", q["value"]))}
        self.hold = {}
        for en in self.load_switch.values():
            if en in farads:
                pin, series = next(((y, r) for y, r, _ in self.res[en] if y != "GND"), (en, 0.0))
                self.hold[en] = pin, farads[en] * next((r for y, r, _ in self.res[en] if y == "GND"), series + next((r for y, r, _ in self.res[pin] if y == "GND"), 0.0))
        self.power_gate = {q["nets"]["1"]: q["nets"]["7"] for q in parts if q["kind"] == "LTC4364IDE"}             # output -> enable
        self.gate_of = {(tag := q["nets"]["6"].split("_")[0]): q["nets"]["7"] for q in parts if q["kind"] == "LTC4364IDE"}
        self.pull_down = [(q["nets"]["1"], q["nets"]["3"]) for q in parts if q["kind"] == "2N7002K"]      # (gate, drain), source on ground
        # Mac converter: output from its feedback divider and the voltage on DTRK
        top = next(r for y, r, _ in self.res["CM_FB"] if y != "GND")
        bottom = next(r for y, r, _ in self.res["CM_FB"] if y == "GND")
        self.v5 = 1.0 + next(r for y, r, _ in self.res["C5_FB"] if y != "GND") / next(r for y, r, _ in self.res["C5_FB"] if y == "GND")
        self.vmac_full = 1.0 * (1 + top / bottom)
        self.conv_en = next(q["nets"]["4"] for q in parts if q["kind"] == "LM5177" and q["nets"].get("20", "").startswith("CM"))
        mux = {q["nets"]["3"]: q["nets"] for q in parts if q["kind"] == "FSUSB42MUX"}
        self.mux_sel, self.mux_off = mux["USB_KRAKEN_P"]["2"], mux["USB_KRAKEN_P"]["10"]
        self.hackrf_sel = mux["USB_HACKRF_P"]["2"]
        by = S.defaultdict(list)
        for q in parts:
            by[q["kind"]].append(q)
        # most volts at the Mac's charging port for each contract, from the MOSFETs and resistors at its gate's FB
        self.clamp = {v: S.clamp_volts(by, (net,)) for v, (net, _) in S.STEPS.items()} | {5: S.clamp_volts(by, ())}
        self.barriers = {q["nets"]["D"].split("_")[0] for q in by["PMOS"]}


class I2CDevice:
    def __init__(self, alive=lambda: True):
        self.alive = alive
        self.first, self.reg = True, 0

    def start(self, read):
        self.first = not read
        self.buf, self.at = bytearray(), 0
        if read:
            self.answer = bytes(self.get(self.reg))
        return self.alive()

    def write(self, b):
        if self.first:
            self.reg, self.first = b, False
        else:
            self.buf.append(b)
        return True

    def read(self):
        v = self.answer[self.at] if self.at < len(self.answer) else 0xFF
        self.at += 1
        return v

    def stop(self):
        if getattr(self, "buf", None):
            self.put(self.reg, bytes(self.buf))
            self.buf = bytearray()


class Expander(I2CDevice):
    """TCA9535 (two ports) or TCA9534 (one): outputs float until they are configured."""

    def __init__(self, ports, alive, changed):
        super().__init__(alive)
        self.n, self.changed = ports, changed
        self.lost()

    def lost(self):
        self.out, self.conf = [0xFF] * self.n, [0xFF] * self.n

    def _where(self, reg):
        kind, port = divmod(reg, self.n)
        return kind, port

    def get(self, reg):
        kind, port = self._where(reg)
        return [[0xFF], [self.out[port]], [0], [self.conf[port]]][kind]

    def put(self, reg, data):
        kind, port = self._where(reg)
        for k, b in enumerate(data):
            q = [None, self.out, None, self.conf][kind]
            if q is not None:
                q[(port + k) % self.n] = b
        self.changed()

    def pin(self, i):
        """1 or 0 if driven; a load switch's pull-down makes a floating pin 0."""
        p, b = divmod(i, 8)
        return self.out[p] >> b & 1 if not self.conf[p] >> b & 1 else 0


class FanChip(I2CDevice):
    """EMC2303: three drives, three speed counters, full speed when its watchdog hears nothing for 4 s."""

    def __init__(self, alive, clock):
        super().__init__(alive)
        self.clock = clock
        self.lost()

    def lost(self):
        self.r = {0x20: 0x00, 0x30: 0xFF, 0x40: 0xFF, 0x50: 0xFF}
        self.heard = self.clock()

    def get(self, reg):
        return [{0xFD: 0x35, 0xFE: 0x5D}.get(reg, self.r.get(reg, 0))]

    def put(self, reg, data):
        self.r[reg] = data[0]
        self.heard = self.clock()

    def drive(self, i):
        if self.r[0x20] & 0x20 and self.clock() - self.heard > 4.0:
            return 1.0
        return self.r[0x30 + 0x10 * i] / 255


class PD(I2CDevice):
    """TPS26750 as the firmware sees them: power status, active contract, source offers, commands."""

    def __init__(self, alive):
        super().__init__(alive)
        self.lost()

    def lost(self):
        self.there, self.sink, self.current, self.pdo, self.caps, self.cmd, self.place = False, True, 0, None, [], [], 0        # place: of the contract in our list of offers, 7 is the first of the extended range
        self.host = False                                      # we are the USB host at this port

    def get(self, reg):
        if reg == 0x3F:
            v = (self.there | self.sink << 1 | (3 if self.pdo else self.current) << 2) if self.there else 0
            return [2, v & 255, v >> 8]
        if reg == 0x1A:
            return [5, self.there | self.host << 6, 0, 0, 0, 0]
        if reg == 0x34:
            w = round(self.pdo[0] / .05) << 10 | round(self.pdo[1] / .01) if self.pdo else 0
            return [6, *w.to_bytes(4, "little"), 0, 0]
        if reg == 0x08:
            return [4, 0, 0, 0, 0]
        raise ValueError(f"PD register {reg:#x} is not modelled")

    def put(self, reg, data):
        n, d = data[0], data[1:]
        if n != len(d):
            raise ValueError("PD controller: byte count and bytes differ")
        if reg == 0x32:
            spr, epr = d[0] & 7, d[0] >> 3 & 7
            word = lambda k: int.from_bytes(d[3 + 4 * k:7 + 4 * k], "little")
            self.caps = [((w >> 10 & 0x3FF) * .05, (w & 0x3FF) * .01, k) for k in [*range(spr), *range(7, 7 + epr)] for w in [word(k)]]
        elif reg == 0x08:
            self.cmd.append(d.decode())
        else:
            raise ValueError(f"PD register {reg:#x} written, not modelled")


class Board:
    """step(dt) moves everything on by one 5 ms tick. on_power(name, bool) is told when a board gets or loses its 5 V."""

    TICK = 5e-3

    def __init__(self, seed=1, heat=1.0, whole=None):
        self.rng = random.Random(seed)
        self.n = Netlist()
        self.whole = whole or Whole()                          # the seven other boards and all cables
        self.joined_key = self.joined_for = self.joined = self.seen = None
        self.looks = {}
        self.t, self.heat = 0.0, heat                          # heat: how many times faster than life the plate warms
        self.on_power = lambda name, on: None
        self.on_net = lambda net, level: None
        self.log = lambda text: None
        # what a user or a fault can change
        self.charger, self.mac_ports, self.silent = 0, [15.0, 15.0], False
        self.mac_there, self.room = True, 25.0
        self.fan_broken, self.sensor_broken, self.extra_heat = [False] * 3, {}, 0.0
        self.refusals = 2                                      # how often the Mac says no before it becomes the USB host
        self.broken = set()                                    # MOSFETs that conduct for ever: GB1, GD1 (a gate's own pair), GB2, GD2 (second barrier), GS1 (the one that feeds the Mac)
        self.wrong_step = None                                 # volts: the step that the PD controller sets whatever the contract says
        self.too_hot = self.five_bad = False                   # what pulls POWER_OK low
        self.mac_max = {"VMACC": 0.0, "VMACD": 0.0}            # most that each port had, as a share of what the Mac had agreed to
        # electrical state
        self.v = {"GND": 0.0, "+3V3": 0.0, "+5V2": 0.0, "VCHG": 0.0, "VSYS": 0.0, "VMAC": 0.0, "VMACC": 0.0, "VMACD": 0.0, "GB_SRC": 0.0, "GD_SRC": 0.0, "GS_SRC": 0.0}
        self.driven, self.fast_t = {}, 0.0
        self.let_go = {}                                       # net with a capacitor -> its volts when the pin let go of it, and when
        self.powered, self.since = set(), {}
        self.plate, self.fan = 25.0, [0.0] * 3
        self.mac_w, self.mac_todo, self.role_at = 0.0, None, 0.0
        self.chg_at = None
        self.draw = self.limit = 0.0
        self.peak = 0.0                                        # most the present source was asked for, share of its rating
        self.events = []
        self.min_vsys = 99.0
        self.step_to, self.step_at, self.clamp_at = 5.0, 0.0, self.n.clamp[5]
        up = lambda: self.v["+3V3"] > 3
        self.pd = {"CHG": PD(up), "MCC": PD(up), "MCD": PD(up)}
        self.hub_on = False
        answers = lambda which: lambda: G.HUB[which] in self.look()[1]
        self.expander = Expander(2, answers("expander"), self.settle)
        self.fans = FanChip(answers("fans"), lambda: self.t)
        self.front = Expander(1, answers("front_end"), self.settle)
        self.mcu = Mcu(self.pin_volts, self.settle)
        self.mcu.i2c["I2C1"].bus = {G.PD[k]: q for k, q in self.pd.items()}
        self.mcu.i2c["I2C2"].bus = {G.HUB["expander"]: self.expander, G.HUB["fans"]: self.fans, G.HUB["front_end"]: self.front}
        self.extra_w = {}                                      # name -> watts a board draws above its budget (a modem's burst)

    # ---------------------------------------------------------------- levels from the netlist
    def level(self, net):
        """Volts on a net: a rail, a driven net, or what the resistors on it make of their other ends."""
        if net in self.v:
            return self.v[net]
        if net in self.driven:
            return self.driven[net]
        g = s = 0.0
        for other, r, ntc in self.n.res.get(net, ()):
            x = self.v.get(other, self.driven.get(other))
            if x is None:
                continue
            if ntc:
                c = self.sensor_broken.get(net, self.plate + (1.0 if net == "NTC_FRONT" else -1.0))
                if c is None:
                    continue                                    # the sensor has come off
                r = G.NTC_R25 * math.exp(G.NTC_B * (1 / (c + 273.15) - 1 / 298.15))
            g, s = g + 1 / r, s + x / r
        return s / g if g else 0.0

    def pin_volts(self, port, pin):
        return self.level(self.n.mcu.get((port, pin), "GND"))

    def settle(self):
        """Work out every logic net, then switch what they switch."""
        hi = self.v["+3V3"]
        d = {}
        for (port, pin), net in self.n.mcu.items():
            x = self.mcu.drive(port, pin)
            if x is not None:
                d[net] = hi * x
        for net, (pin, tau) in self.n.hold.items():
            if pin in d:
                self.let_go[net] = (d[pin], None)
            elif net in self.let_go:
                volts, at = self.let_go[net]
                at = self.t if at is None else at
                self.let_go[net] = (volts, at)
                d[net] = volts * math.exp((at - self.t) / tau)
        ref = self.mcu.dac()
        if ref is not None:
            d["SHED_REF"] = ref
        d["MAC_VSET"] = hi * self.mcu.pwm()
        if self.silent:
            d["SILENCE_N"] = 0.0
        for volts, (net, _) in S.STEPS.items():
            d[net] = hi * (volts == (self.wrong_step or self.step_to))
        self.driven = d
        if self.too_hot or self.five_bad or self.v["+5V2"] < 4.6:
            d["POWER_OK"] = 0.0
        if self.v["VSYS"] > 11 and any(f"{t}2" in self.broken for t in self.n.barriers):
            d["GATE_FLT_N"] = 0.0
        for plus, minus, o in self.n.comparators:
            if self.level(plus) < self.level(minus):
                d[o] = 0.0
        for _ in range(3):
            for kind, ins, o in self.n.gates:
                y = all(self.level(q) > 1.65 for q in ins)
                d[o] = hi * (y if kind != "74LVC1G00" else not y)
        self._between()
        self._loads()
        self.mcu.watch()

    def gate_en(self, tag):
        """Enable pin of a power gate: through its series resistor, unless a transistor on it pulls it low."""
        net = self.n.gate_of[tag]
        return False if any(self.high(g) for g, drain in self.n.pull_down if drain == net) else self.high_or_on(net)

    def high(self, net):
        return self.level(net) > 1.0

    def _between(self):
        """Volts between the two MOSFETs of the three gates that touch the Mac's ports."""
        for tag, port in (("GB", "VMACC"), ("GD", "VMACD")):
            stuck = f"{tag}1" in self.broken and (self.v["VSYS"] < 8 or f"{tag}2" in self.broken)
            self.v[f"{tag}_SRC"] = max(self.v[port] if self.gate_en(tag) else 0.0, self.v["VSYS"] if stuck else 0.0)
        self.v["GS_SRC"] = self.v["VMAC"] if self.gate_en("GS") or "GS1" in self.broken else 0.0

    def _joined(self):
        """The other boards, hanging on the dock through their cables, as they stand now: volts of every node (whole.py works them out)."""
        now = (self.driven, self.v["+5V2"], self.v["+3V3"], self.v["VMACD"], self.v["VMACC"], *self.expander.out, *self.expander.conf, *self.front.out, *self.front.conf)
        if now == self.joined_for:
            return self.joined
        self.joined_for = now
        five = self.v["+5V2"] > 4.4
        rail = lambda net: self.v["+5V2"] if five and self.high(self.n.load_switch[net]) else 0.0
        given = {("dock", net): rail(net) for net in ("5V_KRAKEN", "5V_HACKRF", "5V_LINUX", "5V_HUB")}
        given |= {("dock", net): self.v[net] for net in ("+3V3", "+5V2", "VMACD", "VMACC")}
        given |= {("dock", net): 3.3 if self.level(net) > 1.65 else 0.0 for net in ("SHED_N", "SILENCE_N", self.n.mux_sel, self.n.mux_off, self.n.hackrf_sel, "USB_HUB_RUN")}
        pins = lambda e: tuple((e.out[k // 8] >> k % 8 & 1, not e.conf[k // 8] >> k % 8 & 1) for k in range(8 * e.n))
        key = (tuple(given.values()), pins(self.expander), pins(self.front))
        if key != self.joined_key:
            self.joined_key = key
            self.joined = self.whole.solve(given, {"usb_hub": key[1], "front_end": key[2]})
            self.seen = None
        return self.joined

    def look(self):
        """(USB tree, chips on the hub's I2C bus, way of the HackRF's antenna signal) now."""
        v = self._joined()
        if self.seen is None:
            if self.joined_key not in self.looks:
                self.looks[self.joined_key] = self.whole.usb_tree(v), self.whole.i2c(v), self.whole.radio(v)
            self.seen = self.looks[self.joined_key]
        return self.seen

    def _loads(self):
        five = self.v["+5V2"] > 4.4
        v, on = self._joined(), set()
        hub = self.whole.supply("USB hub", v) > 4.4
        if hub != self.hub_on:
            self.hub_on = hub
            self.expander.lost(), self.fans.lost()
            v = self._joined()
        for n, name in CABLE.items():
            if self.whole.supply(name, v) > 4.4:
                on.add(n)
        if five:
            on.add("Dock board (controllers, USB 2.0 hub)")
        if hub:
            on.add(FANS)
        for n in sorted(on - self.powered):
            self.since[n] = self.t
        gone, new = self.powered - on, on - self.powered
        self.powered = on
        for n in gone:
            if n == SHORT["HACKRF_FRONT_END"]:
                self.front.lost()
            self.on_power(n, False)
        for n in new:
            self.on_power(n, True)

    def usb_side(self, name):
        """Which computer a board's USB goes to: 'mac', 'linux' or None. The way is the circuit's; whether the Mac is the host at a port is the port's."""
        for host, _ in self.look()[0].get(CABLE[name], ()):
            if host.startswith("Linux"):
                return "linux"
            pd = self.pd["MCC" if "charging" in host else "MCD"]
            if pd.there and not pd.host:
                return "mac"
        return None

    @property
    def amplifier(self):
        return self.look()[2][1]

    @property
    def path(self):
        """The HackRF's way: 'straight', '1090', 'highpass', 'transmit' or None."""
        return self.look()[2][0]

    def _port_guard(self):
        """What the Mac's ports really get: no more than the clamp of the contract, and nothing from VSYS while one barrier of the two holds."""
        mcc = self.pd["MCC"]
        source = mcc.there and not mcc.sink and mcc.pdo
        agreed = mcc.pdo[0] if source else 5.0
        step = {0: 5, 1: 9, 2: 15, 3: 20, 7: 28}[mcc.place] if source else 5            # its outputs MCC_9V to MCC_EPR_EN know the place of the contract, not its voltage
        if self.wrong_step:
            step = self.wrong_step
        if self.step_to != step:
            self.step_to, self.step_at = step, self.t + .03
        if self.t >= self.step_at:
            self.clamp_at = self.n.clamp[step]
        if mcc.there and not mcc.sink:
            self.v["VMACC"] = min(self.v["VMACC"], self.clamp_at)
        for port, tag in (("VMACC", "GB"), ("VMACD", "GD")):
            if f"{tag}1" in self.broken and (tag not in self.n.barriers or f"{tag}2" in self.broken or self.v["VSYS"] < 8):
                self.v[port] = max(self.v[port], self.v["VSYS"])
        if self.t > self.step_at + .05:                        # a lower contract gives the source this long to come down
            self.mac_max["VMACC"] = max(self.mac_max["VMACC"], self.v["VMACC"] / agreed)
        self.mac_max["VMACD"] = max(self.mac_max["VMACD"], self.v["VMACD"] / 5)

    # ---------------------------------------------------------------- power
    def load_w(self):
        t = 0.0
        for n in self.powered:
            w = POWER_W[n] * (sum(f ** 3 for f in self.fan) / 3 if n == FANS else 1.0) + self.extra_w.get(n, 0.0)
            t += w * (1 + PW["surge"] if self.t - self.since.get(n, -9) < .2 and n != FANS else 1.0)
        return t * (1 + PW["ripple"] * math.sin(self.t * 74))

    def mac_conv(self):
        return self.v["VSYS"] > 4.5 and self.high(self.n.conv_en)

    def plug(self, watts):
        """A charger goes in (watts) or out (0). Pulling one is followed microsecond by microsecond."""
        old, self.charger = self.charger, watts
        chg = self.pd["CHG"]
        if old:
            self.log(f"{old} W charger pulled")
            chg.there, chg.pdo, self.chg_at = False, None, None
            self._fall()
        if watts:
            self.log(f"{watts} W charger plugged in")
            self.v["VCHG"] = 5.0
            chg.there, chg.sink, chg.current, chg.pdo = True, True, 2 if watts >= 15 else 0, None
            self.chg_at = self.t + self.rng.uniform(.25, .5)

    def back_sources(self):
        """The Mac's ports as sources: (volts, most amps) of each that may feed VSYS now."""
        out = []
        for port, tag, k in (("VMACD", "GD", 0), ("VMACC", "GB", 1)):
            pd = self.pd["MCD" if k == 0 else "MCC"]
            if pd.there and pd.sink and self.v[port] > 4.3 and self.gate_en(tag):
                out.append((self.v[port], min(self.mac_ports[k] / 5, PW["port_limit_a"])))
        return out

    def high_or_on(self, net):
        """LTC4364: a shutdown pin that nobody pulls low lets the gate run."""
        known = net in self.driven or any(o in self.driven or o in self.v for o, _, _ in self.n.res.get(net, ()))
        return self.level(net) > .5 if known else True

    def _fall(self):
        """The charger is gone: the input capacitors carry everything until the comparator has cut the big loads."""
        dt, t, cut_at = 2e-6, 0.0, None
        self.min_vsys = self.v["VSYS"]
        self.mac_cut_us = self.shed_us = None
        mac = self.mac_w / PW["eff_mac"] if self.mac_conv() else 0.0
        while t < 3e-3 and self.v["VSYS"] > 2.0:
            back = self.back_sources()
            p = self.load_w() / PW["eff_5v"] + mac + PW["overhead_w"]
            i = p / self.v["VSYS"]
            feed = sum(a for v, a in back if v > self.v["VSYS"])
            self.v["VSYS"] += (feed - i) * dt / PW["bulk_f"]
            if back:
                self.v["VSYS"] = min(self.v["VSYS"], max(max(v for v, _ in back), self.v["VSYS"] - 0))
            self.v["VCHG"] = min(self.v["VCHG"], self.v["VSYS"])
            self.min_vsys = min(self.min_vsys, self.v["VSYS"])
            low = self.level("SHED_REF") > self.level("VCHG_DIV") and self.high("SHED_ARM")
            if low and cut_at is None:
                cut_at = t + PW["shed_lag_s"]
            if cut_at is not None and t >= cut_at and self.mac_cut_us is None:
                self.settle()                                   # the comparator's output is through the gates: converter off at once
                self.mac_cut_us, self.shed_us, mac = t * 1e6, t * 1e6, 0.0
                self._mac_lost()
            t += dt
        self.v["VCHG"] = 0.0
        self.log(f"input capacitors fell to {self.min_vsys:.2f} V" + (f", big loads cut after {self.shed_us:.0f} us" if self.shed_us is not None else ", nothing was cut by wire"))
        if self.min_vsys < PW["vin_min"] and not self.back_sources():
            self._brownout()
        elif self.min_vsys < 3.5:                                # LM5177's own lowest input
            self._brownout()

    def _brownout(self):
        self.log("the 5.2 V rail collapsed: everything restarts")
        self.events.append((self.t, "brownout"))
        self.v.update({"+5V2": 0.0, "+3V3": 0.0, "VMAC": 0.0})
        self.mcu.power(False)
        self.settle()
        self.pd["CHG"].lost(), self.pd["MCC"].lost(), self.pd["MCD"].lost()
        self.role_at = self.t + 1.0

    def _mac_lost(self):
        """The sled stops feeding the Mac: its port turns round, which takes 0.15 to 1.3 s."""
        m = self.pd["MCC"]
        m.there, m.pdo, m.cmd = False, None, []
        self.v["VMACC"], self.mac_w, self.mac_todo = 0.0, 0.0, None
        self.role_at = self.t + self.rng.uniform(.15, PW["gap_s"])

    def step(self):
        self.t += self.TICK
        chg, mcc, mcd = (self.pd[k] for k in ("CHG", "MCC", "MCD"))
        # the charger's contract
        if self.chg_at and self.t >= self.chg_at and self.v["+3V3"] > 3:
            v, a = PDO_OF.get(self.charger) or (20, round(self.charger / 20, 2))
            chg.pdo, self.chg_at = (float(v), float(a)), None
            self.v["VCHG"] = float(v)
        # the data port always feeds the sled
        if self.mac_there and not mcd.there and self.t >= self.role_at:
            mcd.there, mcd.sink, mcd.pdo = True, True, (5.0, self.mac_ports[0] / 5) if self.mac_ports[0] >= 7.5 else None
            self.v["VMACD"] = 5.0
        elif not self.mac_there and (mcd.there or mcc.there):
            mcd.there = mcc.there = False
            self.v["VMACD"] = self.v["VMACC"] = self.mac_w = 0.0
        if mcd.there and mcd.pdo:
            mcd.pdo = (5.0, self.mac_ports[0] / 5)
        # the charging port turns round
        src = self.mac_conv() and self.high(self.n.gate_of["GS"])
        cmds, mcc.cmd = mcc.cmd, []
        if self.mac_there and not mcc.there and self.t >= self.role_at:
            if src:
                mcc.there, mcc.sink, mcc.pdo = True, False, None
                self.mac_todo = (self.t + self.rng.uniform(.05, .3), None)
            elif not self.mac_conv():
                mcc.there, mcc.sink, mcc.pdo = True, True, (5.0, self.mac_ports[1] / 5)
                self.v["VMACC"] = 5.0
        elif mcc.there and mcc.sink:
            mcc.pdo = (5.0, self.mac_ports[1] / 5)
            if "SWSr" in cmds and self.mac_conv():
                mcc.there, mcc.pdo, self.v["VMACC"] = False, None, 0.0
                self.role_at = self.t + .3
        elif mcc.there and not src:
            self._mac_lost()
        if mcc.there and not mcc.sink:
            if "SSrC" in cmds:
                self.mac_todo = (self.t + self.rng.uniform(.05, .3), None)
            if self.mac_todo and self.t >= self.mac_todo[0] and mcc.caps:
                best = max(mcc.caps, key=lambda c: (round(c[0] * c[1]), c[0]))        # the most power, and of equals the highest voltage
                mcc.pdo, mcc.place = best[:2], best[2]
                self.mac_w = min(mcc.pdo[0] * mcc.pdo[1], PW["mac_max_w"])
                self.mac_todo = None
        for q in (mcc, mcd):                                     # who is the USB host: at first whoever gives the power
            if not q.there:
                q.host, q.asked = False, 0
            elif q.there and not getattr(q, "was_there", False):
                q.host = not q.sink
            q.was_there = q.there
        if mcc.there and mcc.host and "SWUF" in cmds:
            mcc.asked += 1
            mcc.host = mcc.asked <= self.refusals
        self.v["VMAC"] = self.n.vmac_full * self.mcu.pwm() if self.mac_conv() else 0.0
        if mcc.there and not mcc.sink:
            self.v["VMACC"] = self.v["VMAC"] if src else 0.0
        self._port_guard()
        # where VSYS comes from, and whether that is enough
        back = self.back_sources()
        rail = self.load_w()
        if self.v["VCHG"] > 4.3 and self.high_or_on(self.n.gate_of["GC"]):
            self.v["VSYS"] = self.v["VCHG"]
            self.draw = PW["overhead_w"] + rail / PW["eff_5v"] + (self.mac_w / PW["eff_mac"] if self.mac_conv() else 0)
            self.limit = float(self.charger)
        elif back:
            self.v["VSYS"] = max(v for v, _ in back)
            self.draw = rail / PW["eff_backfeed"]
            self.limit = sum(min(5 * a, 15.0) for _, a in back)
        else:
            self.v["VSYS"] = self.draw = self.limit = 0.0
        over = self.draw / self.limit if self.limit else 0.0
        self.peak = max(self.peak, over)
        self.over_ticks = getattr(self, "over_ticks", 0) + 1 if over > 1.02 else 0
        if self.over_ticks > 4:                                  # a source that is overdrawn for 20 ms gives up
            self.events.append((self.t, f"source overdrawn: {self.draw:.1f} of {self.limit:.0f} W"))
            self.log(f"source overdrawn: {self.draw:.1f} W of {self.limit:.0f} W")
            self.over_ticks = 0
            self._brownout()
        run = self.v["VSYS"] > 4.2 and self.t >= self.role_at - (0 if self.v["+5V2"] == 0 else 9e9)
        self.v["+5V2"] = self.n.v5 if run else 0.0
        self.v["+3V3"] = 3.3 if run else 0.0
        if run != self.mcu.powered:
            self.mcu.power(run)
        self.settle()
        self.mcu.tick()
        # heat and air
        alive = self.hub_on
        for i in range(3):
            goal = self.fans.drive(i) if alive and not self.fan_broken[i] else 0.0
            self.fan[i] += (goal - self.fan[i]) * self.TICK / .7
        air = sum(self.fan) / 3
        heat = rail + rail * (1 / PW["eff_5v"] - 1) + self.mac_w * .03 + self.extra_heat
        self.plate += (heat - (THERMAL["plate_ua"] + 1.4 * air) * (self.plate - self.room)) / (900 / self.heat) * self.TICK
