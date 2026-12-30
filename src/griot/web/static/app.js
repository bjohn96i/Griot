"use strict";
// Griot web: draws what the vault says. Never calls Claude. Every string from
// the vault goes in through textContent, never innerHTML.

const SVGNS = "http://www.w3.org/2000/svg";
const POLL_MS = 4000;
const LABEL_MAX = 18;
const RING_FRACTIONS = [0.36, 0.52, 0.68, 0.82, 0.95];

let data = null;
let selected = null;
let prev = null;          // id -> {state, steps_done}, for rewards
let soundOn = localGet("griot-sound") === "1";
let audio = null;

// ---------- small helpers ----------

function localGet(k) { try { return localStorage.getItem(k); } catch { return null; } }
function localSet(k, v) { try { localStorage.setItem(k, v); } catch { /* private mode */ } }

function el(tag, attrs = {}, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") n.className = v;
    else if (k === "text") n.textContent = v;
    else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
    else if (v !== null && v !== undefined && v !== false) n.setAttribute(k, v);
  }
  for (const c of kids.flat()) if (c) n.append(c);
  return n;
}
function svg(tag, attrs = {}) {
  const n = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
  return n;
}
const short = (s, n = LABEL_MAX) => (s && s.length > n ? s.slice(0, n - 1) + "…" : s || "");
const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(`--${name}`).trim();

async function api(path, body) {
  const opts = body === undefined ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Griot": "1" },
    body: JSON.stringify(body),
  };
  const r = await fetch(path, opts);
  const out = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(out.error || r.statusText);
  return out;
}

function toast(text) {
  const t = document.getElementById("toast");
  t.textContent = text;
  t.hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { t.hidden = true; }, 3200);
}

// ---------- sound: synthesized sonar pings, off by default ----------

function ping(kind) {
  if (!soundOn) return;
  audio = audio || new (window.AudioContext || window.webkitAudioContext)();
  const plan = { single: [880], double: [880, 1046], rising: [660, 880, 1175], soft: [523] }[kind] || [880];
  plan.forEach((f, i) => {
    const t = audio.currentTime + i * 0.14;
    const o = audio.createOscillator(), g = audio.createGain();
    o.type = "sine"; o.frequency.setValueAtTime(f, t);
    g.gain.setValueAtTime(0.0001, t);
    g.gain.exponentialRampToValueAtTime(kind === "soft" ? 0.05 : 0.12, t + 0.01);
    g.gain.exponentialRampToValueAtTime(0.0001, t + 0.6);
    o.connect(g).connect(audio.destination);
    o.start(t); o.stop(t + 0.65);
  });
}

// ---------- rewards: what got better since the last poll ----------

const TOAST = { step: "Step done", unblock: "Unblocked", finish: "Finished", settle: "Set down" };
const PING = { step: "single", unblock: "double", finish: "rising", settle: "soft" };

function detectRewards(points) {
  const now = Object.fromEntries(points.map((p) => [p.id, p]));
  const found = [];
  if (prev) {
    for (const [id, was] of Object.entries(prev)) {
      const p = now[id];
      if (!p) { found.push({ kind: "finish", id, title: was.title, x: was.x, y: was.y }); continue; }
      if (p.steps_done > was.steps_done) found.push({ kind: "step", id, title: p.title, x: p.x, y: p.y });
      else if (was.state === "Waiting" && p.state === "Moving") found.push({ kind: "unblock", id, title: p.title, x: p.x, y: p.y });
      else if (was.state !== "Parked" && p.state === "Parked") found.push({ kind: "settle", id, title: p.title, x: p.x, y: p.y });
    }
  }
  prev = Object.fromEntries(points.map((p) => [p.id, p]));
  return found;
}

