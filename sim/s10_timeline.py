"""The shared timeline (timeline/) on a simulated week. Nine radio programs report in their own formats, with wrong and
drifting clocks, stalls, dropouts and damaged lines. The log is then compared with what really happened. Separately, real
decoders turn simulated signals into reports, and tshark reads the same captured frames as the timeline's parsers."""
import json
import struct
import subprocess
import sys
import tempfile
import time
import zlib
from pathlib import Path

import numpy as np

from common import RES, Report, plt
from params import ROOT

sys.path.insert(0, str(ROOT))
from timeline import adapters as A  # noqa: E402
from timeline import collect, view  # noqa: E402
from timeline.store import Store, followers, metres, repeats  # noqa: E402

T0 = 1797202800.0                      # Mon 14 Dec 2026 00:00 in Budapest: the invented week
DAY = 86400.0
SET = 1.8, 2.5, 4.83                   # days into the week at which somebody or a time server sets a clock
HOME, CAFE, WORK, PARK = (47.5, 19.05), (47.512, 19.072), (47.47, 19.10), (47.53, 19.00)
SOURCES = dict(aircraft="dump1090", sensors="rtl_433", bearings="kraken", aprs="aprs", modem="modem", wifi="pcap", bluetooth="pcap", mesh="meshtastic", remotes="flipper", tags="proxmark")


# ---------------------------------------------------------------- frames as the capture programs write them
def beacon(mac, ssid, mhz, dbm, good=True, kind=0x80):
    tap = struct.pack("<BBHIBBHHb", 0, 0, 15, 0x2E, 0x10 | (0 if good else 0x40), 12, mhz, 0xA0, dbm)
    a = bytes.fromhex(mac.replace(":", ""))
    p = bytes([kind, 0, 0, 0]) + b"\xff" * 6 + a + a + b"\x10\x00" + bytes(8) + b"\x64\x00\x11\x00" + bytes([0, len(ssid)]) + ssid + b"\x01\x04\x82\x84\x8b\x96"
    return tap + p + struct.pack("<I", zlib.crc32(p))


def advert(mac, random, name=b"", chan=37, dbm=-60, good=True, maker=None, pdu=0):
    a = bytes.fromhex(mac.replace(":", ""))[::-1]
    d = b"\x02\x01\x06" + (bytes([len(name) + 1, 9]) + name if name else b"") + (b"\x05\xff" + struct.pack("<H", maker) + b"\x01\x02" if maker is not None else b"")
    b = a + d
    air = b"\xd6\xbe\x89\x8e" + bytes([pdu | (0x40 if random else 0), len(b)]) + b + b"\x11\x22\x33"
    pay = bytes([10, 1 if good else 0, chan, -dbm]) + struct.pack("<HI", 7, 123456) + air
    return bytes([6]) + struct.pack("<HBHB", len(pay), 3, 99, 2) + pay


def pcap_file(link, frames):
    return struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, link) + b"".join(
        struct.pack("<IIII", int(t), int(t % 1 * 1e6), len(f), len(f)) + f for t, f in frames)


