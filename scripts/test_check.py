"""Prove that check_model.py catches real mistakes.

    python scripts/test_check.py [name ...]

Takes the finished model, breaks one thing at a time (a part moved, deleted or
buried, or a wrong number in sled_config.py), runs check_model.py on the broken
copy and expects it to fail for the right reason. The untouched model must pass.
A check that never fails proves nothing. Works on copies in a temporary folder.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import bpy  # must be imported before bmesh/mathutils
import bmesh
import mathutils

ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / "model/osint_sled.blend"
MM = 0.001


def objs(prefix):
    found = [o for o in bpy.data.objects if o.name.startswith(prefix)]
    assert found, f"no part called {prefix}"
    return found


def move(prefix, dx=0, dy=0, dz=0):
    def f():
        for o in objs(prefix):
            o.matrix_world = mathutils.Matrix.Translation((dx * MM, dy * MM, dz * MM)) @ o.matrix_world
    return f


def shrink(prefix, factor):
    """Shorten a part along its longest side, about its own middle."""
    def f():
        for o in objs(prefix):
            i = max(range(3), key=lambda k: o.dimensions[k])
            c = [v.co[i] for v in o.data.vertices]
            mid = (min(c) + max(c)) / 2
            for v in o.data.vertices:
                v.co[i] = mid + (v.co[i] - mid) * factor
    return f


def slim(prefix, by):
    """Take `by` mm off a part in x and in y, about its own middle."""
    def f():
        for o in objs(prefix):
            for i in (0, 1):
                c = [v.co[i] for v in o.data.vertices]
                mid, size = (min(c) + max(c)) / 2, max(c) - min(c)
                for v in o.data.vertices:
                    v.co[i] = mid + (v.co[i] - mid) * (1 - by * MM / size)
    return f


def delete(prefix):
    def f():
        for o in objs(prefix):
            bpy.data.objects.remove(o, do_unlink=True)
    return f


def cube(x, y, z, size):
    """A part nobody noticed: a small cube, in a collection that is checked."""
    def f():
        s = size / 2
        me = bpy.data.meshes.new("stray cube")
        me.from_pydata([((x + i * s) * MM, (y + j * s) * MM, (z + k * s) * MM) for i in (-1, 1) for j in (-1, 1) for k in (-1, 1)], [],
                       [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)])
        bpy.data.collections["Boards"].objects.link(bpy.data.objects.new("stray cube", me))
    return f


def slab(name, x0, y0, z0, x1, y1, z1):
    """A closed box, for example across an opening that must stay open."""
    def f():
        me = bpy.data.meshes.new(name)
        me.from_pydata([(x * MM, y * MM, z * MM) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)], [],
                       [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)])
        bpy.data.collections["Sled chassis"].objects.link(bpy.data.objects.new(name, me))
    return f


def shift_real_holes():
    """As if the screw positions had been read off the board 1.5 mm wrong."""
    ob = objs("HackRF Pro PCB (real KiCad design)")[0]
    ob["real_holes"] = json.dumps([(x, y + 1.5, d) for x, y, d in json.loads(ob["real_holes"])])


def tear(prefix):
    """Cut a cable in two: drop every face that crosses the middle of its bounding box."""
    def f():
        for o in objs(prefix):
            bm = bmesh.new()
            bm.from_mesh(o.data)
            y = [v.co.y for v in bm.verts]
            mid = (min(y) + max(y)) / 2
            bmesh.ops.delete(bm, geom=[g for g in bm.faces if min(v.co.y for v in g.verts) < mid < max(v.co.y for v in g.verts)], context="FACES")
            bm.to_mesh(o.data)
            bm.free()
    return f


def rename(prefix, name):
    def f():
        objs(prefix)[0].name = name
    return f


def config(old, new):
    return (old, new)


def circuit(old, new, rebuild=False, file="hardware/boards/build_boards.py"):
    """Change the circuits of the seven small boards, or another file; rebuild: the parts lists too."""
    return ("circuit", old, new, rebuild, file)


def dock(old, new):
    return circuit(old, new, file="hardware/dock/build_schematic.py")


def cover_cable(name, by):
    """One cable between the rail and its antenna cut to another length than the drawing says."""
    return {name: by}


FAULTS = [   # name, what to break, text the check must print
    ("cover hinge moved 20 mm off the wall", move("Cover hinge base", dy=20), "FAIL"),
    ("cover hinge screws missing", delete("Screw M2.5x12"), "Cover hinge base"),
    ("cover bracket screws missing", delete("Screw M2x8 socket head (cover bracket"), "Cover bracket"),
    ("cover hinge 1.5 mm too low", config("- FOOT_H + COVER[\"feet\"]) / 2", "- FOOT_H + COVER[\"feet\"]) / 2 - 1.5"), "pads are"),
    ("post in the way of the turning cover", slab("Side walls post", 150, 284, 20, 170, 290, 60), "turning the antenna cover"),
    ("cover's feet 1 mm off the table", move("Cover foot", dz=1.0), "the cover's feet stand"),
    ("folded whip proud of the cover", move("Cover whip (Kraken CH2)", dz=1.5), "stands proud"),
    ("raised whips under the open lid", config("LID_LEAN = (10.0, 24.0)", "LID_LEAN = (10.0, 40.0)"), "when it leans back"),
    ("rail plug beside its jack", move("Cover plug (HackRF)", dy=1.0), "misses its jack"),
    ("YouLoop missing", delete("YouLoop cable"), "Airspy HF+"),
    ("whip beside its jack", move("Cover whip (HackRF)", dx=1.0), "does not sit on its jack"),
    ("SMA jack of a whip missing", delete("Cover jack (Kraken CH2)"), "required part missing: Cover jack (Kraken CH2)"),
    ("one KrakenSDR cable shorter", cover_cable("Kraken CH3", -5.0), "KrakenSDR cables from board to whip"),
    ("fins deleted", delete("Fin stack (front)"), "required part missing: Fin stack (front)"),
    ("blower deleted", delete("Rear blower"), "required part missing: Rear blower"),
    ("front exhaust closed", slab("Side walls patch", 130, -0.5, 2.5, 182, 0, 11), "of its outlet through the wall is open"),
    ("blower beside its intake grille", config("rect=(124.25, 57.25, 174.25, 107.25)", "rect=(84.25, 57.25, 134.25, 107.25)"), "intake grille is only"),
    ("Linux computer missing", delete("Linux module"), "required part missing: Linux module"),
    ("Mac's converter stops too late after unplugging", config("shed_lag_s=20e-6", "shed_lag_s=1e-3"), "the input capacitors last"),
    ("input capacitors far too small", config("bulk_f=128e-6", "bulk_f=30e-6"), "the input capacitors last"),
    ("Mac port limits not trimmed", config("port_limit_tol=0.02", "port_limit_tol=0.10"), "current limit can come out at"),
    ("bridge feeds from one Mac port only", config("mac_ports_w=(15.0, 15.0)", "mac_ports_w=(15.0,)"), "no direction finding"),
    ("both bridge links charge the Mac", config('("Data to the Mac, 15 W from it", "Thunderbolt 4 L2")', '("140 W to the Mac, 15 W from it", "Thunderbolt 4 L2")'), "exactly one of the two links"),
    ("bridge plug 3 mm beside the Mac's port", move("Bridge plug (Thunderbolt 4 L1)", dy=3), "no plug in front of Thunderbolt 4 L1"),
    ("radio silence forgets the modem", config('silenced=["LTE + GNSS modem (est., LTE active)", ', "silenced=["), "can transmit but the switch does not cut it"),
    ("radio silence without its wire to the HackRF", config('"Dock -> HackRF": (1, 1)', '"Dock -> HackRF": (1, 0)'), "no control wire in Dock -> HackRF"),
    ("radio silence switch sunk into the wall", move("Radio silence switch", dy=1.0), "the switch cannot be reached"),
    ("heading jack missing", delete("Heading jack (3.5 mm"), "required part missing: Heading jack"),
    ("converter for 40 V at most", config("vin_max=60.0", "vin_max=40.0"), "outside the converters'"),
    ("HackRF guard bypassed", delete("Pigtail (HackRF radio)"), "HackRF guard: no pigtail"),
    ("HackRF plugged past its guard", move("MHF4 plug (HackRF)", dx=-60), "is not on the guard"),
    ("HackRF guard trips too late", config("trip_dbm=-7.0", "trip_dbm=0.0"), "HackRF guard trips at"),
    ("RFID tub almost on the table", move("RF window (Flipper Zero)", dz=-0.5), "above the table"),
    ("GNSS patch missing", delete("GNSS patch"), "required part missing: GNSS patch"),
    ("cube buried in the base plate", cube(100, 6.0, 1.25, 1.0), "buried: stray cube"),
    ("cube floating in the sled", cube(230.0, 62.0, 8.0, 1.0), "not attached: stray cube"),
    ("board shifted 3 mm", move("HackRF Pro PCB", dx=3), "collision"),
    ("board 1 mm above its bosses", move("Airspy HF+ Discovery (bare)", dz=1), "FAIL"),
    ("board screw missing", delete("Screw M2x5 (Proxmark3 RDV4 (bare) #1"), "Proxmark3 RDV4 (bare) is held by 3 screw"),
    ("jaw locating pin missing", delete("Locating pin (Jaw FR)"), "required part missing: Locating pin (Jaw FR)"),
    ("Mac stud 0.9 mm off", move("Stud screw (front left)", dx=0.9), "FAIL"),
    ("jaw liner 0.2 mm too far out", move("Jaw FL foam liner", dx=-0.2), "Jaw FL foam liner"),
    ("USB cable for the HackRF missing", delete("FFC (Dock -> HackRF)"), "Dock -> HackRF"),
    ("USB cable turns too close to its plug", config("(191.3, 105.1), (191.3, 117.9)", "(191.3, 109), (191.3, 116.5)"), "too short to reach the connector"),
    ("USB cable for the hub torn in two", tear("FFC (Dock -> USB hub)"), "separate pieces"),
    ("one 5 V contact for the KrakenSDR", config('"Dock -> KrakenSDR", ', None), "A per 5 V contact"),
    ("stick-on antennas side by side", move("Antenna element (Wi-Fi B)", dy=-52), "from its neighbour"),
    ("stick-on antenna too close to the board's copper", move("Antenna element (BLE)", dx=20), "from the antenna board"),
    ("LoRa antenna drawn smaller than the bought one", shrink("Antenna element (LoRa)", 0.9), "is drawn"),
    ("heat pipe hangs out of its groove", move("Heat pipe 4", dz=-0.4), "sticks out of the base plate"),
    ("heat pipe bent too tight", config("HP_BEND_R = 15.0", "HP_BEND_R = 8.0"), "bend radius"),
    ("blowers with a tenth of the airflow", config("q_max=", None), "above ambient"),
    ("stud holes without float", config("MOUNT_TOL = 0.7", "MOUNT_TOL = 1.5"), "stud bolts float only"),
    ("HackRF drawing 40 W", config('"HackRF (RX)": ', None), "A per 5 V contact"),
    ("HackRF screws off the real holes", shift_real_holes, "real mounting hole"),
    ("processor legs drawn into a cable", move("Small parts (Airspy HF+", dy=3), "small part: Small parts (Airspy HF+"),
    ("GPS cable over the Airspy's processor", move("Pigtail (GNSS)", dy=-6), "Pigtail (GNSS)"),
    ("a part that is not on the shopping list", rename("Latch spring (front left)", "Mystery spring"), "nobody says where to buy it"),
    ("one spring less than the shopping list says", rename("Latch spring (front left)", "Cover foot 9"), "but the model has"),
    ("front end too small for its parts", config("rect=(268.5, 55.5, 310.5, 70.5)", "rect=(268.5, 55.5, 310.5, 67.5)"), "parts would cover"),
    ("hub switches in another order than the firmware's", circuit('("LTE", "FRONT", "WIFI", "AIRSPY"', '("FRONT", "LTE", "WIFI", "AIRSPY"'), "the firmware means"),
    ("radio silence not wired to the LoRa node", circuit('("LORA", "SILENCE_N")', '("LORA", "SHED_N")'), "does not go off by wire"),
    ("load switch's fault output on the supply", dock('"OUT": vout, "DVDT"', '"OUT": vout, "~{FLT}": vout, "DVDT"'), "FLT must not hang on the supply"),
    ("the Mac's 28 V can come back in", dock('ic("2N7002K", {"G": "MACC_SRC_ON"', 'ic("2N7002K", {"G": "MACC_SRC_REQ"'), "could come back into VSYS"),
    ("power gate without its HGATE capacitor", dock(', C_("6n8 100V", f"{tag}_HG")', ""), "no capacitor on HGATE"),
    ("USB-C ports without a capacitor", dock('C_("2u2 100V", vbus', 'C_("2n2 100V", vbus'), "needs 1 to 10 uF at the port"),
    ("hub's fuse above what its cable stands", dock('"665", "USB hub', '"549", "USB hub'), "its fuse lets"),
    ("hub's fuse below everything at once", dock('"665", "USB hub', '"953", "USB hub'), "its fuse may open at"),
    ("slope resistor of another inductor", dock('"60k4")', '"88k7")'), "slope resistor does not suit"),
    ("Mac's voltage set with too slow a signal", circuit("TIM3->ARR = 99;", "TIM3->ARR = 279;", file="firmware/dock/main.c"), "drives DTRK at 57 kHz"),
    ("Linux computer fed through a signal pin", circuit('R_("10k", "+3V3", "LINUX_OFF_N")', 'R_("10k", "5V", "LINUX_OFF_N")'), "while it is off"),
    ("switched-off front end on the shared bus", circuit('"SCL": "SCL_FE"', '"SCL": "I2C_SCL"'), "hangs on the shared I2C bus"),
    ("Flipper Zero's 3.3 V regulator too small", circuit('ldo(kind="TLV1117LV33")', "ldo()"), "too small for the NFC transmitter"),
    ("heading cable's current limit too high", circuit('"HDG": "60k4"', '"HDG": "33k"'), "the switch to heading jack lets"),
    ("modem's current limit too low", circuit('"LTE": "24k"', '"LTE": "33k"'), "the switch to LTE modem may limit"),
    ("a USB-C port without a surge diode", dock(', ("J3", "VMACD", "TVS3300")):', '):'), "no surge diode at the socket"),
    ("28 V let through to a Mac that asked for 20 V", dock('("MCC_20V", "3k74")', '("MCC_20V", "2k43")'), "V while the Mac asked for 20 V"),
    ("20 V offered to the Mac in the place of another voltage", circuit("{5000, 9000, 15000, 20000}", "{5000, 20000, 15000, 9000}", file="firmware/dock/main.c"), "in another order than the clamp's steps"),
    ("one step of the Mac's voltage limit too low for its contract", dock('("MCC_9V", "14k")', '("MCC_9V", "21k5")'), "would cut into a contract of 9 V"),
    ("no second barrier between the charger's 48 V and the Mac", dock('for tag, port in (("GB", "charging"), ("GD", "data")):', 'for tag, port in (("GD", "data"),):'), "one broken MOSFET would put"),
    ("second barrier that closes too late", dock('R_("120k", "VSYS", f"{tag}_BB")', 'R_("240k", "VSYS", f"{tag}_BB")'), "the second barrier does not open between 5.6 and 10 V"),
    ("broken second barrier that nobody notices", dock('"D2": "GATE_FLT_N"', '"D2": f"{tag}_NN"'), "would stay unnoticed"),
    ("gate chip that touches both barriers", dock('"OUT": vout, "~{FLT}": "GATE_FLT_N"', '"OUT": "VSYS" if back else vout, "~{FLT}": "GATE_FLT_N"'), "this chip has pins on both sides of the barriers"),
    ("burnt first MOSFET that nobody notices", dock('R_("270k", "GD_SRC", "GD_SEE")', 'R_("270k", "VMACD", "GD_SEE")'), "a burnt first MOSFET would stay unnoticed"),
    ("5 V converter that burns through feeds the sled from the charger", dock('ic("2N7002KDW", {"G1": "OV5", "D1": "CHG_ON"', 'ic("2N7002KDW", {"G1": "OV5", "D1": "CHG_REQ"'), "would not take the charger off"),
    ("watch on the 5 V set too high", dock('R_("24k", "OV5_REF", "GND")', 'R_("12k", "OV5_REF", "GND")'), "would not take the charger off"),
    ("PD controller's voltage step that nobody reads back", dock('R_("1M", net, see) for net, see in (("MCC_9V", "SEE_9V"), ', 'R_("1M", net, see) for net, see in ('), "cannot see this step"),
    ("NFC coil with too few bridges", circuit('(("47p 50V", True), ("22p 50V", False))', '(("10p 50V", True), ("4p7 50V", False))'), "no setting of the bridges lets the NFC chip tune"),
    ("125 kHz coil with too few bridges", circuit('trim((("10n C0G 50V", True), ("10n C0G 50V", False), ', 'trim((("10n C0G 50V", True), '), "the bridges leave it up to"),
    ("PD controllers' settings open to be overwritten", dock('"WP": "ROM_LOCK"', '"WP": "GND"'), "settings could be overwritten"),
    ("restart of the dock's program cuts the Linux computer", dock('C_("100n 50V", "LINUX_HOLD"', 'C_("1n 50V", "LINUX_HOLD"'), "would cut the Linux computer's power without a shutdown"),
    ("pin that charges a capacitor without a resistor", dock('R_("1k", "LINUX_REQ", "LINUX_HOLD"', 'R_("10", "LINUX_REQ", "LINUX_HOLD"'), "would charge the capacitor at the Linux computer's switch"),
    ("USB data contacts open to a short with VBUS", dock('"MCC_C1", "MCC_C2", "USB_MCC")', '"MCC_C1", "MCC_C2")'), "the data contacts have no protection"),
    ("5 V latch that its own reference may trip", dock('R_("470", "+5V2", "OV5_B"', 'R_("1k", "+5V2", "OV5_B"'), "the 5 V latch could trip on the current"),
    ("current-limiting MOSFET without a gate resistor", dock('R_("10", f"{tag}_HG", f"{tag}_HGR"', 'R_("10k", f"{tag}_HG", f"{tag}_HGR"'), "no resistor at the gate of the MOSFET"),
    ("heading jack open to what its cable brings in", circuit('"IO1": "HDG_TX", "IO2": "HDG_RX"', '"IO1": "GND", "IO2": "HDG_RX"'), "the heading jack's contacts lead outdoors"),
    ("antenna that wind and dry air can charge", circuit('R_("100k", "ANT", "GND"', 'R_("10M", "ANT", "GND"'), "nothing leads an antenna's static charge away"),
    ("small MOSFET at the charger's input", dock("clamp=True, linear=True", "clamp=True"), "needs a MOSFET made for linear use"),
    ("guard's detector may trip above what the HackRF stands", circuit('R_("150", "TRIP_REF"', 'R_("191", "TRIP_REF"'), "the guard's threshold is"),
    ("a resistor nobody sells", circuit('R_("4R02", "DET_DECL"', 'R_("4R03", "DET_DECL"', rebuild=True), "has no part number and link"),
    ("one screw shifted 2 mm", move("Screw M2x4 (top plate #1)", dy=2), "FAIL"),
    ("flex connector in a size nobody sells", config("return next(k for k in FPC_SIZES if k >= ffc_signals(n5v, name))", "return ffc_signals(n5v, name)"), "-contact connector is sold"),
    ("hub cable without room for the fast shut-off", config('"Dock -> USB hub": (2, 6)', '"Dock -> USB hub": (2, 5)'), "signals planned, but the cable is drawn for"),
    ("HackRF cable ends far from its USB socket", config("(48, 157), (284, 157)]", "(48, 157), (188, 157)]"), "from the board's USB socket"),
    ("flex ends beside its board", config("(250.2, 128), (250.2, 98)]", "(250.2, 128), (250.2, 109)]"), "its connector is not on the Wi-Fi board"),
    ("bridge without a 5 A marker chip", config('"140 W to the Mac, 15 W from it": (50, 5, 0.48)', '"140 W to the Mac, 15 W from it": (20, 3, 0.48)'), "marker chip allows"),
    ("coax bought too short", config('"LTE": ("MHF4 to SMA jack", 12)', '"LTE": ("MHF4 to SMA jack", 10)'), "coax LTE: the bought cable"),
    ("cover coax bought too short", cover_cable("Kraken CH0", -3.0), "coax Kraken CH0 (cover): the bought cable"),
    ("heat pipe in a length nobody sells", config("(150, 200), (28, 200)", "(158, 200), (28, 200)"), "Heat pipe 1"),
    ("coax connector laid out in another place", circuit('["J2", 309.0, 157.0]', '["J2", 309.0, 158.0]', file="hardware/boards/lora/places.json"), "no connector where LoRa ends"),
    ("two parts of a board in one place", circuit('["U5", "pocket", 102.75, 89.0', '["U5", "pocket", 102.75, 80.0', file="hardware/boards/modem/places.json"), "stand in the same place"),
    ("part forgotten in a layout", circuit('["L1", "pocket", 199.0', '["X1", "pocket", 199.0', file="hardware/boards/usb_hub/places.json"), "layout usb_hub: without L1"),
    ("LoRa radio on its plug-in board", config("LORA_STACK = dict(module=3.0", "LORA_STACK = dict(module=4.4"), "does not fit the"),
    ("blower without its wires", delete("Lead (Rear blower)"), "required part missing: Lead (Rear blower) 1"),
    ("blower wires stop short", move("Lead (Right blower)", dy=-4), "from the blower"),
    ("coil wires stop short", move("Lead (Flipper Zero coil)", dx=1.0), "from the coil"),
    ("coax plugged in beside its connector", move("Pigtail (LTE)", dx=0.6), "does not start on the connector LTE"),
    ("blower 0.4 mm too close to its neighbour", move("Rear blower housing", dy=-0.4), "Rear blower housing (Delta ND35B00) and HackRF Pro PCB"),
    ("latch pawls rattle in their blocks", slim("Latch pawl", 0.3), "from Latch block, at most 0.15 mm"),
    ("exhaust deflector not against the wall", move("Exhaust deflector", dy=0.3), "from Side walls, at most 0.10 mm"),
    ("two cable connectors side by side", move("FFC connector A (Hub -> Proxmark3)", dx=-0.5), "FFC connector A (Hub -> Proxmark3), they need"),
    ("board against the plenum", move("KrakenSDR (bare board", dy=0.3), "between Plenum duct and KrakenSDR"),
    ("screw driven into a duct", move("Screw M2x4 (top plate #5)", dx=-5.35), "FAIL"),
    ("front end's springs longer than the gap", config("TOP_CLEAR = 3.1 ", "TOP_CLEAR = 3.3 "), "fit: and at the widest gap"),
    ("top plate too low for thick boards", config("TOP_CLEAR = 3.1 ", "TOP_CLEAR = 2.7 "), "fit: two crossing coax"),
    ("thermal pads that cannot give", config("PAD_RANGE = (0.2, 1.2)", "PAD_RANGE = (0.45, 0.6)"), "fit: thermal putty"),
    ("thin hard jaw liners", config("LINER_SQUEEZE = 0.45", "LINER_SQUEEZE = 0.15"), "fit: jaw liners"),
    ("bridge plugs with half the float", config("float=1.0", "float=0.5"), "fit: bridge plugs"),
    ("heat pipe grooves run into each other", config("(28, 235.2), (183.68, 235.2)", "(28, 235.6), (183.68, 235.6)"), "of metal between the grooves"),
    ("KrakenSDR bay for a small board only", config("KRAKEN_RECT = (3.7, 119.3", "KRAKEN_RECT = (8.0, 119.3"), "smaller than the largest board"),
    ("coax bent too tight", config("COAX_MIN_BEND = 4.0", "COAX_MIN_BEND = 5.5"), "tighter than"),
]


def broken_config(text, name, change):
    """Return sled_config.py with one number made wrong."""
    import re
    old, new = change
    assert old in text, f"{name}: {old!r} is not in sled_config.py"
    if new is None:
        rules = {
            '"Dock -> KrakenSDR", ': (r'("Dock -> KrakenSDR", \[.*?\], )\d+', r"\g<1>1"),
            "q_max=": (r"CFM = [\d.e-]+", "CFM = 4.7e-5"),
            '"HackRF (RX)": ': (r'("HackRF \(RX\)": )[\d.]+', r"\g<1>40.0"),
        }
        out, n = re.subn(rules[old][0], rules[old][1], text, count=1)
        assert n == 1, f"{name}: pattern not found"
        return out
    return text.replace(old, new, 1)


def run(folder):
    r = subprocess.run([sys.executable, str(folder / "scripts/check_model.py")], capture_output=True, text=True,
                       env={**os.environ, "OMP_NUM_THREADS": "1"})
    return r.returncode, r.stdout + r.stderr


def main():
    wanted = sys.argv[1:]
    faults = [("untouched model", None, "all checks passed")] + [f for f in FAULTS if not wanted or f[0] in wanted]
    wrong = []
    with tempfile.TemporaryDirectory() as tmp:
        jobs = []
        for k, (name, change, expect) in enumerate(faults):
            d = Path(tmp) / str(k)
            shutil.copytree(ROOT / "scripts", d / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
            (d / "model").mkdir()
            for part in ("hardware/dock", "hardware/boards", "firmware/dock"):          # circuits, their parts lists and the firmware's addresses
                shutil.copytree(ROOT / part, d / part, ignore=shutil.ignore_patterns("__pycache__", "build", "*.kicad_*", "*.pdf"))
            lengths = json.loads((MODEL.parent / "cable_lengths_mm.json").read_text())
            if isinstance(change, dict):
                for cable, by in change.items():
                    lengths["cover"][cable] += by
                    lengths["cover_spare"][cable] += by
                change = None
            (d / "model/cable_lengths_mm.json").write_text(json.dumps(lengths))
            if callable(change):
                bpy.ops.wm.open_mainfile(filepath=str(MODEL))
                bpy.context.view_layer.update()
                change()
                bpy.ops.wm.save_as_mainfile(filepath=str(d / "model/osint_sled.blend"), copy=True)
            else:
                (d / "model/osint_sled.blend").symlink_to(MODEL)
                if change and change[0] == "circuit":
                    prog = d / change[4]
                    text = prog.read_text()
                    assert change[1] in text, f"{name}: {change[1]!r} is not in {change[4]}"
                    prog.write_text(text.replace(change[1], change[2], 1))
                    if change[3]:
                        subprocess.run([sys.executable, str(prog)], capture_output=True)
                elif change:
                    cfg = d / "scripts/sled_config.py"
                    cfg.write_text(broken_config(cfg.read_text(), name, change))
            jobs.append((name, expect, d))
        with ThreadPoolExecutor(max(1, (os.cpu_count() or 2) - 1)) as pool:
            results = list(pool.map(lambda j: run(j[2]), jobs))
        for (name, expect, _), (code, out) in zip(jobs, results):
            should_pass = name == "untouched model"
            crashed = "Traceback" in out
            why = next((line for line in out.splitlines() if line.startswith("FAIL") and expect in line), "")
            ok = not crashed and (code == 0 and expect in out if should_pass else code != 0 and why != "")
            print(f"{'ok  ' if ok else 'BAD '} {name:38s} {'passes' if code == 0 else why or ('crashed' if crashed else 'failed for another reason')}")
            if not ok:
                wrong.append(name)
                print("\n".join("       " + line for line in out.splitlines() if "FAIL" in line or "Error" in line)[:1500])
    print(f"\n{len(jobs) - len(wrong)} of {len(jobs)} behaved as expected")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