function playReward(r) {
  toast(`${TOAST[r.kind]} · ${short(r.title, 40)}`);
  ping(PING[r.kind]);
  const map = document.getElementById("map");
  const g = svg("g", { "pointer-events": "none" });
  const glow = css("accent_bright");
  if (r.kind === "step" || r.kind === "finish") {
    const path = svg("path", { d: `M${r.x} ${r.y} Q${r.x * 0.4} ${r.y * 0.1} 0 0`, fill: "none",
      stroke: glow, "stroke-width": 0.012, "stroke-linecap": "round", pathLength: 1,
      "stroke-dasharray": 1, "stroke-dashoffset": 1 });
    path.animate([{ strokeDashoffset: 1 }, { strokeDashoffset: 0, offset: 0.6 }, { strokeDashoffset: 0, opacity: 0 }],
      { duration: 1400, easing: "ease-out", fill: "forwards" });
    g.append(path);
  }
  const ring = svg("circle", { cx: r.kind === "step" || r.kind === "finish" ? 0 : r.x,
    cy: r.kind === "step" || r.kind === "finish" ? 0 : r.y, r: 0.05, fill: "none", stroke: glow, "stroke-width": 0.01 });
  ring.animate([{ r: 0.04, opacity: 0.9 }, { r: 0.28, opacity: 0 }], { duration: 1500, delay: 500, easing: "ease-out", fill: "forwards" });
  g.append(ring);
  map.append(g);
  setTimeout(() => g.remove(), 2200);
}

// ---------- map ----------

function drawMap() {
  const map = document.getElementById("map");
  map.replaceChildren();
  const muted = css("muted"), outline = css("outline"), accent = css("accent");
  const changed = css("changed"), core = css("reactor_core"), bright = css("accent_bright");

  data.rings.forEach((name, i) => {
    const r = RING_FRACTIONS[data.rings.length === RING_FRACTIONS.length ? i : (i === data.rings.length - 1 ? 4 : i)];
    map.append(svg("circle", { cx: 0, cy: 0, r, fill: "none", stroke: outline, "stroke-width": 0.004, "stroke-dasharray": "0.006 0.018" }));
    const t = svg("text", { x: 0, y: -r - 0.012, "text-anchor": "middle", fill: muted, opacity: 0.8,
      "font-size": Math.max(0.026, 9 * 2.16 / (map.getBoundingClientRect().width || 600)), "letter-spacing": 0.003 });
    t.textContent = short(name.replace(/\s*\(.*\)$/, "").toUpperCase(), 24);
    map.append(t);
  });

  // the core: brighter with every step done today; resets at midnight
  const lvl = Math.min(data.today_steps, 6);
  map.append(svg("circle", { cx: 0, cy: 0, r: 0.09 + lvl * 0.015, fill: bright, opacity: 0.06 + lvl * 0.015 }));
  map.append(svg("circle", { cx: 0, cy: 0, r: 0.055, fill: bright, opacity: 0.16 + lvl * 0.03 }));
  map.append(svg("circle", { cx: 0, cy: 0, r: 0.024, fill: core }));

  const pos = Object.fromEntries(data.points.map((p) => [p.id, p]));
  for (const e of data.edges) {
    const a = pos[e.from], b = pos[e.to];
    if (!a || !b) continue;
    map.append(svg("path", { d: `M${a.x} ${a.y} Q${(a.x + b.x) * 0.3} ${(a.y + b.y) * 0.3} ${b.x} ${b.y}`,
      fill: "none", stroke: muted, "stroke-width": 0.004, "stroke-dasharray": "0.012 0.012" }));
  }
  for (const p of data.points) {
    if (p.state === "Moving") map.append(svg("line", { x1: p.x, y1: p.y, x2: 0, y2: 0, stroke: accent, "stroke-width": 0.003, opacity: 0.14 }));
  }

  const labels = [];
  // parked first so live threads draw on top
  const order = { Parked: 0, Waiting: 1, Moving: 2 };
  const pts = [...data.points].sort((a, b) => (order[a.state] ?? 0) - (order[b.state] ?? 0));
  for (const p of pts) {
    const g = svg("g", { class: "pt", tabindex: 0, role: "button", "aria-label": `${p.title}, ${p.state}` });
    const isSel = p.id === selected;
    if (p.state === "Moving") {
      g.append(svg("circle", { cx: p.x, cy: p.y, r: 0.045, fill: accent, opacity: 0.12 }));
      g.append(svg("circle", { cx: p.x, cy: p.y, r: 0.024, fill: accent }));
    } else if (p.state === "Waiting") {
      g.append(svg("circle", { cx: p.x, cy: p.y, r: 0.02, fill: css("bg"), stroke: muted, "stroke-width": 0.005, "stroke-dasharray": "0.008 0.006" }));
    } else {
      g.append(svg("circle", { cx: p.x, cy: p.y, r: 0.011, fill: outline }));
    }
    if (isSel) g.append(svg("circle", { cx: p.x, cy: p.y, r: 0.04, fill: "none", stroke: core, "stroke-width": 0.007 }));
    else if (p.changed) g.append(svg("circle", { cx: p.x, cy: p.y, r: 0.038, fill: "none", stroke: changed, "stroke-width": 0.005 }));
    g.append(svg("circle", { class: "hit", cx: p.x, cy: p.y, r: 0.05, fill: "transparent" }));
    labels.push({ p, g, isSel });
    const pick = () => select(p.id);
    g.addEventListener("click", pick);
    g.addEventListener("keydown", (ev) => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); pick(); } });
    map.append(g);
  }
  placeLabels(map, labels, data.rings.map((_, i) => RING_FRACTIONS[data.rings.length === RING_FRACTIONS.length ? i : (i === data.rings.length - 1 ? 4 : i)]));
}

