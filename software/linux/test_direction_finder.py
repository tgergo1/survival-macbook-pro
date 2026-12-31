"""KrakenRF's real receiver chain and direction finder on an emulated KrakenSDR whose five whips stand in the antenna cover.

    python software/linux/test_direction_finder.py --kraken DIR --environment DIR        about three minutes; needs root, Linux, gcc

DIR of --kraken holds heimdall_daq_fw (built) and krakensdr_doa. The receivers' USB plugs, registers and noise source are those of the emulator. What each whip
hears comes from the cover's table, at a lid angle that lies between two of the tabulated ones. A steady transmitter stands in a few
directions in turn; the bearings read from port 8081 must agree with them. The picture of the band must show the transmitter. sled-tune changes the
frequency and back again, after which the bearings must still be right. Then the lid angle is withheld: bearings must stop."""
import argparse
import base64
import json
import multiprocessing
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "software/linux")]
from direction_finder import tables  # noqa: E402
from emulator.usb import devices as D  # noqa: E402

LID, MHZ = 105.0, 434.0
where, noise = multiprocessing.Value("i", 40), multiprocessing.Value("b", 0)      # shared with the five receivers, one process each


class Whip(D.Tuner):
    """A receiver behind one of the cover's whips."""
    table = tables(ROOT / "sim/results/cover_table.npz")[MHZ].at(LID - 90)
    table = table / np.abs(table).max()

    fresh, drift = True, 0.0

    def start(self):
        super().start()
        self.fresh = True

    def bulk(self, length, gone=lambda: False):
        if self.on and self.fresh:                      # the chip's small buffer runs over until somebody reads: the stream begins with the first request
            self.first, self.sent, self.fresh = int(self.now() * self.rate), 0, False
            self.drift = 0.0
        return super().bulk(length, gone)

    def antenna(self, n):
        """Heimdall lines the five receivers up by running one of them a little faster for a moment (registers 0x3E, 0x3F of page 1). That is
        modelled here: `drift` is how many samples it has gained. The sign of that register is the one with which Heimdall's own loop settles."""
        c = (self.demod.get((1, 0x3E), 0) & 0x3F) << 8 | self.demod.get((1, 0x3F), 0)
        c = (c - (1 << 14) if c >> 13 else c) / (1 << 24)
        t = self.first + self.sent + self.drift + np.arange(n) * (1 - c)
        self.drift -= n * c
        if self.board.cal:                              # the same noise in all five, the antennas cut off
            k = np.floor(t).astype(np.int64)
            f, k = (t - k).astype(np.float32), k % (len(D.BANK) - 1)
            return (D.BANK[k] * (1 - f) + D.BANK[k + 1] * f) * np.complex64(10 ** (-85 / 20) * self.phase)
        level = 10 ** (-90 / 20) * self.table[self.i, where.value] * self.phase
        return np.exp(2j * np.pi * (t * 2000 / self.rate % 1)).astype(np.complex64) * np.complex64(level)


class Board:
    radius = 0.07
    cal = property(lambda self: bool(noise.value), lambda self, on: setattr(noise, "value", on))


def receiver(i, start, path):
    world = type("World", (), {"start": start})()
    w = Whip(world, None, i, Board())
    D.Plug(w, path).insert()
    lost = 0
    while True:
        time.sleep(1)
        if w.lost != lost:
            lost = w.lost
            print(f"{time.time() - start:.0f} s, receiver {i}: {lost} samples lost, this computer is too slow", flush=True)


