"""Radios and their software: simulated antenna signals go through a model of each receiver
and into the real, unmodified decoders (dump1090, rtl_433, multimon-ng, gpsdecode).
Direction finding, GPS acquisition and LoRa are checked with their own signal chains."""
import json
import math
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from common import RES, Report, plt
from params import P

KTB = -174.0


def run(cmd, inp=None, timeout=60):
    return subprocess.run(cmd, input=inp, capture_output=True, timeout=timeout)


def rx8(x, fs, dbm, nf, rng, fullscale=0.25):
    """Signal at `dbm` + thermal noise for noise figure nf, AGC, 8-bit I/Q like the HackRF and RTL-SDR."""
    n = 10 ** ((KTB + 10 * math.log10(fs) + nf) / 20)
    y = x * 10 ** (dbm / 20) + n / math.sqrt(2) * (rng.normal(size=len(x)) + 1j * rng.normal(size=len(x)))
    y *= fullscale / max(np.sqrt((abs(y) ** 2).mean()), np.percentile(abs(y), 99.9) / 3)
    q = np.empty(2 * len(y))
    q[0::2], q[1::2] = y.real, y.imag
    return np.clip(np.round(q * 127.5 + 127.5), 0, 255).astype(np.uint8)


# ------------------------------------------------------------------ ADS-B -> dump1090
def crc24(bits):
    reg = 0
    for b in bits:
        reg = ((reg << 1) | int(b)) & 0x1FFFFFF
        if reg & 0x1000000:
            reg ^= 0x1FFF409
    return reg


def adsb_frame(icao, rng):
    head = [int(c) for c in f"{17:05b}{5:03b}{icao:024b}"]
    me = [int(c) for c in f"{4:05b}{3:03b}"] + [int(c) for ch in "SLED0001" for c in f"{(ord(ch) - 64 if ch.isalpha() else ord(ch)) & 63:06b}"]
    d = head + me
    return d + [int(c) for c in f"{crc24(d + [0] * 24):024b}"]


