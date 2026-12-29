"""Where everything stands on the seven small boards. Sled coordinates in mm (x right, y to the rear), seen from above, as in hardware/dock/placement.py.

"lid" looks up at the top plate, "pocket" looks down at the base plate. FIXED lists what is placed by hand: reference: (face, x, y, {pad: compass
direction}). The connectors stand where the sled's cables end (scripts/sled_config.py). Everything else is small and finds its own place next to the
pins it belongs to, helped by NEAR. AREAS are copper areas: layer -> [(net, [rectangles])]; ground fills the rest of every layer.
"""
W, E, N, S = "W", "E", "N", "S"
PLACES = {}


class Board:
    LAYERS, THICK, RIM, HOLE_D = 4, 1.6, 1.7, 2.3          # RIM: the pocket's milled wall touches the board's edge this far in
    HOLES, SIDES, NO, NEAR, AREAS = [], ("lid", "pocket"), {}, {}, {}
    KEEP, KEEP_TRACKS, CUT_OFF, KELVIN = [], [], [], []
    EMPTY = {}                                              # face: places without any copper
    PLANES, WIDE, CROWDED, POUR_COST, STITCH = ("+3V3",), ("5V",), (), {}, 2.0
    FEED = ()                                               # vias placed by hand: (net, x, y)
    ELSEWHERE = ()                                          # parts of the diagram that are not on this board
    TWIN = ()                                               # vias that get a second one beside them: (net, x, y)
    SOLVE = {}                                              # other values for the router, where the usual ones found no way
    LID_ONLY = ("RF lid",)                                  # net classes that only run on the lid face
    OUTSIDE = ("RF", "USB", "Coil")                         # net classes that only run on the two faces, with a ground plane next to them

    def __init_subclass__(cls, name):
        PLACES[name] = cls


class LoRa(Board, name="lora"):
    RECT = (301, 140, 336, 170)
    HOLES = [(304, 143), (333, 143), (304, 167), (333, 167)]
    FIXED = {"U1": ("pocket", 318, 155, {"37": W}), "J1": ("lid", 311, 165, {"MP": W}), "J2": ("lid", 309, 157, {"1": S}), "R2": ("lid", 309, 153.6, {"2": N}),
             "J3": ("lid", 320, 145, {"1": W}), "U2": ("lid", 318, 163.5, {"5": E})}
    NEAR = {"C1": ("U1", "1"), "C2": ("U1", "44"), "C3": ("U1", "20"), "C4": ("U1", "21"), "C5": ("U1", "44"), "C7": ("U2", "1"), "C8": ("U2", "5")}
    NO = {"lid": [(301, 147.8, 336, 149.4)]}
    AREAS = {"mid": [("+3V3", [(312, 143, 332, 167)])]}


class Linux(Board, name="linux"):
    """The module hangs 1.5 mm below, so all small parts stand on the lid face. Its connectors lie 33.92 mm apart, as in Raspberry Pi's own footprint."""
    RECT, THICK = (15.5, 58.3, 59.5, 117.3), 1.0
    HOLES, SIDES = [(21.0, 63.8), (54.0, 63.8), (21.0, 111.8), (54.0, 111.8)], ("lid",)
    FIXED = {"J1": ("lid", 35, 67, {"MP": S}), "J2": ("pocket", 20.54, 90.34, {"1": S, "99": N}), "J3": ("pocket", 54.46, 90.34, {"101": S, "199": N}), "J4": ("lid", 25.5, 105, {"1": W}), "U1": ("lid", 33, 82, {"4": W})}
    NEAR = {**{f"C{k}": ("J2", p) for k, p in zip(range(1, 11), ("77", "79", "81", "83", "85", "87", "77", "81", "85", "87"))}, "C11": ("J2", "78"), "C12": ("J2", "84"), "C13": ("U1", "5")}
    AREAS = {"lid": [("5V", [(29.4, 67.6, 31.6, 72.6)])], "mid": [("5V", [(17.6, 69.5, 33, 101)])], "pocket": [("5V", [(17.4, 94.2, 18.7, 99.4), (18.4, 95.55, 19.3, 97.95)])]}
    PLANES = ()


