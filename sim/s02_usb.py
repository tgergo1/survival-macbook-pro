"""USB: impedance of the flat-flex data pair (2-D field solution), 480 Mbit/s eye at the
end of every flex, and who gets how much of each bus (packet-level schedule)."""
import math

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import splu

from common import RES, Report, plt
from params import C, P

EPS0, C0 = 8.8542e-12, 299792458.0


def diff_impedance(w, pitch, h, t, er, cover, step=0.0125, plate=None):
    """Odd-mode field solution of a coupled pair over a ground plane (mm). Returns (Zdiff, eps_eff).
    Half the cross-section is solved, with an electric wall between the traces. plate: distance from
    the traces to a second grounded metal surface on the open side."""
    W, H = 3.0 + w, (plate if plate else 2.0)
    nx, ny = int(round(W / step)) + 1, int(round((h + H) / step)) + 1
    x, y = np.arange(nx) * step, np.arange(ny) * step
    ex, ey = (x[:-1] + x[1:]) / 2, (y[:-1] + y[1:]) / 2
    x0, x1 = (pitch - w) / 2, (pitch + w) / 2
    XX, YY = np.meshgrid(x, y, indexing="ij")
    metal = (XX >= x0 - 1e-9) & (XX <= x1 + 1e-9) & (YY >= h - 1e-9) & (YY <= h + t + 1e-9)
    fixed = metal | (YY < 1e-9) | (XX < 1e-9)
    if plate:
        fixed |= YY > y[-1] - 1e-9
    CX, CY = np.meshgrid(ex, ey, indexing="ij")
    caps = []
    for erx in (er, 1.0):
        e = np.where(CY < h + t + cover, erx, 1.0)               # cells
        # link permittivities: mean of the two cells either side
        ehx = np.zeros((nx - 1, ny))
        ehx[:, 1:-1] = (e[:, 1:] + e[:, :-1]) / 2
        ehx[:, 0], ehx[:, -1] = e[:, 0] / 2, e[:, -1] / 2
        ehy = np.zeros((nx, ny - 1))
        ehy[1:-1, :] = (e[1:, :] + e[:-1, :]) / 2
        ehy[0, :], ehy[-1, :] = e[0, :] / 2, e[-1, :] / 2
        idx = np.arange(nx * ny).reshape(nx, ny)
        i = np.r_[idx[:-1, :].ravel(), idx[:, :-1].ravel()]
        j = np.r_[idx[1:, :].ravel(), idx[:, 1:].ravel()]
        g = np.r_[ehx.ravel(), ehy.ravel()]
        A = coo_matrix((np.r_[g, g, -g, -g], (np.r_[i, j, i, j], np.r_[i, j, j, i]))).tocsc()
        v = metal.astype(float).ravel()
        free = ~fixed.ravel()
        v[free] = splu(A[free][:, free]).solve(-(A[free][:, ~free] @ v[~free]))
        caps.append(EPS0 * float(v @ (A @ v)))          # 2 x energy at 1 V = C to ground, odd mode
    zodd = 1 / (C0 * math.sqrt(caps[0] * caps[1]))
    return 2 * zodd, caps[0] / caps[1]


def eye(zline, eeff, length_mm, lossdb, zref=90.0, n_bits=1500, os_=16, lc=(1.2e-9, 0.6e-12), seed=1):
    """Eye opening (V) and jitter at the far receiver: source - connector - flex - connector - load."""
    rng = np.random.default_rng(seed)
    bits, run = [], 0
    for b in rng.integers(0, 2, n_bits):        # USB bit stuffing: a 0 after six 1s; NRZI
        bits.append(b)
        run = run + 1 if b else 0
        if run == 6:
            bits.append(0)
            run = 0
    lvl, s = [], 1
    for b in bits:
        s = s if b else -s
        lvl.append(s)
    x = np.repeat(np.array(lvl, float), os_)
    ker = np.ones(max(1, int(0.5e-9 * P["hs_rate"] * os_)))        # 500 ps edges
    x = np.convolve(x, ker / ker.sum(), "same") * P["hs_swing"]
    f = np.fft.rfftfreq(len(x), 1 / (P["hs_rate"] * os_))
    w = 2j * np.pi * f
    gl = (lossdb / 8.686) * np.sqrt(f / 240e6) + w * math.sqrt(eeff) / C0 * length_mm / 1000
    ch, sh = np.cosh(gl), np.sinh(gl)
    L, Cc = lc
    con = np.array([[1 + w * w * L * Cc, w * L], [w * Cc, np.ones_like(w)]])

    def mul(a, b):
        return np.array([[a[0][0] * b[0][0] + a[0][1] * b[1][0], a[0][0] * b[0][1] + a[0][1] * b[1][1]],
                         [a[1][0] * b[0][0] + a[1][1] * b[1][0], a[1][0] * b[0][1] + a[1][1] * b[1][1]]])
    m = mul(mul(con, np.array([[ch, zline * sh], [sh / zline, ch]])), con)
    H = 2 / (m[0][0] + m[0][1] / zref + m[1][0] * zref + m[1][1])
    y = np.fft.irfft(np.fft.rfft(x) * H, len(x))
    best = None
    for k in range(os_):                      # best sampling phase; align with the known bits
        for lag in range(0, 4):
            smp = y[k::os_][lag:len(lvl)][20:-20]
            ref = np.array(lvl)[:len(lvl) - lag][20:-20][:len(smp)]
            o = (smp[:len(ref)] * ref).min()
            if best is None or o > best[0]:
                best = (o, k, lag)
    return best[0], y, best[1]


