// The dashboard. It asks the server for one patrol and shows it; the server does the thinking.

import { dayName, memoryChart, when } from "./chart.js";
import { droneAt, gate, icon, moves, nightLight, picture, property, spotFor } from "./scene.js";

const $ = (id) => document.getElementById(id);
const SEVERITY = {
  high: '<path d="M9 1.2 17 16.4H1z" fill="var(--high)"/><path d="M9 6.4v4.6M9 13v1.2" stroke="#fff" stroke-width="1.9"/>',
  medium: '<rect x="1.8" y="1.8" width="14.4" height="14.4" rx="4" fill="var(--medium)"/><path d="M9 4.8v5M9 11.8V13" stroke="#fff" stroke-width="1.9"/>',
  low: '<circle cx="9" cy="9" r="7.8" fill="var(--low)"/><path d="M9 8.2V13M9 5v1.3" stroke="#3a2a00" stroke-width="1.9"/>',
};
const arrow = (path) => `<svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${path}"/></svg>`;
const EVENT = {
  entered: arrow("M2 8h8M7 5l3 3-3 3M10 2.5h3.5v11H10"),
  left: arrow("M6 8h8M11 5l3 3-3 3M6 2.5H2.5v11H6"),
  spotted: arrow("M1.5 8S4 3.8 8 3.8 14.5 8 14.5 8 12 12.2 8 12.2 1.5 8 1.5 8ZM8 6.2a1.8 1.8 0 1 0 0 3.6 1.8 1.8 0 0 0 0-3.6Z"),
};
const FIRST_FRAMES = 20;

let name; // the chosen patrol
let patrol; // everything the server knows about it
let cards; // history cards by id
let day = "all";
let frames = []; // the frames of the chosen day
let shown; // the frame in view
let chart;
let timer;

// --- small helpers ---------------------------------------------------------

/** Make an element. Text goes in as text, never as HTML. */
function make(tag, properties = {}, ...children) {
  const node = Object.assign(document.createElement(tag), properties);
  node.append(...children.filter((child) => child !== null));
  return node;
}

const badge = (severity) => `<svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true">${SEVERITY[severity]}</svg>`;
const clock = (text) => text.slice(11, 16);
const moment = (text) => `${dayName(when(text))}, ${clock(text)}`;
const inDay = (item) => day === "all" || item.time.startsWith(day);
const capital = (text) => text[0].toUpperCase() + text.slice(1);

function isNight(time) {
  const [start, end] = patrol.night;
  const now = clock(time);
  return start <= end ? start <= now && now < end : now >= start || now < end;
}

async function get(path, options) {
  const reply = await fetch(`api/patrols${path}`, options);
  if (!reply.ok) throw new Error(`The server answered ${reply.status}`);
  return reply.json();
}

