"""One PDF for the engineer who reviews the eight boards: how every risk was dealt with, the checks for the first boards, then every diagram and layout.

    python3 hardware/review_pack/build.py out.pdf        (needs KiCad 9, pymupdf, pillow, and Chromium or Chrome for the text pages)

KiCad 9 draws the diagrams and the layers afresh from the files beside it.
CHROME and KICAD_CLI name the programs where they are not on the path."""
import csv
import html
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pymupdf

HERE = Path(__file__).resolve().parent
HW = HERE.parent
sys.path[:0] = [str(HERE), str(HW), str(HW.parent / "scripts")]
import bom  # noqa: E402
from draw_layouts import CLI, MM, copper, export, frame  # noqa: E402
from points import CHECKS, GROUPS, RISKS, SETTLED  # noqa: E402

A3 = pymupdf.paper_rect("a3-l")
INK, GREY = (0.1, 0.12, 0.15), (0.42, 0.45, 0.5)
LAYERS = {
    "dock": ["signals, small parts", "ground", "5.1 V, 3.3 V, Mac's supply, some signals", "48 V, some signals", "ground", "signals", "ground", "signals, power parts"],
    6: ["signals", "ground", "supply", "supply and signals", "ground", "signals"],
    4: ["signals", "ground", "supply", "signals"],
    2: ["signals", "signals"],
}
# folder, title, size, layers, what it does, numbers, drawings of the layout
BOARDS = [
    ("dock", "Dock", "131 x 41 x 1.6 mm", "Takes the charger (USB PD, up to 48 V 5 A), feeds the Mac (up to 28 V 5 A) and every radio (5.12 V, up to 11.8 A), carries the USB lines, runs the power logic, and keeps the charger's voltage away from the Mac.",
     [("Charger input", "5 to 48 V, 5 A; gate limit 6.2 A"), ("To the Mac", "5 to 28 V, 5 A; back from it 5 V, 2.9 A per port"), ("Mac's port, highest voltage", "5.9, 10.2, 16.5, 21.8 or 30.4 V, by contract, without software"), ("Second barriers", "Q20 and Q21, closed above 9.5 V on VSYS at the latest; no chip and no copper closer than 0.22 mm joins their two sides"), ("5 V out of control", "above 6.5 V a latch takes the charger and the converter off, without software"),
      ("5 V converter", "LM5177, 400 kHz, 2.2 µH, 2.5 mΩ; 11.8 A from 20 V up, 8 A from 15 V"), ("Mac converter", "LM5177, 400 kHz, 4.7 µH, 3 mΩ; 28 V scaled down by DTRK"), ("3.3 V", "TPS62933 converter"),
      ("Load switches", "TPS259470A: KrakenSDR 3.0 A, HackRF 1.0 A, Linux 1.8 A, hub 5.0 A; all open above 5.9 V"), ("Too hot or 5 V too low", "TMP390 (100 °C, back at 90 °C) and the converter's PGOOD pull POWER_OK low: Mac, KrakenSDR and HackRF go off by wire"),
      ("Copper loss", "48 V rail 21 mV at 5 A; Mac's supply 119 mV, 0.60 W at 5 A; 5 V rail 47 mV, 0.24 W at 8 A; hub 16 mV at 4.45 A"), ("Hottest via", "2.1 A, 0.5 mm with a 0.25 mm hole, filled, on the 5 V rail")], ["dock"]),
    ("usb_hub", "USB hub", "113 x 20 x 1.6 mm", "Seven-port USB 2.0 hub (USB2517), a load switch for each small radio, the controller of the three blowers. Fed by the dock over a 34-contact flat cable.",
     [("Supply", "5 V, 2.6 A planned, 4.45 A steady worst case, 5.3 A for 0.6 ms"), ("Load switches", "each with its own limit: TPS2553 0.72 to 0.87 A, heading jack 0.39 to 0.50 A, modem 2.1 to 2.4 A (TPS25221)"), ("Copper loss", "32 mV with everything at 5.3 A"), ("3.3 V", "TPS62933 converter, 0.2 A estimated, 0.4 A at most: 0.15 W of heat instead of 0.8 W before"),
      ("Shut-off by wire", "SHED_N (charger gone) and SILENCE_N (radio silence) act without software")], ["usb_hub"]),
    ("modem", "Modem carrier", "50 x 44 x 1.6 mm", "Quectel EG25-G (LTE and GNSS), SIM socket, 3.8 V converter, a small USB hub and a serial bridge.",
     [("3.8 V", "TPS62933, up to 2 A, 2 x 100 µF beside the modem"), ("Bursts", "2G is locked out by software; a burst would pull the modem's 5 V to 4.74 V"), ("Antennas", "LTE and GNSS on MHF4 jacks, 3.3 V for the active GNSS antenna")], ["modem"]),
    ("front_end", "HackRF front end", "42 x 15 x 1.6 mm", "Between the antenna and the HackRF: 1090 MHz filter, high-pass or straight through, amplifier with bypass, two limiter stages, power detector that opens the last switch, and a transmit path.",
     [("Amplifier", "TSS2-53LNB+, 22 dB"), ("Protection", "SKY16602-632LF, two pairs of BAT15-02EL with 3 dB pads, then ADL5904 and HMC849A; trips at about -10 dBm, at worst -7 dBm"), ("Loop from the amplifier's output back to its input", "-30 dB at 1 GHz, -19 dB at 5 and 6 GHz, gain included, calculated"), ("Shield", "bare gold rim on the bare aluminium of the pocket; two spring contacts to the top plate"),
      ("50 Ω lines", "0.28 mm wide over 0.21 mm of dielectric, 49 Ω"), ("State when unpowered or silent", "receive, straight through; transmitting is blocked by wire")], ["front_end"]),
    ("flipper", "Flipper Zero circuits", "67 x 36 x 1.6 mm", "The Flipper Zero's circuits without its case: STM32WB55 processor, CC1101 Sub-GHz radio, ST25R3916B NFC, 125 kHz reader, microSD.",
     [("Supply", "5 V, about 1.3 W while NFC sends; 3.3 V from a TLV1117LV33"), ("Sub-GHz", "CC1101, balun from 350 MHz, three switched low-pass filters"), ("NFC matching", "about 24 Ω; the chip tunes itself with varactors (LXRW19V), solder bridges take it to coils of 0.67 to 0.98 µH")], ["flipper"]),
    ("linux", "Linux carrier", "44 x 59 x 1.0 mm", "Holds a Raspberry Pi Compute Module 5 and brings its three USB lines to the dock.",
     [("Supply", "5 V, 1.6 A flat out; dock's fuse 1.63 to 1.99 A; four contacts for 0.5 A each"), ("Rule", "nothing may put a voltage on the module while it is off, hence U1 and the pull-up on the module's own 3.3 V")], ["linux"]),
    ("lora", "LoRa carrier", "35 x 30 x 1.6 mm", "Holds a RAK4630 (nRF52840 and SX1262) with its 3.3 V regulator and an antenna jack.", [("Supply", "5 V, AP2112K-3.3"), ("Footprint", "RAK4630 pads as in RAKwireless's own drawing")], ["lora"]),
    ("coils", "RFID coils", "18 x 12.5 x 0.8 mm; 60 x 34 and 40 x 16 x 0.6 mm", "Tuning tab for the Proxmark3, and two boards that each carry a printed 13.56 MHz coil and an opening for a wire coil for 125 kHz.",
     [("Proxmark3, in place", "13.56 MHz 1.39 to 1.48 µH; 125 kHz 146 to 156 µH"), ("Flipper Zero, in place", "13.56 MHz 0.76 to 0.81 µH; 125 kHz 45 to 49 µH"), ("Range", "from thin glue and strong ferrite to thick glue and weak ferrite; solder bridges on the tab and the Flipper Zero board reach at least 12 % below and 19 % above")], ["coils", "coil_proxmark3", "coil_flipper"]),
]
CSS = """
@page { size: A4; margin: 17mm 17mm 18mm 17mm }
* { box-sizing: border-box } body { font: 10pt/1.42 'Liberation Sans', Arial, sans-serif; color: #1a1e25; margin: 0 }
h1 { font-size: 23pt; line-height: 1.15; margin: 0 0 3mm } h2 { font-size: 14.5pt; margin: 8mm 0 2.5mm; break-after: avoid } h3 { font-size: 11pt; margin: 0 0 1mm }
p { margin: 0 0 2.4mm } .lead { font-size: 11.5pt } .grey { color: #5b6370 } .new { break-before: page }
.warn { border: 1.2pt solid #b3261e; padding: 3mm 4mm; margin: 4mm 0 } table { border-collapse: collapse; width: 100%; margin: 2mm 0 3mm }
th { text-align: left; font-weight: 700; border-bottom: 1pt solid #1a1e25; padding: 1.2mm 2mm 1.2mm 0; vertical-align: bottom } td { border-bottom: .4pt solid #c5cad2; padding: 1.3mm 2mm 1.3mm 0; vertical-align: top }
tr { break-inside: avoid } .r { text-align: right; padding-right: 5mm; white-space: nowrap } .r:last-child { padding-right: 0 } a { color: #1a1e25 }
.keep { break-inside: avoid } .q { border-top: .8pt solid #1a1e25; padding: 2.6mm 0 1.5mm; display: grid; grid-template-columns: 11mm 1fr } .n { font-size: 15pt; font-weight: 700; line-height: 1.1 }
.q p { margin: 0 0 1.3mm } .ask { font-weight: 700 } .ans { margin-top: 2mm; color: #5b6370; font-size: 8.8pt; border-bottom: .4pt solid #8d95a1; padding-bottom: 5.5mm }
.box { display: inline-block; width: 3mm; height: 3mm; border: .7pt solid #1a1e25; margin: 0 1.2mm 0 0; vertical-align: -0.3mm } .sp { margin-left: 6mm }
.ck td:first-child { font-weight: 700; width: 8mm; font-size: 11pt } .ck td, .ck th { padding-right: 4mm } .small td, .small th { font-size: 8.6pt; padding-top: .8mm; padding-bottom: .8mm }
"""
e = html.escape


