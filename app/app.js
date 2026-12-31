"use strict";
/* One screen for live and replay. Everything is drawn for one moment, the cursor: live it is now, in a replay it moves through the log. */
const $ = id => document.getElementById(id);
const el = (tag, text, cls) => { const e = document.createElement(tag); if (text != null) e.textContent = text; if (cls) e.className = cls; return e };
const css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const KINDS = { aircraft: "Aircraft", aprs: "APRS", mesh: "LoRa mesh", bearing: "Bearings", cell: "Cell towers", wifi: "Wi-Fi", ble: "Bluetooth", sensor: "Sensors", remote: "Remotes", tag: "RFID tags" };
const ONE = { aircraft: "Aircraft", aprs: "APRS station", mesh: "LoRa node", bearing: "Bearing", cell: "Cell tower", wifi: "Wi-Fi network", ble: "Bluetooth device", sensor: "Sensor", remote: "Remote control", tag: "RFID tag" };
const BANDS = { aircraft: ["Aircraft", "HackRF"], sensors: ["Sensors", "HackRF"], aprs: ["APRS", "Airspy HF+"], bearings: ["Direction finder", "KrakenSDR"] };
const ORDER = Object.keys(BANDS);
/* a radio, its sources in the timeline, its board on the dock, its device on USB */
const RADIOS = [
  { name: "HackRF", board: "HACKRF", device: "hackrf", src: { aircraft: "Aircraft, 1090 MHz", sensors: "Sensors, 433.92 MHz" } },
  { name: "Airspy HF+", board: "AIRSPY_HF_DISCOVERY", device: "airspy", src: { aprs: "APRS" } },
  { name: "KrakenSDR", board: "KRAKENSDR", src: { bearings: "Bearings" } },
  { name: "Modem", board: "LTE", device: "modem", src: { modem: "Position, cells" } },
  { name: "Wi-Fi card", board: "WI_FI_ADAPTER", src: { wifi: "Networks" } },
  { name: "Bluetooth sniffer", board: "BLE_SNIFFER", device: "sniffer", src: { bluetooth: "Devices" } },
  { name: "LoRa node", board: "LORA_NODE", device: "mesh", src: { mesh: "Mesh nodes" } },
  { name: "Sub-GHz board", board: "FLIPPER_ZERO", device: "flipper", src: { remotes: "Remotes" } },
  { name: "Proxmark3", board: "PROXMARK3_RDV4", device: "proxmark", src: { tags: "Tags, transmits" } }];
const SWITCHED = ["KRAKENSDR", "LINUX_COMPUTER", "HACKRF", "HACKRF_FRONT_END", "AIRSPY_HF_DISCOVERY", "LTE", "WI_FI_ADAPTER", "BLE_SNIFFER", "LORA_NODE", "FLIPPER_ZERO", "PROXMARK3_RDV4", "TRUE_HEADING_UNIT"];
const TUNES = [434, 868, 1090];               /* the antenna cover's bearing table knows these */
const WATER = 120;                            /* s of waterfall at normal speed */

const S = {
  live: true, t: 0, play: true, speed: 20, span: 1800, offset: 0,
  scene: null, state: null, last: 0, lines: {}, rec: null, over: null, range: 3600,
  pick: null, hide: new Set, q: "", want: {}, big: null, sessions: []
};
const wall = () => Date.now() / 1e3 + S.offset;
const cursor = () => S.live ? wall() : S.t;
const pad = n => String(n).padStart(2, "0");
const hms = t => { const d = new Date(t * 1e3); return `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}` };
const hm = t => hms(t).slice(0, 5);
const day = t => new Date(t * 1e3).toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" });
const ago = s => s < 1.5 ? "now" : s < 90 ? `${Math.round(s)} s ago` : s < 5400 ? `${Math.round(s / 60)} min ago` : s < 129600 ? `${Math.round(s / 3600)} h ago` : `${Math.round(s / 86400)} days ago`;
const long = s => s < 5400 ? `${Math.max(1, Math.round(s / 60))} min` : `${(s / 3600).toFixed(1)} h`;
const mhz = f => (f >= 100 ? f.toFixed(3) : f.toFixed(4)).replace(/\.?0+$/, "");

/* ---------------------------------------------------------------- to and from the program */
async function get(path) { const r = await fetch(path); if (!r.ok) throw Error((await r.json().catch(() => ({}))).error || r.status); return r.json() }
async function ask(what, value, key, now) {
  if (key) S.want[key] = { v: now, until: Date.now() + 8000 };
  render();
  try {
    const r = await fetch("/api/do", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ what, value }) });
    if (!r.ok) throw Error((await r.json()).error);
    return true;
  } catch (e) { if (key) delete S.want[key]; toast(`Not done: ${e.message}`); render(); return false }
}
let toasting;
function toast(text) { $("toast").textContent = text; $("toast").hidden = false; clearTimeout(toasting); toasting = setTimeout(() => $("toast").hidden = true, 5000) }

function listen() {
  const es = new EventSource("/api/events");
  es.addEventListener("state", e => {
    const s = JSON.parse(e.data);
    S.offset = s.now - Date.now() / 1e3; S.last = Date.now(); $("lost").hidden = true;
    S.now = s;
    if (S.live) S.state = s;
    render();
  });
  es.addEventListener("log", () => { S.fresh = true; load() });
  es.addEventListener("line", e => {
    const l = JSON.parse(e.data), a = S.lines[l.band] ||= [];
    a.push(line(l.t, l.mhz, l.rate, l.average, l.highest, 1.5));
    while (a.length && a[0].t < l.t - WATER - 5) a.shift();
    if (S.live) S.redraw = true;
  });
}
const bytes = b => Uint8Array.from(atob(b), c => c.charCodeAt(0));
const line = (t, mhz, rate, a, h, hold = 5.6) => ({ t, mhz, rate, a: bytes(a), h: bytes(h), hold });          /* hold: s before t that it stands for */
/* a page that was just opened: the last minutes come from the record */
async function recent() {
  try { const r = await get(`/api/replay?t0=${wall() - WATER}&t1=${wall()}`); for (const b in r.lines) { const a = S.lines[b] ||= [], t = a[0]?.t ?? Infinity; a.unshift(...r.lines[b].map(l => line(...l)).filter(l => l.t < t)) } } catch { }
}

/* the log around the cursor. Live: again whenever it has changed, but never for more than an eighth of the time */
let busy = false, next = 0;
async function load(force) {
  if (busy) { if (force) S.again = true; return }
  if (!S.live && !force || !force && Date.now() < next) return;
  busy = true; S.fresh = false;
  const began = Date.now(), t = cursor(), live = S.live, ahead = live ? 60 : Math.min(6 * 3600, Math.max(600, S.speed * 120));
  try {
    const q = `t0=${t - S.span}&t1=${t + ahead}`, [scene, rec] = await Promise.all([get(`/api/scene?${q}`), live ? null : get(`/api/replay?t0=${t - water()}&t1=${t + ahead}`)]);
    if (live === S.live) {
      S.scene = scene;
      if (rec) {
        for (const k in rec.lines) rec.lines[k] = rec.lines[k].map(l => line(...l));
        S.rec = Object.assign(rec, { t0: t - water(), t1: t + ahead });
      }
      if (S.pick) S.pick = scene.things.find(e => e.e === S.pick.e) || null;
    } else S.again = true;
  } catch (e) { if (!live) toast(`The log could not be read: ${e.message}`) }
  busy = false; next = Date.now() + Math.max(2500, 8 * (Date.now() - began));
  if (S.again) { S.again = false; load(true) }
  render();
}
let overNext = 0, overBusy = false;
async function overview(force) {
  if (overBusy || !force && Date.now() < overNext) return;
  overBusy = true;
  const began = Date.now(), t1 = S.live || S.t > wall() - S.range / 2 ? wall() : S.t + S.range / 2;
  try { S.over = await get(`/api/overview?t0=${t1 - S.range}&t1=${t1}`) } catch { }
  overBusy = false; overNext = Date.now() + Math.max(S.range / 240 * 1e3, 5000, 8 * (Date.now() - began));
  strip();
}
async function sessions() {
  try { S.sessions = (await get("/api/sessions")).reverse() } catch { return }
  const s = $("session"), was = s.value;
  s.replaceChildren(new Option("choose…", ""), ...S.sessions.slice(0, 60).map(q => new Option(`${day(q[0])}, ${hm(q[0])} to ${hm(q[1])} (${long(q[1] - q[0])})`, q[0])));
  s.value = was;
}

