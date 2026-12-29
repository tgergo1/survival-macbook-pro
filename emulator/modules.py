"""The sled's finished modules as serial devices: each answers in its maker's documented format over a virtual serial port, and
hears the same virtual world as the software radios. Their own firmware is not run; these are models of its interface."""
import os
import pty
import select
import socket
import struct
import threading
import time
import tty

from .world import globe


class Port:
    """A virtual serial port. While the board has no power the port is gone, as with an unplugged USB serial device."""

    def __init__(self, link):
        self.link, self.fd = str(link), None

    def plug(self, on):
        if on and self.fd is None:
            self.fd, slave = pty.openpty()
            tty.setraw(slave)
            self.name, self.slave = os.ttyname(slave), slave
            if os.path.lexists(self.link):
                os.unlink(self.link)
            os.symlink(self.name, self.link)
            self.fresh()
        elif not on and self.fd is not None:
            if os.path.lexists(self.link):
                os.unlink(self.link)
            os.close(self.slave)
            os.close(self.fd)
            self.fd = None

    def fresh(self):
        pass

    def read(self):
        if self.fd is None or not select.select([self.fd], [], [], 0)[0]:
            return b""
        try:
            return os.read(self.fd, 4096)
        except OSError:
            return b""

    def write(self, b):
        if self.fd is not None and select.select([], [self.fd], [], 0)[1]:      # nobody reads: lost, as on a real port
            try:
                os.write(self.fd, b)
            except OSError:
                pass


class Module(Port):
    """A port with a world behind it. step(t) is called every 50 ms with the world's time while there is power."""

    def __init__(self, link, world):
        super().__init__(link)
        self.w, self.rx, self.said = world, b"", []


class Modem(Module):
    """Quectel EG25-G: GNSS and serving cell, in the words of its AT command manual. It has two ports for commands, the serial
    one behind the sled's FT230X for the timeline and one over its own USB for radios/dock.py. `second` is that other port."""

    def __init__(self, link, world, second=None):
        super().__init__(link, world)
        self.second, self.on_air = Port(second) if second else None, []

    def fresh(self):
        self.gps = self.lte = False
        self.radio, self.joined = True, None        # the real one also starts with its transmitter on
        self.echo, self.sent = True, []

    def plug(self, on):
        had = self.transmits
        super().plug(on)
        if self.transmits != had:                   # power gone is silence too, and power back starts with the transmitter on
            self.on_air.append((time.time() - self.w.start, self.transmits))
        if self.second:
            self.second.plug(on)

    @property
    def transmits(self):
        return self.fd is not None and self.radio

    def step(self, t):
        if self.radio and self.joined is None:
            self.joined = t + 4                     # s to find a cell
        if self.second:
            self.other = getattr(self, "other", b"") + self.second.read()
            while b"\r" in self.other:
                c, self.other = self.other.split(b"\r", 1)
                self.second.write(("\r\n" + self.answer(c.strip().decode("ascii", "replace"), t) + "\r\n").encode())
        self.rx += self.read()
        while b"\r" in self.rx:
            c, self.rx = self.rx.split(b"\r", 1)
            c = c.strip().decode("ascii", "replace")
            if c:
                if self.echo:
                    self.write(c.encode() + b"\r\r\n")
                a = self.answer(c, t)
                self.write(("\r\n" + a + "\r\n").encode())

    def answer(self, c, t):
        self.sent.append(c)
        u = c.upper()
        if u in ("AT", "ATE0", "ATE1"):
            self.echo = u != "ATE0" if u != "AT" else self.echo
            return "OK"
        if u == 'AT+QCFG="NWSCANMODE",3,1':
            self.lte = True
            return "OK"
        if u in ("AT+CFUN=1", "AT+CFUN=4"):
            was, self.radio = self.radio, u.endswith("1")
            if was != self.radio:
                self.joined = None
                self.on_air.append((t, self.radio))
            return "OK"
        if u == "AT+QGPS=1":
            if self.gps:
                return "+CME ERROR: 504"
            self.gps, self.since = True, t
            return "OK"
        if u == "AT+QGPSLOC=2":
            if not self.gps:
                return "+CME ERROR: 505"
            if t - self.since < 12:                 # hot start; a cold one takes half a minute
                return "+CME ERROR: 516"
            q = int(self.w.start + t)               # the fix of the last full second
            x, y, h, v = self.w.sled(q - self.w.start)
            la, lo = globe(x, y)
            g = time.gmtime(q)
            return (f"+QGPSLOC: {time.strftime('%H%M%S', g)}.00,{la:.5f},{lo:.5f},0.9,146.0,3,{h:.1f},{v * 3.6:.1f},{v * 1.944:.1f},{time.strftime('%d%m%y', g)},09\r\n\r\nOK")
        if u == 'AT+QENG="SERVINGCELL"':
            if not self.radio or t < (self.joined or 1e18):
                return '+QENG: "servingcell","SEARCH"\r\n\r\nOK'
            x, y = self.w.sled(t)[:2]
            cell, cx, cy = min(self.w.cells.values(), key=lambda q: (q[1] - x) ** 2 + (q[2] - y) ** 2)
            return f'+QENG: "servingcell","NOCONN","LTE","FDD",216,30,{cell:X},78,1300,3,5,5,1806,-88,-8,-58,15,30\r\n\r\nOK'
        if u.startswith("AT+QENG="):
            return "OK"
        return "ERROR"


