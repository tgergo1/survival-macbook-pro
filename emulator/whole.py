"""All eight of the sled's own boards and the bought ones, joined contact by contact through their cables into one circuit.

    python -m emulator.whole            what hangs together, what gets which voltage, which computer sees which radio

The parts come from the programs that draw the diagrams (hardware/dock/build_schematic.py, hardware/boards/build_boards.py), the
cables from hardware/pinouts.csv. Nothing here knows what a signal is meant to do: a crossed cable, a missing pull-up or a wrong
gate changes what comes out. The running sled (circuit.py) asks this circuit which boards have power, which computer their USB
reaches, and which way the HackRF's antenna signal takes.

It works out the state that a circuit settles in: rails, resistors, logic, switches. No time, no currents."""
import csv
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(q) for q in (ROOT / "scripts", ROOT / "hardware/dock", ROOT / "hardware/boards") if str(q) not in sys.path]
import build_schematic as S  # noqa: E402

OWN = {"usb_hub": "USB hub", "modem": "LTE modem", "lora": "LoRa", "linux": "Linux", "front_end": "front end", "flipper": "Flipper Zero", "coils": "coils"}     # folder -> name in the cable list
BOUGHT = ("KrakenSDR", "HackRF", "Airspy HF+", "Proxmark3", "Wi-Fi", "BLE dongle", "heading jack")
UNIT = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3, "k": 1e3, "M": 1e6, "R": 1.0, "": 1.0}
AND, OR = (lambda *v: all(v)), (lambda *v: any(v))
GATES = {"74LVC1G08": ("12", AND), "74LVC1G00": ("12", lambda *v: not all(v)), "74LVC1G11": ("136", AND), "74LVC1G32": ("12", OR), "74LVC1G02": ("12", lambda *v: not any(v)), "74AHCT1G08": ("12", AND), "74LVC1G17": ("2", AND)}
# volts that each chip's supply pins may see, from its data sheet
SUPPLY = {"USB2517": (3.0, 3.6), "USB2514B": (3.0, 3.6), "TLV803S": (1.1, 6.0), "FSUSB42MUX": (3.0, 4.4), "TPS62933": (3.8, 30), "PCA9535PW": (2.3, 5.5), "TCA9534A": (2.3, 5.5), "TPS25221": (2.5, 5.5), "TPS2553": (2.5, 6.5),
          "EMC2303-1": (3.0, 3.6), "EG25-G": (3.3, 4.3), "AP2112K-3.3": (3.5, 6.0), "TLV1117LV33": (3.5, 5.5), "RAK4630": (2.0, 3.6), "PE42442": (2.3, 5.5), "TSS2-53LNB": (4.75, 5.25), "HMC849A": (3.0, 5.0), "ADL5904": (3.0, 5.25), "STM32WB55RG": (1.71, 3.6),
          "CC1101": (1.8, 3.6), "ST25R3916B": (2.4, 5.5), "TLV9002": (1.8, 5.5), "FT230XS": (3.0, 5.5), "74AHCT1G08": (4.5, 5.5), **{k: (1.65, 5.5) for k in ("74LVC1G08", "74LVC1G17", "74LVC1G32", "74LVC1G02")},
          ("FT230XS", "VCCIO"): (1.62, 3.63), ("RAK4630", "VBUS"): (4.35, 5.5), ("74LVC8T245", "VCCA"): (1.65, 5.5), ("74LVC8T245", "VCCB"): (1.65, 5.5)}


def value(text):
    """Ohms, farads or henries: "4k7", "100n 50V", "37k4", "1R5 0.5W"."""
    m = re.match(r"(\d+)(?:\.(\d+))?([pnumkMR]?)(\d*)", text)
    return float(f"{m[1]}.{m[2] or m[4] or 0}") * UNIT[m[3]]


def read_boards():
    """The parts of every board, and the names of all pins: kind -> number -> name. The drawing program is one module with one board in it at a time; it is given back as it was."""
    import build_boards as B
    out = []
    for name in B.ALL:
        out += [dict(p, board=name) for p in B.load(name)]
    return out, {k: {n: name for side in ("left", "right") for n, name, _ in s[side]} for k, s in S.SYM.items()}