def read(name):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:8081/{name}", timeout=2) as r:
            return r.read().decode()
    except OSError:
        return ""


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--kraken", required=True)
    p.add_argument("--environment", required=True)
    a = p.parse_args()
    tmp = Path(tempfile.mkdtemp(prefix="sled-doa-"))
    subprocess.run(["cc", "-O2", "-shared", "-fPIC", "-o", str(tmp / "libusb-1.0.so.0"), str(ROOT / "emulator/usb/libusb_shim.c"), "-lpthread"], check=True)
    (tmp / "usb").mkdir()
    start = time.time()
    for i in range(5):
        multiprocessing.Process(target=receiver, args=(i, start, tmp / f"usb/kraken{i}.sock"), daemon=True).start()
    share = Path(a.kraken) / "krakensdr_doa/_share"
    for f in ("settings.json", "DOA_value.html", "sled.json", "spectrum.json"):
        (share / f).unlink(missing_ok=True)
    env = dict(os.environ, SLED_USB=str(tmp / "usb"), LD_LIBRARY_PATH=f"{tmp}:{os.environ.get('LD_LIBRARY_PATH', '')}", KRAKEN=a.kraken, ENVIRONMENT=a.environment, NO_USB_CHECK="1", MHZ=str(MHZ),
               NUMBA_CACHE_DIR=str(tmp / "numba"))
    send = {"on": True}

    def lid():
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        while True:
            if send["on"]:
                s.sendto(json.dumps({"lid": LID}).encode(), ("127.0.0.1", 2951))
            time.sleep(1)
    threading.Thread(target=lid, daemon=True).start()
    log = open(tmp / "log", "w")
    run = subprocess.Popen(["bash", str(ROOT / "software/linux/direction_finder.sh")], env=env, stdout=log, stderr=log)
    bad = []
    try:
        t0 = time.time()
        while not read("DOA_value.html").strip():
            if time.time() - t0 > 100 or run.poll() is not None:
                raise SystemExit(f"no bearing after {time.time() - t0:.0f} s; see {tmp / 'log'}")
            time.sleep(0.3)
        print(f"first bearing after {time.time() - t0:.0f} s")
        def tune(mhz):
            subprocess.run([str(ROOT / "software/linux/sled-tune"), str(mhz)], env=env, check=True)
            t = time.time()
            while time.time() - t < 60:
                s, ln = json.loads(read("spectrum.json") or "{}"), read("DOA_value.html").split(",")
                if s.get("mhz") == mhz and len(ln) > 4 and abs(float(ln[4]) - mhz * 1e6) < 1:
                    return time.time() - t
                time.sleep(.3)

        for deg in (40, 135, "picture", 868, 434, 222, 310):
            if deg == "picture":
                s = json.loads(read("spectrum.json"))
                q = np.frombuffer(base64.b64decode(s["average"]), np.uint8)
                good = s["mhz"] == MHZ and 1e6 < s["rate"] < 3e6 and time.time() - s["time"] < 3 and abs(int(q.argmax()) - 256) < 2 and int(q.max()) - int(np.median(q)) > 40
                print(f"picture of the band: strongest at {s['mhz'] + (int(q.argmax()) - 256) / 512 * s['rate'] / 1e6:.3f} MHz, {(int(q.max()) - int(np.median(q))) / 2:.0f} dB above the rest" + ("" if good else "   WRONG"))
                bad += [] if good else ["picture"]
                continue
            if deg in (868, 434):
                took = tune(float(deg))
                print(f"tuned to {deg} MHz" + (f" after {took:.0f} s" if took is not None else ": NOTHING HAPPENED"))
                bad += [] if took is not None else [f"{deg} MHz"]
                continue
            where.value = deg
            time.sleep(6)
            got = [float(ln.split(",")[1]) for ln in read("DOA_value.html").splitlines() if ln.strip()]
            left = 360 - got[0]                                     # the file counts clockwise, the table the other way
            miss = abs((left - deg + 180) % 360 - 180)
            print(f"transmitter at {deg}: {left:.0f}" + ("" if miss <= 4 else "   WRONG"))
            bad += [deg] * (miss > 4)
        send["on"] = False
        time.sleep(26)
        old, why = read("DOA_value.html"), json.loads(read("sled.json"))["problem"]
        time.sleep(4)
        stopped = read("DOA_value.html") == old and why == "the Mac does not send its lid angle"
        print("without the lid angle:", "no bearings" if stopped else f"STILL BEARINGS ({why})")
        bad += [] if stopped else ["lid"]
    finally:
        run.terminate()
        run.wait(30)
    print("FAULT" if bad else "all as expected")
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