class SubGhz(Module):
    """The sled's own 67 x 36 mm board with the Flipper Zero's radio (CC1101) and tag chips. It is not designed yet, and whether
    the Flipper's firmware runs on it is untried. This model speaks the Flipper's command line, which the timeline reads."""

    def fresh(self):
        self.on, self.said, self.next = False, [], None

    def step(self, t):
        self.rx += self.read()
        if self.next is None:
            self.next = t + 6
        while b"\r" in self.rx:
            c, self.rx = self.rx.split(b"\r", 1)
            if c.strip().startswith(b"subghz rx"):
                self.on = True
                self.write(b"Listening at frequency: 433920000 device: 0. Press CTRL+C to stop\r\n")
        if self.on and t > self.next:               # somebody's gate or socket, now and then
            self.next += 25
            self.said.append(t)
            self.write(b"Princeton 24bit\r\nKey:0x00A1B2C3\r\nTe:350us\r\n")


class Um982:
    """Unicore UM982 on the antenna array: heading from two antennas. The messages go into the Linux computer's serial port."""

    def __init__(self, path, world):
        self.path, self.w, self.s, self.blocked, self.last = str(path), world, None, False, -1

    def step(self, t):
        if int(t * 5) == self.last:
            return
        self.last = int(t * 5)
        if self.s is None:
            try:
                self.s = socket.socket(socket.AF_UNIX)
                self.s.connect(self.path)
                self.s.setblocking(False)
            except OSError:
                self.s.close()
                self.s = None
                return
        from scripts.heading_bridge import crc32, nmea
        x, y, h, v = self.w.sled(t)
        la, lo = globe(x, y)
        g, dm = time.gmtime(self.w.start + t), lambda q, n: f"{int(q):0{n}d}{q % 1 * 60:08.5f}"
        hms, dmy = time.strftime("%H%M%S.00", g), time.strftime("%d%m%y", g)
        kind = ("INSUFFICIENT_OBS", "NONE") if self.blocked else ("SOL_COMPUTED", "NARROW_INT")
        body = f"UNIHEADINGA,97,GPS,FINE,2345,{int(t * 1000)},0,0,18,12;{kind[0]},{kind[1]},0.5000,{h:.4f},0.1000,0.0000,0.6000,0.9000,\"999\",30,24,24,20,3,01,3,f3"
        out = f"#{body}*{crc32(body):08x}\r\n"
        if self.last % 5 == 0:
            out += nmea(f"GNRMC,{hms},A,{dm(la, 2)},N,{dm(lo, 3)},E,{v * 1.944:.2f},{h:.1f},{dmy},,,A") + nmea(f"GNGGA,{hms},{dm(la, 2)},N,{dm(lo, 3)},E,1,20,0.7,146.0,M,40.0,M,,")
        try:
            try:
                while self.s.recv(4096):            # Linux echoes what it hears until a program opens the port. Unread, that would stop QEMU
                    pass
            except BlockingIOError:
                pass
            self.s.send(out.encode())
        except BlockingIOError:
            pass
        except OSError:
            self.s = None


