"""One parser per radio. Each turns a program's own output into Obs records and nothing else.

Text parsers take one line, packet parsers one captured frame. They return a list, which is empty for lines that
carry nothing, and raise ValueError (or KeyError, IndexError) on damaged input, which the caller counts.

What is left out on purpose: phones' Wi-Fi probe requests, the text of messages, and the codes of remote controls.
The timeline records that something was there, not what people said or how to open their door."""
import calendar
import json
import re
import struct
from dataclasses import dataclass, field


@dataclass
class Obs:
    kind: str
    key: str                       # identity within the kind
    name: str = ""
    stable: bool = True            # False: the identity changes or is shared, so "seen again" means nothing
    stamp: float | None = None     # the program's own time, s since 1970 on its clock
    lat: float | None = None       # where the THING says it is, not where the sled is
    lon: float | None = None
    mhz: float | None = None
    rssi: float | None = None      # dBm, or dB where the program has no absolute scale
    bearing: float | None = None   # degrees from true north
    info: dict = field(default_factory=dict)


@dataclass
class Fix:
    """The sled's own position, from the modem."""
    stamp: float                   # UTC of the fix
    lat: float
    lon: float
    err: float                     # m


def _num(s):
    s = s.strip()
    return float(s) if s not in ("", "-") else None


def _place(lat, lon):
    if lat is None or lon is None:
        return None, None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError("position out of range")
    return lat, lon


# ---------------------------------------------------------------- HackRF: dump1090, port 30003 (BaseStation text)
def dump1090(line):
    """The date and time fields are local time without a zone, so they are ignored and arrival time counts."""
    f = line.strip().split(",")
    if f[0] != "MSG":
        return []
    if len(f) != 22 or not re.fullmatch(r"~?[0-9A-F]{6}", f[4]):
        raise ValueError("not a BaseStation line")
    lat, lon = _place(_num(f[14]), _num(f[15]))
    info = {k: v for k, v in (("altitude_ft", _num(f[11])), ("speed_kt", _num(f[12])), ("track", _num(f[13])), ("squawk", f[17].strip())) if v not in (None, "")}
    return [Obs("aircraft", f[4], f[10].strip(), not f[4].startswith("~"), lat=lat, lon=lon, mhz=1090.0, info=info)]


# ---------------------------------------------------------------- KrakenSDR channel or HackRF: rtl_433 -F json -M time:unix:usec -M level
def rtl_433(line):
    if not line.strip():
        return []
    j = json.loads(line)
    if not isinstance(j, dict):
        raise ValueError("not an rtl_433 record")
    if "model" not in j:
        return []
    stamp = None
    if re.fullmatch(r"\d{9,}(\.\d+)?", str(j.get("time", ""))):      # any other form is local time without a zone
        stamp = float(j["time"])
    skip = {"time", "model", "id", "channel", "mic", "mod", "freq", "freq1", "freq2", "rssi", "snr", "noise", "protocol", "code", "data", "raw", "codes", "rows", "key", "button"}
    ident = [str(j[k]) for k in ("id", "channel") if k in j]
    return [Obs("sensor", "/".join([j["model"], *ident]), j["model"], "id" in j, stamp, mhz=j.get("freq", j.get("freq1")), rssi=j.get("rssi"),
                info={k: v for k, v in j.items() if k not in skip and isinstance(v, (int, float, str))})]


# ---------------------------------------------------------------- KrakenSDR: krakensdr_doa, "Kraken App" format (DOA_value.html)
KRAKEN_TRUE_NORTH = False    # True if the array's heading is fixed in the KrakenSDR's settings: then 0 is a heading, not "unknown"