def power_path():
    """The dock's power path as a drawing: ports, gates, converters, switches, with the part numbers of the diagram."""
    o = []

    def box(x, y, w, h, *lines, fill="#fff"):
        o.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}" stroke="#1a1e25" stroke-width="1.2"/>')
        for k, s in enumerate(lines):
            o.append(f'<text x="{x + 8}" y="{y + 17 + 14 * k}" font-size="{12 if k == 0 else 10.5}" font-weight="{700 if k == 0 else 400}">{e(s)}</text>')

    def wire(*pts, arrow=True):
        o.append(f'<polyline points="{" ".join(f"{x},{y}" for x, y in pts)}" fill="none" stroke="#1a1e25" stroke-width="1.6"{" marker-end=" + chr(34) + "url(#a)" + chr(34) if arrow else ""}/>')

    port = "#e9edf3"
    box(0, 20, 150, 62, "Charger (J1)", "USB PD, 5 to 48 V, 5 A", "U2 TPS26750, U1", fill=port)
    box(0, 150, 150, 62, "Mac's data port (J3)", "gives 5 V, 3 A", "U12 TPS26750, U11", fill=port)
    box(0, 300, 150, 76, "Mac's charging port (J2)", "takes 5 to 28 V, 5 A", "or gives 5 V, 3 A", "U6 TPS26750, U5", fill=port)
    box(190, 20, 150, 62, "Gate U4", "Q2, Q3, R5; 6.2 A", "holds VSYS below 55 V")
    box(190, 128, 150, 48, "Gate U14", "Q10, Q11, R38; 2.9 A")
    box(190, 184, 150, 48, "Second barrier Q21", "shut above 9.5 V, no software", fill="#dfeee2")
    box(190, 250, 150, 48, "Gate U9", "Q7, Q8, R25; 2.9 A")
    box(190, 306, 150, 48, "Second barrier Q20", "shut above 9.5 V, no software", fill="#dfeee2")
    box(190, 372, 150, 76, "Gate U8", "Q5, Q6, R17; 6.2 A", "port below 5.9, 10.2, 16.5,", "21.8 or 30.4 V, by contract")
    o.append('<rect x="378" y="14" width="12" height="424" fill="#1a1e25"/><text x="348" y="456" font-size="11" font-weight="700">VSYS, 4.5 to 48 V, 128 µF</text>')
    box(430, 20, 170, 76, "5 V converter U15", "LM5177, L1, Q12 to Q15", "5.12 V, 11.8 A, 400 kHz", "U45: off above 6.5 V")
    box(430, 330, 170, 76, "Mac converter U17", "LM5177, L2, Q16 to Q19", "5 to 28 V, 5 A, 400 kHz", "set by DTRK from U20")
    o.append('<rect x="628" y="14" width="12" height="282" fill="#1a1e25"/>')
    for k, (u, amps, name) in enumerate((("U27", "3.0 A", "KrakenSDR (J4)"), ("U28", "1.0 A", "HackRF (J5)"), ("U29", "1.8 A", "Linux carrier (J6)"), ("U30", "5.0 A", "USB hub (J7)"))):
        y = 14 + 74 * k
        box(674, y, 170, 60, name, f"{u} TPS259470A, {amps}", "small boards and blowers" if k == 3 else "off by SHED_N, POWER_OK" if k < 2 else "keeps running")
        wire((640, y + 30), (672, y + 30))
    box(674, 322, 170, 50, "SHED_N, by wire", "U22, U23: charger too low", fill="#f7efe0")
    box(674, 384, 170, 50, "POWER_OK, by wire", "U15, U43: 5 V low, too hot", fill="#f7efe0")
    wire((150, 51), (188, 51)), wire((340, 51), (376, 51)), wire((150, 170), (188, 152)), wire((340, 208), (376, 208))
    wire((150, 316), (188, 280)), wire((340, 330), (376, 330)), wire((390, 58), (428, 58)), wire((600, 58), (626, 58)), wire((390, 368), (428, 368))
    wire((515, 406), (515, 476), (265, 476), (265, 450)), wire((190, 410), (75, 410), (75, 378))
    o.append('<text x="300" y="490" font-size="10.5">VMAC</text>')
    return ('<svg viewBox="-2 0 850 496" style="width:100%" font-family="Liberation Sans, Arial, sans-serif" fill="#1a1e25"><defs><marker id="a" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6" markerHeight="6" orient="auto">'
            '<path d="M0 0L8 4L0 8z"/></marker></defs>' + "".join(o) + "</svg>")


