"""Software: the dock's control logic run against a simulated charger, Mac, boards and plate
through hundreds of random days with faults; then which host software exists for the Mac."""
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from common import RES, Report, plt
from params import C, P
import dock_logic  # in scripts/, which params puts on the path

DT = 5e-3
OPT = [k for k in C.POWER_W if k not in dock_logic.ALWAYS]


H = C.HOLDUP_CELLS
N_STR = len(H["strings_y0"])
C_OLD, R_OLD = H["farad"] / H["series"] * N_STR * H["aged_c"], H["ohm"] * H["series"] / N_STR * H["aged_r"]      # the store at the end of its life


def day(seed, sequenced=True, interlock=True, gsm=False, reserve=False, seconds=60, trace=False):
    """One random scenario: chargers swapped and pulled, boards switched, radios transmitting, fan failing.
    gsm: the modem transmits in 2G, whose bursts are far shorter than a tick, so the peak counts for the whole tick.
    reserve: the control logic budgets for those bursts. After every pulled charger the Mac's port needs 0.15 to 1.3 s to turn
    round; until then the sled runs from aged hold-up cells."""
    rng = np.random.default_rng(seed)
    d = dock_logic.Dock(sequenced, interlock, reserve)
    n = int(seconds / DT)
    ev = np.sort(rng.integers(50, n, rng.integers(4, 12)))
    charger = int(rng.choice(C.POWER["chargers_w"]))
    want = set(rng.choice(OPT, rng.integers(3, len(OPT) + 1), replace=False))
    accepted, mac_w, timer = None, 0.0, None
    offered = None
    plate = float(rng.uniform(25, 45))
    room, fan_ok = float(rng.uniform(15, 35)), rng.random() > .15
    cap, ua0, ua1 = 60.0, C.THERMAL["plate_ua"], 1.4      # J/K shortened 15-fold so that a minute covers a warm-up
    on_since, bad = {}, dict(over=0.0, over_peak=0.0, burnt=0, battery=0.0, hot=0.0, toggles=0, pulled=0, dead=0, vmin=99.0)
    vs, gap = dock_logic.STORE_FULL, 0                           # store voltage; ticks left until the Mac's port delivers
    prev = set()
    log = []
    tx_now, exposed = set(), True
    ei = 0
    for t in range(n):
        while ei < len(ev) and ev[ei] == t:
            ei += 1
            k = rng.integers(5)
            before = charger
            if k == 0:
                charger = 0
            elif k == 1:
                charger = int(rng.choice(C.POWER["chargers_w"]))
            elif k == 2:
                want ^= {str(rng.choice(OPT))}
            elif k == 3:
                exposed = not exposed
            else:
                tx_now = {b for b in sorted(dock_logic.TX_RISK) if rng.random() < .6}
            if before and not charger:
                gap = int(rng.uniform(.15, C.POWER["gap_s"]) / DT)
                bad["pulled"] += 1
            elif charger:
                gap = 0
        on, offer, fan, tx = d.step(charger, accepted, want, plate, tx_now, exposed, vs)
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
            w = C.POWER_W[b] * ((fan if fan_ok else 0.0) ** 3 if b == dock_logic.FANS else 1.0)
            load += w * (1.25 if t - on_since[b] < 40 else 1.0)               # 25 % start-up surge for 0.2 s
        prev = set(on)
        load *= 1 + .03 * np.sin(t * .37)
        peak = load + (C.POWER["lte_2g_peak_w"] - C.POWER_W[dock_logic.LTE] if gsm and dock_logic.LTE in tx else 0.0)
        if gap:                           # neither charger nor Mac: the store alone
            gap -= 1
            p_, root = peak / C.POWER["eff_5v"], 0.0
            root = vs * vs - 4 * R_OLD * p_
            v_in = (vs + max(root, 0.0) ** .5) / 2
            bad["vmin"] = min(bad["vmin"], v_in)
            if root < 0 or v_in < C.POWER["vin_min"]:
                bad["dead"] += 1
            vs = max(1.0, vs - p_ / v_in / C_OLD * DT)
            draw, lim = 0.0, 1.0
        elif charger:
            fill = dock_logic.STORE_W if d.filling and vs < dock_logic.STORE_FULL else 0.0
            vs = min(dock_logic.STORE_FULL, vs + fill * .9 / vs / C_OLD * DT)
            draw, lim = fill + C.POWER["overhead_w"] + peak / C.POWER["eff_5v"] + mac_w / C.POWER["eff_mac"], charger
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
    d = dock_logic.Dock(sequenced)
    want, acc, offered, timer, mac = set(OPT) - {dock_logic.KRAKEN}, None, None, None, 0.0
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
        out.append((t * DT - 4, 1 + load / C.POWER["eff_5v"] + mac / C.POWER["eff_mac"], mac))
    return np.array(out)


