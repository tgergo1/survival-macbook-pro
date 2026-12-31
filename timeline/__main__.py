"""Command line: python -m timeline --help"""
import argparse
import os
import signal
import sys
import threading
import time

from . import collect, view
from .store import Store, followers, repeats, visits, _by_entity


def when(t):
    return time.strftime("%a %d %b %H:%M", time.localtime(t))


def dur(s):
    return f"{s / 3600:.1f} h" if s >= 5400 else f"{s / 60:.0f} min" if s >= 60 else "a moment"


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m timeline", description="One searchable log and one map for all of the sled's radios.")
    p.add_argument("--db", default=os.environ.get("TIMELINE_DB", "timeline.db"), help="the log file (default: timeline.db here, or $TIMELINE_DB)")
    sub = p.add_subparsers(dest="cmd", required=True)
    q = sub.add_parser("run", help="collect from the radios in a settings file until Ctrl-C")
    q.add_argument("settings", nargs="?", default="timeline.toml")
    q.add_argument("--state", metavar="FILE", help="write there every few seconds what each radio does")
    q = sub.add_parser("import", help="add a recorded file")
    q.add_argument("file")
    q.add_argument("--as", dest="fmt", required=True, choices=["pcap", "rtl_433", "kraken", "modem"], help="formats whose reports carry their own time")
    for name, text in (("search", "find things by name, identity or kind"), ("repeats", "what appeared near here more than once?"),
                       ("follows", "what travels with me?"), ("page", "write the map and timeline as one HTML file"), ("serve", "show the map and timeline in the browser")):
        q = sub.add_parser(name, help=text)
        q.add_argument("--days", type=float, default=7)
        if name == "search":
            q.add_argument("text")
        if name == "repeats":
            q.add_argument("--near", metavar="LAT,LON", help="default: where the sled was last")
            q.add_argument("--radius", type=float, default=300, help="metres")
            q.add_argument("--least", type=int, default=2, help="visits")
            q.add_argument("--all", action="store_true", help="also list what is always here")
        if name == "follows":
            q.add_argument("--places", type=int, default=3)
            q.add_argument("--apart", type=float, default=1000, help="metres")
        if name == "page":
            q.add_argument("-o", "--out", default="timeline.html")
        if name == "serve":
            q.add_argument("--port", type=int, default=8433)
    q = sub.add_parser("mine", help="mark a thing as yours: it is left out of repeats and follows")
    q.add_argument("id", help="as printed by search, for example ble:c0:11:22:33:44:55")
    q.add_argument("--label", default="")
    q = sub.add_parser("forget", help="delete things for good")
    g = q.add_mutually_exclusive_group(required=True)
    g.add_argument("--older", type=float, metavar="DAYS")
    g.add_argument("--id")
    a = p.parse_args(argv)
    if a.cmd not in ("run", "import") and not os.path.exists(a.db):
        raise SystemExit(f"no log at {a.db}")
    if a.cmd == "serve":
        try:
            return view.serve(a.db, a.days, a.port)
        except KeyboardInterrupt:
            return
    conf = collect.load(a.settings, empty=True) if a.cmd == "run" else None
    s = Store(a.db)
    now = time.time()
    since = now - getattr(a, "days", 0) * 86400

    def entity(text):
        kind, _, key = text.partition(":")
        r = s.db.execute("select id from entity where kind=? and key=?", (kind, key)).fetchone()
        if not r:
            raise SystemExit(f"nothing called {text}; see: search")
        return r[0]

    if a.cmd == "run":
        if not conf["source"]:
            print(f"{a.settings}: no sources, waiting for some", file=sys.stderr)       # everything is switched off in the app
        stop, last = threading.Event(), [0.0]

        def status(srcs):
            if a.state:
                collect.write_state(srcs, a.state)
            if time.time() - last[0] > 60:
                last[0] = time.time()
                print(when(time.time()), file=sys.stderr)
                collect.report(srcs)
        # both by hand: started in the background, Python would not hear SIGINT, and SIGTERM would leave the radios' programs running
        for q in (signal.SIGINT, signal.SIGTERM):
            signal.signal(q, lambda *_: stop.set())
        try:
            collect.run(s, conf, stop, status, collect.Reload(a.settings))
        except KeyboardInterrupt:
            pass
    elif a.cmd == "import":
        r = collect.import_file(s, a.file, a.fmt)
        print("already imported" if r is None else f"{r[0]} reports, {r[1]} damaged lines dropped")
    elif a.cmd == "search":
        found = {e["id"]: e for e in s.find(a.text)}
        hits = {k: v for k, v in _by_entity(s.db, since, now, None, True).items() if k in found}
        for k, rows in sorted(hits.items(), key=lambda q: -q[1][-1]["t1"]):
            v = visits(rows)
            e = found[k]
            print(f"{e['kind']}:{e['key']}  {e['label'] or e['name']}{'' if e['stable'] else '  (no lasting identity)'}")
            for w in v[-5:]:
                r = w[0]
                place = "place unknown" if r["lat"] is None else f"sled at {r['lat']:.5f},{r['lon']:.5f} ±{r['pos_err']:.0f} m"
                print(f"    {when(r['t0'])}, {dur(max(q['t1'] for q in w) - r['t0'])}, {place}")
        print(f"{len(hits)} things in {a.days:g} days")
    elif a.cmd == "repeats":
        if a.near:
            lat, lon = map(float, a.near.split(","))
        else:
            f = s.last_fix() or sys.exit("no position in the log yet; give --near LAT,LON")
            lat, lon = f["lat"], f["lon"]
        r = repeats(s, since, now, lat, lon, a.radius, a.least)
        for q in r:
            if a.all or not q["resident"]:
                print(f"{len(q['visits'])} visits  {q['kind']}:{q['key']}  {q['name']}  (heard {q['share'] * 100:.0f} % of the hours here{', always here' if q['resident'] else ''})")
                print("    " + ", ".join(when(v[0]) for v in q["visits"][-6:]))
        print(f"{sum(not q['resident'] for q in r)} came back within {a.radius:g} m of {lat:.5f},{lon:.5f} in {a.days:g} days; {sum(q['resident'] for q in r)} are always here")
    elif a.cmd == "follows":
        r = followers(s, since, now, a.places, a.apart)
        for q in r:
            print(f"{len(q['spots'])} places  {q['kind']}:{q['key']}  {q['name']}")
            print("    " + "; ".join(f"{when(t)} at {x:.4f},{y:.4f}" for x, y, t in q["spots"][-6:]))
        print(f"{len(r)} things were heard at {a.places} or more places. Yours are among them until you mark them: mine ID")
    elif a.cmd == "page":
        with open(os.open(a.out, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600), "w") as f:
            f.write(view.page(s, since, now))
        print(a.out)
    elif a.cmd == "mine":
        s.db.execute("update entity set mine=1, label=? where id=?", (a.label, entity(a.id)))
    elif a.cmd == "forget":
        from app.replay import forget                           # the spectrum, states and alerts that the app keeps beside the log
        forget(a.db, now - a.older * 86400 if a.older is not None else None, entity(a.id) if a.id else None)
        print(f"{s.forget(now - a.older * 86400) if a.older is not None else s.forget(entity=entity(a.id))} reports deleted")
    s.close()


if __name__ == "__main__":
    main()
