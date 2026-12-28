# Dock board: does it fit?

**Yes, all 309 parts fit and every net is routed, but only after changes to the sled.** No engineer has checked this layout and no board has been made. Do not order it yet.

![Both faces of the board](dock_layout.png)

Above: the face under the lid. Below: the face in the pocket, mirrored as you see it from there. Copper layer by layer: [`dock_layout.pdf`](dock_layout.pdf).

| | |
|---|---|
| Board | 1.6 mm, six layers, all copper taken as 35 um, about 131 x 41 mm with a tongue for the switch |
| Layers from the lid down | signals; ground; 5.1 V, 3.3 V and the Mac's supply; 48 V; ground; signals and power parts |
| Finest detail | tracks and gaps 0.12 mm, vias 0.4 mm with a 0.2 mm hole |

## What did not fit, and what changed

1. **USB sockets.** Their shells reach into the 3 mm side wall, and three of them are wider than the board was. The board's left end is now wider and sits in a recess milled into the wall.
   **About 0.4 mm of wall is left there.** Ask the machine shop whether that holds. The board goes in left end first, tilted.
2. **Radio silence switch.** The planned one is 4.7 mm high and the pocket 4.3 mm. It is now a C&K PCM12SMTR, on a tongue of the dock board, and the front wall is 0.9 mm there.
3. **Two of the four screws** stood in the sockets' way and moved.
4. **Twelve small capacitors** that the data sheets ask for at the supply pins were missing in the diagram and are added.

## What was checked

| Check | Result |
|---|---|
| KiCad's design rules ([`drc.txt`](drc.txt)) | 0 errors, nothing unconnected, 2 warnings for thin necks in the ground filling |
| Board against circuit diagram (`check_nets.py`) | 1253 pins, 0 differences |
| 3D model of the sled | all checks pass with every part in its place, and 104 of 104 faults put in on purpose are caught |
| Heat, all boards on and the Mac charging at 140 W | converter switches 55 C or less on the board, controllers 65 C, in a 25 C room |

KiCad compares with the rules we gave it. It does not know whether a converter runs quietly.

Voltage lost in the copper at full load, at 80 C (`check_copper.py`):

| Path | Current | Lost |
|---|---|---|
| Charger socket to its gate | 5 A | 6 mV |
| 48 V to both converters | 5 A | 15 mV |
| Mac's supply across the board | 5 A | 109 mV, 0.5 W |
| Out to the Mac's socket | 5 A | 5 mV |
| 5.1 V to the four load switches | 8 A | 37 mV, 0.2 W |
| Load switch to the hub's cable | 4.5 A | 13 mV |

The hottest single via carries 2.1 A, at the load switch of the USB hub. That warms it by about 3 mW, but it is a lot for a 0.25 mm hole.

**Fuse and cable of the USB hub.** With everything at its peak at once the hub draws 4.45 A. The old fuse (3.5 A) would have cut off the whole hub board, and its cable stood 4 A. The cable now has 34 contacts, eleven of them for 5 V (5.5 A), and the fuse opens at 5.0 A, between 4.45 and 5.45 A with its tolerance. A capacitor lets the modem's 0.6 ms bursts pass. `build_schematic.py` now stops when a cable and its fuse do not match; this also found the Linux cable's fuse a little too large (now 1.8 A).

**Charger stepping from 5 to 48 V.** The gate follows ten times slower than a charger may climb, so its MOSFET works for about 10 ms: at most 24 W and 0.11 J with 10 W of load (`gate_step.py`).
Whether the MOSFET stands that has to be read from its safe operating area. A better layout does not help; less load during the step does.

## What an engineer should look at first

- **Distance of small capacitors.** At the PD controllers some stand 6 to 9 mm from the chip, because that corner is full. The right third of the board's lid side is nearly empty: moving a PD controller's memory or the load switches there would make room.
- **Converters.** The gate tracks are 13 to 22 mm long and the nearest input capacitors 4 to 5 mm from the switches. Ringing and noise were not simulated, and radios sit next to them.
- **USB pairs.** They run side by side where they can, but the impedance is not calculated. The HackRF's two lines differ by 11 mm in length.
- **Second ground layer.** At the left end, up to x = 32 mm, it also carries some tracks.
- **Footprints.** Nine are our own (`dock.pretty`). They were compared with other public libraries, not with every maker's drawing. For the USB4500 sockets those libraries differ by 0.3 mm in the place of the contacts: check it against GCT's drawing.

All open questions for all boards, riskiest first, are in `hardware/review_pack/questions.py`; `build.py` beside it makes one PDF for the engineer from them and all drawings.

## Change something

Places and copper areas are in `placement.py`, net classes in `build_schematic.py`. Then run `build_board.py place route`. It starts from the tracks in `routes.txt` and only does anew what no longer fits.