class Mesh(Module):
    """The LoRa node with Meshtastic firmware, as the official Python library sees it: protobuf packets behind 0x94 0xC3."""
    NUM = 0xA1B2FFFF

    def fresh(self):
        self.next, self.n, self.said, self.asleep = {k: None for k in self.w.nodes}, 0, [], True

    def put(self, m):
        b = m.SerializeToString()
        self.write(b"\x94\xc3" + struct.pack(">H", len(b)) + b)

    def step(self, t):
        from meshtastic.protobuf import mesh_pb2, portnums_pb2
        self.rx += self.read()
        while (i := self.rx.find(b"\x94\xc3")) >= 0 and len(self.rx) >= i + 4:
            n, = struct.unpack(">H", self.rx[i + 2:i + 4])
            if len(self.rx) < i + 4 + n:
                break
            m = mesh_pb2.ToRadio.FromString(self.rx[i + 4:i + 4 + n])
            self.rx = self.rx[i + 4 + n:]
            if m.want_config_id:
                f = mesh_pb2.FromRadio()
                f.my_info.my_node_num = self.NUM
                self.put(f)
                f = mesh_pb2.FromRadio()
                f.metadata.firmware_version = "2.7.11.virtual"
                self.put(f)
                f = mesh_pb2.FromRadio()
                f.node_info.num = self.NUM
                f.node_info.user.id, f.node_info.user.long_name, f.node_info.user.short_name = f"!{self.NUM:08x}", "Virtual sled", "SLED"
                self.put(f)
                f = mesh_pb2.FromRadio()
                f.channel.index, f.channel.role = 0, 1
                self.put(f)
                f = mesh_pb2.FromRadio()
                f.config_complete_id = m.want_config_id
                self.put(f)
                self.asleep = False
        if self.asleep:
            return
        for i, (k, v) in enumerate(self.w.nodes.items()):
            if self.next[k] is None:
                self.next[k] = t + 3 + 4 * i
            if t > self.next[k]:
                self.next[k] += 21 + i
                self.n += 1
                la, lo = globe(v["x"], v["y"])
                p = mesh_pb2.Position(latitude_i=int(la * 1e7), longitude_i=int(lo * 1e7), altitude=120)
                f = mesh_pb2.FromRadio()
                q = f.packet
                setattr(q, "from", v["num"])
                q.to, q.id, q.rx_time, q.rx_rssi, q.rx_snr, q.hop_limit, q.hop_start = 0xFFFFFFFF, 1000 + self.n, int(self.w.start + t), -101, 6.5, 3, 3
                q.decoded.portnum, q.decoded.payload = portnums_pb2.PortNum.POSITION_APP, p.SerializeToString()
                self.put(f)
                self.said.append((t, k))


# ---------------------------------------------------------------- frames for the Wi-Fi card and the Bluetooth sniffer
def beacon(mac, ssid, chan):
    a = bytes.fromhex(mac.replace(":", ""))
    return bytes([0x80, 0, 0, 0]) + b"\xff" * 6 + a + a + b"\x10\x00" + bytes(8) + b"\x64\x00\x11\x00" + bytes([0, len(ssid)]) + ssid.encode() + b"\x01\x04\x82\x84\x8b\x96\x03\x01" + bytes([chan])


class Air24:
    """Wi-Fi beacons and Bluetooth advertisements: what is near enough is heard."""

    def __init__(self, world):
        self.w, self.last, self.said = world, 0.0, {}

    def near(self, v, t):
        x, y = self.w.sled(t)[:2]
        return v["x"] is None or (v["x"] - x) ** 2 + (v["y"] - y) ** 2 < 160 ** 2

    def step(self, t, relay):
        if t - self.last < 1:
            return
        self.last = t
        for mac, v in self.w.networks.items():
            if self.near(v, t) and relay.send(beacon(mac, v["name"], 6)):
                self.said.setdefault(mac, []).append(t)


