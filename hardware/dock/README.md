# Dock board: circuit diagram, first draft

**Not reviewed, not simulated as drawn, not built. Do not order boards from it.** It exists to settle what connects to what, to choose real
parts for the power path, and to give an engineer something concrete to correct.

- [`dock.pdf`](dock.pdf): all sheets, to read without KiCad
- `dock.kicad_pro`, `*.kicad_sch`: KiCad 9 project
- [`bom.csv`](bom.csv): parts list
- `build_schematic.py`: writes all of the above except the PDF. Change this file, not the sheets

| Sheet | Content | Detail |
|---|---|---|
| 1 | Charger input, up to 48 V 5 A | pin by pin |
| 2 | Mac's charging port: 28 V 5 A out, 5 V 3 A back | pin by pin |
| 3 | Mac's data port: Thunderbolt, 5 V 3 A in | pin by pin |
| 4 | 5.2 V converter for the sled | pin by pin |
| 5 | Converter for the Mac, 5 to 28 V | pin by pin |
| 6 | Microcontroller, fast shut-off, radio silence | pin by pin |
| 7 | Load switches, KrakenSDR USB switch, flex connectors | pin by pin |
| 8 | Thunderbolt and USB controllers | **blocks only** |

## What changed in the design while drawing it

- **The data port's PD controller.** The TPS26750 [has no alternate modes](https://www.ti.com/product/TPS26750), so it cannot start Thunderbolt.
  That port now has a [TPS65987DDJ](https://www.ti.com/product/TPS65987DDJ). TI marks it "not recommended for new designs", so look for a successor before layout.
- **The power gates.** The planned [TPS25947](https://www.ti.com/lit/pdf/slvsfc9) switches stand 23 V, but these lines carry 28 V and 48 V. Four LTC4364 controllers with MOSFET pairs replace them.
- **Port protection.** The charger and charging ports got a [TPD4S480](https://www.ti.com/lit/gpn/TPD4S480) each, because a loose plug can put 48 V on the control pins.
- **A pulled charger stops the Mac's supply in hardware.** The Mac converter and its port gate go off with SHED_N, like the big loads. The
  microcontroller's 5 ms tick would be too slow: the input capacitors can be empty after about 0.2 ms.

- **A line from the microcontroller to the Mac.** Writing the firmware showed that there was none: programs could not ask for boards or for permission
  to transmit. An FT230XS serial chip on the second USB controller's port 2 now does this.

## What was checked

`build_schematic.py` stops on a net with one end, a repeated part number, a part on a higher voltage than its rating, or a feedback divider or
current limit that differs from the plan. KiCad 9.0.8's rule check gives **0 errors and 20 warnings** ([`erc.txt`](erc.txt)). All 20 are of one
kind: a two-way pin tied to a supply. They are unused pins tied to ground as the data sheets ask, and the supply marker on the data port's 5 V.

These checks find wiring slips. They do not show that the circuit works.

## Open before layout

1. JHL7440 (Thunderbolt): the pinout is only in Intel's documents under agreement.
2. The two xHCI controllers: not chosen, and support on macOS is unverified.
3. The 3.3 V supply for those three, about 1 A: not chosen. A 0 ohm link stands in for it.
4. The PD controllers' start-up resistors are marked TBD, and their settings have to be made with TI's tool.
5. LM5177: loop compensation, current-sense placement and the under-voltage lockout need TI's design calculator and a review.
6. MOSFETs, coils and bulk capacitors are typical values without a part number.
7. The [firmware](../../firmware/dock) is written and runs in the [emulator](../../emulator/README.md) on this diagram's netlist, not on a chip. The addresses of
   the three PD controllers on their shared I2C bus, and the chips of the hub board, are assumptions: the hub board has no diagram yet.
8. The time margin with a 20 V charger is thin: the capacitors last 0.41 ms and the design asks for 0.40 ms. Measure it on the first board.

## Rebuild

```bash
python3 hardware/dock/build_schematic.py
cd hardware/dock
kicad-cli sch erc --severity-all -o erc.txt dock.kicad_sch
kicad-cli sch export pdf -o dock.pdf dock.kicad_sch
```