def schedule(devs, pkts=None, ms=2000, hog_ms=0.0, seed=2):
    """Round-robin bulk scheduler. devs: name -> (offered byte/s, device buffer bytes).
    Each microframe carries `pkts` 512-byte packets. Returns delivered byte/s, lost fraction and peak buffer."""
    pkts = pkts or P["bulk_pkts"]
    rng = np.random.default_rng(seed)
    names = list(devs)
    q = dict.fromkeys(names, 0.0)
    got, lost, peak = dict.fromkeys(names, 0.0), dict.fromkeys(names, 0.0), dict.fromkeys(names, 0.0)
    rr = 0
    stall = 0
    for uf in range(ms * 8):
        for n in names:
            q[n] += devs[n][0] * 125e-6
            if q[n] > devs[n][1]:
                lost[n] += q[n] - devs[n][1]
                q[n] = devs[n][1]
            peak[n] = max(peak[n], q[n])
        if stall:
            stall -= 1
            continue
        if hog_ms and rng.random() < 1 / 800:         # the host is busy now and then
            stall = int(hog_ms * 8)
        for _ in range(pkts):
            for k in range(len(names)):
                n = names[(rr + k) % len(names)]
                if q[n] >= 512:
                    q[n] -= 512
                    got[n] += 512
                    rr = (rr + k + 1) % len(names)
                    break
    T = ms / 1000
    return {n: (got[n] / T, lost[n] / (devs[n][0] * T), peak[n]) for n in names}


