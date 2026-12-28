"""Footprints KiCad's own library does not have, for the dock board: writes dock.pretty.

    python hardware/dock/footprints.py

Each was compared with at least two footprints drawn independently by others, because the makers' drawings could only be read as text here. Check them
against the drawings before ordering.
"""
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "dock.pretty"
KICAD = Path("/usr/share/kicad/footprints")
ALL_SMD, THT = '"F.Cu" "F.Mask" "F.Paste"', '"*.Cu" "*.Mask"'


def pad(num, x, y, w, h, shape="roundrect", drill=None, layers=None):
    ratio = " (roundrect_rratio 0.2)" if shape == "roundrect" else ""
    if drill:
        d = f"(drill oval {drill[0]} {drill[1]})" if len(drill) == 2 else f"(drill {drill[0]})"
        kind = "thru_hole" if num else "np_thru_hole"
        return f'  (pad "{num}" {kind} {shape} (at {x:g} {y:g}) (size {w:g} {h:g}) {d} (layers {layers or THT}))'
    return f'  (pad "{num}" smd {shape} (at {x:g} {y:g}) (size {w:g} {h:g}) (layers {layers or ALL_SMD}){ratio})'


def box(x0, y0, x1, y1, layer, w=0.05):
    return f'  (fp_rect (start {x0:g} {y0:g}) (end {x1:g} {y1:g}) (stroke (width {w}) (type solid)) (fill no) (layer "{layer}"))'


def line(pts, layer, w=0.12):
    return "\n".join(f'  (fp_line (start {a[0]:g} {a[1]:g}) (end {b[0]:g} {b[1]:g}) (stroke (width {w}) (type solid)) (layer "{layer}"))' for a, b in zip(pts, pts[1:]))


def write(name, descr, body, court, attr="smd"):
    text = "(effects (font (size 0.6 0.6) (thickness 0.1)))"
    (OUT / f"{name}.kicad_mod").write_text(
        f'(footprint "{name}" (version 20241229) (generator "footprints.py") (layer "F.Cu")\n  (descr "{descr}")\n  (attr {attr})\n'
        f'  (property "Reference" "REF**" (at 0 0 0) (layer "F.Fab") {text})\n  (property "Value" "{name}" (at 0 1 0) (layer "F.Fab") (hide yes) {text})\n'
        + "\n".join(body) + "\n" + box(*court, "F.CrtYd") + "\n)\n")


def usb_c():
    """GCT USB4500-03: mid-mount, 16 contacts, for a 1.6 mm board. y points out of the socket: its front stands at +2.1, the board's edge at +1.6,
    the cut-out reaches from there to -4.5 (9.24 wide). The four shell tabs stand in slots 4 mm apart, 5.62 from the middle.
    The contacts end at -5.1. LCSC's library, drawn from GCT's sheet, has their pads from -4.6 to -5.7, right at the cut-out. A board house needs 0.2 mm of bare board there, so
    ours run from -4.7 to -5.9, and the cut-out ends 0.1 mm behind the socket instead of 0.2: every contact then lies on its pad for 0.4 mm."""
    xs = {"A1": -3.35, "B12": -3.05, "A4": -2.55, "B9": -2.25, "B8": -1.75, "A5": -1.25, "B7": -.75, "A6": -.25, "A7": .25, "B6": .75, "A8": 1.25, "B5": 1.75, "B4": 2.25, "A9": 2.55, "B1": 3.05, "A12": 3.35}
    body = [pad(n, x, -5.3, 0.3, 1.2, "rect") for n, x in xs.items()]
    body += [pad("SH", sx * 5.62, y, 1.0, h, "oval", (0.6, h - 0.4)) for sx in (-1, 1) for y, h in ((-4.0, 1.8), (0.0, 2.2))]
    body += [box(-4.47, -4.4, 4.47, 2.1, "F.Fab", 0.1), line([(-6.4, 1.6), (-4.62, 1.6), (-4.62, -4.5), (4.62, -4.5), (4.62, 1.6), (6.4, 1.6)], "Dwgs.User", 0.1)]
    write("USB_C_GCT_USB4500-03", "GCT USB4500-03 USB-C socket, 16 contacts, mid-mount, 48 V 5 A. Needs the board cut-out drawn on Dwgs.User", body, (-6.4, -6.15, 6.4, 2.2))


