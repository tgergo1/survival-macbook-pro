"""Radio against radio: what each transmitter puts into every other receiver, converter
noise into the HF receiver, GNSS signal level, and link ranges. Uses s01 and s03."""
import json
import math

from common import RES, Report, plt
from params import C, P, ROOT

MM_ = json.loads((ROOT / "model/cable_lengths_mm.json").read_text())          # measured by build_sled.py
_ALL = {k: v + MM_["cover"].get(k, 0) for k, v in MM_.items() if isinstance(v, (int, float))}      # from each radio all the way to its antenna in the cover
PIG = {**{k: _ALL[k] for k in ("HackRF", "HackRF radio", "Airspy HF+", "LTE", "Wi-Fi A", "Wi-Fi B", "BLE", "LoRa", "GNSS")},
       "KrakenSDR": _ALL["Kraken CH0"], "Flipper Sub-GHz": _ALL["Flipper Zero Sub-GHz"]}
GD, LNA, FE = C.GUARD, C.GNSS_LNA, C.FRONT_END
F_LORA = sum(C.LORA_BANDS[C.LORA_REGION]) / 2


def coax(mm, mhz):
    fs = sorted(P["coax_db_m"])
    lf = math.log(mhz)
    for a, b in zip(fs, fs[1:]):
        if mhz <= b or b == fs[-1]:
            la, lb = math.log(P["coax_db_m"][a]), math.log(P["coax_db_m"][b])
            return math.exp(la + (lb - la) * (lf - math.log(a)) / (math.log(b) - math.log(a))) * mm / 1000


def friis(d, mhz, g=0.0):
    return g - 20 * math.log10(4 * math.pi * d * mhz * 1e6 / 299792458)


def table(t, mhz):
    """Straight lines between the points of a {MHz: value} table from a data sheet."""
    fs = sorted(t)
    if mhz <= fs[0]:
        return t[fs[0]]
    for a, b in zip(fs, fs[1:]):
        if mhz <= b:
            return t[a] + (t[b] - t[a]) * (mhz - a) / (b - a)
    return t[fs[-1]]


def front_end(mhz, amplifier=True, path="straight"):
    """The HackRF's front end from the antenna jack: (gain to the guard's detector, gain to the HackRF, noise figure of the whole
    chain), dB. path: straight, highpass or saw_1090."""
    f = lambda db: 10 ** (db / 10)
    sw = table(FE["switch"], mhz)
    way = 0 if path == "straight" else FE[path]
    if path == "saw_1090" and not FE["saw_band"][0] <= mhz <= FE["saw_band"][1]:
        way += FE["saw_stop"] if mhz <= 970 or 1150 <= mhz <= 1300 else 0          # elsewhere the data sheet promises nothing
    if path == "highpass" and mhz < FE["highpass_from"]:
        way += FE["highpass_stop"]
    before = coax(PIG["HackRF"], mhz) + 2 * sw + way
    g = table(FE["gain"], mhz) if amplifier else -table(FE["bypass"], mhz)
    nf_a = table(FE["nf"], mhz) if amplifier else -g
    after = GD["loss_db"] + coax(PIG["HackRF radio"], mhz)
    nf = before + 10 * math.log10(f(nf_a) + (f(FE["limiter"] + after + P["nf_db"]["HackRF"]) - 1) / f(g))
    return -before + g - FE["limiter"], -before + g - FE["limiter"] - after, nf