def rows(board):
    with open(HW / ("dock" if board == "dock" else f"boards/{board}") / "bom.csv", newline="") as f:
        return list(csv.DictReader(f))


def number_of(row):
    """Part number and shop link of a chip, transistor or coil, as in the shopping list."""
    for table in (bom.CHIPS, bom.DOCK):
        for key in (row["Value"], row["Kind"]):
            if key in table:
                v = table[key]
                number, link = (v[1], v[2]) if table is bom.CHIPS else (v[0], v[1])
                return number, link if link.startswith("http") else bom.LCSC.format(link)
    return None


def chips(board):
    out = []
    for r in rows(board):
        if r["Refs"][0] in "UQLTYF" and (hit := number_of(r)):
            out.append(f'<tr><td>{e(r["Refs"])}</td><td>{e(r["Value"])}</td><td><a href="{e(hit[1])}">{e(hit[0])}</a></td></tr>')
    return "".join(out)


NUMBER = {key: k for k, (key, *_) in enumerate((c for _, _, some in CHECKS for c in some), 1)}


def named(keys):
    return ("Check " if len(keys) == 1 else "Checks ") + ", ".join(str(NUMBER[k]) for k in keys)


def risks():
    out, n = [], 0
    for g, (title, why) in GROUPS.items():
        head = f'<h2>{g}. {title}</h2><p class="grey">{why}</p>'
        for q in RISKS:
            if q[0] != g:
                continue
            n += 1
            _, title_, where, does, rests, keys = q
            out.append(f'<div class="keep">{head}<div class="q"><div class="n">{n}</div><div><h3>{title_}</h3><p class="grey">{where}</p><p>{does}</p><p>{rests} <b>{named(keys)}.</b></p>'
                       '<p class="ans"><span class="box"></span>agreed<span class="box sp"></span>remark:</p></div></div></div>')
            head = ""
    return "".join(out)


