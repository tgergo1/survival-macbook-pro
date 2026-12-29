"""Does the joined circuit (whole.py) notice when something is wrong? Each test plants one fault in a board or a cable.

    python -m emulator.test_whole            (some seconds)"""
import re
import unittest

from .whole import Whole, problems


def part(ps, board, kind, **nets):
    """The one part of that kind whose nets include these values."""
    hit = [p for p in ps if p["board"] == board and p["kind"] == kind and set(nets.values()) <= set(p["nets"].values())]
    assert len(hit) == 1, f"{len(hit)} parts {board} {kind} {nets}"
    return hit[0]


def swap(p, a, b):
    """Two nets change places on one part."""
    p["nets"] = {k: {a: b, b: a}.get(n, n) for k, n in p["nets"].items()}


def cable(rows, name, change):
    for i, (no, c, a, b, s) in enumerate(rows):
        if c == name:
            rows[i] = (no, c, *change(int(a), int(b)), s)


def drop(ps, p):
    ps.remove(p)


FAULTS = {
    "a cable plugged in the wrong way round": (lambda ps, c: cable(c, "Hub -> LoRa", lambda a, b: (str(a), str(a))), "never folded"),
    "one contact aside": (lambda ps, c: cable(c, "Dock -> USB hub", lambda a, b: (str(a), str(b - 1 or 34))), "ground|rail"),
    "D+ and D- crossed on the modem board": (lambda ps, c: swap(part(ps, "modem", "FH34SRJ-16S"), "USB_LTE_P", "USB_LTE_N"), "USB of LTE modem goes to None"),
    "D+ and D- crossed at a mux": (lambda ps, c: swap(part(ps, "usb_hub", "FSUSB42MUX"), "USB_WIFI_LX_P", "USB_WIFI_LX_N"), "USB of Wi-Fi goes to None"),
    "mux the wrong way round": (lambda ps, c: [swap(part(ps, "usb_hub", "FSUSB42MUX"), f"USB_WIFI_LX_{q}", f"USB_WIFI_HUB_{q}") for q in "PN"], "USB of Wi-Fi"),
    "the modem's load switch ignores radio silence": (lambda ps, c: swap(part(ps, "usb_hub", "74LVC1G08", a="LTE_REQ"), "BOTH_N", "SHED_N"), "radio silence: LTE modem still has power"),
    "two load switches exchanged": (lambda ps, c: [swap(p, "WIFI_REQ", "PM3_REQ") for p in ps if p["kind"] == "PCA9535PW"], "Wi-Fi switched off"),
    "the hub's crystal supply is fine but its reset is held low": (lambda ps, c: part(ps, "usb_hub", "R", a="HUB_RST_N")["nets"].update({"1": "GND"}), "USB of Airspy"),
    "wrong divider at the modem's converter": (lambda ps, c: part(ps, "modem", "R", a="VBAT", b="BUCK_FB").update(value="64k9"), "modem .*EG25-G.* V instead"),
    "front end hangs on the I2C bus without its transistor": (lambda ps, c: [p["nets"].update({k: "I2C_SCL" for k, n in p["nets"].items() if n == "SCL_FE"}) for p in ps if p["board"] == "front_end" and p["kind"] == "TCA9534A"], "is off but gets a voltage|chips answer"),
    "blower controller at another address": (lambda ps, c: part(ps, "usb_hub", "R", a="FAN_ADDR").update(value="10k"), "chips answer"),
    "filter lines of the front end exchanged": (lambda ps, c: [swap(p, "F1", "F2") for p in ps if p["board"] == "front_end" and p["kind"] == "74LVC1G02"], "way 1090"),
    "transmit path open in radio silence": (lambda ps, c: part(ps, "front_end", "74LVC1G08", a="TX")["nets"].update({"2": "+3V3"}), "HackRF sends"),
    "amplifier without its enable": (lambda ps, c: drop(ps, part(ps, "front_end", "74AHCT1G08")), "amplifier on"),
}


class Notices(unittest.TestCase):
    def test_design_has_no_problem(self):
        self.assertEqual(problems(Whole()), [])

    def test_planted_faults(self):
        for name, (change, text) in FAULTS.items():
            with self.subTest(name):
                bad = problems(Whole(change))
                self.assertTrue(any(re.search(text, q) for q in bad), f"noticed: {bad[:4]}")


if __name__ == "__main__":
    unittest.main()
