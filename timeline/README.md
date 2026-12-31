# One timeline for all radios

Nine radio programs, each with its own window, format and clock, write into one log. Every report gets a time, a margin of error and the sled's position. You can then search the log, look at it on a map, or ask two questions:

- **What appeared here more than once?** `python -m timeline repeats`
- **What travels with me?** `python -m timeline follows`. This finds a hidden tracking tag, for example.

![Time and position errors in the simulated week](../sim/results/timeline.png)

> **Status: tested on simulated signals only.** Nothing in the sled has been built, so no real radio has fed this yet. [What was tested](#what-was-tested) says how far that goes.

## Use

It needs Python 3.11 or later and nothing else, on the Mac or on Linux. Run it from the top of this repository.

```bash
cp timeline/timeline.example.toml timeline.toml     # then fill in the port names
python -m timeline run                              # collects until Ctrl-C
python -m timeline serve                            # map and timeline at http://127.0.0.1:8433/. Live, with everything else: the app, see app/README.md
python -m timeline search VAN                       # by name, identity or kind (ble, wifi, aircraft, ...)
python -m timeline repeats --days 7                 # near the sled's last position, or --near 47.5,19.05
python -m timeline follows
python -m timeline mine ble:c0:11:22:33:44:55 --label "my watch"      # leave it out of both questions
python -m timeline import walk.pcap --as pcap       # a recording whose reports carry their own time
python -m timeline page -o week.html                # the map as one file
```

## What each radio adds

| Radio | Through | Logged |
|---|---|---|
| HackRF | dump1090, port 30003 | Aircraft: address, callsign, position, altitude |
| Any receiver rtl_433 can open | rtl_433, JSON | Sensors: weather, tyres and so on |
| KrakenSDR | krakensdr_doa, "Kraken App" format | Bearings, turned to true north if it knows its heading |
| Airspy HF+ | multimon-ng | APRS stations and their positions |
| LTE + GNSS modem | AT commands | The sled's position, exact time, serving and neighbour cells |
| Wi-Fi adapter | tcpdump, monitor mode | Networks, from the beacons of access points |
| BLE sniffer | tshark with Nordic's plug-in | Devices that advertise |
| LoRa node | `mesh_bridge.py` | Meshtastic nodes and their positions |
| Flipper Zero | `subghz rx` | That a remote control was used, and its type |
| Proxmark3 | `hf search` | Tags held to it |

The radio programs can run on another machine, such as a Linux computer in the sled, if their output reaches this one over a network port. The log does not care where a report comes from, or how wrong the clock there is.

## How the times are made to agree

1. The collector notes the arrival of each report on a clock that nobody can set: seconds since the computer started.
2. A report can arrive late but never early. The least delayed reports of the last few minutes therefore show how far off a program's clock is. This also catches a clock that somebody sets in between.
3. The GPS fix carries exact time, and by the same rule ties the first clock to it. This works offline, and also corrects reports from before the first fix.

Without GPS the computer's own clock counts, and the stated error is at least 2 s. Programs that give no usable time (dump1090, multimon-ng, Meshtastic, Flipper Zero, Proxmark3, the modem's cell reports) are timed by arrival. If USB stalls for 30 s, those reports are 30 s late, and the log cannot know it.

The sled's position comes from the fixes before and after. Without reception the margin grows, and past 2 km of doubt the position is left empty.

## What it leaves out on purpose

- Phones' Wi-Fi searches, the text of messages, and the codes of remote controls and keys are never stored.
- Phones change their Bluetooth address every few minutes. Those addresses are logged but never count as "seen again", and the program does not try to link them.
- The log and the pages it writes can be read only by your user account. The web page answers only to this computer and loads no map tiles, so no map server learns where you were.
- Reports older than `keep_days` (30 in the example) are deleted. `forget` deletes one thing, or everything older than some days, also from what the app recorded. While `run` collects, a change of the settings file starts only the sources again that it concerns.

A log of devices around you is personal data in many countries, and rules on receiving differ too. It is meant for your own safety and equipment.

## What was tested

`python -m unittest timeline.test_timeline` (8 s) checks each parser on documented examples and 4000 damaged inputs, the clock rules, deletion, and the collector with real processes, network ports and a serial port. [`sim/s10_timeline.py`](../sim/s10_timeline.py) (about a minute) replays a simulated week of 350,000 reports with clocks up to an hour wrong, and compares the log with what happened. The numbers are in [`sim/results/summary.md`](../sim/results/summary.md).

rtl_433, multimon-ng and dump1090 ran for real on simulated signals, and tshark read the same Wi-Fi and Bluetooth frames as this program's parsers. The KrakenSDR, modem, Meshtastic, Flipper Zero and Proxmark3 formats were taken from their source code or manuals, and have not been compared with a real device.

## Files

`adapters.py` one parser per radio · `clock.py` the clock rules · `store.py` the log and the two questions · `collect.py` runs the radio programs · `view.py`, `page.html` the map · `mesh_bridge.py` needs `pip install meshtastic`