class FrontEnd(Board, name="front_end"):
    """Antenna in the middle, then to the right through the filters and the amplifier, back to the left through the guard to the HackRF."""
    RECT, LAYERS, STITCH = (268.5, 55.5, 310.5, 70.5), 6, 1.2
    FIXED = {"J1": ("lid", 293.5, 60.2, {"MP": W}), "J2": ("lid", 283, 62.5, {"1": S}), "J3": ("lid", 272.5, 60.3, {"1": W}),
             "U1": ("pocket", 286.95, 61.35, {"5": W}), "FL1": ("pocket", 292.4, 61.2, {"2": W}), "FL2": ("pocket", 292.6, 66.2, {"1": W}), "U2": ("pocket", 298.25, 61.55, {"14": W}),
             "U3": ("pocket", 302.4, 66.05, {"2": W}), "U4": ("pocket", 307.5, 65.15, {"1": W, "2": E}), "C11": ("pocket", 305.02, 65.8, {"1": W}), "U9": ("pocket", 276.4, 60.6, {"3": W}), "U5": ("pocket", 279.05, 66.35, {"1": E}),
             "U10": ("lid", 277.6, 59.95, {"4": N}), "C1": ("pocket", 283.3, 58.3, {"2": E}), "U17": ("lid", 307.6, 61.2, {"5": W}), "U11": ("pocket", 304.6, 61.2, {"4": N}), "C22": ("pocket", 272.2, 61.2, {"1": W}),
             # the second limiter stands right behind the first, in one row, so that the long way back already carries 6 dB less
             "R3": ("lid", 306.7, 69.1, {"1": E}), "D1": ("lid", 308.35, 67.4, {"2": N}), "D2": ("lid", 307.0, 67.4, {"1": N}), "R15": ("lid", 305.37, 67.8, {"1": E}), "R16": ("lid", 303.88, 66.9, {"1": N}), "R17": ("lid", 302.39, 67.8, {"1": E}),
             "D3": ("lid", 300.77, 67.4, {"2": N}), "D4": ("lid", 299.47, 67.4, {"1": N}), "R18": ("lid", 297.85, 67.8, {"1": E}), "R19": ("lid", 296.35, 66.9, {"1": N}), "R20": ("lid", 294.85, 67.8, {"1": E}),
             "E1": ("lid", 272.6, 67.6, {}), "E2": ("lid", 303.0, 61.3, {}), "C20": ("lid", 281.0, 60.3, {"2": S}), "C12": ("lid", 282.2, 67.0, {"2": W}), "C6": ("pocket", 300.2, 65.3, {"1": S}), "C9": ("lid", 303.8, 63.5, {"1": W}), "C10": ("pocket", 308.4, 58.5, {"1": N}), "C28": ("pocket", 302.0, 58.3, {"1": E}), "L1": ("pocket", 299.3, 67.0, {"1": E})}
    NEAR = {"R21": ("J2", "1"), "C13": ("U5", "16"), "C2": ("U1", "16"), "C4": ("U1", "16"), "C3": ("U2", "16"), "C5": ("U2", "16"), "C7": ("U3", "8"), "C8": ("U3", "8"), "C23": ("U9", "1"), "C17": ("U5", "5"), "C18": ("U5", "14"),
            "C24": ("U10", "16"), "C25": ("U6", "5"), "C26": ("U12", "5"), "C27": ("U11", "5"), "C29": ("U17", "5"), "R1": ("U2", "5"), "L1": ("U3", "2"), "C21": ("U9", "9")}
    NO = {"lid": [(268.5, 64.1, 310.5, 65.7), (294.4, 69.6, 310.5, 70.5), (297.8, 56.8, 304.2, 62.8), (297.9, 62, 299.6, 70.5), (303, 56.7, 310.5, 58.3), (268.5, 59.5, 272, 61.1), (282.2, 55.5, 284.9, 61), (306.9, 66.1, 308.1, 66.9), (283, 68.75, 305.2, 70.5)], "pocket": [(289.4, 57.2, 300.5, 58.7)]}
    AREAS = {"mid": [("+3V3", [(270.2, 57.2, 308.8, 68.8)])]}
    CROWDED = ("U1", "U2", "U5", "U9")
    KEEP_TRACKS = [("lid", "ANT", [(281.7, 57.6, 284.9, 63.2)]), ("lid", "GND", [(290.5, 63.4, 300.5, 66.9)]), ("lid", "TAP", [(283.2, 69.0, 305.2, 69.7)]), ("pocket", "GND", [(289.6, 67.9, 307, 69)])]          # nothing that comes from the amplifier passes the antenna's plug, nothing that goes to it passes the second limiter, and the line without a filter does not come round behind it
    FEED = [("GND", 307.2, 66.5), ("GND", 307.8, 66.5)]       # the limiter's way to ground must be short
    COOLED = 0.95                                            # so must the amplifier's: six vias under its middle pad of 1.0 x 1.6 mm, before any track