/* ---------------------------------------------------------------- live and replay */
function goLive() { S.live = true; S.play = true; S.rec = null; S.state = S.now; $("session").value = ""; load(true); overview(true) }
function goTo(t) {
  t = Math.min(t, wall() - 1);
  const inside = !S.live && S.rec && t >= S.rec.t0 + water() && t < S.rec.t1 && t - S.span >= S.scene.t0 - 1;
  if (S.live) S.play = true;
  S.live = false; S.t = t;
  if (!inside) { S.rec = inside ? S.rec : null; load(true) }
  if (S.over && (t < S.over.t0 || t > S.over.t1)) overview(true);
  render();
}
let was = 0, drawn = 0;
function frame(at) {
  const dt = Math.min(.5, (at - was) / 1e3); was = at;
  if (!S.live && S.play && S.rec && !drag) {
    S.t += dt * S.speed;
    const ss = S.over?.sessions || [];                       /* nothing was collected here: on to the next session */
    if (ss.length && !ss.some(q => S.t >= q[0] - 15 && S.t <= q[1] + 15)) { const n = ss.find(q => q[0] > S.t); if (n) { S.rec = null; S.t = n[0]; load(true) } }
    if (S.t >= wall() - 2) goLive();
    else if (S.rec && S.t > S.rec.t1 - Math.min(60, S.speed * 10)) load(true);
    if (at - drawn > 120) { drawn = at; render() }
  } else if (S.live && at - drawn > 1000) { drawn = at; render() }
  else if (S.redraw && at - drawn > 200) bandsDraw();
  if (S.live) { if (S.fresh) load(); overview() }
  if (S.last && Date.now() - S.last > 8000) $("lost").hidden = false;
  requestAnimationFrame(frame);
}
const recorded = () => { const a = S.rec?.states || []; let r = null; for (const q of a) { if (q[0] > S.t) break; r = q } return r && S.t - r[0] < 60 ? r[1] : null };
const alertsNow = () => S.live ? S.state?.alerts || [] : (S.rec?.alerts || []).filter(a => a.t0 <= S.t && (a.t1 == null || a.t1 > S.t)).map(a => ({ ...a, seen: false }));

/* what is on the screen at the cursor: [thing, its reports so far, when last heard] */
let shown = [], counts = {};
function look() {
  const c = cursor(), lo = c - S.span, q = S.q.toLowerCase();
  shown = []; counts = {};
  for (const e of S.scene?.things || []) {
    const o = e.o.filter(r => r[0] <= c && r[1] >= lo);
    [e.f, e.x] = e.v[(o.at(-1) || e.o[0])[9]];          /* as known at this moment: later reports may be loaded already */
    if (!o.length || q && !`${e.n} ${e.i}`.toLowerCase().includes(q)) continue;
    counts[e.k] = (counts[e.k] || 0) + 1;
    if (!S.hide.has(e.k) || e === S.pick) shown.push({ e, o, t: Math.min(c, Math.max(...o.map(r => r[1]))) });
  }
  shown.sort((a, b) => b.t - a.t);
}
function render() {
  if (!S.live) S.state = recorded();
  look(); head(); radios(); alerts(); things(); map(); bandsDraw(); strip();
}

/* ---------------------------------------------------------------- header */
function head() {
  const c = cursor(), s = S.state, d = s?.dock, m = $("mode");
  m.textContent = S.live ? "Live" : S.play ? `Replay ${S.speed}×` : "Replay, paused"; m.className = `pill ${S.live ? "live" : "replay"}`;
  $("clock").textContent = `${day(c)}, ${hms(c)}`;
  const f = s?.fix, p = sledAt(c);
  $("where").textContent = p ? `${p[1].toFixed(5)}, ${p[2].toFixed(5)}${S.live && f ? ` ±${Math.round(f.err)} m${s.now - f.t > 90 ? `, position from ${ago(s.now - f.t)}` : ""}` : ""}` : "no position yet";
  const items = d?.answers ? [["Charger", d.charger_w ? `${d.charger_w} W` : "none"], ["Plate", `${Math.round(d.plate_c100 / 100)} °C`], ["Blowers", `${Math.round(d.fan_pm / 10)} %`], ["Modem", d.modem_transmits ? "transmits" : "in flight mode"]] : [["Dock", s ? "does not answer" : S.live ? "…" : "not recorded"]];
  if (s) items.push(["Log", s.collecting ? "is written" : "is not written"]);
  $("supply").replaceChildren(...items.map(([a, b]) => { const q = el("div"); q.append(el("dt", a), el("dd", b)); return q }));
  $("live").setAttribute("aria-pressed", S.live); $("play").textContent = S.live || S.play ? "Pause" : "Play";
  $("hint").hidden = !S.live;
}

