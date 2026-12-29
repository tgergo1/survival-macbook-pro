# The seven other boards: circuit diagrams and board layouts

**Compared with the data sheets ([what was wrong](../REVIEW.md)) and calculated where a guess was not enough, but not checked by an engineer and not built. Do not order boards from them before that.** They settle which parts the boards need, down to the last
resistor, and give an engineer something concrete to correct. The [dock board](../dock/README.md) has its own folder.

**All seven are laid out** (December 2026): [what fits, what changed and what an engineer should look at](LAYOUT.md).

| Board | Diagram | Parts | What it does |
|---|---|---|---|
| USB hub board | [PDF](usb_hub/usb_hub.pdf) | [list](usb_hub/bom.csv) | Seven-port hub, a switch for each board's 5 V, the three blowers |
| Modem carrier | [PDF](modem/modem.pdf) | [list](modem/bom.csv) | Quectel EG25-G, SIM, 3.8 V, a serial bridge macOS understands |
| LoRa carrier | [PDF](lora/lora.pdf) | [list](lora/bom.csv) | RAK4630 and 3.3 V |
| Linux carrier | [PDF](linux/linux.pdf) | [list](linux/bom.csv) | Connects the Compute Module 5 to the dock |
| HackRF front end | [PDF](front_end/front_end.pdf) | [list](front_end/bom.csv) | Filters, amplifier, guard, transmit path |
| Flipper Zero circuits | [PDF](flipper/flipper.pdf) | [list](flipper/bom.csv) | Processor, Sub-GHz, NFC, 125 kHz |
| RFID coils | [PDF](coils/coils.pdf) | [list](coils/bom.csv) | Both coil boards and the Proxmark3's tuning capacitors |

Part numbers and shop links are in the [shopping list](../../docs/shopping_list.md). `build_boards.py` writes everything except the PDFs. Change that file, not the sheets.

## What drawing them changed

- **HackRF front end:** its parts did not fit 42 x 12 mm. The board is now 42 x 15 mm. A second limiter stage of Schottky diodes with 3 dB pads guards the HackRF in the 0.16 us before the
  last switch opens. The lines behind the amplifier keep away from its input. Its pocket is its shield can: bare gold rim on bare aluminium, and two spring contacts to the top plate.
- **USB hub board:** it needs about 1.2 W itself, which was in no power budget. It is now. On the Mac's battery the dock therefore also switches the Wi-Fi module off.
  Eight load switches instead of seven, a USB switch for the Wi-Fi module that was missing, and a switching converter (TPS62933) for the 3.3 V, because a linear regulator would have turned up to 0.8 W into heat. The Airspy's filter coil is the simulated 4.7 uH, not 10 uH.
- **Flipper Zero circuits:** the processor is the 1 MB STM32WB55RG. The 512 KB version that stood here is too small for the Flipper Zero's firmware.
- **Flipper Zero's NFC tunes itself:** six varactors (LXRW19V), driven by the chip's own two control pins, follow the coil. Solder bridges take them to coils of 0.67 to 0.98 uH.
- **RFID coils:** the 125 kHz windings are enamelled wire (0.2 mm, two layers of 18 turns) in an opening of the 0.6 mm board. Printed turns would have five to ten times the resistance.
- **Firmware:** the front end's port expander got its levels after its directions, so the amplifier and the transmit path would have come on for a moment. The order is now right.

## What was checked

The program stops on: a net with one end, a chip pin nobody decided about, a part above its voltage, a flex contact that differs from the [wiring plan](../../docs/wiring_plan.md), parts that need more
than 62 % of a board or are too tall for its pocket, a load switch that radio silence or a pulled charger does not reach by wire, and I2C addresses or switch numbers other than the firmware's.
`check_model.py` runs the same checks. KiCad 9.0.8's rule check gives 0 errors and 0 warnings on all seven.

These checks find wiring slips. They do not show that the circuits work.

| Program | What it answers | Result |
|---|---|---|
| `coil_tuning.py` | What do ferrite and aluminium do to the coils? | The ferrite raises them by half, see [LAYOUT.md](LAYOUT.md). Capacitors and bridges are chosen for that range and at least 12 % below and 19 % above it |
| `limiter.py` | What reaches the HackRF before its guard has opened? | About -6 dBm, -3.6 dBm at worst; it stands -5 dBm for ever |
| `crosstalk.py` | Can the front end's amplifier hear itself? | At most -30 dB round the loop at 1 GHz, -18 dB at 6 GHz: its gain moves by 1.1 dB at most |

They rest on data sheets and estimates. Nothing was compared with a measurement.

## Still open

1. **Trim the coils on the first boards.** Solder bridges add or remove capacitors. How the Proxmark3 RDV4's antenna pads are wired is read from photos:
   measure the stock antenna with an ohmmeter before the tab goes in its place, and connect the tab's wires accordingly. The tab is 18 x 12.5 mm and is not in the 3D model.
2. **Flipper Zero firmware.** The circuits need their own build: no display, buttons, battery or sound, other pins for 125 kHz emulation (PB2, PC3), Bluetooth not connected. The balun is specified from 350 MHz, so 315 MHz will lose more than 433 or 868 MHz.
   While it reads a card it takes about 1.3 W, against 0.3 W in the power budget; the hub's 5 V line has the reserve.
3. **HackRF transmit.** The dock's firmware chooses the receive filters, but never raises HACKRF_TX_EN and never chooses the transmit path. The HackRF cannot transmit through the sled, on purpose: nothing in the sled's software needs it, and it is the safest state.
4. **Radio paths** are laid out for 50 ohm by calculation: order the layer stacks named in [LAYOUT.md](LAYOUT.md). The guard's trip level is checked with a signal generator.

What to measure on the first boards, what passes and what to do if it does not: `CHECKS` in [`points.py`](../review_pack/points.py).

## Rebuild

```bash
python3 hardware/boards/build_boards.py
python3 hardware/compare_library.py          # our footprints against LCSC's library, needs the internet
cd hardware/boards/usb_hub          # and the others
kicad-cli sch erc --severity-all -o erc.txt usb_hub.kicad_sch
kicad-cli sch export pdf -o usb_hub.pdf usb_hub.kicad_sch
```
