"""Which of the things that the sled's programs already know deserve attention. No new judgement about signals is made here: whatever
is said about them comes from the timeline's two questions, "what travels with me?" and "what came back here?".

look() is a pure function from what is known to a list of alerts. Alarm keeps them: an alert opens once its cause has lasted for
`hold` seconds and closes when the cause has been gone for CLEAR seconds, so that a program that restarts does not flicker."""

CRITICAL, WARNING, INFO = "critical", "warning", "info"
CLEAR = 8.0
# which board a source needs, and which device a board is on USB
BOARD = dict(aircraft="HACKRF", sensors="HACKRF", aprs="AIRSPY_HF_DISCOVERY", bearings="KRAKENSDR", wifi="WI_FI_ADAPTER", bluetooth="BLE_SNIFFER", mesh="LORA_NODE", modem="LTE", remotes="FLIPPER_ZERO",
             tags="PROXMARK3_RDV4")
DEVICE = dict(hackrf="HACKRF", airspy="AIRSPY_HF_DISCOVERY", proxmark="PROXMARK3_RDV4", flipper="FLIPPER_ZERO", mesh="LORA_NODE", sniffer="BLE_SNIFFER", modem="LTE", **{"modem usb": "LTE"})
LINUX = "bearings", "wifi"              # sources on the Linux computer
WORDS = dict(KRAKENSDR="KrakenSDR", LINUX_COMPUTER="Linux computer", LTE="modem", DOCK_BOARD="dock", HACKRF="HackRF", HACKRF_FRONT_END="HackRF front end", WI_FI_ADAPTER="Wi-Fi card",
             AIRSPY_HF_DISCOVERY="Airspy HF+", FANS="blowers", PROXMARK3_RDV4="Proxmark3", TRUE_HEADING_UNIT="heading unit", FLIPPER_ZERO="Sub-GHz board", LORA_NODE="LoRa node", BLE_SNIFFER="Bluetooth sniffer")
SOURCE = dict(aircraft="Aircraft", sensors="Radio sensors", aprs="APRS", bearings="Bearings", wifi="Wi-Fi", bluetooth="Bluetooth", mesh="LoRa mesh", modem="Modem", remotes="Remote controls", tags="RFID tags")


def words(boards):
    q = [WORDS.get(b, b) for b in boards]
    return ", ".join(q[:-1]) + " and " + q[-1] if len(q) > 1 else "".join(q)


def look(v):
    """v: now, dock (the state from radios/dock.py, or None), trips (cut-offs in the last 10 minutes), sources, plan (what the supervisor says), kraken (sled.json, or None),
    linux_s (s for which the Linux computer has had power), fix (age of the last position in s, or None), north (False: the last bearings had no true direction), follow, back."""
    out = []

    def say(key, level, title, detail="", hold=0.0, entity=None):
        out.append(dict(key=key, level=level, title=title, detail=detail, hold=hold, entity=entity))
    for f in v.get("follow") or ():
        say(f"follow:{f['entity']}", WARNING, f"{f['name'] or f['key']} travels with you", f"Heard at {len(f['spots'])} places that lie at least 1 km apart. If it is yours, mark it, and it will not be reported again.", entity=f["entity"])
    if b := v.get("back"):
        n = len(b)
        say("back", INFO, f"{n} thing{'s' if n > 1 else ''} came back to this place", ", ".join(q["name"] or q["key"] for q in b[:6]) + (" and others" if n > 6 else "") + ". Heard here on two or more separate visits in the last 7 days.")

    d, plan, src = v.get("dock"), v.get("plan") or {}, v.get("sources") or {}
    devices, missing = plan.get("devices") or {}, plan.get("missing") or []
    names = plan.get("names") or {}
    unpowered = set()                                   # boards whose silence is explained
    if plan and not devices and not missing:
        say("alone", INFO, "The sled is not connected", "No device of the sled is plugged into this Mac.", 5)
    if d and d.get("answers"):
        on, want, hot = set(d["on"]), set(d["want"]), set(d["hot"])
        unpowered = set(WORDS) - on
        if d["gate_fault"]:
            say("gate", CRITICAL, "A power gate in the dock is damaged", "One of the switches between the charger and the Mac no longer closes. Take the charger off and check the dock before you use one again.", 2)
        if v.get("trips"):
            say("trips", WARNING, "The dock cut the power to protect itself", f"{v['trips']} time{'s' if v['trips'] > 1 else ''} in the last 10 minutes. The 5 V were bad, or the board was too hot.")
        if hot:
            say("hot", WARNING, f"Too hot: {words(sorted(hot))} switched off", f"The plate is at {d['plate_c100'] / 100:.0f} °C. It comes back by itself below 52 °C.")
        if d["trim"] == 2:
            say("trim", WARNING, "The modem pauses because of the heat", "The sled comes back to normal below 45 °C at the plate.")
        elif d["trim"]:
            say("trim", INFO, "The Mac charges more slowly because of the heat", "The sled comes back to normal below 45 °C at the plate.")
        if d["silent"]:
            say("silence", INFO, "The radio silence switch is on", "The boards that can transmit have no power.")
        if wait := sorted(want - on - hot):
            say("power", INFO if not d["charger_w"] else WARNING, f"No power for {words(wait)}", "Connect a charger to run everything." if not d["charger_w"] else f"The {d['charger_w']} W charger is too small for all boards, or the sled is still too cold.", 20)
    elif "dock" in devices:
        say("dock", WARNING, "The dock does not answer", "The modem stays in flight mode, and nothing is known about power and heat." if d else "Its program on the Mac does not run.", 8)
    for m in missing:
        if m == "dock" or DEVICE.get(m) not in unpowered:
            say(f"gone:{m}", WARNING, f"{names.get(m, m)} was unplugged", "It is used again as soon as it is back.", 5)
    for n, p in (plan.get("programs") or {}).items():
        if not p["runs"] and n not in ("timeline", "app"):
            say(f"program:{n}", WARNING, f"The program for the {names.get(n, n)} does not run", f"Started {p['starts']} times. Its messages are in ~/.sled/log/{n}.log", 15)
        elif not p["runs"] and n == "timeline":
            say(f"program:{n}", CRITICAL, "Nothing is being logged", "The program that collects from the radios does not run. Its messages are in ~/.sled/log/timeline.log", 15)
    if v.get("stale"):
        say("stale", CRITICAL, "Nothing is being logged", "The program that collects from the radios has not said anything for 30 s.", 10)

    linux_off = "LINUX_COMPUTER" in unpowered
    linux_dead = v.get("kraken_expected") and v.get("kraken") is None and not linux_off and (v.get("linux_s") or 0) > 120
    if linux_dead:
        say("linux", WARNING, "The Linux computer does not answer", "No bearings and no Wi-Fi until it does.", 10)
    elif (k := v.get("kraken")) and k.get("problem") and "bearings" in src and "KRAKENSDR" not in unpowered:
        say("bearings", WARNING, "No bearings", k["problem"][0].upper() + k["problem"][1:] + ".", 20)
    elif v.get("north") is False:
        say("north", WARNING, "Bearings have no true direction", "The heading unit has no position or does not see the sky, so they are left off the map.", 20)
    for n, s in src.items():
        if BOARD.get(n) in unpowered or n in LINUX and (linux_off or linux_dead or v.get("kraken") is None):
            continue
        if n == "aircraft" and (src.get("sensors") or {}).get("state", "running") != "running":
            continue                                    # the same program
        if s["state"] != "running":
            say(f"source:{n}", WARNING, f"{SOURCE.get(n, n)}: not received", "The program ended and is started again." if s["state"].startswith("ended") else s["state"], 20)
        elif s["bad"] > 20 and s["bad"] > s["good"]:
            say(f"source:{n}", WARNING, f"{SOURCE.get(n, n)}: most reports are damaged", f"{s['bad']} of {s['bad'] + s['good']} could not be read.")
    if "modem" in src and "LTE" not in unpowered and (v.get("fix") is None or v["fix"] > 90):
        say("fix", WARNING, "No GPS position", "What is heard now has no place" + (" yet." if v.get("fix") is None else f". The last one is {v['fix'] / 60:.0f} min old."), 60)
    return out