def kraken(line):
    """Fields as written by kraken_sdr_signal_processor.py: ms at the end of the frame, clockwise angle from the array's
    front, confidence, dB, Hz, array, frame length in ms, station, position, heading twice. Heading 0.0 means that it has none."""
    if not line.strip():
        return []
    f = [q.strip() for q in line.split(",")]
    if len(f) < 17 or f[12] != "GPS":
        raise ValueError("not a Kraken App line")
    angle, conf, hz, heading = float(f[1]) % 360, float(f[2]), float(f[4]), float(f[10])
    known = KRAKEN_TRUE_NORTH or heading != 0.0
    return [Obs("bearing", f"{hz / 1e6:.3f} MHz", f"Signal on {hz / 1e6:.3f} MHz", False, float(f[0]) / 1000 - float(f[6]) / 2000, mhz=hz / 1e6, rssi=float(f[3]),
                bearing=(angle + heading) % 360 if known else None, info=dict(array_angle=angle, confidence=round(conf, 2)))]


# ---------------------------------------------------------------- Airspy HF+: multimon-ng -a AFSK1200 -A (APRS, TNC2 text)
_APRS_POS = re.compile(r"(\d\d)([\d ]{2}\.[\d ]{2})([NS])(.)(\d{3})([\d ]{2}\.[\d ]{2})([EW])(.)")


def aprs(line):
    """Uncompressed positions only. Blanked digits (position ambiguity) are read as the middle of the range."""
    m = re.match(r"(?:APRS: )?([A-Z0-9]{1,6}(?:-\d{1,2})?)>([^:]+):(.+)", line.strip())
    if not m:
        return []
    call, _, body = m.groups()
    lat = lon = None
    if body[0] in "!=/@":
        p = _APRS_POS.search(body[:28])
        if p:
            mins = lambda s: float(s.replace(" ", "5", 1).replace(" ", "0"))
            lat = (int(p[1]) + mins(p[2]) / 60) * (1 if p[3] == "N" else -1)
            lon = (int(p[5]) + mins(p[6]) / 60) * (1 if p[7] == "E" else -1)
            lat, lon = _place(lat, lon)
    what = "position" if lat is not None else {":": "message", ">": "status", "T": "telemetry"}.get(body[0], "packet")
    return [Obs("aprs", call, call, lat=lat, lon=lon, info=dict(packet=what))]        # the frequency is a setting, and not in the text


# ---------------------------------------------------------------- modem EG25-G: AT command answers
def modem(line):
    s = line.strip()
    if s.startswith("+QGPSLOC:"):                     # AT+QGPSLOC=2: hhmmss.ss,lat,lon,hdop,altitude,fix,cog,km/h,kn,ddmmyy,satellites
        f = s.split(":", 1)[1].strip().split(",")
        if len(f) != 11:
            raise ValueError("QGPSLOC needs 11 fields")
        h, d = f[0], f[9]
        if not (re.fullmatch(r"\d{6}(\.\d+)?", h) and re.fullmatch(r"\d{6}", d)):
            raise ValueError("QGPSLOC time")
        t = calendar.timegm((2000 + int(d[4:6]), int(d[2:4]), int(d[:2]), int(h[:2]), int(h[2:4]), 0)) + float(h[4:])
        lat, lon = _place(float(f[1]), float(f[2]))
        return [Fix(t, lat, lon, 5.0 * max(float(f[3]), .5))]
    if s.startswith("+QENG:"):
        f = [q.strip().strip('"') for q in s.split(":", 1)[1].split(",")]
        if f[0] == "servingcell":
            f = f[2:]                                 # drop the state
            if not f or f[0] != "LTE":
                return []
        if f[0] == "LTE":                             # FDD/TDD, MCC, MNC, cell (hex), PCI, EARFCN, band, UL, DL, TAC (hex), RSRP, RSRQ, RSSI, SINR
            cell = int(f[4], 16)
            return [Obs("cell", f"{f[2]}-{f[3]}-{cell}", f"Cell {f[2]}-{f[3]}-{cell}", rssi=_num(f[11]),
                        info=dict(pci=int(f[5]), earfcn=int(f[6]), band=int(f[7]), tac=int(f[10], 16)))]
        if f[0].startswith("neighbourcell") and f[1] == "LTE":
            if f[3] == "-":
                return []
            return [Obs("cell", f"pci {f[3]} / earfcn {f[2]}", f"Neighbour cell {f[3]}", False, rssi=_num(f[5]), info=dict(pci=int(f[3]), earfcn=int(f[2])))]
    return []


