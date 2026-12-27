"use strict";

const $ = (id) => document.getElementById(id);
const form = $("filters"), list = $("walks"), sortBox = $("sort");
const FIELDS = ["from", "length", "route", "difficulty", "area", "q"];
const NO_HUB = "none";
let walks = [], shown = [], map = null, layer = null;

const esc = (s) => String(s).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const plain = (s) => s.toLowerCase().normalize("NFD").replace(/[^a-z0-9 ]+/g, "");
const shortHub = (h) => h.replace(/^London (?!Bridge)/, "");
const andList = (a) => a.length < 2 ? a.join("") : a.slice(0, -1).join(", ") + " or " + a.at(-1);

/* ---------- filtering ---------- */

function state() {
  const f = Object.fromEntries(new FormData(form));
  f.q = f.q.trim();
  return f;
}

function matches(w, f) {
  if (f.from === NO_HUB ? w.hubs.length : f.from && !w.hubs.some((h) => h.hub === f.from)) return false;
  if (f.length) {
    const [min, max] = f.length.split("-").map(Number);
    if (w.distance_km < min || w.distance_km >= max) return false;
  }
  if (f.route && w.route_type !== f.route) return false;
  if (f.difficulty && w.difficulty !== f.difficulty) return false;
  if (f.area && w.region !== f.area) return false;
  return plain(f.q).split(" ").every((word) => w.text.includes(word));
}

const SORTS = {
  title: (a, b) => a.title.localeCompare(b.title),
  short: (a, b) => a.distance_km - b.distance_km,
  long: (a, b) => b.distance_km - a.distance_km,
  flat: (a, b) => (a.ascent_m ?? 1e9) - (b.ascent_m ?? 1e9),
};

/* ---------- list ---------- */

// The walk drawn to scale: a line between two stations, or a loop back to one.
function pathSvg(w) {
  const len = Math.round(Math.min(w.distance_km, 40) * 7);
  if (w.route_type === "circular") {
    const width = Math.max(len / 2, 24);
    return `<svg width="${width + 8}" height="26" viewBox="0 0 ${width + 8} 26" aria-hidden="true">
      <rect x="6" y="3" width="${width - 2}" height="20" rx="10"/><circle cx="6" cy="13" r="4.5"/></svg>`;
  }
  return `<svg width="${len + 12}" height="26" viewBox="0 0 ${len + 12} 26" aria-hidden="true">
    <line x1="12" y1="13" x2="${len}" y2="13"/><circle cx="6" cy="13" r="4.5"/><circle cx="${len + 6}" cy="13" r="4.5"/></svg>`;
}

function hours(h) {
  const whole = Math.floor(h), half = h % 1 ? "½" : "";
  return `About ${whole || ""}${half} ${h <= 1 ? "hour" : "hours"}`;
}

function row(w) {
  const trains = w.route_type === "circular"
    ? `Train to and from ${esc(w.start_station)}`
    : `Train to ${esc(w.start_station)}, home from ${esc(w.end_station)}`;
  const hubs = w.hubs.length ? `From ${andList(w.hubs.map((h) => shortHub(h.hub)))}` : esc(w.region);
  return `<li class="walk" data-id="${w.id}">
    <div><h2><a href="${esc(w.url)}">${esc(w.title)}</a></h2><p>${trains}</p></div>
    <div class="path">${pathSvg(w)}<b>${w.distance_km} km</b></div>
    <div class="facts"><strong>${w.difficulty}${w.ascent_m === null ? "" : `, about ${Math.round(w.ascent_m / 10) * 10} m climb`}</strong>
      <span>${hours(w.est_hours)} walking</span><span>${hubs}</span></div>
  </li>`;
}

function update() {
  const f = state();
  shown = walks.filter((w) => matches(w, f)).sort(SORTS[sortBox.value]);
  $("count").textContent = shown.length === 1 ? "1 walk" : `${shown.length} walks`;
  const active = FIELDS.some((k) => f[k]);
  $("clear").hidden = !active;
  list.innerHTML = shown.length ? shown.map(row).join("")
    : `<li class="empty">No walks match all of these filters. Try a different length, or clear the filters to start again.</li>`;
  drawMap();

  const params = new URLSearchParams();
  for (const k of FIELDS) if (f[k]) params.set(k, f[k]);
  if (sortBox.value !== "title") params.set("sort", sortBox.value);
  if (!$("map-panel").hidden) params.set("map", "1");
  const query = params.toString();
  history.replaceState(null, "", query ? `?${query}` : location.pathname);
}