def main():
    r = Report("s04_interference", "Interference and links", "NEC2 couplings, link budgets, SPICE ripple spectrum")
    m = plt()
    cp = json.loads((RES / "s03_antennas.json").read_text())["values"]
    k, solo = cp["coupling_db"], cp["solo"]
    tx = P["tx_dbm"]
    rows = []

    def link(src, power, victim, mhz, c, limit, where):
        """Level at a receiver; for the HackRF, at its guard's detector (amplifier bypassed, as the dock sets it while a neighbour may
        transmit) and then at the radio. An open guard also bypasses the amplifier."""
        lvl = power - coax(PIG.get(src, 0), mhz) + c - coax(PIG[victim], mhz)
        row = dict(src=src, victim=victim, mhz=mhz, level=lvl, limit=limit, gsm=power == tx["GSM"])
        what, text, note = f"{src} transmitting into {victim}, {mhz:.0f} MHz", f"{lvl:+.0f} dBm at the receiver", where
        if victim == "HackRF":
            row["jack"] = lvl + coax(PIG[victim], mhz)
            det, _, _ = front_end(mhz, amplifier=False)
            lvl = row["level"] = row["jack"] + det
            row["opens_amplified"] = bool(row["jack"] + front_end(mhz)[0] > GD["trip_dbm"])
            if lvl > GD["trip_dbm"]:
                row["after"] = lvl - GD["isolation_db"] - GD["loss_db"]
                note += f"; for the first {(GD['trip_ns'] + GD['switch_ns']) / 1e3:.1f} us limiter and diodes hold it to {min(lvl - GD['loss_db'], GD['hold_dbm']):+.0f} dBm at most"
                text = f"{lvl:+.0f} dBm at the guard, which opens: {row['after']:+.0f} dBm at the HackRF"
            else:
                row["after"] = lvl - GD["loss_db"]
                text = f"{lvl:+.0f} dBm at the guard, {row['after']:+.0f} dBm at the HackRF"
        rows.append(row)
        final = row.get("after", lvl)
        r.add("FAULT" if final > limit else ("RISK" if final > limit - 3 else "OK"), what, text, f"{limit:+.0f} dBm before damage", note)

    hk = P["rx_max_dbm"]["HackRF"]
    link("Flipper Sub-GHz", tx["Flipper Sub-GHz"], "HackRF", 433.9, k["Flipper Sub-GHz>HackRF@434"], hk, "two whips 13 cm apart, both up")
    link("LoRa", tx["LoRa"], "HackRF", F_LORA, k[f"LoRa>HackRF@{F_LORA:.0f}"], hk, "stick-on antenna to whip")
    link("Wi-Fi B", tx["Wi-Fi"], "HackRF", 2442, k["Wi-Fi B>HackRF@2442"], hk, "stick-on antenna to whip")
    link("LTE", tx["LTE"], "HackRF", 836, k["LTE>HackRF@836"], hk, "stick-on antenna to whip")
    link("LTE", tx["GSM"], "HackRF", 836, k["LTE>HackRF@836"], hk, "2G fallback, 33 dBm, which the dock locks out")
    kr = max(k[f"LTE>Kraken CH{i}@836"] for i in range(5))
    link("LTE", tx["GSM"], "KrakenSDR", 836, kr, P["rx_max_dbm"]["KrakenSDR"], "the nearest array whip, 2G fallback")
    lv = tx["LTE"] - coax(PIG["LTE"], 836) + kr - coax(PIG["KrakenSDR"], 836)
    r.add("RISK" if lv > P["block_dbm"]["KrakenSDR"] else "OK", "direction finding while the modem transmits", f"{lv:+.0f} dBm at the KrakenSDR", f"{P['block_dbm']['KrakenSDR']:+.0f} dBm before it goes deaf",
          "the price of having every antenna in one cover: switch the modem off while you take bearings, or accept gaps")
    for src, f_ in (("Flipper Sub-GHz", 434), ("LoRa", round(F_LORA))):
        kr = max(k[f"{src}>Kraken CH{i}@{f_}"] for i in range(5))
        link(src, tx[src], "KrakenSDR", f_, kr, P["rx_max_dbm"]["KrakenSDR"], "the nearest array whip")
    link("Wi-Fi B", tx["Wi-Fi"], "BLE", 2442, k["Wi-Fi B>BLE@2442"], P["ble_max_dbm"], "at opposite sides of the cover")
    link("HackRF", tx["HackRF"], "BLE", 2442, k["HackRF>BLE@2442"], P["ble_max_dbm"], "")
    r.value("levels", rows)
    hk_rows = [q for q in rows if q["victim"] == "HackRF" and not q["gsm"]]
    r.add("INFO", "with the amplifier on, neighbours that open the guard when they transmit", ", ".join(q["src"] for q in hk_rows if q["opens_amplified"]) or "none", "",
          "so the dock switches the amplifier on only while none of them may transmit; the radio silence switch makes sure of it")
    for n in ("Wi-Fi A", "Wi-Fi B"):
        jack = tx["Wi-Fi"] - coax(PIG[n], 2442) + k[f"{n}>HackRF@2442"]
        at = jack + front_end(2442)[1]
        r.add("OK" if at < hk - 3 else "RISK", f"{n} transmits without permission while the HackRF's amplifier is on", f"{at:+.0f} dBm at the HackRF even if the guard does not act", f"{hk:+.0f} dBm before damage",
              "so the amplifier may run beside a Wi-Fi card that only listens. Until December 2026 the card's power alone kept it off")
    worst_amp = max(table(FE["gain"], f_) for f_ in FE["gain"]) - FE["limiter"]
    r.add("OK" if GD["trip_dbm"] - GD["loss_db"] <= P["rx_max_dbm"]["HackRF"] - 3 else "FAULT", "amplifier overdriven by an outside signal: level at the HackRF when the guard opens",
          f"{GD['trip_dbm'] - GD['loss_db']:+.1f} dBm", f"{P['rx_max_dbm']['HackRF']:+.0f} dBm before damage", f"the guard sits behind the amplifier's {worst_amp:.0f} dB; for the first {(GD['trip_ns'] + GD['switch_ns']) / 1e3:.1f} us limiter and diodes hold it to {GD['hold_dbm']:+.0f} dBm at most")
    nf = {}
    for name, mhz, path in (("aircraft, 1090 MHz filter", 1090, "saw_1090"), ("868 MHz, high-pass", 868, "highpass"), ("2.4 GHz, straight", 2442, "straight"), ("5.0 GHz, straight", 5000, "straight")):
        off, on = front_end(mhz, False, path)[2], front_end(mhz, True, path)[2]
        plain = P["nf_db"]["HackRF"] + coax(PIG["HackRF"] + PIG["HackRF radio"], mhz)          # the same cable without the front end
        nf[name] = dict(plain=plain, bypass=off, amplified=on)
        r.add("OK" if on < plain - 3 else "RISK", f"HackRF noise figure at the antenna jack: {name}", f"{on:.1f} dB with the amplifier, {off:.1f} dB bypassed", "3 dB better than the bare HackRF",
              f"bare HackRF {plain:.1f} dB; {10 ** ((plain - on) / 20):.1f} times the free-space range")
    r.value("hackrf_nf", nf)
    less, more = [q["bypass"] - q["plain"] for q in nf.values()], [q["plain"] - q["amplified"] for q in nf.values()]
    r.add("INFO", "price of the front end", f"with the amplifier bypassed the HackRF hears {min(less):.0f} to {max(less):.0f} dB less than on a plain cable", "",
          f"that is the case whenever a neighbour may transmit; 6 dB of it are the pads that protect it. With the amplifier on it hears {min(more):.0f} to {max(more):.0f} dB more")

    # GNSS: antenna, then the amplifier with its filters, then half a metre of thin coax and the modem
    loss = coax(PIG["GNSS"], 1575)
    f_ = lambda db: 10 ** (db / 10)
    nf = 10 * math.log10(f_(LNA["nf"]) + (f_(loss + P["nf_db"]["GNSS"]) - 1) / f_(LNA["gain"]))
    most = LNA["p1db_out"] - LNA["gain"]                       # the level that overloads the patch's amplifier in band
    g_in = tx["LoRa"] - coax(PIG["LoRa"], F_LORA) + k[f"LoRa>GNSS@{F_LORA:.0f}"] - P["patch_off_band_db"]
    g = g_in + LNA["gain"] - LNA["reject"] - loss
    r.add("OK" if g_in < most - 3 and g < P["block_dbm"]["GNSS"] else "RISK", "GNSS while LoRa transmits", f"{g_in:.0f} dBm at the patch's amplifier, {g:.0f} dBm behind its filter",
          f"{most:+.0f} dBm at the amplifier, {P['block_dbm']['GNSS']:.0f} dBm blocking at the modem", "the position may pause for the length of a LoRa packet; the patch's data sheet names no damage limit")
    w_in = tx["Wi-Fi"] - coax(PIG["Wi-Fi B"], 2442) + k["Wi-Fi B>GNSS@2442"] - P["patch_off_band_db"]
    r.add("OK" if w_in < most - 3 else "RISK", "GNSS while Wi-Fi transmits", f"{w_in:.0f} dBm at the amplifier, {w_in + LNA['gain'] - LNA['reject'] - loss:.0f} dBm behind its filter", f"{most:+.0f} dBm at the amplifier")
    h2 = -36 + k["LTE>GNSS@1575"]
    floor = -174 + 60 + nf
    r.add("INFO" if C.LORA_REGION == "EU868" else "RISK", "LTE band 13/14 second harmonic on GPS L1", f"up to {h2 - floor:.0f} dB over the noise", "0 dB",
          "at the -36 dBm legal spurious limit; only the North American bands 13 and 14 do this, no filter can remove it, more distance to the LTE antenna can")
    cn0 = -128.5 + C.PRODUCTS[C.GNSS_PATCH["product"]]["zenith_dbic"] - 3 + 174 - nf          # the patch overhead, 3 dB less lower down
    lvl = cn0 - 174 + P["nf_db"]["GNSS"]                       # what a bare receiver would need to see for the same quality
    r.add("OK" if lvl > -138 else "RISK", "GNSS signal quality with the bought active patch", f"C/N0 {cn0:.0f} dB-Hz, as good as {lvl:.0f} dBm at the modem", "-146 dBm to acquire (EG25-G), 8 dB margin",
          f"open sky; system noise figure {nf:.1f} dB. Without the amplifier the {PIG['GNSS']:.0f} mm coax would cost {loss:.1f} dB")
    r.value("gnss_cn0", cn0)

    # converter ripple against the HF receiver's floor
    hv = json.loads((RES / "s01_power.json").read_text())["values"]["harmonics_airspy_v"]
    need = {n: 10 * math.log10(max(v, 1e-12) ** 2 / 100 * 1e3) - P["airspy_mds_dbm"] for n, v in hv.items()}
    worst = max(need, key=need.get)
    have = P["board_supply_rejection_db"]
    r.add("OK" if need[worst] < have - 20 else "RISK", "5 V converter ripple into the Airspy HF+",
          f"needs {need[worst]:.0f} dB of isolation at {int(worst) * P['conv5_f'] / 1e6:.1f} MHz", f"{have:.0f} dB assumed",
          f"{sum(v > have for v in need.values())} of {len(need)} harmonics up to 10 MHz would be heard; conducted path only, radiated pickup is not modelled")
    r.value("isolation_needed_db", need)

    # ranges
    def rng(ptx, gt, gr, mhz, sens, n=2.0):
        return 10 ** ((ptx + gt + gr + friis(1, mhz) - sens) / (10 * n))
    set_ = C.LORA_TX_DBM[C.LORA_REGION]
    lo = set_ - coax(PIG["LoRa"], F_LORA) + solo["LoRa"]["total_eff_db"]
    cap_ = 14 if C.LORA_REGION == "EU868" else 30
    r.add("OK" if lo <= cap_ else "RISK", f"LoRa radiated power, SX1262 set to {set_} dBm ({C.LORA_REGION})", f"{lo:.0f} dBm", f"{cap_} dBm", "the levels above assume its full 22 dBm, in case the setting is lost")
    e = solo["BLE"]["total_eff_db"] - coax(PIG["BLE"], 2442)
    r.add("INFO", "BLE sniffer range, phone at 0 dBm", f"{rng(0, 0, e, 2442, -95 + 0, 2.7):.0f} m indoors", "", "path-loss exponent 2.7, -95 dBm sensitivity")
    for n in ("Wi-Fi A", "Wi-Fi B"):
        e = solo[n]["total_eff_db"] - coax(PIG[n], 2442)
        r.add("INFO", f"{n}: loss from radio to air", f"{-e:.1f} dB", "", f"{coax(PIG[n], 2442):.1f} dB of it in the {PIG[n]:.0f} mm coax ({coax(PIG[n], 5500):.1f} dB at 5.5 GHz)")

    fig, ax = m.subplots(1, 2, figsize=(11, 3.6))
    lab = [f"{q['src']} → {q['victim']}, {q['mhz']:.0f} MHz" + (" (2G)" if q.get("gsm") else "") for i, q in enumerate(rows)]
    y = range(len(rows))
    ax[0].barh(y, [q["level"] + 40 for q in rows], left=-40, color=["#d9a22b" if "after" in q and q["level"] > GD["trip_dbm"] else "#2a78d6" for q in rows], height=.55)
    ax[0].plot([q["limit"] for q in rows], y, "|", color="#222", ms=14, mew=2, label="damage limit")
    ax[0].set(title="Level when a neighbour transmits (yellow: the guard opens)", xlabel="dBm", xlim=(-40, 15))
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
