"""Starts KrakenRF's own direction finder (krakensdr_doa) with what the sled needs and the original lacks:

- **The cover's bearing table.** The original takes the five whips for an ideal circle in free space. Beside a laptop that is wrong by
  17 to 59 degrees, so with ARRAY=cover the angle comes from scripts/cover_bearing.py and the measured or calculated table.
- **No answer instead of a wrong one.** Without a lid angle, outside the table's lid angles or away from its frequencies there is no
  bearing. sled.json beside the bearings says why.
- **No bearing before the receivers are aligned.** The original gives wrong ones during the first seconds.
- **Heading from the start.** The original only asks gpsd once somebody has opened its web page.
- **The bearings on port 8081**, without PHP and Node.js, and read-only. Beside them spectrum.json, the band for the app's picture.

The original's files are not changed. Settings: /etc/sled.conf (ARRAY, LID, TABLE). The Mac sends its lid angle to UDP port 2951.

    python direction_finder.py /opt/sled/krakensdr/krakensdr_doa"""
import functools
import http.server
import json
import os
import socket
import sys
import threading
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1] / "scripts"), str(HERE.parents[1] / "radios")]
import cover_bearing  # noqa: E402
import spectrum  # noqa: E402

NEAR = 0.02                 # how far from a table's frequency it is still used, as a part of that frequency
OLD = 20.0                  # s after which the last lid angle no longer counts


class Lid:
    """The angle of the lid past upright, in degrees. The Mac sends the angle between lid and keyboard."""

    def __init__(self, fixed=None, port=2951):
        self.fixed, self.value, self.at = fixed, None, -1e9
        if fixed is None:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.sock.bind(("0.0.0.0", port))
            threading.Thread(target=self._listen, daemon=True).start()

    def _listen(self):
        while True:
            try:
                v = float(json.loads(self.sock.recv(200))["lid"])
            except (ValueError, KeyError, TypeError, OSError):
                continue
            if 0 <= v <= 360:
                self.value, self.at = v, time.monotonic()

    def lean(self):
        if self.fixed is not None:
            return self.fixed - 90
        return self.value - 90 if self.value is not None and time.monotonic() - self.at < OLD else None


def tables(path):
    """{MHz: Table} from the file that sim/s12_cover.py writes. Names in it: <MHz>_<degrees past upright>."""
    by = {}
    with np.load(path) as z:
        for name in z:
            mhz, lean = name.split("_")
            by.setdefault(float(mhz), {})[float(lean)] = z[name]
    return {mhz: cover_bearing.Table(r) for mhz, r in by.items()}


def find(samples, hz, tab, lean):
    """(bearing, sharpness over 360 degrees, None) or (None, None, the reason why there is none)."""
    mhz = min(tab, key=lambda q: abs(q - hz / 1e6))
    if abs(hz / 1e6 - mhz) > NEAR * mhz:
        return None, None, f"no table for {hz / 1e6:.3f} MHz, only for {', '.join(f'{q:g}' for q in sorted(tab))} MHz"
    if lean is None:
        return None, None, "the Mac does not send its lid angle"
    try:
        a = tab[mhz].at(lean)
    except ValueError:
        return None, None, f"the lid leans {lean:.0f} degrees back; the table covers {tab[mhz].angles[0]:.0f} to {tab[mhz].angles[-1]:.0f}"
    cov = cover_bearing.covariance(samples)
    deg, _ = cover_bearing.bearing(cov, tab[mhz], lean)
    a = a / np.linalg.norm(a, axis=0)
    p = np.einsum("ij,ik,kj->j", a.conj(), cov, a).real / np.trace(cov).real
    return deg, 1 / (1.001 - np.minimum(p, 1.0)), None          # the same peak as p, drawn as sharp as the original draws its own


def with_table(processor, tab, lid, note):
    """Puts the table into krakensdr_doa's SignalProcessor. Its other results (SNR and so on) stay its own."""
    original = processor.estimate_DOA

    @functools.wraps(original)
    def estimate_DOA(self, samples, vfo_freq):
        original(self, samples, vfo_freq)
        lean = lid.lean()
        head = self.module_receiver.iq_header
        if head.delay_sync_flag and head.iq_sync_flag:
            deg, sharp, why = find(np.asarray(samples), float(vfo_freq), tab, lean)
        else:                                               # the original gives bearings here too, and they are wrong
            deg, sharp, why = None, None, "the five receivers are still being aligned with each other"
        note(why, lean)
        self.DOA = (np.full(360, np.nan) if sharp is None else sharp).astype(np.complex64)      # not a number: the original then leaves this one out
        return 0.0 if deg is None else float(deg)
    processor.estimate_DOA = estimate_DOA


