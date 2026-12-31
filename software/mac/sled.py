"""The sled on the Mac: finds what is plugged in and runs the programs for it.

    sled app              opens the app: spectrum, map, alerts, controls and replay
    sled start            run everything in the background, now and after every login
    sled stop             stop it. The modem goes to flight mode first
    sled status           what runs, what was heard, what is missing
    sled doctor           checks the installation and lists the devices
    sled silent on|off    modem in flight mode, or back to its short windows
    sled run              the same as start, but here in the window, until Ctrl-C

  once, when the sled is new:
    sled linux-card       prepares the Linux computer's freshly written storage
    sled linux            installs the software on the Linux computer
    sled setup modem      switches the modem's network connection to the kind macOS knows
    sled setup mesh EU_868      sets the LoRa node's region and keeps it from passing on messages
    sled setup heading    sets the true-heading unit

Settings: ~/.sled/sled.toml. The log: ~/.sled/timeline.db. What you set in the app is in ~/.sled/app.json and goes before
the settings. The app is at http://127.0.0.1:8433. Standard library only."""
import argparse
import json
import os
import plistlib
import re
import select
import shutil
import signal
import subprocess
import sys
import termios
import time
import tomllib
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from radios.dock import open_port, parse, seal  # noqa: E402

HOME = Path(os.environ.get("SLED_HOME", Path.home() / ".sled"))
RUN, LOG, DB = HOME / "run", HOME / "log", HOME / "timeline.db"
LABEL = "local.sled"
AGENT = Path.home() / f"Library/LaunchAgents/{LABEL}.plist"
os.environ["PATH"] = f"{HOME / 'tools'}:/opt/homebrew/bin:/opt/homebrew/sbin:/usr/local/bin:{os.environ.get('PATH', '/usr/bin:/bin:/usr/sbin:/sbin')}"
APP, DOCK = 8433, 8434

# (vendor, product): what it is. The FT230X is asked, because the dock and the modem both use it
USB = {(0x1D50, 0x6089): "hackrf", (0x03EB, 0x800C): "airspy", (0x9AC4, 0x4B8F): "proxmark", (0x0483, 0x5740): "flipper", (0x239A, 0x8029): "mesh", (0x1915, 0x522A): "sniffer",
       (0x0403, 0x6015): "ft230x", (0x2C7C, 0x0125): "modem usb"}
NAMES = {"dock": "dock", "modem": "LTE and GNSS modem", "modem usb": "LTE modem's network", "hackrf": "HackRF", "airspy": "Airspy HF+ Discovery", "proxmark": "Proxmark3", "flipper": "Flipper Zero",
         "mesh": "LoRa node", "sniffer": "Bluetooth sniffer", "ft230x": "serial port, not recognised yet"}
PROGRAMS = {"hackrf_transfer": "hackrf", "airspyhf_rx": "airspyhf", "rtl_433": "rtl_433", "dump1090": "dump1090-fa", "tshark": "wireshark", "multimon-ng": None, "nrfutil": "nrfutil"}


def settings():
    s = dict(linux="sled-linux.local", aprs_mhz=144.8, keep_days=30, modem_share="12/60", aircraft_seconds=40, sensors_seconds=20, off=["tags"])
    try:
        s |= tomllib.loads((HOME / "sled.toml").read_text())
    except FileNotFoundError:
        pass
    try:                                                        # what was set in the app
        w = json.loads((HOME / "app.json").read_text())
        s |= {k: w[k] for k in ("aprs_mhz", "aircraft_seconds", "sensors_seconds", "off") if k in w}
    except (FileNotFoundError, ValueError, TypeError):
        pass
    return s


def changed_at():
    return [f.stat().st_mtime_ns if f.exists() else 0 for f in (HOME / "sled.toml", HOME / "app.json")]


# ---- what is plugged in

