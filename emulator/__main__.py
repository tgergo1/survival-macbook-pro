"""Run the virtual sled with a control page.

    python -m emulator                 control page on http://127.0.0.1:8440, the timeline's map on http://127.0.0.1:8433
    python -m emulator --no-linux      without the Linux computer: starts at once, but no bearings and no Wi-Fi"""
import argparse
import http.server
import json
import subprocess
import sys
import time
from pathlib import Path

from .sled import ROOT, Sled


def serve(sled, port):
    page = (Path(__file__).parent / "page.html").read_bytes()

    class Web(http.server.BaseHTTPRequestHandler):
        def answer(self, code, b, kind="application/json"):
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(b)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            if self.path == "/":
                self.answer(200, page, "text/html; charset=utf-8")
            elif self.path == "/status":
                self.answer(200, json.dumps(sled.status()).encode())
            elif self.path == "/log":
                self.answer(200, json.dumps(sled.latest()).encode())
            else:
                self.answer(404, b"{}")

        def do_POST(self):
            if self.headers.get("Content-Type") != "application/json":       # a page elsewhere cannot send this without asking
                return self.answer(415, b"{}")
            try:
                j = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 4096)))
                sled.do(j["what"], j.get("value"))
            except (ValueError, KeyError, TypeError) as e:
                return self.answer(400, json.dumps({"error": str(e)}).encode())
            self.answer(200, b"{}")

        def log_message(self, *a):
            pass
    return http.server.ThreadingHTTPServer(("127.0.0.1", port), Web)


def main():
    p = argparse.ArgumentParser(prog="python -m emulator", description=__doc__.split("\n")[0])
    p.add_argument("--no-linux", action="store_true")
    p.add_argument("--port", type=int, default=8440)
    a = p.parse_args()
    s = Sled(linux=not a.no_linux)
    s.start()
    m = None
    try:
        while not (s.run / "timeline.db").exists():
            time.sleep(.2)
        m = subprocess.Popen([sys.executable, "-m", "timeline", "--db", str(s.run / "timeline.db"), "serve", "--days", "0.05"], cwd=ROOT, stdout=subprocess.DEVNULL)
        print(f"control page: http://127.0.0.1:{a.port}    map and timeline: http://127.0.0.1:8433    Ctrl-C stops everything", flush=True)
        serve(s, a.port).serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if m:
            m.terminate()
        s.close()


if __name__ == "__main__":
    main()
