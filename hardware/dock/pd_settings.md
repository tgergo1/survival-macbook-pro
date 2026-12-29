# Settings of the three USB PD controllers

Each TPS26750 reads its settings at start from its own small memory (24LC512). TI's Application Customization Tool makes the memory's content;
this page says what to enter. Register and event names are those of TI's
[technical reference manual SLVUCR7](https://www.ti.com/lit/ug/slvucr7/slvucr7.pdf). **Not tried on a chip yet:** TI's evaluation board TPS26750EVM can run the
middle column against a real Mac before any board is ordered.

| | Charger, U2 (memory U3) | Mac's charging port, U6 (memory U7) | Mac's data port, U12 (memory U13) |
|---|---|---|---|
| I2C address, set by straps | 0x20 | 0x21 | 0x23 |
| PORT_CONFIG, state machine | sink only | both ways, Try.SRC | sink only |
| PORT_CONFIG, "VBUS OVP usage" | 111 % (default) | 111 % (default) | 111 % (default) |
| TX_SOURCE_CAPS | none | 5 V 3 A only, through PP5V. The firmware adds the rest when a charger is there | none |
| TX_SINK_CAPS | 5, 9, 15 V 3 A; 20 V 5 A; extended: 28, 36, 48 V 5 A | 5 V 3 A | 5 V 3 A |
| AUTO_NEGOTIATE_SINK, highest voltage | 48 V, higher voltage preferred, no PPS, no AVS | 5 V | 5 V |
| PORT_CONTROL, USB role | no USB on this port | start and accept swap to UFP (the Mac is the host); refuse swap to DFP | accept swap to UFP; refuse swap to DFP |
| PORT_CONTROL, power role | no swaps | start and accept swap to source, accept swap to sink | no swaps |
| GPIO0, drives EPR_EN | event 92, VBUS_SENSE_DIVIDER | event 92 | event 92 (stays low at 5 V) |
| GPIO1, from the port protector's FLT | event 33, Fault_Input_Event_Port1 | event 33 | event 33 |
| GPIO2, GPIO3, GPIO6 | not used, tied to ground: leave as inputs | events 8, 9, 10: SourcePDO2, 3 and 4 Contract_Port1 | not used, tied to ground: leave as inputs |
| All other GPIO | not used, tied to ground: leave as inputs | the same | the same |

## The order of the offers matters

Events 8, 9 and 10 name a *place* in the list of offers, not a voltage. The circuit on sheet 9 limits the Mac's port to 10.2, 16.5 and 21.8 V by them. So
9 V must always be second, 15 V third and 20 V fourth, and 28 V the first of the extended range. The firmware keeps these places
(`offer_to_mac` in [`main.c`](../../firmware/dock/main.c)). A test in the [emulator](../../emulator/README.md) plugs in chargers of 65, 100 and 240 W and compares the voltage at the
Mac with the contract. It found a first version that put 20 V in the second place: harmless, but the Mac would have been held at 10 V.

## What a wrong setting can do

- **Empty memory:** the controller's outputs stay without a level, resistors pull them low, and the Mac's port cannot go above 5.9 V.
- **Wrong events:** the port is limited to a wrong step. The microcontroller reads all four outputs back and compares them with the contract. A step too high for a second takes the Mac's supply away;
  until then the converter still follows the contract, and the controller's own overvoltage limit stands behind it. A step too low gives the Mac 5 V. The dock's status line then says so (`gate_fault` 16 or 32).
- **Overwritten later:** not possible by accident. ROM_LOCK holds all three memories write protected unless the microcontroller pulls it low, and the firmware never does.

## Getting the settings onto the board

In the tool choose Export, "Generate full flash binary", once per column. Have the three memories programmed before they are soldered (the assembly house can do it),
or write them with a clip-on programmer. Then read them back and compare.