// Labels only where they fit: selected first, then changed, moving, waiting.
// A label that would overlap another, or a ring's title, is dropped; the point
// still shows and its name is one tap away. Font size is in screen pixels so it
// stays readable on a phone, which simply means fewer labels fit.
function placeLabels(map, labels, ringRadii) {
  const px = map.getBoundingClientRect().width || 600;
  const unit = 2.16 / px;                        // viewBox units per screen pixel
  const size = Math.max(0.03, 11 * unit);
  const charW = size * 0.6, h = size * 1.25;
  const taken = ringRadii.map((r) => ({ x0: -0.25, x1: 0.25, y0: -r - 0.012 - size, y1: -r + 0.004 }));
  const rank = ({ p, isSel }) => (isSel ? 0 : p.changed ? 1 : p.state === "Moving" ? 2 : p.state === "Waiting" ? 3 : 9);
  const budget = px < 600 ? 8 : 40;
  let placed = 0;
  for (const L of [...labels].sort((a, b) => rank(a) - rank(b))) {
    if (rank(L) === 9 || (placed >= budget && !L.isSel)) continue;
    const text = short(L.p.title);
    const w = text.length * charW;
    const x = Math.min(Math.max(L.p.x, -1.06 + w / 2), 1.06 - w / 2);
    const y = L.p.y + 0.04 + size;
    const box = { x0: x - w / 2, x1: x + w / 2, y0: y - size, y1: y - size + h };
    if (!L.isSel && taken.some((b) => box.x0 < b.x1 && box.x1 > b.x0 && box.y0 < b.y1 && box.y1 > b.y0)) continue;
    taken.push(box);
    placed++;
    const t = svg("text", { x, y, "text-anchor": "middle", "font-size": size,
      fill: L.isSel ? css("reactor_core") : css("text") });
    t.textContent = text;
    L.g.append(t);
  }
}

// ---------- left column ----------

function biteCard(kind, t) {
  if (!t) return null;
  const mins = t.minutes ? ` · ${t.minutes} min` : "";
  return el("button", { class: `card ${kind === "Urgent" ? "urgent" : ""}`, onclick: () => select(t.id) },
    el("div", { class: "kicker", text: `${kind}${mins}` }),
    el("div", { class: "t", text: t.next || t.title }),
    t.next ? el("div", { class: "n", text: t.title }) : null);
}

function drawNeeds() {
  const n = data.needs;
  const bites = [biteCard("Urgent", n.urgent), biteCard("Interesting", n.interesting)].filter(Boolean);
  if (!bites.length) bites.push(el("div", { class: "muted small", text: "Nothing moving. Pick a parked thread to wake." }));
  document.getElementById("bites").replaceChildren(...bites);
  const owed = document.getElementById("owed");
  owed.replaceChildren(...n.owed.map((t) => el("button", { class: "card owe", onclick: () => select(t.id) },
    el("div", { class: "kicker", text: `${t.owed_to}${t.due ? " · due " + t.due : ""}` }),
    el("div", { class: "t", text: t.title }))));
  document.getElementById("owed-wrap").hidden = !n.owed.length;
  document.getElementById("changed").replaceChildren(...n.changed.map((t) =>
    el("button", { class: "item", onclick: () => select(t.id) }, el("span", { text: short(t.title, 46) }))));
  document.getElementById("changed-wrap").hidden = !n.changed.length;
  document.getElementById("calls").replaceChildren(...n.calls.map((c) => el("button", { class: "card", onclick: () => select(c.id) },
    el("div", { class: "kicker", text: short(c.title, 34) }),
    el("div", { class: "t", text: c.question }),
    c.suggest ? el("div", { class: "n", text: `Griot suggests: ${c.suggest}` }) : null)));
  document.getElementById("calls-wrap").hidden = !n.calls.length;

  const max = Math.max(1, ...data.week.map((d) => d.steps + d.finished.length));
  const today = data.now.slice(0, 10);
  document.getElementById("week").replaceChildren(...data.week.map((d) => {
    const h = Math.round(((d.steps + d.finished.length) / max) * 36);
    const day = new Date(d.day + "T12:00:00").toLocaleDateString(undefined, { weekday: "narrow" });
    return el("div", { class: d.day === today ? "now" : "", title: `${d.steps} steps, ${d.finished.length} finished` },
      el("b", { style: `height:${h}px` }), el("span", { text: day }));
  }));

  const dots = document.getElementById("today");
  dots.replaceChildren(...Array.from({ length: 6 }, (_, i) => el("i", { class: i < data.today_steps ? "on" : "" })));
  dots.title = `${data.today_steps} steps today`;
  document.getElementById("workspace").textContent = data.workspace;
}

