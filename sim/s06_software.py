"""Software: the dock's control logic run against a simulated charger, Mac, boards and plate
through hundreds of random days with faults; then which host software exists for the Mac."""
from concurrent.futures import ProcessPoolExecutor

import numpy as np

import dock_fw
from common import RES, Report, plt
from params import C, P

DT = 5e-3
OPT = [k for k in C.POWER_W if k not in dock_fw.ALWAYS]


def day(seed, sequenced=True, interlock=True, gsm=False, reserve=False, seconds=60, trace=False):
    """One random scenario: chargers swapped and pulled, boards switched, radios transmitting, fan failing.
    gsm: the modem transmits in 2G, whose bursts are far shorter than a tick, so the peak counts for the whole tick.
    reserve: the control logic budgets for those bursts."""
    rng = np.random.default_rng(seed)
    d = dock_fw.Dock(sequenced, interlock, reserve)
    n = int(seconds / DT)
    ev = np.sort(rng.integers(50, n, rng.integers(4, 12)))
    charger = int(rng.choice(C.POWER["chargers_w"]))
    want = set(rng.choice(OPT, rng.integers(3, len(OPT) + 1), replace=False))
    accepted, mac_w, timer = None, 0.0, None
    offered = None
    plate = float(rng.uniform(25, 45))
    room, fan_ok = float(rng.uniform(15, 35)), rng.random() > .15
    cap, ua0, ua1 = 60.0, C.THERMAL["plate_ua"], 0.95      # J/K shortened 15-fold so that a minute covers a warm-up
    on_since, bad = {}, dict(over=0.0, over_peak=0.0, burnt=0, battery=0.0, hot=0.0, toggles=0)
    prev = set()
    log = []
    tx_now, exposed = set(), True
    ei = 0
    for t in range(n):
        while ei < len(ev) and ev[ei] == t:
            ei += 1
            k = rng.integers(5)
            if k == 0:
                charger = 0
            elif k == 1:
                charger = int(rng.choice(C.POWER["chargers_w"]))
            elif k == 2:
                want ^= {str(rng.choice(OPT))}
            elif k == 3:
                exposed = not exposed
            else:
                tx_now = {b for b in sorted(dock_fw.TX_RISK) if rng.random() < .6}
        on, offer, fan, tx = d.step(charger, accepted, want, plate, tx_now, exposed)
        # the Mac: takes 50 to 300 ms to obey a new offer, and draws all it is given
        if offer != offered:
            offered, timer = offer, int(rng.uniform(.05, .3) / DT)
        if offer is None:                 # the dock has switched its 28 V output off
            accepted, mac_w, timer = None, 0.0, None
        elif timer is not None:
            timer -= 1
            if timer <= 0:
                accepted, timer = offered, None
                mac_w = min(offered[0] * offered[1], C.POWER["mac_max_w"]) if offered else 0.0
        load = 0.0
        for b in on:
            if b not in prev:
                on_since[b] = t
                bad["toggles"] += 1
            load += C.POWER_W[b] * (1.25 if t - on_since[b] < 40 else 1.0)    # 25 % start-up surge for 0.2 s
        prev = set(on)
        load *= 1 + .03 * np.sin(t * .37)
        peak = load + (dock_fw.GSM_PEAK_W - C.POWER_W[dock_fw.LTE] if gsm and dock_fw.LTE in tx else 0.0)
        if charger:
            draw, lim = C.POWER["overhead_w"] + peak / C.POWER["eff_5v"] + mac_w / C.POWER["eff_mac"], charger
        else:
            draw, lim = peak / C.POWER["eff_backfeed"], C.POWER["mac_tb_source_w"]
        if draw > lim * 1.001:
            bad["over" if charger else "battery"] += DT
            bad["over_peak"] = max(bad["over_peak"], draw / lim)
        if tx and exposed and "HackRF (RX)" in on:
            bad["burnt"] += 1
        heat = load + (mac_w * .03 if charger else 0)
        air = fan if fan_ok else 0.0
        plate += (heat - (ua0 + ua1 * air) * (plate - room)) / cap * DT
        bad["hot"] = max(bad["hot"], plate)
        if trace:
            log.append((t * DT, draw, lim, mac_w, load, plate, fan))
    bad["fan_ok"] = bool(fan_ok)
    return (bad, np.array(log)) if trace else bad


def sweep(args):
    lo, hi, *mode = args
    return [day(s, *mode) for s in range(lo, hi)]


def script(sequenced):
    """A fixed story on a 65 W charger: everything but the KrakenSDR is on, then it is switched on."""
    d = dock_fw.Dock(sequenced)
    want, acc, offered, timer, mac = set(OPT) - {dock_fw.KRAKEN}, None, None, None, 0.0
    out, since, prev = [], {}, set()
    for t in range(1400):
        if t == 800:
            want = set(OPT)
        on, offer, *_ = d.step(65, acc, want, 35.0, set(), False)
        if offer != offered:
            offered, timer = offer, 50
        if timer is not None:
            timer -= 1
            if timer == 0:
                acc, timer, mac = offered, None, offered[0] * offered[1]
        for b in on - prev:
            since[b] = t
        prev = set(on)
        load = sum(C.POWER_W[b] * (1.25 if t - since[b] < 40 else 1) for b in on)
        out.append((t * DT - 4, 1 + load / .92 + mac / .97, mac))
    return np.array(out)


