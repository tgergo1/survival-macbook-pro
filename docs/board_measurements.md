# Board measurements

How the bare boards without published PCB files were sized. Sources are the makers' own drawings where they exist, or inside photos scaled by a part of known size.

## KrakenSDR

Source: KrakenRF's official enclosure drawing, `drawings/KrakenSDR.Enclosure.Drawing.NEW.png` in [krakenrf/krakensdr_docs](https://github.com/krakenrf/krakensdr_docs). It is also in the [KrakenSDR datasheet](https://github.com/krakenrf/krakensdr_docs/blob/main/paper_manual/KrakenSDR%20Datasheet.pdf).

| Feature | From the drawing | In the model |
|---|---|---|
| Body | 167.2 × 104.5 × 21.5 mm (113.5 deep with the SMAs) | |
| SMA centres | −57.5, −29.6, −1.7, +26.3, +54.2 mm from the centre line (CH4 … CH0) | uniform 27.9 mm pitch; MHF4 receptacles at the same x |
| Channel LEDs | 9.2 mm left of each SMA | |
| Board screws | 162.6 × 88.8 mm pattern, four per side (21.5 and 45.7 mm steps), "3 mm × 12" screws | not used; six slotted edge clamps hold the board, so it can be a few mm different |
| USB-C (power, data) | −62.9 and −32.0 mm from the centre line | handled by the USB flat-flex instead |
| Board | not stated | 162 × 94.8 mm. The 162.6 mm screw pattern belongs to the case: a board drilled on it with margins would be 168.6 mm wide, wider than the 167.2 mm case it comes out of. |

The five Kraken pigtails stay phase-matched with the corrected 27.9 mm pitch: each is 347.5 mm.

## Airspy HF+ Discovery

Source: [RigPix](https://rigpix.com/miscrx/airspy_hfplusdiscovery.htm) inside photos (top and bottom of the board). Scale: the bottom side's Microchip ATSAM3U1C in its 14 × 14 mm LQFP-100 body, 194 px across, so about 0.072 mm/px. The photo is slightly oblique.

| Feature | Measured | In the model |
|---|---|---|
| Board | about 58 × 42 mm | 58 × 42 mm (fits Airspy's published 60 × 45 × 10 mm case) |
| Mounting holes | 4 corner holes, about 3.2 mm, about 4.5 mm in | M2 with DIN 433 washers |
| SMA | on a short edge | MHF4 receptacle near that edge |
| RF section | one L-shaped shield can, about 30 × 28 mm | the same, facing down |
| Processor | ATSAM3U1C, on the other side from the can | on the back of the board, 1.6 mm tall in the 2.7 mm under the top plate |

## Wi-Fi adapter

A generic MediaTek MT7612U dual-band 2 × 2 adapter, for example the ALFA AWUS036ACM (FCC ID 2AB877612). Its FCC internal photos would size it, but the FCC mirrors (fcc.report, fccid.io) and the FCC's own exhibit server all refused automated access. It stays a 70 × 25 mm placeholder with two MHF4 outputs (both MIMO chains).

## LTE + GNSS modem

This replaces the Flipper One, which isn't in production and whose official enclosure (154.9 × 67.1 mm) never fitted the bay it was given. The [Quectel EG25-G](https://www.quectel.com/product/lte-eg25-g) is a 29 × 32 × 2.4 mm USB 2.0 LTE Cat 4 module with GNSS. Its 50 × 44 mm carrier board (SIM, 5 V to 3.8 V converter, two MHF 4L connectors) is a placeholder to be designed.

## Linux computer

Source: Raspberry Pi's Compute Module 5 data sheet. Module 55 × 40 mm, board 1.24 mm, 1.5 mm connector stack, processor 2.2 mm tall, throttles at 85 °C. Chip positions are from the traced board in [schlae/cm5-reveng](https://github.com/schlae/cm5-reveng). The version without wireless is used. The carrier board is a placeholder to be designed.

## HackRF Pro

[Its documentation](https://hackrf.readthedocs.io/en/latest/hackrf_pro.html) lists the same enclosure as the HackRF One. No board files are published, so the One's board stays in the model.

## Others

| Board | Source | Size |
|---|---|---|
| Proxmark3 RDV4 | Lab401 spec | 87 × 54 mm |
| nRF52840 Dongle (PCA10059) | Nordic / distributors | 46 × 15.24 mm |
| RAK4630 | RAKwireless datasheet | 15 × 23 × 3 mm module on our own 35 × 30 mm carrier |
| HackRF One | Great Scott Gadgets KiCad files | real board; its antenna jack is on the left short edge in the model, which is where the pigtail starts |
