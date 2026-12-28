"""Footprints KiCad's own library does not have, for the seven small boards: writes boards.pretty.

    python hardware/boards/footprints.py

Where each comes from, and how sure it is, stands beside it and in LAYOUT.md. One is provisional: the middle pad of the TSS2-53LNB+ is
KiCad's for a 2 x 2 mm DFN, because the maker's drawing (PL-760) could not be read here. Compare it before ordering.
"""
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "dock"))
import footprints as F  # noqa: E402
from footprints import box, line, pad, write  # noqa: E402

OUT = F.OUT = HERE / "boards.pretty"
BARE = '"F.Cu" "F.Mask"'


def copy(lib, name, new, change=(), renumber=None):
    """One of KiCad's own footprints under a new name, with other pad names."""
    t = (F.KICAD / f"{lib}.pretty/{name}.kicad_mod").read_text().replace(f'"{name}"', f'"{new}"')
    for a, b in change:
        t = t.replace(f'(pad "{a}"', f'(pad "{b}"')
    if renumber:
        t = re.sub(r'\(pad "(\d+)"', lambda m: f'(pad "{int(m[1]) + renumber}"', t)
    (OUT / f"{new}.kicad_mod").write_text(re.sub(r"\(model.*?\n\t\)\n", "", t, flags=re.S))


def rows(first, last, x, y, dx, dy, w, h):
    return [pad(str(first + k), x + k * dx, y + k * dy, w, h, "rect") for k in range(last - first + 1)]


def eg25():
    """Quectel EG25-G, 29 x 32 mm, seen from above with pin 1 at the top left, long side across. The same in the open files of two LTE sticks
    (Koppar-AI/koppar-lte-modem, whose board runs, and in-jun/usb-lte-modem). Pins 73 to 84 do not exist in it."""
    p = 1.3
    b = rows(1, 7, -15.75, -12.6, 0, p, 2.5, .8) + rows(8, 18, -15.75, -.4, 0, p, 2.5, .8) + rows(141, 142, -15.75, -3.0, 0, p, 2.5, .8)
    b += rows(19, 36, -9.55, 14.25, p, 0, .8, 2.5) + rows(37, 47, 15.75, 12.6, 0, -p, 2.5, .8) + rows(48, 54, 15.75, -4.8, 0, -p, 2.5, .8) + rows(143, 144, 15.75, -1.7, 0, -p, 2.5, .8)
    b += rows(55, 72, 12.55, -14.25, -p, 0, .8, 2.5) + rows(113, 114, -10.85, -14.25, -p, 0, .8, 2.5) + rows(115, 116, -10.85, 14.25, -p, 0, .8, 2.5)
    n = 85
    for x in (8.2, 5.0, 1.6, -1.6, -5.0, -8.2):
        for y in (-9.6, -4.8, 0.0, 4.8, 9.6):
            if abs(x) > 2 or y:
                b.append(pad(str(n), x, y, 2.0, 3.0, "rect"))
                n += 1
    b += rows(117, 128, -11.0, -11.0, 0, 2.0, 1.1, 1.1) + rows(129, 140, -13.0, -11.0, 0, 2.0, 1.1, 1.1)
    b += [box(-16, -14.5, 16, 14.5, "F.Fab", .1), line([(-17.2, -13.4), (-17.2, -14.0), (-16.4, -14.0)], "F.SilkS")]
    write("Quectel_EG25-G", "Quectel EG25-G LTE modem, LCC + LGA, 29 x 32 x 2.4 mm", b, (-17.2, -15.7, 17.2, 15.7))