def usb_tree():
    if f := os.environ.get("SLED_IOREG"):                       # the test's
        return plistlib.loads(Path(f).read_bytes())
    out = subprocess.run(["ioreg", "-a", "-l", "-r", "-c", "IOUSBHostDevice"], capture_output=True, timeout=20).stdout
    return plistlib.loads(out) if out.strip() else []


def usb_devices(tree):
    """Every USB device once: vendor, product, serial, name, ports. ioreg nests the devices behind a hub in the hub."""
    found = {}

    def walk(node, dev):
        if "idVendor" in node and "idProduct" in node and "locationID" in node:
            dev = found.setdefault(node["locationID"], dict(id=(node["idVendor"], node["idProduct"]), serial=node.get("USB Serial Number") or node.get("kUSBSerialNumberString") or "",
                                                            name=node.get("USB Product Name") or node.get("kUSBProductString") or "", ports=[]))
        if dev is not None and (p := node.get("IOCalloutDevice")) and p not in dev["ports"]:
            dev["ports"].append(p)
        for c in node.get("IORegistryEntryChildren", []):
            walk(c, dev)
    for n in tree:
        walk(n, None)
    return list(found.values())


def hear(port, baud, seconds, say=None, good=lambda line: False):
    """Does a line that is good come from this port?"""
    fd = None
    try:
        fd = open_port(port, baud)
        termios.tcflush(fd, termios.TCIOFLUSH)
        if say:
            os.write(fd, say)
        end, got = time.monotonic() + seconds, b""
        while (left := end - time.monotonic()) > 0:
            if select.select([fd], [], [], left)[0]:
                q = os.read(fd, 4096)
                if not q:
                    return False
                got += q
                if any(good(x.decode("ascii", "replace").strip()) for x in re.split(b"[\r\n]", got)[:-1]):
                    return True
        return False
    except (OSError, termios.error):
        return False
    finally:
        if fd is not None:
            os.close(fd)


class Finder:
    """Which device is where. What an FT230X turned out to be is remembered by its serial number."""

    def __init__(self):
        self.file = HOME / "ports.json"
        try:
            self.known = json.loads(self.file.read_text())
        except (FileNotFoundError, ValueError):
            self.known = {}

    def ask(self, port):
        if hear(port, 9600, 2.5, None, parse):                  # the dock says its state once a second; listening disturbs nobody
            return "dock"
        if hear(port, 115200, 1.5, b"AT\r", lambda x: x == "OK"):
            return "modem"
        return None

    def __call__(self, probe=True):
        """{kind: port, or True for a device without one}"""
        got = {}
        for d in usb_devices(usb_tree()):
            kind = USB.get(d["id"])
            if kind is None or kind == "flipper" and "lip" not in d["name"]:       # the id is every STM32's
                continue
            port = d["ports"][0] if d["ports"] else None
            if kind == "ft230x" and port:
                key = d["serial"] or port
                kind = self.known.get(key)
                if kind is None and probe and (kind := self.ask(port)):
                    self.known[key] = kind
                    self.file.write_text(json.dumps(self.known))
                kind = kind or "ft230x"
            if port or kind in ("hackrf", "airspy", "modem usb"):
                got.setdefault(kind, port or True)
        return got


# ---- what to run

