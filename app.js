"use strict";

const $ = (id) => document.getElementById(id);
const form = $("filters"), list = $("walks"), sortBox = $("sort");
const FIELDS = ["from", "day", "journey", "ticket", "length", "route", "difficulty", "area", "source", "q"];
// Special choices in the "from" list, besides single stations.
const LONDON = "london", TFL = "tfl";
const CITIES = ["BHM", "BRI", "CDF", "EDB", "EXD", "GLC", "GLQ", "LDS", "LIV", "MAN", "NCL", "NOT", "SHF", "YRK"];
const inLondon = (hub) => hub.startsWith("London ") || hub === "Moorgate";
const PAGE = 100, FEW_TRAINS = 16;
const DAY_NAMES = { "": "Saturday", sun: "Sunday", wd: "weekday" };
let limit = PAGE, sortChosen = false;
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

// Three-letter codes are single stations, whose times load when they're chosen.
const isStation = (from) => /^[A-Z]{3}$/.test(from);

// The starting points of a walk that fit the choice in the headline.
function hubsFor(w, from) {
  if (from === TFL) return [];
  if (from === LONDON) return w.hubs.filter((h) => inLondon(h.hub));
  if (isStation(from)) return w.local ? [w.local] : [];
  return w.hubs.filter((h) => !from || h.hub === from);
}

// True if the start is a TfL station, even if you'd come home another way.
const onTfl = (w) => Boolean(w.tfl) || w.start_code.startsWith("940");

function startsFrom(w, f) {
  if (f.from === TFL) return Boolean(w.tfl);
  if (isStation(f.from)) return journeys(w, f).length > 0;
  return !f.from || hubsFor(w, f.from).length > 0 || (f.from === LONDON && onTfl(w));
}

// Every timed trip to a walk on the chosen day, quickest first.
function journeys(w, f) {
  return hubsFor(w, f.from)
    .map((h) => (f.day ? { ...h, journey_mins: null, ...h[f.day] } : h))
    .filter((h) => h.journey_mins !== null)
    .sort((a, b) => a.journey_mins - b.journey_mins);
}

function matches(w, f) {
  if (!startsFrom(w, f)) return false;
  if (!w.runs.includes(f.day || "sat")) return false;
  if (f.journey && !(journeys(w, f)[0]?.journey_mins <= +f.journey)) return false;
  if (f.ticket && !hubsFor(w, f.from).some((h) => h.ticket_to)) return false;
  if (f.length) {
    const [min, max] = f.length.split("-").map(Number);
    if (w.distance_km < min || w.distance_km >= max) return false;
  }
  if (f.route && w.route_type !== f.route) return false;
  if (f.difficulty && (w.difficulty ?? "none") !== f.difficulty) return false;
  if (f.area && w.region !== f.area) return false;
  if (f.source && w.source !== f.source) return false;
  return plain(f.q).split(" ").every((word) => w.text.includes(word));
}

