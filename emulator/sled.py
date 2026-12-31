"""One running virtual sled: the dock's circuit and firmware, the radios, the Linux computer and the programs on the Mac.

What each part is, is listed in emulator/README.md. This file only connects them, the way the cables do:
a load switch of the dock closes -> that board's USB device appears; it opens -> the device is pulled out."""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
from pathlib import Path

from firmware.dock import gen_config as G

from . import linuxbox
from .circuit import HACKRF, KRAKEN, LINUX, LTE, WIFI, Board
from .modules import Air24, Mesh, Modem, Port, Relay, SubGhz, Um982
from .world import Shared, World

ROOT = Path(__file__).resolve().parent.parent
LONG = {v: k for k, v in G.SHORT.items()}
AIRSPY, PM3, UM, FLIP, LORA, BLE, FRONT = (LONG[q] for q in ("AIRSPY_HF_DISCOVERY", "PROXMARK3_RDV4", "TRUE_HEADING_UNIT", "FLIPPER_ZERO", "LORA_NODE", "BLE_SNIFFER", "HACKRF_FRONT_END"))
MAIN = {KRAKEN: "KrakenSDR", LINUX: "Linux computer", LTE: "LTE and GNSS modem", HACKRF: "HackRF", FRONT: "HackRF front end", WIFI: "Wi-Fi card", AIRSPY: "Airspy HF+", PM3: "Proxmark3",
        UM: "Heading unit", FLIP: "Sub-GHz and tag board", LORA: "LoRa node", BLE: "BLE sniffer"}
USB = dict(hackrf=HACKRF, airspy=AIRSPY, proxmark=PM3, flipper=FLIP, mesh=LORA, sniffer=BLE, modem=LTE)
APP = 8433
NEEDS = ("qemu-system-aarch64", "arm-none-eabi-gcc", "hackrf_transfer", "airspyhf_rx", "dump1090-mutability", "rtl_433", "multimon-ng")


def wishes(run):
    """What was set in the app, over the usual."""
    s = dict(aprs_mhz=144.8, aircraft_seconds=25, sensors_seconds=25, off=[])
    try:
        s |= json.loads((run / "app.json").read_text())
    except (OSError, ValueError):
        pass
    return s


def settings(run, linux):
    """The timeline's settings file for this sled: the same programs as in timeline.example.toml, at the virtual ports."""
    py, q, w = sys.executable, json.dumps, wishes(run)
    turns = [0 if n in w["off"] else w[f"{n}_seconds"] for n in ("aircraft", "sensors")]
    t = f"""keep_days = 30

[source.aircraft]
format = "dump1090"
tcp = "127.0.0.1:30003"

[source.sensors]
format = "rtl_433"
command = {q([py, "-m", "radios.hackrf_share", "--aircraft", str(turns[0]), "--sensors", str(turns[1])])}

[source.modem]
format = "modem"
serial = {q(str(run / "tty/modem"))}
start = ["ATE0", "AT+QGPS=1"]
ask = {{ "AT+QGPSLOC=2" = 1.07, "AT+QENG=\\"servingcell\\"" = 5 }}

[source.aprs]
format = "aprs"
command = ["sh", "-c", {q(f"airspyhf_rx -f {w['aprs_mhz']} -a 192000 -r stdout 2>/dev/null | {py} -m radios.fm_audio 192000 {w['aprs_mhz']} | multimon-ng -q -a AFSK1200 -A -t raw -")}]

[source.mesh]
format = "meshtastic"
command = {q([py, "timeline/mesh_bridge.py", str(run / "tty/lora")])}

[source.remotes]
format = "flipper"
serial = {q(str(run / "tty/subghz"))}
start = ["subghz rx 433920000"]

[source.tags]
format = "proxmark"
command = {q([py, "-c", f"from emulator.modules import proxmark; proxmark({str(run / 'state.json')!r})"])}

[source.bluetooth]
format = "pcap"
command = {q([py, "-c", f"from emulator.modules import bluetooth; bluetooth({str(run / 'state.json')!r})"])}
"""
    if linux:
        t += f"""
[source.bearings]
format = "kraken"
url = "http://127.0.0.1:{linuxbox.WEB}/DOA_value.html"

[source.wifi]
format = "pcap"
command = {q([py, "-c", f"from emulator.modules import pipe; pipe({str(run / 'wifi.sock')!r})"])}
"""
    parts = t.split("\n[source.")
    off = set(w["off"]) - ({"sensors"} if turns[0] else set())           # the HackRF's program serves the aircraft too
    return "\n[source.".join([parts[0], *(p for p in parts[1:] if p.split("]")[0] not in off)])