def timeline_settings(dev, s, py=sys.executable):
    """The timeline's settings for these devices."""
    out = {}
    ssh = ["ssh", "-F", str(HOME / "ssh_config"), "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", "sled-linux"]
    off = set(s["off"])
    if "hackrf" in dev and not {"aircraft", "sensors"} <= off:
        a, b = (0 if n in off else s[f"{n}_seconds"] for n in ("aircraft", "sensors"))
        out["sensors"] = dict(format="rtl_433", command=[py, "-m", "radios.hackrf_share", "--aircraft", str(a), "--sensors", str(b)])
        if a:
            out["aircraft"] = dict(format="dump1090", tcp="127.0.0.1:30003")
    if "airspy" in dev:
        out["aprs"] = dict(format="aprs", command=["/bin/sh", "-c", f"airspyhf_rx -f {float(s['aprs_mhz'])} -a 192000 -r stdout 2>/dev/null | '{py}' -m radios.fm_audio 192000 {float(s['aprs_mhz'])} | multimon-ng -q -a AFSK1200 -A -t raw -"])
    if s["linux"]:
        out["bearings"] = dict(format="kraken", url=f"http://{s['linux']}:8081/DOA_value.html")
        out["wifi"] = dict(format="pcap", command=[*ssh, "sudo", "sled-wifi"])
    if "sniffer" in dev:
        out["bluetooth"] = dict(format="pcap", command=[py, str(Path(__file__).resolve()), "bluetooth", dev["sniffer"]])
    if "mesh" in dev:
        out["mesh"] = dict(format="meshtastic", command=[py, str(REPO / "timeline/mesh_bridge.py"), dev["mesh"]])
    if "modem" in dev:
        out["modem"] = dict(format="modem", serial=str(RUN / "modem"), start=["ATE0", "AT+QGPS=1"],
                            ask={"AT+QGPSLOC=2": 1.07, 'AT+QENG="servingcell"': 30, 'AT+QENG="neighbourcell"': 60})
    if "flipper" in dev:
        out["remotes"] = dict(format="flipper", serial=dev["flipper"], start=["subghz rx 433920000"])
    if "proxmark" in dev:
        out["tags"] = dict(format="proxmark", command=["/bin/sh", "-c", f"while sleep 1; do pm3 -p '{dev['proxmark']}' -c 'hf search'; done"])
    return {k: v for k, v in out.items() if k not in off or k == "sensors" and "hackrf" in dev and "aircraft" in out}


def toml(sources, keep):
    def v(x):
        return "{ " + ", ".join(f"{json.dumps(k)} = {v(q)}" for k, q in x.items()) + " }" if isinstance(x, dict) else json.dumps(x, ensure_ascii=False)
    return f"keep_days = {keep}\n" + "".join(f"\n[source.{n}]\n" + "".join(f"{k} = {v(q)}\n" for k, q in s.items()) for n, s in sources.items())


def programs(dev, s, py=sys.executable):
    """{name: command} for these devices."""
    out = {}
    if "dock" in dev or "modem" in dev:
        # without a dock nobody gives permission, and the modem stays in flight mode. Its position works all the same
        c = [py, "-m", "radios.dock", dev.get("dock", "/dev/null/no-dock"), "--share", s["modem_share"], "--http", str(DOCK)]
        out["dock"] = c + (["--modem", dev["modem"], "--modem-for", str(RUN / "modem")] if "modem" in dev else [])
    if s["linux"] and sys.platform == "darwin":
        out["lid"] = [py, "-m", "radios.lid", s["linux"]]
    if timeline_settings(dev, s | {"off": []}, py):             # also while everything is switched off in the app
        out["timeline"] = [py, "-m", "timeline", "--db", str(DB), "run", str(RUN / "timeline.toml"), "--state", str(RUN / "sources.json")]
    c = [py, "-m", "app", "--db", str(DB), "--run", str(RUN), "--settings", str(HOME / "app.json"), "--port", str(APP), "--dock", f"http://127.0.0.1:{DOCK}"]
    if s["linux"]:
        c += ["--kraken", f"http://{s['linux']}:8081", "--tune", json.dumps(["ssh", "-F", str(HOME / "ssh_config"), "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", "sled-linux", "sudo", "sled-tune"])]
    out["app"] = c
    return out


def grace(cmd):
    """How long it may take to tidy up. The dock's program may have to wait 15 s for the modem before it can silence it."""
    return 25 if "radios.dock" in cmd else 8