def in_other_process():
    """read_boards() in a process of its own, so that the dock's diagram in this one stays loaded."""
    import json
    import subprocess
    r = subprocess.run([sys.executable, "-c", f"import sys,json; sys.path.insert(0,{str(ROOT)!r}); from emulator.whole import read_boards; json.dump(read_boards(), sys.stdout)"], capture_output=True, text=True, check=True, cwd=ROOT)
    return json.loads(r.stdout)


_CACHE = {}


def parts():
    if "parts" not in _CACHE:
        with open(ROOT / "hardware/pinouts.csv", newline="") as f:
            rows = [tuple(r.values()) for r in csv.DictReader(f)]
        others, names = in_other_process()
        _CACHE["parts"] = ([dict(p, board="dock") for p in S.all_parts()] + others, rows, names)
    ps, rows, names = _CACHE["parts"]
    return [dict(p, nets=dict(p["nets"])) for p in ps], list(rows), names


class Whole:
    """parts and cables may be changed before joining, to plant a fault: Whole(change=lambda parts, cables: ...)."""

    def __init__(self, change=None):
        ps, cables, self.pin_name = parts()
        if change:
            change(ps, cables)
        self.parts, self.faults = ps, []
        names = lambda p: self.pin_name.get(p["kind"], {})
        self.parent = {}
        for p in ps:
            for net in p["nets"].values():
                self.find((p["board"], net))
        # the cables, contact by contact
        self.contacts = 0
        plug = {}
        for p in ps:
            if p["kind"].startswith("FH34SRJ"):
                way, other = p["value"].split(" ", 1)
                plug[p["board"], way, other] = p
        folder = {v: k for k, v in OWN.items()} | {"Dock": "dock", "Hub": "usb_hub"}
        for _, cable, a, b, signal in cables:
            start, end = cable.split(" -> ")
            one = plug.get((folder[start], "to", end))
            two = plug.get((folder[end], "from", start)) if end in folder else None
            if one is None or (two is None and end in folder):
                self.faults.append(f"{cable}: no connector for it")
                continue
            here = (one["board"], one["nets"][a])
            there = (two["board"], two["nets"][b]) if two else (end, signal)
            self.join(here, there)
            self.contacts += 1
            if two is not None and int(b) + int(a) != len(two["nets"]):              # MP is one of its nets: contacts + 1
                self.faults.append(f"{cable}: contact {a} cannot meet contact {b}, the flex is never folded")
        # wires of the coils, soldered
        pads = {p["board"] + p["value"]: p for p in ps if p["kind"] == "PADS4"}
        for a, b in ((pads.get("coilsFlipper Zero board"), pads.get("flippercoil board")),):
            for n in a["nets"]:
                self.join(("coils", a["nets"][n]), ("flipper", b["nets"][n]))
        # one ground: every cable has some, and all boards are screwed to the same plate
        self.members = defaultdict(set)
        for q in list(self.parent):
            self.members[self.find(q)].add(q)
        self.gnd = self.find(("dock", "GND"))
        for root, m in self.members.items():
            ground = {q for q in m if q[1] == "GND"}
            if ground and ground != m:
                self.faults.append("ground is joined to " + ", ".join(f"{b} {n}" for b, n in sorted(m - ground)))
            rails = {self.volts_of(n) for _, n in m if self.volts_of(n)}
            if len(rails) > 1:
                self.faults.append("rails joined: " + ", ".join(f"{b} {n}" for b, n in sorted(m) if self.volts_of(n)))
            if rails and any(not self.volts_of(n) for _, n in m):
                self.faults.append("a rail meets a signal: " + ", ".join(f"{b} {n}" for b, n in sorted(m)))
        for p in ps:
            p["at"] = {pin: self.find((p["board"], net)) for pin, net in p["nets"].items()}
            p["by"] = defaultdict(list)
            for pin, node in p["at"].items():
                p["by"][names(p).get(pin, pin)].append(node)
        self.kinds = defaultdict(list)
        for p in ps:
            self.kinds[p["kind"]].append(p)
        self.res = defaultdict(list)
        for p in self.kinds["R"] + self.kinds["L"]:
            a, b = p["at"]["1"], p["at"]["2"]
            r = value(p["value"]) if p["kind"] == "R" else .05
            self.res[a].append((b, max(r, .01)))
            self.res[b].append((a, max(r, .01)))
        self.memo = {}

    @staticmethod
    def volts_of(net):
        return 5 if re.match(r"\+?5V", net) and not re.search(r"_(ILM|SS|TMR)$|MON", net) else 3 if net == "+3V3" else 0

    def find(self, q):
        self.parent.setdefault(q, q)
        while self.parent[q] != q:
            self.parent[q] = self.parent[self.parent[q]]
            q = self.parent[q]
        return q

    def join(self, a, b):
        a, b = self.find(a), self.find(b)
        if a != b:
            self.parent[b] = a

    def node(self, board, net):
        return self.find((board, net))

    def one(self, board, kind):
        return next(p for p in self.parts if p["board"] == board and p["kind"] == kind)

    # ---------------------------------------------------------------- the settled state
    def solve(self, given, registers=None):
        """given: (board, net) -> volts, what drives the circuit from outside (the dock's rails and lines). registers: board of a port
        expander -> [(level, is output)] per pin. Returns volts per node."""
        registers = registers or {}
        key = (tuple(sorted(given.items())), tuple(sorted((k, tuple(q)) for k, q in registers.items())))
        if key in self.memo:
            return self.memo[key]
        v = {self.gnd: 0.0} | {self.node(*q): x for q, x in given.items()}
        fixed = set(v)
        v3 = lambda p, name: max((v.get(n, 0.0) for n in p["by"][name]), default=0.0)
        own = [p for p in self.parts if p["board"] != "dock"]
        regs = [p for p in own if p["kind"] in ("AP2112K-3.3", "TLV1117LV33", "TPS62933", "TPS2553", "TPS25221", "EG25-G", "FT230XS", "ADL5904", "ST25R3916B") or p["kind"].startswith("DF40")]
        logic = [p for p in own if p["kind"] in GATES or p["kind"] in ("PCA9535PW", "TCA9534A", "TLV803S")]
        for _ in range(20):
            was = dict(v)
            put = {}
            for p in regs:
                k = p["kind"]
                if k in ("AP2112K-3.3", "TLV1117LV33"):
                    vin = v3(p, "VIN" if k[0] == "A" else "IN")
                    put[p["by"]["VOUT" if k[0] == "A" else "OUT"][0]] = 3.3 if vin > 3.5 and (k[0] == "T" or v3(p, "EN") > 1.5) else 0.0
                elif k == "TPS62933":
                    out = next(b for b, r in self.res[p["by"]["SW"][0]] if r < 1)
                    fb = p["by"]["FB"][0]
                    top = next(r for b, r in self.res[fb] if b != self.gnd)
                    low = next(r for b, r in self.res[fb] if b == self.gnd)
                    put[out] = .8 * (1 + top / low) if v3(p, "VIN") > 3.8 and v3(p, "EN") > 1.2 else 0.0
                elif k in ("TPS2553", "TPS25221"):
                    put[p["by"]["OUT"][0]] = v3(p, "IN") if v3(p, "IN") > 2.5 and v3(p, "EN") > (1.1 if k == "TPS2553" else 1.4) else 0.0
                elif k == "EG25-G":
                    put[p["by"]["VDD_EXT"][0]] = put[p["by"]["USIM_VDD"][0]] = 1.8 if v3(p, "VBAT_BB") > 3.3 and v3(p, "PWRKEY") < .5 else 0.0
                elif k == "FT230XS":
                    put[p["by"]["3V3OUT"][0]] = 3.3 if v3(p, "VCC") > 4 else 0.0
                elif k == "ST25R3916B":
                    put[p["by"]["VDD_RF"][0]] = v3(p, "VDD")
                elif k == "ADL5904":                          # its latch at rest: nothing too strong has come
                    put[p["by"]["Q"][0]] = 0.0
                elif k.startswith("DF40") and p["by"].get("3V3_OUT"):
                    put[p["by"]["3V3_OUT"][0]] = 3.3 if v3(p, "5V") > 4.7 else 0.0
            for p in logic:
                k = p["kind"]
                if k in GATES:
                    ins, f = GATES[k]
                    vcc = v3(p, "VCC")
                    put[p["at"]["4"]] = vcc * bool(f(*[v.get(p["at"][q], 0.0) > (1.5 if k == "74AHCT1G08" else vcc / 2) for q in ins])) if vcc > 1.6 else 0.0
                elif k in ("PCA9535PW", "TCA9534A") and v3(p, "VCC") > 2.3:
                    pins = [f"P{q // 8}{q % 8}" for q in range(16)] if k == "PCA9535PW" else [f"P{q}" for q in range(8)]
                    for name, (level, output) in zip(pins, registers.get(p["board"], ())):
                        if output and p["by"].get(name):
                            put[p["by"][name][0]] = v3(p, "VCC") * level
                elif k == "TLV803S" and v3(p, "VDD") < 2.93:
                    put[p["by"]["~{RESET}"][0]] = 0.0
            for n, x in put.items():
                if n not in fixed:
                    v[n] = x
            v = self.passive({n: x for n, x in v.items() if n in fixed or n in put})
            if v.keys() == was.keys() and all(abs(v[n] - was[n]) < 2e-3 for n in v):
                break
        else:
            raise RuntimeError("the circuit does not come to rest: " + ", ".join(f"{b} {q}" for n in v if abs(v[n] - was.get(n, -9)) > 2e-3 for b, q in self.members[n]))
        if len(self.memo) > 4000:
            self.memo.clear()
        self.memo[key] = v
        return v

    def passive(self, known):
        """The voltages that resistors and coils give to every node that hangs on a known one through them."""
        todo, free = list(known), []
        seen = set(known)
        while todo:
            for m, _ in self.res.get(todo.pop(), ()):
                if m not in seen:
                    seen.add(m), todo.append(m), free.append(m)
        at = {n: i for i, n in enumerate(free)}
        a, b = np.zeros((len(free), len(free))), np.zeros(len(free))
        for n, i in at.items():
            for m, r in self.res[n]:
                a[i, i] += 1 / r
                if m in at:
                    a[i, at[m]] -= 1 / r
                else:
                    b[i] += known[m] / r
        return known | dict(zip(free, map(float, np.linalg.solve(a, b))))

    def supply(self, name, v):
        """Volts at the 5 V contacts of a board, own or bought."""
        if name in BOUGHT:
            return v.get(self.node(name, "5V"), 0.0)
        return v.get(self.node({q: k for k, q in OWN.items()}[name], "5V"), 0.0)

    def supplies(self, v):
        """Every supply pin of every chip that is powered: (board, part, pin, volts, low, high)."""
        for p in self.parts:
            if p["board"] == "dock":
                continue
            for name in set(p["by"]):
                lim = SUPPLY.get((p["kind"], name)) or (SUPPLY.get(p["kind"]) if re.match(r"V(DD|CC|BAT|IN|POS)|IN$|V\+$|DVDD|AVDD|DGUARD", name) and not re.search(r"EXT|18|PLL$|VDD_(A|D|AM|RF)$|BUS|VIN-", name) else None)
                if lim:
                    yield p["board"], p["ref"], f"{p['kind']} {name}", max(v.get(n, 0.0) for n in p["by"][name]), *lim

    # ---------------------------------------------------------------- USB: follow D+ and D- through everything
    def usb_links(self, v):
        """Pairs of nodes that a USB signal passes between now, and (from a hub's upper side) the way down: node -> [(node, note)]."""
        out = defaultdict(list)
        both = lambda a, b, note: (out[a].append((b, note)), out[b].append((a, note)))
        lv = lambda n: v.get(n, 0.0)
        for p in self.parts:
            k, by = p["kind"], p["by"]
            if k == "TPD4S480" and "15" in p["at"]:
                both(p["at"]["1"], p["at"]["15"], None), both(p["at"]["2"], p["at"]["14"], None)
            elif k == "R" and value(p["value"]) <= 33:
                both(p["at"]["1"], p["at"]["2"], None)
            elif k == "FSUSB42MUX" and lv(by["VCC"][0]) > 2.9 and lv(p["at"]["10"]) < .8:
                way = "HSD2" if lv(p["at"]["2"]) > 1.6 else "HSD1"
                both(by["D+"][0], by[way + "+"][0], None), both(by["D-"][0], by[way + "-"][0], None)
            elif k in ("USB2514B", "USB2517"):
                up = ("USBDP_UP", "USBDM_UP") if k == "USB2514B" else ("USBUP_DP", "USBUP_DM")
                if min(lv(n) for name in ("VDD33", "VDDA33") for n in by[name]) > 2.9 and lv(by["RESET_N"][0]) > 1.6 and lv(by["VBUS_DET"][0]) > 1.6:
                    for q in range(1, 8):
                        for u, d in zip(up, (f"DN{q}_DP", f"DN{q}_DM") if k == "USB2517" else (f"USBDP_DN{q}", f"USBDM_DN{q}")):
                            if by.get(d) and by.get(u):
                                out[by[u][0]].append((by[d][0], f"{p['board']} {p['ref']} port {q}"))
        return out

    def usb_ends(self):
        """D+ and D- of everything that is a USB device: name -> (node, node)."""
        ends = {n: (self.node(n, q + "_P"), self.node(n, q + "_N")) for n, q in (("KrakenSDR", "USB_KRAKEN"), ("HackRF", "USB_HACKRF"), ("Airspy HF+", "USB_AIRSPY"), ("Proxmark3", "USB_PM3"), ("Wi-Fi", "USB_WIFI"), ("BLE dongle", "USB_BLE"))}
        pin = lambda b, k, plus, minus: (self.one(b, k)["by"][plus][0], self.one(b, k)["by"][minus][0])
        ends |= {"dock serial line": pin("dock", "FT230XS", "USBDP", "USBDM"), "LTE modem": pin("modem", "EG25-G", "USB_DP", "USB_DM"), "LTE modem serial line": pin("modem", "FT230XS", "USBDP", "USBDM"),
                 "LoRa": pin("lora", "RAK4630", "USB+", "USB-"), "Flipper Zero": pin("flipper", "STM32WB55RG", "PA12/USB_DP", "PA11/USB_DM"),
                 "Linux": pin("linux", "DF40-100-2", "USB2_P", "USB2_N")}
        return ends

    def usb_tree(self, v):
        """device -> [(host, hubs on the way)]. Hosts: the Mac at its charging port, the Mac at its data port, Linux. A device whose
        D+ and D- are crossed or go to different places is not found."""
        links = self.usb_links(v)
        port = {p["value"]: p for p in self.kinds["USB_C"]}
        c, d = next(p for k, p in port.items() if "HackRF" in k), next(p for k, p in port.items() if "data" in k)
        cm5 = self.one("linux", "DF40-100-2")["by"]
        hosts = {"Mac, charging port": (c["at"]["A6"], c["at"]["A7"]), "Mac, data port": (d["at"]["A6"], d["at"]["A7"]),
                 "Linux, USB 0": (cm5["USB3-0_DP"][0], cm5["USB3-0_DM"][0]), "Linux, USB 1": (cm5["USB3-1_DP"][0], cm5["USB3-1_DM"][0])}

        def reach(start):
            seen, todo = {start: ()}, [start]
            while todo:
                n = todo.pop()
                for m, note in links.get(n, ()):
                    if m not in seen:
                        seen[m] = seen[n] + ((note,) if note else ())
                        todo.append(m)
            return seen
        tree = defaultdict(list)
        for host, (plus, minus) in hosts.items():
            if host.startswith("Linux") and self.supply("Linux", v) < 4.7:
                continue
            a, b = reach(plus), reach(minus)
            for dev, (dp, dm) in self.usb_ends().items():
                if dev != "dock serial line" and self.supply(dev.replace(" serial line", ""), v) < 4.4:
                    continue
                if dp in a and dm in b and a[dp] == b[dm]:
                    tree[dev].append((host, a[dp]))
        plugs = Counter(q for hosts_ in tree.values() for q in hosts_)             # two devices on one pair of wires disturb each other: neither works
        tree = {dev: [q for q in hosts_ if plugs[q] == 1] for dev, hosts_ in tree.items()}
        return {dev: q for dev, q in tree.items() if q}

    # ---------------------------------------------------------------- the I2C bus of hub and front end
    def i2c(self, v):
        """Address -> chip, of all that the dock's second bus reaches now."""
        out = {}
        reach = {}
        for line in ("HUB_SCL", "HUB_SDA"):
            seen, todo = set(), [self.node("dock", line)]
            while todo:
                n = todo.pop()
                if n in seen:
                    continue
                seen.add(n)
                for p in self.kinds["BSS138"]:
                    a, b = p["by"]["D"][0], p["by"]["S"][0]
                    if n in (a, b) and v.get(p["by"]["G"][0], 0) > 2.5:
                        todo.append(b if n == a else a)
            reach[line] = seen
        for kind, scl, sda, vcc in (("PCA9535PW", "SCL", "SDA", "VCC"), ("TCA9534A", "SCL", "SDA", "VCC"), ("EMC2303-1", "SMCLK", "SMDATA", "VDD")):
            for p in self.kinds[kind]:
                if v.get(p["by"][vcc][0], 0) < 2.3 or p["by"][scl][0] not in reach["HUB_SCL"] or p["by"][sda][0] not in reach["HUB_SDA"]:
                    continue
                if kind == "EMC2303-1":
                    r = next(r for b, r in self.res[p["by"]["ADDR_SEL"][0]])
                    a = {4700.0: 0x2E}.get(r)
                else:
                    a = {"P": 0x20, "T": 0x38}[kind[0]] + sum((v.get(p["by"][f"A{k}"][0], 0) > 1.6) << k for k in range(3))
                if a in out:
                    self.faults.append(f"two chips at I2C address {a:#x}")
                out[a] = f"{p['board']} {kind}"
        return out

    # ---------------------------------------------------------------- the HackRF's antenna signal
    def radio(self, v):
        """Which way the antenna's signal takes to the HackRF: (path or None, is the amplifier on, is the transmit line through)."""
        lv = lambda n: v.get(n, 0.0) > 1.2
        links = defaultdict(list)
        both = lambda a, b, note="": (links[a].append((b, note)), links[b].append((a, note)))
        for p in self.parts:
            if p["board"] != "front_end":
                continue
            by, k = p["by"], p["kind"]
            if k == "C" and p["at"]["2"] != self.gnd and value(p["value"]) < 1e-9 or k == "R" and value(p["value"]) < 10:
                both(p["at"]["1"], p["at"]["2"])
            elif k == "PE42442" and v.get(by["VDD"][0], 0) > 2.3:
                way = {(1, 0): "RF1", (0, 1): "RF2", (1, 1): "RF3", (0, 0): "RF4"}[lv(by["V1"][0]), lv(by["V2"][0])]
                both(by["RFC"][0], by[way][0])
            elif k in ("SAW", "LC_FILTER"):
                both(by["IN"][0], by["OUT"][0], {"SAW": "1090", "LC_FILTER": "highpass"}[k])
            elif k == "TSS2-53LNB":
                both(by["RF-IN"][0], by["RF-OUT"][0], "amplifier")
            elif k == "SKY16602":
                both(by["IN"][0], by["OUT"][0])
            elif k == "HMC849A" and v.get(by["VDD"][0], 0) > 3 and not lv(by["EN"][0]):
                both(by["RFC"][0], by["RF1" if lv(by["VCTL"][0]) else "RF2"][0])
        start, end = self.node("front_end", "ANT"), self.node("front_end", "RADIO")
        seen, todo = {start: ()}, [start]
        while todo:
            n = todo.pop()
            for m, note in links[n]:
                if m not in seen:
                    seen[m] = seen[n] + ((note,) if note else ())
                    todo.append(m)
        way = seen.get(end)
        amp = self.one("front_end", "TSS2-53LNB")["by"]
        on = lv(amp["VEN"][0]) and v.get(amp["VDD"][0], 0) > 4.7
        if way is None:
            return None, on, False
        if "amplifier" not in way:
            return "transmit", on, True
        return next((q for q in way if q != "amplifier"), "straight"), on, False


