# The virtual sled

One running sled without any hardware. The dock's circuit, its firmware, the radios, the Linux computer and the programs on the Mac run together
in real time, in an invented radio world with aircraft, sensors, a walkie-talkie, networks and mesh nodes. Everything ends in the real
[timeline](../timeline/README.md).

```bash
python -m emulator.linuxbox build     # once, about 6 minutes: installs the sled's Linux computer
python -m emulator                    # control page on http://127.0.0.1:8440, the sled's app on http://127.0.0.1:8433
python -m emulator --no-linux         # starts at once, but without bearings and Wi-Fi
```

On the control page you plug chargers in and out, throw the radio silence switch, stop a blower, cover the heading antenna or make the
firmware hang, and see what each of these does to the boards and to the log.

It needs Linux (tried on Ubuntu 24.04 with 4 cores; it uses about 2.5 of them), not macOS:

```bash
apt install gcc make gcc-arm-none-eabi qemu-system-arm qemu-efi-aarch64 genisoimage openssh-client hackrf airspyhf rtl-433 dump1090-mutability multimon-ng libusb-1.0-0-dev
pip install numpy unicorn pyelftools meshtastic
```

## What is real, what is a model

| Part | In the virtual sled |
|---|---|
| Dock firmware | **Real code**: `firmware/dock`, the same binary that would go into the STM32G0B1, on an emulated Cortex-M0+ |
| Dock circuit | Model, built from the netlist of the [circuit diagram](../hardware/dock/README.md): every pin, gate, comparator and switch is looked up there. When a charger is pulled it is computed every 2 µs |
| USB PD controllers, fan chip, port expanders | Models of their registers from the data sheets. Addresses and pins are those of the hub board's and the front end's [diagrams](../hardware/boards/README.md) |
| All eight boards as one circuit | [`whole.py`](whole.py) joins the netlists of the eight diagrams through the 170 contacts of their cables and works out what is on, off or shorted in 18 cases: `python -m emulator.whole`. `python -m emulator.test_whole` plants 14 faults |
| Mac, charger | Models: contracts, delays, how the port turns round |
| Heat | Model, a few numbers from the [heat simulation](../sim/README.md) |
| HackRF, Airspy HF+, KrakenSDR | Models at the USB plug: their requests, registers, sample formats, noise and clipping |
| `hackrf_transfer`, `airspyhf_rx`, librtlsdr, dump1090, rtl_433, multimon-ng | **Real programs**, unchanged. On this computer a stand-in for libusb hands them the emulated devices |
| Linux computer | **Real Ubuntu** for ARM in QEMU. It is not a Raspberry Pi 5: same processor core, different surroundings, and several times slower |
| KrakenSDR on Linux | **Real Linux USB**: five receivers on an emulated USB controller. The direction finder is a [stand-in](linux/doa.py) for krakensdr_doa with the same steps and output, because the real one is too slow on an emulated processor. The real one is tested on emulated receivers by itself: [`software/linux/test_direction_finder.py`](../software/linux/test_direction_finder.py) |
| Heading | Model of the UM982's messages into **real** `scripts/heading_bridge.py` and **real** gpsd |
| Wi-Fi | Beacons over Linux's own simulated radios into **real** tcpdump. The driver of the sled's card (mt76) does not run, and the signal strength is not the world's |
| LTE modem, LoRa node | Models of their serial ports. The LoRa side is read by the **real** Meshtastic library and `timeline/mesh_bridge.py` |
| Sub-GHz and tag board | Model of the Flipper Zero's command line. The board is the sled's own; whether the Flipper's firmware runs on it is untried |
| Bluetooth sniffer, Proxmark3 | Stand-ins that write what tshark and `pm3` write |
| Timeline, `radios/`, [the app](../app/README.md) | **Real code**. Its direction finder cannot be tuned here |

## What only hardware can show

Whether the circuit works as drawn: the converters' stability and ringing, and what one broken part does, are calculated beside the [diagram](../hardware/dock/README.md), their noise is not. Whether the PD controllers can be set up
[this way](../hardware/dock/pd_settings.md). Whether a Mac behaves like the model when the charger goes, and delivers 15 W from both ports. The USB hubs, and the role swap that keeps the Mac the USB host while the sled charges it.
Whether a CM5 can keep up with krakensdr_doa. The macOS drivers. Reception with real antennas next to a real computer. Heat.

## The test

[`sim/s11_emulator.py`](../sim/s11_emulator.py) runs the sled for five minutes, pulls the charger, uses the silence switch, covers the heading antenna and hangs
the firmware, then compares the log with what was really sent. Results are in the [summary](../sim/results/summary.md).
`python -m emulator.test_firmware` compares the firmware's logic with `scripts/dock_logic.py` on 160 random days, and runs the built firmware against `radios/dock.py`: every wish for boards must arrive, and the Linux computer must get its 30 s to shut down and then go off.
It also breaks things on the emulated dock, and the Mac must come through each time:

- each of the four MOSFET barriers between 48 V and the Mac, one after the other (and two at once, to see that the test notices)
- a first barrier that burnt through unseen: the firmware has to find it before it lets a charger in
- a burnt MOSFET in the gate that feeds the Mac: the Mac must get nothing through it
- a PD controller that sets a wrong voltage step
- a firmware that always asks for full voltage, with chargers of 65 to 240 W
- a Mac that never agrees to be the USB host
- a firmware that hangs: the watchdog restarts it, and the Linux computer must not lose its power meanwhile
- a dip of the 5 V far shorter than the firmware's tick, and a board that is too hot

## Files

| | |
|---|---|
| `mcu.py` | The microcontroller. Anything the firmware uses that is not modelled stops the run instead of being ignored |
| `circuit.py` | The dock and the hub board around it |
| `world.py` | What is in the air, and its waveforms |
| `usb/` | The radios, the libusb stand-in, and their plug into QEMU |
| `modules.py` | Serial modules: modem, LoRa node, sub-GHz board, heading unit |
| `linuxbox.py`, `linux/` | The Linux computer and what runs on it |
| `sled.py` | The cables between all of these |
