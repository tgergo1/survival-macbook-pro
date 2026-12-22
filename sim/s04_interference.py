"""Radio against radio: what each transmitter puts into every other receiver, converter
noise into the HF receiver, GNSS signal level, and link ranges. Uses s01 and s03."""
import json
import math

from common import RES, Report, plt
from params import P

# pigtail lengths measured in the model, radio to jack or blade element, mm
PIG = {"HackRF": 308.2, "Airspy HF+": 196.7, "KrakenSDR": 347.5, "LTE": 279.7, "Flipper Sub-GHz": 82.7,
       "Wi-Fi A": 307.6, "Wi-Fi B": 481.1, "BLE": 455.3, "LoRa": 277.3, "GNSS": 667.4}


def coax(mm, mhz):
    fs = sorted(P["coax_db_m"])
    lf = math.log(mhz)
    for a, b in zip(fs, fs[1:]):
        if mhz <= b or b == fs[-1]:
            la, lb = math.log(P["coax_db_m"][a]), math.log(P["coax_db_m"][b])
            return math.exp(la + (lb - la) * (lf - math.log(a)) / (math.log(b) - math.log(a))) * mm / 1000


def friis(d, mhz, g=0.0):
    return g - 20 * math.log10(4 * math.pi * d * mhz * 1e6 / 299792458)


