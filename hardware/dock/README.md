# Dock board: circuit diagram and board layout

**Compared with the data sheets ([what was wrong](../REVIEW.md)), but not checked by an engineer, not simulated as drawn, not built. Do not order boards from it.** It exists to settle what connects to what, to choose real
parts for the power path, whether they fit on the board, and to give an engineer something concrete to correct.

- [`dock.pdf`](dock.pdf): all sheets, to read without KiCad
- [`dock_layout.pdf`](dock_layout.pdf): the six copper layers and the parts on both faces. What fits and what does not: [`LAYOUT.md`](LAYOUT.md)
- `dock.kicad_pro`, `*.kicad_sch`, `dock.kicad_pcb`: KiCad 9 project
- [`bom.csv`](bom.csv): parts list
- `build_schematic.py`: writes the sheets and the parts list. Change this file, not the sheets
- `build_board.py`: writes the board from `placement.py` (where the parts and copper areas are) and `routes.txt` (the tracks)

| Sheet | Content | Detail |
|---|---|---|
| 1 | Charger input, up to 48 V 5 A | pin by pin |
| 2 | Mac's charging port: 28 V 5 A out, 5 V 3 A back, the HackRF's USB | pin by pin |
| 3 | Mac's data port: USB 2.0, 5 V 3 A in | pin by pin |
| 4 | 5.1 V converter for the sled | pin by pin |
| 5 | Converter for the Mac, 5 to 28 V | pin by pin |
| 6 | Microcontroller, fast shut-off, radio silence | pin by pin |
| 7 | Load switches, KrakenSDR USB switch, flex connectors | pin by pin |
| 8 | USB 2.0 hub on the data port | pin by pin |

## What changed in the design while drawing it

- **No Thunderbolt.** The first draft had Intel's JHL7440 and two USB controllers behind it. No shop sells the first, its pinout is not public, and the others were
  never chosen. Both Mac ports now carry plain USB 2.0: the HackRF alone on the charging port, everything else through a USB2514B hub on the data port.
  All three PD controllers are the same TPS26750, with the start-up straps from its data sheet.
- **Bulk capacitor.** The 68 uF 63 V electrolytic was never drawn in the 3D model, and every one on sale is 8 to 10 mm tall in a pocket of 4.3 mm. Three 22 uF polymer
  tantalum capacitors replace it; the base plate has a shallow recess under each.
- **The power gates.** The planned [TPS25947](https://www.ti.com/lit/pdf/slvsfc9) switches stand 23 V, but these lines carry 28 V and 48 V. Four LTC4364 controllers with MOSFET pairs replace them.
- **Port protection.** The charger and charging ports got a [TPD4S480](https://www.ti.com/lit/gpn/TPD4S480) each, because a loose plug can put 48 V on the control pins.
- **A pulled charger stops the Mac's supply in hardware.** The Mac converter and its port gate go off with SHED_N, like the big loads. The
  microcontroller's 5 ms tick would be too slow: the input capacitors can be empty after about 0.2 ms.

- **A line from the microcontroller to the Mac.** Writing the firmware showed that there was none: programs could not ask for boards or for permission
  to transmit. An FT230XS serial chip on the USB hub's fourth port now does this.

## What was checked

`build_schematic.py` stops on a net with one end, a repeated part number, a part on a higher voltage than its rating, or a feedback divider or
current limit that differs from the plan, and on the faults the [review](../REVIEW.md) found. KiCad 9.0.8's rule check gives **0 errors and 21 warnings** ([`erc.txt`](erc.txt)). All 21 are of one
kind: a two-way pin tied to a supply. They are the PD controllers' unused pins, tied to ground as the data sheet asks.

These checks find wiring slips. They do not show that the circuit works.

## Open before ordering

1. The Mac must stay the USB host on the port that charges it, or the HackRF is lost there. The PD controller asks for a data role swap; try it on the real Mac
   with TI's evaluation board first.
2. The PD controllers' settings have to be made with TI's tool. Their start-up straps are set.
3. LM5177: loop compensation, current-sense placement and the under-voltage lockout need TI's design calculator and a review.
4. MOSFETs, coils and capacitors now have part numbers and shop links ([shopping list](../../docs/shopping_list.md)). Whether they run cool enough is calculated, not measured.
5. The [firmware](../../firmware/dock) is written and runs in the [emulator](../../emulator/README.md) on this diagram's netlist, not on a chip. The addresses of
   the three PD controllers on their shared I2C bus are read from the straps and not tried on a chip.
6. The time margin with a 20 V charger is thin: the capacitors last 0.43 ms and the design asks for 0.40 ms. Measure it on the first board.

## Rebuild

```bash
python3 hardware/dock/build_schematic.py
python3 hardware/dock/build_board.py place route      # needs KiCad's own Python, numpy and g++; half a minute
python3 hardware/dock/check_copper.py                 # needs scipy too
cd hardware/dock
kicad-cli sch erc --severity-all -o erc.txt dock.kicad_sch
kicad-cli pcb drc --severity-all --schematic-parity dock.kicad_pcb
kicad-cli sch export pdf -o dock.pdf dock.kicad_sch
```