class Keep:
    """One program that should run. Started again when it ends, after a pause that grows from 2 to 60 s."""

    def __init__(self, name, cmd):
        self.name, self.cmd, self.p, self.at, self.pause, self.starts = name, cmd, None, 0.0, 2.0, 0

    def step(self, now):
        if self.p is not None and self.p.poll() is not None:
            print(f"{self.name} ended ({self.p.returncode})", flush=True)
            self.pause = 2.0 if now - self.at > 60 else min(self.pause * 2, 60.0)
            self.p, self.at = None, now + self.pause
        if self.p is None and now >= self.at:
            log = LOG / f"{self.name}.log"
            if log.exists() and log.stat().st_size > 2_000_000:
                log.replace(log.with_suffix(".old"))
            with open(log, "a") as f:
                self.p = subprocess.Popen(self.cmd, cwd=REPO, stdin=subprocess.DEVNULL, stdout=f, stderr=f, start_new_session=True)
            self.at, self.starts = now, self.starts + 1

    def stop(self):
        """The program first, which ends what it started; then whatever is left of its group."""
        if self.p is None:
            return
        for how, seconds in ((gentle(self.cmd), grace(self.cmd)), (signal.SIGKILL, 5)):
            if self.p.poll() is None:
                self.p.send_signal(how)
            try:
                self.p.wait(seconds)
                break
            except subprocess.TimeoutExpired:
                pass
        try:
            os.killpg(self.p.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
        self.p = None


def command_of(pid):
    return subprocess.run(["ps", "-ww", "-o", "command=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()


def sweep():
    """Ends what an earlier run left behind when it was killed. Otherwise two programs would talk to one modem."""
    try:
        old = json.loads((RUN / "state.json").read_text())["programs"].values()
    except (FileNotFoundError, ValueError, KeyError):
        return
    left = {q["pid"]: gentle(q["command"]) for q in old if q.get("pid") and " ".join(q["command"][1:]) in command_of(q["pid"])}
    for n, how in left.items():
        try:
            os.kill(n, how)
        except (ProcessLookupError, PermissionError):
            pass
    end = time.monotonic() + 25
    while any(command_of(n) for n in left) and time.monotonic() < end:
        time.sleep(.1)
    for n in left:
        try:
            os.killpg(n, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass


def gentle(cmd):
    """The signal on which this program tidies up."""
    return signal.SIGINT if "timeline" in cmd else signal.SIGTERM


def supervise():
    for d in (RUN, LOG):
        d.mkdir(parents=True, exist_ok=True)
    os.umask(0o077)
    pid = RUN / "pid"
    if running():
        raise SystemExit("it is running already: sled status")
    sweep()
    pid.write_text(str(os.getpid()))

    def halt(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, halt)
    os.environ["SLED_SPECTRUM"] = str(RUN / "spectrum")          # where the radio programs send what the app draws
    s, find, dev, keep = settings(), Finder(), {}, {}
    if sys.platform == "darwin":                                # no idle sleep while it runs; closing the lid still sleeps
        subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())])
    try:
        while True:
            seen = changed_at()
            try:
                s = settings()
            except tomllib.TOMLDecodeError as e:
                print("sled.toml:", e, flush=True)
            try:
                now_there = find()
            except (OSError, ValueError, subprocess.SubprocessError) as e:
                print("looking for devices:", e, flush=True)
                now_there = {}
            # what was pulled out stays in the plan: its program waits for it, and the others are not disturbed
            new = dev | {k: v for k, v in now_there.items() if k != "ft230x"}
            text = toml(timeline_settings(new, s), s["keep_days"])
            f = RUN / "timeline.toml"
            changed = not f.exists() or f.read_text() != text
            if new != dev:
                print("devices:", ", ".join(f"{NAMES[k]}" for k in new), flush=True)
            dev = new
            if changed:
                f.write_text(text)
            want = programs(dev, s)
            for name in [n for n in keep if want.get(n) != keep[n].cmd]:      # the timeline reads its new settings by itself
                keep.pop(name).stop()
            for name, cmd in want.items():
                keep.setdefault(name, Keep(name, cmd)).step(time.monotonic())
            state = dict(time=time.time(), devices={k: v for k, v in now_there.items()}, missing=[k for k in dev if k not in now_there], names=NAMES,
                         settings={k: s[k] for k in ("aprs_mhz", "aircraft_seconds", "sensors_seconds", "off")}, possible=sorted(timeline_settings(dev, s | {"off": []})),
                         programs={n: dict(runs=k.p is not None and k.p.poll() is None, starts=k.starts, pid=k.p and k.p.pid, command=k.cmd) for n, k in keep.items()})
            (RUN / "state.new").write_text(json.dumps(state))
            (RUN / "state.new").replace(RUN / "state.json")
            for _ in range(12):
                time.sleep(.25)
                if changed_at() != seen:
                    break
    except KeyboardInterrupt:
        pass
    finally:
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        for n in ("timeline", "app", "lid", "dock"):             # the dock's program last: it silences the modem
            if n in keep:
                keep[n].stop()
        pid.unlink(missing_ok=True)


def running():
    try:
        n = int((RUN / "pid").read_text())
        os.kill(n, 0)
        # after a crash the number may belong to another program by now
        return n if "sled.py" in command_of(n) else None
    except (FileNotFoundError, ValueError, ProcessLookupError, PermissionError):
        return None


# ---- the commands

def launchctl(*a):
    return subprocess.run(["launchctl", *a], capture_output=True, text=True)


def start():
    for d in (RUN, LOG, AGENT.parent):
        d.mkdir(parents=True, exist_ok=True)
    AGENT.write_bytes(plistlib.dumps(dict(Label=LABEL, ProgramArguments=[sys.executable, str(Path(__file__).resolve()), "run"], RunAtLoad=True, KeepAlive=True, ThrottleInterval=10,
                                          ProcessType="Interactive", ExitTimeOut=60, WorkingDirectory=str(REPO), StandardOutPath=str(LOG / "sled.log"), StandardErrorPath=str(LOG / "sled.log"))))
    dom = f"gui/{os.getuid()}"
    stop(False)
    r = launchctl("bootstrap", dom, str(AGENT))
    if r.returncode:
        raise SystemExit(r.stderr.strip() or "launchd did not take it")
    print(f"started. The app: sled app, or http://127.0.0.1:{APP}")


def stop(forget=True):
    launchctl("bootout", f"gui/{os.getuid()}/{LABEL}")
    for _ in range(260):                                        # its programs end one after the other
        if not running() and launchctl("print", f"gui/{os.getuid()}/{LABEL}").returncode:
            break
        time.sleep(.25)
    if forget:
        AGENT.unlink(missing_ok=True)
        print("stopped")


def fetch(url, seconds=2):
    try:
        with urllib.request.urlopen(url, timeout=seconds) as r:
            return json.load(r)
    except (OSError, ValueError):
        return None


def status():
    if not running():
        print("the sled's programs do not run. Start them: sled start")
        return 1
    try:
        s = json.loads((RUN / "state.json").read_text())
    except (FileNotFoundError, ValueError):
        print("just starting")
        return 0
    print("Devices:  ", ", ".join(NAMES[k] for k in s["devices"]) or "none")
    if s["missing"]:
        print("Gone:     ", ", ".join(NAMES[k] for k in s["missing"]))
    print("Programs: ", ", ".join(n + ("" if p["runs"] else " (does not run, see ~/.sled/log/" + n + ".log)") + (f" (started {p['starts']} times)" if p["starts"] > 3 else "") for n, p in s["programs"].items()) or "none")
    d = fetch(f"http://127.0.0.1:{DOCK}")
    if d is not None:
        print("Dock:     ", f"{d['charger_w']} W charger, plate {d['plate_c100'] / 100:.0f} °C, on: {', '.join(d['on'])}" if d["answers"] else "does not answer")
        if d["answers"]:
            print("Modem:    ", "transmits now" if d["modem_transmits"] else "in flight mode")
    linux = settings()["linux"]
    if linux:
        k = fetch(f"http://{linux}:8081/sled.json")
        print("Bearings: ", "the Linux computer does not answer" if k is None else (k["problem"] or "good") + (f", lid at {k['lid']:.0f} degrees" if k["lid"] else ""))
    if DB.exists():
        import sqlite3
        db = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=5)
        n = db.execute("select kind, count(*) from entity group by kind").fetchall()
        print("Heard:    ", ", ".join(f"{c} {k}" for k, c in n) or "nothing yet", f"  (http://127.0.0.1:{APP})")
    return 0


