"""The angle between the MacBook's lid and keyboard, in degrees, sent once a second to the direction finder on the Linux computer.

    python -m radios.lid                    prints it
    python -m radios.lid sled-linux.local   sends it, to UDP port 2951

The antenna cover sits on the lid, and its table of bearings needs the angle. MacBooks since 2019 have the sensor. Apple has not documented it:
it answers as a HID device (vendor 05AC, product 8104, sensor page, orientation) with its angle as a whole number in feature report 1.
macOS only, standard library only. If the sensor does not answer nothing is sent, and the direction finder then gives no bearings."""
import ctypes
import json
import socket
import sys
import time

USAGE = {"VendorID": 0x05AC, "ProductID": 0x8104, "PrimaryUsagePage": 0x20, "PrimaryUsage": 0x8A}


def degrees(report):
    """The angle from the sensor's report (its number, then 16 bits, low byte first), or None if it is no angle."""
    if len(report) < 3 or report[0] != 1:
        return None
    v = report[1] | report[2] << 8
    return v if v <= 360 else None


class Sensor:
    def __init__(self):
        cf = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        io = ctypes.CDLL("/System/Library/Frameworks/IOKit.framework/IOKit")
        P, L, I = ctypes.c_void_p, ctypes.c_long, ctypes.c_int32
        for lib, name, back, *args in (
                (cf, "CFDictionaryCreateMutable", P, P, L, P, P), (cf, "CFDictionarySetValue", None, P, P, P), (cf, "CFStringCreateWithCString", P, P, ctypes.c_char_p, ctypes.c_uint32),
                (cf, "CFNumberCreate", P, P, L, P), (cf, "CFSetGetCount", L, P), (cf, "CFSetGetValues", None, P, P),
                (io, "IOHIDManagerCreate", P, P, ctypes.c_uint32), (io, "IOHIDManagerSetDeviceMatching", None, P, P), (io, "IOHIDManagerCopyDevices", P, P),
                (io, "IOHIDDeviceOpen", I, P, ctypes.c_uint32), (io, "IOHIDDeviceGetReport", I, P, ctypes.c_uint32, L, P, P)):
            f = getattr(lib, name)
            f.restype, f.argtypes = back, args
        self.io = io
        want = cf.CFDictionaryCreateMutable(None, 0, ctypes.addressof(ctypes.c_char.in_dll(cf, "kCFTypeDictionaryKeyCallBacks")), ctypes.addressof(ctypes.c_char.in_dll(cf, "kCFTypeDictionaryValueCallBacks")))
        for k, v in USAGE.items():
            cf.CFDictionarySetValue(want, cf.CFStringCreateWithCString(None, k.encode(), 0x08000100), cf.CFNumberCreate(None, 3, ctypes.byref(ctypes.c_int32(v))))
        self.manager = io.IOHIDManagerCreate(None, 0)
        io.IOHIDManagerSetDeviceMatching(self.manager, want)
        found = io.IOHIDManagerCopyDevices(self.manager)
        n = cf.CFSetGetCount(found) if found else 0
        if not n:
            raise OSError("this Mac has no lid angle sensor")
        all_ = (P * n)()
        cf.CFSetGetValues(found, all_)
        for self.device in all_:                    # some Macs list it more than once, and only one answers
            if io.IOHIDDeviceOpen(self.device, 0) == 0 and self.read() is not None:
                return
        raise OSError("the lid angle sensor does not answer")

    def read(self):
        b, n = (ctypes.c_uint8 * 8)(), ctypes.c_long(8)
        if self.io.IOHIDDeviceGetReport(self.device, 2, 1, b, ctypes.byref(n)) != 0:
            return None
        return degrees(bytes(b[:n.value]))


def main():
    s = Sensor()
    if len(sys.argv) < 2:
        print(s.read())
        return
    out = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    while True:
        v = s.read()
        if v is not None:
            try:
                out.sendto(json.dumps({"lid": v}).encode(), (sys.argv[1], 2951))
            except OSError:                         # the Linux computer is off
                time.sleep(4)
        time.sleep(1)


if __name__ == "__main__":
    main()