class Alarm:
    """Alerts over time. step() returns those that are open."""

    def __init__(self, replay=None):
        self.replay, self.since, self.open = replay, {}, {}
        if replay:                                      # what a killed run left open
            replay.db.execute("update alert set t1=t0 where t1 is null")

    def step(self, found, now):
        """found: from look(). now: the time that goes into the record."""
        found = {a["key"]: a for a in found}
        for k in [k for k in self.since if k not in found and k not in self.open]:
            del self.since[k]
        for k, a in found.items():
            t = self.since.setdefault(k, now)
            q = self.open.get(k)
            if q is None and now - t >= a["hold"]:
                q = self.open[k] = dict(a, t0=t, seen=False, id=None)
                if self.replay:
                    q["id"] = self.replay.db.execute("insert into alert(key,level,title,detail,entity,t0) values(?,?,?,?,?,?)", (k, a["level"], a["title"], a["detail"], a["entity"], t)).lastrowid
            elif q is not None and (q["title"], q["detail"], q["level"]) != (a["title"], a["detail"], a["level"]):
                q.update(title=a["title"], detail=a["detail"], level=a["level"])
                if self.replay:
                    self.replay.db.execute("update alert set title=?, detail=?, level=? where id=?", (a["title"], a["detail"], a["level"], q["id"]))
            if q is not None:
                q["last"] = now
        for k in [k for k, q in self.open.items() if now - q["last"] > CLEAR]:
            self._close(k, now)
        return self.show()

    def _close(self, k, now):
        q = self.open.pop(k)
        self.since.pop(k, None)
        if self.replay:
            self.replay.db.execute("update alert set t1=? where id=?", (now, q["id"]))

    def seen(self, key):
        """Put aside by the person. It comes back only if the cause goes away and returns."""
        if q := self.open.get(key):
            q["seen"] = True
            if self.replay:
                self.replay.db.execute("update alert set seen=1 where id=?", (q["id"],))

    def drop(self, key, now):
        if key in self.open:
            self._close(key, now)

    def moved(self, by):
        self.since = {k: t + by for k, t in self.since.items()}
        for q in self.open.values():
            q["t0"], q["last"] = q["t0"] + by, q["last"] + by

    def show(self):
        rank = {CRITICAL: 0, WARNING: 1, INFO: 2}
        return sorted(({k: q[k] for k in ("key", "level", "title", "detail", "entity", "t0", "seen")} for q in self.open.values()), key=lambda q: (q["seen"], rank[q["level"]], -q["t0"]))