def doctor():
    bad = 0

    def say(ok, what, why=""):
        nonlocal bad
        bad += ok is False
        print({True: "  ok    ", False: "  FAULT ", None: "  note  "}[ok] + what + (f": {why}" if why else ""))
    for p, brew in PROGRAMS.items():
        say(bool(shutil.which(p)), p, "" if shutil.which(p) else f"missing. brew install {brew}" if brew else "missing. Run software/mac/install.sh again")
    r = subprocess.run([sys.executable, "-c", "import numpy, meshtastic"], capture_output=True, text=True)
    say(r.returncode == 0, "Python packages", r.stderr.strip().splitlines()[-1] if r.returncode else "")
    if shutil.which("tshark"):
        r = subprocess.run(["tshark", "-G", "folders"], capture_output=True, text=True).stdout
        folder = next((ln.split("\t")[-1] for ln in r.splitlines() if ln.startswith("Personal Extcap")), "")
        there = bool(folder) and any(Path(folder).glob("nrf*"))
        say(there, "Bluetooth sniffer's plug-in", "" if there else "missing. Run software/mac/install.sh again")
    if sys.platform == "darwin":
        r = subprocess.run([sys.executable, "-m", "radios.lid"], cwd=REPO, capture_output=True, text=True)
        say(r.returncode == 0 and r.stdout.strip().isdigit(), "lid angle", f"{r.stdout.strip()} degrees" if r.returncode == 0 else r.stderr.strip().splitlines()[-1])
    free = shutil.disk_usage(HOME).free / 1e9
    say(free > 5, "disk", f"{free:.0f} GB free")
    dev = Finder()(probe=not running())
    for k, p in dev.items():
        say(None, NAMES[k], "" if p is True else p)
    if not dev:
        say(None, "no sled device is connected")
    linux = settings()["linux"]
    if linux:
        k = fetch(f"http://{linux}:8081/sled.json", 5)
        say(None, "Linux computer", "answers" if k else "does not answer. Not set up yet? See software/README.md")
    print("all programs are there" if not bad else f"{bad} faults")
    return bool(bad)