def checks():
    out = []
    for title, why, some in CHECKS:
        body = "".join(f'<tr><td>{NUMBER[key]}</td><td><b>{what}</b><br>{how}</td><td>{passes}</td><td>{otherwise}</td></tr>' for key, what, how, passes, otherwise in some)
        out.append(f'<div class="keep"><h3 style="margin-top:4mm">{title}</h3><p class="grey" style="margin:0">{why}</p><table class="small ck"><tr><th></th><th style="width:43%">What to do</th><th style="width:28%">Passes if</th><th>If not</th></tr>{body}</table></div>')
    return "".join(out)


def of_board(title):
    """Numbers of the points that name this board."""
    word = {"LoRa carrier": "LoRa", "Flipper Zero circuits": "Flipper Zero"}.get(title, title)
    return ", ".join(str(k) for k, q in enumerate(RISKS, 1) if word.lower() in q[2].lower())


def front(pages):
    parts = {b[0]: sum(int(r["Qty"]) for r in rows(b[0])) for b in BOARDS}
    table = "".join(f'<tr><td><b>{t}</b></td><td>{size}</td><td class="r">{len(copper(d[0]))}</td><td class="r">{parts[f]}</td><td>{of_board(t)}</td><td class="r">{pages.get(f, "")}</td></tr>' for f, t, size, _, _, d in BOARDS)
    return f"""<h1>Eight circuit boards to review</h1>
<p class="lead">Power, USB and radio boards for an aluminium sled that sits under a 16-inch MacBook Pro and holds a set of radio receivers. Please tell us what would fail.</p>
<div class="warn"><b>Nothing here has been built or measured.</b> The circuits and layouts were drawn by an AI (Claude) and compared with the makers' data sheets by the same AI. No electronics engineer has seen them. No board has been ordered, and none will be before your review.</div>
<h2>What we ask of you</h2>
<p><b>There are no open questions in here.</b> What calculation can settle is settled in the design. Where only a part or a meter can tell, the design is safe either way, and a check says what to do.</p>
<p><b>1.</b> Read how the {len(RISKS)} largest risks were dealt with, on the next pages. They are ranked by what a mistake would cost. If your time is short, group A matters most. Object where you would have chosen differently.</p>
<p><b>2.</b> Look over the dock board (page {pages.get('dock', '')}) for anything we did not think of. It carries nearly all of the risk.</p>
<p><b>3.</b> Look over the {len(NUMBER)} checks for the first boards. We would build the dock first and connect no laptop until check {NUMBER["heat"]} has passed.</p>
<h2>The boards</h2>
<table><tr><th>Board</th><th>Size</th><th class="r">Layers</th><th class="r">Parts</th><th>Risks</th><th class="r">Page</th></tr>{table}</table>
<h2 class="new">How the power flows</h2>
<p>A charger of up to 240 W (48 V 5 A) feeds the dock. Two LM5177 converters make 5.12 V for the radios and 5 to 28 V for the Mac. Without a charger the Mac feeds the sled with 5 V over two ports, and the big loads stay off. The dock's 5.12 V goes to four flat cables: KrakenSDR, HackRF, Linux carrier and USB hub. The hub board switches the supply of all smaller boards. When the charger is pulled, a comparator sheds the big loads without software.</p>
<p><b>Between the 48 V rail and each port of the Mac stand two barriers that share no part</b> (green: the second ones, next to the rail). The voltage that the Mac can get is limited by its contract, in hardware. If the 5 V converter loses control, a latch takes the charger off.</p>
{power_path()}
<p>The gates are LTC4364-2 with two MOSFETs back to back. The rail called +5V2 in the diagrams is set to 5.12 V.</p>
{risks()}
<h2 class="new">Checks on the first boards</h2>
<p>Each says what passes, and what to do if it does not. Part numbers such as Q8 stand in the drawings of the parts.</p>
{checks()}
<h2 class="new">Smaller points that were open</h2>
<p>Programs and lists named here are in the archive that comes with this document.</p>
<table><tr><th style="width:24%">Was open</th><th>What we did</th><th style="width:22%">Based on</th></tr>{"".join(f"<tr><td><b>{a}</b></td><td>{b}</td><td>{c}</td></tr>" for a, b, c in SETTLED)}</table>
<h2>What was checked, and what that proves</h2>
<table><tr><th style="width:44%">Check</th><th>Result</th></tr>
<tr><td>Pins, limits, strap resistors and typical circuit of every chip against its data sheet</td><td>done once by the AI; the faults it found are corrected</td></tr>
<tr><td>KiCad 9 electrical rules</td><td>0 errors. 18 warnings on the dock, all for unused two-way pins tied to ground</td></tr>
<tr><td>KiCad 9 design rules on the layouts</td><td>0 errors, nothing unconnected; a few warnings for thin necks in filled areas</td></tr>
<tr><td>Every pin of every layout against its diagram</td><td>3646 pins, 0 differences</td></tr>
<tr><td>Voltage lost in the supply copper at 80 °C</td><td>calculated as a mesh, listed with each board</td></tr>
<tr><td>Both converters: loop, load steps, ringing</td><td>simulated over all inputs, loads and tolerances, with the loops of the finished layout (converters.py, ringing.py, hot_loops.py)</td></tr>
<tr><td>One broken part between the charger and the Mac</td><td>720 cases in a circuit simulation, none above 6 V at the Mac (single_faults.py); broken MOSFETs also in an emulator with the real firmware</td></tr>
<tr><td>Copper of the 48 V nets against copper that leads to the Mac</td><td>0.22 mm at least, on every layer (check_apart.py)</td></tr>
<tr><td>The whole sled as one virtual machine, five minutes, with the charger pulled and the firmware hung on purpose</td><td>no fault; real firmware, real radio programs, real Linux (sim/s11_emulator.py)</td></tr>
<tr><td>Charger stepping up, limits of the Mac's port</td><td>calculated with tolerances</td></tr>
<tr><td>HackRF's guard, crosstalk on the front end, RFID coils in place</td><td>ngspice and field calculations of our own (limiter.py, crosstalk.py, coil_tuning.py)</td></tr>
<tr><td>Footprints</td><td>108 part numbers compared pad by pad with LCSC's library, which others drew (compare_library.py)</td></tr>
<tr><td>Heat, frost, thin air</td><td>3-D heat model of the whole sled from -20 to 45 °C</td></tr>
<tr><td>Each cable's fuse against the rating of its contacts</td><td>dock's four cables and all outputs of the USB hub pass</td></tr>
<tr><td>Heights, screws, connectors and cables in a 3D model of the sled</td><td>no collisions; planted faults were caught</td></tr></table>
<p>These checks find slips. The simulations rest on data sheets and on estimates for stray inductances; none was compared with a measurement. <b>Not done:</b> radiated noise and EMC, an approval as a radio product, any test on real parts.</p>
<h2>Making the boards</h2>
<table><tr><th style="width:36%">Rule</th><th>Used</th></tr>
<tr><td>Finest track and gap</td><td>0.12 mm</td></tr><tr><td>Smallest via</td><td>0.4 mm with a 0.2 mm hole; on supplies 0.5 with 0.25 mm</td></tr>
<tr><td>Copper</td><td>dock: 35 µm on all eight layers. Other boards: 35 µm outside, 17 µm inside</td></tr>
<tr><td>Dielectric below the outer layers</td><td>dock: 0.11 mm (JLCPCB stack JLC08161H-2116). Others: 0.1 mm (JLC06161H-3313 or its 4-layer equal), 0.21 mm on the HackRF front end (7628)</td></tr>
<tr><td>Assembly</td><td>parts on both faces, from 0402 up. The dock's vias are filled and plated over, as some stand in pads. No blind vias</td></tr>
<tr><td>Conformal coating</td><td>acrylic on seven boards, not on the HackRF front end; what stays bare is in conformal_coating.md</td></tr>
<tr><td>Left end of the dock</td><td>stands in a milled recess that leaves 0.4 mm of aluminium at the USB sockets</td></tr></table>
<h2>How to read the drawings</h2>
<p>Each board has a page with its key numbers and chips, then its circuit diagram, then its copper layers and parts, enlarged; the scale stands on the page. The first layer is the face under the lid. All copper is seen from there, through the board. The parts of the lower face are shown mirrored, as you see them when you turn the board over. Part numbers in the chip lists are links to shops.</p>
<p><b>The circuit diagrams join parts by net names, not by drawn wires,</b> because a program writes them. That makes them slow to read; the power drawing on page 2 shows how the dock's main parts follow each other.</p>
<p>The KiCad 9 projects, Gerber files for review, full parts lists, the USB PD settings and the calculations come in a separate archive, <b>board-review-files.zip</b>.</p>"""