# ---------------------------------------------------------------- LoRa node: timeline/mesh_bridge.py (Meshtastic packets as JSON)
def meshtastic(line):
    if not line.strip():
        return []
    j = json.loads(line)
    node = j.get("fromId") or f"!{j['from']:08x}"
    d = j.get("decoded", {})
    port = d.get("portnum", "encrypted")
    p, u = d.get("position", {}), d.get("user", {})
    lat, lon = _place(p.get("latitude"), p.get("longitude"))
    what = port.removesuffix("_APP").lower().replace("_", " ")
    return [Obs("mesh", node, u.get("longName", ""), lat=lat, lon=lon, rssi=j.get("rxRssi"), info=dict(packet=what, **({"hops": j["hopStart"] - j["hopLimit"]} if "hopStart" in j and "hopLimit" in j else {})))]


# ---------------------------------------------------------------- Flipper Zero: "subghz rx" on its command line
def flipper(line):
    """Only the protocol's name line, such as "Princeton 24bit". The key lines after it are thrown away here."""
    m = re.fullmatch(r"([A-Z][\w .+/-]{1,30}?) (\d{1,3})\s?bit", line.strip(), re.I)
    return [Obs("remote", f"{m[1]} {m[2]} bit", f"{m[1]} remote", False, mhz=433.92)] if m else []


# ---------------------------------------------------------------- Proxmark3: "hf search" / "lf search"
def proxmark(line):
    m = re.search(r"\bUID:\s*((?:[0-9A-F]{2}\s*){4,10})", re.sub(r"\x1b\[[\d;]*m", "", line))
    if not m:
        return []
    uid = "".join(m[1].split())
    # a 4-byte ISO 14443-A number starting with 08 is random, new at every reading
    return [Obs("tag", uid, f"Tag {uid}", not (len(uid) == 8 and uid.startswith("08")), mhz=13.56)]


# ---------------------------------------------------------------- captured frames
def _ssid(ies):
    i = 0
    while i + 2 <= len(ies):
        n = ies[i + 1]
        if ies[i] == 0:
            return ies[i + 2:i + 2 + n].decode("utf-8", "replace").strip("\0")
        i += 2 + n
    return ""


def wifi(frame, stamp):
    """Radiotap + 802.11. Access points' beacons and probe responses only."""
    ver, _, hlen, present = struct.unpack_from("<BBHI", frame)
    if ver != 0 or hlen > len(frame):
        raise ValueError("not radiotap")
    pos, word = 8, present
    while word >> 31:
        word, = struct.unpack_from("<I", frame, pos)
        pos += 4
    flags, mhz, rssi = 0, None, None
    for bit, size, align in ((0, 8, 8), (1, 1, 1), (2, 1, 1), (3, 4, 2), (4, 2, 2), (5, 1, 1)):
        if present >> bit & 1:
            pos += -pos % align
            if bit == 1:
                flags = frame[pos]
            elif bit == 3:
                mhz = float(struct.unpack_from("<H", frame, pos)[0])
            elif bit == 5:
                rssi = float(struct.unpack_from("<b", frame, pos)[0])
            pos += size
    if flags & 0x40:                                  # failed its checksum
        return []
    p = frame[hlen:]
    if p[0] not in (0x80, 0x50):
        return []
    if len(p) < 38:
        raise ValueError("short beacon")
    mac = p[16:22].hex(":")
    name = _ssid(p[36:len(p) - 4 if flags & 0x10 else len(p)])
    return [Obs("wifi", mac, name or "(hidden network)", stamp=stamp, mhz=mhz, rssi=rssi)]