class Sled:
    def __init__(self, run=ROOT / "emulator/run", linux=True, seed=7):
        self.run, self.linux = Path(run), linux
        missing = [n for n in NEEDS if not shutil.which(n)]
        if missing:
            raise SystemExit(f"not installed: {', '.join(missing)}; see emulator/README.md")
        if linux and not (linuxbox.VM / "linux.qcow2").exists():
            raise SystemExit("the Linux computer is not installed yet: python -m emulator.linuxbox build (or start with --no-linux)")
        for d in ("tty", "usb", "lib"):
            (self.run / d).mkdir(parents=True, exist_ok=True)
        for f in [*(self.run / "usb").iterdir(), *(self.run / "tty").iterdir(), *self.run.glob("timeline.db*"), *self.run.glob("replay.db*"), *self.run.glob("app.json"), *self.run.glob("*.sock*"), *self.run.glob("redir*")]:
            f.unlink()
        shim = self.run / "lib/libusb-1.0.so.0"
        if not shim.exists() or shim.stat().st_mtime < (ROOT / "emulator/usb/libusb_shim.c").stat().st_mtime:
            subprocess.run(["cc", "-O2", "-shared", "-fPIC", "-o", str(shim), str(ROOT / "emulator/usb/libusb_shim.c"), "-lpthread"], check=True)
        subprocess.run(["make", "-s", "-C", str(ROOT / "firmware/dock")], check=True)
        self.state = Shared(self.run / "state.json")
        self.world = World(time.time() + 2, seed)
        self.world.bursts
        self.state.write(start=self.world.start, seed=seed, usb={}, amplifier=False, path=None, stop=False)
        self.env = dict(os.environ, SLED_USB=str(self.run / "usb"), LD_LIBRARY_PATH=str(self.run / "lib"), PYTHONPATH=str(ROOT), SLED_SPECTRUM=str(self.run / "spectrum"))
        self.lock, self.stop, self.procs, self.vm, self.vm_at = threading.RLock(), False, {}, None, None
        self.notes, self.slow, self.power_log, self.thrown = [], 0.0, [], []         # thrown: the silence switch on the dock's own clock
        b = self.board = Board()
        b.log, b.on_power = self.note, self._power
        # serial ports
        t = self.run / "tty"
        self.dock, self.modem = Port(t / "dock"), Modem(t / "modem", self.world, t / "modem_usb")
        self.mods = {FLIP: SubGhz(t / "subghz", self.world), LORA: Mesh(t / "lora", self.world), LTE: self.modem}
        b.mcu.serial_out = lambda c: self._dock_out.append(c)
        self._dock_out = bytearray()
        self.um, self.air = Um982(self.run / "um.sock", self.world), Air24(self.world)
        self.relay = Relay(linuxbox.WIFI, self.run / "wifi.sock")
        self.relay.serve()
        self._sync()

    def note(self, text):
        self.notes.append((time.time() - self.world.start, text))
        print(f"{self.notes[-1][0]:8.2f}  {text}", file=sys.stderr, flush=True)

    def _power(self, name, on):
        self.power_log.append((time.time() - self.world.start, name, on, self.board.t))
        if name in MAIN:
            self.note(f"{MAIN[name]} {'on' if on else 'off'}")

    def spawn(self, name, *cmd):
        self.procs[name] = subprocess.Popen(cmd, cwd=ROOT, env=self.env, stdin=subprocess.DEVNULL, stdout=open(self.run / f"{name}.log", "w"), stderr=subprocess.STDOUT)

    def _sync(self):
        """What the switches mean for the rest of the sled. Called after every tick in which something changed, and once a second."""
        b, on = self.board, self.board.powered
        if self.linux:
            if LINUX in on and self.vm is None:
                self.vm, self.vm_at = linuxbox.start(self.run / "redir", self.run / "um.sock"), time.time()
            elif LINUX not in on and self.vm is not None:
                self.vm.kill()
                self.vm.wait()
                self.vm = None
        link = b.mac_there
        usb = {MAIN[n]: n in on and link and b.usb_side(n) == "mac" for n in (HACKRF, AIRSPY, BLE, PM3)}
        usb["KrakenSDR"] = KRAKEN in on and self.vm is not None and b.usb_side(KRAKEN) == "linux"
        usb["Wi-Fi"] = WIFI in on and self.vm is not None and b.usb_side(WIFI) == "linux"
        new = dict(usb=usb, amplifier=b.amplifier, path=b.path)
        if any(self.state.last.get(k) != v for k, v in new.items()):
            self.state.write(**new)
        for n, m in self.mods.items():
            m.plug(n in on and link and b.usb_side(n) == "mac")
        self.dock.plug(b.v["+3V3"] > 3 and link)

    def start(self):
        for d in ("hackrf", "airspy", "kraken"):
            if d == "kraken" and not self.linux:
                continue
            self.spawn("usb_" + d, sys.executable, "-m", "emulator.usb.devices", d, "--state", str(self.run / "state.json"), "--usb", str(self.run / "usb"), *(["--qemu", str(self.run / "redir")] if d == "kraken" else []))
        self.spawn("dock", sys.executable, "-m", "radios.dock", str(self.run / "tty/dock"), "--modem", str(self.run / "tty/modem_usb"))
        (self.run / "timeline.toml").write_text(settings(self.run, self.linux))
        self.spawn("timeline", sys.executable, "-m", "timeline", "--db", str(self.run / "timeline.db"), "run", str(self.run / "timeline.toml"), "--state", str(self.run / "sources.json"))
        self.spawn("app", sys.executable, "-m", "app", "--db", str(self.run / "timeline.db"), "--run", str(self.run), "--plan", str(self.run / "plan.json"), "--settings", str(self.run / "app.json"),
                   "--port", str(APP), "--dock", "http://127.0.0.1:8434", *(["--kraken", f"http://127.0.0.1:{linuxbox.WEB}"] if self.linux else []))
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    def _supervise(self):
        """What software/mac/sled.py does on the real sled, as far as the app needs it: takes its wishes and says what is plugged in."""
        text = settings(self.run, self.linux)
        if text != (self.run / "timeline.toml").read_text():
            (self.run / "timeline.toml").write_text(text)
        there = {k for k, n in USB.items() if n in self.board.powered}
        plan = dict(time=time.time(), devices={k: True for k in there}, missing=[k for k in USB if k not in there], names={k: MAIN.get(n, n) for k, n in USB.items()}, programs={},
                    settings=wishes(self.run), possible=["aircraft", "sensors", "modem", "aprs", "mesh", "remotes", "tags", "bluetooth", *(["bearings", "wifi"] if self.linux else [])])
        (self.run / "plan.new").write_text(json.dumps(plan))
        (self.run / "plan.new").replace(self.run / "plan.json")

    def _loop(self):
        """The dock in real time: 200 ticks a second, each with the firmware's own instructions."""
        b, t0, seen, quick, slow = self.board, time.time() - self.board.t, None, 0.0, 0.0
        while not self.stop:
            with self.lock:
                late = time.time() - t0 - b.t
                if late > 1:                                      # the host was too slow: the dock's clock is let go, and it is noted
                    self.slow += late
                    t0 += late
                for _ in range(min(int(late / b.TICK) + 1, 20)):
                    b.step()
                    now = (frozenset(b.powered), b.amplifier, b.path, b.mac_there, b.v["+3V3"] > 3, b.usb_side(HACKRF))
                    if now != seen:
                        seen = now
                        self._sync()
                t = time.time() - self.world.start
                if t - quick > .05:
                    quick = t
                    b.mcu.serial_in += self.dock.read()
                    out, self._dock_out[:] = bytes(self._dock_out), b""
                    if out:
                        self.dock.write(out)
                    for m in self.mods.values():
                        if m.fd is not None:
                            m.step(t)
                    if UM in b.powered and self.vm is not None:
                        self.um.step(t)
                    if self.state.last["usb"].get("Wi-Fi"):
                        self.air.step(t, self.relay)
                if t - slow > 1:
                    slow = t
                    self._sync()
                    self._supervise()
            time.sleep(.004)

    # ---- what a person can do to it
    def do(self, what, value=None):
        b = self.board
        with self.lock:
            if what == "charger" and value in (0, 27, 45, 65, 100, 140, 240):
                if value != b.charger:
                    if b.charger and value:
                        b.plug(0)
                    b.plug(value)
            elif what == "silence":
                b.silent = bool(value)
                self.thrown.append((b.silent, b.t))
                self.note("radio silence switch " + ("on" if value else "off"))
            elif what == "mac":
                b.mac_there = bool(value)
                self.note("Mac " + ("connected" if value else "taken off"))
                self._sync()
            elif what == "fan" and value in (0, 1, 2):
                b.fan_broken[value] = not b.fan_broken[value]
                self.note(f"blower {value + 1} " + ("stopped by hand" if b.fan_broken[value] else "free again"))
            elif what == "heat":
                b.extra_heat = float(min(max(value, 0), 60))
                self.note(f"extra heat on the plate: {b.extra_heat:.0f} W")
            elif what == "heading":
                self.um.blocked = not value
                self.note("heading unit " + ("sees the sky" if value else "covered"))
            elif what == "hang":
                b.mcu.hang = True
                self.note("firmware made to hang")
            else:
                raise ValueError(what)

    def status(self):
        b = self.board
        with self.lock:
            t = time.time() - self.world.start
            x, y, h, v = self.world.sled(max(t, 0))
            return dict(t=round(t, 1), charger=b.charger, volts={k: round(q, 2) for k, q in b.v.items()}, mac_w=round(b.mac_w, 1), draw=round(b.draw, 1), limit=b.limit, peak=round(b.peak * 100, 1),
                        plate=round(b.plate, 1), fans=[round(f, 2) for f in b.fan], broken=b.fan_broken, silent=b.silent, mac=b.mac_there, amplifier=b.amplifier, path=b.path, resets=list(map(str, b.mcu.resets)),
                        boards=[dict(name=q, on=n in b.powered, short=G.SHORT[n]) for n, q in MAIN.items()], linux=None if self.vm is None else round(time.time() - self.vm_at), kraken_to=b.usb_side(KRAKEN),
                        wifi_to=b.usb_side(WIFI), modem_transmits=self.modem.transmits, heading=round(h), speed=v, covered=self.um.blocked, extra_heat=b.extra_heat, notes=[(round(a, 1), q) for a, q in self.notes[-14:]],
                        slow=round(self.slow, 1))

    def latest(self):
        """The last lines of the timeline's log, and how much it holds of each kind."""
        try:
            d = sqlite3.connect(f"file:{self.run / 'timeline.db'}?mode=ro", uri=True, timeout=2)
        except sqlite3.OperationalError:
            return dict(kinds={}, rows=[])
        try:
            kinds = {k: (things, n) for k, things, n in d.execute("select e.kind, count(distinct e.id), sum(o.n) from obs o join entity e on e.id=o.entity group by e.kind")}
            rows = d.execute("select o.t1, e.kind, coalesce(nullif(e.name,''), e.key), o.bearing, o.n from obs o join entity e on e.id=o.entity order by o.t1 desc limit 12").fetchall()
            return dict(kinds=kinds, rows=[(round(t - self.world.start, 1), *q) for t, *q in rows])
        except sqlite3.OperationalError:
            return dict(kinds={}, rows=[])
        finally:
            d.close()

    def close(self):
        self.stop = True
        self.thread.join(3)
        self.state.write(stop=True)
        t = self.procs.get("timeline")
        if t and t.poll() is None:
            t.send_signal(2)
            try:
                t.wait(15)
            except subprocess.TimeoutExpired:
                pass
        for p in self.procs.values():
            if p.poll() is None:
                p.terminate()
        for p in self.procs.values():
            try:
                p.wait(5)
            except subprocess.TimeoutExpired:
                p.kill()
        if self.vm:
            self.vm.kill()
            self.vm.wait()
        for m in (self.dock, *self.mods.values()):
            m.plug(False)