const post = (path, body) =>
  get(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

function tip(node, text) {
  const show = () => {
    const box = node.getBoundingClientRect();
    $("tip").textContent = text;
    $("tip").hidden = false;
    const { width, height } = $("tip").getBoundingClientRect();
    const left = Math.min(Math.max(box.left + box.width / 2 - width / 2, 8), innerWidth - width - 8);
    $("tip").style.left = `${left}px`;
    $("tip").style.top = `${box.top > height + 12 ? box.top - height - 8 : box.bottom + 8}px`;
  };
  const hide = () => ($("tip").hidden = true);
  node.addEventListener("pointerenter", show);
  node.addEventListener("focus", show);
  node.addEventListener("pointerleave", hide);
  node.addEventListener("blur", hide);
}

function switcher(nav, choices, chosen, pick) {
  nav.replaceChildren(
    ...choices.map(([value, text]) => {
      const button = make("button", { type: "button", onclick: () => pick(value) }, text);
      button.setAttribute("aria-pressed", value === chosen);
      return button;
    }),
  );
}

// --- loading ---------------------------------------------------------------

async function openPatrol(chosen, patrols) {
  name = chosen;
  patrol = await get(`/${name}`);
  cards = new Map(patrol.cards.map((card) => [card.id, card]));
  if (patrols.length > 1)
    switcher($("patrols"), patrols.map((it) => [it.name, it.title]), name, (it) => openPatrol(it, patrols));
  $("place").textContent = patrol.property;
  $("about").textContent = patrol.about;
  $("camera-note").textContent = "Drawn from the frame's sentence";
  $("examples").replaceChildren(
    ...patrol.questions.map((text) => make("button", { type: "button", onclick: () => ask(text) }, text)),
  );
  drawMap();
  openFilters();
  openTries();
  openDay("all");
  $("status").hidden = true;
  $("page").hidden = false;
  drawChart();
  ask(patrol.questions[0]);
}

function openDay(chosen) {
  day = chosen;
  stop();
  const all = patrol.days.length === 2 ? "Both days" : "All days";
  if (patrol.days.length > 1) {
    const days = patrol.days.map((it) => [it, dayName(when(`${it}T00:00:00`))]);
    switcher($("days"), [["all", all], ...days], day, openDay);
  } else $("days").replaceChildren();
  frames = patrol.frames.filter(inDay);
  const alerts = patrol.alerts.filter(inDay);

  const summary = patrol.summaries[day];
  $("summary").textContent = summary.text;
  $("summary-source").textContent =
    summary.written_by === "index" ? "Summary written from the index" : `Summary written by ${summary.written_by} from the index`;
  const seen = new Set(frames.flatMap((frame) => frame.objects.map((object) => object.card_id)));
  const vehicles = [...seen].filter((id) => cards.get(id).kind === "vehicle").length;
  const numbers = { frames: frames.length, events: patrol.events.filter(inDay).length, vehicles, alerts: alerts.length };
  $("numbers").replaceChildren(
    ...Object.entries(numbers).map(([label, value]) =>
      make("div", {}, make("dt", { textContent: capital(label) }), make("dd", { textContent: value })),
    ),
  );

  $("scrubber").max = frames.length - 1;
  listAlerts(alerts);
  listEvents();
  findFrames();
  const first = alerts[0]?.frame_id;
  show(frames.find((frame) => frame.id === first) ?? frames[0]);
  if (!$("page").hidden) drawChart();
}

// --- replay ----------------------------------------------------------------

function show(frame) {
  shown = frame;
  const place = frames.indexOf(frame);
  $("scrubber").value = place;
  $("scrubber").setAttribute("aria-valuetext", `${moment(frame.time)}, ${frame.zone}`);
  $("moment").textContent = `${moment(frame.time)}`;
  $("picture").replaceChildren(view(frame));
  $("sentence").textContent = frame.description;
  const readings = {
    Place: capital(frame.zone),
    Time: frame.time.slice(11),
    Altitude: frame.altitude_m === null ? "Unknown" : `${Math.round(frame.altitude_m)} m`,
    Battery: frame.battery_pct === null ? "Unknown" : `${Math.floor(frame.battery_pct)}%`,
  };
  $("readings").replaceChildren(
    ...Object.entries(readings).map(([label, value]) =>
      make("div", {}, make("dt", { textContent: label }), make("dd", { textContent: value })),
    ),
  );
  $("steps").replaceChildren(...stepList(frame.steps, patrol.alerts.filter((alert) => alert.frame_id === frame.id)));
  moveMap(frame);
  chart?.moveTo(when(frame.time));
  const now = when(frame.time);
  for (const node of document.querySelectorAll("[data-time]"))
    node.classList.toggle("later", Number(node.dataset.time) > now);
  for (const node of document.querySelectorAll("[data-frames]"))
    node.setAttribute("aria-current", node.dataset.frames.split(" ").includes(String(frame.id)));
}

/** What the agent did with a frame: it sees, remembers and reports. */
function stepList(steps, alerts) {
  const titles = { sees: "Sees", remembers: "Remembers", reports: "Reports" };
  const empty = { sees: "No people or vehicles", remembers: "Nothing to look up", reports: "Nothing new to log" };
  return Object.entries(titles).map(([key, title]) => {
    const lines = steps[key].slice(0, 3).map((line) => make("dd", { textContent: line }));
    if (steps[key].length > 3) lines.push(make("dd", { className: "quiet" }, `and ${steps[key].length - 3} more`));
    if (key === "reports")
      lines.push(...alerts.map((it) => make("dd", { className: "warn", innerHTML: badge(it.severity) }, it.text)));
    if (!lines.length) lines.push(make("dd", { className: "quiet", textContent: empty[key] }));
    return make("div", {}, make("dt", { textContent: title }), ...lines);
  });
}

/** Open a frame from anywhere on the page, also when it belongs to another day. */
function jump(id) {
  stop();
  const frame = patrol.frames.find((it) => it.id === id);
  if (!frames.includes(frame)) openDay("all");
  show(frame);
  const top = document.querySelector(".replay").getBoundingClientRect().top;
  if (top < -40 || top > innerHeight * 0.6) document.querySelector(".replay").scrollIntoView({ behavior: "smooth", block: "start" });
}

/** The frame as a picture: real footage with its boxes, or a drawing of the sentence. */
function view(frame, known = cards) {
  const holder = document.createElement("template");
  holder.innerHTML = picture(frame, known, isNight(frame.time));
  return holder.content;
}

function play() {
  if (shown === frames.at(-1)) show(frames[0]);
  document.body.classList.add("playing");
  timer = setInterval(() => {
    const next = frames[frames.indexOf(shown) + 1];
    if (next) show(next);
    else stop();
  }, 1500);
  setPlayButton("Pause", "M5 3h4v12H5zM11 3h4v12h-4z");
}

function stop() {
  clearInterval(timer);
  timer = null;
  document.body.classList.remove("playing");
  setPlayButton("Play the patrol", "M6 2.5 16 9 6 15.5z");
}

function setPlayButton(label, shape) {
  $("play").setAttribute("aria-label", label);
  $("play").innerHTML = `<svg width="20" height="18" viewBox="0 0 20 18"><path d="${shape}" fill="currentColor"/></svg>`;
}

// --- map -------------------------------------------------------------------

function drawMap() {
  const { east, north } = patrol.area;
  $("map").setAttribute("viewBox", `${east[0]} ${-north[1]} ${east[1] - east[0]} ${north[1] - north[0]}`);
  const zones = patrol.zones.map(
    (zone) => `<rect class="zone" x="${zone.east[0]}" y="${-zone.north[1]}" rx="3"
      width="${zone.east[1] - zone.east[0]}" height="${zone.north[1] - zone.north[0]}"/>
      <text x="${zone.east[0] + 3}" y="${-zone.north[0] - 3}"></text>`,
  );
  const night = `<rect class="dark" x="${east[0]}" y="${-north[1]}" width="100%" height="100%"/>`;
  $("map").innerHTML = `<use href="#property"/>${night}${zones.join("")}<g id="map-gate"></g><polyline class="path"/>
    <rect class="footprint" rx="1.5"/><g id="map-objects"></g><g class="drone"></g>`;
  $("map").querySelectorAll("text").forEach((label, i) => (label.textContent = capital(patrol.zones[i].name)));
}

function moveMap(frame) {
  const now = when(frame.time);
  $("map").querySelectorAll(".zone").forEach((zone, i) => zone.classList.toggle("here", patrol.zones[i].name === frame.zone));
  $("map").classList.toggle("night", isNight(frame.time));
  const flight = patrol.path.filter((it) => when(it.time) <= now && when(it.time) > now - 5 * 60_000);
  $("map").querySelector(".path").setAttribute("points", flight.map((it) => `${it.east},${-it.north}`).join(" "));
  const alarms = patrol.alerts.filter((alert) => alert.frames.includes(frame.id)).map((alert) => alert.card_id);
  const inView = frame.objects.map((object) => {
    const card = cards.get(object.card_id);
    const spot = spotFor(card, object.zone, object.activity);
    const ring = alarms.includes(card.id) ? `<circle class="alarm" cx="${spot[0]}" cy="${-spot[1]}" r="8"/>` : "";
    return ring + icon(card, spot);
  });
  $("map-gate").innerHTML = gate(moves(frame));
  $("map-objects").innerHTML = `<g class="ghost">${remembered(frame).join("")}</g>${inView.join("")}`;
  const width = Math.max(1.8 * frame.altitude_m, 24);
  const box = { x: frame.east - width / 2, y: -frame.north - width * 0.28, width, height: width * 0.56 };
  for (const [side, value] of Object.entries(box)) $("map").querySelector(".footprint").setAttribute(side, value);
  $("map").querySelector(".drone").style.transform = `translate(${frame.east}px, ${-frame.north}px)`;
  $("map").querySelector(".drone").innerHTML = droneAt(frame.altitude_m);
}

/** Vehicles that are on site but not in view, drawn where they were last seen. */
function remembered(frame) {
  const inView = new Set(frame.objects.map((object) => object.card_id));
  const onSite = patrol.cards.filter(
    (card) =>
      card.kind === "vehicle" &&
      !inView.has(card.id) &&
      card.visits.some((visit) => visit.entered_at <= frame.time && !(visit.left_at <= frame.time)),
  );
  return onSite.map((card) => {
    const last = patrol.frames
      .filter((it) => it.time <= frame.time)
      .flatMap((it) => it.objects)
      .findLast((object) => object.card_id === card.id);
    return icon(card, spotFor(card, last.zone, last.activity));
  });
}

// --- alerts and log --------------------------------------------------------

function listAlerts(alerts) {
  $("marks").replaceChildren(
    ...alerts.map((alert) => {
      const place = frames.findIndex((frame) => frame.id === alert.frame_id);
      const mark = make("button", { type: "button", innerHTML: badge(alert.severity), onclick: () => jump(alert.frame_id) });
      mark.style.left = `${(place / Math.max(frames.length - 1, 1)) * 100}%`;
      mark.setAttribute("aria-label", alert.text);
      tip(mark, alert.text);
      return mark;
    }),
  );
  if (!alerts.length) return $("alerts").replaceChildren(make("p", { className: "none card" }, "No alerts on this day."));
  $("alerts").replaceChildren(...alerts.map(alertCard));
}

function alertCard(alert) {
  const card = make("button", { type: "button", className: "alert", onclick: () => jump(alert.frame_id) }, ...aboutAlert(alert));
  card.dataset.time = when(alert.time);
  card.dataset.frames = [alert.frame_id, ...alert.frames].join(" ");
  return card;
}

function aboutAlert(alert) {
  const title = make("h3", { innerHTML: badge(alert.severity) }, make("span", { textContent: alert.text }));
  const about = [capital(alert.severity), alert.rule, dayName(when(alert.time))].join(" · ");
  const details = { "Do next": alert.recommendation, Why: alert.reason, "From memory": alert.context };
  const list = Object.entries(details)
    .filter(([, text]) => text)
    .map(([label, text]) => make("div", {}, make("dt", { textContent: label }), make("dd", { textContent: text })));
  return [title, make("span", { className: "meta", textContent: about }), make("dl", {}, ...list)];
}

function listEvents() {
  const rows = [];
  let last;
  for (const event of patrol.events.filter(inDay)) {
    const today = dayName(when(event.time));
    if (today !== last) rows.push(make("li", { className: "day", textContent: today }));
    last = today;
    const button = make(
      "button",
      { type: "button", onclick: () => jump(event.frame_id), innerHTML: EVENT[event.kind] ?? EVENT.spotted },
      make("span", { textContent: event.text }),
    );
    button.dataset.time = when(event.time);
    button.dataset.frames = event.frame_id;
    rows.push(make("li", {}, button));
  }
  $("log").replaceChildren(...rows);
}

// --- property memory -------------------------------------------------------

function drawChart() {
  const [first, last] = [when(frames[0].time), when(frames.at(-1).time)];
  const whole = last - first > 6 * 3_600_000; // show whole days, unless the video is short
  const midnight = (time) => Math.floor(time / 86_400_000) * 86_400_000;
  const from = whole ? midnight(first) : first - (last - first) * 0.03;
  const to = whole ? midnight(last) + 86_400_000 : last + (last - first) * 0.03;

  const rows = new Map(); // cards with the same name share a row
  for (const card of patrol.cards) {
    const bars = barsOf(card).filter((bar) => bar.from <= to && Math.max(bar.to, bar.until) >= from);
    if (!bars.length) continue;
    const label = card.label === "Person" ? "Other people" : card.label;
    if (!rows.has(label)) rows.set(label, { name: label, kind: card.kind, bars: [], marks: [] });
    rows.get(label).bars.push(...bars);
  }
  const drone = { name: "Drone in the air", kind: "drone", bars: flights().filter((it) => it.from <= to && it.to >= from), marks: [] };
  for (const alert of patrol.alerts.filter(inDay)) {
    const label = cards.get(alert.card_id)?.label;
    const row = rows.get(label === "Person" ? "Other people" : label) ?? drone;
    row.marks.push({ at: when(alert.time), icon: badge(alert.severity), text: alert.text, pick: () => jump(alert.frame_id) });
  }
  const order = ["vehicle", "person"];
  const sorted = [...rows.values()].sort((a, b) => order.indexOf(a.kind) - order.indexOf(b.kind) || (a.name === "Other people") - (b.name === "Other people"));
  const names = make("ul", {}, ...[...sorted, drone].map((row) => make("li", { textContent: row.name })));
  $("chart").replaceChildren(names);
  const width = Math.max($("chart").clientWidth - names.offsetWidth, 620);
  chart = memoryChart({ rows: [...sorted, drone], from, to, night: patrol.night, width, tip });
  $("chart").append(chart.chart);
  $("chart").scrollLeft = chart.moveTo(when(shown.time)) - 80;

  const changes = patrol.changes[day === "all" ? patrol.days.at(-1) : day];
  const titles = { new: "New", back: "Back again", still_here: "Still here", not_seen: "Not seen again" };
  const parts = Object.entries(titles).filter(([key]) => changes?.[key].length);
  $("changes").replaceChildren(
    ...(changes ? [make("span", { className: "quiet" }, `Vehicles compared with ${dayName(when(`${changes.before}T00:00:00`))}`)] : []),
    ...parts.map(([key, label]) =>
      make("span", {}, make("b", { textContent: `${label}: ` }), changes[key].map((id) => cards.get(id).label).join(", ")),
    ),
  );
}

/** A vehicle has one bar per visit. A person has one bar from the first to the last sighting. */
function barsOf(card) {
  const frameAt = (time) => patrol.frames.find((frame) => frame.time >= time && frame.objects.some((it) => it.card_id === card.id));
  const visits = card.kind === "person" ? [] : card.visits;
  const stays = visits.length ? visits : [{ entered_at: card.first_seen, left_at: card.last_seen, entry_seen: true }];
  return stays.map((visit) => {
    const to = visit.left_at ?? card.last_seen;
    const start = `${visit.entry_seen ? "" : "already here at "}${moment(visit.entered_at)}`;
    const end = visit.left_at ? (to === visit.entered_at ? "" : ` to ${clock(to)}`) : `, still on site when last seen ${moment(to)}`;
    return {
      from: when(visit.entered_at),
      to: when(to),
      until: visit.left_at ? 0 : when(patrol.frames.at(-1).time),
      text: `${card.label}\n${capital(start)}${end}`,
      pick: () => jump(frameAt(visit.entered_at).id),
    };
  });
}

/** The drone is in the air while readings keep coming. */
function flights() {
  const found = [];
  for (const { time } of patrol.path) {
    const now = when(time);
    if (found.length && now - found.at(-1).to < 60_000) found.at(-1).to = now;
    else found.push({ from: now, to: now, plain: true });
  }
  return found.map((flight) => {
    const [start, end] = [flight.from, flight.to].map((it) => new Date(it).toISOString().slice(11, 16));
    const frame = patrol.frames.find((it) => when(it.time) >= flight.from);
    return { ...flight, text: `Flight on ${dayName(flight.from)}\n${start} to ${end}`, pick: () => jump(frame.id) };
  });
}

// --- questions -------------------------------------------------------------

async function ask(text) {
  $("ask").elements.question.value = text;
  $("answer").classList.add("waiting");
  if (!$("answer").childElementCount) $("answer").replaceChildren(make("p", { className: "text" }, "Looking through the frames…"));
  try {
    const answer = await post(`/${name}/ask`, { text });
    const source =
      answer.written_by === "index"
        ? `Read straight from the index${answer.query ? `: ${answer.query}` : ""}`
        : `Written by ${answer.written_by} from the frames below`;
    const evidence = answer.frames.map((id) => patrol.frames.find((frame) => frame.id === id));
    $("answer").replaceChildren(
      make("h3", { textContent: text }),
      make("p", { className: "text", textContent: answer.text }),
      make("div", { className: "evidence" }, ...evidence.slice(0, 8).map((frame) => frameCard(frame, false))),
      make("p", { className: "quiet", textContent: source }),
    );
  } catch {
    $("answer").replaceChildren(make("p", { className: "text" }, "The question did not reach the server. Please try again."));
  }
  $("answer").classList.remove("waiting");
}

// --- a visitor's own frames --------------------------------------------------

let tries = []; // everything shown so far, because the server keeps nothing

function openTries() {
  const zones = patrol.zones.map((zone) => make("option", { value: zone.name, textContent: capital(zone.name) }));
  $("try").elements.zone.replaceChildren(...zones);
  $("tries").replaceChildren(
    ...patrol.tries.map(([time, zone, text]) =>
      make("button", { type: "button", onclick: () => tryFrame({ time, zone, text }) }, `${time} ${text}`),
    ),
  );
  document.querySelector(".try").hidden = !patrol.tries.length;
  forgetTries();
}

function forgetTries() {
  tries = [];
  $("tried").replaceChildren();
  $("forget").hidden = true;
}

async function tryFrame(frame) {
  for (const [field, value] of Object.entries(frame)) $("try").elements[field].value = value;
  tries.push(frame);
  const result = await post(`/${name}/try`, tries.slice(-20));
  const known = new Map(result.cards.map((card) => [card.id, card]));
  const alerts = result.alerts.map((alert) => {
    const box = make("div", { className: "alert" }, ...aboutAlert(alert));
    box.setAttribute("aria-current", "true");
    return box;
  });
  const title = make("h3", { textContent: frame.text }, make("small", { textContent: `${moment(result.frame.time)} · ${frame.zone}` }));
  const story = make("div", {}, title, make("dl", { className: "steps" }, ...stepList(result.frame.steps, [])), ...alerts);
  $("tried").prepend(make("li", {}, make("span", { className: "shot" }, view(result.frame, known)), story));
  $("forget").hidden = false;
}

// --- frame index -----------------------------------------------------------

function openFilters() {
  const types = [...new Set(patrol.cards.map((card) => card.type))];
  const vehicles = types.filter((type) => type !== "person");
  const option = (value, text) => make("option", { value, textContent: text });
  const { object, zone } = $("search").elements;
  object.replaceChildren(
    option("", "Any object"),
    ...(types.includes("person") ? [option("person", "People")] : []),
    option("vehicle", "All vehicles"),
    ...vehicles.map((type) => option(type, `${capital(type)}s`)),
  );
  zone.replaceChildren(option("", "Any place"), ...patrol.zones.map((it) => option(it.name, capital(it.name))));
  $("search").reset();
}

let latest = 0;
async function findFrames() {
  const { text, object, zone } = $("search").elements;
  const filters = { text: text.value.trim(), object: object.value, zone: zone.value, day: day === "all" ? "" : day };
  const turn = ++latest;
  const ids = await get(`/${name}/frames?${new URLSearchParams(filters)}`);
  if (turn !== latest) return; // a newer search is on its way
  const found = ids.map((id) => patrol.frames.find((frame) => frame.id === id));
  $("found").textContent = filters.text ? `${found.length} closest frames, best first` : `${found.length} of ${patrol.frames.length} frames`;
  $("frames").replaceChildren(...found.slice(0, FIRST_FRAMES).map((frame) => frameCard(frame, true)));
  if (!found.length) $("frames").append(make("p", { className: "none" }, "No frames fit these filters."));
  $("more").hidden = found.length <= FIRST_FRAMES;
  $("more").textContent = `Show all ${found.length} frames`;
  $("more").onclick = () => {
    $("frames").append(...found.slice(FIRST_FRAMES).map((frame) => frameCard(frame, true)));
    $("more").hidden = true;
  };
}

function frameCard(frame, full) {
  const alert = patrol.alerts.find((it) => it.frames.includes(frame.id));
  const shot = make("span", { className: "shot" }, view(frame));
  if (alert) shot.append(make("span", { className: "flag", innerHTML: badge(alert.severity) }));
  const card = make(
    "button",
    { type: "button", className: "frame", onclick: () => jump(frame.id) },
    shot,
    make("small", { textContent: full ? `${moment(frame.time)} · ${frame.zone}` : moment(frame.time) }),
    full ? make("span", { className: "says", textContent: frame.description }) : null,
  );
  card.setAttribute("aria-label", `${moment(frame.time)}, ${frame.zone}: ${frame.description}${alert ? `. Alert: ${alert.text}` : ""}`);
  card.dataset.frames = frame.id;
  return card;
}

// --- start -----------------------------------------------------------------

$("shared").innerHTML = `<g id="property">${property}</g>${nightLight}`;
$("play").addEventListener("click", () => (timer ? stop() : play()));
$("scrubber").addEventListener("input", (event) => {
  stop();
  show(frames[event.target.value]);
});
$("ask").addEventListener("submit", (event) => {
  event.preventDefault();
  ask(event.target.elements.question.value.trim());
});
$("try").addEventListener("submit", (event) => {
  event.preventDefault();
  tryFrame(Object.fromEntries(new FormData(event.target)));
});
$("forget").addEventListener("click", forgetTries);
$("search").addEventListener("submit", (event) => event.preventDefault());
let typing;
$("search").addEventListener("input", (event) => {
  clearTimeout(typing);
  typing = setTimeout(findFrames, event.target.type === "search" ? 300 : 0);
});
new ResizeObserver(() => !$("page").hidden && drawChart()).observe(document.querySelector(".memory"));

try {
  const patrols = await get("");
  await openPatrol(patrols[0].name, patrols);
} catch (error) {
  $("status").textContent = `The patrol could not be loaded. ${error.message}`;
}