def rak4630():
    """RAKwireless RAK4630, 23 x 15 mm. From one open file only: pashamray/rak4630_interface (MIT)."""
    b = rows(1, 13, 8.2, -7.37, -1.2, 0, .9, 1.3) + rows(14, 15, -11.37, -5.41, 0, 1.2, 1.3, .9) + rows(16, 22, -11.37, -1.81, 0, 1.2, 1.3, .9)
    b += rows(23, 35, -8.7, 7.37, 1.2, 0, .9, 1.3) + rows(36, 37, 11.37, 5.45, 0, -1.2, 1.3, .9) + rows(38, 44, 11.37, 1.85, 0, -1.2, 1.3, .9)
    b += [box(-11.5, -7.5, 11.5, 7.5, "F.Fab", .1), line([(9.0, -8.3), (9.6, -8.3)], "F.SilkS")]
    write("RAK4630", "RAKwireless RAK4630 LoRa module, 23 x 15 x 3 mm", b, (-12.3, -8.3, 12.3, 8.3))


def mhf4():
    """I-PEX MHF4 jack 20449-001E: signal at -y, ground all round. The maker's land pattern: 0.60 x 0.55 signal, 0.5 wide sides."""
    b = [pad("1", 0, -.975, .6, .55, "rect"), pad("2", 0, 1.0, .5, .5, "rect"), pad("2", -1.0, 0, .5, 1.58, "rect"), pad("2", 1.0, 0, .5, 1.58, "rect"), box(-1, -1, 1, 1, "F.Fab", .1)]
    write("IPEX_MHF4_20449-001E", "I-PEX MHF4 coax jack 20449-001E, 1.2 mm with its plug", b, (-1.35, -1.35, 1.35, 1.35))


def sim():
    """SHOU HAN "NANO SIM 7P H1.37" (LCSC C7529384), push-push. From in-jun/usb-lte-modem, whose board carries it. The card goes in from +y."""
    b = [pad(n, x, -6.74, w, 1.138, "rect") for n, x, w in (("C1", .25, .8), ("C2", -2.29, .8), ("C3", -4.83, .8), ("C5", 1.52, .7), ("C6", -1.02, .8), ("C7", -3.56, .8), ("CD", 2.47, .7))]
    b += [pad("SH", x, y, .7, 2.4, "rect") for x in (-6.5, 6.5) for y in (-5.26, 6.74)] + [pad("", x, 5.49, .8, .8, "circle", (.8,)) for x in (-5.0, 3.5)]
    b += [box(-6.86, -6.2, 6.86, 7.52, "F.Fab", .1)]
    write("SIM_nano_ShouHan_7P_H1.37", "Nano SIM socket, push-push, 13.7 x 13.7 x 1.37 mm", b, (-7.1, -7.55, 7.1, 8.2))


def tf01a():
    """HYC TF-01A microSD socket. From the part library of LCSC (EasyEDA). Contact 9 there is the card switch, called CD here; 9 here is the shell."""
    b = [pad(str(k + 1), 2.24 - 1.1 * k, -5.451, .6, 1.3, "rect") for k in range(8)] + [pad("CD", -6.56, -5.451, .6, 1.3, "rect")]
    b += [pad("9", x, y, w, h, "rect") for x, y, w, h in ((-7.76, -4.6, 1.2, 1.4), (6.92, -4.6, 1.2, 1.4), (-7.76, 5.1, 1.2, 2.0), (7.76, 5.1, 1.2, 2.0))]
    b += [pad("", x, 5.39, 1.0, 1.0, "circle", (1.0,)) for x in (-4.95, 3.05)] + [box(-7.4, -5.6, 7.4, 8.9, "F.Fab", .1)]
    write("microSD_HYC_TF-01A", "HYC TF-01A microSD socket, 1.85 mm high; the card goes in from +y", b, (-8.5, -6.3, 8.5, 9.0))


def balun():
    """TDK HHM1591A2: the maker's land pattern (pads 0.35 x 0.5, 0.65 apart). 1 2 3 on one side, 4 5 6 back on the other."""
    b = [pad(n, x, y, .35, .5, "rect") for n, x, y in (("1", -.65, .65), ("2", 0, .65), ("3", .65, .65), ("4", .65, -.65), ("5", 0, -.65), ("6", -.65, -.65))]
    write("TDK_HHM1591A2", "TDK HHM1591A2 balun with matching for the CC1101, 2.0 x 1.25 x 0.7 mm", b + [box(-1, -.625, 1, .625, "F.Fab", .1), line([(-1.1, .95), (-1.1, .3)], "F.SilkS")], (-1.2, -1.1, 1.2, 1.1))


