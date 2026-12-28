"""Heat: base plate, top plate and every board on a 2.5 mm grid, with heat pipes, pads, air
gaps, three blowers and the warm Mac above. Steady state, warm-up, stopped blowers, and a spread of
48 designs for the numbers nobody has measured."""
import math

import numpy as np
from scipy.sparse import coo_matrix, diags
from scipy.sparse.linalg import splu, factorized

from common import RES, Report, plt
from params import C, P

DX = 2.5
NX, NY = int(C.W // DX), int(C.D // DX)
ID = lambda i, j, l: l * NX * NY + i * NY + j
X, Y = np.meshgrid((np.arange(NX) + .5) * DX, (np.arange(NY) + .5) * DX, indexing="ij")
AC = (DX / 1000) ** 2
RAD = 5.0                                     # W/m2K between facing surfaces near 40 C, mixed finishes
B5 = sum(C.POWER_W.values()) * (1 / C.POWER["eff_5v"] - 1)
LX = C.LINUX
HUB_W = 0.75                                  # of the 1.2 W the budget holds for the hub board: its hub draws 0.2 A at 3.3 V, and a converter makes that, no longer a linear regulator
POCKET = C.PCB_Z0 - C.BASE_T               # mm under a chips-down board
INNER = (C.TOP_Z0 - C.BASE_T) / 1000        # m between the plates


def heat_sources(mac_w=140.0):
    """(board name prefix, x, y, w, d, chip height, watts): the budget spread over the chips drawn on each board."""
    W, B28 = C.POWER_W, mac_w * (1 / C.POWER["eff_mac"] - 1)
    k = next(v for q, v in W.items() if "Kraken" in q)
    s = [("KrakenSDR", x, 203, 21, 19, 3.4, .86 * k / 5, f"KrakenSDR tuner {i}") for i, x in enumerate(C.KX)]
    s += [("KrakenSDR", 87, 150, 9, 9, 1.0, .14 * k, "KrakenSDR hub")]
    s += [("LTE", 80, 85, 29, 32, 2.4, W["LTE + GNSS modem (est., LTE active)"], "LTE modem")]
    s += [("HackRF", 267, 188.9, 12, 12, 1.2, .5 * W["HackRF (RX)"], "HackRF processor"), ("HackRF", 222.4, 179.4, 7, 7, .74, .2 * W["HackRF (RX)"], "HackRF converter"),
          ("HackRF", 219.3, 199.7, 7, 7, .74, .3 * W["HackRF (RX)"], "HackRF transceiver")]
    s += [("Airspy", 203, 90, 26, 24, 2.0, .6 * W["Airspy HF+ Discovery"], "Airspy radio"), ("Airspy", 220, 77.5, 14, 14, 0.0, .4 * W["Airspy HF+ Discovery"], "Airspy processor")]
    s += [("Wi-Fi", 270, 92, 8, 8, .9, W["Wi-Fi adapter"], "Wi-Fi chip"), ("Proxmark3", 210, 50, 14, 8, 1.4, W["Proxmark3 RDV4"], "Proxmark3")]
    s += [("Flipper", 296, 36, 10, 10, 1.0, W["Flipper Zero"], "Flipper Zero"), ("LoRa", 318, 155, 20, 14, 2.0, W["LoRa node (RX)"], "LoRa node"), ("BLE", 316, 128.6, 7, 7, .9, W["BLE sniffer"], "BLE sniffer")]
    lx, share = W["Linux computer (CM5, clock capped)"], {"BCM2712": .6, "LPDDR4X": .1, "RP1": .2, "PMIC": .1}
    s += [("Linux", x, y, w, d, POCKET - (C.LINUX_Z0 - h - C.BASE_T), share[n] * lx, f"Linux {n}") for n, x, y, w, d, h in LX["chips"] if n in share]
    s += [("HackRF front end", 291.5, 63.8, 4, 4, .9, .8 * W["HackRF front end (amplifier, filters)"], "HackRF amplifier")]
    s += [("USB 2.0 hub", 205, 124, 7, 7, .9, .92 * HUB_W, "USB hub chip"), ("USB 2.0 hub", 183.4, 125.4, 4, 4, .6, .08 * HUB_W, "USB hub board converter")]
    at = lambda ref: ("Dock", *C.DOCK_AT[ref])                # where the board's layout has the part
    s += [(*at("U32")[:5], 0.0, .5, "Dock USB hub chip"), (*at("U20")[:5], 0.0, W["Dock board (controllers, USB 2.0 hub)"] - .5 - 1.2, "Dock controllers")]       # both on the board's back
    for coil, switches, loss, what in (("L1", ("Q12", "Q13", "Q14", "Q15"), B5, "5 V converter"), ("L2", ("Q16", "Q17", "Q18", "Q19"), B28, "Mac converter")):
        s += [(*at(coil), .35 * loss, f"{what} inductor")]
        s += [(*at(q), .65 / 4 * loss, f"{what} switch {k + 1}") for k, q in enumerate(switches)]
    return s


def airflow(speed=1.0, loss=1.0):
    """Flow of each blower (m3/s) on its own fins. speed: one number, or one per blower."""
    sp = speed if isinstance(speed, dict) else {f["name"]: speed for f in C.FANS}
    return {f["name"]: C.fan_flow(f, sp[f["name"]], loss) for f in C.FANS}


def build(q, h_scale=1.0, k_hp=None, pad_scale=1.0, mac=None, ambient=None, shed=(), mac_w=140.0):
    """q: airflow() result. Conductance matrix, sources (with boundary temperatures), heat capacity."""
    k_hp = P["k_hp"] if k_hp is None else k_hp
    mac, amb = P["mac_bottom"] if mac is None else mac, P["ambient"] if ambient is None else ambient
    n = 3 * NX * NY
    I, J, G = [], [], []
    gd, src, cap = np.zeros(n), np.zeros(n), np.full(n, 1e-6)
    extra = []

    def link(a, b, g):
        a, b, g = np.broadcast_arrays(np.asarray(a), np.asarray(b), np.asarray(g, float))
        I.append(a.ravel()), J.append(b.ravel()), G.append(g.ravel())
    ii, jj = np.meshgrid(np.arange(NX), np.arange(NY), indexing="ij")
    base_t = np.full((NX, NY), C.BASE_T)
    for _, w, _ in C.RFID:
        base_t[(X > w[0]) & (X < w[2]) & (Y > w[1]) & (Y < w[3])] = .01
    for f in C.FANS:                                                                  # inlet grilles
        cx, cy = (f["rect"][0] + f["rect"][2]) / 2, (f["rect"][1] + f["rect"][3]) / 2
        base_t[np.hypot(X - cx, Y - cy) < f["inlet_r"]] = 1.2
    brd = np.zeros((NX, NY), int) - 1
    rects = [(b["name"], b["rect"]) for b in C.BOARDS] + [("HackRF", C.HACKRF["rect"]), ("Linux", LX["module"])]
    for k, (_, r) in enumerate(rects):
        brd[(X > r[0]) & (X < r[2]) & (Y > r[1]) & (Y < r[3])] = k
    # in-plane conduction
    for l, (kt, mask) in enumerate(((P["k_al"] * base_t / 1000, None), (P["k_al"] * np.full((NX, NY), 1.0) / 1000, None), (P["k_fr4"] * np.full((NX, NY), C.PCB_T) / 1000, brd))):
        for d in ((1, 0), (0, 1)):
            a = (ii[:NX - d[0], :NY - d[1]], jj[:NX - d[0], :NY - d[1]])
            b = (a[0] + d[0], a[1] + d[1])
            g = 2 / (1 / kt[a] + 1 / kt[b])
            if mask is not None:
                g = np.where((mask[a] == mask[b]) & (mask[a] >= 0), g, 0)
            link(ID(*a, l), ID(*b, l), g)
    # perimeter wall joins the plates
    wall = (X < C.WALL_T + 1) | (X > C.W - C.WALL_T - 1.5) | (Y < C.WALL_T + 1) | (Y > C.D - C.WALL_T - 1.5)
    link(ID(ii, jj, 0)[wall], ID(ii, jj, 1)[wall], P["k_al"] * AC / INNER * .6)
    # boards: rim on the milled wall, chips over air or pads, air up to the top plate
    gap = np.full((NX, NY), POCKET)
    chips = [(*c[:6], 0.0 if c[7].startswith(tuple(shed)) else c[6], c[7]) for c in heat_sources(mac_w)]        # shed: boards switched off
    for _, x, y, w, d, h, *_ in chips:
        gap[(abs(X - x) < w / 2 + .6) & (abs(Y - y) < d / 2 + .6)] = POCKET - h
    h_dn = P["k_air"] / (gap / 1000) + RAD
    ped = np.zeros((NX, NY), bool)
    pads_all = [p_[1:] for p_ in C.PEDESTALS]
    for x0, y0, x1, y1 in pads_all:
        ped |= (X > x0 - .3) & (X < x1 + .3) & (Y > y0 - .3) & (Y < y1 + .3)
    chip_mask = gap < POCKET - .01
    h_dn = np.where(ped & chip_mask, 1 / (C.PAD_T / 1000 / (P["k_pad"] * pad_scale) + gap / 1000 / P["k_al"] + 5e-5), h_dn)
    on = brd >= 0
    rim = np.zeros_like(on)
    for _, r in rects:
        inside = (X > r[0]) & (X < r[2]) & (Y > r[1]) & (Y < r[3])
        rim |= inside & ((X < r[0] + DX) | (X > r[2] - DX) | (Y < r[1] + DX) | (Y > r[3] - DX))
    h_dn = np.where(rim, h_dn + .5 / (C.PCB_T / 2000 / .35 + 3e-4), h_dn)
    link(ID(ii, jj, 2)[on], ID(ii, jj, 0)[on], h_dn[on] * AC)
    link(ID(ii, jj, 2)[on], ID(ii, jj, 1)[on], (P["k_air"] / (C.TOP_CLEAR / 1000) + RAD) * AC)
    link(ID(ii, jj, 0)[~on], ID(ii, jj, 1)[~on], (P["k_air"] / INNER + RAD) * AC)
    gd[ID(ii, jj, 2)[~on]] += 1e-9
    # outside: base to the room through the 4 mm slot under the sled, top plate to the Mac
    h_b, h_t = P["h_out"] * .7 * h_scale, P["k_air"] / (C.MAC_GAP / 1000) + RAD
    gd[ID(ii, jj, 0)] += h_b * AC
    src[ID(ii, jj, 0)] += h_b * AC * amb
    gd[ID(ii, jj, 1)] += h_t * AC
    src[ID(ii, jj, 1)] += h_t * AC * mac
    edge_ua = P["h_out"] * h_scale * 2 * (C.W + C.D) / 1000 * C.TOP_Z1 / 1000 / wall.sum()
    gd[ID(ii, jj, 0)[wall]] += edge_ua
    src[ID(ii, jj, 0)[wall]] += edge_ua * amb
    # fins: laminar channel flow, each block with its own blower; part of the exhaust comes back in
    fz_all = np.zeros((NX, NY), bool)
    for F_ in C.FINS:
        fz = (X > F_["x0"]) & (X < F_["x1"]) & (Y > F_["y0"]) & (Y < F_["y1"])
        fz_all |= fz
        g = C.fin_conductance(F_, q[F_["fan"]]) / fz.sum()
        gd[ID(ii, jj, 0)[fz]] += g
        src[ID(ii, jj, 0)[fz]] += g * (amb + C.THERMAL["recirc_k"])
    # heat pipes: 1-D chains of extra nodes pressed into the base
    pipes = []
    for name, pts in C.HEAT_PIPES:
        path = np.array(C.rounded_path(pts))
        s = np.r_[0, np.cumsum(np.hypot(*np.diff(path, axis=0).T))]
        m = int(s[-1] / DX)
        q_ = np.linspace(0, s[-1], m)
        xs, ys = np.interp(q_, s, path[:, 0]), np.interp(q_, s, path[:, 1])
        ids = n + np.arange(m)
        n += m
        extra.append(m)
        ci, cj = np.clip((xs / DX).astype(int), 0, NX - 1), np.clip((ys / DX).astype(int), 0, NY - 1)
        link(ids, ID(ci, cj, 0), 5000 * (C.HP_W + 2 * C.HP_T) / 1000 * DX / 1000)
        link(ids[:-1], ids[1:], k_hp * C.HP_W * C.HP_T * 1e-6 / (DX / 1000))
        pipes.append((name, ids))
    gd, src, cap = (np.r_[v, np.full(sum(extra), f)] for v, f in ((gd, 0.0), (src, 0.0), (cap, 0.1)))
    # sources
    spots = []
    for bn, x, y, w, d, h, watts, label in chips:
        m = (abs(X - x) < w / 2 + .6) & (abs(Y - y) < d / 2 + .6) & on
        idx = ID(ii, jj, 2)[m]
        src[idx] += watts / len(idx)
        spots.append((label, idx, watts, w * d))
    for f in C.FANS:                                       # half of each motor's power warms the plate, half leaves with the air
        x0, y0, x1, y1 = f["rect"]
        m = (X > x0) & (X < x1) & (Y > y0) & (Y < y1)
        src[ID(ii, jj, 0)[m]] += .5 * f["watts"] / m.sum()
    cap[ID(ii, jj, 0)] = 2700 * 900 * AC * base_t / 1000 + (fz_all * 2700 * 900 * AC * INNER * .22)
    cap[ID(ii, jj, 1)] = 2700 * 900 * AC * .001
    cap[ID(ii, jj, 2)] = np.where(on, 1900 * 1100 * AC * .0025, 1e-4)
    I, J, G = map(np.concatenate, (I, J, G))
    A = coo_matrix((np.r_[-G, -G, G, G], (np.r_[I, J, I, J], np.r_[J, I, I, J])), shape=(n, n)).tocsc() + diags(gd).tocsc()
    return A, src, cap, spots, pipes, k_hp


def main():
    r = Report("s07_thermal", "Heat", "3-layer finite-volume model, 2.5 mm grid, about 42,000 cells")
    m = plt()
    amb = P["ambient"]
    q = airflow()
    A, s, cap, spots, pipes, k_hp = build(q)
    T = splu(A).solve(s)
    peak = lambda T_: {lab: float(T_[i].max()) for lab, i, *_ in spots}
    pk = peak(T)
    plate = T[:NX * NY]
    flow = ", ".join(f"{k.lower()} {v * 1000:.2f}" for k, v in q.items()) + " L/s"
    r.add("OK" if plate.max() - amb < C.THERMAL["max_rise"] else "RISK", "hottest point of the base plate, everything on, Mac charging at 140 W", f"{plate.max():.0f} C at {amb:.0f} C room, average {plate.mean():.0f} C",
          f"{amb + C.THERMAL['max_rise']:.0f} C", flow)
    lim = {"Mac converter inductor": 110, "5 V converter inductor": 110, "Mac converter switch": 110, "5 V converter switch": 110, "LTE modem": 75, "Wi-Fi chip": 85, "Linux BCM2712": 80}
    top = sorted(pk, key=pk.get, reverse=True)[:5]
    for lab in top + [q for q in ("Linux BCM2712", "LTE modem") if q not in top]:
        L = lim.get(lab.split(" switch ")[0] + " switch" if " switch " in lab else lab, 85)
        r.add("OK" if pk[lab] < L - 15 else ("RISK" if pk[lab] < L else "FAULT"), f"{lab}: board temperature under it", f"{pk[lab]:.0f} C", f"{L} C")
    tun = [pk[f"KrakenSDR tuner {i}"] for i in range(5)]
    r.add("OK" if np.ptp(tun) < 3 else "RISK", "spread between the five KrakenSDR tuners", f"{np.ptp(tun):.1f} K at {np.mean(tun):.0f} C", "3 K")
    for name, ids in pipes:
        fl = abs(np.diff(T[ids])).max() * k_hp * C.HP_W * C.HP_T * 1e-6 / (DX / 1000)
        r.add("OK" if fl < P["hp_limit_w"] * .7 else ("RISK" if fl < P["hp_limit_w"] else "FAULT"), f"{name}: heat carried", f"{fl:.1f} W", f"{P['hp_limit_w']:.0f} W (assumed)")
    # one blower fails, then all of them
    full = {f["name"]: 1.0 for f in C.FANS}
    one = {}
    for n_ in full:
        a, s_, *_ = build(airflow({**full, n_: 0.0}))
        one[n_] = splu(a).solve(s_)[:NX * NY].max()
    w_ = max(one, key=one.get)
    r.add("OK" if one[w_] < 65 else "RISK", "one blower fails, nothing shed", f"plate {one[w_]:.0f} C without the {w_.lower()}", "65 C to touch", ", ".join(f"{k.lower()} {v:.0f} C" for k, v in one.items()))
    A0, s0, *_ = build(airflow(0.0))
    T0 = splu(A0).solve(s0)
    As, ss, *_ = build(airflow(0.0), shed=("KrakenSDR", "LTE", "HackRF", "Mac converter"))
    hot = splu(As).solve(ss)[:NX * NY].max()
    r.add("OK" if hot < 65 else "RISK", "all blowers stopped, KrakenSDR, modem, HackRF and the Mac's charging shed", f"plate {hot:.0f} C", "65 C to touch", f"with nothing shed it would reach {T0[:NX * NY].max():.0f} C; the dock logic sheds at 62 C (s06)")
    r.add("INFO", "noise, all blowers at full speed", "about 40 dBA at 1 m", "", "the makers' free-air figures: Sunon 39.9 dBA; Delta's 49.5 dBA is at 0.1 m; the dock slows them when it can")
    # transient: warm-up for 40 min, then the fan stops
    dt = 20.0
    st1, st0 = factorized((A + diags(cap / dt)).tocsc()), factorized((A0 + diags(cap / dt)).tocsc())
    v, tt, tr = np.full(len(s), amb), [], []
    for k in range(240):
        v = st1(s + cap / dt * v) if k < 120 else st0(s0 + cap / dt * v)
        tt.append((k + 1) * dt / 60)
        tr.append((v[:NX * NY].max(), v[spots[0][1]].max(), v[spots[-2][1]].max()))
    tr = np.array(tr)
    warm = next(a for a, b in zip(tt, tr) if b[0] > amb + .95 * (plate.max() - amb))
    r.add("INFO", "warm-up to 95 %", f"{warm:.0f} min", "", "calibrate the KrakenSDR after this")
    # uncertainty: full solves with six unmeasured numbers drawn at random
    rng = np.random.default_rng(1)
    N = 48
    lk, fan, hs, kh, ps, mb = rng.uniform(.5, 3, N), rng.uniform(.6, 1.1, N), rng.uniform(.6, 1.4, N), rng.uniform(3000, 15000, N), rng.uniform(.4, 1.2, N), rng.uniform(30, 45, N)
    rows = []
    for i in range(N):
        a, s_, _, sp, *_ = build(airflow(fan[i], lk[i]), hs[i], kh[i], ps[i], mb[i])
        t_ = splu(a).solve(s_)
        rise = [t_[:NX * NY].max() - amb]
        for kw in (dict(mac_w=C.POWER["trim_mac_w"]), dict(mac_w=C.POWER["trim_mac_w"], shed=("LTE",))):        # what the dock does to a warm plate
            if rise[-1] >= C.THERMAL["max_rise"]:
                a, s_, *_ = build(airflow(fan[i], lk[i]), hs[i], kh[i], ps[i], mb[i], **kw)
                rise.append(splu(a).solve(s_)[:NX * NY].max() - amb)
        rows.append((rise[0], min(rise), max(t_[j].max() for lab, j, *_ in sp if "tuner" in lab)))
    rows = np.array(rows)
    share = float((rows[:, 0] < C.THERMAL["max_rise"]).mean())
    r.add("OK" if share > .9 else "RISK", f"share of {N} plausible fan, airflow and contact combinations that stay within the limit", f"{share * 100:.0f} %", "90 %",
          f"plate rise {np.percentile(rows[:, 0], 5):.0f} to {np.percentile(rows[:, 0], 95):.0f} K")
    trim = float((rows[:, 1] < C.THERMAL["max_rise"]).mean())
    r.add("OK" if trim > .9 else "RISK", "the same once the dock trades speed for comfort", f"{trim * 100:.0f} %", "90 %",
          f"the Mac charges at {C.POWER['trim_mac_w']:.0f} W, then the modem pauses; plate rise at most {rows[:, 1].max():.0f} K")
    r.value("chips", pk)

    fig = m.figure(figsize=(12, 3.4))
    for k, (l, t) in enumerate(((0, "Base plate"), (2, "Boards"))):
        a = fig.add_subplot(1, 3, k + 1)
        Z = T[l * NX * NY:(l + 1) * NX * NY].reshape(NX, NY).T.copy()
        if l == 2:
            on = np.zeros((NX, NY), bool)
            for rc in [b["rect"] for b in C.BOARDS] + [C.HACKRF["rect"], LX["module"]]:
                on |= (X > rc[0]) & (X < rc[2]) & (Y > rc[1]) & (Y < rc[3])
            Z[~on.T] = np.nan
        im = a.imshow(Z, origin="lower", extent=(0, C.W, 0, C.D), cmap="inferno")
        a.set(title=f"{t}, C")
        a.grid(False)
        fig.colorbar(im, ax=a, shrink=.75)
    a = fig.add_subplot(1, 3, 3)
    for k, n_ in enumerate(("hottest plate spot", "KrakenSDR tuner", "Mac converter inductor")):
        a.plot(tt, tr[:, k], label=n_)
    a.axvline(40, color="#888", ls="--", lw=.8)
    a.annotate("blowers stop", (41, amb + 1))
    a.set(title="Warm-up, then all blowers stopped", xlabel="minutes", ylabel="C")
    a.legend(fontsize=7)
    fig.tight_layout()
    fig.savefig(RES / "thermal.png")
    r.save()


if __name__ == "__main__":
    main()
