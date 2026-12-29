# The seven small boards: do they fit?

**Yes. All parts fit their boards and every connection is routed, after a few parts were changed.** No engineer has checked these layouts and no board has been made. Do not order them yet.

![Both faces of every board](boards_layout.png)

Left: the face under the lid. Right: the face in the pocket, mirrored as you see it from there. Copper layer by layer: `<board>/<board>_layout.pdf`.

| Board | Size (mm) | Layers | Parts | Pins compared with the diagram |
|---|---|---|---|---|
| USB hub (`usb_hub`) | 113 x 20 x 1.6 | 6 | 130 | 546 |
| Modem carrier (`modem`) | 50 x 44 x 1.6 | 6 | 78 | 301 |
| LoRa carrier (`lora`) | 35 x 30 x 1.6 | 4 | 15 | 59 |
| Linux carrier (`linux`) | 44 x 59 x 1.0 | 4 | 20 | 260 |
| HackRF front end (`front_end`) | 42 x 15 x 1.6 | 6 | 79 | 296 |
| Flipper Zero circuits (`flipper`) | 67 x 36 x 1.6 | 6 | 169 | 586 |
| RFID coils (`coils`): Proxmark3 tuning tab | 18 x 12.5 x 0.8 | 2 | 32 | 64 |
| RFID coils: two printed coils | 60 x 34 and 40 x 16, both 0.6 | 2 | | |

Finest detail: tracks and gaps 0.12 mm, vias 0.4 mm with a 0.2 mm hole. All but the front end get a [conformal coating](../coating.md).

## What did not fit, and what changed