_ADV_WITH_ADDRESS = {0, 1, 2, 4, 6}                   # ADV_IND, ADV_DIRECT_IND, ADV_NONCONN_IND, SCAN_RSP, ADV_SCAN_IND


def ble(frame, stamp):
    """Nordic nRF Sniffer frames, protocol versions 1 to 3 (pcap link type 272). Advertisements only."""
    ver = frame[3]
    if ver == 1:
        head, pid = 1 + frame[1], frame[6]
    elif ver in (2, 3):
        head, pid = 7, frame[6]
    else:
        raise ValueError("unknown sniffer format")
    if pid not in (2, 6):
        return []
    hlen, flags, chan, rssi = frame[head:head + 4]
    if not flags & 1:                                 # failed its checksum
        return []
    p = frame[head + hlen:]
    if p[:4] != b"\xd6\xbe\x89\x8e" or chan < 37:
        return []
    pdu, n = p[4], p[5]
    body = p[6:6 + n]
    if pdu & 15 not in _ADV_WITH_ADDRESS:
        return []
    if len(body) != n or n < 6:
        raise ValueError("short advertisement")
    mac = body[5::-1].hex(":")
    top = body[5] >> 6
    how = "public" if not pdu & 0x40 else {3: "random static", 1: "rotating", 0: "rotating"}.get(top, "reserved")
    name, i, maker = "", 6, None
    if pdu & 15 != 1:
        while i < n and body[i]:
            ad = body[i + 1:i + 1 + body[i]]
            if ad and ad[0] in (8, 9):
                name = ad[1:].decode("utf-8", "replace")
            elif ad and ad[0] == 0xFF and len(ad) >= 3:
                maker = int.from_bytes(ad[1:3], "little")
            i += 1 + body[i]
    return [Obs("ble", mac, name, how in ("public", "random static"), stamp, mhz={37: 2402.0, 38: 2426.0, 39: 2480.0}[chan], rssi=-float(rssi),
                info=dict(address=how, **({"company": maker} if maker is not None else {})))]


FRAMES = {127: wifi, 272: ble}


def pcap(read):
    """Frames from a classic pcap stream, live or a file: yields (link type, stamp, bytes). read(n) as in a file object."""
    def exactly(n):
        out = b""
        while len(out) < n:
            q = read(n - len(out))
            if not q:
                return None
            out += q
        return out
    h = exactly(24)
    if h is None:
        return
    for end in "<>":
        magic, = struct.unpack(end + "I", h[:4])
        if magic in (0xA1B2C3D4, 0xA1B23C4D):
            break
    else:
        raise ValueError("not a classic pcap stream (for pcapng: tshark -F pcap)")
    unit = 1e-9 if magic == 0xA1B23C4D else 1e-6
    link = struct.unpack(end + "I", h[20:])[0] & 0x0FFFFFFF
    while (q := exactly(16)) is not None:
        s, frac, n, _ = struct.unpack(end + "IIII", q)
        if n > 262144:
            raise ValueError("damaged pcap stream")
        b = exactly(n)
        if b is None:
            return
        yield link, s + frac * unit, b


LINES = dict(dump1090=dump1090, rtl_433=rtl_433, kraken=kraken, aprs=aprs, modem=modem, meshtastic=meshtastic, flipper=flipper, proxmark=proxmark)
RADIO = dict(dump1090="HackRF", rtl_433="KrakenSDR channel", kraken="KrakenSDR", aprs="Airspy HF+", modem="LTE modem", meshtastic="LoRa node",
             flipper="Flipper Zero", proxmark="Proxmark3", wifi="Wi-Fi", ble="BLE sniffer")
# longest usual wait between the radio wave and the program's output, s, for reports without their own time
LAG = dict(dump1090=0.5, rtl_433=0.5, kraken=1.0, aprs=1.0, modem=1.0, meshtastic=2.0, flipper=0.5, proxmark=2.0, wifi=0.3, ble=0.3)
BAD = (ValueError, KeyError, IndexError, TypeError, AttributeError, struct.error)
