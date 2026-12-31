"""The log: one SQLite file with every report, the sled's track, and the clock samples needed to time them."""
import bisect
import json
import math
import os
import sqlite3
from pathlib import Path

from .adapters import LAG, RADIO, Fix
from .clock import DRIFT, SYS_ERR, WINDOW, Offsets, Utc

# autoincrement: a deleted number is never given to something else, which a running collector could mix up
SCHEMA = """
create table if not exists entity(id integer primary key autoincrement, kind text not null, key text not null, name text not null default '', label text not null default '',
  stable int not null, mine int not null default 0, unique(kind, key));
create table if not exists obs(id integer primary key autoincrement, entity int not null references entity(id), source text not null, boot text not null,
  m0 real, m1 real, s0 real, s1 real,            -- arrival and own stamp of the first and last report in this row
  t0 real not null, t1 real not null, t_err real not null, n int not null,
  lat real, lon real, pos_err real,              -- where the sled was
  own_lat real, own_lon real,                    -- where the thing says it was
  mhz real, rssi real, bearing real, info text not null default '{}');
create index if not exists obs_t on obs(t0);
create index if not exists obs_t1 on obs(t1);
create index if not exists obs_e on obs(entity, t0);
create index if not exists obs_b on obs(boot, m0);
create table if not exists fix(t real primary key, lat real not null, lon real not null, err real not null) without rowid;
create table if not exists tick(boot text, clock text, slot int, m real not null, s real not null, primary key(boot, clock, slot)) without rowid;
create table if not exists imported(sha text primary key);
"""
MERGE = dict(aircraft=10.0, bearing=10.0)       # s; repeated reports of one thing within this time share a row
MERGE_S, MERGE_M = 60.0, 100.0                  # the same for everything else; a sled that moved this far starts a new row
FLOOR = dict(kraken=0.5)                        # s; shortest delay of a stamped source lies between 0 and this
FLOOR_S = 0.1
SLOT = 10.0                                     # s; one clock sample is kept per slot, the least delayed
VISIT_GAP = 1800.0                              # s of silence that ends a visit
ENOUGH = 24                                     # hours at a place before anything can be called always there
FIX_GAP, V_MAX, LOST = 45.0, 35.0, 2000.0       # s without a fix; sled's top speed m/s; m of doubt at which a position is dropped


def metres(a, b, c, d):
    p = math.pi / 180
    h = math.sin((c - a) * p / 2) ** 2 + math.cos(a * p) * math.cos(c * p) * math.sin((d - b) * p / 2) ** 2
    return 12742e3 * math.asin(min(1.0, math.sqrt(h)))