class Relay:
    """Host side of the Linux computer's Wi-Fi: beacons in, and tcpdump's capture out to whoever reads the pipe."""

    def __init__(self, port, out):
        self.port, self.out, self.s, self.clients = port, str(out), None, []
        self.server = None

    def send(self, frame):
        s = self.s
        if s is None:
            return False
        try:
            s.sendall(frame.hex().encode() + b"\n")
            return True
        except OSError:
            return False

    def serve(self):
        """One client (the timeline's Wi-Fi command) at a time: its connection opens a new tcpdump in the Linux computer."""
        if os.path.exists(self.out):
            os.unlink(self.out)
        self.server = socket.socket(socket.AF_UNIX)
        self.server.bind(self.out)
        self.server.listen(1)

        def run():
            while True:
                try:
                    c, _ = self.server.accept()
                except OSError:
                    return
                try:
                    s, q = None, b""
                    while not q:                    # QEMU accepts at once, also while Linux is still starting; then nothing comes
                        if s:
                            s.close()
                            time.sleep(1)
                        elif select.select([c], [], [], 1)[0]:
                            raise OSError("the timeline has gone")
                        try:
                            s = socket.create_connection(("127.0.0.1", self.port), 5)
                            s.settimeout(20)
                            q = s.recv(65536)
                        except OSError:
                            pass
                    s.settimeout(None)
                    c.sendall(q)
                    self.s = s
                    while q := s.recv(65536):
                        c.sendall(q)
                except OSError:
                    pass
                finally:
                    self.s = None
                    c.close()
        threading.Thread(target=run, daemon=True).start()


def sniffer_frame(mac, name, chan, dbm):
    """An advertisement as Nordic's sniffer firmware hands it over (protocol version 3)."""
    a = bytes.fromhex(mac.replace(":", ""))[::-1]
    d = b"\x02\x01\x06" + bytes([len(name) + 1, 9]) + name.encode()
    air = b"\xd6\xbe\x89\x8e" + bytes([0x40, len(a + d)]) + a + d + b"\x11\x22\x33"
    pay = bytes([10, 1, chan, -dbm]) + struct.pack("<HI", 7, 123456) + air
    return bytes([6]) + struct.pack("<HBHB", len(pay), 3, 99, 2) + pay


def bluetooth(state_path):
    """Stands in for `tshark -i <sniffer> -F pcap -w -`: ends when the board loses power, as tshark does."""
    import sys

    from .world import Shared, World
    st = Shared(state_path)
    w, out = World(st.read()["start"], st.last.get("seed", 7)), sys.stdout.buffer
    air = Air24(w)
    out.write(struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 272))
    n = 0
    while st.read().get("usb", {}).get("BLE sniffer"):
        t = time.time() - w.start
        for mac, v in w.tags.items():
            if air.near(v, t):
                f, q = sniffer_frame(mac, v["name"], 37 + n % 3, -60), w.start + t
                out.write(struct.pack("<IIII", int(q), int(q % 1 * 1e6), len(f), len(f)) + f)
        out.flush()
        n += 1
        time.sleep(1.1)


def proxmark(state_path):
    """Stands in for `while sleep 1; do pm3 -c "hf search"; done`: a tag is held to the coil for 5 s of every 40."""
    from .world import Shared
    st = Shared(state_path)
    while True:
        time.sleep(2.5)
        if not st.read().get("usb", {}).get("Proxmark3"):
            print("[!!] no Proxmark3 found", flush=True)
        elif (time.time() - st.last["start"]) % 40 < 5:
            print("[+]  UID: 04 A1 B2 C3 D4 E5 F6 \n[+] ATQA: 00 44\n[+]  SAK: 00 [2]", flush=True)
        else:
            print("[!] No known/supported 13.56 MHz tags found", flush=True)


def pipe(path):
    """The timeline's Wi-Fi command on the host: the Linux computer's tcpdump, through the relay."""
    import sys
    s = socket.socket(socket.AF_UNIX)
    s.connect(path)
    while q := s.recv(65536):
        sys.stdout.buffer.write(q)
        sys.stdout.buffer.flush()
