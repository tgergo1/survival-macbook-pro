# The app: everything on one screen

One page in your browser shows what every radio of the sled hears while it happens, and plays back what it heard before.

![The app on the virtual sled](../renders/app_live.png)

```bash
sled app                                # on the Mac, after `sled start`
python -m emulator                      # on Linux, with the virtual sled instead of radios: http://127.0.0.1:8433
python -m app --db timeline.db          # only looks at a log: map and replay, no controls
```

In Safari, *File, Add to Dock* gives it a window and an icon of its own.

| Part | What it does |
|---|---|
| **Spectrum** | The bands that the HackRF, the Airspy HF+ and the KrakenSDR listen to: the level now, and a waterfall of the last two minutes. The thing you picked is marked in it. Click a band to enlarge it |
| **Map** | Aircraft, stations and mesh nodes where they say they are, bearings, what was heard from where, and the sled's way. No map pictures are loaded, so no server learns where you are |
| **Alerts** | What the sled's programs already find out: a thing that travels with you, things that came back, power, heat, a radio that stopped, no position, no bearings and why. It does not judge signals by itself |
| **Radios** | Every radio with its state. Switch what is listened to, divide the HackRF's time, tune the APRS receiver and the direction finder, keep the modem silent, cut the power of single boards |
| **Heard** | Everything heard, by kind, name or identity. Pick one for its details, or mark it as yours |
| **Strip** | What was heard when. Click in it, or choose a session, and the whole screen goes back to that moment and plays on, at up to 300 times the speed. Live brings you back |

Keys: space pauses, L goes live, Escape lets go of what is picked. On the strip and the map the arrow keys work too.

## Good to know

- **A control acts at once and on its radio only.** The other radios go on listening. What you set stays after a restart (`~/.sled/app.json`) and goes before `sled.toml`, until you press *Back to the settings file*. The power switches and the modem's silence last until the sled's programs restart.
- **The direction finder's list** has the three frequencies for which the antenna cover has a bearing table. With another array, tune it on its own page, http://sled-linux.local:8080.
- **Decibels are below each receiver's own full scale**, not dBm.
- **The replay needs its own file.** `replay.db` beside the log holds one line of spectrum per band every 5 s, the state of the hardware and the alerts. It is deleted after `keep_days` like the log, and never grows over 1 GB. That is about two weeks of all receivers without a pause. `timeline forget` deletes there too.
- **Only this computer can open it**, and other web pages cannot send it anything. Another program running under your name can.

## What was tested

`python -m unittest app.test_app` (30 s) checks the alerts, the record, the controls and who may talk to the program. On the virtual sled, with its Linux computer, all four bands, the map, the alerts, the switches and the replay ran in a real browser. The spectrum and the tuning of the direction finder were also tried with KrakenRF's own programs on five emulated receivers. No real radio has fed it yet, and it has not run on the Mac.

## Files

`live.py` gathers what is shown live and passes your wishes on · `scene.py` what it asks the log · `replay.py` what it records itself · `alerts.py` which facts become an alert · `__main__.py` the web server · `page.html`, `style.css`, `app.js` the screen · [`radios/spectrum.py`](../radios/spectrum.py) the picture of a band
