# Dock board: circuit diagram and board layout

**Compared with the data sheets ([what was wrong](../REVIEW.md)) and simulated where the riskiest questions were, but not checked by an engineer and not built. Do not order boards from it before that.**

- [`dock.pdf`](dock.pdf): all sheets, to read without KiCad
- [`dock_layout.pdf`](dock_layout.pdf): the eight copper layers and the parts on both faces. What fits and what does not: [`LAYOUT.md`](LAYOUT.md)
- [`pd_settings.md`](pd_settings.md): what to enter in TI's tool for the three USB PD controllers
- `dock.kicad_pro`, `*.kicad_sch`, `dock.kicad_pcb`: KiCad 9 project
- [`bom.csv`](bom.csv): parts list
- `build_schematic.py`: writes the sheets and the parts list. Change this file, not the sheets
- `build_board.py`: writes the board from `placement.py` (where the parts and copper areas are) and `routes.txt` (the tracks)
- `gate_step.py`, `converters.py`, `ringing.py`: the charger stepping up, both converters' loops, and what their switches do in the first nanoseconds

| Sheet | Content |
|---|---|
| 1 | Charger input, up to 48 V 5 A |
| 2 | Mac's charging port: 28 V 5 A out, 5 V 3 A back, the HackRF's USB |
| 3 | Mac's data port: USB 2.0, 5 V 3 A in |
| 4 | 5.12 V converter for the sled, 3.3 V converter |
| 5 | Converter for the Mac, 5 to 28 V |
| 6 | Microcontroller, fast shut-off, radio silence, temperature switch |
| 7 | Load switches, USB switches of the KrakenSDR and the HackRF, flex connectors |
| 8 | USB 2.0 hub on the data port |
| 9 | What protects the Mac without software: voltage steps and second barriers |

## What protects the Mac

1. **Two barriers between the charger's 48 V and each port.** The first is the gate's own pair of MOSFETs. Behind it stands a P-channel MOSFET of another kind, held open by a
   single transistor only while the rail is low. It closes between 6.3 V (hot) and 9.5 V (cold) and needs neither a supply nor software. If one part of either barrier fails short, the port stays at 5 V.
   A broken second barrier is reported, and the firmware keeps the charger out until it is pulled.
2. **The highest voltage follows the contract, in hardware:** 5.9, 10.2, 16.5, 21.8 or 30.4 V for 5, 9, 15, 20 and 28 V. The PD controller's own outputs choose the step. The microcontroller can only ask for less.
3. **The way back is shut by wire** while the way out is open.
4. **Surge diodes:** TVS5200 at the charger (below 60 V), TVS3300 at both Mac ports (below 40 V).
5. **Shut-off without software:** SHED_N when the charger sags or is pulled, POWER_OK when the 5 V are bad or the board is hotter than 100 °C. Either one stops the Mac's supply, the KrakenSDR and the HackRF. The load switches open above 5.9 V.

`build_schematic.py` works out all of this from the diagram and stops when one of them is missing or set wrongly. The [emulator](../../emulator/README.md) runs the real
firmware with each barrier broken in turn, and with a firmware that always asks for full voltage.

## What changed in the design while drawing it

- **No Thunderbolt.** The first draft had Intel's JHL7440 and two USB controllers behind it. No shop sells the first, its pinout is not public, and the others were
  never chosen. Both Mac ports now carry plain USB 2.0: the HackRF alone on the charging port, everything else through a USB2514B hub on the data port.
- **HackRF's second way.** If the Mac does not want to be the USB host on the port that charges it, a switch moves the HackRF to the hub on the data port. The KrakenSDR then runs on the Linux computer.
- **Bulk capacitor.** Every 68 uF 63 V electrolytic on sale is 8 to 10 mm tall in a pocket of 4.3 mm. Three 22 uF polymer
  tantalum capacitors replace it, and two more stand at the Mac's converter; the base plate has a shallow recess under each.
- **The power gates.** The planned [TPS25947](https://www.ti.com/lit/pdf/slvsfc9) switches stand 23 V, but these lines carry 28 V and 48 V. Four LTC4364 controllers with MOSFET pairs replace them.
- **Port protection.** Each port has a [TPD4S480](https://www.ti.com/lit/gpn/TPD4S480), because a loose plug can put 48 V on the control pins.
- **A line from the microcontroller to the Mac.** An FT230XS serial chip on the USB hub's fourth port. Programs ask for boards and for permission to transmit over it.
- **Converters recalculated.** The 5 V converter gives 11.8 A from 20 V up (8 A from 15 V), with a 2.2 uH coil and a 2.5 mohm shunt; the Mac's has 4.7 uH and 3 mohm. Snubbers and gate resistors calm the edges.
  A TPS62933 converter makes the 3.3 V, so that no linear regulator heats the board.

## What was checked

`build_schematic.py` stops on a net with one end, a repeated part number, a part on a higher voltage than its rating, or a feedback divider or
current limit that differs from the plan, and on the faults the [review](../REVIEW.md) found. KiCad 9.0.8's rule check gives **0 errors and 18 warnings** ([`erc.txt`](erc.txt)). All 18 are of one
kind: a two-way pin tied to a supply. They are the PD controllers' unused pins, tied to ground as the data sheet asks.

| Program | Result |
|---|---|
| `gate_step.py` | A charger stepping from 5 to 48 V: 35 W for 10 ms and 124 mJ at worst; the MOSFET stands 185 W when hot |
| `converters.py` | Phase margin 46 to 70 degrees, gain margin 11 dB or more, crossover 5.6 to 20.5 kHz. The 5 V move by 3.3 % at most when a full load goes; the Mac's 20 and 28 V by 3.6 %, its 5 V by 7.7 % |
| `ringing.py` | 58 V at most at MOSFETs that stand 80 V; less than 0.85 A of ringing left after 40 ns |

They rest on data sheets and on estimated stray inductances. Nothing was compared with a measurement.

## Open before ordering

1. An engineer's answers to the [seven questions](../review_pack/questions.py) that are left.
2. The PD controllers' settings have to be loaded with TI's tool and tried once, best with TI's evaluation board and the real Mac: does the Mac stay USB host on the port that charges it?
3. Three drawings to compare ([`LAYOUT.md`](LAYOUT.md)).

**On the first board, before a laptop is connected:** short Q8, then Q11, each with 48 V on the rail, and measure both Mac ports. Pull a 20 V charger: the capacitors should last 0.55 ms, the design asks for 0.40 ms.
Measure both converters' loops and the ringing at their switches.

## Rebuild

```bash
python3 hardware/dock/build_schematic.py
python3 hardware/dock/build_board.py place route      # needs KiCad's own Python, numpy and g++; about a minute
python3 hardware/dock/check_nets.py                   # KiCad's Python too
python3 hardware/dock/check_copper.py                 # needs scipy too
python3 hardware/dock/converters.py                   # numpy; ringing.py needs ngspice
cd hardware/dock
kicad-cli sch erc --severity-all -o erc.txt dock.kicad_sch
kicad-cli pcb drc --severity-all -o drc.txt dock.kicad_pcb
kicad-cli sch export pdf -o dock.pdf dock.kicad_sch
```
