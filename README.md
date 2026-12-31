# Survival MacBook Pro: caseless OSINT sled

A ~12 mm machined-aluminium sled that sits under a 16" MacBook Pro and holds a full RF/SIGINT kit as **bare boards, chips facing down into shielded pockets and onto heat-piped pedestals**: KrakenSDR, HackRF, Airspy HF+, Flipper Zero, Proxmark3, an LTE + GNSS modem, Wi-Fi, BLE and LoRa, plus **a built-in Linux computer** for the software that macOS cannot run. **Every antenna travels with it, and every one is a product you can buy**: they live in a flat [antenna cover](#the-antenna-cover) that lies on the closed lid and turns over behind the screen for use. And **one USB-C charger cable powers and charges everything**. Without a charger, both left Mac ports feed the sled, enough for direction finding. A **radio silence switch** cuts every transmitter by wire. The Mac is bolted to the sled through four of its own bottom-case screw holes, using stud screws that replace the stock screws without going any deeper into the Mac.

![In use: the antenna cover open behind the screen, its seven whips up](renders/render_antennas.png)

> **Status: concept model.** Nothing here has been built or measured on a bench. Board geometry is real where open-hardware files exist; everything else is modelled from published dimensions or is a sized placeholder (see [Geometry sources](#geometry-sources)). `scripts/check_model.py` checks the geometry (collisions, buried or loose parts, screws, the Mac's fit, every gap and height at its worst-case tolerance, the antenna cover's half turn) and does first-order sums for antenna size, USB power, cooling and the charger budget. `scripts/test_check.py` breaks the model in 104 ways and confirms the check notices each one. None of this proves the electronics work: see [What is calculated, what is estimated](#what-is-calculated-what-is-estimated) and the [simulations](sim/README.md), which check the electronics, radio, software and heat on paper and list what is still open.

**Which Mac.** Drawn for the regular early-2026 16" MacBook Pro (355.7 × 248.1 × 16.8 mm, [Apple](https://support.apple.com/en-us/126319)). The one-cable bridge needs a 16" model from [November 2023 or later](https://support.apple.com/102378), because older ones only take 140 W over MagSafe. The OLED touchscreen model has a different body (355.5 × 244.2 × 16.0 mm, [Apple](https://support.apple.com/en-us/148302)) and does not fit.

---

## Renders

### Travelling: the antenna cover on the closed lid, held by two straps
![Closed for travel](renders/render_cover_closed.png)

### Inside the antenna cover: seven folded whips on SMA jacks, five stick-on antennas, the GPS patch (inner skin and the foam over the board taken off)
![Inside the antenna cover](renders/render_cover_inside.png)

### The Airspy's YouLoop, rolled up under a door in the closed cover (its two boxes are drawn at guessed sizes)
![The YouLoop in its bay](renders/render_cover_loop.png)

### Working: from the front
![MacBook Pro 16 on the sled](renders/render_hero.png)

### Seen from the left: the one charger cable and the rigid bridge to both of the Mac's left Thunderbolt ports
![Left side with the bridge](renders/render_hero_left.png)

### The Mac lifted off: a stud screw in place of a bottom-case screw, the bolt hole in the top plate, the three dock ports, the radio silence switch, a front stop
![Mac lifted off its stud screws](renders/render_insert.png)

### Front stop, rear corner stop, SMA bulkheads and a HackRF mounting screw
| | |
|---|---|
| ![Front stop, front-left jaw and stud screw](renders/render_latch.png) | ![Rear corner stop](renders/render_rear_stop.png) |
| ![SMA bulkheads](renders/render_sma.png) | ![HackRF screw, washer and boss](renders/render_fasteners.png) |

### Inside the hinge: all 14 coax cables pass through the hollow pin into the cover (rail, hinge base and cover drawn see-through)
![Hinge and coax](renders/render_hinge.png)

### From below: four floating stud bolts, the two RFID tubs, the three blower grilles and the feet
![Underside](renders/render_underside.png)

### Every board, chip side up
![All boards with their chips and shield cans](renders/render_boards.png)

### USB wiring: flat-flex runs from the dock and the hub to every board (top plate removed)
![USB flat-flex wiring](renders/render_wiring.png)

### Exploded: base plate with pocket walls and thermal layer, boards with RF pigtails and their screws, top plate and its screws, jaws, front stops and the bridge
![Exploded view](renders/render_exploded.png)

### Top view with the top plate removed
Rear edge (hinge side) is at the top, the SMA bulkheads are on the right and the USB-C ports on the left. The red pigtails are the five phase-matched KrakenSDR cables. The five grey pigtails that end in a column along the right and run out at the rear-right corner go straight to the antenna cover.
![Top-down layout](renders/render_layout.png)

| Position | Board |
|---|---|
| Rear-left, black | KrakenSDR, 5-channel coherent receiver |
| Rear-centre, green | HackRF Pro (real KiCad PCB) |
| Rear-right | Two Delta ND35B00 blowers: one feeds the rear fins, one a small fin block that blows out of the right wall |
| Along the rear edge | Plenum, fin stack and exhaust deflector |
| Middle-left, purple | LTE + GNSS modem (Quectel EG25-G on a carrier board) |
| Middle, between the modem and the Airspy | Sunon EG50040S1 blower; its duct and fins run forward to a slot in the front wall |
| Left, black | Built-in Linux computer (Raspberry Pi Compute Module 5 on a carrier board) |
| Between the Flipper Zero and the Wi-Fi adapter | HackRF front end: filters, amplifier and input guard |
| Middle | USB 2.0 hub for low-rate devices, Airspy HF+ Discovery, Wi-Fi adapter |
| Right column | BLE sniffer (nRF52840), LoRa node |
| Front-left | Dock board: USB 2.0 hub, the single-cable power path (EPR input, a buck-boost converter for the Mac and one for the sled, current-limited inputs from both Mac ports, load switches), with the radio silence switch on a tongue in the front wall |
| Front | Proxmark3 RDV4 (black, over the RF window), board of our own with the Flipper Zero's circuits |

### Cooling: pocket walls, six heat pipes, pedestals, three blowers and three fin blocks
![Thermal layer](renders/render_thermal.png)

The front module close up: the blower, its duct and the fins over the dock's two heat pipes. Beside it, the front left with the boards in: dock board, Linux computer (black) and modem.
| | |
|---|---|
| ![Front cooling module](renders/render_cooling.png) | ![Dock board, Linux computer and modem](renders/render_power.png) |

### Real downloaded assets
On the left is the HackRF Pro PCB from Great Scott Gadgets' KiCad design (the large cut-out in its edge is real). On the right is the official Flipper Zero body model.
![Reference assets](renders/render_reference.png)

---

## Stack-up

| Layer | Thickness | Notes |
|---|---|---|
| MacBook Pro 16" | 16.8 mm | Apple's published 355.7 × 248.1 × 16.8 mm |
| Mac feet + silicone pads | 1.9 + 0.5 mm | The Mac's own feet (measured 1.9 mm) over thin silicone pads leave a 2.6 mm air gap for its intake; the jaw flanges (1.2 mm) and the stud screws sit in this gap |
| Top plate | 1.0 mm | Aluminium with a conductive finish (chromate conversion), grounded, sealed (no openings) |
| Cable zone | 3.1 mm | MHF 4L connectors, two crossing layers of 1.13 mm micro-coax, and two layers of 0.15 mm USB flex bonded under the top plate |
| Boards | 1.6 mm | Chips-down; PCB back at 8.4 mm |
| Pocket zone | 4.3 mm | Shield cans and ICs inside milled pocket walls, on pedestals |
| Base plate | 2.5 mm | 6061 with grooves for flush heat pipes; openings for the Proxmark and Flipper Zero coil tubs |
| Sled feet | 4.1 mm | Intake gap under the blower grilles; the two RFID tubs hang 2.9 mm into it |
| **Sled** | **12.5 mm** (+4.1 mm feet) | |
| **Total with the Mac** | **≈ 36.0 mm** | |
| Antenna cover on the lid | 1.0 + 13.5 mm | Felt pads and panel |
| Cover feet | 2.2 mm | Rubber; on the outside when closed |
| **Total, closed for travel** | **≈ 52.7 mm** | 385 × 279 mm outline with hinge, rail and straps |

Every dimension lives in [`scripts/sled_config.py`](scripts/sled_config.py). Where each one comes from, how far it can be off, and **what still has to be measured on real parts** is in [`docs/fits.md`](docs/fits.md).

## How it fits together

- **Chips-down boards in shielded pockets.** Every board mounts upside down on a milled aluminium wall that runs under its edge. The board's ground plane closes the pocket, so each de-cased radio gets its own shielded compartment. Where the real HackRF has parts at its edge, the wall is notched automatically around them. No two rigid parts sit closer than the sum of their tolerances, unless that pair is meant to be close; the check measures every gap.
- **Pedestals on heat pipes.** Shield cans and hot ICs press onto aluminium pedestals through 0.5 mm of thermal putty. Putty and not cut pads, because chip heights and milling vary: it still fills the gap at 0.25 or 0.85 mm. `build_sled.py` sizes each pedestal from the actual chip depth it measures in the model. The KrakenSDR's five tuner cans share **one isothermal bar**, so all five tuners sit at the same temperature (temperature differences between tuners cause phase drift).
- **Cooling.** Six 5 mm heat pipes in stock lengths of 150 to 300 mm (they are sealed, so they cannot be cut), flattened to 6.9 × 1.7 mm and bent at 15 mm radius (3 × the diameter), lie in grooves milled into the underside of the base plate, flush with it (0.2 mm wider on each side, filled with silver epoxy). From above the pocket walls would be in their way and lead to three fin blocks, each with its own blower. All three blowers run on 5 V with a PWM input, and draw air through grilles in the base plate.

  | Module | Blower | Cools | Air leaves |
  |---|---|---|---|
  | Front | Sunon EG50040S1-CJ60-S9A, 50 × 50 × 5 mm, 3.2 CFM, 125 Pa, 2.25 W | Dock board: both converters, over heat pipes 4 and 5; Linux computer and modem over heat pipe 6 | Slot in the front wall |
  | Rear | Delta ND35B00, 30 × 30 × 4.75 mm, 1.05 CFM, 102 Pa, 0.5 W | KrakenSDR bar, HackRF and Linux computer, over heat pipes 1 to 3 | Rear edge, turned down and away from the Mac |
  | Right | Delta ND35B00 | The right-hand side of the plate | Louvres in the right wall |

  The putty is t-Global TG-N8000 (8 W/mK). The [heat simulation](sim/results/summary.md) gives 48 °C at the hottest spot of the base plate in a 25 °C room with every board on and the Mac charging at 140 W; 60 °C if the front blower fails. **This is the price of the Linux computer:** with everything on, only 69 % of the plausible spread of airflow, contact and Mac temperature stays within the 25 K limit (88 % before it was added), and the worst case is about 30 K. So the dock trades speed for comfort when the plate passes 48 °C: it lowers the Mac's charging to 60 W, then pauses the modem. That brings it back to 88 %, with 27 K at worst. At full speed expect about 40 dBA. The outlet side and height of the blowers are not dimensioned in the data sheets we could read: check them on a sample before milling. The antenna cover's near edge lies 35 mm behind the rear exhaust; whether it sends warm air back under the sled is not simulated.
- **USB wiring.** Every board gets USB 2.0 and 5 V over a two-layer 0.15 mm flex with a solid ground plane, because the data pair would otherwise couple to the top plate it is bonded to. The pair's 0.10 mm traces make 86 Ω (90 Ω ± 15 % is the USB limit); 5 V and ground are poured solid. The number of 5 V contacts follows the load: the KrakenSDR can draw up to 2.2 A, so its cable has 8. No contact carries more than 0.35 A (0.5 A rating, derated), and the lowest calculated voltage is 4.94 V at the LTE modem. A small coil on the hub keeps converter ripple out of the Airspy. The dock feeds the KrakenSDR, the HackRF, the Linux computer and the USB hub directly; the hub feeds everything else. Two USB 2.0 switches hand the KrakenSDR and the Wi-Fi adapter from the Mac to the Linux computer.
- **Every cable is planned end to end.** [`docs/wiring_plan.md`](docs/wiring_plan.md) lists all 42: 13 flexes, 24 coax cables and 5 bundles with 20 loose wires (three blowers, two RFID coils), each with its connectors, stock length, route, bends and pinout. `scripts/wiring.py` writes it from the model's numbers, and the design check fails if a cable has no signal list, a contact count nobody sells, or an end too far from the board's USB socket, or if a coax is not bought long enough.
- **Antennas.** Nothing radiates from inside the shielded sled, so all of them sit in the [antenna cover](#the-antenna-cover), except the two RFID coils.

  The Proxmark3 and Flipper Zero coils are thin antenna boards in polycarbonate tubs that hang through the base plate, so the coil lies **below** the metal with 1 mm of ferrite above it. About 70 % of the open-air field is left, against 55 % with the coil level with the plate.
- **Built-in Linux computer.** A Raspberry Pi Compute Module 5 (55 × 40 mm, the version without Wi-Fi) on a carrier board runs what has no macOS version: the KrakenSDR's direction finding and the MT7612U Wi-Fi driver. The Mac sees it as a network device over USB and opens its web page. Its clock is capped so that it stays near 5 W; it is planned at that figure and has to be measured.
- **HackRF front end.** A 42 × 12 mm board in the HackRF's pigtail filters, amplifies and protects.
  - *Hear further.* A switch (pSemi PE42442) picks a 1090 MHz filter for aircraft, a high-pass that keeps FM and TV out, or a straight path, into a 22 dB amplifier (Mini-Circuits TSS2-53LNB+). The [calculated](sim/results/summary.md) noise figure falls from 14 to 19 dB for a bare HackRF to 7 to 14 dB, which is 1.7 to 2.2 times the free-space range.
  - *Stay safe.* The Flipper Zero, LoRa or the modem in 2G can put more into the HackRF's antenna than the −5 dBm it survives. A limiter (Skyworks SKY16602), a 12 ns power detector (ADL5904) and the switches open the line at −7 dBm or earlier. The dock's logic is the first line of defence: it does not let those three transmit while the HackRF listens.
  - *The price.* The amplifier runs only while the Flipper Zero, LoRa and the modem in 2G may not transmit; the Wi-Fi card does not matter to it. The HackRF's sharing program asks for a filter and the dock's firmware switches it. The filters' transmit way is not used by the firmware, on purpose. Bypassed, the path costs 11 to 13 dB, so the HackRF then hears less than on a plain cable.
- **HackRF Pro.** The model holds the real board, from the [KiCad files](https://github.com/greatscottgadgets/hackrf-pro) Great Scott Gadgets has published. It shares the outline and corner holes of the HackRF One, but its chips, USB socket and shield sit elsewhere, so the pedestals and the shield fence are cut for the Pro and a HackRF One no longer fits this pocket.
- **Radio silence.** A slide switch in the front wall asks no software: its wire switches off the LTE modem, Wi-Fi, LoRa, BLE, Flipper Zero and Proxmark3, and holds the HackRF's hardware transmit lock. The KrakenSDR, Airspy, HackRF, the Linux computer and the USB hub keep listening. With every neighbour silent the HackRF's amplifier may stay on. An LED in the switch's light pipe shows the state. It does not reach the Mac: turn off the Mac's own Wi-Fi and Bluetooth yourself.
- **True heading for direction finding.** A bearing is worth little without knowing where the antenna array points. A 3.5 mm jack in the right wall takes a small optional unit, the only accessory outside the package: a Unicore UM982 receiver with two GNSS antennas 1 m apart, which knows true north to about 0.1° while standing still. The KrakenSDR's software only takes a heading from movement, so [`scripts/heading_bridge.py`](scripts/heading_bridge.py) passes it on, and reports "none" rather than an old value when it is lost. The jack stays reachable through a window in the antenna cover's rail; the unit itself is not drawn. Without it bearings count from the sled's right edge, so you turn them to north with a compass.
- **RF routing.** All RF runs on MHF 4L pigtails (the version made for 1.13 mm coax), either to 9 rear-mount SMA bulkhead jacks on the right edge, where the cover's rail screws on, or straight to the antenna cover. Each pigtail runs along y on an upper layer, makes one 5 mm-radius bend, then runs along x on a lower layer, and finishes with an S-bend down to the jack. The cover's own 5 pigtails make one more bend: after their x run they climb back to the upper layer and run side by side along y, over the right-hand blower, to the rear-wall notch. No two cables share a lane, so every crossing is one cable over another and never through it. Board mounting screws are placed so that no cable runs over a screw head.
- **Phase-matched KrakenSDR.** The KrakenSDR's bulkheads are spaced at the same 27.9 mm pitch as its channels (from KrakenRF's drawing). Because of that, all five Kraken pigtails have exactly the same routed length (348.1 mm in the current model, plug to SMA jack). They are five of the same bought 14 inch cable; the shop does not say how equal those are, so the KrakenSDR's own calibration has to take out the difference.
- **USB with enough bandwidth.** One USB 2.0 bus carries 480 Mbit/s, but the HackRF alone can use about 320 Mbit/s and the KrakenSDR about 200 Mbit/s. They do not fit on one bus, so the bridge brings both of the Mac's left ports to the sled, and each port is a bus of its own:

  | Mac port | Devices |
  |---|---|
  | Charging port (Thunderbolt 4 L1) | HackRF |
  | Data port (Thunderbolt 4 L2) → USB 2.0 hub on the dock (Microchip USB2514B) | KrakenSDR, Linux computer, the dock itself, and the hub board with Airspy HF+, Wi-Fi, LTE modem, Flipper Zero, Proxmark3, BLE sniffer, LoRa node |

  The KrakenSDR and the Wi-Fi adapter can be switched to the Linux computer instead.

  This is plain USB 2.0, which needs no driver. An earlier version had a Thunderbolt controller and two USB controllers on the dock; no shop sells that controller (Intel JHL7440). What has to be tried on a real Mac: it must stay the USB host on the port that charges it (a USB PD data role swap). If it does not, the dock moves the HackRF to the hub on the other port by itself, and the KrakenSDR then has to run on the Linux computer.
- **Power.** One cable from one charger; see [One-cable power](#one-cable-power).
- **One command to install and one to run.** [`software/`](software/README.md) has installers for the Mac and the Linux computer. `sled start` finds what is plugged in, starts the right programs, keeps them running and keeps the modem silent outside its windows.
- **One timeline for all radios.** [`timeline/`](timeline/README.md) collects what every radio program reports into one log with one clock and the sled's position, and shows it on one map. It is tested on a [simulated week](sim/results/summary.md), not on hardware.
- **One screen for everything.** [`app/`](app/README.md) shows the spectrum, the map, alerts and the controls of every radio live, and plays back earlier sessions. It has run on the virtual sled, not yet with real radios.
- **A virtual sled.** [`emulator/`](emulator/README.md) runs the whole thing without hardware: the dock's [firmware](firmware/dock) on an emulated microcontroller wired as in the circuit diagram, the makers' own radio programs on emulated USB radios, the Linux computer, and the timeline at the end. Its README says which parts are real code and which are models.
- **Everything runs headless.** The Flipper Zero and Proxmark run from the Mac: no screens, no batteries.

## The antenna cover

A 356 × 244 × 13.5 mm panel of glass-fibre skins on foam. **Closed**, it lies on the lid on felt pads and protects it, and two straps hook it under the front stops. **Open**, it has turned 180° about a hinge behind the Mac and lies flat on the table behind the screen, with its antennas facing up. Cover, hinge, rail and all antennas weigh about 840 g (calculated from the model; the YouLoop's 210 g of it is an estimate).

**To set up:** undo the straps, turn the cover over, open the Mac, fold up the whips you need. For short wave, take the YouLoop out of its bay, hang it 1 to 2 m away and screw its cable onto the jack in the cover's right edge. **To pack:** roll the loop up, fold the whips into their slots, close the Mac, turn the cover back.

**Every antenna is a catalogue part, mounted the way its maker asks.** The whips screw onto standard SMA jacks and fold at their own elbows, so you can swap any of them. The stick-on antennas keep their maker's distance to metal, which `check_model.py` enforces.

| Radio | Antenna | Price each | How it is mounted |
|---|---|---|---|
| KrakenSDR CH0 to CH4 | 5 × [Great Scott Gadgets ANT700](https://greatscottgadgets.com/ant700), 300 to 1100 MHz, 95 to 245 mm | $29.50 | SMA jacks, on a circle of 140 mm |
| Flipper Zero Sub-GHz | 1 × ANT700 | $29.50 | SMA jack. Covers 315, 433, 868 and 915 MHz |
| HackRF | 1 × [Great Scott Gadgets ANT500](https://greatscottgadgets.com/ant500/), 75 to 1000 MHz, 200 to 880 mm | about $45 | SMA jack |
| Airspy HF+ | 1 × [Airspy YouLoop](https://airspy.com/youloop), 10 kHz to 30 MHz, made for this receiver | about $30 | Rolled up in a bay for travel. In use it hangs or stands beside the table |
| LTE | 1 × [Taoglas FXUB63](https://cdn.sparkfun.com/assets/c/2/9/5/e/FXUB63.07.0150C-Datasheet.pdf) | $6.81 | Stuck in, 20 mm or more from metal |
| Wi-Fi A, Wi-Fi B, BLE | 3 × [Taoglas FXP830](https://www.taoglas.com/datasheets/FXP830.07.0100C.pdf), 2.4 and 5 GHz | £5.41 | Stuck in, 33 mm from metal; the maker names no distance |
| LoRa | 1 × [Molex 206764](https://www.farnell.com/datasheets/2616264.pdf), 868 and 915 MHz | €4.86 | Stuck in, 20 mm or more from metal. Serves both regions; `LORA_REGION` in `sled_config.py` only changes the radio's limits |
| GNSS (from the LTE modem) | 1 × [Taoglas AP.12F](https://taoglas.com/product/ap-12f-gps-2-stage-active-patch-12mm-2) active patch | £13.57 | Taped into the foam, facing the sky. Needs about 3 V over its coax |

[`hardware/antennas.csv`](hardware/antennas.csv) lists the antennas with exact part numbers, quantities, shops and stock; everything else is in the [shopping list](docs/shopping_list.md). Prices are without tax, as the shops' pages showed them in autumn and winter 2026.

What stays our own is what holds them: the panel, its hinge and rail, and the antenna board. That is an ordinary 0.8 mm two-layer circuit board that carries eight SMA jacks (Cinch 142-0701-881), gives the whips their ground plane and collects all the signals at the hinge.

**Where nothing on sale fits:**

- **Direction finding below 300 MHz.** The ANT700 starts at 300 MHz, and no whip that reaches lower folds into the circle. Take the rail off and use [KrakenRF's own antenna set](https://krakenrf.com/product-page/krakentenna-set-of-five) (100 MHz to 1 GHz, $249) on the SMA jacks. It is too bulky to travel in the cover.
- **LTE at 700 MHz (band 28).** The antenna radiates only about 30 % there, against 57 to 74 % in the other bands.
- **A flat 433 MHz antenna.** The ones on sale need 40 to 50 mm to metal or lose 9 tenths of the signal, so the Flipper Zero has a whip instead.

**No cable to plug.** One rigid rail on the right edge holds a plug for each of the nine SMA jacks and takes their cables back to the hinge. Fit it once: each plug has an ordinary SMA nut that an 8 mm spanner reaches through the gap (plugs that push on in one go exist only as pictures; we found none for sale). The cables of the other five radios leave through the rear wall. All 14 pass through the hollow hinge pin. For an antenna outside the cover, take the rail off and use any jack. The cover comes off with four screws, but five of its cables are plugged in under the top plate, so it is not a daily job.

**Direction finding needs its own bearing table.** The five whips stand beside a laptop, and its metal bends the waves: taken as an ideal array, they give useless bearings (17 to 59° of error in the simulation). So [`scripts/cover_bearing.py`](scripts/cover_bearing.py) compares the signals with a table of what each whip receives from every direction, for the present angle of the lid, which the Mac measures itself. With it the [simulated](sim/results/summary.md) error is 1.5 to 2.3° RMS.

| Frequency | Pull the array whips to | Bearing error, RMS |
|---|---|---|
| 434 MHz | 165 mm | 2.3° |
| 868 MHz | 83 mm | 1.6° |
| 1090 MHz | 80 mm (closed) | 1.5° |

The height counts from the elbow. The simulation includes the antenna board as the whips' ground and a plugged-in charger cable (at most 4.5° of error), but not the slots in the board.

What it takes, and what it costs:

- **Measure the table.** The one in the repository is calculated. Turn the sled once round in front of a steady transmitter for each band and lid angle. The KrakenSDR's own software only knows ideal arrays; [`software/linux/direction_finder.py`](software/linux/direction_finder.py) puts the table into it.
- **Lean the lid back 10 to 24° past upright.** Further back, a fully drawn whip touches it, and at 45° the bearings at 1090 MHz are useless.
- **Fold the HackRF's whip and pause the modem while taking bearings.** That whip raises the error to 10° at 434 MHz and 5 to 7° higher up, and the modem's transmitter deafens the KrakenSDR.
- **Keep the modem out of 2G.** Its 2G bursts would reach the KrakenSDR at 9 dBm, only 1 dB below damage. The dock sets the modem to LTE only at start-up, and that setting is the only protection: check that the modem accepts it.
- **The array is small.** Two signals on one frequency, or echoes indoors, will confuse it more than a wide array on a mast would. The simulation has neither.
- **The YouLoop has no amplifier**, so it needs no power, but the Airspy's own noise then hides 4 to 8 dB of the weakest short-wave signals. How much noise the Mac and the sled add is unknown.
- **GPS may pause while LoRa transmits.** The simulation puts the patch's amplifier right at its limit for the length of a packet.
- **Measure one of each before you cut anything.** The whips' tube and elbow sizes and the YouLoop's two boxes are in no data sheet. The slots and the bay leave room, but they are drawn on guesses.
- **The Mac must run on the table with its back free**: open, the package needs 527 mm of depth.
- **Fold the whips before you move it.** About 1.2 N (120 g) at the tip bends a fully drawn ANT500.

## MacBook mount

The sled is **bolted to the Mac through four of the Mac's own bottom-case screw holes**, and a cradle around it locates the Mac and takes side loads.

**Stud screws (replacing the Mac's corner bottom-case screws).** The 16" MacBook Pro's bottom case is held by eight P5 pentalobe screws (on the 2021 model, four are 9.1 mm and four are 5 mm, per [iFixit](https://www.ifixit.com/Guide/MacBook+Pro+16-Inch+2021+Antenna+Bar+Replacement/150596)). The four corner ones are replaced by stud screws turned from A2 stainless. Each stud has:

- the **same countersunk head seat, shoulder and thread** as the stock screw it replaces. The stock screws are shoulder screws: Ø 2.7 mm head, Ø 2.0 mm shoulder (1.7 mm front, about 6 mm rear) and about 2.2 mm of roughly M1.7 × 0.35 thread at the tip, all measured from Apple's part photos. So the stud clamps the bottom case exactly as before and reaches no deeper into the Mac;
- instead of the pentalobe head, a Ø5.5 mm body with 4.5 mm wrench flats that sets the 2.6 mm gap between the Mac's bottom and the sled's top plate (the same height as the Mac's feet on the silicone rails, so the Mac still sits on its feet);
- an M2 female thread, 2.2 mm deep, in the bottom of the body.

An ISO 14583 M2×12 pan-head bolt goes up from under the sled into each stud, through a **3.6 mm** hole and a wide DIN 9021 washer in a counterbore. The bolt therefore floats: a stud may sit 0.7 mm off in any direction, which covers the accuracy of the photo measurements (±0.5 mm, checked on Apple's photos of the 2021 and of the 2026 model). The jaws, not the bolts, position the Mac. The check measures 2.2 mm of thread engaged in each stud. **Hold the stud's flats with a thin 4.5 mm wrench while tightening its bolt** (there is a slot for it), so the torque never reaches the thread inside the Mac.

The screw positions are **measured** from Apple's own photo of the underside (see [docs/mac_measurements.md](docs/mac_measurements.md)). The stock screw's shape and thread are also measured from photos (see [docs/mac_measurements.md](docs/mac_measurements.md#bottom-case-screws)), so **check one screw with a caliper and a thread gauge before ordering the studs**. Torque the studs into the Mac by hand to the same feel as the stock screws; the M2 bolts take the load.

**Cradle.**

| Part | What it does |
|---|---|
| 4 side jaws (6061, black anodised) | A web outside the Mac's side and a 1.2 mm flange on the top plate, under the Mac's edge. Each is screwed down with ISO 14581 M2×6 countersunk screws (two on each rear jaw; one plus a 1.5 mm locating pin on each front jaw, where ports and jacks fill the wall) through the flange and the top plate into a boss in the sled wall. A 1.5 mm neoprene sponge liner on the inside is squeezed 0.45 mm per side by the Mac, and between 0.25 and 0.65 mm once the Mac's width and the milling vary. It centres the Mac and stops rattle; the studs hold it. The front jaws rise 7 mm up the Mac's side. Near the ports, the rear jaws rise only 3 mm, below the lowest plug overmould. |
| 2 rear corner stops | Returns on the rear jaws that wrap 22 mm around each rear corner, 3 mm high, below the path of the lid's lower edge. |
| 2 front stops | A spring-loaded POM pawl in an anodised block in front of each front corner, 2.5 mm above the Mac's bottom face and 0.2 mm in front of it, so that it can still rise if the Mac is a little deeper. A compression spring (Ø2.75 × 0.25 mm wire) holds it up and a Ø1 × 8 mm ISO 2338 pin in a slot keeps it in. Each block is held by two ISO 4762 M2×8 screws into the sled's front wall. Pressing both pawls down lets the Mac slide out forward instead of being lifted. |
| 2 silicone pads | The Mac's feet (Ø19 mm, 1.9 mm tall, measured) stand over these 0.5 mm pads, leaving a 2.6 mm air gap for its intake. |

**Fitting the Mac.** Swap the four corner screws (10.3 mm in from the sides, 10.4 mm from the front and 10.8 mm from the rear) for the stud screws, lower the Mac straight down between the jaws (the check lifts it 40 mm and back without a collision), and fit the four M2 bolts from underneath. With the mount, SMA jacks and bridge, the sled measures 367.9 × 266.0 mm; with the antenna cover closed and strapped, 385.0 × 278.8 × 52.7 mm.

**Real MacBook Pro dimensions.** Apple publishes only the envelope (355.7 × 248.1 × 16.8 mm) and no dimensioned drawing for the 16" model; its [dimensional drawings page](https://developer.apple.com/accessories/dimensional-drawings/) lists only the MacBook Neo. Everything else was **measured from Apple's own straight-on photos**, scaled to the published envelope (about ±0.5 mm). That covers the bottom-case screw positions, the feet, the corner radius, the side intake vents and the port positions. The method and every number are in [docs/mac_measurements.md](docs/mac_measurements.md). The front jaws stop short of the Mac's side intake vents (25.5 to 150.5 mm from the front), and the check keeps the air path to those vents clear. Only the edge fillets and the plug overmould sizes are still estimates.

## Fasteners and connectors

**Everything here can be bought:** the [shopping list](docs/shopping_list.md) has a shop link, stock and price for every part, from the radios to the washers. The design check fails if a part of the model is not on it.

| Part | Standard | Qty | Where |
|---|---|---|---|
| M2×5 pan head, Torx T6 | ISO 14583, A2 | 36 | Every board (3.1 to 3.4 mm of thread engaged) |
| M2×4 pan head, Torx T6 | ISO 14583, A2 | 11 | Top plate into the wall bosses (3.0 mm engaged) |
| M2×8 pan head, Torx T6 | ISO 14583, A2 | 4 | Linux computer: module, spacers and carrier board (4.3 mm engaged) |
| M2×6 countersunk, Torx T6 | ISO 14581, A2 | 6 | Jaws through the top plate into the wall bosses (3.8 mm engaged) |
| M2×8 socket head | ISO 4762, A2 | 8 | Front-stop blocks, the bridge and the cover's left bracket (3.8 to 5.6 mm engaged) |
| M2.5×12 socket head | ISO 4762, A2 | 2 | Antenna cover's hinge base into bosses in the rear wall (6.5 mm engaged) |
| M2×12 pan head + wide washer | ISO 14583 + DIN 9021, A2 | 4 | From under the sled into the Mac's stud screws (2.2 mm engaged) |
| Stud screw | Custom, A2; stock MacBook thread and length, M2 female | 4 | Replace the Mac's four corner bottom-case screws |
| M2 washer | DIN 433 | 32 | 12 on the HackRF, Airspy and KrakenSDR (holes for M3); 20 as spacers of the Linux computer |
| Ø1.5 × 3 parallel pin | ISO 2338 m6 | 2 | Front jaws |
| Ø1 × 8 parallel pin | ISO 2338 m6 | 2 | Latch pawl retainers |
| Ø5 × 8 parallel pin | ISO 2338 m6 | 1 | Left hinge of the antenna cover |
| SMA jack, rear-mount bulkhead, on a ready-made 1.13 mm cable | 1/4-36 UNS, 5/16" nut, D-flat | 9 | Right wall, 6.5 mm D-holes |
| MHF 4L receptacle and plug | I-PEX MHF 4L | 16 | Board RF ports |
| USB Type-C receptacle, mid-mount | GCT USB4500 | 3 | Dock board: PD 3.1 input, power and HackRF to the Mac, data to the Mac |
| 3.5 mm jack, 4 pole | PJ-320D | 1 | Right wall, true-heading unit |
| Slide switch, 2 mm travel | C&K PCM12SMTR | 1 | Front wall, radio silence |

All screws thread into tapped holes in 6061: milled bosses inside the perimeter wall and standoff bosses that are part of each pocket wall. Every screw is modelled with its real head, its drive recess and a shank at the thread's minor diameter. Every hole is modelled at its tap-drill or ISO 273 clearance size. The check measures thread engagement on the geometry and needs at least 1.5 × d in aluminium.

## One-cable power

One USB-C PD 3.1 charger plugs into the sled's left edge. Nothing else plugs in from outside: the sled powers itself and connects to the Mac through one slim rigid **bridge** on the same side.

**The bridge** ([conductors](docs/wiring_plan.md#the-bridge)) is a 5.3 mm thick black-anodised 6061 shell around two flexes. It has four USB-C plugs on one face: two into the sled and two into the Mac's left Thunderbolt ports. All plugs float ±1 mm on flex tails, so small position errors don't strain the ports. Both links are USB 2.0. The charging link carries a USB-C marker chip; without it the Mac would charge at 3 A at most. Two ISO 4762 M2×8 screws hold it to the sled. It runs under the Mac's side intake vents and has a window for the headphone jack. **MagSafe and the right Thunderbolt port stay free.**

| Port (left edge, front to back) | Role |
|---|---|
| USB-C PD 3.1 in | **The one cable.** An EPR sink controller asks the charger for up to 48 V / 5 A (240 W). |
| Power → bridge → Mac | 28 V / 5 A to charge the Mac, and the HackRF's USB. With no charger it turns round and takes 5 V / 3 A from the Mac. |
| Data → bridge → Mac | USB of everything else. This port never charges the Mac, so the Mac offers 5 V / 3 A on it all the time, and its link has no reason to drop when the charger is pulled. |

**How the power is shared.** Two four-switch buck-boost converters (TI LM5177, 3.5 to 60 V in) hang on the charger input: one makes the sled's 5.1 V, the other the Mac's voltage. A buck-boost makes its output from a higher or a lower input, so a 28 V charger can feed the Mac 28 V and a 20 V charger 20 V. The sled comes first. The dock then offers the Mac the biggest USB PD contract that fits in what is left, keeping 10 % of the charger's rating unused. It renegotiates whenever the sled's load or the charger changes, so the charger is never overdrawn. Each board sits behind its own load switch. When the budget is short, the dock sheds boards in a fixed order (LTE modem first, then the HackRF, the Wi-Fi adapter, the Proxmark3, the KrakenSDR and last the Linux computer and the Airspy).

**When the charger is pulled.** The Mac's data port already offers 5 V, so the 5.1 V converter carries on from it. The dock drops the big loads within 0.2 ms, which the input capacitors cover. The Linux computer, the Airspy and the USB link stay on. The KrakenSDR restarts once the charging port has turned round (up to 1.3 s) and has to calibrate again. The earlier design kept it alive with eight supercapacitors; the Linux computer now has their place.

`scripts/power_plan.py` computes the sharing, `scripts/dock_logic.py` is the reference control logic for the dock's microcontroller, and the design check and the simulations run both:

| Charger | Mac gets | Sled | Drawn / allowed | Shed |
|---|---|---|---|---|
| 240 W | 140 W (28 V 5 A) | 34.2 W | 182.9 / 216.0 W | nothing |
| 140 W | 84 W (28 V 3 A) | 34.2 W | 125.1 / 126.0 W | nothing |
| 100 W | 49 W (20 V 2.45 A) | 34.2 W | 89.0 / 90.0 W | nothing |
| 65 W | 19 W (15 V 1.25 A) | 34.2 W | 57.9 / 58.5 W | nothing |
| none, both Mac ports | 0 | 22.9 W | 24.6 / 27.0 W | LTE modem, HackRF, Wi-Fi adapter |
| none, one Mac port | 0 | 11.2 W | 12.0 / 13.5 W | also the KrakenSDR |

**Direction finding away from a socket.** With both Mac ports the KrakenSDR, the Linux computer and the heading unit run from the Mac's battery, for about 2.6 hours by calculation, or 4.9 with a 99 Wh power bank (assuming the Mac itself draws 12 W). **This rests on one open question:** Apple does not say, and nobody we found has measured, whether both left ports give 15 W at the same time. Measure it on the real Mac first. If they do not, the dock sees the lower current each port advertises and switches the KrakenSDR off; a USB-C power bank of 65 W or more in the PD input then does the job.

Converter efficiencies (91 % for the 5.1 V converter, 97 % for the Mac's) are estimates. The two converters lose about 7 W at full load; their switches and coils sit on pedestals over heat pipe 4. Use a 240 W (5 A, EPR) e-marked USB-C cable from the charger.

### Power budget (estimates)

| Load | W |
|---|---|
| KrakenSDR (5 tuners, onboard hub) | 11.0 |
| Linux computer (CM5, clock capped) | 5.0 |
| LTE + GNSS modem (estimate, LTE active) | 4.0 |
| Dock board (controllers, USB 2.0 hub) and hub board | 2.7 |
| HackRF (RX) | 2.5 |
| HackRF front end (amplifier, filters) | 0.6 |
| Wi-Fi adapter | 2.0 |
| Airspy HF+ Discovery | 1.0 |
| Three blowers at full speed | 3.25 |
| Proxmark3 RDV4 | 0.8 |
| True-heading unit (on the array) | 0.7 |
| Flipper Zero | 0.3 |
| LoRa node (RX) | 0.2 |
| BLE sniffer | 0.1 |
| **Total** | **≈ 34** |

These are planning numbers, not measurements. Measure each board before sizing the converters.

## Geometry sources

| Part | Source of geometry | Fidelity |
|---|---|---|
| HackRF Pro | [greatscottgadgets/hackrf-pro](https://github.com/greatscottgadgets/hackrf-pro) KiCad PCB → STEP → glTF | **Real board.** The parts that have to come off are left out (see [Rework](#rework-before-a-board-fits)). The processor has no 3D model in the file and is drawn as a 12 × 12 × 1.2 mm block. |
| Flipper Zero | [flipperdevices/flipperzero-3d-models](https://github.com/flipperdevices/flipperzero-3d-models) body STEP | **Real body**, shown for reference only. Its four inner boards are not published and do not fit, so the sled carries a 67 × 36 mm board of our own with the same radios ([diagram](hardware/boards/README.md)). |
| KrakenSDR | KrakenRF's official enclosure drawing: case 177.3 × 104.5 mm, SMA positions (27.9 mm pitch), case screws (162.6 × 88.8 mm), USB-C positions ([docs/board_measurements.md](docs/board_measurements.md)) | KrakenRF publishes no board size. The bay takes the largest board that case can hold, 170.6 × 97.8 mm, and its four screws stand where the case screws pass the board, so they hold a smaller one too. Chip places are guesses. |
| LTE + GNSS modem | Quectel EG25-G, 29 × 32 × 2.4 mm LCC module ([Quectel](https://www.quectel.com/product/lte-eg25-g)) on a carrier board of this design | Module at that size; the carrier is ours, 50 × 44 mm ([diagram](hardware/boards/README.md)). |
| Airspy HF+ Discovery | RigPix inside photos scaled by the 14 mm LQFP-100 MCU ([docs/board_measurements.md](docs/board_measurements.md)) | Board 58 × 42 mm, 4 corner holes, L-shaped shield can facing down. Its processor is on the other side, so it stands in the gap under the top plate and the GNSS pigtail passes beside it. |
| Proxmark3 RDV4 | Lab401's spec, 87 × 54 × 10 mm | Board at that size. Chip positions are not measured. |
| BLE sniffer | Nordic nRF52840 Dongle (PCA10059), 46 × 15.24 mm | Board at that size; it has no mounting holes, so a VHB pad holds it. |
| LoRa node | RAKwireless RAK4630 module (15 × 23 × 3 mm), from its datasheet | The module soldered to our own 35 × 30 mm carrier, which leaves 1.3 mm in the 4.3 mm pocket. The plug-in RAK4631 is at least 4.4 mm high with its connector and base, so it cannot fit ([sum](docs/wiring_plan.md#why-the-lora-radio-is-a-bare-module)). Its [diagram](hardware/boards/README.md) is drawn. |
| Wi-Fi adapter | SparkLAN WUBM-273ACN, an MT7612U module for building in, 55 × 25 mm, from its data sheet | Board at that size on VHB pads; chip and antenna jack places are guesses. |
| Linux computer | Raspberry Pi's CM5 data sheet; chip positions from [schlae/cm5-reveng](https://github.com/schlae/cm5-reveng) | Module 55 × 40 mm with its large chips; the carrier board is ours ([diagram](hardware/boards/README.md)). |
| Dock board, USB hub, HackRF front end | Custom boards in this design ([dock](hardware/dock/README.md), [others](hardware/boards/README.md)) | Sized to their parts. |
| MacBook Pro 16" | Apple's published envelope; screws, feet, corner radius, vents and ports measured from Apple's photos ([docs/mac_measurements.md](docs/mac_measurements.md)) | Body with filleted edges, port openings, vents, feet, bottom-case screws, 78-key keyboard, trackpad, and a 3456 × 2234 display with its notch. |
| Screws, washers, pins | ISO 14583, ISO 14581, ISO 4762, DIN 433, ISO 2338 | Modelled from the standards' dimension tables. |
| SMA, MHF4, USB-C | SMA bulkhead datasheet dimensions, I-PEX MHF4, USB Type-C specification | Modelled from published dimensions. |

**What is real in the renders, and what is not.** Outlines, holes, large chips and connectors follow the sources above. The small resistors and capacitors, the copper traces and the board colours are drawn for looks (`scripts/detail.py`, `scripts/textures.py`), except the Airspy's colour, which follows photos. They are marked `cosmetic`, checked for collisions, and left out of every engineering check. The program on the Mac's screen is invented.

## Repository layout

```
model/osint_sled.blend         Blender scene (collections: chassis, thermal, boards, pigtails, top plate, fasteners,
                               mount, Mac, external cables, keep-out envelopes, reference)
model/assets/hackrf-pro.glb    HackRF Pro PCB with components (from the KiCad design)
model/assets/flipper-zero.glb  Flipper Zero body (official model)
model/cover_mass.json          The antenna cover's mass, part by part
model/cable_lengths_mm.json    Coax lengths measured by build_sled.py, used by the simulations
scripts/detail.py              Small parts, chip markings and board artwork, for looks only
scripts/looks.py               Materials: anodised and milled aluminium, keycaps, boards, wood
scripts/textures.py            Draws the keyboard, screen and board textures (needs Pillow)
renders/                       Cycles renders used above
scripts/sled_config.py         Every dimension, board, lane and pedestal in one place
scripts/build_sled.py          Builds the whole scene from sled_config.py
scripts/cover.py               Builds the antenna cover, its hinge, rail and cables
scripts/cover_bearing.py       Bearings from the cover's five whips and a table of what the laptop does to them
scripts/parts.py               Standard parts: ISO screws, washers, pins, SMA, MHF4, USB-C, springs
scripts/geom.py                Mesh helpers (boxes, lathe, prisms, booleans, filleted slabs)
scripts/assemble.py            Puts the 3D model together part by part and checks each move and each screwdriver; writes docs/build_steps.md
scripts/test_assemble.py       Breaks that in 8 ways and confirms it is noticed (needs python-fcl)
scripts/export_web.py          The 3D model and a recorded run for the browser page in model/web/
scripts/check_model.py         Design-rule check: collisions, buried and loose parts, screws, Mac fit and insertion,
                               tolerances, keep-outs, heat pipes, cooling, USB and charger power,
                               Kraken phase matching, the bought antennas' sizes and distances, the antenna cover's half turn
scripts/test_check.py          Breaks the model and the circuits in 131 ways and confirms the check catches each one
software/                      Installers for the Mac and the Linux computer, and the sled command that runs everything (README there)
app/                           The one screen: spectrum, map, alerts, radio controls and replay (README there)
timeline/                      One searchable log and one map for all the radios (software, runs on macOS or Linux)
radios/                        Small programs between the radios and the timeline
firmware/dock/                 The dock's firmware (STM32G0B1)
emulator/                      The whole sled as one virtual machine, with a control page
sim/                           Simulations of the whole sled, with results
scripts/wiring.py              Every cable's ends, lengths and pinout; writes docs/wiring_plan.md and hardware/*.csv
scripts/bom.py                 The shopping list: a shop link for every part; writes docs/shopping_list.md
hardware/                      Shopping list, antenna list, cable list, pinouts and the circuit diagrams of all eight boards (KiCad)
hardware/draw_layouts.py       Layout PDFs and pictures of all boards (KiCad 9)
hardware/review_pack/          One PDF for the engineer who reviews the boards: how each risk was dealt with, checks for the first boards, diagrams, layouts
scripts/power_plan.py          One-cable power sharing and load shedding per charger size
scripts/dock_logic.py          Reference control logic for the dock's microcontroller
scripts/heading_bridge.py      True heading from the array's UM982 into the KrakenSDR's software (test_heading_bridge.py)
scripts/render_views.py        Renders a view (Cycles, studio HDRI): hero | hero_left | insert | exploded |
                               layout | wiring | antennas | cover_closed | cover_inside | cover_loop | thermal | cooling | power | latch | rear_stop | sma | hinge | underside | fasteners | boards | reference
scripts/fetch_assets.sh        Re-downloads the sources and regenerates model/assets/
scripts/fits.py                Sizes, tolerances, worst-case stacks; writes docs/fits.md
```

## Rebuild

Large files (`.blend`, `.glb`, renders) are stored with Git LFS: run `git lfs install` once before cloning.

With Blender 5.2 or later (macOS path shown):

```bash
B=/Applications/Blender.app/Contents/MacOS/Blender
# optional: regenerate the glTF assets (needs KiCad 9 + kicad-packages3d)
./scripts/fetch_assets.sh
$B -b --factory-startup --python scripts/build_sled.py                       # writes model/osint_sled.blend
$B -b --factory-startup --python scripts/check_model.py                      # must print "all checks passed"
python scripts/test_check.py   # needs the bpy module; about ten minutes on four cores
python scripts/assemble.py --write   # needs bpy and python-fcl: can it be put together, and in which order
$B -b --factory-startup --python scripts/render_views.py -- hero final       # or any view above; draft for previews
```

`build_sled.py` needs Pillow in the Python that runs it (`pip install pillow`). The first render downloads the studio HDRI and the table texture (Poly Haven, CC0) to `build/`. The scripts also run with the `bpy` module from PyPI (`python scripts/build_sled.py`).

To edit it by hand, open `model/osint_sled.blend`. To change the design, edit `sled_config.py`, rebuild and re-run the check.

The order in which the sled goes together is in [docs/build_steps.md](docs/build_steps.md).

## Engineering caveats

- **The KrakenSDR's case does real work.** Its aluminium case is both a heatsink and a shield, and tuner temperature swings cause phase drift that ruins direction finding. The sled replaces it with a shielded pocket, a shared isothermal bar on its own heat pipe, and PWM-controlled blowers to hold the temperature steady. The pigtails are equal length by construction; the KrakenSDR's own calibration still has to run after warm-up.
- **The Linux computer's power is a plan, not a measurement.** 5 W needs its clock capped, and running the KrakenSDR's software on it at that clock is untried (KrakenRF supports the Raspberry Pi 4 and 5).
- **De-casing voids warranties**, and every radio's shielding now depends on its pocket wall and a good ground contact along the board edge: keep the wall tops and the boards' gold rims bare and clean.
- **The dock's circuit diagram and board layout are not reviewed** ([`hardware/dock/`](hardware/dock/README.md), KiCad 9). The power path, both converters (LM5177), the three PD controllers (TPS26750), the four power gates (LTC4364), the USB hub (USB2514B) and the microcontroller are drawn pin by pin. It was [compared with the data sheets](hardware/REVIEW.md), which found and fixed serious faults, and all 431 parts have a place on eight layers and every track is routed ([what fits and what changed](hardware/dock/LAYOUT.md)). But no engineer has checked it and nothing was tried on a bench. **What stands between a 48 V charger and the Mac needs no software:** two barriers in each way back, a voltage limit that follows the USB PD contract, and a latch against a 5 V converter that has lost control. By simulation no single broken part puts more than 6 V on the Mac. The settings of the PD controllers are [written down](hardware/dock/pd_settings.md) but were never loaded into a chip.
- **The seven other boards' diagrams and layouts are not reviewed either** ([`hardware/boards/`](hardware/boards/README.md)): USB hub, modem carrier, LoRa carrier, Linux carrier, HackRF front end, Flipper Zero circuits and RFID coils. They are complete down to the last resistor and pass the electrical rule check, and were [compared with the data sheets](hardware/REVIEW.md), and all seven are laid out: every part has a place and every connection is routed ([what fits and what changed](hardware/boards/LAYOUT.md)). But no engineer has checked them. The Flipper Zero circuits need their own build of its open firmware.
- **The stud screws are custom parts.** They must copy a measured stock screw's thread and length exactly. A stud that is too long can damage the Mac. Do not use a longer stock-thread screw to "reach" the sled.
- **Transmit.** Keep the radio silence switch on while the receivers are listening: it also holds the HackRF's hardware transmit lock. Transmitting without a licence, and acting on intercepted communications, is illegal in most jurisdictions.
- **MacBook dimensions are measured from photos, not a drawing** (±0.5 mm). See [docs/mac_measurements.md](docs/mac_measurements.md). Plug overmould sizes are typical values.

## Rework before a board fits

| Board | What has to be done |
|---|---|
| Radios with SMA | Remove the SMA jacks and solder a small MHF 4L tab in their place. Boards ship with SMA, u.FL or a printed antenna, not MHF 4L. The Wi-Fi module keeps its own U.FL jacks. |
| HackRF Pro | Desolder everything taller than the 4.3 mm pocket or standing over the edge: both SMA jacks, the USB-C socket, both buttons, the sockets and headers P20, P22, P26 and P28, and the 5.08 mm shield frame. A fence milled in the base takes the frame's place on the same pads. |
| nRF52840 Dongle | Cut the printed antenna's feed and solder the pigtail tab to it. |
| Wi-Fi module | Remove its 12-pin wafer connector and wire the USB pads. |
| Proxmark3 | Remove the stock coils and connect the coil board in the base window, then re-tune it. |
| KrakenSDR | Remove from its case; measure the board, then mill its pocket wall and the bar under its tuners last. |

## What is calculated, what is estimated

| Claim | Basis |
|---|---|
| Parts fit, are held, and move freely | Measured on the 3D model, at the worst case of every tolerance in [docs/fits.md](docs/fits.md), including ±0.7 mm at the studs and ±1 mm at the bridge plugs. Only as good as the sizes: that page lists the ones nobody publishes |
| KrakenSDR pigtails have equal length | Measured on the 3D model; real cables need phase matching |
| Current per USB contact, voltage at each board | Calculated from loads, some of which are estimates |
| Antennas can cover their bands | Makers' data sheets, at the distance to metal they ask for; what the cover's skins do to them is not measured |
| Bearings, battery life and weight | [Simulated or calculated](sim/results/summary.md); the bearing table has to be measured |
| Plate temperature | [Simulated](sim/results/summary.md) with the blowers' data-sheet curves; needs a prototype |
| Mac screws, feet and ports | Measured from Apple's photos (±0.5 mm). Apple's 2026 repair manual shows the screws, feet and vents in the same places; the ports are from the 2021 photos. **Check with a caliper first.** |
| Screw holes and chip places on the KrakenSDR, Airspy, Proxmark3 and Wi-Fi boards | Estimates; measure the real boards |
| Receiver noise from switching converters and USB next to them | Converter ripple through the wiring is [simulated](sim/results/summary.md); radiated noise is not analysed |

## Simulations

[`sim/`](sim/README.md) simulates power, USB, antennas, interference, receivers, control software, heat, frost, strength, the RFID coils and the antenna cover from the numbers in `sled_config.py`. Its [results](sim/results/summary.md) show no open fault in the design. What a design change cannot remove:

- **15 W from both left Mac ports at once is unconfirmed.** Everything about running from the Mac's battery depends on it.
- **A pulled charger restarts the KrakenSDR**, which then has to calibrate again.
- **The plate gets warm.** With the Linux computer and everything else on, about 4 in 10 plausible cases pass the 25 K comfort limit until the dock slows the Mac's charging.
- **The KrakenSDR software on the built-in Linux computer is untried.** It runs, calibrates and finds directions on [five emulated receivers](software/README.md), but not yet on this computer at its 5 W. Also untried is the LTE modem's data connection on macOS. The modem's position and AT commands work natively through its USB-serial bridge.
- **The BLE sniffer misses packets while the Wi-Fi adapter transmits**: 26 dB between them, 30 dB wanted. Use 5 GHz Wi-Fi while sniffing.
- **Order the five KrakenSDR pigtails and their five cables in the cover as matched sets.** Cables cut to ± 5 mm put 2 to 4° of error on the bearing.
- **The bearing table is calculated, not measured,** and the modem must pause while you take bearings: see [the antenna cover](#the-antenna-cover).

## Credits and licences

The original design files and scripts in this repository are released under the [MIT licence](LICENSE). The repo also bundles third-party geometry, which stays under its own licence:

- **HackRF Pro hardware** © Great Scott Gadgets, [CERN-OHL-P-2.0](https://github.com/greatscottgadgets/hackrf-pro). It is in `model/assets/hackrf-pro.glb` and the `.blend`.
- **Flipper Zero 3D models** © Flipper Devices, [GPL-3.0](https://github.com/flipperdevices/flipperzero-3d-models/blob/master/LICENSE). It is in `model/assets/flipper-zero.glb` and the `.blend`.
- **KiCad 3D component models**, [CC-BY-SA 4.0 with the KiCad libraries exception](https://www.kicad.org/libraries/license/). These are embedded in the HackRF asset.
- KrakenSDR dimensions come from KrakenRF's published drawing. The drawing itself is not included.
- The studio HDRI used for the renders (`studio_small_09`) is from [Poly Haven](https://polyhaven.com), CC0. It is downloaded at render time and not stored in the repo.