/* ---------------------------------------------------------------- radio controls */
const made = {};
function toggle(id, label, f) {
  let b = made[id];
  if (!b) { b = made[id] = el("button"); b.setAttribute("role", "switch"); b.setAttribute("aria-label", label); b.onclick = () => f(b.getAttribute("aria-checked") !== "true") }
  return b;
}
const wanted = (key, real) => { const w = S.want[key]; if (!w) return real; if (w.v === real || Date.now() > w.until) { delete S.want[key]; return real } return w.v };
function setSwitch(b, on, can) { b.setAttribute("aria-checked", !!on); b.disabled = !can }
function build() {
  for (const r of RADIOS) {
    const box = el("div", null, "radio"), top = el("div", null, "top"), dot = el("i", null, "dot"), st = el("div", null, "st");
    top.append(dot, el("b", r.name)); box.append(top, st); st.style.marginLeft = "17px";
    r.dot = dot; r.st = st; r.sw = {};
    const all = Object.entries(r.src);
    for (const [n, label] of all) {
      if (all.length === 1) {                                  /* one switch: beside the name */
        const t = r.sw[n] = toggle("s:" + n, `${r.name}: ${label}`, on => ask("source", { name: n, on }, "s:" + n, on));
        top.append(el("span", label, "soft what"), t); continue;
      }
      const sub = el("div", null, "sub"), t = toggle("s:" + n, `${r.name}: ${label}`, on => ask("source", { name: n, on }, "s:" + n, on));
      sub.append(el("label", label), t); r.sw[n] = t; box.append(sub);
    }
    if (r.device === "hackrf") {
      const sub = el("div", null, "sub"), i = el("input"), l = el("span", "", "soft");
      Object.assign(i, { type: "range", min: 10, max: 50, step: 5 }); i.setAttribute("aria-label", "Seconds of every minute for aircraft; the rest is for sensors");
      i.oninput = () => { l.textContent = `${i.value} s / ${60 - i.value} s`; r.held = Date.now() }; i.onchange = () => ask("turns", { aircraft: +i.value, sensors: 60 - i.value });
      sub.append(i, l); box.append(sub); r.turn = [sub, i, l];
    }
    if (r.device === "airspy") {
      const sub = el("form", null, "sub"), i = el("input"), b = el("button", "Tune");
      Object.assign(i, { type: "number", step: "any", min: .0005, max: 260 }); i.setAttribute("aria-label", "APRS frequency in MHz");
      sub.onsubmit = e => { e.preventDefault(); if (i.value) ask("aprs_mhz", +i.value) }; sub.append(i, el("span", "MHz", "soft"), b); box.append(sub); r.freq = [i, b];
    }
    if (r.board === "KRAKENSDR") {
      const sub = el("div", null, "sub"), i = el("select"); i.setAttribute("aria-label", "Frequency of the direction finder");
      i.onchange = () => ask("tune", +i.value); sub.append(i, el("span", "", "soft")); box.append(sub); r.tune = [sub, i, sub.lastChild];
    }
    if (r.board === "LTE") {
      const sub = el("div", null, "sub"), t = toggle("tx", "Modem may transmit in its short windows", on => ask("modem_silent", !on, "tx", on));
      sub.append(el("label", "May transmit now and then"), t); box.append(sub); r.tx = t;
    }
    $("rows").append(box);
  }
  for (const b of SWITCHED) {
    const row = el("div", null, "board"), t = toggle("b:" + b, "Power", on => {
      if (b === "LINUX_COMPUTER" && !on) toast("It shuts down first, which takes up to 30 s.");
      ask("board", { name: b, on }, "b:" + b, on);
    });
    row.append(el("span"), el("span", "", "soft"), t); row.b = b; $("boards").append(row);
  }
  $("defaults").onclick = () => ask("defaults", null);
}
function radios() {
  const s = S.state, d = s?.dock?.answers ? s.dock : null, set = s?.plan?.settings, src = s?.sources || {}, can = S.live && s?.can?.settings, c = cursor();
  $("locked").hidden = S.live && (can || s?.can?.dock); $("locked").textContent = S.live ? "Only looking: the sled's programs do not run." : "Recorded state. The controls work again when you go back to Live.";
  for (const r of RADIOS) {
    const names = Object.keys(r.src), off = names.filter(n => set?.off.includes(n)), on = names.filter(n => src[n]);
    const powered = !d || d.on.includes(r.board), there = !r.device || !s?.plan || r.device in s.plan.devices;
    let st, cls = "";
    const trouble = on.filter(n => src[n].state !== "running" && !(n === "aircraft" && !src.sensors));
    const heard = Math.max(0, ...on.map(n => src[n].heard || 0)), good = on.reduce((a, n) => a + src[n].good, 0);
    if (!s) st = S.live ? "…" : "not recorded";
    else if (d && !powered) st = d.off.includes(r.board) ? "switched off" : d.hot.includes(r.board) ? "switched off by heat" : "no power";
    else if (!there) st = "not connected";
    else if (off.length === names.length) st = "not listening";
    else if (!on.length) st = "not running";
    else if (trouble.length) { st = trouble.map(n => src[n].state).join(", "); cls = "warning" }
    else { cls = "good"; st = heard ? `${good.toLocaleString()} reports, last ${ago(Math.max(0, c - s.offset - heard))}` : "listening, nothing heard yet" }
    if (r.board === "KRAKENSDR" && cls === "good" && s.kraken?.problem) { cls = "warning"; st = s.kraken.problem }
    if (r.board === "LTE" && d?.modem_transmits) st += ", transmits now";
    r.dot.className = `dot ${cls}`; r.st.textContent = st;
    for (const n of names) setSwitch(r.sw[n], wanted("s:" + n, set ? !set.off.includes(n) : n in src), can && (s.plan.possible || []).includes(n));
    if (r.turn) {
      const both = set && !off.length; r.turn[0].hidden = !both;
      if (both && document.activeElement !== r.turn[1] && !(Date.now() - r.held < 6000)) { const a = set.aircraft_seconds, b = set.sensors_seconds; r.turn[1].value = Math.round(60 * a / (a + b)); r.turn[2].textContent = `${a} s / ${b} s` }
      r.turn[1].disabled = !can;
    }
    if (r.freq) { if (set && document.activeElement !== r.freq[0]) r.freq[0].value = set.aprs_mhz; r.freq.forEach(q => q.disabled = !can) }
    if (r.tune) {
      const now = s?.bands?.bearings?.mhz, t = s?.tuning; r.tune[0].hidden = now == null && !s?.can?.tune;
      const near = now != null && TUNES.find(q => Math.abs(q - now) < .001), list = now != null && !near ? [now, ...TUNES] : now == null ? ["", ...TUNES] : TUNES, sig = list.join();
      if (r.tune.sig !== sig) { r.tune.sig = sig; r.tune[1].replaceChildren(...list.map(q => new Option(q === "" ? "frequency" : `${mhz(q)} MHz`, q))) }
      if (document.activeElement !== r.tune[1]) r.tune[1].value = t?.busy ? t.mhz : near || now || "";
      r.tune[1].disabled = !(S.live && s?.can?.tune) || !!t?.busy; r.tune[2].textContent = t?.busy ? "tuning…" : t?.error ? `did not work: ${t.error}` : "";
    }
    if (r.tx) setSwitch(r.tx, wanted("tx", d ? !s.dock.modem_silenced : false), S.live && !!d);
  }
  for (const row of $("boards").children) {
    const on = d?.on.includes(row.b), off = d?.off.includes(row.b), name = s?.boards?.[row.b] || S.now?.boards?.[row.b] || row.b;
    row.firstChild.textContent = name[0].toUpperCase() + name.slice(1);
    row.children[1].textContent = !d ? "" : on ? off ? "going off" : "" : off ? "off" : d.hot.includes(row.b) ? "too hot" : "waits for power";
    row.lastChild.setAttribute("aria-label", `Power for the ${name}`);
    setSwitch(row.lastChild, wanted("b:" + row.b, d ? !off : false), S.live && !!d);
  }
  $("defaults").hidden = !can;
}

/* ---------------------------------------------------------------- alerts */
let alertSig = "";
function alerts() {
  const a = alertsNow(), c = cursor(), n = a.filter(q => !q.seen && q.level !== "info").length;
  $("alertcount").textContent = a.length ? n ? `${n} need${n === 1 ? "s" : ""} attention` : "for information" : "";
  document.title = S.live && n ? `(${n}) Sled` : "Sled";
  const sig = JSON.stringify([S.live, !!S.state, a.map(q => [q.key, q.title, q.detail, q.seen, ago(c - q.t0)])]);
  if (sig === alertSig || $("alerts").contains(document.activeElement) && a.length && sig.replace(/\d+ (s|min) ago/g, "") === alertSig.replace(/\d+ (s|min) ago/g, "")) return;
  alertSig = sig;
  $("alerts").replaceChildren(...a.length ? a.map(q => {
    const b = el("div", null, `alert ${q.level}${q.seen ? " seen" : ""}`), i = el("span", q.level === "info" ? "i" : "!", "ic"), t = el("time", ago(c - q.t0)); i.setAttribute("aria-label", q.level);
    b.append(i, el("b", q.title), t);
    if (q.detail && !q.seen) b.append(el("p", q.detail));
    const acts = el("div", null, "acts"), act = (x, f) => { const k = el("button", x); k.onclick = f; acts.append(k) };
    if (q.entity != null) act("Show", () => { const e = S.scene?.things.find(e => e.e === q.entity); e ? pick(e, true) : toast("It was not heard in the time shown. Choose a longer time under Heard.") });
    if (S.live && q.entity != null) act("It is mine", () => ask("mine", { entity: q.entity, on: true }));
    if (S.live && !q.seen) act("Put aside", () => ask("seen", q.key));
    if (acts.children.length && !(q.seen && q.entity == null)) b.append(acts);
    return b;
  }) : [el("div", S.state || !S.live ? "Nothing to report." : "…", "soft")]);
}

