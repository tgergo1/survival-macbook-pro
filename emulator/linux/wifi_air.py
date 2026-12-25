"""The Wi-Fi networks around the sled, as beacons on Linux's simulated radios (mac80211_hwsim), and tcpdump listening to them.

The host sends one beacon per line, in hex, for every network strong enough to be heard. The frame goes out of one simulated
radio in monitor mode; the real tcpdump hears it on the other and its capture goes back over TCP port 3022. Channel and signal
strength in the capture are the simulated radio's own, the same for every frame, and not those of the virtual world."""
import re
import socket
import struct
import subprocess
import threading
import time


def sh(*c, check=True):
    return subprocess.run(c, check=check, capture_output=True, text=True).stdout


def setup():
    names = re.findall(r"Interface (\w+)", sh("iw", "dev"))[:2]
    for n in names:
        sh("ip", "link", "set", n, "down")
        sh("iw", "dev", n, "set", "type", "monitor")
        sh("ip", "link", "set", n, "up")
        sh("iw", "dev", n, "set", "freq", "2437")
    return names


def serve(c, tx, rx):
    raw = socket.socket(socket.AF_PACKET, socket.SOCK_RAW)
    raw.bind((tx, 0))
    dump = subprocess.Popen(["tcpdump", "-i", rx, "-y", "IEEE802_11_RADIO", "-w", "-", "-U", "type mgt subtype beacon or type mgt subtype probe-resp"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)

    def back():
        while q := dump.stdout.read(65536):
            c.sendall(q)
    threading.Thread(target=back, daemon=True).start()
    try:
        for line in c.makefile():
            raw.send(struct.pack("<BBHI", 0, 0, 8, 0) + bytes.fromhex(line))
    except (OSError, ValueError):
        pass
    finally:
        dump.kill()
        dump.wait()
        raw.close()
        c.close()


def main():
    tx, rx = setup()
    s = socket.create_server(("0.0.0.0", 3022))
    while True:
        c, _ = s.accept()
        serve(c, tx, rx)
        time.sleep(.2)


if __name__ == "__main__":
    main()