/* ---------- map ---------- */

function drawMap() {
  if (!map || $("map-panel").hidden) return;
  layer.clearLayers();
  const stations = new Map();
  const add = (w, end) => {
    const code = w[`${end}_code`];
    if (!stations.has(code)) stations.set(code, { name: w[`${end}_station`], at: [w[`${end}_lat`], w[`${end}_lon`]], walks: new Set() });
    stations.get(code).walks.add(w);
  };
  for (const w of shown) {
    add(w, "start");
    if (w.route_type === "circular") continue;
    add(w, "end");
    L.polyline([[w.start_lat, w.start_lon], [w.end_lat, w.end_lon]],
      { color: "#c4166f", weight: 2.5, dashArray: "7 5", interactive: false }).addTo(layer);
  }
  for (const s of stations.values()) {
    const items = [...s.walks].map((w) =>
      `<li><a href="${esc(w.url)}">${esc(w.title)}</a>, ${w.distance_km} km</li>`).join("");
    L.circleMarker(s.at, { radius: Math.min(5 + s.walks.size, 12), color: "#17332a", weight: 2.5, fillColor: "#fff", fillOpacity: 1 })
      .bindTooltip(esc(s.name))
      .bindPopup(`<strong>${esc(s.name)}</strong><ul class="pop">${items}</ul>`)
      .on("popupopen", () => highlight(s.walks)).on("popupclose", () => highlight([]))
      .addTo(layer);
  }
  if (stations.size) map.fitBounds([...stations.values()].map((s) => s.at), { padding: [30, 30], maxZoom: 12 });
}

function highlight(set) {
  const ids = new Set([...set].map((w) => w.id));
  let first = null;
  for (const li of list.children) {
    const on = ids.has(li.dataset.id);
    li.classList.toggle("on", on);
    if (on) first ??= li;
  }
  if (first && matchMedia("(min-width: 60.01rem)").matches) first.scrollIntoView({ block: "center" });
}

function showMap(open) {
  $("map-panel").hidden = !open;
  $("main").classList.toggle("mapped", open);
  $("map-toggle").textContent = open ? "Hide map" : "Show map";
  $("map-toggle").setAttribute("aria-expanded", open);
  if (open && !map) {
    map = L.map("map", { preferCanvas: true });
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 18, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    }).addTo(map);
    map.setView([51.3, -0.1], 8);
    layer = L.layerGroup().addTo(map);
  }
  if (open) map.invalidateSize();
}

/* ---------- start ---------- */

function fill(select, values, label = (v) => v) {
  for (const v of values) select.add(new Option(label(v), v));
}

async function start() {
  try {
    const res = await fetch("data/walks.json");
    if (!res.ok) throw new Error(res.status);
    walks = await res.json();
  } catch {
    $("count").textContent = "The walks didn't load. Check your connection and reload the page.";
    return;
  }
  for (const w of walks) {
    w.text = plain([w.title, w.start_station, w.end_station, w.region, w.protected_area || "", ...w.landscape].join(" "));
  }
  fill($("hub"), [...new Set(walks.flatMap((w) => w.hubs.map((h) => h.hub)))].sort());
  $("hub").add(new Option("the Tube or outside London", NO_HUB));
  fill($("area"), [...new Set(walks.map((w) => w.region))].sort());

  const params = new URLSearchParams(location.search);
  for (const k of FIELDS) {
    const el = form.querySelector(`[name="${k}"]`);
    if (!params.has(k)) continue;
    el.value = params.get(k);
    if (el.selectedIndex === -1) el.value = "";   // an old or mistyped link
  }
  if (SORTS[params.get("sort")]) sortBox.value = params.get("sort");
  showMap(params.has("map"));

  form.addEventListener("input", update);
  form.addEventListener("submit", (e) => { e.preventDefault(); list.focus(); });
  sortBox.addEventListener("change", update);
  $("clear").addEventListener("click", () => { form.reset(); update(); $("hub").focus(); });
  $("map-toggle").addEventListener("click", () => { showMap($("map-panel").hidden); update(); });
  update();
}

start();
if ("serviceWorker" in navigator && location.protocol === "https:") navigator.serviceWorker.register("sw.js");