# ---------------------------------------------------------------- the week
class Week:
    """What really happens, and what the radio programs then print."""

    def __init__(self, seed=11):
        self.rng = np.random.default_rng(seed)
        self.path = self._path()
        self.pt, self.pa, self.po = (np.array(q) for q in zip(*self.path))
        self.events = []                                        # (true time, source, make(stamp) -> line or frame, key, needs a stamp)
        self.on = [(T0 + d * DAY + 7 * 3600, T0 + d * DAY + 23.2 * 3600) for d in range(7)]      # the sled runs from 7:00 to 23:12
        self._things()
        self.events.sort(key=lambda q: q[0])

    def _path(self):
        p = []
        for d in range(7):
            h = lambda x: T0 + d * DAY + x * 3600
            if d < 5:
                p += [(h(0), *HOME), (h(8), *HOME), (h(8.4), *WORK), (h(17), *WORK), (h(17.3), *CAFE), (h(18.2 if d % 2 else 17.6), *CAFE), (h(18.6), *HOME), (h(24) - 1, *HOME)]
            else:
                p += [(h(0), *HOME), (h(11), *HOME), (h(11.5), *PARK), (h(14), *PARK), (h(14.5), *HOME), (h(24) - 1, *HOME)]
        return p

    def at(self, t):
        return float(np.interp(t, self.pt, self.pa)), float(np.interp(t, self.pt, self.po))

    def near(self, t, place, m=150):
        return metres(*self.at(t), *place) < m

    def _add(self, src, every, t0, t1, make, key, place=None, reach=150):
        """Reports about every `every` seconds between t0 and t1, where the sled is on and, if a place is given, near it."""
        n = int((t1 - t0) / every)
        for t in np.sort(self.rng.uniform(t0, t1, n)):
            t = float(t)
            if any(a < t < b for a, b in self.on) and (place is None or self.near(t, place, reach)):
                self.events.append((t, src, make(t), key))

    def _things(self):
        r, end = self.rng, T0 + 7 * DAY
        mac = lambda first=None: ":".join(f"{b:02x}" for b in ([first if first is not None else int(r.integers(0, 64)) * 4] + list(r.integers(0, 256, 5))))
        ble_ = lambda m, rnd, name=b"", maker=None: lambda t: lambda s: (272, s, advert(m, rnd, name, int(r.integers(37, 40)), int(r.integers(-95, -45)), maker=maker))
        self.rotating = set()
        # neighbours' networks: always there
        for place, tag, n in ((HOME, "home", 9), (WORK, "office", 14), (CAFE, "cafe", 5), (PARK, "park", 2)):
            for i in range(n):
                m, ch = mac(), int(r.choice([2412, 2437, 2462, 5180]))
                self._add("wifi", 40, T0, end, lambda t, m=m, ch=ch, q=f"{tag}-net-{i}".encode(): lambda s: (127, s, beacon(m, q, ch, int(r.integers(-90, -40)))), ("wifi", m), place)
        # a beacon that comes past home on three evenings, and one that comes once
        self.visitor, self.once = mac(0xC6), mac(0xD2)
        for d, h, n in ((1, 19.5, 25), (3, 20.1, 40), (5, 21.0, 15)):
            t = T0 + d * DAY + h * 3600
            self._add("bluetooth", 5, t, t + n * 60, ble_(self.visitor, True, b"VAN-7"), ("ble", self.visitor), HOME)
        self._add("bluetooth", 5, T0 + 2 * DAY + 20 * 3600, T0 + 2 * DAY + 20.5 * 3600, ble_(self.once, True, b"once"), ("ble", self.once), HOME)
        # a tag that travels with the sled, from Tuesday
        self.tag = mac(0xE4)
        self._add("bluetooth", 20, T0 + DAY + 12 * 3600, end, ble_(self.tag, True, b"", 0x0075), ("ble", self.tag))
        # passers-by with rotating addresses: a new one every 15 minutes each
        for _ in range(900):
            t, m = float(r.uniform(T0, end)), mac(int(r.integers(0x40, 0x80)))
            self.rotating.add(m)
            self._add("bluetooth", 8, t, t + 900 * r.random(), ble_(m, True, b"", 0x004C), ("ble", m))
        # sensors at home and at work; a car's tyre sensors on two days at the cafe
        for i, (place, every) in enumerate(((HOME, 60), (HOME, 60), (WORK, 60), (PARK, 90))):
            rec = lambda t, i=i: lambda s: json.dumps(dict(time=f"{s:.6f}", model="Nexus-TH", id=100 + i, channel=1, temperature_C=round(20 + i + 3 * np.sin(t / 14000), 1), humidity=40 + i, freq=433.92, rssi=-8.1, snr=15.0))
            self._add("sensors", every, T0, end, rec, ("sensor", f"Nexus-TH/{100 + i}/1"), place)
        self.car = "Toyota/fb26ac5a"
        for d in (1, 3):
            t = T0 + d * DAY + 17.4 * 3600
            self._add("sensors", 40, t, t + 1500, lambda t: lambda s: json.dumps(dict(time=f"{s:.6f}", model="Toyota", type="TPMS", id="fb26ac5a", pressure_PSI=33.5, freq1=433.9, rssi=-6.0)), ("sensor", self.car), CAFE)
        # aircraft crossing in straight lines
        self.planes = {}
        for i in range(260):
            icao, t = f"{int(r.integers(0x400000, 0x4FFFFF)):06X}", float(r.uniform(T0, end))
            a, off = r.uniform(0, 2 * np.pi), r.uniform(-60e3, 60e3)
            def pos(q, a=a, off=off, t=t):
                s = 230 * (q - t) - 100e3
                return 47.5 + (s * np.cos(a) - off * np.sin(a)) / 110574, 19.05 + (s * np.sin(a) + off * np.cos(a)) / (111320 * np.cos(np.radians(47.5)))
            self.planes[icao] = pos
            def msg(q, icao=icao, i=i, pos=pos):
                la, lo = pos(q)
                if i % 3 and r.random() < .3:
                    return lambda s: f"MSG,1,1,1,{icao},1,2026/12/14,00:00:00.000,2026/12/14,00:00:00.000,SIM{i:03d}  ,,,,,,,,,,,"
                return lambda s: f"MSG,3,1,1,{icao},1,2026/12/14,00:00:00.000,2026/12/14,00:00:00.000,,35000,,,{la:.5f},{lo:.5f},,,0,0,0,0"
            self._add("aircraft", 1.5, t, t + 870, msg, ("aircraft", icao))
        # a transmitter 1.5 km from home, heard by the KrakenSDR in the evenings
        self.tx = (HOME[0] + .009, HOME[1] + .015)
        def ray(t):
            la, lo = self.at(t)
            true = np.degrees(np.arctan2((self.tx[1] - lo) * np.cos(np.radians(la)), self.tx[0] - la)) % 360
            head = 40.0
            return lambda s: f"{int(s * 1000)}, {(true - head + r.normal(0, 2)) % 360:.1f}, {r.uniform(3, 9)}, {r.uniform(-60, -40):.1f}, 446006000, UCA, 436, sled, {la}, {lo}, {head}, {head}, GPS, R, R, R, R" + ", 0.10" * 360
        for d in range(7):
            self._add("bearings", 15, T0 + d * DAY + 19 * 3600, T0 + d * DAY + 21 * 3600, ray, ("bearing", "446.006 MHz"))
        # APRS stations, mesh nodes, cell towers, remotes, a tag held to the Proxmark3
        for i in range(8):
            la, lo = 47.5 + r.normal(0, .12), 19.05 + r.normal(0, .15)
            dm = lambda v, w: f"{int(v):0{w}d}{v % 1 * 60:05.2f}"
            self._add("aprs", 900, T0, end, lambda t, i=i, la=la, lo=lo: lambda s: f"HG5SIM-{i}>APRS,WIDE1-1:!{dm(la, 2)}N/{dm(lo, 3)}E>simulated", ("aprs", f"HG5SIM-{i}"))
            num = 0xA1B20000 + i
            self._add("mesh", 900, T0, end, lambda t, num=num, la=la, lo=lo, i=i: lambda s: json.dumps({"from": num, "to": 4294967295, "fromId": f"!{num:08x}", "rxRssi": -100, "hopLimit": 2, "hopStart": 3,
                      "decoded": {"portnum": "POSITION_APP", "position": {"latitude": la / 2 + 23.75, "longitude": lo / 2 + 9.525}}}), ("mesh", f"!{num:08x}"))
        for place, cell in ((HOME, 0x81EF7D0), (WORK, 0x81EF8A1), (CAFE, 0x81EF9B2), (PARK, 0x81EFAC3)):
            self._add("modem", 30, T0, end, lambda t, c=cell: lambda s: f'+QENG: "servingcell","NOCONN","LTE","FDD",216,30,{c:X},78,1300,3,5,5,1806,-88,-8,-58,15,30', ("cell", f"216-30-{cell}"), place, 3000)
        self._add("remotes", 3 * 3600, T0, end, lambda t: lambda s: "Princeton 24bit", ("remote", "Princeton 24 bit"))
        for d in (0, 4):
            self._add("tags", 5, T0 + d * DAY + 20 * 3600, T0 + d * DAY + 20 * 3600 + 30, lambda t: lambda s: "[+]  UID: 04 A1 B2 C3 D4 E5 F6 ", ("tag", "04A1B2C3D4E5F6"))
        # position every 4.27 s, not inside the office
        for a, b in self.on:
            for q in np.arange(a + 40, b, 4.27):
                if not self.near(q, WORK, 60):
                    fix = np.floor(q)                           # the answer carries the fix of the last full second
                    la, lo = self.at(fix)
                    g = time.gmtime(fix)
                    line = f"+QGPSLOC: {time.strftime('%H%M%S', g)}.00,{la + r.normal(0, 2e-5):.5f},{lo + r.normal(0, 3e-5):.5f},0.9,120.0,3,0.0,0.0,0.0,{time.strftime('%d%m%y', g)},09"
                    self.events.append((float(q), "modem", lambda s, line=line: line, None))