// ---------- right column ----------

async function select(id) {
  selected = id;
  drawMap();
  const box = document.getElementById("detail");
  try {
    const [d] = await Promise.all([api(`/api/thread?id=${encodeURIComponent(id)}`), api("/api/open", { id })]);
    if (selected === id) drawDetail(d);
  } catch (e) {
    box.replaceChildren(el("div", { class: "muted", text: `Could not open: ${e.message}` }));
  }
  if (window.matchMedia("(max-width: 1100px)").matches) box.scrollIntoView({ behavior: "smooth", block: "start" });
}

function drawDetail(d) {
  const box = document.getElementById("detail");
  const kids = [];
  kids.push(el("div", { class: "title", text: d.title }));
  kids.push(el("div", { class: "chips" },
    el("span", { class: `chip state-${d.state}`, text: d.state }),
    d.project ? el("span", { class: "chip", text: d.project }) : null,
    d.waiting_on ? el("span", { class: "chip", text: `waiting on ${d.waiting_on}` }) : null,
    d.owed_to ? el("span", { class: "chip", text: `owed to ${d.owed_to}` }) : null,
    d.back_when && d.state === "Parked" ? el("span", { class: "chip", text: `back ${d.back_when}` }) : null));

  if (d.trail) {
    const items = d.trail.items.slice(-4);
    kids.push(el("div", { class: "resume" },
      el("div", { class: "label lume", text: `Where you left off${d.trail.when ? " · " + d.trail.when : ""}` }),
      el("ol", {}, ...items.map((i) => el("li", { text: i }))),
      d.trail.need ? el("div", { class: "small amber", text: `need: ${d.trail.need}` }) : null));
  }

  if (d.steps.length) {
    const nowIdx = d.steps.findIndex((s) => !s.done);
    kids.push(el("div", { class: "label", text: `Steps · ${d.steps_done}/${d.steps_total}` }));
    kids.push(el("div", { class: "steps" }, ...d.steps.map((s, i) =>
      el("button", { class: `step ${s.done ? "done" : i === nowIdx ? "now" : ""}`, "aria-pressed": s.done ? "true" : "false",
        onclick: () => toggleStep(d, i, !s.done) },
        el("span", { class: "box" }), el("span", { class: "nm", text: s.name })))));
  }

  if (d.next) {
    const est = d.minutes ? (d.target && d.target !== d.minutes ? `~${d.target} min (you guessed ${d.minutes})` : `~${d.minutes} min`) : "";
    kids.push(el("div", { class: "next" }, el("div", { class: "label", text: "Next" }),
      el("div", { text: d.next }), est ? el("b", { text: est }) : null));
  }

  for (const c of d.calls) {
    kids.push(el("div", { class: "call" }, el("div", { class: "label amber", text: "Your call" }),
      el("div", { text: c.question }),
      el("ul", {}, ...c.options.map((o) => el("li", { class: o === c.suggest ? "sug" : "", text: o + (o === c.suggest ? "  (suggested)" : "") })))));
  }

  const copy = el("button", { class: "primary", text: d.trail ? "Copy resume prompt" : "Copy title",
    onclick: async () => {
      const text = d.trail ? d.trail.prompt : d.title;
      try { await navigator.clipboard.writeText(text); toast("Copied. Paste it into Claude Code."); }
      catch { toast("Copy blocked by the browser"); }
    } });
  const open = el("a", { class: "secondary", href: d.obsidian, text: "Open in Obsidian", style: "text-align:center;text-decoration:none;color:inherit" });
  const parkBtn = d.state === "Parked"
    ? el("button", { class: "secondary", text: "Wake it", onclick: () => act("/api/resume", { id: d.id }, "Back on the map") })
    : el("button", { class: "secondary", text: "Park or kill", onclick: () => openSheet(d) });
  kids.push(el("div", { class: "row", style: "margin-top:auto" }, copy, open));
  kids.push(el("div", { class: "row" }, parkBtn, el("span")));
  box.replaceChildren(...kids);
}

