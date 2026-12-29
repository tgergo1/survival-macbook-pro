# Simulations

Runs the whole sled on paper: power, USB, antennas, interference, receivers with their real decoders, dock control logic, heat, frost, strength, the RFID coils and the antenna cover. Every script reads the design from [`scripts/sled_config.py`](../scripts/sled_config.py), so a changed dimension or load shows up here too.

**Results: [`results/summary.md`](results/summary.md)**, with one plot per topic beside it.

```bash
apt install ngspice calculix-ccx rtl-433 dump1090-mutability multimon-ng gpsd-clients tshark make gcc-arm-none-eabi
pip install -r sim/requirements.txt
python sim/run_all.py          # about two minutes on four cores; "s04 s07" runs only those
```

| Script | Question | How |
|---|---|---|
| `s01_power.py` | Does every board get its voltage, on every charger, in a burst, when the plug is pulled? | ngspice, switching and averaged circuits built from `FFC_ROUTES` |
| `s02_usb.py` | Does 480 Mbit/s survive the flat flex, and does each radio get its data rate? | 2-D field solution, line model with an eye diagram, packet scheduler |
| `s03_antennas.py` | What do the bought antennas deliver in the cover, and how strongly do they couple? | Data-sheet efficiencies, NEC2 with the antenna board and a wire-grid Mac |
| `s04_interference.py` | Which transmitter can harm which receiver, and does the HackRF's guard stop it? What does its amplifier gain? | s03 couplings, measured pigtail lengths, s01 ripple |
| `s05_receivers.py` | Do signals decode? | Synthetic signals into dump1090, rtl_433, multimon-ng and gpsdecode; own chains for direction finding, GPS and LoRa |
| `s06_software.py` | Does the dock's logic keep every limit when things go wrong? What runs on macOS? | `scripts/dock_logic.py` against hundreds of random fault runs, with pulled chargers, weak ports and the radio silence switch |
| `s07_thermal.py` | How hot does each part get? | 3-layer finite-volume model with the three blowers' data-sheet curves |
| `s08_mechanics.py` | Does it bend, break or shake? | CalculiX shells, hand formulas |
| `s09_rfid.py` | What does the aluminium do to the RFID coils? | Eddy-current panels with ferrite tiles |
| `s10_timeline.py` | Does the [shared timeline](../timeline/README.md) put every radio's reports at the right time and place? | A simulated week with wrong clocks, stalls and damaged lines, compared with what really happened; real decoders and tshark |
| `s11_emulator.py` | Does the whole sled work together, hardware and software? Not part of a plain run: `python sim/run_all.py s11` | The [virtual sled](../emulator/README.md) for five minutes with faults, its log compared with what was sent |
| `s12_cover.py` | How good are bearings from whips beside a laptop, what does the YouLoop hear, how long does the battery last, what does the cover weigh? | NEC2 responses into `scripts/cover_bearing.py`, hand formulas |
| `s13_climate.py` | What happens in frost, in a hot car, at 3000 m, with a dead blower, and in the damp? | The heat model of s07 at other temperatures, the temperature range of every part, distances between 48 V and its neighbours |
| `s14_first_power.py` | Which of the 20 checks for the first boards pass on the virtual boards, and which can only be told on a bench? | All eight boards joined into one circuit (`emulator/whole.py`), the running dock with its real firmware, the circuit simulations beside the diagrams |
| `verify.py` | Can the solvers be trusted? | 13 textbook problems with known answers |

`whips.py` holds the cover's whips and the antenna board they stand on, used by s03 and s12. `params.py` holds every number that is not part of the design, each marked D (datasheet), S (standard), T (typical for that kind of part) or A (assumption).

## What this does not show

- Nothing here was measured. `verify.py` shows that the solvers are right, not that the inputs are.
- No engineer has reviewed the dock board's [circuit diagram](../hardware/dock/README.md). The riskiest parts of it have programs of their own beside the diagram, which read their values from it: `gate_step.py`, `converters.py` and `ringing.py` for the power, `limiter.py`, `crosstalk.py` and `coil_tuning.py` in [`hardware/boards`](../hardware/boards/README.md) for the radios. `scripts/dock_logic.py` has never run on hardware.
- Whether both left Mac ports give 15 W at once is not known. s01 and s06 assume it, and also run the case where they do not.
- `scripts/heading_bridge.py` is tested with real gpsd but with made-up receiver messages.
- The HackRF front end and guard are calculated from data-sheet figures. How well its switches isolate without power is not published and has to be measured.
- The stick-on antennas are plain dipoles of the same length in the coupling sums, with the efficiency from their data sheets. The slots in the antenna board and the effect of the cover's glass fibre and foam are left out.
- Not simulated: radiated noise from USB and the converters, the Wi-Fi and BLE protocols, the firmware inside the Flipper Zero, Proxmark3, HackRF and modem, 5 GHz Wi-Fi patterns.