# macOS support on Apple Silicon: (what, verdict, status, way out)
HOST = [
    ("HackRF tools, SoapySDR, GQRX", "OK", "native, through libusb", ""),
    ("Airspy HF+ library, SDR++", "OK", "native; the maker lists Mac", ""),
    ("Proxmark3 and Flipper Zero clients, LoRa node", "OK", "USB serial, driver built into macOS", ""),
    ("nRF52840 sniffer in Wireshark", "OK", "USB serial and a Python plug-in", ""),
    ("modem: AT commands and GNSS position", "OK", "USB serial through the FTDI bridge on the modem's main UART: macOS has had a driver for these chips since 10.9; "
     "the position comes by AT command (AT+QGPS, AT+QGPSLOC)", ""),
    ("LTE data", "RISK", "no Quectel driver for macOS; works as a USB network card in ECM mode, set once through the same serial port", "try it on the Mac: AT+QCFG=\"usbnet\",1"),
    ("KrakenSDR direction finding", "RISK", "Linux only: the maker offers Raspberry Pi images, a VirtualBox image and Linux scripts", "a Linux machine on the Mac with USB passed through (OrbStack 2.2 or later); not tried with five tuners"),
    ("Wi-Fi adapter (MT7612U)", "RISK", "no macOS driver and none can be added by us; the driver is in the Linux kernel", "the same Linux machine; reported to work with another MediaTek adapter in monitor mode, not tried with this one"),
]


def main():
    r = Report("s06_software", "Software", "scripts/dock_logic.py against a simulated plant; macOS support from the makers' and Apple's pages, nothing tried on a Mac")
    m = plt()
    N = 240
    jobs = [(i, i + 30, True, True) for i in range(0, N, 30)] + [(i, i + 30, False, True) for i in range(0, 120, 30)] + [(i, i + 30, True, False) for i in range(0, 60, 30)]
    jobs += [(i, i + 30, True, True, True, res) for res in (False, True) for i in range(0, N, 30)]
    with ProcessPoolExecutor(4) as ex:
        res = list(ex.map(sweep, jobs))
    good, naive, nolock = sum(res[:8], []), sum(res[8:12], []), sum(res[12:14], [])
    gsm, gsm_res = sum(res[14:22], []), sum(res[22:], [])
    k = lambda rows, key: sum(1 for q in rows if q[key] > 0)
    r.add("OK" if not k(good, "over") else "FAULT", "dock logic with chargers swapped and pulled at random: charger overdrawn", f"{k(good, 'over')} of {len(good)} runs", "never",
          f"it shrinks the Mac's share, waits, then adds one board; doing all at once overdraws in {k(naive, 'over')} of {len(naive)} runs, up to {max(q['over_peak'] for q in naive) * 100:.0f} %")
    r.add("OK" if not k(good, "battery") else "RISK", "on the Mac's battery: more than 15 W drawn from its port", f"{k(good, 'battery')} of {len(good)} runs", "never",
          f"without headroom on that port {k(naive, 'battery')} of {len(naive)} runs overdraw it")
    pulls = sum(q["pulled"] for q in good)
    r.add("OK" if not k(good, "dead") else "FAULT", "charger pulled, aged hold-up cells: sled goes dark", f"{sum(1 for q in good if q['dead'])} of {len(good)} runs, {pulls} pulls", "never",
          f"lowest converter input {min(q['vmin'] for q in good):.1f} V, needs {C.POWER['vin_min']} V")
    top = lambda rows: max(q["over_peak"] for q in rows) * 100
    over = lambda rows: f"charger {k(rows, 'over')}, battery {k(rows, 'battery')} of {len(rows)} runs" + (f", up to {top(rows):.0f} % of the limit" if top(rows) else "")
    r.add("INFO", "why the dock locks the modem to LTE: in 2G its bursts would overdraw", over(gsm), "never",
          f"0.6 ms peaks of {C.POWER['lte_2g_peak_w']:.1f} W against {C.POWER_W[dock_logic.LTE]:.0f} W budgeted")
    r.add("OK" if not k(gsm_res, "over") + k(gsm_res, "battery") else "RISK", "2G allowed after all, its burst peak reserved in the budget", over(gsm_res), "never")
    r.add("OK" if not k(good, "burnt") else "FAULT", "transmit lock: a neighbour transmits while the HackRF listens", f"{k(good, 'burnt')} of {len(good)} runs", "never",
          f"without the lock {k(nolock, 'burnt')} of {len(nolock)} runs; the HackRF's input guard (s04) is there for a lock that fails")
    ft = [q["hot"] for q in good if not q["fan_ok"]]
    r.add("OK" if max(ft) < 75 else "RISK", "all fans fail at random", f"plate peaks at {max(ft):.0f} C in {len(ft)} runs, shedding boards", "75 C", "lumped plate; s07 has the detailed map")
    r.value("runs", dict(good=len(good), naive=len(naive), nolock=len(nolock), gsm=len(gsm), gsm_reserved=len(gsm_res)))
    for what, v, status, fix in HOST:
        r.add(v, f"on macOS: {what}", status, "", fix)
    a, b = script(False), script(True)
    fig, ax = m.subplots(1, 2, figsize=(10, 3.1), sharey=True)
    for x, s, t in ((ax[0], a, "Everything at once"), (ax[1], b, "The dock's order")):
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