1. **Modem: two 100 uF capacitors** came within 0.30 mm of the top plate, which needs 0.35 mm. They are now flat polymer capacitors (KEMET T520B107M006ATE040, at most 2.1 mm high).
2. **Modem: SIM socket.** It is now the SHOU HAN NANO SIM 7P H1.37 instead of the SMN-303, and stands where its two pegs pass between the module's rows of pads.
3. **Flipper Zero: microSD socket.** It reached 1.2 mm into the pocket's wall and moved 1.4 mm.
4. **Linux: the two connectors** of the Compute Module stand 33.92 mm apart, as in Raspberry Pi's own footprint. The sled had 34.1 mm.
5. **HackRF front end: two spring contacts** ([Harwin S7101-42R](https://www.digikey.co.uk/en/products/detail/harwin-inc/S7101-42R/3131063)) on the face under the lid. They press the board onto its pocket and ground the top plate above the amplifier.
   There is room for them between the cables in two places only; a third one in the first draft stood under the KrakenSDR's cable.

## What to know when assembling

- **SIM and microSD card go in before the boards are screwed down.** They cannot be reached afterwards.
- **Front blower's plug (J11 on the hub):** its wires leave to the side and must bend at once.
- **Tuning tab:** it is soldered to the Proxmark3's antenna pads. The 3D model does not show it, because we found no drawing that says where those pads are. Measure the stock antenna with an ohmmeter first.

## What was checked

| Check | Result |
|---|---|
| KiCad's design rules (`drc.txt` in each folder) | 0 errors, nothing unconnected. 8 warnings for thin joints in the ground filling, between areas that have vias of their own |
| Boards against circuit diagrams | 2112 pins, 0 differences |
| Footprints against LCSC's library, all eight boards ([`../compare_library.py`](../compare_library.py)) | 108 part numbers, 0 unexplained differences |
| 3D model of the sled | all checks pass with every part in its real place; 18 cable ends meet their connector; 125 of 125 faults put in on purpose are caught |

The model's check 24 compares outline, screws and connectors of every layout with the sled, and stops on a missing part or on two parts in one place.

Voltage lost in the supply copper at peak current, at 80 C, with 17 um of copper inside (`check_layouts.py`):

| Path | Current | Lost |
|---|---|---|
| Hub: 5 V from the dock to everything at once | 5.3 A | 32 mV |
| Hub: switch to the modem's connector | 1.7 A | 7 mV |
| Modem: 5 V to the converter, converter to the module | 1.7 A, 2 A | 8 mV, 12 mV |
| Linux: 5 V to the computer | 2 A | 10 mV |
| HackRF front end: 5 V to its coil and regulator | 0.25 A | 16 mV |
| Every other path | up to 0.6 A | below 10 mV |

**Hub flex.** The sled plans with 2.6 A on the hub's cable, but everything at its peak at once draws 4.5 A, and 5.3 A for 0.6 ms while the modem calls over 2G. The cable now has eleven 5 V contacts (5.5 A) instead of eight, and the dock's fuse opens before they are overloaded.

Behind that fuse every output of the hub has its own limit: 0.72 to 0.87 A for cables with two contacts (1 A), 0.39 to 0.50 A for the heading jack, 2.1 to 2.4 A for the modem. `build_boards.py` compares each limit with the cable's contacts and with what the board behind it draws at its peak.

**The coils in their place**, with 1 mm of ferrite over them and the aluminium window round them (`coil_tuning.py`). The range runs from weak ferrite with thick glue to strong ferrite with thin glue:

| | Printed 13.56 MHz coil | Wire coil for 125 kHz |
|---|---|---|
| Proxmark3 | 3 turns, 1.39 to 1.48 uH (1.02 in open air) | 2 x 18 turns, 146 to 156 uH (92), 2.7 ohm |
| Flipper Zero | 3 turns, 0.76 to 0.81 uH (0.56) | 2 x 18 turns, 45 to 49 uH (29), 1.3 ohm |

The Flipper Zero's NFC chip follows its coil by itself. For all four coils there are solder bridges, and `build_boards.py` stops when they do not reach the frequency over the whole range **and a good part beyond it**:

| | Coils the bridges can match |
|---|---|
| Proxmark3, 13.56 MHz | 1.20 to 2.09 uH |
| Proxmark3, 125 kHz | 122 to 186 uH |
| Flipper Zero, 13.56 MHz | 0.67 to 0.98 uH |
| Flipper Zero, 125 kHz | 34.9 to 77 uH |

A closed bridge lowers the frequency. The boards leave the factory with the bridges closed that suit the middle of the range.

## What an engineer should look at first

- **Footprints.** Every part number that LCSC's library knows was compared with it pad by pad (`hardware/compare_library.py`); the TSS2-53LNB+, the RAK4630, the LXRW19V and the spring contacts also with their makers' drawings.
- **50 ohm lines.** Solved with [`../impedance.py`](../impedance.py) for JLCPCB's stacks: 0.15 mm wide is 48.4 ohm on JLC06161H-3313 or its 4-layer equal, 0.28 mm is 48.9 ohm on the 7628 stack of the front end. USB pairs are 86 ohm. Order these stacks, or run it again for another factory.
- **HackRF front end.** The way back from the amplifier runs along the other edge of the board. Added up as if all leaks came in step, the loop stays at -30 dB at 1 GHz and -19 dB at 5 and 6 GHz, gain included. **The milled pocket is the shield can:** the board's rim is bare gold on bare aluminium all round, and nothing but ground comes near it. Measure the amplifier with an open input and the lid closed.
- **Modem.** The GNSS line is 41 mm long and changes sides twice. The middle under the module, which Quectel reserves, is free of tracks, vias and copper on its face. Where that area ends is read from the gap in the pads.
- **USB pairs.** They run side by side where they can. Bends make both lines equal where there is room. The largest difference left in a fast pair is 2.8 mm (LTE on the hub), about 20 ps.
- **Heat.** The hub's 3.3 V now comes from a converter with about 0.15 W of loss. The Flipper Zero board's linear regulator turns up to 0.6 W into heat while NFC sends.

## Change something

Places and copper areas are in `boards_placement.py`, net classes in `build_boards.py`, pads in `footprints.py`, the coils in `build_coils.py`. With KiCad 9's own Python:

```bash
python3 hardware/boards/build_layouts.py lora        # places the parts, then routes from the tracks in routes.txt
python3 hardware/boards/check_layouts.py lora        # needs numpy and scipy too; without a name: all seven
```

The programs of the [dock board](../dock/LAYOUT.md) do the work, with the same `routes.txt`. A `parts.txt` in a board's folder (the front end has one) keeps its small parts where they are.
Check a moved part in the 3D model too: only there do cables run over the boards.