class Modem(Board, name="modem"):
    """The module fills the pocket; the converter and the SIM socket stand above it on the lid face, the USB hub beside it."""
    RECT, LAYERS = (60, 62, 110, 106), 6
    HOLES = [(63, 65), (107, 65), (63, 103), (107, 103)]
    FIXED = {"U2": ("pocket", 80, 85, {"49": S}), "J1": ("lid", 90, 75, {"MP": E}), "J3": ("lid", 100, 68, {"1": W}), "J4": ("lid", 100, 98, {"1": W}), "J2": ("lid", 80, 89.34, {"C1": S}),
             "U4": ("pocket", 102.75, 79.75, {"30": W}), "U5": ("pocket", 102.75, 89.0, {"8": S}), "Y1": ("pocket", 102.5, 73.4, {"1": W}), "U7": ("pocket", 103, 96, {"5": S}),
             "U1": ("lid", 82.0, 73.6, {"5": W}), "L1": ("lid", 77.0, 73.6, {"1": E}), "C6": ("lid", 72.4, 72.6, {"1": E}), "C7": ("lid", 72.4, 75.0, {"1": E}), "C8": ("lid", 75.4, 79.4, {"1": W}), "C9": ("lid", 81.4, 79.4, {"1": W})}
    NEAR = {"C41": ("U5", "3"), "C3": ("U1", "3"), "C4": ("U1", "3"), "C5": ("U1", "3"), **{f"C{k}": ("U2", p) for k, p in zip(range(10, 16), ("57", "60", "57", "60", "58", "59"))}, "C20": ("J2", "C1"), "R8": ("J2", "C7"), "C22": ("L2", "1"), "C23": ("L2", "1"),
            **{f"C{k}": ("U4", p) for k, p in zip(range(28, 35), ("5", "10", "15", "23", "29", "36", "5"))}, "C38": ("U5", "12"), "C39": ("U7", "1"), "C40": ("U7", "5"), "R13": ("U4", "27"), "R14": ("U4", "26"), "R17": ("U4", "28")}
    NO = {"lid": [(99.2, 87.4, 105.2, 98.3), (105, 87.2, 110, 88.9), (99.2, 62, 100.8, 67)]}
    AREAS = {"lid": [("VBAT", [(65.5, 71.3, 75.2, 81.2), (75, 77.8, 80.5, 81.2)]), ("5V", [(83.2, 70.8, 89.2, 74.1)])], "pocket": [("VBAT", [(62, 74.5, 68.5, 79.5)])],
             "mid": [("VBAT", [(62, 71, 76, 82)]), ("5V", [(76.6, 69.5, 92, 76)]), ("+3V3", [(93, 64, 108, 104)])]}
    PLANES, WIDE, CROWDED = ("+3V3",), ("5V", "VBAT"), ("U4", "U5")
    EMPTY = {"pocket": [(76.7, 81.0, 83.3, 89.0)]}           # under the middle of the EG25-G, where Quectel wants no pads, tracks or copper
    TWIN = (("5V", 81.7, 75.0), ("5V", 83.5, 73.8))


