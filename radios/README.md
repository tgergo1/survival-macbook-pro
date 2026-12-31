# Programs between the radios and the timeline

The emulator showed that these were missing. They are meant for the real sled too, and have only run on the virtual one.

- `dock.py` talks to the dock: which boards should run, and when the modem may transmit. Between its windows the modem is in flight mode, so that it does not deafen the HackRF. With `--modem-for` it also makes a second port, on which the timeline asks the same modem for position and cells.
- `lid.py` sends the angle of the MacBook's lid to the direction finder, whose table of bearings depends on it.
- `hackrf_share.py` lets one HackRF hear aircraft and 433 MHz sensors in turns. dump1090 cannot open a HackRF by itself.
- `fm_audio.py` is the FM receiver between the Airspy HF+ and multimon-ng, for APRS.
- `spectrum.py` turns the samples of the HackRF, the Airspy HF+ and the KrakenSDR into the picture that [the app](../app/README.md) draws.
