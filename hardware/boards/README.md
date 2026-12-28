# The seven other boards: circuit diagrams and board layouts, second drafts

**Compared with the data sheets ([what was wrong](../REVIEW.md)), but not checked by an engineer, not simulated as drawn, not built. Do not order boards from them.** They settle which parts the boards need, down to the last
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

- **HackRF front end:** its parts did not fit 42 x 12 mm. The board is now 42 x 15 mm.
- **USB hub board:** it needs about 1.2 W itself, which was in no power budget. It is now. On the Mac's battery the dock therefore also switches the Wi-Fi module off.
  Eight load switches instead of seven, a USB switch for the Wi-Fi module that was missing, and a stronger 3.3 V regulator. The Airspy's filter coil is the simulated 4.7 uH, not 10 uH.
- **Flipper Zero circuits:** the processor is the 1 MB STM32WB55RG. The 512 KB version that stood here is too small for the Flipper Zero's firmware.
- **RFID coils:** the 125 kHz windings are enamelled wire (0.2 mm, two layers of 18 turns) in an opening of the 0.6 mm board. Printed turns would have five to ten times the resistance.
- **Firmware:** the front end's port expander got its levels after its directions, so the amplifier and the transmit path would have come on for a moment. The order is now right.

## What was checked

The program stops on: a net with one end, a chip pin nobody decided about, a part above its voltage, a flex contact that differs from the [wiring plan](../../docs/wiring_plan.md), parts that need more
than 62 % of a board or are too tall for its pocket, a load switch that radio silence or a pulled charger does not reach by wire, and I2C addresses or switch numbers other than the firmware's.
`check_model.py` runs the same checks. KiCad 9.0.8's rule check gives 0 errors and 0 warnings on all seven.

These checks find wiring slips. They do not show that the circuits work.

## Still open

1. **Tune the coils.** The matching parts are calculated for coils without ferrite and aluminium around them, with a guess of what those add. Build the coils, measure them in place, then choose the capacitors. How the Proxmark3 RDV4
   expects its antennas to be tuned is described nowhere we found; check on the board. Its capacitors sit on a 14 x 10 mm tab at its antenna pads, which the 3D model does not show. The Flipper Zero's printed coil is calculated at 0.56 uH in open air, the matching is for 0.65 uH.
2. **Flipper Zero firmware.** The circuits need their own build: no display, buttons, battery or sound, other pins for 125 kHz emulation (PB2, PC3), Bluetooth not connected. The balun is specified from 350 MHz, so 315 MHz will lose more than 433 or 868 MHz.
   While it reads a card it takes about 1.3 W, against 0.3 W in the power budget; the hub's 5 V line has the reserve.
3. **HackRF transmit and filters.** The dock's firmware does not raise HACKRF_TX_EN, choose the transmit path or choose a filter yet. The front end stays on "receive, straight through". Until that is written the HackRF cannot transmit through the sled.
4. **Look up in the makers' drawings:** the middle pad of the TSS2-53LNB+ amplifier. The SKY16602 limiter's pads are settled by its data sheet.
5. **Radio paths** are laid out for 50 ohm by calculation: order the layer stacks named in [LAYOUT.md](LAYOUT.md). The guard's trip level must be set with a signal generator.
6. **The hub's supply current** is an estimate (0.2 A). At its maximum of about 0.4 A the 3.3 V regulator turns 0.8 W into heat.

## Rebuild

```bash
python3 hardware/boards/build_boards.py
cd hardware/boards/usb_hub          # and the others
kicad-cli sch erc --severity-all -o erc.txt usb_hub.kicad_sch
kicad-cli sch export pdf -o usb_hub.pdf usb_hub.kicad_sch
```