class Hub(Board, name="usb_hub"):
    """Connectors on the lid face, chips in the pocket. The strip of the lid face that the coax lies on stays empty."""
    RECT, LAYERS = (175, 114, 288, 134), 6
    SOLVE = dict(rounds=16, price=40, learn=.5, seed=2)
    HOLES = [(177.6, 117), (272, 117), (186, 131), (258, 131)]
    FIXED = {"J1": ("lid", 191.3, 117.9, {"MP": S}), "J2": ("lid", 202.5, 128, {"MP": S}), "J3": ("lid", 212, 128, {"MP": S}), "J4": ("lid", 221.5, 128, {"MP": S}), "J5": ("lid", 233, 128, {"MP": N}), "J6": ("lid", 250.2, 128, {"MP": S}),
             "J7": ("lid", 267, 128, {"MP": S}), "J8": ("lid", 280.4, 128, {"MP": E}), "J9": ("lid", 258.5, 126, {"MP": S}), "J10": ("lid", 284.5, 117.2, {"MP": E}),
             "J11": ("lid", 178.7, 126.7, {"1": W}), "J12": ("lid", 241.5, 130.3, {"1": N}), "J13": ("lid", 274.45, 130.3, {"1": N}),
             "U1": ("pocket", 215.05, 123.25, {"59": W}), "U2": ("pocket", 224.6, 123.2, {"3": E}), "U3": ("pocket", 183.4, 125.4, {"3": W}), "L2": ("pocket", 187.3, 125.6, {"1": W}), "C48": ("pocket", 181.45, 125.9, {"1": S}), "C15": ("pocket", 179.15, 125.6, {"1": E}), "C46": ("pocket", 183.4, 127.5, {"1": W}), "C16": ("pocket", 191.7, 124.4, {"1": W}), "C49": ("pocket", 191.7, 122.3, {"1": W}), "R39": ("pocket", 182.4, 123.05, {"2": N}), "R40": ("pocket", 183.45, 123.05, {"2": N}), "R41": ("pocket", 184.5, 122.3, {"1": N}), "C47": ("lid", 184.25, 126.5, {"1": S}), "U4": ("pocket", 233.4, 122.8, {"1": E}), "U23": ("pocket", 243, 122.8, {"1": W}),
             "Y1": ("pocket", 206.6, 127.2, {"1": E}), "U17": ("pocket", 193.2, 128.6, {"6": E}), "L1": ("pocket", 199.0, 128.6, {"1": W}),
             "U14": ("lid", 214.6, 131.85, {"6": E}), "U18": ("lid", 223.2, 131.85, {"6": E}), "U16": ("lid", 251.4, 131.85, {"6": E}), "U19": ("lid", 266.6, 131.85, {"6": E}), "U20": ("lid", 230.0, 123.4, {"6": E}),
             "U5": ("lid", 223.5, 118.4, {"4": E}), "U6": ("lid", 223.5, 115.8, {"4": E}), "U8": ("lid", 227.7, 115.8, {"4": E}), "U12": ("lid", 227.7, 118.4, {"4": E}), "U7": ("lid", 231.9, 115.8, {"4": E}), "U9": ("lid", 231.9, 118.4, {"4": E}), "U11": ("lid", 236.1, 115.8, {"4": E}), "U10": ("lid", 236.1, 118.4, {"4": E}), "U13": ("lid", 240.3, 118.4, {"4": E}), "U21": ("pocket", 275.4, 127.0, {"6": E}), "U15": ("pocket", 262.8, 126.8, {"6": W}), "U22": ("pocket", 279.6, 118.4, {"6": E})}
    NEAR = {"U25": ("J10", "5"), "C3": ("U1", "25"), "C4": ("U1", "62"), **{f"C{k}": ("U1", p) for k, p in zip(range(5, 14), ("5", "10", "13", "24", "46", "52", "57", "64", "24"))}, "C14": ("U2", "1"), "C17": ("U4", "24"), "C41": ("U23", "3"),
            **{f"C{18 + k}": (f"U{6 + 2 * k - (k == 4)}", "5") for k in range(5)}, **{f"C{23 + 2 * k}": (f"U{14 + k}", "1") for k in range(9)}, "C42": ("J11", "1"), "C43": ("J12", "1"), "C44": ("J13", "1"), "R3": ("U1", "44"), "R4": ("U1", "43")}
    NO = {"lid": [(175, 119.9, 288, 121.5), (176.4, 114, 181.6, 123.6), (239.1, 130.4, 244, 134), (271.9, 130.4, 276.8, 134), (286, 115, 288, 119.5), (211.2, 119.4, 218.9, 125.6)], "pocket": [(203.5, 116, 209.7, 125), (209, 114, 262, 117.6), (218, 128.4, 256, 132.3)]}      # the pocket ones keep lanes free for USB
    AREAS = {"lid": [("5V", [(182.8, 118.7, 188.3, 121.4)]), ("5V_LTE", [(213.1, 128.85, 218.0, 129.65), (216.6, 128.85, 218.0, 133.2), (215.1, 131.5, 218.0, 133.2)]), ("5V", [(211.0, 132.2, 214.1, 133.3)])], "mid": [("5V", [(176, 115, 287, 133)])], "deep": [("+3V3", [(176, 115, 287, 133)])]}
    PLANES, CROWDED = ("+3V3", "5V"), ("U1", "U4", "U2")
    KEEP = [("lid", "5V_LTE", [(213.1, 128.9, 217.5, 129.6), (216.6, 128.9, 217.5, 133.2)])]          # the modem's 1.7 A: no track and no via of another net cuts into it


