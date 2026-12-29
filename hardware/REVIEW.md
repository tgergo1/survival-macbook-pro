# Review of the eight circuit boards against the data sheets

26 December 2026. Every chip's pins, supply limits, strap resistors and typical circuit were compared with its maker's data sheet, and pin numbers also with
KiCad's library where it has the part. Done by Claude, not by an electronics engineer. Nothing has been built or measured.
The tables below are the state of that day. What was changed since stands under [Changed on 28 December](#changed-on-28-december).

## Would have destroyed something or stopped the sled

| Board | What was wrong | Now |
|---|---|---|
| Dock | The four load switches ([TPS259470](https://www.ti.com/lit/ds/symlink/tps25947.pdf)) were drawn with the pin names of a sister part. Their fault output, a 12 ohm switch to ground, was wired to the 5 V it guards. Any fault would have shorted it | Fault output left open |
| Dock | "Locks itself out above 5.9 V" was not true. The [LTC4364](https://www.analog.com/media/en/technical-documentation/data-sheets/ltc4364-1-4364-2.pdf) only refuses to *start* above that voltage, it does not switch off. The power going to the Mac could have come back in | A transistor shuts the way back while the way out is open. The two high-voltage gates now also hold their output below 55 V and 30 V |
| Dock, firmware | The Mac's voltage is set by a pulse signal. The firmware sent 57 kHz, the [LM5177](https://www.ti.com/lit/ds/symlink/lm5177.pdf) takes 150 to 500 kHz | 160 kHz, in steps of 0.28 V |
| Linux carrier | Two lines kept 3.3 V on the [Compute Module 5](https://pip-assets.raspberrypi.com/categories/944-raspberry-pi-compute-module-5/documents/RP-008180-DS-7-cm5-datasheet.pdf) while it was off. Its data sheet says it may then not start again | A buffer and a pull-up fed by the module itself |
| HackRF front end | Its port expander hangs on the I2C bus that also carries the blowers and all power switches. Its [data sheet](https://www.ti.com/lit/ds/symlink/tca9534a.pdf) wants no voltage on the bus pins above its supply, yet this board gets switched off | Two transistors disconnect it while it is off |
| Flipper Zero | The 3.3 V regulator would reach about 150 C while the NFC chip sends (0.3 A, 184 C/W) | The larger regulator of the hub board |

## Outside the maker's limits

| Board | What was wrong | Now |
|---|---|---|
| Dock | No capacitor at any USB-C port; the [TPS26750](https://www.ti.com/lit/ds/symlink/tps26750.pdf) asks for 1 to 10 uF, and for its own at two supply pins. One unused pin was left open | Added; pin grounded |
| Dock | Power gates without the capacitor that steadies their current limit, and a timer that let a short last about 0.8 ms at 48 V | 6.8 nF each, timer ten times shorter, Zener diodes on the high-voltage gates |
| Dock | 5.22 V supply could reach 5.3 V; the Compute Module, the modem's USB pin and the front end's amplifier take 5.25 V | 5.12 V |
| Dock | Both converters had the slope resistor of TI's example, not of their own inductors; the driver supply's capacitor was too small at 5 V | 60.4 and 88.7 kohm; capacitor doubled |
| Flipper Zero | The processor's converter pin hung open. It has to go to an inductor or to the supply | Inductor and capacitor, which suits the Flipper's firmware either way |
| Dock, hub, modem | 24 MHz crystal made for 20 pF, with capacitors for 12 pF | 12 pF crystal |
| Dock, modem | Hub set-up resistors to 3.3 V were 100 kohm, [Microchip](https://www.microchip.com/content/dam/mchp/documents/OTH/ProductDocuments/SupportingCollateral/SchematicChecklistUSB2514BQFNRevA.pdf) asks for 10 kohm; two unused ports were tied without resistors | 10 kohm |

The LoRa carrier and the coils needed no change to their circuits. On the USB hub board only the crystal changed.

`check_model.py` now tests for most of these; `test_check.py` proves for nine that the test fails when the fault is put back.

## Settled

- The ST25R3916B's VDD_DR is the supply *input* of its antenna drivers and belongs on VDD_RF, as drawn. Read from the [ST25R3917B](https://www.st.com/resource/en/datasheet/st25r3917b.pdf) data sheet, whose pins are the same apart from three.
- The TPS26750 can source 28 V. TI's guide does it with a converter outside the chip.
- The TA1090EC's data sheet, revision 3.0, names B as input, E as output and the others as ground, as drawn.

## Changed on 28 December

The first document for an engineer listed 13 risks. This is what was done about each.

| | Risk | Now |
|---|---|---|
| 1 | One broken MOSFET could put 48 V on the Mac | A second barrier of other parts in each way back, which needs no supply and no software; a broken one is reported and the charger kept out |
| 2 | The Mac's voltage depended on software | Five limits in hardware, chosen by the USB PD controller's outputs: 5.9, 10.2, 16.5, 21.8, 30.4 V |
| 3 | Parts at the charger's input | MOSFETs made for linear use at the charger and at the Mac's gate, five times the needed power in hand; surge diodes at all three sockets |
| 4 | The Mac might refuse to be USB host while it is charged | It is asked again and again; if it still refuses, a switch moves the HackRF to the hub on the data port |
| 5 | Converters not simulated | Loop, load steps and ringing worked out over all inputs, loads and tolerances; new coils, polymer capacitors, snubbers and gate resistors |
| 6 | 5 V planned for 8 A, asked for 9 A | 11.8 A from 20 V up; its lowest current limit lies above the sum of all fuses |
| 7 | USB PD controllers never tried | [Every setting is written down](dock/pd_settings.md); their memories are write protected |
| 8 | Footprints from single libraries | All compared with a second library or the makers' drawings (`compare_library.py`); the NFC varactors' pads were in the wrong order and are corrected |
| 9 | HackRF front end might oscillate | Laid out again; the loop through the board stays below -19 dB, gain included |
| 10 | HackRF open to +6 dBm for 0.2 us | A second limiter stage holds it at about -6 dBm |
| 11 | Tracks in the dock's ground layer | Eight layers, three of them unbroken ground |
| 12 | Heat | Converters instead of linear regulators on dock and hub, a temperature switch without software, parts for -25 to 85 C and more, [conformal coating](coating.md), firmware rules for frost |
| 13 | RFID coils matched by guess | Worked out with ferrite and aluminium; the Flipper Zero's NFC tunes itself, bridges trim the rest |

Writing down the settings for point 7 showed a fault in point 2: the firmware offered 15 or 20 V in the second place of its list, where the circuit expects 9 V. The Mac would have been
held at 10 V. The offers now keep their places, and the circuit check and an emulator test watch over it.

The same evening the last open points were settled in the design as well:

| Was open | Now |
|---|---|
| Does any single fault defeat both barriers? | Yes: a gate chip that burns through had pins on both sides. Its pins now all lie before the second barrier. 720 broken parts and joined pins were simulated (`dock/single_faults.py`), none puts more than 6 V on the Mac |
| A 5 V converter that loses control | A latch without software takes the charger off above 6.5 V; a surge diode holds the rail for the 49 us until then |
| Does the PD controller set the right step? | The microcontroller reads it back and compares it with the contract. It also tests both barriers, before a charger is let in and every hour |
| Converters' loops and sense lines | Measured in the finished copper (`dock/hot_loops.py`): below what the ringing was simulated with |
| 48 V near the Mac's copper | 0.22 mm at least on every layer (`dock/check_apart.py`) |
| A shield can for the HackRF front end? | The milled pocket is one: bare gold rim on bare aluminium, two spring contacts to the top plate |
| Is the range of the coils' bridges wide enough? | It now reaches at least 12 % below and 19 % above every calculated coil |
| Does a restart of the dock's program hurt anything? | It cut the Linux computer's power without a shutdown. A capacitor now holds that switch for about 10 ms, and the restarted program takes it over |
| Drawing of the USB-C socket | GCT's own agrees with ours; it shows a thinner board, so lay one socket on before ordering |

`check_model.py` tests for these; `test_check.py` proves for each that the test fails when the fault is put back.

## Still open

No design question. How each risk was dealt with, and 18 checks for the first boards with what passes and what to do if it does not: [`review_pack/points.py`](review_pack/points.py).

1. Nothing has run on real parts. The first dock board gets its barriers, limits and converters measured before a laptop is connected.
2. **HackRF below about 80 MHz:** the front end's amplifier needs a 47 nH coil to ground at its input, also when bypassed. Calculated reception loss: 1.4 dB at 100 MHz, 9 dB at 60 MHz, 26 dB at 30 MHz. The Airspy covers those bands. Transmitting loses 2 dB at 60 MHz, because of the series capacitors.
3. **2G calls:** the modem would see 4.74 V in a 2G burst (goal 4.75 V). The dock locks it to LTE, so this does not happen in normal use.
4. The PD controllers' settings, the coils' trimming and the guard's trip level need real hardware.
