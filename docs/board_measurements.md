# Board measurements

How the bare boards without published PCB files were sized. Sources are the makers' own drawings where they exist, or inside photos scaled by a part of known size.

## KrakenSDR

Source: KrakenRF's official enclosure drawing, `drawings/KrakenSDR.Enclosure.Drawing.NEW.png` in [krakenrf/krakensdr_docs](https://github.com/krakenrf/krakensdr_docs). It is also in the [KrakenSDR datasheet](https://github.com/krakenrf/krakensdr_docs/blob/main/paper_manual/KrakenSDR%20Datasheet.pdf).

| Feature | From the drawing | In the model |
|---|---|---|
| Case | 177.3 × 104.5 × 21.5 mm, two halves | |
| SMA centres | −57.5, −29.6, −1.7, +26.3, +54.2 mm from the centre line (CH4 … CH0) | uniform 27.9 mm pitch; MHF4 receptacles at the same x |
| Case screws | 162.6 × 88.8 mm pattern, four, M3 × 12 | four M2 screws with washers at exactly these places |
| USB-C (power, data) | −62.9 and −32.0 mm from the centre line | handled by the USB flat-flex instead |
| Board | **not stated** | 170.6 × 97.8 mm, the largest that fits a case with 3.35 mm walls |

An earlier version of this page read the case as 167.2 mm wide and concluded that the board must be 162 mm. That was wrong: the drawing says 177.3 mm. The case screws pass the board, so there are two possibilities. Either the board has holes at 162.6 × 88.8 mm, and the four screws go through them. Or it ends inside the screws, at most 159.6 mm wide, and large washers (DIN 9021 M3, 9 mm) on the same screws grip its edge. The bay takes both. **Measure the board before milling its pocket wall and the bar under its tuners.**

The five Kraken pigtails stay phase-matched: each is 348.1 mm.

## Airspy HF+ Discovery

Source: [RigPix](https://rigpix.com/miscrx/airspy_hfplusdiscovery.htm) inside photos (top and bottom of the board). Scale: the bottom side's Microchip ATSAM3U1C in its 14 × 14 mm LQFP-100 body, 194 px across, so about 0.072 mm/px. The photo is slightly oblique.

| Feature | Measured | In the model |
|---|---|---|
| Board | about 58 × 42 mm | 58 × 42 mm (fits Airspy's published 60 × 45 × 10 mm case) |
| Mounting holes | 4 corner holes, about 3.2 mm, about 4.5 mm in | M2 with DIN 433 washers |
| SMA | on a short edge | MHF4 receptacle near that edge |
| RF section | one L-shaped shield can, about 30 × 28 mm | the same, facing down |
| Processor | ATSAM3U1C, on the other side from the can | on the back of the board, 1.6 mm tall in the 3.1 mm under the top plate |

## Wi-Fi adapter

SparkLAN WUBM-273ACN, a MediaTek MT7612U dual-band 2 × 2 USB module made for building in. Its data sheet gives 55 × 25 × 4.75 ± 0.3 mm (the height is over its 12-pin wafer connector, which comes off), two U.FL jacks and 5 V. It states no hole, chip or jack places, so the board lies on VHB pads and those places are estimates.

## LTE + GNSS modem

This replaces the Flipper One, which isn't in production and whose official enclosure (154.9 × 67.1 mm) never fitted the bay it was given. The [Quectel EG25-G](https://www.quectel.com/product/lte-eg25-g) is a 29 × 32 × 2.4 mm USB 2.0 LTE Cat 4 module with GNSS. Its 50 × 44 mm carrier board (SIM, 5 V to 3.8 V converter, two MHF 4L connectors) is a placeholder to be designed.

## Linux computer

Source: Raspberry Pi's Compute Module 5 data sheet. Module 55 × 40 mm, board 1.24 mm, 1.5 mm connector stack, processor 2.2 mm tall, throttles at 85 °C. Chip positions are from the traced board in [schlae/cm5-reveng](https://github.com/schlae/cm5-reveng). The version without wireless is used. The carrier board is a placeholder to be designed.

## HackRF Pro

Source: Great Scott Gadgets' [KiCad files](https://github.com/greatscottgadgets/hackrf-pro). They are public, so this board is not measured but exact.

| Feature | In the files | In the model |
|---|---|---|
| Board | 120 × 75 mm with an 88 × 22.5 mm cut-out in one long edge, all parts on one side | the same |
| Mounting holes | 3.2 mm, 4 mm in from each corner | M2 with DIN 433 washers |
| Shield | TE 2118732-2 frame, 50.8 × 38.1 mm, 5.08 mm high | taken off, because the pocket is 4.3 mm; a 0.8 mm fence milled in the base stands on its pads |
| Taller than the pocket or over the edge | SMA jacks, USB-C, two buttons, P20, P22, P26, P28 | taken off |
| Hot chips | LPC4330 at (92, 50), MAX5865 at (47.4, 40.5), MAX2831 at (44.3, 60.8), from the board's corner | a pedestal under each |

## Flipper Zero

Flipper Devices publishes the case but not its four inner boards. The case is about 100 mm long, so they do not fit the 67 × 36 mm bay. The sled carries a board of our own with the same circuits.

## Others

| Board | Source | Size |
|---|---|---|
| Proxmark3 RDV4 | Lab401 spec | 87 × 54 mm |
| nRF52840 Dongle (PCA10059) | Nordic / distributors | 46 × 15.24 mm |
| RAK4630 | RAKwireless datasheet | 15 × 23 × 3 mm module on our own 35 × 30 mm carrier |
