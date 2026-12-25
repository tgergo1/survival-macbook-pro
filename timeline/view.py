"""The map and timeline page: one HTML file with the data inside. It loads nothing from the network, so looking at it
tells no map server where the sled has been."""
import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .store import Store, _by_entity, metres, radio, visits

MOST = 4000                 # things on one page


def data(store, since, until):
    ents = []
    rays, points = [], []
    for e, rows in _by_entity(store.db, since, until, None, True).items():
        r0 = rows[0]
        vs = []
        for w in visits(rows):
            best = max(w, key=lambda r: -999 if r["rssi"] is None else r["rssi"])
            vs.append([round(w[0]["t0"]), round(max(r["t1"] for r in w)), sum(r["n"] for r in w), best["lat"], best["lon"], best["rssi"]])
        meta = store.db.execute("select stable, mine from entity where id=?", (e,)).fetchone()
        own = [[round(r["t0"]), r["own_lat"], r["own_lon"]] for r in rows if r["own_lat"] is not None]
        step = max(1, len(own) // 300)
        ents.append(dict(e=e, k=r0["kind"], n=r0["label"] or r0["name"], i=r0["key"], s=meta["stable"], m=meta["mine"], v=vs, p=own[::step], r=radio(r0["source"]),
                         x={k: v for k, v in json.loads(rows[-1]["info"]).items() if isinstance(v, (int, float, str))}))
        rays += [[round(r["t0"]), r["lat"], r["lon"], round(r["bearing"], 1), e] for r in rows if r["bearing"] is not None and r["lat"] is not None]
    ents.sort(key=lambda q: -q["v"][-1][1])
    kept = ents[:MOST]
    ids = {q["e"] for q in kept}
    rays = [r for r in rays if r[4] in ids]
    rays = rays[::max(1, len(rays) // 1500)]
    for f in store.db.execute("select t,lat,lon from fix where t>=? and t<? order by t", (since, until)):
        if not points or metres(points[-1][1], points[-1][2], f["lat"], f["lon"]) > 25:
            points.append([round(f["t"]), round(f["lat"], 6), round(f["lon"], 6)])
    return dict(since=since, until=until, made=time.time(), left_out=len(ents) - len(kept), things=kept, rays=rays, sled=points[::max(1, len(points) // 5000)])


def page(store, since, until, note=""):
    d = data(store, since, until) | dict(note=note)
    text = json.dumps(d, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    return (Path(__file__).parent / "page.html").read_text().replace("/*DATA*/null", text)


def serve(path, days, port):
    """The same page, made fresh at every load. Only this computer can open it."""
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            # a web page elsewhere must not read this through a name that points here
            if self.headers.get("Host", "") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
                return self.send_error(403)
            if self.path != "/":
                return self.send_error(404)
            s = Store(path)
            try:
                now = time.time()
                body = page(s, now - days * 86400, now + 60).encode()
            finally:
                s.db.close()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass
    s = ThreadingHTTPServer(("127.0.0.1", port), H)
    print(f"http://127.0.0.1:{port}/   (Ctrl-C to stop)")
    s.serve_forever()