/* ---------------------------------------------------------------- things */
const rows = new Map;
let kindSig = "";
function things() {
  const c = cursor(), ks = Object.keys(KINDS).filter(k => counts[k]), sig = JSON.stringify([ks.map(k => [k, counts[k]]), [...S.hide]]);
  if (sig !== kindSig && !(document.activeElement?.parentNode === $("kinds") && ks.every(k => kindSig.includes(`"${k}"`)) && kindSig.endsWith(JSON.stringify([...S.hide]) + "]"))) {
    const focus = document.activeElement?.parentNode === $("kinds") && document.activeElement.dataset.k;
    kindSig = sig;
    $("kinds").replaceChildren(...ks.map(k => { const b = el("button", `${KINDS[k]} ${counts[k]}`); b.dataset.k = k; b.setAttribute("aria-pressed", !S.hide.has(k)); b.title = "Click to hide or show, double click for only this"; b.onclick = () => { S.hide.has(k) ? S.hide.delete(k) : S.hide.add(k); render() }; b.ondblclick = () => { S.hide = new Set(Object.keys(KINDS).filter(q => q !== k)); render() }; return b }));
    if (focus) $("kinds").querySelector(`[data-k=${focus}]`)?.focus();
  }
  $("count").textContent = S.scene ? `${shown.length} thing${shown.length === 1 ? "" : "s"}${S.scene.left_out ? ", the oldest left out" : ""}` : "…";
  const list = shown.slice(0, 250), box = $("things"), seen = new Set;
  let at = box.firstChild;
  if (at?.className === "empty") { at.remove(); at = box.firstChild }
  for (const { e, o, t } of list) {
    let r = rows.get(e.e); seen.add(e.e);
    if (!r) { r = el("button", null, "thing"); r.append(el("span"), el("span", "", "n"), el("small"), el("small", "", "n")); rows.set(e.e, r) }
    r.onclick = () => pick(e); r.setAttribute("aria-pressed", S.pick?.e === e.e);
    const l = o[o.length - 1], put = (i, x) => { if (r.children[i].textContent !== x) r.children[i].textContent = x };
    put(0, e.n || e.i); put(1, ago(c - t)); put(2, `${ONE[e.k]}${e.m ? ", yours" : ""}${fact(e, l) ? ` · ${fact(e, l)}` : ""}`); put(3, l[5] == null ? "" : `${Math.round(l[5])} dB`);
    if (at === r) at = at.nextSibling; else box.insertBefore(r, at);
  }
  for (const [k, r] of rows) if (!seen.has(k)) { r.remove(); rows.delete(k) }
  if (!list.length) box.replaceChildren(el("div", S.scene ? "Nothing in this time." : "Reading the log…", "empty"));
  detail();
}
function fact(e, l) {
  if (e.k === "aircraft") return [e.x.altitude_ft != null && `${Math.round(e.x.altitude_ft * .3048)} m`, e.x.speed_kt != null && `${Math.round(e.x.speed_kt * 1.852)} km/h`].filter(Boolean).join(", ");
  if (e.k === "bearing") return l[6] != null ? `${Math.round(l[6])}° from north` : "no true direction";
  if (e.k === "sensor") return ["temperature_C", "humidity", "pressure_kPa"].filter(k => e.x[k] != null).map(k => `${e.x[k]}${{ temperature_C: " °C", humidity: " %", pressure_kPa: " kPa" }[k]}`).join(", ");
  return e.n && e.n !== e.i ? e.i : "";
}
let detailSig = "";
function detail() {
  const e = S.pick, box = $("detail"), s = e && shown.find(q => q.e === e);
  box.hidden = !e; if (!e) { detailSig = ""; return }
  const o = s?.o || [], c = cursor(), l = o[o.length - 1], sig = JSON.stringify([e.e, e.m, o.length, l?.[0], s && ago(c - s.t), S.live, box.clientWidth]);
  if (sig === detailSig) return; detailSig = sig;
  const tb = el("table"), row = (a, b) => { if (b == null || b === "" || b === false) return; const r = el("tr"); r.append(el("td", a), el("td", b)); tb.append(r) };
  row("What", `${ONE[e.k]}, by the ${e.r}`); row("Identity", e.i + (e.s ? "" : " (changes, or is shared)"));
  if (l) {
    row("Heard", `${o.reduce((a, r) => a + r[2], 0).toLocaleString()} times since ${hm(Math.max(o[0][0], c - S.span))}, last ${ago(c - s.t)}`);
    row("Frequency", e.f && `${mhz(e.f)} MHz`); row("Level", l[5] != null && `${Math.round(l[5])} dB`); row("Direction", l[6] != null && `${Math.round(l[6])}° from north`);
    const p = o.findLast(r => r[7] != null); if (p) { row("Says it is at", `${p[7].toFixed(5)}, ${p[8].toFixed(5)}`); if (p[3] != null) { const q = metres(p[3], p[4], p[7], p[8]); row("Distance", q < 1500 ? `${Math.round(q)} m` : `${(q / 1e3).toFixed(1)} km`) } }
  } else row("Heard", "not in the time shown");
  for (const [k, v] of Object.entries(e.x)) row(k.replaceAll("_", " "), typeof v === "number" ? String(+v.toFixed(2)) : v);
  const acts = el("div", null, "acts"), act = (t, f) => { const b = el("button", t); b.onclick = f; acts.append(b) };
  if (S.live && e.s) act(e.m ? "It is not mine" : "It is mine", async () => { if (await ask("mine", { entity: e.e, on: !e.m })) load(true) });
  if (l && !S.live) act("To its first report", () => goTo(e.o[0][0]));
  act("Close", () => pick(null));
  const lv = o.filter(r => r[5] != null), parts = [el("h3", e.n || e.i), tb];
  if (lv.length > 3) { const k = el("canvas"); k.setAttribute("aria-label", "Level over time"); parts.push(k) }
  box.replaceChildren(...parts, acts);
  if (lv.length > 3) spark(box.querySelector("canvas"), lv, c);
}
function spark(cv, o, c) {
  const [g, w, h] = size(cv), lo = Math.min(...o.map(r => r[5])), hi = Math.max(...o.map(r => r[5]), lo + 6), t0 = Math.max(o[0][0], c - S.span), x = t => (Math.max(t, t0) - t0) / Math.max(1, c - t0) * (w - 46) + 2, y = v => h - 5 - (v - lo) / (hi - lo) * (h - 12);
  g.strokeStyle = css("--says"); g.lineWidth = 2; g.lineJoin = "round"; g.beginPath(); let last = null;
  for (const r of o) { const a = x(r[0]), b = y(r[5]); last != null && r[0] - last < 300 ? g.lineTo(a, b) : g.moveTo(a, b); g.lineTo(x(Math.min(r[1], c)), b); last = r[1] } g.stroke();
  g.fillStyle = css("--soft"); g.textAlign = "right"; g.fillText(`${Math.round(hi)} dB`, w, 11); g.fillText(`${Math.round(lo)} dB`, w, h - 3);
  cv.onpointermove = e => { let b = o[0]; for (const r of o) if (x(r[0]) <= e.offsetX) b = r; tip(e, `${hms(b[0])}\n${Math.round(b[5])} dB`) }; cv.onpointerleave = () => tip();
}
function pick(e, stay) { S.pick = !e || S.pick === e && !stay ? null : e; if (S.pick) $("things").scrollTop = 0; detailSig = ""; render() }

