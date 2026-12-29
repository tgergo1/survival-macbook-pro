# Dock board: does it fit?

**Yes, all 431 parts fit and every net is routed, after changes to the sled and on eight layers.** No engineer has checked this layout and no board has been made. Do not order it yet.

![Both faces of the board](dock_layout.png)

Above: the face under the lid. Below: the face in the pocket, mirrored as you see it from there. Copper layer by layer: [`dock_layout.pdf`](dock_layout.pdf).

| | |
|---|---|
| Board | 1.6 mm, eight layers, 35 um of copper on each, about 131 x 41 mm with a tongue for the switch |
| Stack | JLCPCB JLC08161H-2116 |
| Layers from the lid down | signals; ground; 5.1 V, 3.3 V, the Mac's supply and some signals; 48 V and some signals; ground; signals; ground; signals and power parts |
| Finest detail | tracks and gaps 0.12 mm, vias 0.4 mm with a 0.2 mm hole |
| Vias | filled and plated over, because some stand in pads |
| Coating | acrylic, see [`../coating.md`](../coating.md) |

## What did not fit, and what changed

1. **USB sockets.** Their shells reach into the 3 mm side wall, and three of them are wider than the board was. The board's left end is now wider and sits in a recess milled into the wall.
   **About 0.4 mm of wall is left there.** Ask the machine shop whether that holds. The board goes in left end first, tilted.
2. **Radio silence switch.** The planned one is 4.7 mm high and the pocket 4.3 mm. It is now a C&K PCM12SMTR, on a tongue of the dock board, and the front wall is 0.9 mm there.
3. **Two of the four screws** stood in the sockets' way and moved.
4. **From six to eight layers.** The 95 parts that protect the Mac and calm the converters left no way for the tracks without cutting a ground layer. Now three layers are ground and nothing else.
5. **Two tall capacitors** at the Mac's converter stand 4.3 mm high. The base plate has a recess of 0.6 mm under each, clear of the heat pipes.

## What was checked

| Check | Result |
|---|---|
| KiCad's design rules ([`drc.txt`](drc.txt)) | 0 errors, nothing unconnected, 8 warnings for thin necks in copper areas, which the table below includes |
| Board against circuit diagram (`check_nets.py`) | 1554 pins, 0 differences |
| 48 V against copper that leads to the Mac (`check_apart.py`) | 0.22 mm at least, on every layer; 0.2 mm are asked for |
| Small capacitors at their pins (`check_close.py`) | the ones that matter within 5 mm; at U3 7 mm and at U8 10 mm |
| Converters' loops (`hot_loops.py`) | 1.39 and 0.98 nH at the 5 V converter, 1.29 and 1.28 nH at the Mac's. Sense lines 4.5 mm from switched copper, or a ground layer between |
| 3D model of the sled | all checks pass with every part in its place |
| Heat ([simulations](../../sim/README.md)) | hottest place on the board 72 C in a room of 35 C, 78 C with a dead front blower |

KiCad compares with the rules we gave it. It does not know whether a converter runs quietly.

Voltage lost in the copper at full load, at 80 C (`check_copper.py`):

| Path | Current | Lost |
|---|---|---|
| Charger socket to its gate | 5 A | 10 mV |
| 48 V to both converters | 5 A | 25 mV, 0.1 W |
| Mac's supply across the board | 5 A | 132 mV, 0.7 W |
| Out to the Mac's socket | 5 A | 6 mV |
| 5.1 V to the four load switches | 8 A | 53 mV, 0.28 W |
| Load switch to the hub's cable | 4.5 A | 13 mV |
| Load switches to the KrakenSDR's, HackRF's and Linux computer's cables | 3, 1, 1.8 A | 14, 4, 7 mV |
| 5 V from the Mac's data port, through both barriers, to the converters | 2.9 A | 37 mV |

The hottest single via carries 2.1 A, on the 5 V rail. The densest place carries 15 A/mm over a fraction of a millimetre, where the KrakenSDR's 5 V leave their load switch.

**USB pairs** are 88 ohm on the outer layers and 84 ohm inside ([`../impedance.py`](../impedance.py); 90 ohm within 15 % is asked). The two lines of each fast pair are equal to 0.3 mm, except the
HackRF's to the charging port (2.3 mm) and the KrakenSDR's to the Mac (2.4 mm). 2.4 mm are 16 ps, 0.8 % of a bit; USB 2.0 allows a cable alone 100 ps.
The dock's own serial line runs at 12 Mbit/s, where 5 mm do not matter.

**Fuse and cable of the USB hub.** The cable has eleven contacts for 5 V (5.5 A), and the fuse opens between 4.45 and 5.45 A. `build_schematic.py` stops when a cable and its fuse do not match.

**Distances.** The charger's voltage keeps 0.2 mm or more from everything on the board, under solder mask, except at the pins of the chips it feeds. IPC-2221B asks for 0.13 mm. Neighbouring pins of the converters and gates have 0.20 mm, which it allows only under a coating.

## What an engineer should look at first

- **The two barriers** of each Mac port (sheet 9), and how the rail runs between them.
- **USB4500 sockets.** Pads, holes and cut-out agree with [GCT's own drawing](https://www.mouser.com/datasheet/2/837/usb4500-2583670.pdf), and every contact lies on its pad for 0.4 mm. GCT draws a board of 0.80 mm, ours is 1.6 mm:
  lay one socket on the board before all are ordered.

How each risk was dealt with, and the checks for the first boards: [`../review_pack/points.py`](../review_pack/points.py). `build.py` beside it makes one PDF for the engineer from them and all drawings.

## Change something

Places and copper areas are in `placement.py`, net classes in `build_schematic.py`. Then run `build_board.py place route`. `routes.txt` begins with a fingerprint of the task it solves:
while places and connections are the same, its tracks are taken as they are. Otherwise the router starts from them, which takes minutes, and from nothing much longer. If it ends with connections still waiting, start it again with another seed
(last number of its command line); several can run side by side.

`join.py` then looks for supply copper that tracks have cut into pieces, and joins it. `join.py rip` does both: it routes with four seeds side by side, goes on from the best, and joins what is cut.

Afterwards always run `check_close.py`, `check_nets.py`, `check_copper.py`, `check_apart.py` and `hot_loops.py`: KiCad does not notice a supply area that a track has cut to a thin neck. `KEEP`, `KEEP_TRACKS` and `CUT_OFF` in `placement.py` hold such places open.
Then rebuild the 3D model before you trust `check_model.py`: it compares with the model, not with the layout.
