# Survival MacBook Pro: caseless OSINT sled

A ~12 mm machined-aluminium sled that sits under a 16" MacBook Pro and holds a full RF/SIGINT kit as **bare boards, chips facing down into shielded pockets and onto heat-piped pedestals**: KrakenSDR, HackRF, Airspy HF+, Flipper Zero, Proxmark3, an LTE + GNSS modem, Wi-Fi, BLE and LoRa. The small fixed-antenna radios (Wi-Fi, BLE, LoRa, GNSS) share **one fold-flat antenna blade** at the rear-right corner; the rest use 9 SMA jacks, all on the right edge. And **one USB-C charger cable powers and charges everything**. The Mac is bolted to the sled through four of its own bottom-case screw holes, using stud screws that replace the stock screws without going any deeper into the Mac.

![Assembled: MacBook Pro 16 on the sled](renders/render_hero.png)

> **Status: concept model.** Nothing here has been built or measured on a bench. Board geometry is real where open-hardware files exist; everything else is modelled from published dimensions or is a sized placeholder (see [Geometry sources](#geometry-sources)). `scripts/check_model.py` checks the geometry (collisions, buried or loose parts, screws, tolerances, the Mac's fit, the blade's fold) and does first-order sums for antenna size, USB power, cooling and the charger budget. `scripts/test_check.py` breaks the model in 35 ways and confirms the check notices each one. None of this proves the electronics work: see [What is calculated, what is estimated](#what-is-calculated-what-is-estimated) and the [simulations](sim/README.md), which check the electronics, radio, software and heat on paper and list what is still open.

**Which Mac.** Drawn for the regular early-2026 16" MacBook Pro (355.7 × 248.1 × 16.8 mm, [Apple](https://support.apple.com/en-us/126319)). The one-cable bridge needs a 16" model from [November 2023 or later](https://support.apple.com/102378), because older ones only take 140 W over MagSafe. The OLED touchscreen model has a different body (355.5 × 244.2 × 16.0 mm, [Apple](https://support.apple.com/en-us/148302)) and does not fit.

---

## Renders

### Antennas deployed: the blade up, the HackRF whip and Flipper Zero stub, the KrakenSDR harness on one gang plug, the LTE and HF cables
![Antennas deployed](renders/render_antennas.png)

### Travelling: the blade folds flat along the right side and covers the SMA jacks
![Antenna blade folded](renders/render_antennas_stowed.png)

### Seen from the left: the one charger cable and the rigid bridge to one of the Mac's Thunderbolt ports
![Left side with the bridge](renders/render_hero_left.png)

### The Mac lifted off: a stud screw in place of a bottom-case screw, the bolt hole in the top plate, the two dock ports, a front stop
![Mac lifted off its stud screws](renders/render_insert.png)

### Front stop, rear corner stop, SMA bulkheads and a HackRF mounting screw
| | |
|---|---|
| ![Front stop, front-left jaw and stud screw](renders/render_latch.png) | ![Rear corner stop](renders/render_rear_stop.png) |
| ![SMA bulkheads](renders/render_sma.png) | ![HackRF screw, washer and boss](renders/render_fasteners.png) |

### Inside the hinge: the coax leaves the rear wall, runs through the hollow pin and up behind the element board (radome and base drawn see-through)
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
Rear edge (hinge side) is at the top, the SMA bulkheads are on the right and the USB-C ports on the left. The red pigtails are the five phase-matched KrakenSDR cables. The five grey pigtails that end in a column along the right and run out at the rear-right corner feed the antenna blade.
![Top-down layout](renders/render_layout.png)

| Position | Board |
|---|---|
| Rear-left, black | KrakenSDR, 5-channel coherent receiver |
| Rear-centre, green | HackRF (real KiCad PCB) |
| Rear-right | Two Delta ND35B00 blowers: one feeds the rear fins, one a small fin block that blows out of the right wall |
| Along the rear edge | Plenum, fin stack and exhaust deflector |
| Middle-left, purple | LTE + GNSS modem (Quectel EG25-G on a carrier board) |
| Middle, between the modem and the Airspy | Sunon EG50040S1 blower; its duct and fins run forward to a slot in the front wall |
| Left | Hold-up board with eight supercapacitors |
| Between the Flipper Zero and the Wi-Fi adapter | HackRF input guard |
| Middle | USB 2.0 hub for low-rate devices, Airspy HF+ Discovery, Wi-Fi adapter |
| Right column | BLE sniffer (nRF52840), LoRa node |
| Front-left | Dock board: Thunderbolt controller, 2 extra xHCI controllers, the single-cable power path (EPR input, a buck-boost converter for the Mac and one for the sled, load switches) |
| Front | Proxmark3 RDV4 (black, over the RF window), Flipper Zero bare-board bay |

### Cooling: pocket walls, five heat pipes, pedestals, three blowers and three fin blocks
![Thermal layer](renders/render_thermal.png)

The front module close up: the blower, its duct and the fins over the dock's two heat pipes. Beside it, the front left with the boards in: dock board, hold-up capacitors (blue) and modem.
| | |
|---|---|
| ![Front cooling module](renders/render_cooling.png) | ![Dock board and hold-up capacitors](renders/render_power.png) |

### Real downloaded assets
At the back is the HackRF PCB built from Great Scott Gadgets' KiCad design, with 311 components given standard KiCad 3D models. On the right is the official Flipper Zero body model.
![Reference assets](renders/render_reference.png)

---

## Stack-up

| Layer | Thickness | Notes |
|---|---|---|
| MacBook Pro 16" | 16.8 mm | Apple's published 355.7 × 248.1 × 16.8 mm |
| Mac feet + silicone pads | 1.9 + 0.7 mm | The Mac's own feet (measured 1.9 mm) on thin silicone pads leave a 2.6 mm air gap for its intake; the jaw flanges (1.2 mm) and the stud screws sit in this gap |
| Top plate | 1.0 mm | Anodised aluminium, grounded, sealed (no openings) |
| Cable zone | 2.7 mm | MHF 4L connectors, two crossing layers of 1.13 mm micro-coax, and two layers of 0.15 mm USB flex bonded under the top plate |
| Boards | 1.6 mm | Chips-down; PCB back at 8.4 mm |
| Pocket zone | 4.3 mm | Shield cans and ICs inside milled pocket walls, on pedestals |
| Base plate | 2.5 mm | 6061 with grooves for flush heat pipes and shallow troughs for the hold-up capacitors; openings for the Proxmark and Flipper Zero coil tubs |
| Sled feet | 4.0 mm | Intake gap under the blower grilles; the two RFID tubs hang 2.9 mm into it |
| **Sled** | **12.1 mm** (+4 mm feet) | |
| **Total with the Mac** | **≈ 35.5 mm** | |

Every dimension lives in [`scripts/sled_config.py`](scripts/sled_config.py).

## How it fits together

- **Chips-down boards in shielded pockets.** Every board mounts upside down on a milled aluminium wall that runs under its edge. The board's ground plane closes the pocket, so each de-cased radio gets its own shielded compartment. Where the real HackRF has parts at its edge, the wall is notched automatically around them.
- **Pedestals on heat pipes.** Shield cans and hot ICs press onto aluminium pedestals through 0.5 mm thermal pads. `build_sled.py` sizes each pedestal from the actual chip depth it measures in the model. The KrakenSDR's five tuner cans share **one isothermal bar**, so all five tuners sit at the same temperature (temperature differences between tuners cause phase drift).
- **Cooling.** Five 5 mm heat pipes, flattened to 6.9 × 1.7 mm and bent at 15 mm radius (3 × the diameter), sit flush in base-plate grooves and lead to three fin blocks, each with its own blower. All three blowers run on 5 V with a PWM input, and draw air through grilles in the base plate.

  | Module | Blower | Cools | Air leaves |
  |---|---|---|---|
  | Front | Sunon EG50040S1-CG61-S9A, 61.3 × 52.8 × 5.55 mm, 2.7 CFM, 202 Pa, 2 W | Dock board: both converters and the Thunderbolt controller, over heat pipes 4 and 5 | Slot in the front wall |
  | Rear | Delta ND35B00, 30 × 30 × 4.75 mm, 1.05 CFM, 102 Pa, 0.5 W | KrakenSDR bar, HackRF and modem, over heat pipes 1 to 3 | Rear edge, turned down and away from the Mac |
  | Right | Delta ND35B00 | The right-hand side of the plate | Louvres in the right wall |

  Pads are t-Global TG-A1250, 0.5 mm (12.5 W/mK). The [heat simulation](sim/results/summary.md) gives 47 °C at the hottest spot of the base plate in a 25 °C room with every board on and the Mac charging at 140 W; 57 °C if the front blower fails. 88 % of the plausible spread of airflow, contact and Mac temperature stays within the 25 K limit, and the worst case reaches 27 K. At full speed expect about 40 dBA. The outlet side and height of the blowers are not dimensioned in the data sheets we could read: check them on a sample before milling. Folded, the antenna blade stands 7 mm in front of the right-hand louvres.
- **USB wiring.** Every board gets USB 2.0 and 5 V over a two-layer 0.15 mm flex with a solid ground plane, because the data pair would otherwise couple to the top plate it is bonded to. The pair's 0.10 mm traces make 86 Ω (90 Ω ± 15 % is the USB limit); 5 V and ground are poured solid. The number of 5 V contacts follows the load: the KrakenSDR can draw up to 2.2 A, so its cable has 8. No contact carries more than 0.35 A (0.5 A rating, derated), and the lowest calculated voltage is 5.01 V at the LTE modem. A small coil on the hub keeps converter ripple out of the Airspy. The dock feeds the KrakenSDR, the HackRF and the USB hub directly; the hub feeds everything else.
- **Antennas.** Nothing radiates from inside the shielded sled, so every radio needs an antenna outside it.

  | Radio | Where | Antenna |
  |---|---|---|
  | GNSS (from the LTE modem) | blade | L1 element with a Skyworks SKY65943-11 amplifier and SAW filters at its feed, so neither 0.52 m of thin coax nor the neighbours cost it much |
  | Wi-Fi A, Wi-Fi B | blade | two 2.4/5 GHz elements, 75 mm apart (2 × 2 MIMO) |
  | BLE | blade, at the tip | 2.4 GHz element, as far from the Wi-Fi as the blade allows |
  | LoRa | blade | 868 MHz meander dipole, 64 mm. One element cannot cover both regions: set `LORA_REGION = "US915"` in `sled_config.py` for 915 MHz and rebuild |
  | LTE | SMA jack | 698 to 2690 MHz antenna on a magnetic base and 1 m of coax |
  | Flipper Zero Sub-GHz (CC1101) | SMA jack | 60 mm helical stub for the band in use |
  | KrakenSDR CH0 to CH4 | 5 SMA jacks | KrakenTenna array on **one 5-way gang plug and one phase-matched harness** |
  | HackRF | SMA jack | ANT500 telescopic, or any SMA antenna |
  | Airspy HF+ | SMA jack | HF loop or long wire on a coax run |

  **Why LTE and Sub-GHz left the blade.** An antenna that small cannot cover those bands: the Chu limit caps its bandwidth below what 698 MHz or 315 MHz needs. An LTE transmitter a few millimetres from the GNSS element would also deafen it. The five elements that stayed pass that limit with at least 1.5 × margin, sit at least 10 mm apart and at least 10 mm from the Mac's metal. That limit only rules out the impossible: each element still has to be tuned on a VNA inside the radome.

  **The blade** is a 236 × 16 × 6.5 mm radome on a friction hinge behind the rear-right corner. Two M2.5 × 12 screws hold the hinge base to the rear wall. The coax runs through a channel in the base and a hollow 6.8 mm pin, never tighter than about 5 mm radius. Upright, the blade stands beside the open lid; folded, it lies along the right side and covers the SMA jacks. Unplug anything in the Mac's right-hand ports before folding it.

  The Proxmark3 and Flipper Zero coils are thin antenna boards in polycarbonate tubs that hang through the base plate, so the coil lies **below** the metal with 1 mm of ferrite above it. About 70 % of the open-air field is left, against 55 % with the coil level with the plate.
- **HackRF input guard.** The Flipper Zero, LoRa or the modem in 2G can put more into the HackRF's antenna than the −5 dBm it survives. A 25 × 12 mm board in its pigtail stops that: a limiter (Skyworks SKY16602), a 12 ns power detector (ADL5904) and two RF switches (HMC849A) that open at −6 dBm. The dock's logic is the first line of defence: it does not let those three transmit while the HackRF listens. Price: about 2 dB of sensitivity, and the HackRF is deaf while the Wi-Fi transmits at full power at 2.4 GHz.
- **RF routing.** All RF runs on MHF 4L pigtails (the version made for 1.13 mm coax), either to 9 rear-mount SMA bulkhead jacks on the right edge or to the antenna blade. Each pigtail runs along y on an upper layer, makes one 5 mm-radius bend, then runs along x on a lower layer, and finishes with an S-bend down into the jack's crimp ferrule. The blade's 5 pigtails make one more bend: after their x run they climb back to the upper layer and run side by side along y, over the right-hand blower, to the rear-wall notch. No two cables share a lane, so every crossing is one cable over another and never through it. Board mounting screws are placed so that no cable runs over a screw head.
- **Phase-matched KrakenSDR.** The KrakenSDR's bulkheads are spaced at the same 27.9 mm pitch as its channels (from KrakenRF's drawing). Because of that, all five Kraken pigtails have exactly the same routed length (347.5 mm in the current model, plug to SMA crimp ferrule) with no slack loops. Order them as a phase-matched set.
- **USB with enough bandwidth.** One USB 2.0 bus carries 480 Mbit/s, but the HackRF alone can use about 320 Mbit/s and the KrakenSDR about 200 Mbit/s. The dock board therefore uses a Thunderbolt device controller with a PCIe downstream (Intel JHL7440 class) feeding two extra xHCI controllers, so each of these gets a USB root of its own:

  | USB root | Devices |
  |---|---|
  | xHCI A (PCIe) | HackRF |
  | xHCI B (PCIe) | KrakenSDR (through its own onboard hub) |
  | TB controller's built-in xHCI → USB 2.0 hub | Airspy HF+, Wi-Fi, LTE modem, Flipper Zero, Proxmark3, BLE sniffer, LoRa node |

  Check that the chosen xHCI controllers have macOS driver support before committing to a part.
- **Power.** One cable from one charger; see [One-cable power](#one-cable-power).
- **Everything runs headless.** The Flipper Zero and Proxmark run from the Mac: no screens, no batteries.

## MacBook mount

The sled is **bolted to the Mac through four of the Mac's own bottom-case screw holes**, and a cradle around it locates the Mac and takes side loads.

**Stud screws (replacing the Mac's corner bottom-case screws).** The 16" MacBook Pro's bottom case is held by eight P5 pentalobe screws (on the 2021 model, four are 9.1 mm and four are 5 mm, per [iFixit](https://www.ifixit.com/Guide/MacBook+Pro+16-Inch+2021+Antenna+Bar+Replacement/150596)). The four corner ones are replaced by stud screws turned from A2 stainless. Each stud has:

- the **same countersunk head seat, shoulder and thread** as the stock screw it replaces. The stock screws are shoulder screws: Ø 2.7 mm head, Ø 2.0 mm shoulder (1.7 mm front, about 6 mm rear) and about 2.2 mm of roughly M1.7 × 0.35 thread at the tip, all measured from Apple's part photos. So the stud clamps the bottom case exactly as before and reaches no deeper into the Mac;
- instead of the pentalobe head, a Ø5.5 mm body with 4.5 mm wrench flats that sets the 2.6 mm gap between the Mac's bottom and the sled's top plate (the same height as the Mac's feet on the silicone rails, so the Mac still sits on its feet);
- an M2 female thread, 2.2 mm deep, in the bottom of the body.

An ISO 14583 M2×12 pan-head bolt goes up from under the sled into each stud, through a **3.6 mm** hole and a wide DIN 9021 washer in a counterbore. The bolt therefore floats: a stud may sit 0.7 mm off in any direction, which covers the ±0.5 mm accuracy of the photo measurements. The jaws, not the bolts, position the Mac. The check measures 2.3 mm of thread engaged in each stud. **Hold the stud's flats with a thin 4.5 mm wrench while tightening its bolt** (there is a slot for it), so the torque never reaches the thread inside the Mac.

The screw positions are **measured** from Apple's own photo of the underside (see [docs/mac_measurements.md](docs/mac_measurements.md)). The stock screw's shape and thread are also measured from photos (see [docs/mac_measurements.md](docs/mac_measurements.md#bottom-case-screws)), so **check one screw with a caliper and a thread gauge before ordering the studs**. Torque the studs into the Mac by hand to the same feel as the stock screws; the M2 bolts take the load.

**Cradle.**

| Part | What it does |
|---|---|
| 4 side jaws (6061, black anodised) | A web outside the Mac's side and a 1.2 mm flange on the top plate, under the Mac's edge. Each is screwed down with ISO 14581 M2×6 countersunk screws (two on each rear jaw; one plus a 1.5 mm locating pin on each front jaw, where ports and jacks fill the wall) through the flange and the top plate into a boss in the sled wall. A 0.8 mm TPU 85A liner on the inside is squeezed 0.15 mm per side by the Mac (the jaws sit 0.15 mm inside the free width). The check measures that squeeze and that a Mac 0.1 mm narrower per side would still be clamped. The front jaws rise 7 mm up the Mac's side. Near the ports, the rear jaws rise only 3 mm, below the lowest plug overmould. |
| 2 rear corner stops | Returns on the rear jaws that wrap 22 mm around each rear corner, 3 mm high, below the path of the lid's lower edge. |
| 2 front stops | A spring-loaded POM pawl in an anodised block in front of each front corner, 2.5 mm above the Mac's bottom face. A compression spring (Ø2.6 × 0.3 mm wire) holds it up and a Ø1 × 8 mm ISO 2338 pin in a slot keeps it in. Each block is held by two ISO 4762 M2×8 screws into the sled's front wall. Pressing both pawls down lets the Mac slide out forward instead of being lifted. |
| 2 silicone pads | The Mac's feet (Ø19 mm, 1.9 mm tall, measured) sit on these 0.7 mm pads, leaving a 2.6 mm air gap for its intake. |

**Fitting the Mac.** Swap the four corner screws (10.3 mm in from the sides, 10.4 mm from the front and 10.8 mm from the rear) for the stud screws, lower the Mac straight down between the jaws (the check lifts it 40 mm and back without a collision), and fit the four M2 bolts from underneath. With the mount, SMA jacks and bridge, the sled measures 367.9 × 266.1 mm; with the antenna blade folded, 377.1 × 269.1 mm.

**Real MacBook Pro dimensions.** Apple publishes only the envelope (355.7 × 248.1 × 16.8 mm) and no dimensioned drawing for the 16" model; its [dimensional drawings page](https://developer.apple.com/accessories/dimensional-drawings/) lists only the MacBook Neo. Everything else was **measured from Apple's own straight-on photos**, scaled to the published envelope (about ±0.5 mm). That covers the bottom-case screw positions, the feet, the corner radius, the side intake vents and the port positions. The method and every number are in [docs/mac_measurements.md](docs/mac_measurements.md). The front jaws stop short of the Mac's side intake vents (25.5 to 150.5 mm from the front), and the check keeps the air path to those vents clear. Only the edge fillets and the plug overmould sizes are still estimates.

## Fasteners and connectors

| Part | Standard | Qty | Where |
|---|---|---|---|
| M2×5 pan head, Torx T6 | ISO 14583, A2 | 46 | Every board and the KrakenSDR's edge clamps (3.1 to 4.3 mm of thread engaged) |
| M2×4 pan head, Torx T6 | ISO 14583, A2 | 11 | Top plate into the wall bosses (3.0 mm engaged) |
| M2×6 countersunk, Torx T6 | ISO 14581, A2 | 6 | Jaws through the top plate into the wall bosses (3.8 mm engaged) |
| M2×8 socket head | ISO 4762, A2 | 6 | Front-stop blocks and the bridge (3.7 to 4.6 mm engaged) |
| M2.5×12 socket head | ISO 4762, A2 | 2 | Antenna hinge into bosses in the rear wall (6.5 mm engaged) |
| M2×12 pan head + wide washer | ISO 14583 + DIN 9021, A2 | 4 | From under the sled into the Mac's stud screws (2.3 mm engaged) |
| Stud screw | Custom, A2; stock MacBook thread and length, M2 female | 4 | Replace the Mac's four corner bottom-case screws |
| M2 washer | DIN 433 | 8 | HackRF and Airspy (their mounting holes are 3.2 mm) |
| Ø1.5 locating pin | Steel, pressed | 2 | Front jaws |
| Ø1 × 8 parallel pin | ISO 2338 m6 | 2 | Latch pawl retainers |
| SMA jack, rear-mount bulkhead, for 1.13 mm coax | 1/4-36 UNS, 5/16" nut, D-flat | 9 | Right wall, 6.5 mm D-holes |
| MHF 4L receptacle and plug | I-PEX MHF 4L | 16 | Board RF ports |
| USB Type-C receptacle, mid-mount | USB Type-C spec | 2 | Dock board: PD 3.1 input, Thunderbolt + 140 W to the Mac |

All screws thread into tapped holes in 6061: milled bosses inside the perimeter wall and standoff bosses that are part of each pocket wall. Every screw is modelled with its real head, its drive recess and a shank at the thread's minor diameter. Every hole is modelled at its tap-drill or ISO 273 clearance size. The check measures thread engagement on the geometry and needs at least 1.5 × d in aluminium.

## One-cable power

One USB-C PD 3.1 charger plugs into the sled's left edge. Nothing else plugs in from outside: the sled powers itself and connects to the Mac through one slim rigid **bridge** on the same side.

**The bridge** is a 5.3 mm thick black-anodised 6061 shell around a flex. It has two USB-C plugs on one face: one into the sled's Thunderbolt port and one into the Mac's front-left Thunderbolt port. That single link carries data **and** up to 140 W. Both plugs float ±1 mm on flex tails, so small position errors don't strain the ports. Two ISO 4762 M2×8 screws hold it to the sled. It runs under the Mac's side intake vents and has a window for the headphone jack. **MagSafe and the second left Thunderbolt port stay free.**

| Port (left edge, front to back) | Role |
|---|---|
| USB-C PD 3.1 in | **The one cable.** An EPR sink controller asks the charger for up to 48 V / 5 A (240 W). |
| Thunderbolt + power → bridge → Mac | Data, plus 28 V / 5 A to charge the Mac. With no charger it back-feeds the sled from the Mac (15 W at 5 V). |

**How the power is shared.** Two four-switch buck-boost converters (TI LM5177, 3.5 to 60 V in) hang on the charger input: one makes the sled's 5.2 V, the other the Mac's voltage. A buck-boost makes its output from a higher or a lower input, so a 28 V charger can feed the Mac 28 V and a 20 V charger 20 V. The sled comes first. The dock then offers the Mac the biggest USB PD contract that fits in what is left, keeping 10 % of the charger's rating unused. It renegotiates whenever the sled's load or the charger changes, so the charger is never overdrawn. Each board sits behind its own load switch. When the budget is short, the dock sheds boards in a fixed order (KrakenSDR first, then the LTE modem, then the HackRF).

**When the charger is pulled.** The 5.2 V converter takes the highest of three inputs: the charger, a hold-up store, or the Mac's 5 V. The store is eight 4 F supercapacitors (Eaton HVH0820-2R7405-R, charged to 10 V). It runs the sled for 5.0 s when new and 2.8 s at the end of its life; the Mac's port may need 1.3 s to turn round. Every board stays powered, but the USB link itself may drop and come back.

`scripts/power_plan.py` computes the sharing, `scripts/dock_logic.py` is the reference control logic for the dock's microcontroller, and the design check and the simulations run both:

| Charger | Mac gets | Sled | Drawn / allowed | Shed |
|---|---|---|---|---|
| 240 W | 140 W (28 V 5 A) | 28.9 W | 177.1 / 216.0 W | nothing |
| 140 W | 90 W (28 V 3.2 A) | 28.9 W | 125.1 / 126.0 W | nothing |
| 100 W | 55 W (20 V 2.75 A) | 28.9 W | 89.5 / 90.0 W | nothing |
| 65 W | 24 W (20 V 1.2 A) | 28.9 W | 57.5 / 58.5 W | nothing |
| none (Mac battery) | 0 | 11.9 W | 12.8 / 13.5 W | KrakenSDR, LTE modem; fans slowed |

**Direction finding away from a socket.** The KrakenSDR does not fit in the 15 W a Mac port supplies. Plug a USB-C power bank of 65 W or more into the PD input instead.

Converter efficiencies (91 % for the 5.2 V converter, 97 % for the Mac's) are estimates. The two converters lose about 7 W at full load; their switches and coils sit on pedestals over heat pipe 4. Use a 240 W (5 A, EPR) e-marked USB-C cable from the charger.

### Power budget (estimates)

| Load | W |
|---|---|
| KrakenSDR (5 tuners, onboard hub) | 11.0 |
| LTE + GNSS modem (estimate, LTE active) | 4.0 |
| Dock board (TB controller, 2× xHCI) | 4.0 |
| HackRF (RX) | 2.5 |
| Wi-Fi adapter | 2.0 |
| Airspy HF+ Discovery | 1.0 |
| Three blowers at full speed | 3.0 |
| Proxmark3 RDV4 | 0.8 |
| Flipper Zero | 0.3 |
| LoRa node (RX) | 0.2 |
| BLE sniffer | 0.1 |
| **Total** | **≈ 29** |

These are planning numbers, not measurements. Measure each board before sizing the converters.

## Geometry sources

| Part | Source of geometry | Fidelity |
|---|---|---|
| HackRF | [greatscottgadgets/hackrf](https://github.com/greatscottgadgets/hackrf) `hardware/hackrf-one` KiCad PCB → STEP → glTF | **Real board.** HackRF Pro board files aren't in the repo, so the HackRF One PCB stands in (same 120 × 75 mm outline). The GSG footprints carry no 3D models, so `patch_hackrf_models.py` maps them to standard KiCad models. Edge SMA jacks and micro-USB are removed. |
| Flipper Zero | [flipperdevices/flipperzero-3d-models](https://github.com/flipperdevices/flipperzero-3d-models) body STEP | **Real body**, shown for reference only. Flipper doesn't publish the internals; the sled has a sized bare-board bay. |
| KrakenSDR | KrakenRF's official enclosure drawing: SMA positions (27.9 mm pitch), screw pattern (162.6 × 88.8, 8 holes), USB-C and LED positions ([docs/board_measurements.md](docs/board_measurements.md)) | Board taken as 162 × 94.8 mm, because it must fit inside the 167.2 mm case; held by six slotted edge clamps, so its real width and holes can differ. KrakenRF publishes no PCB files. |
| LTE + GNSS modem | Quectel EG25-G, 29 × 32 × 2.4 mm LCC module ([Quectel](https://www.quectel.com/product/lte-eg25-g)) on a carrier board of this design | Module at that size; carrier is a placeholder, 50 × 44 mm. |
| Airspy HF+ Discovery | RigPix inside photos scaled by the 14 mm LQFP-100 MCU ([docs/board_measurements.md](docs/board_measurements.md)) | Board 58 × 42 mm, 4 corner holes, L-shaped shield can facing down. Its processor is on the other side, so it stands in the gap under the top plate and the GNSS pigtail passes beside it. |
| Proxmark3 RDV4 | Lab401's spec, 87 × 54 × 10 mm | Board at that size. Chip positions are not measured. |
| BLE sniffer | Nordic nRF52840 Dongle (PCA10059), 46 × 15.24 mm | Board at that size; it has no mounting holes, so a VHB pad holds it. |
| LoRa node | RAKwireless RAK4631 core (20 × 30 mm) on a RAK19003 mini base (35 × 30 mm), from the datasheets | Base at that size. **The core as sold, plugged into the base, looks too tall for the 4.3 mm pocket** (about 5.5 to 6 mm by estimate), so the model shows the bare RAK4630 module (15 × 23 × 3 mm) soldered to a board of that size. |
| Wi-Fi adapter | Generic MT7612U dual-band 2 × 2 adapter (e.g. ALFA AWUS036ACM) | Sized placeholder (70 × 25 mm), two antenna outputs; its FCC internal photos could not be fetched (bot checks). |
| Dock board, USB hub | Custom boards in this design | Sized to their parts. |
| MacBook Pro 16" | Apple's published envelope; screws, feet, corner radius, vents and ports measured from Apple's photos ([docs/mac_measurements.md](docs/mac_measurements.md)) | Body with filleted edges, port openings, vents, feet, bottom-case screws, 78-key keyboard, trackpad, and a 3456 × 2234 display with its notch. |
| Screws, washers, pins | ISO 14583, ISO 14581, ISO 4762, DIN 433, ISO 2338 | Modelled from the standards' dimension tables. |
| SMA, MHF4, USB-C | SMA bulkhead datasheet dimensions, I-PEX MHF4, USB Type-C specification | Modelled from published dimensions. |

**What is real in the renders, and what is not.** Outlines, holes, large chips and connectors follow the sources above. The small resistors and capacitors, the copper traces and the board colours are drawn for looks (`scripts/detail.py`, `scripts/textures.py`), except the Airspy's colour, which follows photos. They are marked `cosmetic`, checked for collisions, and left out of every engineering check. The program on the Mac's screen is invented.

## Repository layout

```
model/osint_sled.blend         Blender scene (collections: chassis, thermal, boards, pigtails, top plate, fasteners,
                               mount, Mac, external cables, keep-out envelopes, reference)
model/assets/hackrf-one.glb    HackRF PCB with components (from the KiCad design)
model/assets/flipper-zero.glb  Flipper Zero body (official model)
model/cable_lengths_mm.json    Coax lengths measured by build_sled.py, used by the simulations
scripts/detail.py              Small parts, chip markings and board artwork, for looks only
scripts/looks.py               Materials: anodised and milled aluminium, keycaps, boards, wood
scripts/textures.py            Draws the keyboard, screen and board textures (needs Pillow)
renders/                       Cycles renders used above
scripts/sled_config.py         Every dimension, board, lane and pedestal in one place
scripts/build_sled.py          Builds the whole scene from sled_config.py
scripts/parts.py               Standard parts: ISO screws, washers, pins, SMA, MHF4, USB-C, springs
scripts/geom.py                Mesh helpers (boxes, lathe, prisms, booleans, filleted slabs)
scripts/check_model.py         Design-rule check: collisions, buried and loose parts, screws, Mac fit and insertion,
                               tolerances, keep-outs, heat pipes, cooling, USB and charger power,
                               Kraken phase matching, antenna size and spacing, blade fold path
scripts/test_check.py          Breaks the model in 35 ways and confirms the check catches each one
sim/                           Simulations of the whole sled, with results
scripts/power_plan.py          One-cable power sharing and load shedding per charger size
scripts/dock_logic.py          Reference control logic for the dock's microcontroller
scripts/render_views.py        Renders a view (Cycles, studio HDRI): hero | hero_left | insert | exploded |
                               layout | wiring | antennas | antennas_stowed | thermal | cooling | power | latch | rear_stop | sma | hinge | underside | fasteners | boards | reference
scripts/fetch_assets.sh        Re-downloads the sources and regenerates model/assets/
scripts/patch_hackrf_models.py Adds standard KiCad 3D models to the HackRF footprints
```

## Rebuild

Large files (`.blend`, `.glb`, renders) are stored with Git LFS: run `git lfs install` once before cloning.

With Blender 5.2 or later (macOS path shown):

```bash
B=/Applications/Blender.app/Contents/MacOS/Blender
# optional: regenerate the glTF assets (needs KiCad 7 + kicad-packages3d)
./scripts/fetch_assets.sh
$B -b --factory-startup --python scripts/build_sled.py                       # writes model/osint_sled.blend
$B -b --factory-startup --python scripts/check_model.py                      # must print "all checks passed"
python scripts/test_check.py   # needs the bpy module; about two minutes
$B -b --factory-startup --python scripts/render_views.py -- hero final       # or any view above; draft for previews
```

`build_sled.py` needs Pillow in the Python that runs it (`pip install pillow`). The first render downloads the studio HDRI and the table texture (Poly Haven, CC0) to `build/`. The scripts also run with the `bpy` module from PyPI (`python scripts/build_sled.py`).

To edit it by hand, open `model/osint_sled.blend`. To change the design, edit `sled_config.py`, rebuild and re-run the check.

## Engineering caveats

- **The KrakenSDR's case does real work.** Its aluminium case is both a heatsink and a shield, and tuner temperature swings cause phase drift that ruins direction finding. The sled replaces it with a shielded pocket, a shared isothermal bar on its own heat pipe, and PWM-controlled blowers to hold the temperature steady. The pigtails are equal length by construction; the KrakenSDR's own calibration still has to run after warm-up.
- **De-casing voids warranties**, and every radio's shielding now depends on its pocket wall and a good ground contact along the board edge (use conductive gasket or fingerstock on the wall tops).
- **The Thunderbolt and xHCI controllers are not yet chosen**, and the dock has no schematic. The converters (LM5177) and the PD controllers (TI TPS26750, 48 V EPR) are; their coils and MOSFETs are typical parts of the size drawn. macOS driver support and the PD policy still need checking on real hardware.
- **The stud screws are custom parts.** They must copy a measured stock screw's thread and length exactly. A stud that is too long can damage the Mac. Do not use a longer stock-thread screw to "reach" the sled.
- **Transmit.** Keep the HackRF's hardware TX-disable on while the receivers are listening. Transmitting without a licence, and acting on intercepted communications, is illegal in most jurisdictions.
- **MacBook dimensions are measured from photos, not a drawing** (±0.5 mm). See [docs/mac_measurements.md](docs/mac_measurements.md). Plug overmould sizes are typical values.

## Rework before a board fits

| Board | What has to be done |
|---|---|
| All radios | Remove the SMA jacks and solder a small MHF 4L tab in their place. Boards ship with SMA, u.FL or a printed antenna, not MHF 4L. |
| HackRF | Desolder the pin headers P20, P22 and P28 as well: they are too tall for the pocket. |
| nRF52840 Dongle | Cut the printed antenna's feed and solder the pigtail tab to it. |
| Proxmark3, Flipper Zero | Remove the stock coils and connect the coil boards in the base windows, then re-tune them. |
| KrakenSDR | Remove from its case; measure the board before milling the clamps. |

## What is calculated, what is estimated

| Claim | Basis |
|---|---|
| Parts fit, are held, and move freely | Measured on the 3D model, including ±0.7 mm at the studs and ±1 mm at the bridge plugs |
| KrakenSDR pigtails have equal length | Measured on the 3D model; real cables need phase matching |
| Current per USB contact, voltage at each board | Calculated from loads, some of which are estimates |
| Antenna elements can cover their bands | Theoretical limit only; needs a VNA |
| Plate temperature | [Simulated](sim/results/summary.md) with the blowers' data-sheet curves; needs a prototype |
| Mac screws, feet and ports | Measured from Apple's photos of the 2021 body (±0.5 mm), assuming the 2026 body with the same published envelope and ports is the same. **Check with a caliper first.** |
| Screw holes on the Proxmark, Flipper Zero, hub, Wi-Fi and LoRa boards | Placeholders; measure the real boards |
| Receiver noise from switching converters, USB and Thunderbolt next to them | Converter ripple through the wiring is [simulated](sim/results/summary.md); radiated noise is not analysed |

## Simulations

[`sim/`](sim/README.md) simulates power, USB, antennas, interference, receivers, control software, heat, strength and the RFID coils from the numbers in `sled_config.py`. Its [results](sim/results/summary.md) show no open fault in the design. What a design change cannot remove:

- **The USB link may drop when the charger is pulled.** The boards stay powered, but without fast role swap in the Mac's port the Mac may lose and find them again. Try it on the real Mac.
- **The Wi-Fi adapter and the KrakenSDR software need Linux.** macOS has no driver for the MT7612U and KrakenRF ships no Mac version. A Linux machine on the Mac with USB passed through (OrbStack 2.2 or later) is the way; it is not tried with these boards. The modem's position and AT commands work natively through its USB-serial bridge.
- **The BLE sniffer misses packets while the Wi-Fi adapter transmits**: 20 dB between them, 30 dB wanted. Use 5 GHz Wi-Fi while sniffing.
- **Order the five KrakenSDR pigtails and the harness as matched sets.** Cables cut to ± 5 mm put 2 to 4° of error on the bearing.
- **Fold the blade before travelling.** About 40 N sideways at its tip breaks the radome.

## Credits and licences

The original design files and scripts in this repository are released under the [MIT licence](LICENSE). The repo also bundles third-party geometry, which stays under its own licence:

- **HackRF One hardware** © Great Scott Gadgets, [CERN-OHL-P-2.0](https://github.com/greatscottgadgets/hackrf/blob/master/hardware/hackrf-one/LICENSE). It is in `model/assets/hackrf-one.glb` and the `.blend`.
- **Flipper Zero 3D models** © Flipper Devices, [GPL-3.0](https://github.com/flipperdevices/flipperzero-3d-models/blob/master/LICENSE). It is in `model/assets/flipper-zero.glb` and the `.blend`.
- **KiCad 3D component models**, [CC-BY-SA 4.0 with the KiCad libraries exception](https://www.kicad.org/libraries/license/). These are embedded in the HackRF asset.
- KrakenSDR dimensions come from KrakenRF's published drawing. The drawing itself is not included.
- The studio HDRI used for the renders (`studio_small_09`) is from [Poly Haven](https://polyhaven.com), CC0. It is downloaded at render time and not stored in the repo.