# macOS support on Apple Silicon: (what, verdict, status, way out)
HOST = [
    ("HackRF tools, SoapySDR, GQRX", "OK", "native, through libusb", ""),
    ("Airspy HF+ library, SDR++", "OK", "native; the maker lists Mac", ""),
    ("Proxmark3 and Flipper Zero clients, LoRa node", "OK", "USB serial, driver built into macOS", ""),
    ("nRF52840 sniffer in Wireshark", "OK", "USB serial and a Python plug-in", ""),
    ("KrakenSDR direction finding", "RISK", "Linux only: the maker offers Raspberry Pi images, a VirtualBox image and Linux scripts", "run it in a Linux virtual machine on the Mac"),
    ("LTE data", "RISK", "no Quectel driver for macOS; works as a USB network card in ECM mode", "set AT+QCFG=\"usbnet\",1 once from Linux"),
    ("LTE modem's GNSS and AT port", "FAULT", "needs a vendor serial driver that does not exist for macOS, so the Mac cannot read the position", "Linux virtual machine, or a USB-serial GNSS receiver"),
    ("Wi-Fi adapter (MT7612U)", "FAULT", "ALFA's driver list ends at macOS 10.14, so none for a 2026 Mac", "Linux virtual machine, where the driver is in the kernel"),
]


def main():
    r = Report("s06_software", "Software", "dock control logic against a simulated plant; macOS support from the makers' pages (Airspy, KrakenRF, Quectel, ALFA), the others not looked up")
    m = plt()
    N = 240
    jobs = [(i, i + 30, True, True) for i in range(0, N, 30)] + [(i, i + 30, False, True) for i in range(0, 120, 30)] + [(i, i + 30, True, False) for i in range(0, 60, 30)]
    jobs += [(i, i + 30, True, True, True, res) for res in (False, True) for i in range(0, N, 30)]
    with ProcessPoolExecutor(4) as ex:
        res = list(ex.map(sweep, jobs))
    good, naive, nolock = sum(res[:8], []), sum(res[8:12], []), sum(res[12:14], [])
    gsm, gsm_res = sum(res[14:22], []), sum(res[22:], [])
    k = lambda rows, key: sum(1 for q in rows if q[key] > 0)
    r.add("RISK" if k(naive, "over") else "OK", "switching boards and the Mac's share at the same moment (the README's wording)",
          f"charger overdrawn in {k(naive, 'over')} of {len(naive)} random runs, up to {max(q['over_peak'] for q in naive) * 100:.0f} % of its rating", "never")
    r.add("OK" if not k(good, "over") else "FAULT", "proposed order, modem locked to LTE: shrink the Mac's share, wait, then add one board", f"overdrawn in {k(good, 'over')} of {len(good)} runs", "never")
    r.add("OK" if not k(good, "battery") else "RISK", "on the Mac's battery, drawing more than 15 W", f"{k(good, 'battery')} of {len(good)} runs, longest {max(q['battery'] for q in good) * 1e3:.0f} ms", "never",
          f"needs 10 % headroom on the Mac's port as well; without it (power_plan.py as it is) {k(naive, 'battery')} of {len(naive)} runs overdraw it")
    top = lambda rows: max(q["over_peak"] for q in rows) * 100
    over = lambda rows: f"charger {k(rows, 'over')}, battery {k(rows, 'battery')} of {len(rows)} runs" + (f", up to {top(rows):.0f} % of the limit" if top(rows) else "")
    r.add("RISK" if k(gsm, "over") + k(gsm, "battery") else "OK", "same logic if the modem falls back to 2G: bursts overdraw", over(gsm), "never",
          f"0.6 ms peaks of {dock_fw.GSM_PEAK_W:.1f} W against {C.POWER_W[dock_fw.LTE]:.0f} W budgeted; lock the modem to LTE, or budget for the peak")
    r.add("OK" if not k(gsm_res, "over") + k(gsm_res, "battery") else "RISK", "2G allowed, its burst peak reserved in the budget", over(gsm_res), "never")
    r.add("FAULT" if k(nolock, "burnt") else "OK", "without a transmit lock, a neighbour transmits into the live HackRF", f"{k(nolock, 'burnt')} of {len(nolock)} runs", "never",
          "nothing in the design prevents this today")
    r.add("OK" if not k(good, "burnt") else "FAULT", "with the proposed transmit lock", f"{k(good, 'burnt')} of {len(good)} runs", "never")
    ft = [q["hot"] for q in good if not q["fan_ok"]]
    r.add("OK" if max(ft) < 75 else "RISK", "fan fails at random", f"plate peaks at {max(ft):.0f} C in {len(ft)} runs, shedding boards", "75 C", "lumped plate; s07 has the detailed map")
    r.value("runs", dict(good=len(good), naive=len(naive), nolock=len(nolock), gsm=len(gsm), gsm_reserved=len(gsm_res)))
    for what, v, status, fix in HOST:
        r.add(v, f"on macOS: {what}", status, "", fix)
    a, b = script(False), script(True)
    fig, ax = m.subplots(1, 2, figsize=(10, 3.1), sharey=True)
    for x, s, t in ((ax[0], a, "Everything at once"), (ax[1], b, "Proposed order")):
        x.plot(s[:, 0], s[:, 1], label="drawn from the charger")
        x.plot(s[:, 0], s[:, 2], label="offered to the Mac", lw=1)
        x.axhline(65, color="#c23b3b", lw=1, ls="--")
        x.set(title=f"{t}: KrakenSDR switched on at 0 s, 65 W charger", xlabel="s", xlim=(-1, 3))
        x.title.set_fontsize(8.5)
    ax[0].set_ylabel("W")
    ax[0].legend(loc="lower left")
    fig.tight_layout()
    fig.savefig(RES / "software.png")
    r.save()


if __name__ == "__main__":
    main()
