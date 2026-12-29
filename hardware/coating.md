# Conformal coating

A cold sled that comes into a warm room is wet for some minutes, on both sides of every board. The MacBook Pro itself is not
made for dew, but the sled is what stands between a 48 V charger and the Mac, so its boards get a coating.

**Order:** all eight boards with conformal coating by the assembly house, acrylic (IPC-CC-830 type AR), 50 to 200 µm on both
faces. Acrylic comes off with solvent, so a board can still be repaired. JLCPCB does it with its Standard assembly and wants the bare
places marked in a picture, each at least 17 x 17 mm (jlcpcb.com/help/article/conformal-coating-spray-service). A can of the
same kind for repairs and for the boards that are coated later is in the shopping list (Electrolube HPA200H); it glows under UV light, which shows gaps.

**Why the dock cannot do without:** up to 48 V stand between neighbouring pins of the converters (LM5177, 0.5 mm pitch) and the
gates' controllers (LTC4364, 0.5 mm pitch). IPC-2221B asks for 0.4 mm between bare pins at 31 to 50 V, and for 0.13 mm between
coated ones. The pins have 0.20 mm. Copper under solder mask has 0.14 mm or more and meets the standard either way.

## Must stay bare

| Board | Bare |
|---|---|
| all | flat cable sockets, coax sockets, pads for programming. **The rim that lies on the aluminium (1.2 mm wide, on the face in the pocket) and the rings round the screw holes (both faces): bare gold.** Through them the pocket becomes the board's shield and ground. A coating there would cut that off |
| Dock | the left edge with J1, J2, J3 (USB-C), SW1 (radio silence), J4 to J7 along the front, J8. Under heat putty the coating stays: it is thin against the putty's 0.5 mm |
| USB hub, modem, LoRa and Linux carrier | the edges with their sockets; on the modem also J2 (SIM), on the Linux carrier J2 and J3 (Compute Module) |
| Flipper Zero | J2, J4 (microSD), T1 and the filters FL1 to FL3 |
| HackRF front end | the whole board, with its two spring contacts. Its lines are 50 ohm by the air above them, and a coating of εr 3 would change them where nobody can measure it afterwards. It carries 5 V at most |
| RFID coils | both boards until the coils are tuned. Then coat them with the can: with dew on them the coils would drift |

The bought boards (KrakenSDR, HackRF One, Airspy HF+ Discovery, Proxmark3 RDV4, Wi-Fi, Compute Module 5) are not made for dew
and are left as they are. Raspberry Pi says of its module: do not expose it to water or moisture.

The aluminium under the rims stays conductive too: the base plate gets a chromate conversion finish, never plain anodising. Check with an ohmmeter from each board's ground to the plate: below 0.05 ohm.

## How to use the sled in the cold and the damp

- Bring it in, leave it closed in its bag for an hour, then open it. Do not switch it on wet.
- Below 0 °C most of the bought radios wait. The dock starts what can stand the cold, the plate warms up, and the rest joins in by
  itself; the blowers stand still until the plate has 15 °C. `sim/s13_climate.py` has the times.
- The Mac's own range, 10 to 35 °C at work and -25 to 45 °C in the bag, is narrower than that of our boards.