async function toggleStep(d, index, done) {
  try {
    await api("/api/step", { id: d.id, index, done });
    await refresh();          // the poll diff fires the reward
    if (selected === d.id) drawDetail(await api(`/api/thread?id=${encodeURIComponent(d.id)}`));
  } catch (e) { toast(`Could not save: ${e.message}`); }
}

async function act(path, body, msg) {
  try { await api(path, body); toast(msg); await refresh(); if (selected) select(selected); }
  catch (e) { toast(`Could not save: ${e.message}`); }
}

// ---------- park sheet ----------

let sheetFor = null;
let sheetValue = null;

async function openSheet(d) {
  sheetFor = d; sheetValue = null;
  document.getElementById("sheet-title").textContent = d.title;
  document.getElementById("custom").value = "";
  document.getElementById("nextstep").value = d.next || "";
  const chips = document.getElementById("chips");
  chips.replaceChildren(el("span", { class: "muted small", text: "…" }));
  document.getElementById("sheet").hidden = false;
  try {
    const list = await api(`/api/chips?id=${encodeURIComponent(d.id)}`);
    chips.replaceChildren(...list.map((c) => el("button", { class: "chip", text: c.label, onclick: (ev) => {
      sheetValue = c.value;
      document.getElementById("custom").value = "";
      chips.querySelectorAll(".chip").forEach((x) => x.classList.remove("on"));
      ev.currentTarget.classList.add("on");
    } })));
  } catch { chips.replaceChildren(); }
}
function closeSheet() { document.getElementById("sheet").hidden = true; sheetFor = null; }
document.getElementById("sheet-close").addEventListener("click", closeSheet);
document.getElementById("sheet").addEventListener("click", (e) => { if (e.target.id === "sheet") closeSheet(); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && sheetFor) closeSheet(); });
document.getElementById("park-go").addEventListener("click", () => {
  const back = document.getElementById("custom").value.trim() || sheetValue;
  if (!back) { toast("Pick when it comes back"); return; }
  const d = sheetFor; closeSheet();
  act("/api/park", { id: d.id, back_when: back, next: document.getElementById("nextstep").value.trim() }, "Parked. Griot will bring it back.");
});
document.getElementById("kill-go").addEventListener("click", () => {
  const d = sheetFor; closeSheet();
  if (prev) delete prev[d.id];   // gone from the map because it was killed, not finished
  act("/api/kill", { id: d.id }, "Killed. That's a decision too.");
});

// ---------- loop ----------

async function refresh() {
  try {
    data = await api("/api/state");
  } catch (e) {
    toast(`Vault unreachable: ${e.message}`);
    return;
  }
  const rewards = detectRewards(data.points);
  drawMap();
  drawNeeds();
  rewards.forEach((r, i) => setTimeout(() => playReward(r), i * 500));
}

function tick() {
  document.getElementById("clock").textContent =
    new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

const soundBtn = document.getElementById("sound");
function drawSound() { soundBtn.textContent = soundOn ? "ping on" : "ping off"; soundBtn.setAttribute("aria-pressed", String(soundOn)); }
soundBtn.addEventListener("click", () => { soundOn = !soundOn; localSet("griot-sound", soundOn ? "1" : "0"); drawSound(); if (soundOn) ping("single"); });
drawSound();

tick(); setInterval(tick, 15000);
refresh().then(() => {
  const first = data && (data.needs.urgent || data.points[0]);
  if (first) select(first.id);
});
setInterval(() => { if (!document.hidden) refresh(); }, POLL_MS);
document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });

window.addEventListener("resize", () => { if (data) drawMap(); });
