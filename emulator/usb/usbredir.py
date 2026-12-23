"""Plugs an emulated device into the virtual Linux computer over QEMU's own protocol for redirected USB devices (usbredir 0.7).

QEMU puts the device on the ports of its xHCI controller, so Linux enumerates it, loads drivers and moves its data as with any
USB 2 device. QEMU listens on one socket per device; connecting to it is plugging in, closing it is pulling out."""
import queue
import socket
import struct
import threading
import time

from .devices import GONE

HELLO, CONNECT, DISCONNECT, RESET, IFACES, ENDS, SET_CONF, GET_CONF, CONF, SET_ALT, GET_ALT, ALT = range(12)
CANCEL, REJECT, FILTER, ACK = 21, 22, 23, 24
CTRL, BULK = 100, 101
CAPS = 1 << 1 | 1 << 4 | 1 << 5 | 1 << 6 | 1 << 3      # device version, packet sizes, 64-bit ids, 32-bit lengths, disconnect ack
OK, CANCELLED, STALLED = 0, 1, 4


class Redir:
    def __init__(self, radio, path):
        self.radio, self.path, self.s, self.up, self.turn = radio, path, None, False, 0      # turn: counts the insertions
        self.lock = threading.Lock()

    def insert(self):
        self.up, self.turn = True, self.turn + 1
        threading.Thread(target=self._run, args=(self.turn,), daemon=True).start()

    def pull(self):
        self.up = False
        self.radio.stop()
        if self.s:
            try:
                self.s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def _run(self, turn):
        while self.up and turn == self.turn:            # QEMU may still be starting
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                s.connect(self.path)
            except OSError:
                s.close()
                time.sleep(.3)
                continue
            self.s = s
            try:
                self._talk(s)
            except (OSError, struct.error):
                pass
            finally:
                s.close()
                self.s = None
            time.sleep(.5)

    def send(self, kind, body, ident=0):
        with self.lock:
            self.s.sendall(struct.pack("<IIQ" if self.wide else "<III", kind, len(body), ident) + body)

    def _talk(self, s):
        r, self.wide = self.radio, False
        todo, cancelled = queue.Queue(), set()

        def exactly(n):
            b = bytearray()
            while len(b) < n:
                q = s.recv(n - len(b))
                if not q:
                    raise OSError("QEMU went away")
                b += q
            return bytes(b)

        def bulk():
            while (q := todo.get()) is not None:
                ident, ep, n, stream = q
                if ident in cancelled:
                    cancelled.discard(ident)
                    data, status = b"", CANCELLED
                else:
                    data = r.bulk(n, lambda: not self.up or ident in cancelled or self.s is not s)
                    status = OK
                    if isinstance(data, int):
                        cancelled.discard(ident)
                        data, status = b"", CANCELLED if data == GONE else STALLED
                try:
                    self.send(BULK, struct.pack("<BBHIH", ep, status, len(data) & 0xFFFF, stream, len(data) >> 16) + data, ident)
                except (OSError, AttributeError):
                    return
        self.send(HELLO, b"virtual sled".ljust(64, b"\0") + struct.pack("<I", CAPS))
        threading.Thread(target=bulk, daemon=True).start()
        try:
            while True:
                kind, n = struct.unpack("<II", exactly(8))
                ident = int.from_bytes(exactly(8 if self.wide else 4), "little")
                b = exactly(n)
                if kind == HELLO:
                    if not struct.unpack_from("<I", b, 64)[0] >> 5 & 1:
                        raise OSError("QEMU is too old for this")
                    self.wide = True
                    self.send(IFACES, struct.pack("<I", 1) + bytes(32) + b"\xff".ljust(32, b"\0") * 3)
                    types = [255] * 32
                    types[0] = types[16] = 0
                    types[17] = 2                       # 0x81, bulk
                    self.send(ENDS, bytes(types) + bytes(64) + struct.pack("<32H", *[64 if i in (0, 16) else r.packet if i == 17 else 0 for i in range(32)]))
                    self.send(CONNECT, struct.pack("<BBBBHHH", 2, 0, 0, 0, r.vid, r.pid, r.bcd))
                elif kind == CTRL:
                    ep, req, typ, _, value, index, length = struct.unpack_from("<BBBBHHH", b)
                    a = r.control(typ, req, value, index, b[10:], length)
                    status, out = (STALLED, b"") if isinstance(a, int) else (OK, a if typ & 0x80 else b"")
                    self.send(CTRL, struct.pack("<BBBBHHH", ep, req, typ, status, value, index, len(out) if typ & 0x80 or status else length) + out, ident)
                elif kind == BULK:
                    ep, _, low, stream, high = struct.unpack_from("<BBHIH", b)
                    if ep & 0x80:
                        todo.put((ident, ep, high << 16 | low, stream))
                    else:
                        self.send(BULK, struct.pack("<BBHIH", ep, STALLED, 0, stream, 0), ident)
                elif kind == CANCEL:
                    cancelled.add(ident)
                elif kind in (SET_CONF, GET_CONF):
                    self.send(CONF, bytes([OK, 1]), ident)
                elif kind in (SET_ALT, GET_ALT):
                    self.send(ALT, bytes([OK, b[0], 0]), ident)
                elif kind == RESET:
                    r.stop()
                elif kind not in (FILTER, ACK):
                    raise OSError(f"QEMU sent a packet of kind {kind}, which this device does not know")
        finally:
            todo.put(None)