def main():
    r = Report("s04_interference", "Interference and links", "NEC2 couplings, link budgets, SPICE ripple spectrum")
    m = plt()
    cp = json.loads((RES / "s03_antennas.json").read_text())["values"]
    k, solo = cp["coupling_db"], cp["solo"]
    tx = P["tx_dbm"]
    rows = []

    def link(src, power, victim, mhz, c, limit, where):
        lvl = power - coax(PIG.get(src, 0), mhz) + c - coax(PIG[victim], mhz)
        rows.append(dict(src=src, victim=victim, mhz=mhz, level=lvl, limit=limit))
        v = "FAULT" if lvl > limit else ("RISK" if lvl > limit - 6 else "OK")
        r.add(v, f"{src} transmitting into {victim}, {mhz:.0f} MHz", f"{lvl:+.0f} dBm at the receiver", f"{limit:+.0f} dBm before damage", where)

    hk = P["rx_max_dbm"]["HackRF"]
    link("Flipper Sub-GHz", tx["Flipper Sub-GHz"], "HackRF", 433.9, k["Flipper Sub-GHz>HackRF@434"], hk, "jacks 33 mm apart")
    link("LoRa", tx["LoRa"], "HackRF", 868, k["LoRa>HackRF@868"], hk, "blade to whip")
    link("LoRa", tx["LoRa"], "HackRF", 915, k["LoRa>HackRF@915"], hk, "blade to whip")
    link("Wi-Fi B", tx["Wi-Fi"], "HackRF", 2442, k["Wi-Fi B>HackRF@2442"], hk, "blade to whip")
    d = P["lte_ext_m"]
    link("LTE", tx["LTE"], "HackRF", 836, friis(d, 836, 2), hk, f"LTE antenna {d:.0f} m away")
    link("LTE", tx["GSM"], "HackRF", 836, friis(d, 836, 2), hk, "2G fallback, 33 dBm; the modem can be locked to LTE by an AT command")
    link("LTE", tx["GSM"], "KrakenSDR", 836, friis(2 * d, 836, 2), P["rx_max_dbm"]["KrakenSDR"], "array 2 m away, assumed")
    link("Wi-Fi B", tx["Wi-Fi"], "BLE", 2442, k["Wi-Fi B>BLE@2442"], P["ble_max_dbm"], "elements 11 mm apart on the blade")
    link("HackRF", tx["HackRF"], "BLE", 2442, k["HackRF>BLE@2442"], P["ble_max_dbm"], "")
    r.value("levels", rows)

    g = tx["LoRa"] - coax(PIG["LoRa"], 868) + k["LoRa>GNSS@868"] - coax(PIG["GNSS"], 868)
    r.add("OK" if g < P["block_dbm"]["GNSS"] else "RISK", "GNSS while LoRa transmits", f"{g:.0f} dBm at the receiver", f"{P['block_dbm']['GNSS']:.0f} dBm blocking", "blocking level is typical, without a filter")
    h2 = -36 + friis(d, 1575, 0)
    floor = -174 + 60 + P["nf_db"]["GNSS"]
    r.add("RISK", "LTE band 13/14 second harmonic on GPS L1", f"up to {h2 - floor:.0f} dB over the noise", "0 dB",
          "at the -36 dBm legal spurious limit; real modems are cleaner, and only North American bands 13 and 14 do this")
    s = solo["GNSS"]
    lvl = -128.5 + s["upper_gain_db"] - 3 - coax(PIG["GNSS"], 1575)
    cn0 = lvl + 174 - P["nf_db"]["GNSS"]
    r.add("RISK" if lvl < -138 else "OK", "GNSS signal at the modem without an amplifier", f"{lvl:.0f} dBm, C/N0 {cn0:.0f} dB-Hz", "-146 dBm to acquire (EG25-G)",
          f"open sky; only {lvl + 146:.0f} dB above the limit, so trees or a window can stop a first fix. An LNA at the element wins back about {coax(PIG['GNSS'], 1575) + 1.5:.0f} dB")
    r.value("gnss_cn0", cn0)

    # converter ripple against the HF receiver's floor
    hv = json.loads((RES / "s01_power.json").read_text())["values"]["harmonics_airspy_v"]
    need = {n: 10 * math.log10(max(v, 1e-12) ** 2 / 100 * 1e3) - P["airspy_mds_dbm"] for n, v in hv.items()}
    worst = max(need, key=need.get)
    have = P["board_supply_rejection_db"]
    r.add("OK" if need[worst] < have - 20 else "RISK", "5 V converter ripple into the Airspy HF+",
          f"needs {need[worst]:.0f} dB of isolation at {int(worst) * .4:.1f} MHz", f"{have:.0f} dB assumed",
          f"{sum(v > have for v in need.values())} of {len(need)} harmonics up to 10 MHz would be heard; conducted path only, radiated pickup is not modelled")
    r.value("isolation_needed_db", need)

    # ranges
    def rng(ptx, gt, gr, mhz, sens, n=2.0):
        return 10 ** ((ptx + gt + gr + friis(1, mhz) - sens) / (10 * n))
    lo = tx["LoRa"] - coax(PIG["LoRa"], 868) + solo["LoRa"]["total_eff_db"]
    r.add("INFO", "LoRa radiated power", f"{lo:.0f} dBm", "14 dBm in most EU 868 MHz channels", "turn the SX1262 down in the EU")
    e = solo["BLE"]["total_eff_db"] - coax(PIG["BLE"], 2442)
    r.add("INFO", "BLE sniffer range, phone at 0 dBm", f"{rng(0, 0, e, 2442, -95 + 0, 2.7):.0f} m indoors", "", "path-loss exponent 2.7, -95 dBm sensitivity")
    for n in ("Wi-Fi A", "Wi-Fi B"):
        e = solo[n]["total_eff_db"] - coax(PIG[n], 2442)
        r.add("INFO", f"{n}: loss from radio to air", f"{-e:.1f} dB", "", f"{coax(PIG[n], 2442):.1f} dB of it in the {PIG[n]:.0f} mm coax ({coax(PIG[n], 5500):.1f} dB at 5.5 GHz)")

    fig, ax = m.subplots(1, 2, figsize=(11, 3.6))
    lab = [f"{q['src']} → {q['victim']}, {q['mhz']:.0f} MHz" + (" (2G)" if i in (5, 6) else "") for i, q in enumerate(rows)]
    y = range(len(rows))
    ax[0].barh(y, [q["level"] + 40 for q in rows], left=-40, color=["#c23b3b" if q["level"] > q["limit"] else "#2a78d6" for q in rows], height=.55)
    ax[0].plot([q["limit"] for q in rows], y, "|", color="#222", ms=14, mew=2, label="damage limit")
    ax[0].set(title="Level at the receiver when a neighbour transmits", xlabel="dBm", xlim=(-40, 15))
    ax[0].set_yticks(list(y), lab)
    ax[0].invert_yaxis()
    ax[0].legend(loc="upper left", bbox_to_anchor=(-.02, -.12))
    ax[1].bar([int(n) * .4 for n in need], list(need.values()), width=.25)
    ax[1].axhline(have, color="#222", lw=1)
    ax[1].annotate("assumed isolation", (6.6, have + 2))
    ax[1].set(title="Isolation needed to hide 5 V ripple from the HF receiver", xlabel="MHz", ylabel="dB", ylim=(0, 120))
    fig.tight_layout()
    fig.savefig(RES / "interference.png")
    r.save()


if __name__ == "__main__":
    main()
