"""How hard the charger's power gate works while the charger steps up: python3 hardware/dock/gate_step.py

The LTC4364 charges the MOSFET's gate with about 20 uA into 6.8 nF, so the gate climbs 3 V per ms. USB lets a charger climb ten times faster.
In between the MOSFET carries the current with the voltage difference across it. It starts with 12 V of lead, the fully driven gate.
"""
SLEW, GATE, LEAD, THRESHOLD = 30.0, 20e-6 / 6.8e-9 / 1000, 12.0, 2.5         # V/ms the charger may do, V/ms of the gate, V, V
C_RAIL = 128e-6                                                             # F, polymer and ceramic capacitors behind the gate
LIMIT = 50e-3 / 8e-3                                                        # A, the LTC4364's current limit over 8 mohm

SOA = 50 * 7.4                                                              # W for 10 ms that the ISC035N10NM5LF2 stands at 50 V with its case at 25 degC (data sheet, table 1)
HOT = (175 - 100) / (175 - 25)                                              # what is left of that with the case at 100 degC


def step(v0, v1, load_w):
    """Peak power (W), energy (J) and time (ms) with more than 1 W in the MOSFET. The load takes constant power, as converters do."""
    dt, vin, out, gate = 0.002, v0, v0, v0 + LEAD
    peak = energy = busy = t = 0
    while t < 60:
        t += dt
        vin = min(v1, vin + SLEW * dt)
        gate = min(gate + GATE * dt, out + LEAD)
        load = load_w / out
        new = min(vin, max(out, min(gate - THRESHOLD, vin)), out + (LIMIT - load) / C_RAIL * dt / 1000)
        amps = max(0, C_RAIL * (new - out) / (dt / 1000) + load)
        out = new
        p = (vin - out) * amps
        peak, energy, busy = max(peak, p), energy + p * dt / 1000, busy + dt * (p > 1)
    return peak, energy, busy


if __name__ == "__main__":
    worst = 0
    print("step        load     peak   energy   time")
    for v0, v1 in ((5, 48), (5, 20), (20, 28), (20, 48), (28, 48)):
        for load in (0, 10, 30, 60):
            if load / v0 <= 5:
                p, e, ms = step(v0, v1, load)
                worst = max(worst, p)
                print(f"{v0:2} to {v1:2} V {load:4} W {p:6.0f} W {e * 1000:6.0f} mJ {ms:5.1f} ms")
    print(f"worst {worst:.0f} W; the MOSFET stands {SOA * HOT:.0f} W for 10 ms when hot")
    raise SystemExit(worst > SOA * HOT / 3)                                 # a factor of three in hand
