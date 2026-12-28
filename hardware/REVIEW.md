# Review of the eight circuit boards against the data sheets

26 December 2026. Every chip's pins, supply limits, strap resistors and typical circuit were compared with its maker's data sheet, and pin numbers also with
KiCad's library where it has the part. Done by Claude, not by an electronics engineer. Nothing has been built or measured.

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
- Converter compensation was recalculated by hand from TI's example: about 6 kHz for the 5 V converter, 5 to 13 kHz for the Mac's. Plausible; TI's calculator should confirm it.

## Still open

For the engineer, in order of risk: [`review_pack/questions.py`](review_pack/questions.py).

1. **TA1090EC:** settled. Its data sheet, revision 3.0, names B as input, E as output and the others as ground, as drawn.
2. **HackRF below about 80 MHz:** the front end's amplifier needs a 47 nH coil to ground at its input, also when bypassed. Calculated reception loss: 1.4 dB at 100 MHz, 9 dB at 60 MHz, 26 dB at 30 MHz. The Airspy covers those bands. Transmitting loses 2 dB at 60 MHz, because of the series capacitors.
3. **Power gates while the charger steps up:** settled by calculation. The MOSFET at the charger is now an ISC035N10NM5LF2, made for linear use; it has five times the needed power in hand when hot. Measure it on the first board.
4. **2G calls:** with the lower supply the modem would see 4.74 V in a 2G burst (goal 4.75 V). The dock locks it to LTE, so this does not happen in normal use.
5. **Start-up of the hubs:** settled. A reset chip (TLV803S) on the hub and modem boards, as Microchip advises.
6. The dock now has a [board layout](dock/LAYOUT.md), and its parts are in the 3D model. So have the [other seven boards](boards/LAYOUT.md).
7. **Surge diodes:** settled. A TVS5200 at each USB-C socket.
8. **The USB hub's load switches:** settled. Each has its own current limit (TPS2553, TPS25221).
9. **Voltage to the Mac:** a clamp in two steps (about 23 V, and 30 V only with an extended contract) no longer lets 28 V through to a Mac that agreed 20 V. 20 V at a 5 V contract are still possible if the firmware fails.
10. **HackRF guard:** the ADL5904 differs by 2.5 dB from one to the next. Its threshold is now 49 mV: trips at about -10 dBm, at worst -7 dBm.
11. The PD controllers' settings, the coils' tuning and the guard's trip level still need real hardware.
