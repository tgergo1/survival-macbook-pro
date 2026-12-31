# Installing and running the sled's software

One command on the Mac, `sled`, finds what is plugged in and runs the right programs for it. The computer inside the sled does the direction finding and the Wi-Fi capture, and starts by itself with the sled.

| Where | What runs | Installed by |
|---|---|---|
| Mac | The dock's program (with the modem's transmit lock), the [timeline](../timeline/README.md) with its map, one program per radio, [the app](../app/README.md) that shows it all, the lid angle | `software/mac/install.sh` |
| Linux computer (Raspberry Pi CM5) | KrakenRF's receiver chain and direction finder, gpsd with the true heading, Wi-Fi capture | `sled linux` |

## The Mac

You need an Apple silicon Mac, [Homebrew](https://brew.sh), and this repository outside Documents, Desktop and Downloads (macOS keeps background programs out of those).

```
bash software/mac/install.sh            # add --bench for the tools to build and repair the sled
sled doctor                             # checks everything and lists the devices
sled start                              # runs in the background, now and after every login
```

Everything goes into Homebrew, `~/.sled` and Nordic's own folder `~/.nrfutil`. Programs that you already have from Homebrew are not upgraded for the sled, but Homebrew may renew libraries that they share with the new ones, and then also the programs that need them. To see what it would do first: `brew install --dry-run airspyhf dump1090-fa hackrf rtl_433 wireshark`. 

| Command | |
|---|---|
| `sled app` | Opens [the app](../app/README.md): spectrum, map, alerts, controls and replay on one screen, http://127.0.0.1:8433 |
| `sled status` | What runs, what is connected, power, bearings, what was heard |
| `sled silent on` | Keeps the modem in flight mode. `off` gives it its short windows back |
| `sled stop` | Stops everything. The modem goes to flight mode first |

Settings are in `~/.sled/sled.toml`: the APRS frequency, how long reports are kept, how the HackRF divides its time, and which sources stay off. The Proxmark3 is off at first, because it would transmit its field all the time. Changes count within seconds. What you set in the app goes before this file, until you press *Back to the settings file* there.

macOS asks once whether Python may reach devices on the local network. Say yes: the Linux computer is one. If you missed it, turn it on in System Settings, Privacy & Security, Local Network.

### Removing it

```
sled stop
brew uninstall $(cat ~/.sled/homebrew-added)    # only what the installer added. Homebrew refuses if something else needs it by now
rm /opt/homebrew/bin/sled
rm -r ~/.sled                                   # with your settings, the key for the Linux computer and the log of everything heard (timeline.db, replay.db)
```

If you do not use Nordic's `nrfutil` for anything else, also delete `~/.nrfutil` and the `nrf*` files in `~/.local/lib/wireshark/extcap`. To install again, run `software/mac/install.sh` as above. It makes a new key, so the Linux computer then needs the new one: repeat its steps from the start, or keep `~/.sled/ssh_key` and `~/.sled/ssh_key.pub` and put them back first.

## The Linux computer

Once, before the sled is closed:

1. Bridge the two nRPIBOOT pads (J4) on its carrier board, connect its USB to the Mac and run `sudo rpiboot`. Its storage appears as a disk.
2. Write **Raspberry Pi OS Lite (64-bit)** to that disk with Raspberry Pi Imager (`install.sh --bench` has it). Choose no customisation.
3. Run `sled linux-card`. It puts in your key and switches on the network over the USB cable.
4. Eject the disk, remove the bridge, and power it again. The first start takes some minutes.
5. Run `sled linux`. It installs everything: some hundred megabytes of downloads, then compiling. The Linux computer needs no internet of its own, because its downloads go through the Mac. If the last lines say `RESTART NEEDED`, run `ssh -F ~/.sled/ssh_config sled-linux sudo reboot`.

After a change in this repository run `sled linux` again. It keeps your settings, which are in `/etc/sled.conf` there.

- **Direction finder:** its web page is http://sled-linux.local:8080. Set the frequency there or in the app.
- **Bearings need the lid angle.** The antenna cover changes the angles by 17 to 59 degrees, so the sled uses the cover's own table, and that depends on how far the lid is open. The Mac sends the angle every second. Without it, while the five receivers are still being aligned, away from 434, 868 and 1090 MHz (2 %), or with the lid outside the table's 100 to 114 degrees, there is no bearing rather than a wrong one. `sled status` says why.
- **With five antennas in a free circle** instead of the cover, set `ARRAY=ideal`.

## Firmware of each board

| Board | What to do |
|---|---|
| Dock | `make -C firmware/dock`, then `arm-none-eabi-objcopy -O binary firmware/dock/build/dock.elf dock.bin` and `st-flash --reset write dock.bin 0x08000000` with an ST-LINK on the pads J8 |
| HackRF Pro | `hackrf_info` shows its version. It should be that of Homebrew's `hackrf`; [how to update](https://hackrf.readthedocs.io/en/latest/updating_firmware.html) |
| KrakenSDR, Airspy HF+, Wi-Fi card | Nothing. The Linux computer loads the Wi-Fi card's firmware itself |
| LTE modem | `sled stop`, `sled setup modem`. It switches its data connection to the kind that macOS has a driver for |
| LoRa node (RAK4631) | Press reset twice and copy the [Meshtastic](https://github.com/meshtastic/firmware/releases) file `firmware-rak4631-….uf2` onto the disk that appears. Then `sled setup mesh EU_868`, with your region. It also sets the node to pass on nothing |
| Bluetooth sniffer | The nRF52840 Dongle needs [Nordic's sniffer firmware](https://academy.nordicsemi.com/courses/bluetooth-low-energy-fundamentals/lessons/lesson-6-bluetooth-le-sniffer/topic/nrf-sniffer-for-bluetooth-le/); the Mac installer has fetched it |
| Proxmark3 | `pm3-flash-all`, so that it matches the program from `install.sh --bench` |
| True-heading unit (UM982) | `sled setup heading`, after `sled linux`. If its first antenna does not point along the sled's right edge, set the difference as `OFFSET` in `/etc/sled.conf` |
| Flipper Zero's radio board | Open. It needs its own build of the Flipper firmware, which does not exist yet |

## What was tested, and what only the real sled can show

| Part | Tested how |
|---|---|
| Direction finder | KrakenRF's own, unchanged programs on five emulated receivers, through their real calibration: bearings right to 4 degrees in four directions, and none without the lid angle. `software/linux/test_direction_finder.py` |
| Linux installer | On a virtual ARM computer with Ubuntu 24.04. **Not** on Raspberry Pi OS, and the Pi's own settings (heading unit's port, power-off wire, 1.5 GHz limit, USB network) not at all |
| Wi-Fi capture | On Linux's simulated radios. Not with the MT7612U |
| `sled` command | From plugging in to stopping, with the emulator's modem, dock and Flipper Zero, including a crash. `python -m unittest software.mac.test_sled radios.test_radios` |
| Homebrew's dump1090-fa | On the emulated HackRF: aircraft arrive in the timeline |
| Mac installer | On a 16-inch MacBook Pro with macOS 27.2 and nothing plugged in: installs, starts, stops, leaves nothing running. The lid angle sensor answers (124 degrees with the lid open) and a synthetic aircraft signal is decoded. Reading real USB devices is untested |

Open until there is hardware: whether the direction finder keeps up at the Linux computer's 5 W, the modem's data connection on macOS, and the Bluetooth sniffer's plug-in with the real dongle.