const SORTS = {
  title: (a, b) => a.title.localeCompare(b.title),
  quick: (a, b) => (a.trip?.journey_mins ?? 1e9) - (b.trip?.journey_mins ?? 1e9),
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

function effort(w) {
  if (w.difficulty) return `${w.difficulty}, about ${Math.round(w.ascent_m / 10) * 10} m climb`;
  return `${w.distance_km < 14 ? "Short" : w.distance_km <= 20 ? "Medium" : "Long"}, climb not known`;
}

function duration(mins) {
  const h = Math.floor(mins / 60), m = mins % 60;
  return [h && `${h} hr`, m && `${m} min`].filter(Boolean).join(" ");
}

function tflText(w) {
  const some = (lines) => andList(lines.length > 4 ? [...lines.slice(0, 3), "others"] : lines);
  const there = some(w.tfl.start), back = some(w.tfl.end);
  return there === back ? `<strong>TfL:</strong> ${there}` : `<strong>TfL:</strong> ${there}, then home on the ${back}`;
}

function tripText(w, day) {
  const t = w.trip;
  if (!t && w.tfl) return tflText(w);
  if (!t && onTfl(w)) return "Starts at a Tube station, but finishes off the TfL network";
  if (!t) return !w.hubs.length ? "" : `From ${andList(w.hubs.map((h) => shortHub(h.hub)))}`
    + (w.start_code.startsWith("9100") ? `. No usual ${DAY_NAMES[day]} morning train, so check first.` : "");
  if (t.here) return "";
  const often = Math.round(t.trains_per_hour);
  const rate = t.trains_per_hour < 0.75 ? "less than hourly" : often === 1 ? "hourly" : `${often} trains an hour`;
  const how = t.changes ? `${t.changes} ${t.changes === 1 ? "change" : "changes"}${t.crossed ? " and crossing London" : ""}` : "direct";
  const from = $("from").value;
  const others = (from === LONDON ? hubsFor(w, LONDON) : isStation(from) ? [] : w.hubs).filter((h) => h.hub !== t.hub && (day ? h[day] : h.journey_mins)).map((h) => shortHub(h.hub));
  return `<strong>${duration(t.journey_mins)} from ${esc(shortHub(t.hub))}</strong>, ${how}, ${rate}`
    + (others.length ? `<br>Also from ${andList(others)}` : "");
}

// Opens a new report on GitHub with the details of the walk already filled in.
const REPORTS = "https://github.com/malachybuck/railwalks/issues/new";
function reportUrl(w) {
  const body = `What's wrong?\n\n\n\nIf it's about a train time, which station and day did you choose?\n\n\n\n---\nWalk: ${w.title} (${w.id})\nLink: ${w.url}\nStations: ${w.start_station} to ${w.end_station}`;
  return `${REPORTS}?${new URLSearchParams({ title: `Problem with ${w.title}`, body })}`;
}

function row(w) {
  const day = $("day").value;
  const { here, back } = w.trip || {};
  const trains = here && back ? `<strong>Starts and finishes at ${esc(w.start_station)}</strong>`
    : here ? `<strong>Starts at ${esc(w.start_station)}</strong>, then train home from ${esc(w.end_station)}`
    : back ? `Train to ${esc(w.start_station)}, then walk back to ${esc(w.end_station)}`
    : w.route_type === "circular"
    ? `Train to and from ${esc(w.start_station)}`
    : `Train to ${esc(w.start_station)}, home from ${esc(w.end_station)}`;
  const trip = tripText(w, day);
  const few = w.few_trains.map((s) => [s.station, s[day || "sat"]]).filter(([, n]) => n < FEW_TRAINS);
  const ticket = w.route_type === "linear" && w.trip?.ticket_to;
  return `<li class="walk" data-id="${w.id}">
    <div><h2><a href="${esc(w.url)}">${esc(w.title)}</a></h2><p>${trains}</p>
      ${trip && `<p>${trip}</p>`}${ticket ? `<p class="ticket">One day return to ${esc(ticket)} should cover both</p>` : ""}
      ${few.map(([station, n]) => `<p class="few">Only about ${n} trains call at ${esc(station)} on a ${DAY_NAMES[day]}, counting both directions. Plan around them.</p>`).join("")}</div>
    <div class="path">${pathSvg(w)}<b>${w.distance_km} km</b></div>
    <div class="facts"><strong>${effort(w)}</strong>
      <span>${hours(w.est_hours)} walking</span><span>${esc(w.region || "")}</span>
      <span>On ${w.source === "Slow Ways" ? "Slow Ways" : "the Saturday Walkers Club site"}</span>
      <a class="report" href="${esc(reportUrl(w))}" aria-label="Report a problem with ${esc(w.title)}">Report a problem</a></div>
  </li>`;
}

function update() {
  // Train times and return tickets don't apply to TfL journeys.
  for (const name of ["journey", "ticket"]) form.elements[name].disabled = $("from").value === TFL;
  const f = state();
  shown = walks.filter((w) => matches(w, f));
  for (const w of shown) w.trip = journeys(w, f)[0];
  shown.sort(SORTS[sortBox.value]);
  $("count").textContent = shown.length === 1 ? "1 walk" : `${shown.length} walks`;
  const active = FIELDS.some((k) => f[k]);
  $("clear").hidden = !active;
  limit = PAGE;
  $("more").hidden = shown.length <= limit;
  list.innerHTML = shown.length ? shown.slice(0, limit).map(row).join("")
    : isStation(f.from) && !walks.some((w) => w.local) ? `<li class="empty">We don't have any walks within two hours of ${esc($("hub").value)} by train.</li>`
    : `<li class="empty">No walks match all of these filters. Try a longer train journey or a different length, or clear the filters to start again.</li>`;
  drawMap();

  const params = new URLSearchParams();
  for (const k of FIELDS) if (f[k]) params.set(k, f[k]);
  if (sortChosen) params.set("sort", sortBox.value);
  if (!$("map-panel").hidden) params.set("map", "1");
  const query = params.toString();
  history.replaceState(null, "", query ? `?${query}` : location.pathname);
}

function showMore() {
  list.insertAdjacentHTML("beforeend", shown.slice(limit, limit + PAGE).map(row).join(""));
  const next = list.children[limit];
  limit += PAGE;
  $("more").hidden = shown.length <= limit;
  next?.querySelector("a").focus({ preventScroll: true });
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

/* ---------- choosing where to start ---------- */

let places = [];        // everything you can choose: { value, name, group }
let options = [], current = 0, asked = 0;

function findPlaces(text) {
  const q = plain(text).trim();
  if (!q) return places.filter((p) => p.group);
  const score = (p) => {
    const name = plain(p.name).replace(/^london /, "");
    if (name.startsWith(q) || plain(p.name).startsWith(q)) return name === q ? 0 : 1;
    if (p.value.toLowerCase() === q) return 1;
    return ` ${name}`.includes(` ${q}`) ? 2 : 9;
  };
  return places.map((p) => [score(p), p]).filter(([n]) => n < 9)
    .sort((a, b) => a[0] - b[0] || Boolean(b[1].group) - Boolean(a[1].group) || b[1].trains - a[1].trains)
    .slice(0, 12).map(([, p]) => ({ ...p, group: null }));
}

function openPlaces(text) {
  options = findPlaces(text);
  current = 0;
  let group = null, html = text ? "" : `<li role="presentation">Type any station name, or choose one of these</li>`;
  options.forEach((p, i) => {
    if (p.group && p.group !== group && p.group !== "Everywhere") html += `<li role="presentation">${p.group}</li>`;
    group = p.group;
    html += `<li role="option" id="place-${i}" data-i="${i}">${esc(p.name)}</li>`;
  });
  $("hub-list").innerHTML = options.length ? html
    : `<li role="presentation">No railway station has that name. For the Tube or DLR, choose \u201cany Tube or TfL station\u201d.</li>`;
  $("hub-list").hidden = false;
  $("hub").setAttribute("aria-expanded", "true");
  markPlace(0);
}

function markPlace(i) {
  if (!options.length) return $("hub").removeAttribute("aria-activedescendant");
  current = (i + options.length) % options.length;
  for (const li of $("hub-list").querySelectorAll("[role=option]")) li.setAttribute("aria-selected", Number(li.dataset.i) === current);
  $("hub").setAttribute("aria-activedescendant", `place-${current}`);
  if (current) $(`place-${current}`).scrollIntoView({ block: "nearest" });
}

function closePlaces() {
  $("hub-list").hidden = true;
  $("hub").setAttribute("aria-expanded", "false");
  $("hub").removeAttribute("aria-activedescendant");
  $("hub").value = (places.find((p) => p.value === $("from").value) || places[0]).name;
}

// Attach the chosen station's train times to each walk.
async function loadTimes(place) {
  const res = await fetch(`data/from/${place.value}-times.json`);
  if (!res.ok) throw new Error(res.status);
  const data = await res.json();
  const day = (d) => d ? { journey_mins: d[0], trains_per_hour: d[1], changes: d[2] % 10, crossed: d[2] >= 10 } : null;
  return () => {
    for (const w of walks) {
      const start = w.start_code.slice(4), found = w.start_code.startsWith("9100") && data.to[start];
      if (!found) { w.local = null; continue; }
      const [sat, sun, wd] = found.map(day);
      const one = data.one[`${start}>${w.end_code.slice(4)}`];
      const here = found[0] && found[0][0] === 0, back = w.end_station === place.name;
      w.local = { hub: place.name, journey_mins: null, ...sat, sun, wd,
        here, back, ticket_to: w.region === "London" || here || back ? null : w.route_type === "circular" ? w.start_station
          : one === undefined ? null : one ? w.end_station : w.start_station };
    }
  };
}

async function choosePlace(value) {
  const place = places.find((p) => p.value === value) || places[0], ask = ++asked;
  let attach = () => { for (const w of walks) w.local = null; };
  if (isStation(place.value)) {
    $("count").textContent = "Loading train times";
    try {
      attach = await loadTimes(place);
    } catch {
      if (ask !== asked) return;
      closePlaces();
      update();
      $("count").textContent = `Train times from ${place.name} didn't load. Check your connection and try again.`;
      return;
    }
    if (ask !== asked) return;      // another station was chosen while this one loaded
  }
  attach();
  $("from").value = place.value;
  closePlaces();
  if (!sortChosen) sortBox.value = isStation(place.value) || inLondon(place.value) || place.value === LONDON ? "quick" : "title";
  update();
}

function setUpPlaces() {
  const box = $("hub"), menu = $("hub-list");
  box.addEventListener("focus", () => { box.select(); openPlaces(""); });
  box.addEventListener("click", () => { if (menu.hidden) { box.select(); openPlaces(""); } });
  box.addEventListener("input", (e) => { e.stopPropagation(); openPlaces(box.value); });
  box.addEventListener("blur", closePlaces);
  box.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      if (menu.hidden) openPlaces(""); else markPlace(current + (e.key === "ArrowDown" ? 1 : -1));
    } else if (e.key === "Enter") {
      e.preventDefault();
      if (!menu.hidden && options.length) choosePlace(options[current].value);
    } else if (e.key === "Escape" && !menu.hidden) {
      e.preventDefault();
      closePlaces();
    }
  });
  menu.addEventListener("mousedown", (e) => e.preventDefault());    // keep the box focused
  menu.addEventListener("click", (e) => {
    const li = e.target.closest("[role=option]");
    if (li) { choosePlace(options[Number(li.dataset.i)].value); box.blur(); }
  });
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
  fetch("data/info.json").then((r) => r.json()).then((info) => {
    const say = (d, how) => new Date(d).toLocaleDateString("en-GB", { timeZone: "UTC", ...how });
    const month = { month: "long", year: "numeric" };
    const a = say(info.times_from, month), b = say(info.times_to, month);
    $("period").textContent = `, ${a === b ? `in ${a}` : `from ${a} to ${b}`} (last updated ${say(info.updated, { day: "numeric", ...month })})`;
  }).catch(() => {});
  for (const w of walks) {
    w.text = plain([w.title, w.start_station, w.end_station, w.region, w.protected_area || "", ...w.landscape].join(" "));
  }
  const stations = await fetch("data/from/index.json").then((r) => r.ok ? r.json() : []).catch(() => []);
  const terminals = [...new Set(walks.flatMap((w) => w.hubs.map((h) => h.hub)))].filter(inLondon).sort();
  const isTerminal = (name) => terminals.some((t) => name === t || name.startsWith(`${t} International`));
  places = [
    { value: "", name: "anywhere", trains: 0, group: "Everywhere" },
    { value: LONDON, name: "any London station", trains: 0, group: "London" },
    { value: TFL, name: "any Tube or TfL station", trains: 0, group: "London" },
    ...terminals.map((name) => ({ value: name, name, trains: 1e9, group: "London" })),
    ...CITIES.map((c) => stations.find(([code]) => code === c)).filter(Boolean)
      .map(([value, name, trains]) => ({ value, name, trains, group: "Other cities" })),
    ...stations.filter(([code, name]) => !CITIES.includes(code) && !isTerminal(name)).map(([value, name, trains]) => ({ value, name, trains })),
  ];
  fill($("area"), [...new Set(walks.map((w) => w.region).filter(Boolean))].sort());
  fill($("source"), [...new Set(walks.map((w) => w.source))].sort());

  const params = new URLSearchParams(location.search);
  for (const k of FIELDS) {
    const el = form.querySelector(`[name="${k}"]`);
    if (!params.has(k) || k === "from") continue;
    el.value = params.get(k);
    if (el.selectedIndex === -1) el.value = "";   // an old or mistyped link
  }
  if (SORTS[params.get("sort")]) { sortBox.value = params.get("sort"); sortChosen = true; }
  showMap(params.has("map"));

  form.addEventListener("input", update);
  form.addEventListener("submit", (e) => { e.preventDefault(); list.focus(); });
  sortBox.addEventListener("change", () => { sortChosen = true; update(); });
  const box = form.querySelector(".filters"), toggle = $("more-filters");
  const openFilters = (open) => {
    box.classList.toggle("open", open);
    toggle.setAttribute("aria-expanded", open);
    toggle.textContent = open ? "Fewer filters" : "More filters";
  };
  toggle.addEventListener("click", () => openFilters(!box.classList.contains("open")));
  openFilters(["route", "difficulty", "area", "ticket", "source"].some((k) => params.get(k)));
  $("more").addEventListener("click", showMore);
  $("clear").addEventListener("click", () => { form.reset(); choosePlace(""); });
  $("map-toggle").addEventListener("click", () => { showMap($("map-panel").hidden); update(); });
  setUpPlaces();
  // Older links used the name of a city's station instead of its code.
  const from = params.get("from") || "";
  const chosen = places.find((p) => p.value === from) || places.find((p) => p.name === from || p.name === `Edinburgh` && from === "Edinburgh Waverley");
  await choosePlace(chosen ? chosen.value : "");
}

start();
if ("serviceWorker" in navigator && location.protocol === "https:") navigator.serviceWorker.register("sw.js");
