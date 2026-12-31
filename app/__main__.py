"""The sled's one screen: spectrum, map, alerts, radio controls and session replay.

    sled app                                    on the Mac, where `sled start` runs it
    python -m app --db timeline.db              only looks at a log: map and replay, without controls

It answers to this computer only, and loads nothing from the network."""
import argparse
import base64
import http.server
import json
import queue
import signal
import sqlite3
import sys
import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from timeline.store import Store

from .live import Hub
from .replay import Replay, beside
from .scene import overview, scene, sessions

HERE = Path(__file__).parent
FILES = {"/": ("page.html", "text/html"), "/app.js": ("app.js", "text/javascript"), "/style.css": ("style.css", "text/css"), "/icon.svg": ("icon.svg", "image/svg+xml"),
         "/app.webmanifest": ("app.webmanifest", "application/manifest+json")}
CSP = "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self'; manifest-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
LONGEST = 40 * 86400.0


def server(hub, port):
    class Web(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def answer(self, code, body, kind="application/json"):
            if not isinstance(body, bytes):
                body = json.dumps(body, separators=(",", ":"), allow_nan=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", f"{kind}; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", CSP)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(body)

        def ours(self):
            """A web page elsewhere must not get in through a name that points here, nor send anything."""
            here = f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"
            origin = self.headers.get("Origin")
            if self.headers.get("Host", "") in here and (origin is None or origin in [f"http://{h}" for h in here]):
                return True
            self.close_connection = True
            self.answer(403, {"error": "only from this computer"})
            return False

        def do_GET(self):
            if not self.ours():
                return
            u = urlsplit(self.path)
            if u.path in FILES:
                name, kind = FILES[u.path]
                return self.answer(200, (HERE / name).read_bytes(), kind)
            if u.path == "/api/events":
                return self.events()
            if u.path == "/api/sessions":
                s = Store(hub.db)
                try:
                    return self.answer(200, sessions(s))
                finally:
                    s.db.close()
            try:
                q = {k: float(v[0]) for k, v in parse_qs(u.query).items()}
                t0, t1 = q["t0"], q["t1"]
                if not 0 < t1 - t0 <= LONGEST:
                    raise ValueError
            except (KeyError, ValueError):
                return self.answer(400 if u.path.startswith("/api/") else 404, {"error": "t0 and t1 are needed"})
            if u.path in ("/api/scene", "/api/overview"):
                s = Store(hub.db)
                try:
                    a = (scene if u.path == "/api/scene" else overview)(s, t0, t1)
                finally:
                    s.db.close()
                if u.path == "/api/overview":
                    r = Replay(beside(hub.db))
                    a["alerts"] = [[x["t0"], x["t1"], x["level"], x["title"]] for x in r.alerts(t0, t1)]
                    r.close()
                return self.answer(200, a)
            if u.path == "/api/replay":
                r = Replay(beside(hub.db))
                try:
                    b = lambda x: base64.b64encode(x).decode()
                    return self.answer(200, dict(lines={k: [[t, m, w, b(x), b(y)] for t, m, w, x, y in v] for k, v in r.lines(t0, t1).items()}, states=r.states(t0, t1), alerts=r.alerts(t0, t1)))
                finally:
                    r.close()
            self.answer(404, {"error": "no such page"})

        def events(self):
            self.close_connection = True
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            q = hub.page()
            try:
                while not hub.stop.is_set() and not getattr(q, "dead", False):
                    try:
                        kind, what = q.get(timeout=5)
                    except queue.Empty:
                        self.wfile.write(b":\n\n")
                    else:
                        self.wfile.write(f"event: {kind}\ndata: {json.dumps(what, separators=(',', ':'))}\n\n".encode())
                    self.wfile.flush()
            except OSError:
                pass
            finally:
                if q in hub.pages:
                    hub.pages.remove(q)

        def do_POST(self):
            if not self.ours():
                return
            n = int(self.headers.get("Content-Length") or 0)
            if self.path != "/api/do" or self.headers.get("Content-Type") != "application/json" or not 0 < n <= 4096:
                self.close_connection = True
                return self.answer(415, {"error": "not understood"})
            try:
                j = json.loads(self.rfile.read(n))
                hub.do(j["what"], j.get("value"))
            except (ValueError, KeyError, TypeError, AttributeError) as e:
                return self.answer(400, {"error": str(e) if isinstance(e, ValueError) else "not understood"})
            self.answer(200, {})

        def log_message(self, *a):
            pass

    class Server(http.server.ThreadingHTTPServer):
        daemon_threads = True

        def handle_error(self, *a):                             # a page that was closed in the middle of an answer
            if not isinstance(sys.exc_info()[1], OSError):
                super().handle_error(*a)
    return Server(("127.0.0.1", port), Web)


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m app", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--db", required=True, help="the timeline's log")
    p.add_argument("--port", type=int, default=8433)
    p.add_argument("--run", help="folder in which the sled's programs leave their state")
    p.add_argument("--plan", help="the supervisor's state, if it is not state.json there")
    p.add_argument("--settings", help="file for what is set in the app")
    p.add_argument("--dock", help="address of radios/dock.py")
    p.add_argument("--kraken", help="address of the Linux computer's bearings")
    p.add_argument("--tune", type=json.loads, help="command that sets the direction finder's frequency, as a JSON list; MHz is added")
    a = p.parse_args(argv)
    for _ in range(20):
        try:
            hub = Hub(a.db, a.run, a.settings, a.dock, a.kraken, a.tune, a.plan)
            break
        except sqlite3.OperationalError:                        # the collector is making the same new file at this moment
            time.sleep(.5)
    else:
        raise SystemExit(f"{a.db} cannot be opened")
    web = server(hub, a.port)

    def stop(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, stop)
    hub.start()
    print(f"http://127.0.0.1:{a.port}/", flush=True)
    try:
        web.serve_forever(.2)
    except KeyboardInterrupt:
        pass
    finally:
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        hub.close()
        web.server_close()


if __name__ == "__main__":
    main()
