"""True heading for the KrakenSDR: from the UM982 on the antenna array, through gpsd, into the KrakenSDR's own software.

    python scripts/heading_bridge.py --serial /dev/ttyUSB0 --offset 0     feeds udp://127.0.0.1:2950
    gpsd -N -n udp://127.0.0.1:2950                                       and krakensdr_doa reads gpsd

It runs beside the KrakenSDR software (on the sled's Linux computer), or on the Mac with --to <Linux computer>:2950.

Why it is needed: krakensdr_doa takes its heading only from the direction of travel ("track") that gpsd reports, and only above
2 m/s, so an array that stands still has none. The UM982 measures the direction from its first antenna to its second. This
program puts it in the track field and reports a speed of 5 knots, so do not use the speed of this gpsd for anything else.

It fails to "unknown", never to a wrong or an old bearing. krakensdr_doa keeps its last heading until gpsd reports no fix, so
once the heading is gone for longer than HOLD seconds this program reports no fix, and the heading there goes to 0.0, which
means "none". It does the same when the receiver falls silent or is unplugged. A real heading of 0.0 is sent as 0.1 for the same reason.

--offset: degrees to add if the line from antenna 1 to antenna 2 does not point along the array's own zero direction.

Set the UM982 once (then SAVECONFIG): CONFIG COM1 115200, GPRMC COM1 1, GPGGA COM1 1, UNIHEADINGA COM1 0.2.
Standard library only. Tested with real gpsd, but with made-up receiver messages: no UM982 has been connected."""
import argparse
import binascii
import os
import select
import socket
import time

HOLD = 3.0                         # s without a good heading before the KrakenSDR is told that there is none
MAX_SIGMA = 2.0                    # deg: worse than this counts as no heading
FIXED = ("L1_INT", "WIDE_INT", "NARROW_INT", "INS_RTKFIXED")     # solutions with whole-number ambiguities; the others can be degrees off
KNOTS = 5.0                        # 2.6 m/s, above krakensdr_doa's 2 m/s


def nmea(body):
    k = 0
    for c in body.encode():
        k ^= c
    return f"${body}*{k:02X}\r\n"


def nmea_ok(line):
    body, star, given = line[1:].partition("*")
    return line[:1] == "$" and bool(star) and nmea(body)[-4:-2] == given[:2].upper()


def crc32(text):
    """The CRC of Unicore's and NovAtel's ASCII messages: the usual polynomial, but starting at 0 and not inverted."""
    return binascii.crc32(text.encode(), 0xFFFFFFFF) ^ 0xFFFFFFFF


def parse_heading(line):
    """Degrees from true north, or None if the message is damaged or the solution is not good enough."""
    body, star, given = line[1:].partition("*")
    try:
        if line[:1] != "#" or not star or crc32(body) != int(given[:8], 16):
            return None
        f = body.split(";", 1)[1].split(",")
        heading, sigma = float(f[3]), float(f[6])
    except (ValueError, IndexError):
        return None
    good = f[0] == "SOL_COMPUTED" and f[1] in FIXED and 0 <= heading <= 360 and 0 < sigma <= MAX_SIGMA
    return heading if good else None


class Bridge:
    def __init__(self, offset=0.0):
        self.offset, self.heading, self.seen = offset, None, -1e9

    def feed(self, line, now):
        """One line from the receiver at time now (s). Returns the NMEA sentence for gpsd, or None."""
        line = line.strip()
        if line.startswith("#UNIHEADINGA"):
            h = parse_heading(line)
            if h is not None:
                self.heading, self.seen = h, now
            return None
        if not nmea_ok(line):
            return None
        f = line[1:].split("*")[0].split(",")
        known = now - self.seen <= HOLD
        if f[0][2:] == "RMC" and len(f) >= 10:
            if known:
                h = round((self.heading + self.offset) % 360, 1) % 360
                f[7], f[8] = f"{KNOTS:.1f}", f"{h or 0.1:.1f}"
            else:
                f[2], f[7], f[8] = "V", "", ""
                f[12:13] = ["N"] if len(f) > 12 else []
        elif f[0][2:] == "GGA" and len(f) >= 7:
            if not known:
                f[6] = "0"
        else:                      # VTG and the like carry a direction of travel of their own
            return None
        return nmea(",".join(f))


def open_serial(path, baud=115200):
    import termios
    fd = os.open(path, os.O_RDONLY | os.O_NOCTTY)
    a = termios.tcgetattr(fd)
    speed = getattr(termios, f"B{baud}")
    a[0], a[1], a[3], a[4], a[5] = termios.IGNPAR, 0, 0, speed, speed
    a[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
    a[6][termios.VMIN], a[6][termios.VTIME] = 1, 0
    termios.tcsetattr(fd, termios.TCSANOW, a)
    return os.fdopen(fd, "rb", buffering=0)


def no_fix():
    """A sentence that says: no position, no heading. For when the receiver itself is silent."""
    return nmea(time.strftime("GNRMC,%H%M%S.00,V,,,,,,,%d%m%y,,,N", time.gmtime()))


def run(path, send, bridge):
    """Copy the receiver at path to send(sentence) for ever. An unplugged receiver is opened again when it comes back."""
    s, rest, last = None, b"", time.monotonic()        # last: when a sentence last went out
    while True:
        try:
            s = s or open_serial(path)
            if not select.select([s], [], [], 1.0)[0]:
                chunk = b""
            elif not (chunk := s.read(4096)):
                raise OSError("the serial port is gone")
        except OSError:
            if s:
                s.close()
            s, chunk, rest = None, b"", b""
            time.sleep(1)
        *lines, rest = (rest + chunk).split(b"\n")
        rest = rest[-4096:]
        for line in lines:
            if m := bridge.feed(line.decode("ascii", "replace"), time.monotonic()):
                send(m)
                last = time.monotonic()
        if time.monotonic() - last > HOLD:              # nothing usable arrives: say so once a second
            send(no_fix())
            last = time.monotonic() - HOLD + 1


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--serial", required=True)
    p.add_argument("--to", default="127.0.0.1:2950")
    p.add_argument("--offset", type=float, default=0.0)
    a = p.parse_args()
    host, port = a.to.rsplit(":", 1)
    out = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    def send(sentence):
        try:
            out.sendto(sentence.encode(), (host, int(port)))
        except OSError:            # gpsd or the network is not up yet; the next sentence tries again
            pass
    run(a.serial, send, Bridge(a.offset))


if __name__ == "__main__":
    main()