class Clocks:
    """True time -> what each clock shows. The collector is restarted (rebooted) every morning."""

    def __init__(self, week, rng):
        self.boots = week.on
        self.rng = rng

    def boot(self, t):
        return next(i for i, (a, b) in enumerate(self.boots) if a <= t <= b + 60)

    def mono(self, t):
        i = self.boot(t)
        return 1000.0 + (t - self.boots[i][0]) * (1 + 18e-6)

    def system(self, t):                                        # the collecting computer: 7.4 s slow until Wednesday 12:00, when it finds a time server
        return t - 7.4 + (t - T0) * 5e-6 if t < T0 + SET[1] * DAY else t + .02

    def linux(self, t):                                         # the Linux machine with KrakenSDR, Wi-Fi, Bluetooth: set twice, 40 ppm fast in between
        if t < T0 + SET[0] * DAY:
            return t + 94 + (t - T0) * 40e-6
        if t < T0 + SET[2] * DAY:
            return t + .01 + (t - T0 - SET[0] * DAY) * 40e-6
        return t - 3600 + (t - T0) * 40e-6                      # somebody set it an hour wrong


def replay(week, store, seed=12, damage=.01):
    """Push the week through the timeline's own collector session. Returns the truth for each arrival and some counts."""
    rng = np.random.default_rng(seed)
    ck = Clocks(week, rng)
    own = dict(sensors=ck.system, bearings=ck.linux, wifi=ck.linux, bluetooth=ck.linux)
    # stalls: for 5 to 40 s nothing gets through, then everything at once. Dropouts: the USB link is gone, reports are lost
    stalls = {s: [(a, a + rng.uniform(5, 40)) for a in rng.uniform(T0, T0 + 7 * DAY, 60)] for s in SOURCES}
    drops = [(a, a + rng.uniform(20, 180)) for a in rng.uniform(T0, T0 + 7 * DAY, 12)]
    arr, lost = [], 0
    for t, src, make, key in week.events:
        if any(a < t < b for a, b in drops):
            lost += 1
            continue
        slow = dict(bearings=.25, modem=.08).get(src, .03)
        at = t + slow + rng.exponential(.06)
        for a, b in stalls[src]:
            if a < at < b:
                at = b + rng.uniform(0, .05)
        arr.append((at, src, make(own[src](t) if src in own else None), key, t))
    arr.sort(key=lambda q: q[0])
    truth, damaged, dropped, hurt = {}, 0, 0, []
    ses, boot = None, None
    for at, src, item, key, t in arr:
        b = ck.boot(at)
        m, u = ck.mono(at), ck.system(at)
        if b != boot:
            if ses:
                ses.beat(last_m, last_u, last=True)
            boot, ses = b, collect.Session(store, f"boot-{b}")
        if isinstance(item, str) and rng.random() < damage:     # a line cut off, as when a buffer overflows
            damaged += 1
            item = item[:int(rng.integers(1, len(item)))]
            hurt.append((src, m))
        elif key:
            truth[src, m] = (t, key)
        try:
            ses.take(src, SOURCES[src], m, item if not isinstance(item, str) else item.encode(), u)
        except A.BAD:
            dropped += 1
        ses.beat(m, u, every=300)              # live it is every 5 s; the result is the same
        last_m, last_u = m, u
    ses.beat(last_m, last_u, last=True)
    return truth, dict(reports=len(arr), lost=lost, damaged=damaged, dropped=dropped, hurt=set(hurt)), ck