class Note:
    """sled.json beside the bearings: what `sled status` on the Mac shows."""

    def __init__(self, path):
        self.path, self.last, self.at = path, 0, 0.0

    def __call__(self, why, lean):
        if why == self.last and time.monotonic() - self.at < 5:
            return
        if why != self.last:
            print("bearings:", why or "good", flush=True)
        self.last, self.at = why, time.monotonic()
        new = self.path.with_suffix(".new")
        new.write_text(json.dumps(dict(time=time.time(), problem=why, lid=None if lean is None else round(lean + 90, 1))))
        os.replace(new, self.path)


def show_band(receiver, path):
    """spectrum.json: what the first receiver hears. Written as often as KrakenRF's program fetches samples, but at most four times a second."""
    original, last = receiver.get_iq_online, [0.0]
    band = spectrum.Sum()

    @functools.wraps(original)
    def get_iq_online(*a, **k):
        out = original(*a, **k)
        try:
            x, head = receiver.iq_samples, receiver.iq_header
            if time.monotonic() - last[0] >= spectrum.EVERY and not head.noise_source_state and getattr(x, "ndim", 0) == 2 and x.shape[1] >= spectrum.N:
                last[0] = time.monotonic()
                band.add(np.asarray(x[0, :256 * spectrum.N], np.complex64))         # a part of the block is enough for a picture
                new = path.with_suffix(".new")
                new.write_text(spectrum.as_json(float(head.rf_center_freq) / 1e6, float(head.sampling_freq), band.take()))
                os.replace(new, path)
        except (AttributeError, OSError, TypeError, ValueError) as e:              # the picture must never cost a bearing
            print("spectrum:", e, flush=True)
        return out
    receiver.get_iq_online = get_iq_online


def settings(path, first):
    """The original's settings file, made once. Later changes belong to its web page."""
    if not path.exists():
        path.write_text(json.dumps(first, indent=2))


def serve(folder, port=8081):
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **k):
            super().__init__(*a, directory=str(folder), **k)

        def end_headers(self):
            self.send_header("Cache-Control", "no-store")
            super().end_headers()

        def log_message(self, *a):
            pass
    threading.Thread(target=http.server.ThreadingHTTPServer(("0.0.0.0", port), Quiet).serve_forever, daemon=True).start()


def main():
    doa = Path(sys.argv[1]).resolve()
    e = os.environ
    share = doa / "_share"
    share.mkdir(exist_ok=True)
    mhz = float(e.get("MHZ", "434"))
    settings(share / "settings.json", dict(
        center_freq=mhz, vfo_freq_0=mhz * 1e6, vfo_bw_0=12500, uniform_gain=40.2, ant_arrangement="UCA", ant_spacing_meters=0.07, doa_method="MUSIC",
        doa_data_format="Kraken App", station_id="sled", location_source="gpsd", gps_min_speed=2, gps_min_speed_duration=0, mapping_server_url="", krakenpro_key=""))
    ui = doa / "_ui/_web_interface"
    os.chdir(doa)
    sys.path.insert(0, str(ui))
    import variables  # noqa: F401  adds the original's other folders to the path
    from kraken_sdr_signal_processor import SignalProcessor
    if e.get("ARRAY", "cover") == "cover":
        fixed = float(e["LID"]) if e.get("LID") else None
        with_table(SignalProcessor, tables(e.get("TABLE") or HERE.parents[1] / "sim/results/cover_table.npz"), Lid(fixed), Note(share / "sled.json"))
    serve(share)
    import maindash
    from views import main as page
    maindash.app.layout = page.layout
    from callbacks import display_page, main, update_daq_params  # noqa: F401  its order: callbacks after the layout
    w = maindash.web_interface
    show_band(w.module_receiver, share / "spectrum.json")
    if w.location_source == "gpsd":
        threading.Thread(target=heading, args=(w.module_signal_processor,), daemon=True).start()
    maindash.app.run_server(debug=False, host="0.0.0.0", port=8080)


def heading(processor):
    while True:
        try:
            if processor.enable_gps():
                return
        except Exception as e:                              # gpsd is not up yet
            print("gpsd:", e, flush=True)
        time.sleep(5)


if __name__ == "__main__":
    main()