def main():
    r = Report("s02_usb", "USB signals and data rates", "finite-difference field solver, transmission-line eye, packet scheduler")
    m = plt()
    F = C.FFC
    z, ee = diff_impedance(F["data_w"], F["pitch"], P["flex_h"], P["flex_cu"], P["flex_er"], P["flex_cover"])
    ok = 76.5 <= z <= 103.5
    lo_, hi_ = (diff_impedance(F["data_w"] + d, F["pitch"], P["flex_h"], P["flex_cu"], P["flex_er"], P["flex_cover"])[0] for d in (.025, -.025))
    r.add("OK" if ok else "RISK", f"data pair impedance ({F['data_w']} mm traces, {P['flex_h'] * 1000:.0f} um over ground)", f"{z:.0f} ohm", "90 ohm +-15 %",
          f"{lo_:.0f} to {hi_:.0f} ohm if the traces come out 0.025 mm wider or narrower")
    r.value("z_diff", z)
    widths = np.round(np.arange(0.05, 0.3001, 0.025), 3)
    zs = [diff_impedance(w, F["pitch"], P["flex_h"], P["flex_cu"], P["flex_er"], P["flex_cover"])[0] for w in widths]
    wfix = float(np.interp(-90, [-q for q in zs], widths)) if zs[0] > 90 else None
    if wfix:
        zf, eef = diff_impedance(round(wfix / 0.0125) * 0.0125, F["pitch"], P["flex_h"], P["flex_cu"], P["flex_er"], P["flex_cover"])
        r.value("w_90_ohm", wfix)
    else:
        zf, eef = 90.0, ee
        r.add("INFO", "no trace of 0.05 mm or wider reaches 90 ohm", f"{zs[0]:.0f} ohm at best", "", "open up the ground plane under the pair")
    worst, rows = None, {}
    for name, pts, *_ in C.FFC_ROUTES:
        L = sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))
        loss = 0.0045 * L                     # dB at 240 MHz for a narrow flex pair
        e0, y0, k0 = eye(z, ee, L, loss)
        e1, y1, k1 = eye(zf, eef, L, loss)
        rows[name] = (L, e0, e1)
        if worst is None or e0 < worst[1]:
            worst = (name, e0, y0, e1, y1, L, k0, k1)
    r.value("eyes_v", rows)
    r.add("OK" if worst[1] > P["hs_eye"] * 1.3 else ("RISK" if worst[1] > P["hs_eye"] else "FAULT"), "worst 480 Mbit/s eye as drawn",
          f"{worst[1] * 1e3:.0f} mV at the end of {worst[0]} ({worst[5]:.0f} mm)", f"{P['hs_eye'] * 1e3:.0f} mV",
          f"the margin also has to cover the board's own traces and noise")

    k = schedule({"HackRF": (P["rate_hackrf"], 32768)}, hog_ms=0.3)["HackRF"]
    r.add("OK" if k[1] < 1e-6 else "RISK", "HackRF alone on the Mac's charging port at 20 Msample/s", f"{k[0] / 1e6:.1f} MB/s delivered, {k[1] * 100:.2f} % lost",
          "no loss", "32 kB on-board buffer, host pauses of 0.3 ms")
    # everything else shares the bus of the Mac's data port, through the dock's hub and the hub board
    tuners = {f"tuner {i}": (P["rate_kraken"] / 5, 16384) for i in range(5)}
    shared = {**tuners, "Airspy HF+": (P["rate_airspy"], 16384), "LTE modem": (P["rate_lte"], 65536), "Wi-Fi": (60e6, 65536),
              "Proxmark3": (0.8e6, 4096), "Flipper Zero": (0.3e6, 4096), "BLE sniffer": (0.1e6, 4096), "LoRa": (0.01e6, 4096)}
    k = schedule(shared, hog_ms=0.3)
    lost = max(k[n][1] for n in [*tuners, "Airspy HF+"])
    r.add("OK" if lost < 1e-6 else "RISK", "KrakenSDR (5 x 2.4 Msample/s) and Airspy on the Mac's data port while Wi-Fi and LTE run flat out",
          f"{sum(k[n][0] for n in tuners) / 1e6:.1f} MB/s and {k['Airspy HF+'][0] / 1e6:.1f} MB/s, {lost * 100:.2f} % lost", "no loss", f"LTE gets {k['LTE modem'][0] * 8 / 1e6:.0f} of 150 Mbit/s, Wi-Fi {k['Wi-Fi'][0] * 8 / 1e6:.0f} Mbit/s")
    one = schedule({"HackRF": (P["rate_hackrf"], 32768), "KrakenSDR": (P["rate_kraken"], 16384)})
    r.add("INFO", "if HackRF and KrakenSDR shared one bus", f"HackRF would lose {one['HackRF'][1] * 100:.0f} %, KrakenSDR {one['KrakenSDR'][1] * 100:.0f} %", "",
          "so each has a port of the Mac to itself: the HackRF the charging port, the KrakenSDR the data port")
    r.value("shared_bus", k)

    fig, ax = m.subplots(1, 2, figsize=(9, 3.1))
    ax[0].plot(widths, zs, marker="o", ms=3)
    ax[0].axhspan(76.5, 103.5, color="#1a8f6f", alpha=.12, lw=0)
    ax[0].plot([F["data_w"]], [z], "o", color="#d9622b")
    ax[0].annotate("as designed", (F["data_w"], z), textcoords="offset points", xytext=(8, 6))
    ax[0].set(title="Data pair impedance", xlabel="trace width, mm", ylabel="ohm differential")
    os_ = 16
    for a, y, k, t in ((ax[1], worst[2], worst[6], f"Eye at the end of the worst cable: {worst[0]}"),):
        T = np.arange(2 * os_) / os_ / P["hs_rate"] * 1e9
        for b in range(30, 330):
            a.plot(T, y[b * os_:(b + 2) * os_] * 1e3, color="#2a78d6", alpha=.12, lw=.7)
        c = (k / os_ + (1 if k < os_ / 2 else 0)) / P["hs_rate"] * 1e9          # sampling instant
        a.fill([c - .4, c, c + .4, c], [0, 150, 0, -150], color="#d9622b", alpha=.35, lw=0)
        a.set(title=t, xlabel="ns", ylabel="mV", ylim=(-620, 620))
    fig.tight_layout()
    fig.savefig(RES / "usb.png")
    r.save()


if __name__ == "__main__":
    main()
