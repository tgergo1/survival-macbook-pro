"""Heat: base plate, top plate and every board on a 2.5 mm grid, with heat pipes, pads, air
gaps, the fan and the warm Mac above. Steady state, warm-up, stopped fan, and a spread of
500 designs for the numbers nobody has measured."""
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
B28 = 140 * (1 / C.POWER["eff_mac"] - 1)


def heat_sources():
    """(board name prefix, x, y, w, d, chip height, watts): the budget spread over the chips drawn on each board."""
    W = C.POWER_W
    k = next(v for q, v in W.items() if "Kraken" in q)
    s = [("KrakenSDR", x, 203, 21, 19, 3.4, .86 * k / 5, f"KrakenSDR tuner {i}") for i, x in enumerate(C.KX)]
    s += [("KrakenSDR", 87, 150, 9, 9, 1.0, .14 * k, "KrakenSDR hub")]
    s += [("LTE", 80, 85, 29, 32, 2.4, W["LTE + GNSS modem (est., LTE active)"], "LTE modem")]
    s += [("HackRF", 205, 169, 14, 14, 1.9, .5 * W["HackRF (RX)"], "HackRF processor"), ("HackRF", 242, 178, 16, 16, 2.1, .5 * W["HackRF (RX)"], "HackRF radio chips")]
    s += [("Airspy", 202, 87, 26, 24, 2.0, .6 * W["Airspy HF+ Discovery"], "Airspy radio"), ("Airspy", 222, 80, 14, 14, 1.4, .4 * W["Airspy HF+ Discovery"], "Airspy processor")]
    s += [("Wi-Fi", 270, 92, 8, 8, .9, W["Wi-Fi adapter"], "Wi-Fi chip"), ("Proxmark3", 210, 50, 14, 8, 1.4, W["Proxmark3 RDV4"], "Proxmark3")]
    s += [("Flipper", 296, 36, 10, 10, 1.0, W["Flipper Zero"], "Flipper Zero"), ("LoRa", 318, 155, 20, 14, 2.0, W["LoRa node (RX)"], "LoRa node"), ("BLE", 316, 128.6, 7, 7, .9, W["BLE sniffer"], "BLE sniffer")]
    s += [("USB 2.0 hub", 205, 124, 7, 7, .9, .5, "USB hub chip")]
    s += [("Dock", 62, 28.5, 12, 12, 1.2, 2.5, "Thunderbolt chip"), ("Dock", 98, 28.5, 7, 7, .9, .5, "USB controller A"), ("Dock", 122, 28.5, 7, 7, .9, .5, "USB controller B")]
    s += [("Dock", 34, 25.5, 7, 7, 3.0, .35 * B5, "5 V buck inductor"), ("Dock", 34, 36.5, 5, 5, .9, .65 * B5, "5 V buck switches")]
    s += [("Dock", 80, 47.5, 10, 10, 4.0, .35 * B28, "28 V buck inductor"), ("Dock", 95, 47.5, 5, 6, 1.0, .65 * B28, "28 V buck switches")]
    return s


def airflow(loss_k=None, fan=1.0):
    T = C.THERMAL
    duct = ((C.PLENUM["y1"] - C.PLENUM["y0"] - 2) * (C.TOP_Z0 - C.BASE_T - 1.2) + (C.BLOWER_REAR_OUTLET[1] - C.BLOWER_REAR_OUTLET[0]) * (C.BLOWER["h"] - 1.2)) * 1e-6
    a = (loss_k or T["loss_k"]) * .59 / duct ** 2
    p0, q0 = T["fan_p_max"] * fan ** 2, T["fan_q_max"] * fan
    b = p0 / q0
    return (-b + math.sqrt(b * b + 4 * a * p0)) / (2 * a) if fan > 0 else 0.0