# ---------------------------------------------------------------- real programs
def capture_calls(module):
    """Record what the decoders that s05 starts print."""
    outs, orig = [], module.run

    def run(cmd, *a, **k):
        cmd = [*cmd, "-A"] if cmd[0] == "multimon-ng" else cmd
        if cmd[0] == "multimon-ng":
            cmd = [*cmd[:-2], "-A", cmd[-2]]
        if cmd[0] == "rtl_433":
            cmd = [*cmd, "-M", "time:unix:usec", "-M", "level"]
        r = orig(cmd, *a, **k)
        outs.append(r.stdout)
        return r
    module.run = run
    return outs


def cpr(lat, lon, odd):
    """Compact position of an airborne ADS-B message (DO-260B)."""
    nl = lambda x: int(2 * np.pi / np.arccos(1 - (1 - np.cos(np.pi / 30)) / np.cos(np.radians(abs(x))) ** 2))
    dlat = 360 / (60 - odd)
    yz = int(np.floor(2 ** 17 * (lat % dlat) / dlat + .5))
    rlat = dlat * (yz / 2 ** 17 + np.floor(lat / dlat))
    dlon = 360 / max(nl(rlat) - odd, 1)
    return yz % 2 ** 17, int(np.floor(2 ** 17 * (lon % dlon) / dlon + .5)) % 2 ** 17