def fh34srj(n):
    """Hirose FH34SRJ: contacts at -y, the flex goes in from +y (seen on Hirose's own 3D model); contact 1 on the right, seen from above."""
    e = 0.25 * (n - 1)
    body = [pad(str(k + 1), e - 0.5 * k, -1.25, 0.3, 0.8, "rect") for k in range(n)] + [pad("MP", s * (e + 1.0), 1.25, 0.4, 0.8, "rect") for s in (-1, 1)]
    w = e + 1.25
    body += [box(-w, -1.9, w, 1.9, "F.Fab", 0.1), line([(e + 0.45, -1.3), (e + 0.75, -1.6), (e + 0.75, -1.0), (e + 0.45, -1.3)], "F.SilkS"), line([(-e, 2.1), (e, 2.1)], "F.SilkS")]
    write(f"Hirose_FH34SRJ-{n}S-0.5SH", f"Hirose FH34SRJ-{n}S-0.5SH, flat flex connector, 0.5 mm, 1.0 mm high", body, (-w - .2, -2.0, w + .2, 2.1))


def rpw():
    """TI RPW0010A, 2 x 2 mm: long IN and OUT pads in the middle, L-shaped corner pads. After KiCad's merge requests 3703 and 4677."""
    body = []
    for num, sx, sy in (("1", -1, -1), ("4", -1, 1), ("7", 1, 1), ("10", 1, -1)):
        body += [pad(num, sx * .9, sy * .7, .6, .3, "rect"), pad(num, sx * .725, sy * .875, .25, .65, "rect")]
    body += [pad(num, sx * .9, y, .6, .25, "rect") for num, sx, y in (("2", -1, -.225), ("3", -1, .225), ("8", 1, .225), ("9", 1, -.225))]
    body += [pad("5", -.25, 0, .3, 2.4, "rect"), pad("6", .25, 0, .3, 2.4, "rect"), box(-1, -1, 1, 1, "F.Fab", 0.1), line([(-1.45, -.8), (-1.45, -1.4), (-.9, -1.4)], "F.SilkS")]
    write("TI_RPW0010A", "TI RPW0010A VQFN-HR, 10 contacts, 2 x 2 mm (TPS25947)", body, (-1.35, -1.35, 1.35, 1.35))


def q3a():
    """KiCad's 3.3 x 3.3 mm NexFET footprint with the pads named S, G and D like the symbol."""
    t = (KICAD / "Package_SON.pretty/VSON-8_3.3x3.3mm_P0.65mm_NexFET.kicad_mod").read_text()
    for a, b in (("1", "S"), ("2", "S"), ("3", "S"), ("4", "G"), ("5", "D")):
        t = t.replace(f'(pad "{a}"', f'(pad "{b}"')
    t = t.replace('"VSON-8_3.3x3.3mm_P0.65mm_NexFET"', '"TI_Q3A_NexFET"')
    (OUT / "TI_Q3A_NexFET.kicad_mod").write_text(re.sub(r"\(model.*?\n\t\)\n", "", t, flags=re.S))


def tdson():
    """KiCad's SuperSO8 footprint with the pads named S, G and D like the symbol (Infineon ISC035N10NM5LF2)."""
    t = (KICAD / "Package_TO_SOT_SMD.pretty/TDSON-8-1.kicad_mod").read_text()
    for a, b in (("1", "S"), ("2", "S"), ("3", "S"), ("4", "G"), ("5", "D")):
        t = t.replace(f'(pad "{a}"', f'(pad "{b}"')
    (OUT / "Infineon_TDSON-8.kicad_mod").write_text(re.sub(r"\(model.*?\n\t\)\n", "", t.replace('"TDSON-8-1"', '"Infineon_TDSON-8"'), flags=re.S))


