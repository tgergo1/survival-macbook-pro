"""What the app asks the log: everything heard in a stretch of time, in enough detail to play it back, and a rough picture of long ones."""
import json

from timeline.store import Store, metres, radio

THINGS, ROWS = 4000, 60000              # most that one answer holds
GAP = 120.0                             # s without the collector's clock samples that end a session


def _r(x, n):
    return None if x is None else round(x, n)


def scene(s: Store, t0, t1):
    """Things with their reports [from, to, count, sled lat, lon, level, bearing, own lat, own lon, which] between t0 and t1,
    newest things first. `which` is the place in the thing's list v of [MHz, details]: what was known then, and not what came later."""
    q = s.db.execute("select o.*, e.kind, e.key, e.name, e.label, e.stable, e.mine from obs o join entity e on e.id=o.entity where o.t1>=? and o.t0<? order by o.t0", (t0, t1)).fetchall()
    out = {}
    for r in q[-ROWS:]:
        e = out.get(r["entity"])
        if e is None:
            e = out[r["entity"]] = dict(e=r["entity"], k=r["kind"], i=r["key"], n=r["label"] or r["name"], s=r["stable"], m=r["mine"], r=radio(r["source"]), v=[], o=[])
        say = [r["mhz"] or (e["v"][-1][0] if e["v"] else None), r["info"]]
        if not e["v"] or e["v"][-1] != say:
            e["v"].append(say)
        e["o"].append([round(r["t0"], 1), round(r["t1"], 1), r["n"], _r(r["lat"], 6), _r(r["lon"], 6), r["rssi"], _r(r["bearing"], 1), _r(r["own_lat"], 6), _r(r["own_lon"], 6), len(e["v"]) - 1])
    for e in out.values():
        e["v"] = [[f, {k: v for k, v in json.loads(x or "{}").items() if isinstance(v, (int, float, str))}] for f, x in e["v"]]
    things = sorted(out.values(), key=lambda e: -max(o[1] for o in e["o"]))
    path = []
    before = s.db.execute("select t,lat,lon from fix where t<? order by t desc limit 1", (t0,)).fetchall()       # where it stood when this begins
    for f in [*before, *s.db.execute("select t,lat,lon from fix where t>=? and t<? order by t", (t0, t1))]:
        if not path or metres(path[-1][1], path[-1][2], f["lat"], f["lon"]) > 15:
            path.append([round(f["t"], 1), round(f["lat"], 6), round(f["lon"], 6)])
    return dict(t0=t0, t1=t1, things=things[:THINGS], left_out=len(things) - len(things[:THINGS]) + max(0, len(q) - ROWS), sled=path)


def overview(s: Store, t0, t1, bins=240):
    """Different things of each kind per slice of time, and the stretches in which the collector ran."""
    dt = (t1 - t0) / bins
    lanes = {}
    q = "select distinct o.entity, e.kind, cast((max(o.t0, ?1)-?1)/?3 as int), cast((min(o.t1, ?2)-?1)/?3 as int) from obs o join entity e on e.id=o.entity where o.t1>=?1 and o.t0<?2"
    for e, kind, a, b in s.db.execute(q, (t0, t1, dt)):
        lane = lanes.setdefault(kind, [set() for _ in range(bins)])
        for i in range(a, min(b, bins - 1) + 1):
            lane[i].add(e)
    first = s.db.execute("select min(t0) from obs").fetchone()[0]
    return dict(t0=t0, t1=t1, lanes={k: [len(q) for q in v] for k, v in lanes.items()}, sessions=sessions(s, t0, t1), first=first)


def sessions(s: Store, t0=-1e99, t1=1e99):
    """[from, to] of every stretch in which the collector ran, by the computer's clock."""
    out = []
    for t, in s.db.execute("select s from tick where clock='system' and s>=? and s<? order by s", (t0 - GAP, t1 + GAP)):
        if out and t - out[-1][1] < GAP:
            out[-1][1] = round(t)
        else:
            out.append([round(t), round(t)])
    return [q for q in out if q[1] >= t0 and q[0] <= t1]