/* ---------------------------------------------------------------- map: metres around a middle, no tiles */
const size = cv => { const r = devicePixelRatio || 1, w = cv.clientWidth, h = cv.clientHeight; if (cv.width !== Math.round(w * r) || cv.height !== Math.round(h * r)) { cv.width = Math.round(w * r); cv.height = Math.round(h * r) } const g = cv.getContext("2d"); g.setTransform(r, 0, 0, r, 0, 0); g.clearRect(0, 0, w, h); g.font = "12px system-ui,sans-serif"; g.textBaseline = "alphabetic"; g.globalAlpha = 1; return [g, w, h] };
const metres = (a, b, c, d) => Math.hypot((c - a) * 110574, (d - b) * 111320 * Math.cos((a + c) / 2 * Math.PI / 180));
const M = { lat: null, lon: 0, k: .05, auto: true };
let marks = [];
const east = lon => (lon - M.lon) * 111320 * Math.cos(M.lat * Math.PI / 180), north = lat => (lat - M.lat) * 110574;
function sledAt(c) { let r = null; for (const p of S.scene?.sled || []) { if (p[0] > c) break; r = p } return r || (S.live && S.state?.fix ? [S.state.fix.t, S.state.fix.lat, S.state.fix.lon] : null) }
function fit(w, h) {
  const c = cursor(), p = [], s = sledAt(c);
  if (s) p.push([s[1], s[2]]);
  if (S.pick) for (const q of shown) { if (q.e === S.pick) for (const r of q.o) p.push(r[7] != null ? [r[7], r[8]] : r[3] != null ? [r[3], r[4]] : p[0] || [M.lat, M.lon]) }
  else {
    for (const q of S.scene?.sled || []) if (q[0] <= c && q[0] >= c - S.span) p.push([q[1], q[2]]);
    for (const { e, o } of shown) if (e.k === "aprs" || e.k === "mesh") for (const r of o) if (r[7] != null) p.push([r[7], r[8]]);
    if (p.length < 3) for (const { o } of shown) for (const r of o) if (r[7] != null) p.push([r[7], r[8]]);
  }
  const ok = p.filter(q => q[0] != null); if (!ok.length) return;
  const a = Math.min(...ok.map(q => q[0])), b = Math.max(...ok.map(q => q[0])), d = Math.min(...ok.map(q => q[1])), f = Math.max(...ok.map(q => q[1]));
  const lat = (a + b) / 2, lon = (d + f) / 2, k = .84 * Math.min(w / Math.max(800, (f - d) * 111320 * Math.cos(lat * Math.PI / 180)), h / Math.max(800, (b - a) * 110574));
  /* only a clear change moves the map: it must not creep while one looks at it */
  if (M.lat == null || M.force || k < M.k * .97 || k > M.k * 1.5 || Math.hypot(east(lon), north(lat)) * M.k > w * .12) Object.assign(M, { lat, lon, k, force: false });
}
function map() {
  const [g, w, h] = size($("map")), c = cursor(), s = sledAt(c); marks = [];
  if (M.auto) fit(w, h);
  if (M.lat == null) { g.fillStyle = css("--soft"); g.textAlign = "center"; g.fillText(S.scene ? "Nothing has a place yet." : "Reading the log…", w / 2, h / 2); return }
  const at = (a, b) => [w / 2 + east(b) * M.k, h / 2 - north(a) * M.k], age = t => Math.max(.25, 1 - (c - t) / S.span * .75);
  if (s) {                                                    /* rings around the sled say how far */
    const [x, y] = at(s[1], s[2]), step = [50, 100, 200, 500, 1e3, 2e3, 5e3, 1e4, 2e4, 5e4, 1e5, 2e5].find(q => q * M.k > 80) || 5e5;
    g.strokeStyle = css("--grid"); g.fillStyle = css("--soft"); g.lineWidth = 1; g.textAlign = "center";
    for (let i = 1; i < 9; i++) { const r = i * step * M.k; if (r > Math.hypot(w, h)) break; g.beginPath(); g.arc(x, y, r, 0, 7); g.stroke(); const t = i * step >= 1e3 ? `${i * step / 1e3} km` : `${i * step} m`; if (y - r > 12) g.fillText(t, x, y - r - 3) }
  }
  g.lineJoin = "round"; g.strokeStyle = css("--path"); g.lineWidth = 2; g.beginPath(); let last = null;
  for (const q of S.scene?.sled || []) { if (q[0] > c) break; if (q[0] < c - S.span && q !== S.scene.sled[0]) continue; const p = at(q[1], q[2]); last && q[0] - last < 1800 ? g.lineTo(...p) : g.moveTo(...p); last = q[0] } g.stroke();
  for (const { e, o } of shown) {
    if (S.pick && S.pick !== e) continue;
    const rs = o.filter(r => r[6] != null && r[3] != null).slice(-25);
    rs.forEach((r, i) => { const [x, y] = at(r[3], r[4]), a = r[6] * Math.PI / 180, L = Math.hypot(w, h), new_ = i === rs.length - 1; g.globalAlpha = new_ ? 1 : .22 * age(r[1]); g.strokeStyle = css("--ray"); g.lineWidth = new_ ? 2 : 1; g.beginPath(); g.moveTo(x, y); g.lineTo(x + Math.sin(a) * L, y - Math.cos(a) * L); g.stroke();
      if (new_) { const d = Math.min(w, h) * .3; marks.push({ x: x + Math.sin(a) * d, y: y - Math.cos(a) * d, e, text: `${e.n}\n${Math.round(r[6])}° from north, ${ago(c - r[1])}`, label: `${Math.round(r[6])}°` }) } });
  }
  g.globalAlpha = 1;
  const cell = Math.max(60, 28 / M.k), spots = new Map;
  for (const { e, o, t } of shown) {
    if (S.pick && S.pick !== e) continue;
    const own = o.filter(r => r[7] != null);
    if (own.length) {
      g.strokeStyle = css("--says"); g.globalAlpha = S.pick ? .9 : .4; g.lineWidth = S.pick ? 2 : 1; g.beginPath(); let l = null, p;
      for (const r of own) { p = at(r[7], r[8]); l && r[0] - l < 300 ? g.lineTo(...p) : g.moveTo(...p); l = r[1] } g.stroke();
      marks.push({ x: p[0], y: p[1], e, own: true, a: age(t), track: e.k === "aircraft" && c - own.at(-1)[1] < 60 ? heading(own, e) : null, text: `${e.n || e.i}\n${ONE[e.k]}, ${ago(c - t)}${fact(e, own.at(-1)) ? `\n${fact(e, own.at(-1))}` : ""}`, label: e.n || e.i });
    } else if (e.k !== "bearing") for (const r of o) {
      if (r[3] == null) continue;
      const k = `${Math.round(east(r[4]) / cell)},${Math.round(north(r[3]) / cell)}`; let q = spots.get(k); if (!q) spots.set(k, q = { a: 0, b: 0, n: 0, s: new Set, t: 0 });
      q.a += r[3]; q.b += r[4]; q.n++; q.s.add(e); q.t = Math.max(q.t, Math.min(r[1], c));
    }
  }
  g.globalAlpha = 1;
  const big = Math.max(1, ...[...spots.values()].map(q => q.s.size));
  for (const q of [...spots.values()].sort((a, b) => b.s.size - a.s.size)) {
    const [x, y] = at(q.a / q.n, q.b / q.n); dot(g, x, y, 4 + 8 * Math.sqrt(q.s.size / big), "--heard", age(q.t));
    marks.push({ x, y, e: q.s.size === 1 ? [...q.s][0] : null, text: `${q.s.size} thing${q.s.size > 1 ? "s" : ""} heard from here\n${[...q.s].slice(0, 7).map(e => e.n || e.i).join("\n")}${q.s.size > 7 ? "\n…" : ""}` });
  }
  if (s) { const [x, y] = at(s[1], s[2]); g.beginPath(); g.arc(x, y, 6, 0, 7); g.lineWidth = 5; g.strokeStyle = css("--card"); g.stroke(); g.lineWidth = 2.5; g.strokeStyle = css("--ink"); g.stroke(); marks.push({ x, y, text: "The sled", label: "Sled", ink: true }) }
  for (const m of marks) if (m.own) m.track == null ? dot(g, m.x, m.y, 4.5, "--says", m.a) : arrow(g, m.x, m.y, m.track, m.a);
  /* names, as long as they do not cover each other */
  const used = marks.filter(m => m.label).map(m => [m.x - 7, m.y - 7, m.x + 7, m.y + 7]); g.textAlign = "left";
  for (const m of marks.filter(m => m.label).sort((a, b) => !!b.ink - !!a.ink)) {
    const tw = g.measureText(m.label).width, box = [m.x + 9, m.y - 7, m.x + 13 + tw, m.y + 8];
    if (used.some(u => u[0] < box[2] && u[2] > box[0] && u[1] < box[3] && u[3] > box[1]) || box[2] > w) continue;
    used.push(box); g.lineWidth = 3; g.strokeStyle = css("--card"); g.strokeText(m.label, m.x + 10, m.y + 4); g.fillStyle = css("--ink"); g.fillText(m.label, m.x + 10, m.y + 4);
  }
  g.fillStyle = css("--soft"); g.textAlign = "right"; g.fillText("north is up", w - 4, h - 4);
}
function heading(own, e) { const b = own.at(-1), a = own.findLast(r => metres(r[7], r[8], b[7], b[8]) > 100); return a ? Math.atan2((b[8] - a[8]) * Math.cos(b[7] * Math.PI / 180), b[7] - a[7]) : e.x.track != null ? e.x.track * Math.PI / 180 : null }
function dot(g, x, y, r, col, a) { g.beginPath(); g.arc(x, y, r + 2, 0, 7); g.fillStyle = css("--card"); g.fill(); g.globalAlpha = a; g.beginPath(); g.arc(x, y, r, 0, 7); g.fillStyle = css(col); g.fill(); g.globalAlpha = 1 }
function arrow(g, x, y, a, al) { g.save(); g.translate(x, y); g.rotate(a); g.beginPath(); g.moveTo(0, -9); g.lineTo(6, 7); g.lineTo(0, 3.5); g.lineTo(-6, 7); g.closePath(); g.lineWidth = 3; g.strokeStyle = css("--card"); g.stroke(); g.globalAlpha = al; g.fillStyle = css("--says"); g.fill(); g.restore() }
function zoom(f, x, y) {
  const cv = $("map"), w = cv.clientWidth, h = cv.clientHeight; if (M.lat == null) return; x ??= w / 2; y ??= h / 2; M.auto = false;
  const k = Math.min(5, Math.max(1e-4, M.k * f)), dx = (x - w / 2) * (1 / M.k - 1 / k), dy = -(y - h / 2) * (1 / M.k - 1 / k); shift(dx, dy); M.k = k; map();
}
function shift(dx, dy) { M.lon += dx / (111320 * Math.cos(M.lat * Math.PI / 180)); M.lat += dy / 110574 }
function mapEvents() {
  const cv = $("map"); let pan = null;
  const near = e => { let b = null, d = 20; for (const m of marks) { const q = Math.hypot(m.x - e.offsetX, m.y - e.offsetY); if (q < d) { d = q; b = m } } return b };
  cv.onpointerdown = e => { pan = [e.offsetX, e.offsetY, 0]; cv.setPointerCapture(e.pointerId) };
  cv.onpointermove = e => { if (pan && M.lat != null) { pan[2] += Math.hypot(e.offsetX - pan[0], e.offsetY - pan[1]); if (pan[2] > 4) { M.auto = false; shift(-(e.offsetX - pan[0]) / M.k, (e.offsetY - pan[1]) / M.k); map() } pan[0] = e.offsetX; pan[1] = e.offsetY; tip() } else tip(e, near(e)?.text) };
  cv.onpointerup = e => { const p = pan; pan = null; if (p && p[2] <= 4) { const m = near(e); m?.e ? pick(m.e) : S.pick && pick(null) } };
  cv.onpointercancel = () => pan = null; cv.onpointerleave = () => tip();
  cv.addEventListener("wheel", e => { e.preventDefault(); zoom(Math.exp(-e.deltaY * .0015), e.offsetX, e.offsetY) }, { passive: false });
  cv.onkeydown = e => { const s = 60 / M.k, f = { "+": () => zoom(1.4), "=": () => zoom(1.4), "-": () => zoom(1 / 1.4), ArrowLeft: () => shift(-s, 0), ArrowRight: () => shift(s, 0), ArrowUp: () => shift(0, s), ArrowDown: () => shift(0, -s) }[e.key]; if (f && M.lat != null) { e.preventDefault(); e.stopPropagation(); M.auto = false; f(); map() } };
  $("fit").onclick = () => { M.auto = M.force = true; map() }; $("in").onclick = () => zoom(1.5); $("out").onclick = () => zoom(1 / 1.5);
}