def everything_on(silent=False, shed=False, path=0, amplifier=True, off=()):
    """What a dock gives that wants every board: (given, registers) for solve()."""
    order = ("LTE", "FRONT", "WIFI", "AIRSPY", "PM3", "HDG", "FLIPPER", "LORA", "BLE")
    given = {("dock", "+3V3"): 3.3, ("dock", "+5V2"): 5.12, ("dock", "5V_HUB"): 5.12, ("dock", "5V_LINUX"): 5.12, ("dock", "5V_HACKRF"): 5.12, ("dock", "5V_KRAKEN"): 5.12, ("dock", "SILENCE_N"): 0.0 if silent else 3.3, ("dock", "SHED_N"): 0.0 if shed else 3.3,
             ("dock", "USB_KRAKEN_SEL"): 3.3, ("dock", "USB_KRAKEN_OFF"): 0.0, ("dock", "USB_HACKRF_SEL"): 0.0, ("dock", "VMACD"): 5.0, ("dock", "USB_HUB_RUN"): 3.3}
    return given, {"usb_hub": [(int(n not in off), True) for n in order] + [(1, True)] + [(1, False)] * 6, "front_end": [(int(amplifier), True), (path & 1, True), (path >> 1 & 1, True), (0, True)] + [(1, False)] * 4}


