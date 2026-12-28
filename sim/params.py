"""Every number the simulations need that is NOT in scripts/sled_config.py.

Geometry and power budgets come from sled_config.py. Each value here says where it
comes from: D = datasheet or maker's page, S = standard, T = typical for the part class,
A = assumption. Change a value here and re-run sim/run_all.py.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import sled_config as C  # noqa: E402,F401

P = {}
BASIS = {}


def p(name, value, basis, why):
    assert name not in P, name
    P[name] = value
    BASIS[name] = (basis, why)


# ---------------------------------------------------------------- converters: TI LM5177 controllers (sled_config BOARDS);
# their coils and MOSFETs are typical parts of the size drawn
p("conv5_f", 400e3, "T", "switching frequency of the 5.2 V converter, Hz (LM5177: up to 600 kHz)")
p("conv5_l", 2.2e-6, "D", "its inductor, H: Vishay IHLP-5050CE-ER; hardware/dock/converters.py looks at each converter's loop")
p("conv5_dcr", 0.008, "D", "winding resistance, ohm")
p("conv5_isat", 29.0, "D", "saturation current, A")
p("conv5_cout", 970e-6, "T", "output capacitance, F: 6 x 100 uF ceramic after DC-bias derating and 2 x 330 uF polymer")
p("conv5_rds", 0.0094, "D", "on-resistance of each MOSFET when warm, ohm: Infineon BSZ070N08LS5")
p("convm_f", 400e3, "T", "switching frequency of the Mac's converter, Hz")
p("convm_l", 4.7e-6, "T", "its inductor, H: the same series")
p("convm_dcr", 0.015, "D", "winding resistance, ohm")
p("convm_isat", 24.0, "D", "saturation current, A")
p("convm_cout", 68e-6, "T", "output capacitance at 28 V, F: 6 x 10 uF ceramic after DC-bias derating and 2 x 22 uF polymer")
p("convm_rds", 0.0094, "D", "on-resistance of each MOSFET when warm, ohm")
p("convm_rout", 0.015, "T", "port switches and sense resistor on the way to the Mac, ohm")
p("or_ohm", 0.010, "T", "one ideal diode of the input OR, ohm")
p("efuse_ohm", 0.070, "D", "in each Mac port's 5 V path, ohm: two 9.4 mohm MOSFETs, the second barrier's 35 mohm one (warm) and a 17 mohm shunt")
p("loadswitch_ms", 1.0, "T", "soft-start time of a load switch, ms")
p("board_cin", 100e-6, "A", "input capacitance of each board, F")
p("cout_esl", 0.4e-9, "T", "stray inductance of the 5 V output capacitors in parallel, H")
p("airspy_filter_l", 4.7e-6, "T", "coil in the Airspy's 5 V on the hub board, 4 x 4 mm, H")
p("airspy_filter_r", 0.06, "T", "its winding resistance, ohm")
p("airspy_filter_c", 22e-6, "T", "ceramic capacitor behind it, F")
p("board_esr", 0.010, "T", "series resistance of each board's input capacitors, ohm")
p("board_esl", 2.0e-9, "T", "their stray inductance, H")
p("cable_ohm", 0.10, "S", "charger cable round trip at 5 A, ohm (USB-C allows 0.75 V at 5 A = 0.15)")
p("pd_tol", 0.05, "S", "USB PD fixed-supply voltage tolerance")
p("uvlo_5v", 4.40, "S", "lowest input a bus-powered USB device must accept, V")
p("mac_port_v", (4.75, 5.0, 5.25), "S", "Mac port VBUS while sourcing 5 V / 3 A: min, nominal, max")
p("lte_burst_a", 2.0, "D", "EG25-G peak supply current at 3.8 V, GSM burst (hardware design V1.6 table 33)")
p("lte_vbat_min", 3.3, "D", "EG25-G lowest supply voltage")
p("lte_conv_eff", 0.90, "T", "modem carrier 5 V to 3.8 V converter efficiency")
p("lte_conv_vin", 4.1, "T", "lowest input at which a buck can still make 3.8 V for the modem, V")
p("lte_conv_c", 200e-6, "T", "capacitance at the modem's 5 V input, F")

# ---------------------------------------------------------------- USB
p("flex_er", 3.4, "T", "polyimide relative permittivity")
p("flex_h", 0.050, "T", "signal layer to ground plane in a 0.15 mm two-layer flex, mm")
p("flex_cu", 0.035, "D", "copper thickness, mm (sled_config FFC)")
p("flex_cover", 0.025, "T", "coverlay over the signal layer, mm")
p("hs_rate", 480e6, "S", "USB 2.0 high-speed bit rate")
p("hs_swing", 0.400, "S", "high-speed driver differential amplitude, V")
p("hs_eye", 0.150, "S", "receiver eye opening needed each way, V (USB 2.0 template 4 inner limit)")
p("bulk_pkts", 11, "T", "512-byte bulk packets an xHCI host really fits in one 125 us microframe (13 is the USB limit)")
p("rate_hackrf", 40e6, "D", "HackRF at 20 Msample/s, 8-bit I/Q, byte/s")
p("rate_kraken", 24e6, "D", "KrakenSDR 5 x 2.4 Msample/s, 8-bit I/Q, byte/s")
p("rate_airspy", 1.475e6 * 4, "D", "Airspy HF+ Discovery at its top rate, 1475 ksample/s, 16-bit I/Q, byte/s")
p("rate_lte", 150e6 / 8, "D", "LTE Cat 4 peak download, byte/s")

# ---------------------------------------------------------------- radios
p("coax_db_m", {100: 1.1, 433: 2.4, 868: 3.4, 1090: 3.9, 1575: 4.8, 2450: 6.1, 5500: 9.6}, "T",
  "1.13 mm micro-coax loss, dB/m by MHz")
p("tx_dbm", {"LTE": 23.0, "GSM": 33.0, "LoRa": 22.0, "Wi-Fi": 20.0, "Flipper Sub-GHz": 12.0, "HackRF": 15.0}, "D",
  "transmit power at each radio's port (EG25-G, SX1262, CC1101, HackRF FAQ; Wi-Fi typical)")
p("rx_max_dbm", {"HackRF": -5.0, "Airspy HF+": 10.0, "KrakenSDR": 10.0}, "D",
  "highest RF input before damage (HackRF FAQ, Airspy page; KrakenSDR: tuner absolute maximum, typical figure)")
p("nf_db", {"HackRF": 11.0, "KrakenSDR": 4.5, "LoRa": 6.0, "Wi-Fi": 6.0, "BLE": 8.0, "GNSS": 3.0, "LTE": 6.0}, "T",
  "receiver noise figure, dB")
p("block_dbm", {"HackRF": -35.0, "KrakenSDR": -30.0, "Airspy HF+": -10.0, "GNSS": -40.0}, "T",
  "out-of-band level at which each receiver starts to lose sensitivity, dBm at mid gain")
p("patch_off_band_db", 15.0, "A", "what a small GPS patch loses far outside its band, before its amplifier")
p("loop_d", .64, "D", "YouLoop: 2 m of RG402 as a circle, m (Airspy)")
p("rg402_r", 1.79e-3, "D", "RG402 outer radius, m")
p("mac_battery_wh", 100.0, "D", "battery of the 16-inch MacBook Pro, Wh (Apple)")
p("mac_use_w", 12.0, "A", "the Mac's own draw in light use, screen on, W")
p("bank_wh", 99.0, "A", "largest power bank airlines allow without asking, Wh")
p("ble_max_dbm", 10.0, "D", "nRF52840 absolute maximum RF input (Nordic product specification)")
p("airspy_mds_dbm", -140.0, "D", "Airspy HF+ Discovery smallest signal in 500 Hz")
p("board_supply_rejection_db", 80.0, "A", "5 V input to antenna input of a de-cased receiver: regulator plus layout")
p("copper_sigma", 5.8e7, "S", "copper conductivity, S/m")

# ---------------------------------------------------------------- thermal
p("k_al", 167.0, "S", "6061-T6 conductivity, W/mK")
p("k_pad", 8.0, "D", "thermal putty conductivity, W/mK (t-Global TG-N8000)")
p("k_hp", 8000.0, "T", "effective conductivity of a working heat pipe over its section, W/mK")
p("hp_limit_w", 9.0, "A", "heat one 5 mm pipe flattened to 1.7 mm can carry lying flat, W (round 5 mm pipes: roughly 20 W)")
p("h_out", 7.0, "T", "natural convection plus radiation from the anodised outside, W/m2K")
p("k_air", 0.027, "S", "still air, W/mK")
p("k_fr4", 12.0, "T", "in-plane conductivity of a 4-layer board, W/mK")
p("mac_bottom", 38.0, "A", "temperature of the Mac's underside under load, C")
p("ambient", 25.0, "A", "room temperature, C")

# ---------------------------------------------------------------- mechanics
p("E_al", 69e3, "S", "6061-T6 Young's modulus, MPa")
p("yield_al", 240.0, "S", "6061-T6 minimum yield, MPa")
p("E_gf", 22e3, "T", "glass-fibre epoxy skin, Young's modulus, MPa")
p("G_foam", 28.0, "T", "75 kg/m3 rigid PVC foam, shear modulus, MPa")
p("yield_whip", 500.0, "A", "drawn stainless whip tube, yield, MPa")
p("m2_a2_70_n", 2.07 * 450 , "S", "M2 A2-70 bolt: stress area 2.07 mm2 x 450 MPa yield, N")
p("drop_g", 60.0, "A", "equivalent static load of a 10 cm bump on a desk, g")