/* ---------------------------------------------------------------- spectrum */
const water = () => S.live ? WATER : Math.min(3600, WATER * Math.max(1, S.speed / 2));
const bandBox = {};
let ramp = null;
function colours() {                                          /* one hue, from the card's own colour to the strongest */
  const p = ["--low", "--mid", "--high"].map(n => { const c = css(n), q = c.length === 4 ? [...c.slice(1)].map(x => x + x) : c.slice(1).match(/../g); return q.map(x => parseInt(x, 16)) });
  ramp = Array.from({ length: 256 }, (_, i) => { const x = i / 255 * 2, a = p[Math.min(1, Math.floor(x))], b = p[Math.min(2, Math.floor(x) + 1)], f = x - Math.min(1, Math.floor(x)); return a.map((v, j) => v + (b[j] - v) * f) });
}
function bandsDraw() {
  S.redraw = false;
  const c = cursor(), W = water(), src = S.live ? S.lines : S.rec?.lines || {}, box = $("bands");
  const names = Object.keys(src).filter(b => src[b].some(l => l.t <= c && l.t > c - W)).sort((a, b) => ORDER.indexOf(a) - ORDER.indexOf(b));
  const sig = names.join(); if (S.big && !names.includes(S.big)) S.big = null;
  if (box.sig !== sig) {
    box.sig = sig;
    box.replaceChildren(...names.length ? names.map(b => {
      const d = el("div", null, "band"), t = el("div", null, "t"), cv = el("canvas"); t.append(el("b", (BANDS[b] || [b])[0]), el("span", "", "soft")); cv.setAttribute("aria-label", `Spectrum and waterfall: ${(BANDS[b] || [b])[0]}`);
      cv.onclick = () => { S.big = S.big === b ? null : b; bandsDraw() }; cv.onpointermove = e => bandTip(e, b); cv.onpointerleave = () => tip();
      d.append(t, cv); bandBox[b] = { d, cv, note: t.lastChild, off: document.createElement("canvas") }; return d;
    }) : [el("div", null, "empty")]);
  }
  if (!names.length) box.firstChild.textContent = S.live ? "No receiver sends samples at the moment." : S.rec ? "No spectrum was recorded at this time." : "Reading the log…";
  box.classList.toggle("one", !!S.big); $("bandnote").textContent = names.length ? `Newest on top, ${W >= 120 ? `${Math.round(W / 60)} min` : `${W} s`} high. dB below the receiver's full scale. Click one to enlarge it.` : "";
  for (const b of names) { bandBox[b].d.classList.toggle("big", S.big === b); if (!S.big || S.big === b) band(b, src[b], c, W) }
}
function band(b, lines, c, W) {
  const B = bandBox[b], [g, w, h] = size(B.cv); let i = lines.length - 1; while (i >= 0 && lines[i].t > c) i--;
  const l = lines[i]; if (!l || w < 20) return;
  const T = Math.max(34, Math.min(90, h * .3)), top = T + 16, H = Math.floor(h - top), stale = c - l.t > (S.live ? 3 : 8), left = 30, pw = w - left;
  B.note.textContent = `${mhz(l.mhz)} MHz${stale ? `, paused for ${Math.round(c - l.t)} s` : w > 330 ? `, ${(BANDS[b] || ["", b])[1]}` : ""}`;
  /* the scale follows the noise floor, slowly */
  const s = Array.from(l.h).sort((x, y) => x - y), floor = s[s.length >> 2], peak = Math.max(floor + 50, s.at(-1) + 4), k = B.lo == null || B.mhz !== l.mhz ? 1 : .1;
  B.mhz = l.mhz; B.lo = (B.lo ?? floor) + (floor - 6 - (B.lo ?? floor)) * k; B.hi = Math.max(B.lo + 50, (B.hi ?? peak) + (peak - (B.hi ?? peak)) * (peak > B.hi ? 1 : k * .3));
  const y = v => T - (Math.min(B.hi, Math.max(B.lo, v)) - B.lo) / (B.hi - B.lo) * (T - 4), x = n => left + (n + .5) / 512 * pw;
  g.fillStyle = css("--soft"); g.strokeStyle = css("--grid"); g.lineWidth = 1; g.textAlign = "right";
  for (const v of [B.lo + (B.hi - B.lo) * .08, B.hi - (B.hi - B.lo) * .12]) { const q = Math.round((v - 255) / 20) * 10, yy = y(255 + 2 * q); g.fillText(q, left - 4, Math.max(11, yy + 4)); g.beginPath(); g.moveTo(left, yy); g.lineTo(w, yy); g.stroke() }
  g.globalAlpha = stale ? .35 : 1;
  for (const [a, col, lw] of [[l.h, "--axis", 1], [l.a, "--says", 1.5]]) { g.strokeStyle = css(col); g.lineWidth = lw; g.beginPath(); for (let n = 0; n < 512; n++) n ? g.lineTo(x(n), y(a[n])) : g.moveTo(x(n), y(a[n])); g.stroke() }
  g.globalAlpha = 1;
  const f0 = l.mhz - l.rate / 2e6, f1 = l.mhz + l.rate / 2e6, fx = f => left + (f - f0) / (f1 - f0) * pw, st = [.02, .05, .1, .2, .5, 1, 2].find(q => q / (f1 - f0) * pw > 62) || 5;
  g.textAlign = "center"; g.fillStyle = css("--soft"); g.strokeStyle = css("--axis"); g.beginPath();
  for (let f = Math.ceil(f0 / st) * st; f < f1; f += st) { const q = fx(f); if (q > left + 20 && q < w - 20) { g.fillText(+f.toFixed(3), q, T + 13); g.moveTo(q, T); g.lineTo(q, T + 3) } } g.stroke();
  if (H > 4) {
    const o = B.off; if (o.height !== H) { o.width = 512; o.height = H } const q = o.getContext("2d"), im = q.createImageData(512, H), px = im.data, least = W / H * 1.1; if (!ramp) colours();
    const span = B.hi - B.lo, lut = new Uint8ClampedArray(1024); for (let v = 0; v < 256; v++) { const m = ramp[Math.max(0, Math.min(255, Math.round((v - B.lo - 4) / span * 255)))]; lut.set([m[0], m[1], m[2], 255], v * 4) }
    for (let r = 0, j = i; r < H; r++) {
      const t = c - r / H * W; while (j > 0 && lines[j - 1].t >= t) j--;
      let u = lines[j]; if (u.t < t || u.t - t > Math.max(u.hold, least) || u.mhz !== l.mhz) continue;
      for (let n = 0, p = r * 2048; n < 512; n++, p += 4) { const v = u.h[n] * 4; px[p] = lut[v]; px[p + 1] = lut[v + 1]; px[p + 2] = lut[v + 2]; px[p + 3] = 255 }
    }
    q.putImageData(im, 0, 0); g.imageSmoothingEnabled = false; g.drawImage(o, left, top, pw, H);
    g.fillStyle = css("--soft"); g.textAlign = "right"; for (const p of [.5, 1]) g.fillText(W * p >= 120 ? `${Math.round(W * p / 60)} m` : `${Math.round(W * p)} s`, left - 4, top + H * p - (p === 1 ? 2 : -4));
  }
  const pf = S.pick?.k === "aprs" && b === "aprs" ? l.mhz : S.pick?.f;
  if (pf > f0 && pf < f1) { const q = fx(pf); g.strokeStyle = css("--heard"); g.lineWidth = 1.5; g.setLineDash([4, 3]); g.beginPath(); g.moveTo(q, 0); g.lineTo(q, h); g.stroke(); g.setLineDash([]) }
  B.at = (px, py) => { if (px < left) return null; const n = Math.min(511, Math.floor((px - left) / pw * 512)), f = f0 + (n + .5) / 512 * (f1 - f0); let u = l, t = null; if (py > top) { t = c - (py - top) / H * W; u = lines.findLast(q => q.t <= t + 5 && q.t >= t - 5); if (!u) return `${f.toFixed(3)} MHz\n${hms(t)}, not listening` } return `${f.toFixed(3)} MHz\n${t ? `${hms(u.t)}\n` : `average ${((u.a[n] - 255) / 2).toFixed(0)} dB\n`}highest ${((u.h[n] - 255) / 2).toFixed(0)} dB` };
}
const bandTip = (e, b) => tip(e, bandBox[b].at?.(e.offsetX, e.offsetY));