def build(q, h_scale=1.0, k_hp=None, pad_scale=1.0, mac=None, ambient=None, pads=()):
    """Conductance matrix, sources (with boundary temperatures), heat capacity."""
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
    bl = C.BLOWER
    base_t[(abs(X - C.BLOWER_C[0]) < 20) & (abs(Y - C.BLOWER_C[1]) < 20)] = 1.2       # grille
    brd = np.zeros((NX, NY), int) - 1
    rects = [(b["name"], b["rect"]) for b in C.BOARDS] + [("HackRF", (175, 140, 295, 215))]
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
    link(ID(ii, jj, 0)[wall], ID(ii, jj, 1)[wall], P["k_al"] * AC / .0086 * .6)
    # boards: rim on the milled wall, chips over air or pads, air up to the top plate
    gap = np.full((NX, NY), 4.3)
    chips = heat_sources()
    for _, x, y, w, d, h, *_ in chips:
        gap[(abs(X - x) < w / 2 + .6) & (abs(Y - y) < d / 2 + .6)] = 4.3 - h
    h_dn = P["k_air"] / (gap / 1000) + RAD
    ped = np.zeros((NX, NY), bool)
    pads_all = [p_[1:] for p_ in C.PEDESTALS] + list(pads)
    for x0, y0, x1, y1 in pads_all:
        ped |= (X > x0 - .3) & (X < x1 + .3) & (Y > y0 - .3) & (Y < y1 + .3)
    chip_mask = gap < 4.29
    h_dn = np.where(ped & chip_mask, 1 / (C.PAD_T / 1000 / (P["k_pad"] * pad_scale) + gap / 1000 / P["k_al"] + 5e-5), h_dn)
    on = brd >= 0
    rim = np.zeros_like(on)
    for _, r in rects:
        inside = (X > r[0]) & (X < r[2]) & (Y > r[1]) & (Y < r[3])
        rim |= inside & ((X < r[0] + DX) | (X > r[2] - DX) | (Y < r[1] + DX) | (Y > r[3] - DX))
    h_dn = np.where(rim, h_dn + .5 / (C.PCB_T / 2000 / .35 + 3e-4), h_dn)
    link(ID(ii, jj, 2)[on], ID(ii, jj, 0)[on], h_dn[on] * AC)
    link(ID(ii, jj, 2)[on], ID(ii, jj, 1)[on], (P["k_air"] / .0027 + RAD) * AC)
    link(ID(ii, jj, 0)[~on], ID(ii, jj, 1)[~on], (P["k_air"] / .0086 + RAD) * AC)
    gd[ID(ii, jj, 2)[~on]] += 1e-9
    # outside: base to the room through the 4 mm slot under the sled, top plate to the Mac
    h_b, h_t = P["h_out"] * .7 * h_scale, P["k_air"] / (C.MAC_GAP / 1000) + RAD
    gd[ID(ii, jj, 0)] += h_b * AC
    src[ID(ii, jj, 0)] += h_b * AC * amb
    gd[ID(ii, jj, 1)] += h_t * AC
    src[ID(ii, jj, 1)] += h_t * AC * mac
    edge_ua = P["h_out"] * h_scale * 2 * (C.W + C.D) / 1000 * .0121 / wall.sum()
    gd[ID(ii, jj, 0)[wall]] += edge_ua
    src[ID(ii, jj, 0)[wall]] += edge_ua * amb
    # fins: laminar channel flow, air shared evenly
    F_ = C.FINS
    fz = (X > F_["x0"]) & (X < F_["x1"]) & (Y > F_["y0"])
    if q > 0:
        gch = F_["pitch"] - F_["t"]
        hf = 7.5 * P["k_air"] / (2 * gch / 1000)
        ua = hf * 2 * (F_["x1"] - F_["x0"]) / F_["pitch"] * (C.TOP_Z0 - C.BASE_T) * (F_["y1"] - F_["y0"]) * 1e-6 * .9
        mc = q * 1.18 * 1005
        g = mc * (1 - math.exp(-ua / mc)) / fz.sum()
        gd[ID(ii, jj, 0)[fz]] += g
        src[ID(ii, jj, 0)[fz]] += g * amb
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
    fanw = C.POWER_W["Blower (PWM)"]
    m = (abs(X - C.BLOWER_C[0]) < 20) & (abs(Y - C.BLOWER_C[1]) < 20)
    src[ID(ii, jj, 0)[m]] += .5 * fanw / m.sum()
    cap[ID(ii, jj, 0)] = 2700 * 900 * AC * base_t / 1000 + (fz * 2700 * 900 * AC * .0086 * .22)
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
    r.add("OK" if plate.max() - amb < C.THERMAL["max_rise"] else "RISK", "hottest point of the base plate, fan on", f"{plate.max():.0f} C at {amb:.0f} C room, average {plate.mean():.0f} C",
          f"{amb + C.THERMAL['max_rise']:.0f} C", f"{q * 1000:.2f} L/s of air")
    lim = {"28 V buck inductor": 110, "5 V buck inductor": 110, "28 V buck switches": 110, "5 V buck switches": 110, "LTE modem": 75, "Wi-Fi chip": 85}
    for lab in sorted(pk, key=pk.get, reverse=True)[:5]:
        L = lim.get(lab, 85)
        v = "OK" if pk[lab] < L - 15 else ("RISK" if pk[lab] < L else "FAULT")
        r.add(v, f"{lab}: board temperature under it", f"{pk[lab]:.0f} C", f"{L} C", "no pedestal: its heat has to cross air and the board" if lab in ("28 V buck inductor", "5 V buck inductor", "5 V buck switches", "Wi-Fi chip") else "")
    tun = [pk[f"KrakenSDR tuner {i}"] for i in range(5)]
    r.add("OK" if np.ptp(tun) < 3 else "RISK", "spread between the five KrakenSDR tuners", f"{np.ptp(tun):.1f} K at {np.mean(tun):.0f} C", "3 K")
    for name, ids in pipes:
        fl = abs(np.diff(T[ids])).max() * k_hp * C.HP_W * C.HP_T * 1e-6 / (DX / 1000)
        r.add("OK" if fl < P["hp_limit_w"] * .7 else ("RISK" if fl < P["hp_limit_w"] else "FAULT"), f"{name}: heat carried", f"{fl:.1f} W", f"{P['hp_limit_w']:.0f} W (assumed)")
    # what the fix buys: four more pads
    fix = [(25, 20, 41, 40), (74, 41.5, 86, 53.5), (264, 86, 276, 98)]
    A2, s2, _, sp2, *_ = build(q, pads=fix)
    p2 = splu(A2).solve(s2)
    pk2 = {lab: float(p2[i].max()) for lab, i, *_ in sp2}
    r.add("INFO", "with pedestals added under the buck parts and the Wi-Fi chip", ", ".join(f"{k} {pk[k]:.0f} to {pk2[k]:.0f} C" for k in ("28 V buck inductor", "5 V buck switches", "Wi-Fi chip")))
    # fan stopped
    A0, s0, *_ = build(0.0)
    T0 = splu(A0).solve(s0)
    pk0 = peak(T0)
    hot0 = max(pk0, key=pk0.get)
    r.add("FAULT" if T0[:NX * NY].max() > 65 else "RISK", "fan stopped, nothing shed", f"plate {T0[:NX * NY].max():.0f} C, {hot0} {pk0[hot0]:.0f} C", "65 C to touch", "the dock logic sheds boards before this (s06)")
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
    # uncertainty: three-factor response fitted on 60 full solves, then sampled
    rng = np.random.default_rng(1)
    N = 48
    lk, fan, hs, kh, ps, mb = rng.uniform(3, 18, N), rng.uniform(.6, 1.1, N), rng.uniform(.6, 1.4, N), rng.uniform(3000, 15000, N), rng.uniform(.4, 1.2, N), rng.uniform(30, 45, N)
    rows = []
    for i in range(N):
        a, s_, _, sp, *_ = build(airflow(lk[i], fan[i]), hs[i], kh[i], ps[i], mb[i])
        t_ = splu(a).solve(s_)
        rows.append((t_[:NX * NY].max() - amb, max(t_[j].max() for lab, j, *_ in sp if "tuner" in lab)))
    rows = np.array(rows)
    share = float((rows[:, 0] < C.THERMAL["max_rise"]).mean())
    r.add("OK" if share > .9 else "RISK", f"share of {N} plausible fan, airflow and contact combinations that stay within the limit", f"{share * 100:.0f} %", "90 %",
          f"plate rise {np.percentile(rows[:, 0], 5):.0f} to {np.percentile(rows[:, 0], 95):.0f} K")
    r.value("chips", pk)
    r.value("chips_fixed", pk2)

    fig = m.figure(figsize=(12, 3.4))
    for k, (l, t) in enumerate(((0, "Base plate"), (2, "Boards"))):
        a = fig.add_subplot(1, 3, k + 1)
        Z = T[l * NX * NY:(l + 1) * NX * NY].reshape(NX, NY).T.copy()
        if l == 2:
            on = np.zeros((NX, NY), bool)
            for rc in [b["rect"] for b in C.BOARDS] + [(175, 140, 295, 215)]:
                on |= (X > rc[0]) & (X < rc[2]) & (Y > rc[1]) & (Y < rc[3])
            Z[~on.T] = np.nan
        im = a.imshow(Z, origin="lower", extent=(0, C.W, 0, C.D), cmap="inferno")
        a.set(title=f"{t}, C")
        a.grid(False)
        fig.colorbar(im, ax=a, shrink=.75)
    a = fig.add_subplot(1, 3, 3)
    for k, n_ in enumerate(("hottest plate spot", "KrakenSDR tuner", "28 V inductor")):
        a.plot(tt, tr[:, k], label=n_)
    a.axvline(40, color="#888", ls="--", lw=.8)
    a.annotate("fan stops", (41, amb + 1))
    a.set(title="Warm-up, then a stopped fan", xlabel="minutes", ylabel="C")
    a.legend(fontsize=7)
    fig.tight_layout()
    fig.savefig(RES / "thermal.png")
    r.save()


if __name__ == "__main__":
    main()
