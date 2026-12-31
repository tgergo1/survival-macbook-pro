"""One HackRF for two jobs: aircraft on 1090 MHz and the sensors on 433.92 MHz, in turns.

The sled has more to listen to than receivers: the KrakenSDR finds directions, the Airspy cannot reach 433 MHz, so the HackRF
takes turns. dump1090 cannot open a HackRF by itself; here it reads the samples that hackrf_transfer delivers.

    python -m radios.hackrf_share --aircraft 40 --sensors 20      seconds of each

Aircraft come out of dump1090 on TCP port 30003 as usual, sensors as rtl_433's JSON lines on standard output. rtl_433 is given
no clock with these samples, so its time field is dropped and the timeline takes the time of arrival."""
import argparse
import json
import shutil
import subprocess
import sys
import threading
import time
import urllib.request

import numpy as np

from .spectrum import Tap, eight_bit

FLIP = bytes(i ^ 0x80 for i in range(256))          # signed bytes to the unsigned ones that dump1090 reads


def aircraft(q):
    return q.translate(FLIP)


def sensors(q):
    """2 MS/s to rtl_433's usual 250 kS/s: the sum of eight neighbours, which also takes 9 dB of noise away."""
    x = np.frombuffer(q[:len(q) // 16 * 16], np.int8).astype(np.int16).reshape(-1, 8, 2)
    return np.clip(np.round(x.sum(1) / 4), -128, 127).astype(np.int8).tobytes()


# Hz, samples a second, amplifier settings (dB), what the decoder wants
JOBS = {"aircraft": (1090000000, 2400000, 32, 20, aircraft), "sensors": (433920000, 2000000, 40, 30, sensors)}
PATH = {"aircraft": "1090", "sensors": "straight"}    # the way through the sled's front end: a filter for aircraft. The high-pass would cut 433 MHz too
DOCK = "http://127.0.0.1:8434"                         # radios/dock.py; without it the front end stays as it is


def front_end(path):
    """Asks the dock for a filter. It takes effect within a tenth of a second."""
    try:
        q = urllib.request.Request(DOCK, json.dumps({"path": path}).encode(), {"Content-Type": "application/json"})
        urllib.request.urlopen(q, timeout=1).close()
        time.sleep(.3)
    except OSError:
        pass


def listen(job, seconds, sink):
    """hackrf_transfer for some seconds into a decoder. False if the HackRF was not there."""
    hz, rate, lna, vga, change = JOBS[job]
    front_end(PATH[job])
    tap = Tap(job, hz / 1e6, rate, eight_bit)
    p = subprocess.Popen(["hackrf_transfer", "-r", "-", "-f", str(hz), "-s", str(rate), "-l", str(lna), "-g", str(vga), "-n", str(int(seconds * rate))], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    n, guard = 0, threading.Timer(seconds + 5, p.kill)     # a HackRF that is pulled can leave hackrf_transfer waiting for ever
    guard.start()
    try:
        while q := p.stdout.read(1 << 17):
            n += len(q)
            sink.write(change(q))
            sink.flush()
            tap(q)
    finally:
        guard.cancel()
        p.kill()
        p.wait()
    return n > .5 * seconds * rate * 2


def quiet(sink, seconds):
    """Silence for the time in which the HackRF was elsewhere. dump1090 counts time in samples: without this it would join two halves
    of an aircraft's position that are half a minute apart, and put the aircraft kilometres off."""
    block = b"\x7f\x80" * (1 << 16)
    for _ in range(int(seconds * JOBS["aircraft"][1] * 2 / len(block))):
        sink.write(block)
    sink.flush()


def dump1090():
    """Debian has dump1090-mutability; Homebrew has dump1090-fa, whose program is called dump1090. Both take the same arguments."""
    for name in ("dump1090-mutability", "dump1090-fa", "dump1090"):
        if shutil.which(name):
            return name
    raise SystemExit("dump1090 is not installed")


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--aircraft", type=float, default=40)
    p.add_argument("--sensors", type=float, default=20)
    a = p.parse_args()
    d = subprocess.Popen([dump1090(), "--ifile", "-", "--net", "--net-bind-address", "127.0.0.1", "--quiet"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    r = subprocess.Popen(["rtl_433", "-r", "cs8:-", "-s", "250000", "-Y", "autolevel", "-F", "json", "-M", "level"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

    def out():
        for line in r.stdout:
            try:
                j = json.loads(line)
            except ValueError:
                continue
            j.pop("time", None)
            j["freq"] = 433.92
            print(json.dumps(j), flush=True)
    threading.Thread(target=out, daemon=True).start()
    try:
        away = 0.0                                  # when the last aircraft turn ended
        while d.poll() is None and r.poll() is None:
            ok = True
            if a.aircraft:
                if away:
                    quiet(d.stdin, min(time.monotonic() - away, 120) - .5)
                ok &= listen("aircraft", a.aircraft, d.stdin)
                away = time.monotonic()
                quiet(d.stdin, .5)                  # at once, or the last messages would wait in dump1090 for the next turn
            if a.sensors:
                ok &= listen("sensors", a.sensors, r.stdin)
                r.stdin.write(bytes(250000))        # half a second of silence, for the same reason
                r.stdin.flush()
            if not ok:
                time.sleep(2)
    except (KeyboardInterrupt, BrokenPipeError):
        pass
    finally:
        for q in (d, r):
            q.kill()
        front_end("straight")
    sys.exit(1)


if __name__ == "__main__":
    main()