/* ---------------------------------------------------------------- the strip: which kinds were heard when, and the cursor */
const LEFT = 92; let drag = null, laneAt = null;
function strip() {
  const o = S.over, cv = $("strip"), [g, w, h] = size(cv); if (!o) return;
  const live = S.live || S.t > o.t1, t1 = live ? Math.max(o.t1, wall()) : o.t1, t0 = live ? t1 - S.range : o.t0, W = w - LEFT - 6, x = t => LEFT + (t - t0) / (t1 - t0) * W, ks = Object.keys(KINDS).filter(k => o.lanes[k]), TOP = 16, FOOT = 16, L = Math.min(14, (h - TOP - FOOT) / Math.max(1, ks.length));
  if (!ramp) colours(); const n = o.lanes[ks[0]]?.length || 240, bw = (o.t1 - o.t0) / n;
  g.save(); g.beginPath(); g.rect(LEFT, 0, W + 6, h); g.clip();
  g.fillStyle = css("--axis"); for (const [a, b] of o.sessions) g.fillRect(x(a), TOP - 4, Math.max(2, x(live && b > o.t1 - 60 ? wall() : b) - x(a)), 2);
  ks.forEach((k, r) => { const v = o.lanes[k], top = Math.max(...v); v.forEach((q, i) => { if (!q) return; const m = ramp[Math.round(70 + 185 * q / top)]; g.fillStyle = `rgb(${m.map(Math.round)})`; g.fillRect(x(o.t0 + i * bw), TOP + r * L, Math.max(1, x(o.t0 + (i + 1) * bw) - x(o.t0 + i * bw) - (W / n > 4 ? 1 : 0)), L - 2) }) });
  for (const [a, , level] of o.alerts || []) { if (level === "info") continue; const q = x(a); g.fillStyle = css(level === "critical" ? "--critical" : "--warning"); g.beginPath(); g.moveTo(q - 5, 2); g.lineTo(q + 5, 2); g.lineTo(q, 11); g.fill() }
  g.restore();
  g.fillStyle = css("--ink"); g.textAlign = "right"; g.textBaseline = "middle"; g.font = "11px system-ui,sans-serif"; ks.forEach((k, r) => { if (L >= 8 || r % 2 === 0) g.fillText(KINDS[k], LEFT - 8, TOP + r * L + L / 2 - 1) }); g.textBaseline = "alphabetic";
  if (!ks.length) { g.textAlign = "center"; g.fillStyle = css("--soft"); g.fillText("Nothing was logged in this time.", LEFT + W / 2, h / 2) }
  const len = t1 - t0, st = [300, 600, 1800, 3600, 7200, 21600, 43200, 86400, 172800, 432000].find(s => W / (len / s) > 80) || 864000, tz = new Date(t1 * 1e3).getTimezoneOffset() * 60;
  g.textAlign = "center"; for (let t = Math.ceil((t0 - tz) / st) * st + tz; t < t1; t += st) { const q = x(t); g.fillStyle = css("--grid"); g.fillRect(q, TOP - 6, 1, h - FOOT - TOP + 8); if (q > LEFT + 14 && q < w - 24) { g.fillStyle = css("--soft"); g.fillText(st >= 86400 || !new Date(t * 1e3).getHours() && !new Date(t * 1e3).getMinutes() ? day(t) : hm(t), q, h - 3) } }
  const c = drag ?? cursor(), q = Math.min(w - 2, x(c)), a = Math.max(LEFT, x(c - S.span)); g.fillStyle = css("--says"); g.globalAlpha = .13; if (q > a) g.fillRect(a, TOP - 6, q - a, h - FOOT - TOP + 8); g.globalAlpha = 1; g.fillStyle = css("--ink"); if (q >= LEFT) { g.fillRect(q - 1, TOP - 8, 2, h - FOOT - TOP + 10); g.beginPath(); g.arc(q, TOP - 8, 4, 0, 7); g.fill() }
  cv.time = p => t0 + Math.min(1, Math.max(0, (p - LEFT) / W)) * len;
  cv.setAttribute("aria-valuenow", Math.round(100 * (c - t0) / len)); cv.setAttribute("aria-valuetext", `${day(c)}, ${hms(c)}`);
  laneAt = (p, py) => { const t = cv.time(p), k = ks[Math.floor((py - TOP) / L)], i = Math.floor((t - o.t0) / bw), al = py < TOP && (o.alerts || []).find(z => z[2] !== "info" && Math.abs(x(z[0]) - p) < 7); return p < LEFT ? null : al ? `${al[3]}\n${hms(al[0])}` : `${day(t)}, ${hms(t)}${k ? `\n${KINDS[k]}: ${o.lanes[k][i] || 0}` : ""}` };
}
function stripEvents() {
  const cv = $("strip"); let down = false;
  cv.onpointerdown = e => { if (!cv.time || e.offsetX < LEFT) return; down = true; cv.setPointerCapture(e.pointerId); drag = cv.time(e.offsetX); strip() };
  cv.onpointermove = e => { if (down) { drag = cv.time(e.offsetX); strip() } tip(e, laneAt?.(e.offsetX, e.offsetY)) };
  cv.onpointerup = () => { if (!down) return; down = false; const t = drag; drag = null; goTo(t) }; cv.onpointercancel = () => { down = false; drag = null }; cv.onpointerleave = () => tip();
  cv.onkeydown = e => { const s = { ArrowLeft: -1, ArrowRight: 1, PageUp: -10, PageDown: 10 }[e.key]; if (s) { e.preventDefault(); goTo(cursor() + s * S.range / 100) } };
  for (const [n, l] of [[3600, "1 h"], [21600, "6 h"], [86400, "1 day"], [604800, "7 days"], [2592000, "30 days"]]) { const b = el("button", l); b.setAttribute("aria-pressed", n === S.range); b.onclick = () => { S.range = n; for (const q of $("range").children) q.setAttribute("aria-pressed", q === b); overview(true) }; $("range").append(b) }
}