def app():
    if not running():
        raise SystemExit("the sled's programs do not run. Start them: sled start")
    return subprocess.run(["open", f"http://127.0.0.1:{APP}"]).returncode


def silent(on):
    q = urllib.request.Request(f"http://127.0.0.1:{DOCK}", json.dumps({"silent_modem": on}).encode(), {"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(q, timeout=2).close()
    except OSError:
        raise SystemExit("the dock's program does not run: sled status") from None
    print("the modem stays in flight mode until `sled silent off` or a restart. For good: modem_share = \"0/60\" in ~/.sled/sled.toml" if on else "the modem may use its windows again")


def bluetooth(port):
    """tshark on Nordic's sniffer. Its name for the port changes with the version of the plug-in, so it is looked up."""
    out = subprocess.run(["tshark", "-D"], capture_output=True, text=True).stdout
    m = re.search(rf"^\d+\. ({re.escape(port)}\S*)", out, re.M)
    if not m:
        raise SystemExit(f"tshark does not list {port}. Is Nordic's plug-in installed? sled doctor")
    os.execvp("tshark", ["tshark", "-i", m[1], "-F", "pcap", "-w", "-"])


def linux_card():
    boot = next((v for v in Path("/Volumes").glob("*") if (v / "config.txt").exists() and (v / "cmdline.txt").exists()), None)
    if not boot:
        raise SystemExit("no Raspberry Pi OS storage is connected. software/README.md says how to write it and connect it")
    (boot / "user-data").write_text((REPO / "software/linux/user-data").read_text().replace("%KEY%", (HOME / "ssh_key.pub").read_text().strip()))
    if not (boot / "meta-data").exists():
        (boot / "meta-data").write_text("instance-id: sled\n")
    subprocess.run(["sync"])
    print(f"{boot} is ready. Eject it, take the bridge off nRPIBOOT and switch the Linux computer on. Its first start takes some minutes. Then: sled linux")


def talk(port, commands, seconds=20):
    """AT commands one after the other, each until its OK."""
    for c in commands:
        if not hear(port, 115200, seconds, c.encode() + b"\r", lambda x: x == "OK"):
            raise SystemExit(f"the modem did not accept {c}")
        print("  ", c)


def setup(what, region):
    if running():
        raise SystemExit("first: sled stop")
    dev = Finder()()
    if what == "modem":
        if "modem" not in dev:
            raise SystemExit("no modem found: sled doctor")
        # ECM: macOS has a driver for it
        talk(dev["modem"], ["AT", "AT+CFUN=4", 'AT+QCFG="nwscanmode",3,1', 'AT+QCFG="usbnet",1', "AT+CFUN=1,1"])
        print("done. The modem starts again now, with its transmitter on. Say `sled start` in 15 s: that puts it into flight mode")
    elif what == "mesh":
        if "mesh" not in dev:
            raise SystemExit("no LoRa node found: sled doctor")
        if not region:
            raise SystemExit("give the region, because it decides the frequency and is a legal matter: sled setup mesh EU_868 (or US, ANZ, ...)")
        subprocess.run([sys.executable, "-m", "meshtastic", "--port", dev["mesh"], "--set", "lora.region", region, "--set", "device.role", "CLIENT_MUTE"], check=True)
    else:
        # the unit's own words, then for good. sled-heading is stopped meanwhile, because it reads the same port
        words = ["CONFIG COM1 115200", "GPRMC COM1 1", "GPGGA COM1 1", "UNIHEADINGA COM1 0.2", "SAVECONFIG"]
        sh = "set -e; . /etc/sled.conf; systemctl stop sled-heading; stty -F $HEADING_PORT 115200 raw -echo; " + "".join(f"printf '%s\\r\\n' '{w}' > $HEADING_PORT; sleep .5; " for w in words) + \
             "timeout 5 grep -m1 -a UNIHEADINGA $HEADING_PORT >/dev/null && r=0 || r=1; systemctl start sled-heading; exit $r"
        r = subprocess.run(["ssh", "-F", str(HOME / "ssh_config"), "sled-linux", "sudo", "bash", "-c", "'" + sh.replace("'", "'\\''") + "'"])
        print("done: it sends its heading" if r.returncode == 0 else "the true-heading unit does not answer")
        return r.returncode


def main():
    p = argparse.ArgumentParser(prog="sled", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=["app", "start", "stop", "status", "doctor", "silent", "run", "linux", "linux-card", "setup", "bluetooth"], metavar="command")
    p.add_argument("more", nargs="*")
    a = p.parse_args()
    HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    m = a.more + [""] * 2
    if a.command == "silent" and m[0] not in ("on", "off") or a.command == "setup" and m[0] not in ("modem", "mesh", "heading"):
        p.error("see sled --help")
    if a.command == "linux":
        return subprocess.run(["bash", str(REPO / "software/linux/push.sh"), "sled-linux"], env=os.environ | {"SLED_SSH_CONFIG": str(HOME / "ssh_config")}).returncode
    return {"app": app, "start": start, "stop": stop, "status": status, "doctor": doctor, "run": supervise, "linux-card": linux_card, "silent": lambda: silent(m[0] == "on"),
            "bluetooth": lambda: bluetooth(m[0]), "setup": lambda: setup(m[0], m[1])}[a.command]()


if __name__ == "__main__":
    sys.exit(main())