class Flipper(Board, name="flipper"):
    """Left the Sub-GHz radio, in the middle the processor and the memory card, right the two RFID circuits next to the coil wires."""
    RECT, LAYERS = (269, 18, 336, 54), 6
    HOLES = [(272, 24.5), (333, 24.5), (272, 48), (333, 48)]
    FIXED = {"J1": ("lid", 290, 36, {"MP": W}), "J2": ("lid", 277, 37, {"1": S}), "J3": ("pocket", 327.4, 35.25, {"1": S}), "U1": ("pocket", 301, 41.8, {"52": W}), "J4": ("pocket", 303.2, 28.8, {"1": N}), "U14": ("lid", 297.5, 48, {"3": W}),
             "U2": ("pocket", 285.05, 46.55, {"13": S}), "T1": ("pocket", 285.3, 41.2, {"3": N, "4": N}), "U3": ("pocket", 288.25, 30.55, {"14": W}), "U4": ("pocket", 275.55, 32.05, {"14": E}),
             "FL1": ("pocket", 281.7, 33.4, {"1": E}), "FL2": ("pocket", 281.7, 29.4, {"1": E}), "FL3": ("pocket", 281.7, 25.4, {"1": E}), "U5": ("pocket", 316.5, 43.5, {"13": E}), "U12": ("pocket", 317.5, 26.4, {"14": E}), "J5": ("lid", 306, 47, {"1": W})}
    NEAR = {"R42": ("J2", "1"), **{f"C{k}": ("U1", p) for k, p in zip(range(5, 16), ("1", "13", "14", "30", "33", "44", "45", "55", "68", "13", "68"))}, "C16": ("J4", "4"), "C17": ("J4", "4"), "C81": ("U14", "3"), "C82": ("U14", "2"), **{f"C{k}": ("U2", p) for k, p in zip(range(21, 27), ("4", "9", "11", "14", "15", "18"))},
            "C30": ("U3", "16"), "C31": ("U4", "16"), "C34": ("U5", "8"), "C35": ("U5", "10"), "C46": ("U5", "1"), "C71": ("U12", "1"), "C72": ("U12", "24"), "C73": ("U12", "23"), "C80": ("U13", "8"), "C27": ("T1", "2")}
    NO = {"lid": [(269, 41.7, 336, 43.3), (284.7, 52.7, 336, 54), (269, 30.7, 336, 32.3), (276.2, 20, 277.8, 35), (276.2, 19.7, 336, 21.3), (276.2, 19.7, 282.2, 25.8)]}
    AREAS = {"mid": [("+3V3", [(271, 20, 334, 52)])]}
    CROWDED = ("U1", "U2", "U3", "U4", "U5", "U12")


class Tab(Board, name="coils"):
    """The Proxmark3's tuning capacitors on a tab of their own. The two printed coils are drawn by build_coils.py."""
    RECT, LAYERS, THICK, RIM, SIDES, STITCH, PLANES = (0, 0, 18, 12.5), 2, 0.8, 0, ("lid",), 2.0, ()
    ELSEWHERE = ("AE1", "AE2", "J2")
    FIXED = {"J1": ("lid", 1.3, 6.2, {"1": S}), "J3": ("lid", 16.65, 6.2, {"1": S}), "C1": ("lid", 3.32, 2.6, {"1": S}), "C2": ("lid", 5.08, 1.95, {"1": S}), "R1": ("lid", 14.49, 3.1, {"1": S}),
             **{f"C{3 + k}": ("lid", 6.58 + 1.5 * k, 1.95, {"1": S}) for k in range(5)}, **{f"JP3{1 + k}": ("lid", 6.58 + 1.5 * k, 4.8, {"1": S}) for k in range(5)},
             "R2": ("lid", 3.46, 8.9, {"1": N}), "C8": ("lid", 14.38, 8.2, {"1": N}),
             **{f"C{9 + k}": ("lid", 5.37 + 1.5 * k, 7.95, {"1": S}) for k in range(6)}, **{f"JP4{1 + k}": ("lid", 5.37 + 1.5 * k, 10.75, {"1": S}) for k in range(6)}}