def powerpak():
    """KiCad's PowerPAK SO-8 footprint with the pads named S, G and D like the symbol (Vishay SI7469DP)."""
    t = (KICAD / "Package_SO.pretty/PowerPAK_SO-8_Single.kicad_mod").read_text()
    for a, b in (("1", "S"), ("2", "S"), ("3", "S"), ("4", "G"), ("5", "D")):
        t = t.replace(f'(pad "{a}"', f'(pad "{b}"')
    (OUT / "Vishay_PowerPAK_SO-8.kicad_mod").write_text(re.sub(r"\(model.*?\n\t\)\n", "", t.replace('"PowerPAK_SO-8_Single"', '"Vishay_PowerPAK_SO-8"'), flags=re.S))


def veb():
    """TI VEB0006A, 1.6 x 1.6 mm (TVS5200): three ground contacts on one side, three inputs on the other, 0.5 mm apart, the rows 1.5 mm apart."""
    body = [pad(str(k + 1), -.75, .5 * (k - 1), .5, .25, "rect") for k in range(3)] + [pad(str(6 - k), .75, .5 * (k - 1), .5, .25, "rect") for k in range(3)] + [box(-.8, -.8, .8, .8, "F.Fab", 0.1)]
    write("TI_VEB0006A", "TI VEB0006A UQFN-HR, 6 contacts, 1.6 x 1.6 mm (TVS5200)", body, (-1.1, -0.95, 1.1, 0.95))


def yzf():
    """KiCad's 4-ball WLCSP, 0.5 mm pitch, with a courtyard for close neighbours: KiCad's own keeps 1 mm free all round (TI YZF, TVS3300)."""
    t = (KICAD / "Package_CSP.pretty/WLCSP-4_0.89x0.89mm_Layout2x2_P0.5mm.kicad_mod").read_text()
    t = re.sub(r'\n\t\((?:fp_line|fp_rect|fp_poly)(?:(?!\n\t\)).)*?"F\.CrtYd".*?\n\t\)', "", t, flags=re.S)
    t = re.sub(r"\(model.*?\n\t\)\n", "", t.replace('"WLCSP-4_0.89x0.89mm_Layout2x2_P0.5mm"', '"TI_YZF_WLCSP-4"'), flags=re.S)
    (OUT / "TI_YZF_WLCSP-4.kicad_mod").write_text(t.rstrip()[:-1] + box(-.7, -.7, .7, .7, "F.CrtYd") + "\n)\n")


def pcm12():
    """KiCad's C&K PCM12 with its four feet named MP."""
    t = (KICAD / "Button_Switch_SMD.pretty/SW_SPDT_PCM12.kicad_mod").read_text()
    t = t.replace('(pad "" smd', '(pad "MP" smd').replace('"SW_SPDT_PCM12"', '"CK_PCM12"')
    (OUT / "CK_PCM12.kicad_mod").write_text(re.sub(r"\(model.*?\n\t\)\n", "", t, flags=re.S))


def swd():
    body = [pad(str(k + 1), 1.27 * (k - 2), 0, 0.9, 1.6, layers='"F.Cu" "F.Mask"') for k in range(5)] + [line([(-3.3, -.6), (-3.3, .6)], "F.SilkS")]
    write("SWD_5pads", "Five bare pads for programming, 1.27 mm apart: 3.3 V, SWDIO, SWCLK, reset, ground", body, (-3.1, -.95, 3.1, .95), "smd exclude_from_pos_files")


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    if len(sys.argv) > 1:
        KICAD = Path(sys.argv[1])
    usb_c(), rpw(), q3a(), tdson(), powerpak(), veb(), yzf(), pcm12(), swd()
    for n_ in (14, 20, 22, 34):
        fh34srj(n_)
    print(*sorted(q.stem for q in OUT.glob("*")), sep="\n")