def adsb(dbm, nf, n=120, seed=3):
    """n identification squitters at `dbm` at the HackRF's antenna jack; nf: noise figure from there on. How many does dump1090 decode?"""
    rng = np.random.default_rng(seed)
    fs, up = 2_400_000, 10            # dump1090-mutability expects 2.4 Msample/s
    icaos = [int(v) for v in rng.integers(0x400000, 0x4FFFFF, n)]
    gap = 3000
    x = np.zeros(n * gap * up + 5000, complex)
    for i, ic in enumerate(icaos):
        pre = np.zeros(16)
        pre[[0, 2, 7, 9]] = 1
        chips = np.r_[pre, np.ravel([(1, 0) if b else (0, 1) for b in adsb_frame(ic, rng)])]
        s = np.repeat(chips, 12)               # 0.5 us chips at 24 Msample/s, then averaged down
        at = i * gap * up + int(rng.integers(0, 20 * up))
        x[at:at + len(s)] = s * np.exp(1j * (rng.uniform(0, 6.3) + 2 * np.pi * rng.uniform(-3e4, 3e4) * np.arange(len(s)) / (fs * up)))
    x = x[:len(x) // up * up].reshape(-1, up).mean(1)
    raw = rx8(x, fs, dbm, nf, rng)
    with tempfile.NamedTemporaryFile(suffix=".bin") as f:
        f.write(raw.tobytes() + bytes([127] * 600000))
        f.flush()
        o = run(["dump1090-mutability", "--ifile", f.name, "--raw", "--no-fix"]).stdout.decode()
    heard = {ln[3:9].lower() for ln in o.splitlines() if ln.startswith("*8d")}
    return sum(f"{ic:06x}" in heard for ic in icaos) / n


# ------------------------------------------------------------------ 433 MHz weather sensor -> rtl_433
def sensor(dbm, temp=21.7, hum=48, seed=4, nf=None):
    rng = np.random.default_rng(seed)
    fs = 250_000
    bits = [int(c) for c in f"{0xA7:08b}{1:01b}{0:01b}{1:02b}{int(round(temp * 10)) & 0xFFF:012b}{15:04b}{hum:08b}"]
    us = lambda t: int(t * fs / 1e6)
    pkt = []
    for b in bits:
        pkt += [np.ones(us(500)), np.zeros(us(2000 if b else 1000))]
    pkt += [np.ones(us(500)), np.zeros(us(4000))]
    env = np.r_[np.zeros(us(60000)), np.tile(np.concatenate(pkt), 12), np.zeros(us(120000))]
    x = env * np.exp(2j * np.pi * 9e3 * np.arange(len(env)) / fs)
    with tempfile.NamedTemporaryFile(suffix="_433.92M_250k.cu8") as f:
        f.write(rx8(x, fs, dbm, P["nf_db"]["KrakenSDR"] if nf is None else nf, rng, .2).tobytes())
        f.flush()
        o = run(["rtl_433", "-r", f.name, "-F", "json", "-R", "19"]).stdout.decode()
    for ln in o.splitlines():
        try:
            j = json.loads(ln)
        except json.JSONDecodeError:
            continue
        if abs(j.get("temperature_C", 99) - temp) < .05 and j.get("humidity") == hum:
            return True
    return False


# ------------------------------------------------------------------ APRS packet at 144.8 MHz -> multimon-ng
def aprs(dbm, seed=5):
    rng = np.random.default_rng(seed)
    fa, up = 22050, 4
    fs = fa * up
    addr = lambda c, s, last: bytes([ord(ch) << 1 for ch in c.ljust(6)] + [0x60 | s << 1 | last])
    body = addr("APRS", 0, 0) + addr("SLED", 1, 1) + b"\x03\xf0" + b"!4730.00N/01903.00E>sled test"
    crc = 0xFFFF
    for b in body:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0x8408 if crc & 1 else crc >> 1
    body += (crc ^ 0xFFFF).to_bytes(2, "little")
    bits, ones = [], 0
    for b in body:
        for k in range(8):
            v = b >> k & 1
            bits.append(v)
            ones = ones + 1 if v else 0
            if ones == 5:
                bits.append(0)
                ones = 0
    flag = [0, 1, 1, 1, 1, 1, 1, 0]
    bits = flag * 40 + bits + flag * 6
    tone, tones = 0, []
    for b in bits:
        tone ^= 1 - b
        tones.append(2200 if tone else 1200)
    nn = np.arange(int(len(bits) * fs / 1200))
    f = np.array(tones)[np.minimum((nn * 1200 / fs).astype(int), len(bits) - 1)]
    audio = np.r_[np.zeros(fs // 5), np.sin(2 * np.pi * np.cumsum(f) / fs), np.zeros(fs // 5)]
    x = np.exp(2j * np.pi * np.cumsum(3000 * audio) / fs)
    bw = 15e3
    nf = P["airspy_mds_dbm"] - (KTB + 10 * math.log10(500))          # from the maker's MDS
    n = 10 ** ((KTB + 10 * math.log10(fs) + nf) / 20)
    y = x * 10 ** (dbm / 20) + n / math.sqrt(2) * (rng.normal(size=len(x)) + 1j * rng.normal(size=len(x)))
    k = np.arange(-60, 61)
    h = np.sinc(bw / fs * k) * np.hamming(121)
    y = np.convolve(y, h / h.sum(), "same")
    a = np.angle(y[1:] * y[:-1].conj())
    a = a[:len(a) // up * up].reshape(-1, up).mean(1)
    s16 = np.clip(a / (2 * np.pi * 3000 / fs) * 12000, -32000, 32000).astype("<i2")
    with tempfile.NamedTemporaryFile(suffix=".raw") as f_:
        f_.write(s16.tobytes())
        f_.flush()
        o = run(["multimon-ng", "-q", "-a", "AFSK1200", "-t", "raw", f_.name]).stdout.decode(errors="replace")
    return "SLED-1" in o and "sled test" in o


# ------------------------------------------------------------------ GNSS: position text -> gpsd, and acquisition
def nmea():
    def s(b):
        c = 0
        for ch in b:
            c ^= ord(ch)
        return f"${b}*{c:02X}\r\n"
    t = (s("GPRMC,101500.00,A,4730.0000,N,01903.0000,E,0.0,0.0,221226,,,A") + s("GPGGA,101500.00,4730.0000,N,01903.0000,E,1,08,1.0,120.0,M,40.0,M,,")
         + s("GPRMC,101501.00,A,4730.0000,N,01903.0000,E,0.0,0.0,221226,,,A") + s("GPGGA,101501.00,4730.0000,N,01903.0000,E,1,08,1.0,120.0,M,40.0,M,,"))
    o = run(["gpsdecode"], t.encode()).stdout.decode()
    fix = [json.loads(q) for q in o.splitlines() if '"TPV"' in q]
    return any(abs(q.get("lat", 0) - 47.5) < 1e-6 and abs(q.get("lon", 0) - 19.05) < 1e-6 for q in fix)


def ca_code(prn_taps=(2, 6)):
    g1, g2, out = [1] * 10, [1] * 10, []
    for _ in range(1023):
        out.append(g1[9] ^ g2[prn_taps[0] - 1] ^ g2[prn_taps[1] - 1])
        g1 = [g1[2] ^ g1[9]] + g1[:9]
        g2 = [g2[1] ^ g2[2] ^ g2[5] ^ g2[7] ^ g2[8] ^ g2[9]] + g2[:9]
    return 1 - 2 * np.array(out)


def acquire(cn0, coh_ms, noncoh, trials=40, seed=6, span=5000):
    """Chance of finding a GPS satellite anywhere within +-span Hz of Doppler, whatever the listening time.
    Parallel code search; Doppler bins are 1/(2 T) apart, so a longer coherent time needs more of them.
    Left out: navigation bit flips and the code's own Doppler drift, which a receiver corrects for."""
    rng = np.random.default_rng(seed)
    c = np.repeat(ca_code(), 2)
    N, fs = len(c), 2.046e6                               # N is exactly 1 ms, so 1 kHz is one FFT bin
    C_ = np.fft.fft(c).conj()
    t = np.arange(coh_ms * N) / fs
    amp = math.sqrt(10 ** (cn0 / 10) / fs)
    step = 500 / coh_ms
    fine = np.arange(2 * coh_ms) * step                   # offsets inside 1 kHz; the rest are FFT shifts
    wipe = np.exp(-2j * np.pi * fine[:, None] * t)
    shifts = np.arange(-span // 1000, span // 1000 + 1)
    idx = (np.arange(N) + shifts[:, None]) % N
    ok = 0
    for _ in range(trials):
        dop, lag = rng.uniform(-span, span), rng.integers(N)
        code = np.tile(np.roll(c, lag), coh_ms)
        acc = np.zeros((len(fine), len(shifts), N))
        for k in range(noncoh):
            x = amp * code * np.exp(2j * np.pi * dop * (t + k * coh_ms * 1e-3))
            x = x + (rng.normal(size=t.size) + 1j * rng.normal(size=t.size)) / math.sqrt(2)
            X = np.fft.fft((wipe * x).reshape(len(fine), coh_ms, N).sum(1), axis=1)
            acc += abs(np.fft.ifft(X[:, idx] * C_, axis=2)) ** 2
        ok += abs((np.argmax(acc) % N) - lag) <= 1
    return ok / trials


# ------------------------------------------------------------------ KrakenSDR direction finding
def doa(mhz, sigma_mm, snr_db=20, spacing=0.45, trials=150, cal_db=25, seed=7):
    """RMS bearing error, 5-element circular array, MUSIC. Tuner phases are random at start-up and are
    removed by the KrakenSDR's own noise source; errors of the pigtails and the cover's cables sit outside it and stay."""
    rng = np.random.default_rng(seed)
    lam = 299.792458 / mhz
    R = spacing * lam / (2 * math.sin(math.pi / 5))
    ph = 2 * np.pi * np.arange(5) / 5
    grid = np.radians(np.arange(0, 360, .5))
    A = np.exp(2j * np.pi * R / lam * np.cos(grid[None] - ph[:, None]))
    N, err = 1024, []
    for _ in range(trials):
        th = rng.uniform(0, 2 * np.pi)
        tuner = np.exp(1j * rng.uniform(0, 2 * np.pi, 5)) * 10 ** (rng.normal(0, 1, 5) / 20)
        cable = np.exp(2j * np.pi * rng.normal(0, sigma_mm, 5) / (lam * 1000 * .7))
        nz = lambda s: (rng.normal(size=s) + 1j * rng.normal(size=s)) / math.sqrt(2)
        ref = nz(N)
        cal = tuner[:, None] * ref + nz((5, N)) * 10 ** (-cal_db / 20)
        w = (cal @ ref.conj()) / N
        x = tuner[:, None] * (cable * np.exp(2j * np.pi * R / lam * np.cos(th - ph)))[:, None] * nz(N) + nz((5, N)) * 10 ** (-snr_db / 20)
        x = x / w[:, None]
        U = np.linalg.eigh(x @ x.conj().T / N)[1][:, :4]
        g = grid[np.argmin((abs(U.conj().T @ A) ** 2).sum(0))]
        err.append(math.degrees((g - th + math.pi) % (2 * math.pi) - math.pi))
    return float(np.sqrt(np.mean(np.square(err))))


# ------------------------------------------------------------------ LoRa
def lora_ser(sf, snr_db, n=400, seed=8):
    rng = np.random.default_rng(seed)
    M = 2 ** sf
    k = np.arange(M)
    sy = rng.integers(0, M, n)
    x = np.exp(2j * np.pi * sy[:, None] * k / M)          # after de-chirping, a symbol is a tone
    y = x * 10 ** (snr_db / 20) + (rng.normal(size=x.shape) + 1j * rng.normal(size=x.shape)) / math.sqrt(2)
    return float((np.argmax(abs(np.fft.fft(y, axis=1)), 1) != sy).mean())


def threshold(fn, lo, hi, want=.9, step=1.0):
    """Lowest level at which fn reaches `want`, scanning up."""
    out = []
    v = lo
    while v <= hi:
        out.append((v, float(fn(v))))
        if len(out) > 1 and out[-1][1] >= want and out[-2][1] >= want:
            break
        v += step
    good = [a for i, (a, b) in enumerate(out) if all(q[1] >= want for q in out[i:])]
    return (good[0] if good else None), out


def main():
    r = Report("s05_receivers", "Receivers and their software", "synthetic signals into dump1090, rtl_433, multimon-ng, gpsdecode; NumPy signal chains")
    m = plt()
    s3 = json.loads((RES / "s03_antennas.json").read_text())["values"]["solo"]
    s4 = json.loads((RES / "s04_interference.json").read_text())["values"]
    from s04_interference import PIG, coax, friis
    nf_air = s4["hackrf_nf"]["aircraft, 1090 MHz filter"]
    with ThreadPoolExecutor(4) as ex:
        fa = ex.submit(threshold, lambda d: adsb(d, nf_air["amplified"]), -106, -74, .9, 1)
        fb = ex.submit(threshold, lambda d: adsb(d, nf_air["plain"]), -98, -66, .9, 1)
        fs = ex.submit(threshold, lambda d: np.mean([sensor(d, seed=s) for s in range(4)]), -124, -90, .9, 2)
        fp = ex.submit(threshold, lambda d: np.mean([aprs(d, seed=s) for s in range(4)]), -134, -100, .9, 2)
        (ta, ca), (tb, cb), (ts, cs), (tp, cp) = fa.result(), fb.result(), fs.result(), fp.result()
    r.add("OK" if ta is not None else "FAULT", "HackRF → dump1090 (aircraft transponders)", f"90 % of frames decoded at {ta} dBm" if ta is not None else "never decodes")
    if ta is not None:
        km = lambda level: 10 ** ((51 + 0 - level + friis(1, 1090)) / 20) / 1000
        r.add("INFO", "free-space range for a 125 W transponder", f"{km(ta):.0f} km with filter and amplifier, {km(tb):.0f} km for the bare HackRF ({tb} dBm)", "",
              "ANT500 whip taken as 0 dBi; the horizon ends it sooner: about 420 km for an aircraft at 10 km")
    r.add("OK" if ts is not None else "FAULT", "KrakenSDR channel → rtl_433 (433 MHz weather sensor)", f"decodes from {ts} dBm" if ts is not None else "never decodes")
    r.add("OK" if tp is not None else "FAULT", "Airspy HF+ → multimon-ng (144.8 MHz APRS)", f"decodes from {tp} dBm" if tp is not None else "never decodes")
    r.add("OK" if nmea() else "FAULT", "modem GNSS text → gpsd's decoder", "position decoded correctly")

    cn0 = s4["gnss_cn0"]
    grid = [(1, 10), (10, 10), (10, 40)]
    with ThreadPoolExecutor(3) as ex:
        pr = list(ex.map(lambda q: acquire(cn0, *q, trials=16 if q[1] == 40 else 24), grid))
    r.add("OK" if pr[1] > .9 else ("RISK" if pr[2] > .9 else "FAULT"), f"GPS satellite found at {cn0:.0f} dB-Hz (no amplifier)",
          f"{pr[0] * 100:.0f} % in 10 ms, {pr[1] * 100:.0f} % in 0.1 s, {pr[2] * 100:.0f} % in 0.4 s of listening", "90 %", "open sky, any Doppler within 5 kHz; navigation bit flips left out")

    mism = [0, .5, 1, 2, 5, 10]
    curves = {f: [doa(f, s) for s in mism] for f in (433, 868, 1700)}
    r.add("OK" if curves[868][1] < 1.5 else "FAULT", "KrakenSDR bearing error with pigtails matched to 0.5 mm, 868 MHz", f"{curves[868][1]:.1f} deg rms", "1.5 deg")
    r.add("RISK", "same with ordinary cut-to-length cables (5 mm)", f"{curves[868][4]:.1f} deg at 868 MHz, {curves[1700][4]:.1f} deg at 1.7 GHz", "1.5 deg",
          "the KrakenSDR's own calibration cannot see the pigtails or the cover's cables, so order both as matched sets")
    r.value("doa", {str(k): v for k, v in curves.items()})

    sn = np.arange(-26, 0, 1.0)
    ser = {sf: [lora_ser(sf, s) for s in sn] for sf in (7, 10, 12)}
    sens = {}
    for sf in ser:
        th = next(s for s, e in zip(sn, ser[sf]) if e < .01)
        sens[sf] = KTB + 10 * math.log10(125e3) + P["nf_db"]["LoRa"] + th
    e = s3["LoRa"]["total_eff_db"] - coax(PIG["LoRa"], 868)
    f12 = 10 ** ((14 + 0 + e - sens[12] - 15 - 31.2) / 35)         # 14 dBm node, 15 dB fade margin, exponent 3.5 from 1 m
    r.add("OK", "LoRa sensitivity, SF7 / SF12", f"{sens[7]:.0f} / {sens[12]:.0f} dBm", "", f"about {f12 / 1000:.1f} km to a 14 dBm node in a built-up area (path-loss exponent 3.5)")

    fig, ax = m.subplots(1, 3, figsize=(12, 3.2))
    for c, n in ((ca, "ADS-B, dump1090"), (cb, "same, bare HackRF"), (cs, "433 MHz sensor, rtl_433"), (cp, "APRS, multimon-ng")):
        ax[0].plot(*zip(*c), marker="o", ms=3, label=n)
    ax[0].set(title="Real decoders on simulated signals", xlabel="dBm at the receiver", ylabel="share decoded")
    ax[0].legend(loc="upper right", bbox_to_anchor=(1, .82), fontsize=6.5)
    for f, c in curves.items():
        ax[1].plot(mism, c, marker="o", ms=3, label=f"{f} MHz")
    ax[1].set(title="Bearing error from cable mismatch", xlabel="mismatch per cable, mm rms", ylabel="degrees rms")
    ax[1].legend()
    for sf, e_ in ser.items():
        ax[2].semilogy(sn, np.maximum(e_, 1e-3), label=f"SF{sf}")
    ax[2].set(title="LoRa symbol errors", xlabel="SNR in 125 kHz, dB", ylabel="error rate")
    ax[2].legend()
    fig.tight_layout()
    fig.savefig(RES / "receivers.png")
    r.save()


if __name__ == "__main__":
    main()
