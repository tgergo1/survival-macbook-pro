"""What the log does not hold but a replay needs: the spectrum, the state of the hardware and the alerts, in replay.db beside the log.

The spectrum is kept as one line of 512 levels per receiver every 5 s, some 60 MB a day while all receivers run. The oldest goes first when
the file would grow past MOST. Deleting from the log (timeline forget) deletes here too."""
import json
import os
import sqlite3
from pathlib import Path

LINE, STATE = 5.0, 10.0                 # s between lines of a band, and between states
MOST = 1 << 30                          # bytes
LINES = 3000                            # most lines per band in one answer
SCHEMA = """
create table if not exists spectrum(id integer primary key, t real not null, band text not null, mhz real not null, rate real not null, average blob not null, highest blob not null);
create index if not exists spectrum_t on spectrum(t);
create table if not exists state(t real primary key, json text not null);
create table if not exists alert(id integer primary key autoincrement, key text not null, level text not null, title text not null, detail text not null, entity int, t0 real not null, t1 real, seen int not null default 0);
create index if not exists alert_t on alert(t0);
"""


def beside(db):
    return Path(db).with_name("replay.db")


class Replay:
    def __init__(self, path):
        if not Path(path).exists():
            os.close(os.open(path, os.O_CREAT | os.O_WRONLY, 0o600))
        self.db = sqlite3.connect(path, timeout=30, isolation_level=None, check_same_thread=False)      # app/live.py holds a lock around every use
        self.db.row_factory = sqlite3.Row
        self.db.executescript("pragma auto_vacuum=incremental; pragma journal_mode=wal; pragma synchronous=normal; pragma secure_delete=on;" + SCHEMA)

    def line(self, t, band, mhz, rate, average, highest):
        self.db.execute("insert into spectrum(t,band,mhz,rate,average,highest) values(?,?,?,?,?,?)", (t, band, mhz, rate, average, highest))

    def state(self, t, what):
        self.db.execute("insert or replace into state values(?,?)", (t, json.dumps(what, separators=(",", ":"))))

    def lines(self, t0, t1):
        """{band: [(t, mhz, rate, average, highest)]}. A long stretch is thinned out by taking every n-th line."""
        out = {}
        for band, n in self.db.execute("select band, count(*) from spectrum where t>=? and t<? group by band", (t0, t1)).fetchall():
            step = n // LINES + 1
            rows = self.db.execute("select t,mhz,rate,average,highest from spectrum where t>=? and t<? and band=? order by t", (t0, t1, band))
            out[band] = [tuple(r) for i, r in enumerate(rows) if i % step == 0]
        return out

    def states(self, t0, t1, most=1500):
        before = self.db.execute("select t,json from state where t<? and t>? order by t desc limit 1", (t0, t0 - 60)).fetchall()
        q = [*before, *self.db.execute("select t,json from state where t>=? and t<? order by t", (t0, t1)).fetchall()]
        return [[r["t"], json.loads(r["json"])] for r in q[::len(q) // most + 1]]

    def alerts(self, t0, t1):
        return [dict(r) for r in self.db.execute("select * from alert where t0<? and ifnull(t1, 1e99)>=? order by t0", (t1, t0))]

    def shift(self, since, by):
        """The first GPS fix showed that the computer's clock was off: what was recorded since then moves."""
        self.db.execute("begin")
        self.db.execute("update spectrum set t=t+? where t>=?", (by, since))
        rows = self.db.execute("select t,json from state where t>=?", (since,)).fetchall()
        self.db.execute("delete from state where t>=?", (since,))
        self.db.executemany("insert or replace into state values(?,?)", [(r["t"] + by, r["json"]) for r in rows])
        self.db.execute("update alert set t0=t0+?1, t1=t1+?1 where t0>=?2", (by, since))
        self.db.execute("commit")

    def forget(self, before=None, entities=None, most=None):
        """Older than `before`; alerts about things that are no longer among `entities`; the oldest lines beyond `most` bytes."""
        if before is not None:
            for table, col in (("spectrum", "t"), ("state", "t"), ("alert", "ifnull(t1, t0)")):
                self.db.execute(f"delete from {table} where {col}<?", (before,))
        if entities is not None:
            for i, e in self.db.execute("select id, entity from alert where entity is not null").fetchall():
                if e not in entities:
                    self.db.execute("delete from alert where id=?", (i,))
        if most is not None:
            page, = self.db.execute("pragma page_size").fetchone()
            used = lambda: (self.db.execute("pragma page_count").fetchone()[0] - self.db.execute("pragma freelist_count").fetchone()[0]) * page
            while used() > most and self.db.execute("delete from spectrum where id in (select id from spectrum order by t limit 5000)").rowcount:
                pass
        self.db.execute("pragma incremental_vacuum").fetchall()

    def close(self):
        self.db.close()


def forget(db, before=None, entity=None):
    """For the timeline's forget command."""
    path = beside(db)
    if path.exists():
        r = Replay(path)
        r.forget(before)
        if entity is not None:
            r.db.execute("delete from alert where entity=?", (entity,))
        # the group "came back" lists names; it is written again with the next look
        r.db.execute("delete from alert where key='back'")
        r.close()