def board_page(b):
    f, title, size, what, facts, draws = b
    n = len(copper(draws[0]))
    return f"""<h1>{title}</h1><p class="lead">{what}</p><p class="grey">{size}, {n} layers. {"On the risk list: " + of_board(title) if of_board(title) else "Not on the risk list"}.</p>
<table>{"".join(f'<tr><td style="width:36%"><b>{k}</b></td><td>{v}</td></tr>' for k, v in facts)}</table>
<h2>{"Parts" if f == "coils" else "Chips, transistors and coils"}</h2><table class="small"><tr><th style="width:36%">On the board</th><th>Kind</th><th>Part number</th></tr>{chips(f) or '<tr><td colspan="3">Capacitors and pads only; see bom.csv in the archive.</td></tr>'}</table>"""


def to_pdf(body, tmp):
    chrome = os.environ.get("CHROME") or next(c for c in ("chromium", "google-chrome", "chrome") if shutil.which(c))
    d = Path(tempfile.mkdtemp(dir=tmp))
    (d / "p.html").write_text(f'<!doctype html><html lang="en"><meta charset="utf-8"><title>Review</title><style>{CSS}</style><body>{body}</body></html>')
    subprocess.run([chrome, "--headless", "--no-sandbox", "--disable-gpu", "--no-pdf-header-footer", f"--print-to-pdf={d / 'p.pdf'}", (d / "p.html").as_uri()], check=True, capture_output=True, timeout=120)
    return pymupdf.open(d / "p.pdf")