MAC_USB = ("Airspy HF+", "Proxmark3", "BLE dongle", "dock serial line", "LTE modem", "LTE modem serial line", "LoRa", "Flipper Zero", "Linux")
SENDERS = ("LTE modem", "Wi-Fi", "Proxmark3", "Flipper Zero", "LoRa", "BLE dongle")               # what radio silence cuts
BIG = ("LTE modem", "Wi-Fi", "Proxmark3", "front end", "heading jack")                            # what goes when a charger is pulled
STANDS = ("74LVC", "PCA9535PW", "EMC2303-1")          # chips whose inputs may see a voltage while they have no supply (data sheets: Ioff, or no diode to the supply)


def problems(w):
    """What the joined circuit does wrong, case by case. Empty if it does what the sled is meant to do."""
    bad = list(w.faults)
    say = lambda case, text: bad.append(f"{case}: {text}")

    def look(case, given, registers, on, usb, chips=(0x20, 0x2E, 0x38)):
        v = w.solve(given, registers)
        for n in (*OWN.values(), *BOUGHT):
            if n != "coils" and (w.supply(n, v) > 4.4) != (n in on):
                say(case, f"{n} {'has no' if n in on else 'still has'} power")
        folder = {k for k, n in OWN.items() if n in on}
        for board, ref, pin, volts, low, high in w.supplies(v):
            if board in folder and not low <= volts <= high:
                say(case, f"{board} {ref} {pin}: {volts:.2f} V instead of {low} to {high} V")
        for p in w.parts:
            if p["board"] in OWN and p["board"] not in folder and p["kind"] in SUPPLY and not p["kind"].startswith(STANDS):
                fed = [name for name, nodes in p["by"].items() if max(v.get(n, 0.0) for n in nodes) > .5]
                if fed:
                    say(case, f"{p['board']} {p['ref']} {p['kind']} is off but gets a voltage at {', '.join(sorted(fed))}")
        tree = {d: sorted(h for h, _ in q) for d, q in w.usb_tree(v).items()}
        for d in sorted(set(tree) | set(usb)):
            if tree.get(d) != usb.get(d):
                say(case, f"USB of {d} goes to {tree.get(d)}, not to {usb.get(d)}")
        if set(w.i2c(v)) != set(chips):
            say(case, f"chips answer on the hub's I2C bus at {sorted(map(str, w.i2c(v)))}, not at {[*chips]}")
        return v
    everyone = {n for n in (*OWN.values(), *BOUGHT) if n != "coils"}
    data = ["Mac, data port"]
    full = {d: data for d in MAC_USB} | {"HackRF": ["Mac, charging port"], "KrakenSDR": ["Linux, USB 0"], "Wi-Fi": ["Linux, USB 1"]}
    left = lambda on: {d: q for d, q in full.items() if d == "dock serial line" or d.replace(" serial line", "") in on}
    look("everything on", *everything_on(), everyone, full)
    on = everyone - set(SENDERS)
    v = look("radio silence", *everything_on(silent=True), on, left(on))
    if w.radio(v)[2]:
        say("radio silence", "the transmit path is through")
    on = everyone - set(BIG)
    look("charger pulled", *everything_on(shed=True), on, left(on), chips=(0x20, 0x2E))
    for n, name in dict(LTE="LTE modem", FRONT="front end", WIFI="Wi-Fi", AIRSPY="Airspy HF+", PM3="Proxmark3", HDG="heading jack", FLIPPER="Flipper Zero", LORA="LoRa", BLE="BLE dongle").items():
        look(f"{name} switched off", *everything_on(off=(n,)), everyone - {name}, left(everyone - {name}), chips=(0x20, 0x2E) if n == "FRONT" else (0x20, 0x2E, 0x38))
    given, registers = everything_on()
    look("Linux switched off", given | {("dock", "5V_LINUX"): 0.0}, registers, everyone - {"Linux"}, {d: q for d, q in full.items() if d not in ("KrakenSDR", "Wi-Fi", "Linux")})
    registers["usb_hub"][9] = (0, True)
    look("KrakenSDR and Wi-Fi to the Mac", given | {("dock", "USB_KRAKEN_SEL"): 0.0}, registers, everyone, full | {"KrakenSDR": data, "Wi-Fi": data})
    given, registers = everything_on()
    look("HackRF moved to the hub", given | {("dock", "USB_HACKRF_SEL"): 3.3}, registers, everyone, full | {"HackRF": data})
    look("hub without power", given | {("dock", "5V_HUB"): 0.0}, registers, {"Linux", "KrakenSDR", "HackRF"}, {"dock serial line": data, "Linux": data, "HackRF": full["HackRF"], "KrakenSDR": full["KrakenSDR"]}, chips=())
    for path, name in ((0, "straight"), (2, "1090"), (1, "highpass")):
        for amp in (False, True):
            got = w.radio(w.solve(*everything_on(path=path, amplifier=amp)))
            if got != (name, amp, False):
                say(f"HackRF's way {name}, amplifier {'on' if amp else 'off'}", f"the signal goes {got}")
    given, registers = everything_on()
    registers["front_end"][3] = (1, True)
    if w.radio(w.solve(given, registers))[0] != "transmit" or w.radio(w.solve(given | {("dock", "SILENCE_N"): 0.0}, registers))[2]:
        say("HackRF sends", "the transmit path does not open and close as it should")
    return bad


def main():
    w = Whole()
    v = w.solve(*everything_on())
    print(f"{len(w.parts)} parts on 8 boards and the {len(BOUGHT)} bought ones, {w.contacts} cable contacts, {len(w.members)} nets; faults: {w.faults or 'none'}")
    bad = [q for q in w.supplies(v) if not q[4] <= q[3] <= q[5]]
    print(f"{len(list(w.supplies(v)))} supplies of chips, out of range: {bad or 'none'}")
    for n in (*OWN.values(), *BOUGHT):
        if n != "coils":
            print(f"  {n:14} {w.supply(n, v):.2f} V")
    for d, hosts in w.usb_tree(v).items():
        print(f"  {d:22} -> " + "; ".join(f"{h} ({', '.join(hubs) or 'direct'})" for h, hubs in hosts))
    print("  I2C:", {hex(a): c for a, c in w.i2c(v).items()})
    print("  HackRF's antenna:", w.radio(v))
    print("  problems in 18 cases:", problems(w) or "none")


if __name__ == "__main__":
    main()