class Store:
    def __init__(self, path):
        path = Path(path)
        if not path.exists():
            os.close(os.open(path, os.O_CREAT | os.O_WRONLY, 0o600))       # movements of people nearby: for the owner only
        self.db = sqlite3.connect(path, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("pragma journal_mode=wal; pragma synchronous=normal; pragma secure_delete=on;" + SCHEMA)
        self.open, self.dirty, self.ids = {}, set(), {}
        self.version = self.db.execute("pragma data_version").fetchone()[0]
        self.here = None                                    # last stored fix: (t, lat, lon)
        self.timed = set()                                  # boots whose rows have all been tied to GPS

    # ------------------------------------------------------------ writing
    def add(self, source, parser, rec, boot, m=None, sys_utc=None):
        """One parsed report. m: its arrival on the monotonic clock, or None for a file. sys_utc: system clock at arrival."""
        self._sync()
        if isinstance(rec, Fix):
            if m is not None:
                self._tick(boot, "gnss", m, rec.stamp)
            h = self.here
            if h is None or abs(rec.stamp - h[0]) > 30 or metres(h[1], h[2], rec.lat, rec.lon) > 10:
                self.db.execute("insert or replace into fix values(?,?,?,?)", (rec.stamp, rec.lat, rec.lon, rec.err))
                self.here = rec.stamp, rec.lat, rec.lon
            return
        if m is None and rec.stamp is None:
            raise ValueError("a report without a time can only be logged live")
        if m is not None and rec.stamp is not None:
            self._tick(boot, source, m, rec.stamp)
        e = self._entity(rec)
        at = m if m is not None else rec.stamp
        key = source, e, boot
        q = self.open.get(key)
        lost = q and rec.kind == "bearing" and (rec.bearing is None) != (q["bearing"] is None)      # true north came or went: one row must not say both
        if q and not lost and 0 <= at - q["at"] < MERGE.get(rec.kind, MERGE_S) and (q["here"] is None or self.here is None or metres(*q["here"], *self.here[1:]) < MERGE_M):
            q.update(m1=m, s1=rec.stamp, n=q["n"] + 1)
            if rec.rssi is not None and (q["rssi"] is None or rec.rssi > q["rssi"]):
                q["rssi"] = rec.rssi
            if q["own_lat"] is None:
                q["own_lat"], q["own_lon"] = rec.lat, rec.lon
            better = rec.kind == "bearing" and rec.info.get("confidence", 0) > q["info"].get("confidence", 0)
            q["info"] = q["info"] | rec.info if better or rec.kind != "bearing" else q["info"]
            if better:
                q["bearing"] = rec.bearing
        else:
            if q:
                self._write(q)
                self.dirty.discard(key)
            q = self.open[key] = dict(id=None, at=at, here=self.here and self.here[1:], entity=e, source=source, parser=parser, boot=boot, m0=m, m1=m, s0=rec.stamp,
                                      s1=rec.stamp, n=1, own_lat=rec.lat, own_lon=rec.lon, mhz=rec.mhz, rssi=rec.rssi, bearing=rec.bearing, info=dict(rec.info), t=sys_utc or rec.stamp)
        self.dirty.add(key)

    def _sync(self):
        """If another program changed the log, let go of what it deleted."""
        v = self.db.execute("pragma data_version").fetchone()[0]
        if v != self.version:
            self.version = v
            left = {q[0] for q in self.db.execute("select id from entity")}
            self.ids = {k: e for k, e in self.ids.items() if e[0] in left}
            has = lambda i: i is None or self.db.execute("select 1 from obs where id=?", (i,)).fetchone()
            self.open = {k: q for k, q in self.open.items() if q["entity"] in left and has(q["id"])}

    def _write(self, q):
        v = [q[k] for k in ("m1", "s1", "n", "own_lat", "own_lon", "rssi", "bearing")] + [json.dumps(q["info"])]
        if q["id"]:
            self.db.execute("update obs set m1=?,s1=?,n=?,own_lat=?,own_lon=?,rssi=?,bearing=?,info=?, t1=t0+max(0, ifnull(?-m0, ?-s0)) where id=?", v + [q["m1"], q["s1"], q["id"]])
        else:
            q["id"] = self.db.execute("insert into obs(m1,s1,n,own_lat,own_lon,rssi,bearing,info,entity,source,boot,m0,s0,mhz,t0,t1,t_err) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                                      v + [q["entity"], f"{q['parser']}:{q['source']}", q["boot"], q["m0"], q["s0"], q["mhz"], q["t"], q["t"], SYS_ERR]).lastrowid

    def _tick(self, boot, clock, m, s):
        self.db.execute("insert into tick values(?,?,?,?,?) on conflict do update set m=excluded.m, s=excluded.s where excluded.m-excluded.s < m-s", (boot, clock, int(m // SLOT), m, s))

    def system_clock(self, boot, m, utc):
        self.db.execute("insert or replace into tick values(?,'system',?,?,?)", (boot, int(m // SLOT), m, utc))

    def _entity(self, r):
        k = r.kind, r.key
        if k not in self.ids:
            self.db.execute("insert or ignore into entity(kind,key,stable) values(?,?,?)", (*k, r.stable))
            q = self.db.execute("select id,name from entity where kind=? and key=?", k).fetchone()
            self.ids[k] = [q["id"], q["name"]]
        e = self.ids[k]
        if r.name and r.name != e[1] and not (e[1] and r.name.startswith("(")):
            self.db.execute("update entity set name=? where id=?", (r.name, e[0]))
            e[1] = r.name
        return e[0]

    def flush(self, boot=None, since=None):
        """Write what is pending and work out times and places again: for rows since `since` (monotonic), or the whole boot."""
        self._sync()
        for k in self.dirty & self.open.keys():
            self._write(self.open[k])
        self.dirty.clear()
        new = {}
        for q in self.open.values():
            new[q["boot"]] = max(new.get(q["boot"], 0), q["at"])
        self.open = {k: q for k, q in self.open.items() if new[q["boot"]] - q["at"] < 5 * MERGE_S}
        if boot:
            if boot not in self.timed:                      # the first GPS fix corrects everything before it
                since = None
                if self.db.execute("select 1 from tick where boot=? and clock='gnss' limit 1", (boot,)).fetchone():
                    self.timed.add(boot)
            self.retime(boot, since)
        self.db.commit()

    def close(self):
        self.flush()
        self.db.close()

    # ------------------------------------------------------------ time and place
    def _ticks(self, boot, lo):
        """Clock samples needed from `lo` on. A clock that fell silent earlier, such as GPS indoors, still counts by its last ones."""
        out = {}
        for c, in self.db.execute("select distinct clock from tick where boot=?", (boot,)).fetchall():
            last = self.db.execute("select max(m) from tick where boot=? and clock=? and slot<=?", (boot, c, int(max(lo, 0) // SLOT))).fetchone()[0]
            start = lo - 2 * WINDOW if last is None else min(lo, last) - 2 * WINDOW
            out[c] = [(q["m"], q["s"]) for q in self.db.execute("select m,s from tick where boot=? and clock=? and slot>=?", (boot, c, int(max(start, 0) // SLOT)))]
        return out

    def now(self, boot, m):
        """UTC at m by the best clock there is, or None."""
        t = self._ticks(boot, m)
        u = Utc(t.get("gnss", []), t.get("system", []))(m)
        return u and u[0]

    def retime(self, boot, since=None):
        lo = -1e99 if since is None else since
        ticks = self._ticks(boot, lo)
        utc = Utc(ticks.pop("gnss", []), ticks.pop("system", []))
        maps = {c: Offsets(t) for c, t in ticks.items()}
        rows = self.db.execute("select id,source,m0,m1,s0,s1 from obs where boot=? and (m0>=? or m0 is null)", (boot, lo)).fetchall()
        out = []
        for q in rows:
            parser, source = q["source"].split(":", 1)
            if q["m0"] is None:                             # from a file: its stamps are all there is
                out.append((q["s0"], q["s1"], SYS_ERR, q["id"]))
                continue
            if q["s0"] is not None and source in maps:
                off, gap = maps[source].offset(q["m0"], q["s0"])
                half = FLOOR.get(parser, FLOOR_S) / 2
                m, err = min(q["s0"] + off - half, q["m0"]), half + DRIFT * (WINDOW / 2 + gap)
            else:
                half = LAG[parser] / 2
                m, err = q["m0"] - half, half
            u = utc(m)
            if u is None:
                continue
            last = q["m1"] - q["m0"] if q["s0"] is None else max(0.0, min(q["m1"] - q["m0"], q["s1"] - q["s0"]))
            out.append((u[0], u[0] + last, err + u[1], q["id"]))
        self.db.executemany("update obs set t0=?, t1=?, t_err=? where id=?", out)
        self.place([(i, t) for t, _, _, i in out])

    def place(self, rows):
        """Sled position for (row id, time), between the fixes on either side."""
        if not rows:
            return
        lo, hi = min(t for _, t in rows), max(t for _, t in rows)
        fx = self.db.execute("select t,lat,lon,err from fix where t between ifnull((select max(t) from fix where t<=?),?) and ifnull((select min(t) from fix where t>=?),?) order by t", (lo, lo, hi, hi)).fetchall()
        ts = [f["t"] for f in fx]
        self.db.executemany("update obs set lat=?, lon=?, pos_err=? where id=?", [(*where(fx, ts, t), i) for i, t in rows])

    # ------------------------------------------------------------ looking after it
    def forget(self, before=None, entity=None, boot=None):
        """Delete reports older than `before`, or one entity with everything about it. boot: the one that is
        collecting now, whose clock samples are kept."""
        self.flush()
        self.open.clear()
        n = 0
        if entity is not None:
            n += self.db.execute("delete from obs where entity=?", (entity,)).rowcount
        if before is not None:
            n += self.db.execute("delete from obs where t1<?", (before,)).rowcount
            self.db.execute("delete from fix where t<?", (before,))
            self.db.execute("delete from tick where not exists(select 1 from obs where obs.boot=tick.boot) and boot not in (select boot from tick where clock='system' and s>=?) and boot is not ?", (before, boot))
        self.db.execute("delete from entity where mine=0 and not exists(select 1 from obs where entity=entity.id)" + (" or id=?" if entity is not None else ""), (entity,) if entity is not None else ())
        self.ids.clear()
        self.db.commit()
        return n

    def find(self, text):
        """Entities whose name, own label or identity contains the text."""
        like = "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        return self.db.execute("select * from entity where name like ?1 escape '\\' or key like ?1 escape '\\' or label like ?1 escape '\\' or kind=?2 order by kind,name", (like, text)).fetchall()

    def last_fix(self):
        return self.db.execute("select * from fix order by t desc limit 1").fetchone()


def where(fx, ts, t):
    """(lat, lon, error in m) of the sled at t from sorted fixes. Nones where it is not known to within LOST."""
    i = bisect.bisect_right(ts, t)
    a, b = fx[i - 1] if i else None, fx[i] if i < len(fx) else None
    if a is not None and b is not None:
        gap, d = b["t"] - a["t"], metres(a["lat"], a["lon"], b["lat"], b["lon"])
        w = (t - a["t"]) / gap
        err = max(a["err"], b["err"]) + 10
        if gap > FIX_GAP:                                   # no reception: parked if both ends agree, else anywhere between
            err += d + 50 if d < 200 else min(d, V_MAX * min(t - a["t"], b["t"] - t))
        lat, lon = a["lat"] + w * (b["lat"] - a["lat"]), a["lon"] + w * (b["lon"] - a["lon"])
    else:
        f = a if a is not None else b
        if f is None:
            return None, None, None
        lat, lon, err = f["lat"], f["lon"], f["err"] + 10 + max(0.0, abs(t - f["t"]) - FIX_GAP) * V_MAX
    return (lat, lon, err) if err <= LOST else (None, None, None)


# ---------------------------------------------------------------- questions
def visits(rows):
    """Rows of one entity in time order -> stays, each a list of rows. A silence of VISIT_GAP or a sled that moved over 1 km ends one."""
    out = []
    for q in rows:
        p = out[-1][-1] if out else None
        moved = p is not None and None not in (p["lat"], q["lat"]) and metres(p["lat"], p["lon"], q["lat"], q["lon"]) > 1000
        if p is None or q["t0"] - max(r["t1"] for r in out[-1][-3:]) > VISIT_GAP or moved:
            out.append([])
        out[-1].append(q)
    return out


def _by_entity(db, since, until, kinds=None, all_=False):
    """(entity, its rows) for things with a lasting identity that are not marked as the owner's."""
    q = "select o.*, e.kind, e.key, e.name, e.label from obs o join entity e on e.id=o.entity where o.t0>=? and o.t0<?" + ("" if all_ else " and e.stable=1 and e.mine=0")
    if kinds:
        q += f" and e.kind in ({','.join('?' * len(kinds))})"
    out = {}
    for r in db.execute(q + " order by o.t0", (since, until, *(kinds or ()))):
        out.setdefault(r["entity"], []).append(r)
    return out


def repeats(store, since, until, lat, lon, radius=300.0, least=2, resident=0.8, kinds=None):
    """What appeared near a place at least `least` times. share = part of the hours the sled spent there during which the
    thing was heard. Things above `resident` live there; they come last and are flagged, once the sled has been there
    long enough (ENOUGH) to tell. Before that, a thing that was heard every time may still be a visitor."""
    hours = lambda a, b: range(int(a // 3600), int(b // 3600) + 1)
    near = lambda r: r["lat"] is not None and metres(r["lat"], r["lon"], lat, lon) <= radius + r["pos_err"]
    there = {h for f in store.db.execute("select t,lat,lon from fix where t>=? and t<?", (since, until)) if metres(f["lat"], f["lon"], lat, lon) <= radius for h in hours(f["t"], f["t"])}
    for r in store.db.execute("select t0,t1,lat,lon,pos_err from obs where t0>=? and t0<?", (since, until)):
        if near(r):
            there.update(hours(r["t0"], r["t1"]))
    out = []
    for e, rows in _by_entity(store.db, since, until, kinds).items():
        rows = [r for r in rows if near(r)]
        v = visits(rows)
        if len(v) >= least:
            share = len({h for r in rows for h in hours(r["t0"], r["t1"])}) / len(there)
            out.append(dict(entity=e, kind=rows[0]["kind"], key=rows[0]["key"], name=rows[0]["label"] or rows[0]["name"], visits=[(w[0]["t0"], max(r["t1"] for r in w)) for w in v],
                            share=share, resident=share >= resident and len(there) >= ENOUGH))
    return sorted(out, key=lambda q: (q["resident"], -len(q["visits"]), q["share"]))


def followers(store, since, until, places=3, apart=1000.0, kinds=("ble", "wifi", "sensor")):
    """Short-range things heard at `places` or more spots at least `apart` metres from each other: they travel with the sled."""
    out = []
    for e, rows in _by_entity(store.db, since, until, kinds).items():
        spots = []
        for r in rows:
            if r["lat"] is not None and r["pos_err"] < apart / 4 and all(metres(r["lat"], r["lon"], *s[:2]) >= apart for s in spots):
                spots.append((r["lat"], r["lon"], r["t0"]))
        if len(spots) >= places:
            out.append(dict(entity=e, kind=rows[0]["kind"], key=rows[0]["key"], name=rows[0]["label"] or rows[0]["name"], spots=spots))
    return sorted(out, key=lambda q: -len(q["spots"]))


def radio(source):
    return RADIO[source.split(":")[0]]