def diagram(board, tmp):
    """The circuit's sheets on white paper."""
    d = Path(tempfile.mkdtemp(dir=tmp))
    src = HW / ("dock" if board == "dock" else f"boards/{board}") / f"{board}.kicad_sch"
    subprocess.run([CLI, "sch", "export", "pdf", "--no-background-color", "-o", str(d / "s.pdf"), str(src)], check=True, capture_output=True)
    return pymupdf.open(d / "s.pdf")


def text(page, x, y, s, size=10, color=INK, bold=False):
    page.insert_text((x, y), s, fontsize=size, fontname="hebo" if bold else "helv", color=color)


def layouts(doc, title, name, tmp):
    """Copper and parts of one board, as large as they fit."""
    box = frame(name, tmp) + (-6, -6, 6, 6)
    cu = copper(name)
    use = LAYERS.get(name) or LAYERS[len(cu)]
    src = pymupdf.open(export(name, tmp, cu, "--cl", "Edge.Cuts"))
    front_ = pymupdf.open(export(name, tmp, ["F.Fab"], "--cl", "Edge.Cuts", "--black-and-white"))
    back = pymupdf.open(export(name, tmp, ["B.Fab"], "--cl", "Edge.Cuts", "--mirror", "--black-and-white"))
    mirrored = pymupdf.open(export(name, tmp, ["Edge.Cuts"], "--black-and-white", "--mirror"))[0]
    lines = [r for d in mirrored.get_drawings() for r in [d["rect"]]]
    mbox = pymupdf.Rect(min(r.x0 for r in lines), min(r.y0 for r in lines), max(r.x1 for r in lines), max(r.y1 for r in lines)) + (-6, -6, 6, 6)
    views = [(src, k, box, f"Layer {k + 1} of {len(cu)} ({c}): {u}") for k, (c, u) in enumerate(zip(cu, use))]
    views += [(front_, 0, box, "Parts on the face under the lid"), (back, 0, mbox, "Parts on the face in the pocket, mirrored")]
    per = {"dock": 2, "usb_hub": 3}.get(name, 4)
    groups = [views[k:k + per] for k in range(0, len(views), per)]
    if name == "dock":                                          # its two pictures of the parts get a page each, or nobody can read them
        groups = [*groups[:-1], *[[v] for v in groups[-1]]]
    area = pymupdf.Rect(40, 62, A3.width - 40, A3.height - 40)
    for some in groups:
        best = max(((min((area.width - 16 * (c - 1)) / c / box.width, ((area.height - 16 * (r - 1)) / r - 18) / box.height), c, r) for c, r in ((1, 1), (1, 2), (2, 1), (2, 2), (1, 3), (3, 1), (1, 4), (4, 1)) if c * r >= len(some)))
        s, c, r = best
        page = doc.new_page(width=A3.width, height=A3.height)
        text(page, 40, 40, title + ": layout", 15, bold=True)
        text(page, 40, 54, f"Scale {s:.1f} : 1 on A3. Board {(box.width - 12) / MM:.0f} x {(box.height - 12) / MM:.0f} mm", 9, GREY)
        for k, (pdf, no, clip, label) in enumerate(some):
            x = area.x0 + (k % c) * (area.width + 16) / c
            y = area.y0 + (k // c) * (area.height + 16) / r
            text(page, x, y + 11, label, 10, bold=True)
            page.show_pdf_page(pymupdf.Rect(x, y + 18, x + clip.width * s, y + 18 + clip.height * s), pdf, no, clip=clip)


def build(out):
    with tempfile.TemporaryDirectory(dir=os.environ.get("LAYOUT_TMP")) as t:
        tmp = Path(t)
        body = pymupdf.open()
        at, toc = {}, []
        for b in BOARDS:
            f, title, *_, draws = b
            at[f] = len(body)
            toc.append((1, title, len(body)))
            body.insert_pdf(to_pdf(board_page(b), tmp))
            toc.append((2, "Circuit diagram", len(body)))
            body.insert_pdf(diagram(f, tmp), from_page=1)                     # its first page only lists the sheets
            toc.append((2, "Layout", len(body)))
            for d in draws:
                layouts(body, title if d == f else {"coil_proxmark3": "Proxmark3 coil", "coil_flipper": "Flipper Zero coil"}[d], d, tmp)
        n = len(to_pdf(front({f: 100 for f in at}), tmp))
        doc = to_pdf(front({f: p + n + 1 for f, p in at.items()}), tmp)
        assert len(doc) == n
        doc.insert_pdf(body)
        doc.set_toc([(1, "Risks, checks and summary", 1), *[(lv, name, p + n + 1) for lv, name, p in toc]])
        for k, page in enumerate(doc):
            s = f"Page {k + 1} of {len(doc)}"
            text(page, page.rect.width - 40 - pymupdf.get_text_length(s, fontsize=8), page.rect.height - 14, s, 8, GREY)
        doc.set_metadata({"title": "Eight circuit boards to review", "author": "", "creator": "hardware/review_pack/build.py", "producer": ""})
        doc.save(out, garbage=4, deflate=True, use_objstms=1)
    print(f"{out}: {len(doc)} pages, {Path(out).stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    build(sys.argv[1] if len(sys.argv) > 1 else "board-review.pdf")