def real_decoders():
    """Simulated signals -> rtl_433, multimon-ng, dump1090 -> parser. Returns three (passed, text)."""
    import s05_receivers as R
    outs = capture_calls(R)
    R.sensor(-95, temp=21.7, hum=48)
    o = [r for ln in outs[-1].decode().splitlines() for r in A.rtl_433(ln)]
    a = bool(o) and all(q.info["temperature_C"] == 21.7 and q.stamp and abs(q.stamp - time.time()) < 3600 and q.mhz for q in o)
    R.aprs(-105)
    o = [r for ln in outs[-1].decode(errors="replace").splitlines() for r in A.aprs(ln)]
    b = bool(o) and o[0].key == "SLED-1" and abs(o[0].lat - 47.5) < 1e-4 and abs(o[0].lon - 19.05) < 1e-4
    # raw Mode S frames -> dump1090 -> its BaseStation port -> the timeline's own TCP reader
    icao, frames = 0x4B1234, []
    for odd in (0, 1, 0, 1):
        y, x = cpr(47.61, 19.22, odd)
        bits = f"{17:05b}{5:03b}{icao:024b}" + f"{11:05b}000" + f"{(38000 + 1000) // 25 >> 4:07b}1{(38000 + 1000) // 25 & 15:04b}" + f"0{odd}{y:017b}{x:017b}"
        d = [int(c) for c in bits]
        frames.append(f"*{int(bits + f'{R.crc24(d + [0] * 24):024b}', 2):028X};\n")
    import socket
    import threading
    free = [socket.socket() for _ in range(6)]
    for q in free:
        q.bind(("127.0.0.1", 0))
    ports = [str(q.getsockname()[1]) for q in free]
    for q in free:
        q.close()
    p = subprocess.Popen(["dump1090-mutability", "--net-only", "--quiet", "--net-bind-address", "127.0.0.1", "--net-ri-port", ports[0], "--net-ro-port", ports[1], "--net-sbs-port", ports[2],
                          "--net-bi-port", ports[3], "--net-bo-port", ports[4]], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            store, stop = Store(Path(tmp) / "t.db"), threading.Event()
            time.sleep(1)
            def feed():
                time.sleep(1)
                with socket.create_connection(("127.0.0.1", int(ports[0]))) as s:
                    for f in frames:
                        s.sendall(f.encode())
                        time.sleep(.2)
                    time.sleep(1)
                stop.set()
            threading.Thread(target=feed).start()
            collect.run(store, dict(source=dict(aircraft=dict(format="dump1090", tcp=f"127.0.0.1:{ports[2]}"))), stop)
            q = store.db.execute("select key, own_lat, own_lon from obs join entity on entity.id=entity").fetchone()
            c = bool(q) and q["key"] == "4B1234" and q["own_lat"] is not None and metres(q["own_lat"], q["own_lon"], 47.61, 19.22) < 20
            store.close()
    finally:
        p.kill()
    return a, b, c


def against_tshark(n=300, seed=13):
    """The same random frames through the timeline's parsers and through tshark. Returns the number of differences, and frames."""
    rng = np.random.default_rng(seed)
    mac = lambda: ":".join(f"{b:02x}" for b in rng.integers(0, 256, 6))
    wifi_, ble_ = [], []
    for i in range(n):
        good = bool(rng.random() < .8)
        wifi_.append((T0 + i, beacon(mac(), b"net %d" % rng.integers(1000), int(rng.choice([2412, 5180, 5955])), int(rng.integers(-95, -20)), good, int(rng.choice([0x80, 0x50, 0x40, 0x08])))))
        ble_.append((T0 + i, advert(mac(), bool(rng.random() < .7), b"dev%d" % i if i % 2 else b"", int(rng.integers(37, 40)), int(rng.integers(-95, -20)), good, int(rng.integers(0, 3000)) if i % 3 else None, int(rng.choice([0, 2, 4, 6])))))
    bad = 0
    with tempfile.TemporaryDirectory() as tmp:
        def shark(link, frames, fields, keep):
            f = Path(tmp) / "x.pcap"
            f.write_bytes(pcap_file(link, frames))
            o = subprocess.run(["tshark", "-r", str(f), "-Y", keep, "-T", "fields", "-E", "separator=|", *[q for x in fields for q in ("-e", x)]], capture_output=True, text=True, check=True).stdout
            return [ln.split("|") for ln in o.splitlines()], [r for _, s, b in A.pcap(open(f, "rb").read) for r in A.FRAMES[link](b, s)]
        w, mine = shark(127, wifi_, ["wlan.bssid", "wlan.ssid", "radiotap.channel.freq", "radiotap.dbm_antsignal", "frame.time_epoch"],
                        "(wlan.fc.type_subtype==8 || wlan.fc.type_subtype==5) && radiotap.flags.badfcs==0")
        ssid = lambda s: bytes.fromhex(s).decode() if s and " " not in s and len(s) % 2 == 0 else s
        bad += abs(len(w) - len(mine)) + sum((x[0], ssid(x[1]), float(x[2]), float(x[3])) != (o.key, o.name, o.mhz, o.rssi) or abs(tstamp(x[4]) - o.stamp) > 1e-5 for x, o in zip(w, mine))
        count = len(mine)
        w, mine = shark(272, ble_, ["btle.advertising_address", "btcommon.eir_ad.entry.device_name", "nordic_ble.rssi", "nordic_ble.channel", "btle.advertising_header.randomized_tx", "btcommon.eir_ad.entry.company_id"], "nordic_ble.crcok==1 && btle.advertising_address")
        ch = {37: 2402., 38: 2426., 39: 2480.}
        bad += abs(len(w) - len(mine)) + sum((x[0], x[1], float(x[2]), ch[int(x[3])], x[4] in ("1", "True"), int(x[5], 0) if x[5] else None) != (o.key, o.name, o.rssi, o.mhz, o.info["address"] != "public", o.info.get("company"))
                                             for x, o in zip(w, mine))
        count += len(mine)
    return bad, count


def tstamp(s):
    if s.replace(".", "").isdigit():
        return float(s)
    from datetime import datetime
    return datetime.fromisoformat(s.replace("Z", "+00:00")[:26] + "+00:00").timestamp()


# ---------------------------------------------------------------- comparison
def main():
    r = Report("s10_timeline", "Shared timeline", "timeline/ fed with a simulated week in each radio program's own format; rtl_433, multimon-ng, dump1090 and tshark")
    m = plt()
    wk = Week()
    with tempfile.TemporaryDirectory() as tmp:
        st = Store(Path(tmp) / "week.db")
        t = time.time()
        truth, n, ck = replay(wk, st)
        took = time.time() - t
        rows = st.db.execute("select o.*, e.kind, e.key from obs o join entity e on e.id=o.entity").fetchall()
        err, bound, naive, perr, pbound, src = [], [], [], [], [], []
        for q in rows:
            parser, s = q["source"].split(":")
            w = truth.get((s, q["m0"]))
            if w is None:
                continue
            err.append(q["t0"] - w[0])
            bound.append(q["t_err"])
            src.append(s)
            naive.append((q["s0"] if q["s0"] is not None else ck.system(w[0]) + q["m0"] - ck.mono(w[0])) - w[0])
            if q["lat"] is not None:
                perr.append(metres(q["lat"], q["lon"], *wk.at(w[0])))
                pbound.append(q["pos_err"])
        err, bound, naive, perr, pbound, src = map(np.array, (err, bound, naive, perr, pbound, src))
        timed = np.isin(src, ["sensors", "bearings", "wifi", "bluetooth"])
        A_ = np.abs(err)
        p99 = float(np.percentile(A_[timed], 99))
        r.add("OK" if p99 < .5 else "FAULT", "time error where the program stamps its reports (sensors, bearings, Wi-Fi, Bluetooth), 99 % of rows", f"{p99:.2f} s", "0.5 s",
              f"clocks up to an hour wrong; without the correction half of them are off by more than {np.median(np.abs(naive[timed])):.0f} s, the worst by {np.abs(naive[timed]).max():.0f} s")
        when = np.array([truth[q["source"].split(":")[1], q["m0"]][0] for q in rows if (q["source"].split(":")[1], q["m0"]) in truth])
        close = timed & np.any([np.abs(when - T0 - d * DAY) < 300 for d in SET], axis=0)
        r.add("OK" if A_[close].max() < 1 else "FAULT", "stamped rows within 5 minutes of a clock being set, worst", f"{A_[close].max():.2f} s in {close.sum()} rows", "1 s",
              f"two clocks set {len(SET)} times, by up to an hour; worst anywhere {A_[timed].max():.1f} s")
        stalled = float(np.percentile(A_[~timed], 99))
        r.add("OK" if stalled < 1 else "RISK", "time error where it does not (aircraft, APRS, mesh, cells, remotes, tags), 99 % of rows", f"{stalled:.2f} s", "1 s",
              f"worst {A_[~timed].max():.0f} s: a USB stall cannot be seen without a stamp")
        honest = float((A_[timed] <= bound[timed]).mean())
        r.add("OK" if honest > .99 else "FAULT", "stamped rows whose error is within the error the log states", f"{honest * 100:.1f} %", "99 %", f"typical stated error {np.median(bound[timed]):.2f} s")
        ph = float((perr <= pbound).mean())
        r.add("OK" if ph > .99 else "FAULT", "rows whose sled position is within the error the log states", f"{ph * 100:.1f} %", "99 %", f"half within {np.median(perr):.0f} m, 99 % within {np.percentile(perr, 99):.0f} m; {len(perr) / len(err) * 100:.0f} % of rows have a position")
        want = {k for _, k in truth.values()}
        got = {(q["kind"], q["key"]) for q in rows}
        r.add("OK" if want == got else "FAULT", "things heard, all found and none invented", f"{len(want & got)} of {len(want)} found, {len(got - want)} invented", "all, 0",
              f"{n['reports']} reports, {n['damaged']} cut off in the middle, of which {n['dropped']} were recognised as damaged")
        planes = [metres(q["own_lat"], q["own_lon"], *wk.planes[q["key"]](q["t0"])) for q in rows if q["kind"] == "aircraft" and q["own_lat"] is not None and ("aircraft", q["m0"]) in truth]
        r.add("OK" if np.percentile(planes, 95) < 1000 else "RISK", "aircraft plotted against where they were at the logged time, 95 %", f"{np.percentile(planes, 95):.0f} m", "1000 m", "230 m/s; position reports share a row for 10 s")
        since, until = T0, T0 + 7 * DAY
        rp = repeats(st, since, until, *HOME)
        back = {q["key"] for q in rp if not q["resident"] and q["kind"] in ("ble", "sensor")}
        r.add("OK" if back == {wk.visitor} else "FAULT", "“what appeared here twice this week?” asked at home", f"{len(back & {wk.visitor})} of 1 found, {len(back - {wk.visitor})} wrong", "1, 0",
              f"a van's beacon on three evenings; {len([q for q in rp if q['resident']])} things that are always there set aside, {len(wk.rotating)} rotating phone addresses ignored")
        nv = next((len(q["visits"]) for q in rp if q["key"] == wk.visitor), 0)
        r.add("OK" if nv == 3 else "FAULT", "visits counted for that beacon", nv, "3")
        fo = {q["key"] for q in followers(st, since, until)}
        r.add("OK" if fo == {wk.tag} else "FAULT", "“what travels with me?”", f"{len(fo & {wk.tag})} of 1 found, {len(fo - {wk.tag})} wrong", "1, 0", "a tag hidden with the sled from Tuesday noon, heard at three or more places over 1 km apart")
        brg = [q["bearing"] for q in rows if q["bearing"] is not None]
        la, lo = HOME
        true = np.degrees(np.arctan2((wk.tx[1] - lo) * np.cos(np.radians(la)), wk.tx[0] - la)) % 360
        r.add("OK" if abs(np.mean(brg) - true) < 1 else "FAULT", "bearing of a fixed transmitter, turned to true north", f"{np.mean(brg):.1f} deg", f"{true:.1f} deg", "the array points 40 degrees")
        size = (Path(tmp) / "week.db").stat().st_size
        page = view.page(st, since, until, "Simulated week. None of this was received.")
        if len(sys.argv) > 1:
            Path(sys.argv[1]).write_text(page)
        r.add("INFO", "speed and size", f"{n['reports'] / took:.0f} reports a second on one core", "", f"the week makes {len(rows)} rows, a log of {size / 1e6:.0f} MB and a page of {len(page) / 1e6:.1f} MB")
        r.value("rows", len(rows))
        st.close()
    a, b, c = real_decoders()
    r.add("OK" if a else "FAULT", "simulated 433 MHz signal → rtl_433 → timeline", "logged with its temperature and time" if a else "lost")
    r.add("OK" if b else "FAULT", "simulated APRS signal → multimon-ng → timeline", "logged with its position" if b else "lost")
    r.add("OK" if c else "FAULT", "aircraft frames → dump1090 → its network port → timeline", "logged with its position" if c else "lost")
    bad, cnt = against_tshark()
    r.add("OK" if not bad and cnt > 200 else "FAULT", "Wi-Fi and Bluetooth frames read the same as by tshark", f"{cnt - bad} of {cnt}", "all", "frames with failed checksums and of unused kinds were mixed in; neither side reads those")

    fig, ax = m.subplots(1, 2, figsize=(10, 3.2))
    for x, lab in ((np.abs(naive[timed]), "as stamped by each program"), (A_[timed], "in the timeline")):
        x = np.sort(np.maximum(x, 1e-3))
        ax[0].semilogx(x, np.arange(1, len(x) + 1) / len(x), label=lab)
    ax[0].set(title="Time error of stamped reports", xlabel="s", ylabel="share of rows below")
    ax[0].legend()
    x = np.sort(np.maximum(perr, .1))
    ax[1].semilogx(x, np.arange(1, len(x) + 1) / len(x), label="error")
    x = np.sort(pbound)
    ax[1].semilogx(x, np.arange(1, len(x) + 1) / len(x), label="error the log states")
    ax[1].set(title="Sled position attached to each row", xlabel="m")
    ax[1].legend()
    fig.tight_layout()
    fig.savefig(RES / "timeline.png")
    r.save()


if __name__ == "__main__":
    main()