/* ---------------------------------------------------------------- the rest */
function tip(e, text) { const o = $("tip"); o.hidden = !text; if (!text) return; o.textContent = text; o.style.left = `${Math.min(innerWidth - o.offsetWidth - 8, e.clientX + 14)}px`; o.style.top = `${Math.min(innerHeight - o.offsetHeight - 8, e.clientY + 14)}px` }
const playPause = () => { if (S.live) { S.play = false; const t = wall(); goTo(t); S.play = false } else S.play = !S.play; render() };
$("live").onclick = goLive; $("play").onclick = playPause; $("back").onclick = () => { if (S.live) { S.speed = 1; $("speed").value = "1" } goTo(cursor() - 60) };      /* any faster, and it would be live again at once */
$("fwd").onclick = () => S.live ? null : S.t + 60 > wall() - 2 ? goLive() : goTo(S.t + 60);
$("speed").onchange = e => { S.speed = +e.target.value; if (!S.live) load(true); render() };
$("session").onchange = e => { if (e.target.value) { const t = +e.target.value, s = S.sessions.find(q => q[0] === t); S.range = [3600, 21600, 86400, 604800, 2592000].find(r => r >= Math.max(s[1] - t, 1800)) || 2592000;[...$("range").children].forEach((b, i) => b.setAttribute("aria-pressed", [3600, 21600, 86400, 604800, 2592000][i] === S.range)); goTo(t + 5); overview(true) } };
$("session").onpointerdown = sessions; $("session").onfocus = sessions;
$("span").onchange = e => { S.span = +e.target.value; load(true) };
$("q").oninput = e => { S.q = e.target.value; render() };
addEventListener("keydown", e => {
  if (/INPUT|SELECT|TEXTAREA/.test(e.target.tagName) || e.metaKey || e.ctrlKey || e.altKey) return;
  if (e.key === " " && e.target.tagName !== "BUTTON") { e.preventDefault(); playPause() } else if (e.key === "l") goLive(); else if (e.key === "Escape") S.big ? (S.big = null, bandsDraw()) : S.pick && pick(null);
});
matchMedia("(prefers-color-scheme:dark)").addEventListener("change", () => { ramp = null; render() });
build(); mapEvents(); stripEvents();
new ResizeObserver(() => { map(); bandsDraw(); strip() }).observe(document.querySelector("main"));
listen(); setTimeout(recent, 1200); load(true); overview(true); sessions(); requestAnimationFrame(frame);