def sky16602():
    """Skyworks SKY16602-632LF limiter: the land pattern of its data sheet (202945N, figure 12). Its numbers are 0.672, 1.350, 0.750 and 0.125 (pads 1, 2),
    0.532, 0.363 and 0.500 (pad 3), 0.528, 0.368 and 0.896 (pad 4), each from the middle. The libraries of CERN (within 0.05 mm), SamacSys and natsfr/kicad-components show the same pads in the same places."""
    b = [pad("1", -.672, -1.05, .25, .6, "rect"), pad("2", -.672, 1.05, .25, .6, "rect"), pad("3", -.532, 0, .726, 1.0, "rect"), pad("4", .528, 0, .736, 1.792, "rect"), box(-1.15, -1.15, 1.15, 1.15, "F.Fab", .1), line([(-1.3, -1.05), (-1.3, -1.35), (-1.05, -1.35)], "F.SilkS")]
    write("Skyworks_SKY16602-632LF", "Skyworks SKY16602-632LF limiter, 2.3 x 2.3 mm; pad 4 must stay apart from ground", b, (-1.4, -1.5, 1.4, 1.5))


def lxrw():
    """Murata LXRW19V, 1.3 x 0.9 mm, tuning capacitor. Its data sheet gives six sizes without saying in words where each belongs: 0.20, 0.25, 0.28, 0.50, 0.26, 0.30. They
    fit the body in one way only: 0.20 + 0.26 + 0.28 + 0.26 + 0.20 along it and 0.25 + 0.30 + 0.25 across it, each with 0.05 to the edge. So four corner pads of
    0.20 x 0.25 and one of 0.28 x 0.50 in the middle (contact 5, not used). That 1 to 4 run round the corners counter-clockwise is the custom, and still to be compared."""
    b = [pad(n, x, y, .24, .28, "rect") for n, x, y in (("1", -.52, .285), ("2", .52, .285), ("3", .52, -.285), ("4", -.52, -.285))] + [pad("5", 0, 0, .28, .5, "rect")]
    write("Murata_LXRW19V", "Murata LXRW19V variable capacitor, 1.3 x 0.9 x 0.6 mm", b + [box(-.65, -.45, .65, .45, "F.Fab", .1), line([(-.8, .6), (-.8, .2)], "F.SilkS")], (-.8, -.6, .8, .6))


def pads():
    b = [pad(str(k + 1), 0, 1.5 * k - 2.25, 1.6, 1.0, layers=BARE) for k in range(4)]
    write("Pads_4_wires", "Four bare pads for enamelled wires, 1.5 mm apart", b, (-1.0, -2.95, 1.0, 2.95), "smd exclude_from_pos_files")
    b = [pad(str(k + 1), 0, 1.5 * k - 3.75, 1.6, 1.0, layers=BARE) for k in range(6)]
    write("Pads_6_wires", "Six bare pads for wires, 1.5 mm apart", b, (-1.0, -4.45, 1.0, 4.45), "smd exclude_from_pos_files")
    write("Pads_bridge", "Two bare pads, bridged by hand", [pad(n, x, 0, .9, 1.2, layers=BARE) for n, x in (("1", -.65), ("2", .65))], (-1.3, -.8, 1.3, .8), "smd exclude_from_pos_files")


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    if len(sys.argv) > 1:
        F.KICAD = Path(sys.argv[1])
    eg25(), rak4630(), mhf4(), sim(), tf01a(), balun(), sky16602(), lxrw(), pads(), F.swd()
    copy("Connector_Hirose_DF40", "Hirose_DF40C-100DS-0.4V_2x50_P0.4mm", "Hirose_DF40C-100DS_101-200", renumber=100)
    for n_ in (6, 8, 10, 16, 22, 34):
        F.fh34srj(n_)
    print(*sorted(q.stem for q in OUT.glob("*")), sep="\n")
