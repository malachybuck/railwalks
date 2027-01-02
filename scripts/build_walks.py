"""
Step 5: turn the source lists into data/walks.json.

Works out each walk's stations from its title, matches them to the station
list, and adds our own difficulty and walking time. Walks whose stations can't
be settled go to data/review.csv, with the reason. To settle one by hand, add
its id and station codes to data/overrides.csv.

Run:  python scripts/build_walks.py
"""

import json
import math
import os
import re
import sys
from datetime import date
from pathlib import Path

import pandas as pd

from get_stations import clean_name

DATA = Path("data")
HUBS = {
    "CHX": "London Charing Cross", "CST": "London Cannon Street", "EUS": "London Euston",
    "FST": "London Fenchurch Street", "KGX": "London Kings Cross", "LBG": "London Bridge",
    "LST": "London Liverpool Street", "MOG": "Moorgate", "MYB": "London Marylebone",
    "PAD": "London Paddington", "STP": "London St Pancras", "VIC": "London Victoria",
    "WAT": "London Waterloo", "BFR": "London Blackfriars",
}   # CLJ, ECR and SRA (Clapham Junction, East Croydon, Stratford) are calling points, not terminals
CITIES = ["Birmingham New Street", "Bristol Temple Meads", "Cardiff Central", "Edinburgh Waverley",
          "Exeter St Davids", "Glasgow Central", "Glasgow Queen Street", "Leeds", "Liverpool Lime Street",
          "Manchester Piccadilly", "Newcastle", "Nottingham", "Sheffield", "York"]
DAYS = ["sat", "sun", "wd"]    # Saturday (the main one), Sunday, weekday
FEW_TRAINS = 16    # calls in a day, both directions together, below which we warn people
LONDON_LIMIT, CITY_LIMIT = 120, 90    # longest journey, in minutes, for a terminal the source doesn't list
AREAS = {"Edinburgh": "Scotland", "Denbighshire": "Wales", "Cardiff": "Wales", "Glamorgan": "Wales",
         "East Yorkshire": "East Riding"}
ABROAD = {"Algarve", "Northern France"}
HERITAGE = re.compile(r"(Railway|Tramway)\)$|^Corfe Castle$")   # not on the national network
# Slow Ways places whose station has a different name.
PLACES = {
    "Adwick le Street": ["Adwick"],
    "Barnetby le Wold": ["Barnetby"],
    "Barton-upon-Humber": ["Barton-on-Humber"],
    "Birmingham": ["Birmingham New Street"],
    "Burton upon Trent": ["Burton-on-Trent"],
    "Ince-in-Makerfield": ["Ince (Manchester)"],
    "Southampton": ["Southampton Central"],
    "Borehamwood": ["Elstree & Borehamwood"],
    "Burry Port": ["Pembrey & Burry Port"],
    "Camden Town": ["Camden Road"],
    "Croydon": ["East Croydon", "West Croydon"],
    "Currie": ["Curriehill"],
    "Dalton-in-Furness": ["Dalton"],
    "Didsbury": ["East Didsbury"],
    "Dinas Powis": ["Dinas Powys"],
    "Dulwich": ["East Dulwich", "West Dulwich", "North Dulwich"],
    "Eggborough": ["Whitley Bridge"],
    "Eton": ["Windsor & Eton Riverside", "Windsor & Eton Central"],
    "Euston": ["London Euston"],
    "Great Bedwyn": ["Bedwyn"],
    "Great Wyrley": ["Landywood"],
    "Hamstreet": ["Ham Street"],
    "High Bentham": ["Bentham"],
    "Hoyland": ["Elsecar"],
    "King's Cross & St Pancras": ["London Kings Cross"],
    "Kirton in Lindsey": ["Kirton Lindsey"],
    "Litherland": ["Seaforth & Litherland"],
    "Liverpool Street": ["London Liverpool Street"],
    "Llandrindod Wells": ["Llandrindod"],
    "Llanwrtyd Wells": ["Llanwrtyd"],
    "Lytham St Anne's": ["St Annes-on-the-Sea"],
    "Marske-by-the-Sea": ["Marske"],
    "Monument": ["London Cannon Street", "London Fenchurch Street"],
    "National Exhibition Centre (NEC)": ["Birmingham International"],
    "Newark-on-Trent": ["Newark North Gate", "Newark Castle"],
    "Old Kilpatrick": ["Kilpatrick"],
    "Oldbury (Sandwell)": ["Sandwell & Dudley"],
    "Paddington": ["London Paddington"],
    "Portslade-by-Sea": ["Portslade"],
    "Radcliffe-on-Trent": ["Radcliffe (Notts)"],
    "Richmond-upon-Thames": ["Richmond (London)"],
    "Royal Leamington Spa": ["Leamington Spa"],
    "Royal Tunbridge Wells": ["Tunbridge Wells"],
    "Saltburn-by-the-Sea": ["Saltburn"],
    "Shipton under Wychwood": ["Shipton"],
    "Southend-on-Sea": ["Southend Central", "Southend Victoria"],
    "Staines-upon-Thames": ["Staines"],
    "Stockton-on-Tees": ["Stockton"],
    "Sunbury-on-Thames": ["Sunbury"],
    "Tarbet": ["Arrochar & Tarbet"],
    "Victoria": ["London Victoria"],
    "Wainfleet All Saints": ["Wainfleet"],
    "Waterloo": ["London Waterloo"],
    "Wood Green": ["Alexandra Palace"],
}
UPLAND = {"Peak District", "Brecon Beacons", "Yorkshire Dales", "Lake District", "Cumbria", "Snowdonia",
          "Exmoor", "Dartmoor", "Dorset", "Isle of Wight", "Gower"}
TYPICAL_CLIMB = 16    # metres per km, used for walking time when the climb isn't known
KINDS = ["rail", "underground", "dlr", "tram"]    # best first; "metro" is mostly heritage lines
LANDSCAPE = {
    "coast": "coast", "beach": "coast", "white cliffs": "coast", "7 sisters": "coast",
    "jurassic coast": "coast", "sand dunes": "sand dunes", "estuary": "estuary",
    "ridge": "hills", "mountain": "mountains", "marilyn": "hills", "canal": "canal",
    "reservoir": "reservoir", "heath": "heath", "water meadows": "river", "river meadows": "river",
    "thames path": "river", "thames valley": "river", "wetland": "wetland",
    "chilterns": "Chilterns", "north downs": "North Downs", "surrey hills": "Surrey Hills",
    "weald": "Weald", "greensand hills": "Greensand Hills", "purbeck": "Purbeck",
    "cotswolds": "Cotswolds", "castle": "castle", "palace/castle": "castle", "castle/palace": "castle",
}


def km_apart(a, b):
    return math.hypot((a["lat"] - b["lat"]) * 111.2,
                      (a["lon"] - b["lon"]) * 111.2 * math.cos(math.radians(a["lat"])))


def norm(name):
    name = name.lower().replace("&", " and ").replace("'", "").replace("’", "")
    return " ".join(re.sub(r"[^a-z0-9]+", " ", name).split())


def parse_title(title):
    """Return (route_type, start names to try, end names to try)."""
    title = re.sub(r"\s+(Long|Short)$", "", title)
    from_place = re.search(r"\b(?:Circular|Circuit) from (.+)$", title)
    if from_place:
        place = from_place.group(1).split(" or ")
        return "circular", place, place
    loop = re.search(r"\s+(?:Grand )?(?:Circular|Figure of 8)\b", title)
    before = title[:loop.start()] if loop else title
    if loop and " to " not in before:
        place = [re.split(r" via ", before)[0]]
        return "circular", place, place
    m = re.match(r"(.+?) to (.+)$", title)
    if m:
        end = re.split(r" via |, ", m.group(2))[0]
        return "linear", m.group(1).split(" or "), re.split(r" or | and ", end)
    return None, [], []


class Stations:
    def __init__(self, df, trains=None):
        self.trains = trains or {}
        self.rows = [r for r in df.to_dict("records") if r["kind"] in KINDS and not HERITAGE.search(r["name"])]
        self.by_code = {c: r for r in self.rows for c in r["all_codes"].split()}
        for r in self.rows:
            r["keys"] = {norm(r["name"]), norm(r["base_name"])}

    def find(self, name):
        """Return (exact name matches, stations whose longer name starts with it)."""
        key = norm(name)
        exact = [r for r in self.rows if key in r["keys"]]
        return exact, [r for r in self.rows if r not in exact
                       and any(k.startswith(key + " ") for k in r["keys"])]


def one_per_place(rows):
    """Same name, close together (e.g. rail and Underground): keep the rail one."""
    out = []
    for r in sorted(rows, key=lambda r: KINDS.index(r["kind"])):
        if not any(r["base_name"] == o["base_name"] and km_apart(r, o) < 1 for o in out):
            out.append(r)
    return out


def region_centres(walks, stations):
    """Middle of each region, from station names that only exist once."""
    points = {}
    for w in walks:
        _, starts, _ = parse_title(w["title"])
        for name in starts[:1]:
            rows = one_per_place(stations.find(name)[0])
            if len(rows) == 1:
                points.setdefault(w["region"], []).append(rows[0])
    return {region: {"lat": pd.Series([p["lat"] for p in ps]).median(),
                     "lon": pd.Series([p["lon"] for p in ps]).median()}
            for region, ps in points.items()}


def match(names, centre, stations, loose=False):
    """Return (candidates, reason). One candidate means it's settled.
    loose=True also considers longer names when there's an exact match nearby."""
    reason = "no station called " + " or ".join(dict.fromkeys(names))
    for name in names:
        exact, longer = stations.find(name)
        rows = exact + longer
        in_reach = lambda rs: one_per_place([r for r in rs if centre is None or km_apart(r, centre) <= 90])
        near = in_reach(rows) if loose else in_reach(exact) or in_reach(longer)
        if near:
            return near, None
        if rows:
            reason = f"{name} only matches stations outside the region"
    return [], reason


def settle(walk, centre, stations):
    kind, starts, ends = parse_title(walk["title"])
    if not kind:
        return None, None, None, "no station named in the title"
    a, why = match(starts, centre, stations)
    if not a:
        return kind, None, None, why
    if kind == "circular":
        if len(a) > 1:
            return kind, None, None, "could be " + " / ".join(r["name"] for r in a)
        return kind, a[0], a[0], None
    b, why = match(ends, centre, stations)
    if not b:
        return kind, None, None, why
    limit = walk["distance_km"] + 1.5
    fits = lambda a, b: [(s, e) for s in a for e in b if 0.3 < km_apart(s, e) <= limit]
    pairs = fits(a, b) or fits(match(starts, centre, stations, True)[0], match(ends, centre, stations, True)[0])
    if len(pairs) == 1:
        return kind, *pairs[0], None
    if not pairs:
        return kind, None, None, "stations are further apart than the walk is long"
    return kind, None, None, "could be " + " / ".join(f"{s['name']} to {e['name']}" for s, e in pairs[:6])


def difficulty(km, ascent):
    """None when the climb isn't known: a short walk can still be a steep one."""
    if ascent is None:
        return None
    if km > 20 or ascent > 700:
        return "Challenging"
    return "Easy" if km < 14 else "Moderate"


def number(text):
    try:
        return float(text)
    except ValueError:
        return None


def load_swc(file="swc.csv"):
    """Saturday Walkers Club: day walks, or short and city walks."""
    df = pd.read_csv(DATA / "sources" / file, dtype=str, keep_default_na=False)
    walks = []
    for r in df.to_dict("records"):
        km, ascent, effort = number(r["distance_km"]), number(r["ascent_m"]), number(r["effort"])
        # 0 means "not given", and some of the list's climb figures are inflated: it has
        # 970 m for Amberley to Pulborough, where the walk's own page says 514 m.
        # So drop any figure too steep to believe for the area.
        limit = 60 if r["region"] in UPLAND else 33
        tags = [t.strip() for t in r["tags"].split(",") if t.strip()]
        parks = [t.replace(" NP", " National Park") for t in tags if re.search(r" (NP|National Park)$", t)]
        walks.append({
            "id": "swc-" + re.sub(r"[^a-z0-9]+", "-", r["code"].lower()).removeprefix("swc-"),
            "title": r["title"], "url": r["url"], "source": "Saturday Walkers Club", "region": r["region"],
            "distance_km": km, "ascent_m": int(ascent) if ascent and ascent <= km * limit else None,
            "source_difficulty": f"{int(effort)}/10" if effort else None,
            "protected_area": parks[0] if parks else None,
            "landscape": list(dict.fromkeys(LANDSCAPE[t.lower()] for t in tags if t.lower() in LANDSCAPE)),
            "hub_codes": [c for c in r["hub_codes"].split() if c in HUBS],
        })
        if "start_code" in r:
            # Stations already found from the walk's position. The list often leaves out
            # terminals for these, so work them out when it does.
            walks[-1]["stations"] = (r["start_code"], r["end_code"])
            # The club files city walks under the nearest hills, so use the station's county.
            walks[-1]["region"] = None if r["code"].startswith("city") else AREAS.get(r["region"], r["region"])
            walks[-1]["hub_codes"] = walks[-1]["hub_codes"] or None
    return [w for w in walks if w["region"] not in ABROAD]


def load_slowways():
    """Slow Ways: only routes that people have walked and reviewed, and only the best
    one where there are several between the same two places."""
    df = pd.read_csv(DATA / "sources/slowways.csv", keep_default_na=False, dtype={"code": str})
    df = df[(df["reviews"] > 0) & (df["better_option"] == 0) & (df["stars"] >= 3) & df["distance_km"].between(3, 45)]
    df = df.sort_values(["verified", "stars", "reviews"], ascending=False)
    df["pair"] = [" / ".join(sorted(p)) for p in zip(df["start"], df["end"])]
    df = df.drop_duplicates("pair").drop_duplicates("code").sort_values(["start", "end"])
    tidy = lambda p: re.sub(r" Stations?$", "", p)
    return [{"id": f"sw-{r['code']}", "title": f"{tidy(r['start'])} to {tidy(r['end'])}", "url": r["url"],
             "source": "Slow Ways", "region": None, "distance_km": r["distance_km"], "ascent_m": None,
             "source_difficulty": None, "protected_area": None, "landscape": [], "hub_codes": None,
             "ends": (tidy(r["start"]), tidy(r["end"]))} for r in df.to_dict("records")]


def main_station(s, stations):
    """The mainline station, where the Underground one next to it was matched."""
    plain = lambda x: norm(x["base_name"]).removeprefix("london ")
    if s["kind"] != "rail":
        for r in stations.rows:
            if r["kind"] == "rail" and plain(r) == plain(s) and km_apart(r, s) < 0.5:
                return r
    return s


def settle_places(walk, stations):
    """Match a Slow Ways route, which runs between places. Both stations have to fit
    the length of the route; if a town has several, use the busiest."""
    def options(place):
        places = PLACES.get(place, [place])
        rows = []
        for p in places + [re.sub(r"\s*\(.*?\)", "", places[0])]:
            exact, longer = stations.find(p)
            rows += [r for r in exact + longer if r["kind"] == "rail" and r not in rows]
        return rows
    a, b = (options(p) for p in walk["ends"])
    for place, rows in zip(walk["ends"], (a, b)):
        if not rows:
            return None, None, f"no station called {place}"
    limit = walk["distance_km"] + 2
    pairs = [(s, e) for s in a for e in b if 1 < km_apart(s, e) <= limit]
    if not pairs:
        return None, None, "no pair of stations fits the length of the route"
    # The right places are the ones whose names match exactly; then the busiest stations.
    full = {norm(x) for q in walk["ends"] for p in PLACES.get(q, [q]) for x in (p, re.sub(r"\s*\(.*?\)", "", p))}
    exactness = lambda p: sum(bool(x["keys"] & full) for x in p)
    top = max(pairs, key=lambda p: (exactness(p), min(stations.trains.get(x["code"], 0) for x in p)))
    main = lambda x, rows: max((r for r in rows if km_apart(r, x) < 5),
                               key=lambda r: stations.trains.get(r["code"], 0))
    start, end = main(top[0], a), main(top[1], b)
    return (start, end, None) if 1 < km_apart(start, end) <= limit else (*top, None)


def tfl_lines(stations):
    """The TfL lines at each of our stations, including a Tube station next door."""
    if not (DATA / "tfl.csv").exists():
        return {}
    plain = lambda n: norm(re.sub(r"\s*\(.*?\)", "", clean_name(n))).removeprefix("london ")
    stops = [{**r, "plain": plain(r["name"]), "lines": r["lines"].split("|")}
             for r in pd.read_csv(DATA / "tfl.csv").to_dict("records")]
    found = {}
    for s in stations.rows:
        codes = {c.replace("9100", "910G", 1) for c in s["all_codes"].split()}
        lines = []
        for t in stops:
            if abs(t["lat"] - s["lat"]) > 0.01 or abs(t["lon"] - s["lon"]) > 0.015:
                continue
            km = km_apart(s, t)
            if t["code"] in codes or km < 0.2 or (km < 0.6 and t["plain"] == plain(s["name"])):
                lines += t["lines"]
        if lines:
            found[s["code"]] = sorted(set(lines))
    return found


def load_times():
    """Journey times and tickets from get_times.py, if it has been run."""
    if not (DATA / "times.csv").exists():
        return {}, {}
    times = pd.read_csv(DATA / "times.csv", keep_default_na=False).to_dict("records")
    tickets = pd.read_csv(DATA / "tickets.csv", keep_default_na=False).to_dict("records")
    return ({(t.get("day", "sat"), t["hub"], t["station_code"]): t for t in times},
            {(t["hub"], t["start_code"], t["end_code"]): t["ticket_to"] for t in tickets})


def hub_entries(walk, start, end, times, tickets, stations):
    def entry(hub):
        t, *others = (times.get((day, hub, start["code"]), {}) for day in DAYS)
        others = {day: {"journey_mins": o["mins"], "changes": o["changes"], "trains_per_hour": o["per_hour"]} if o else None
                  for day, o in zip(DAYS[1:], others)}
        # Inside London people tap in and out, so a day return isn't relevant.
        to = "" if walk["region"] == "London" else (
            start["code"] if start is end else tickets.get((hub, start["code"], end["code"]), ""))
        return {"hub": hub, "journey_mins": t.get("mins"), "changes": t.get("changes"),
                "trains_per_hour": t.get("per_hour"), "operator": t.get("operator") or None,
                **others,
                "ticket_to": stations.by_code[to]["name"] if to else None}

    def pick(hubs, limit):
        """The quickest of these, plus up to four others that are nearly as good."""
        near = sorted((e for e in map(entry, hubs) if e["journey_mins"] and e["journey_mins"] <= limit),
                      key=lambda e: e["journey_mins"])
        return [e for i, e in enumerate(near) if i == 0
                or e["journey_mins"] <= near[0]["journey_mins"] + (25 if e["changes"] == 0 else 15 if e["changes"] == 1 else 0)][:5]

    if walk["hub_codes"] is None:
        entries = pick(HUBS.values(), LONDON_LIMIT)
    else:
        entries = [entry(HUBS[c]) for c in walk["hub_codes"]]
        # The club's list has a few terminals that make no sense for the walk, such as
        # Waterloo for Wolverton. Drop any with no sensible train, or
        # that is far slower than another one listed.
        timed = [e["journey_mins"] for e in entries if e["journey_mins"]]
        if timed:
            entries = [e for e in entries if e["journey_mins"]
                       and not (e["changes"] >= 2 and e["journey_mins"] > min(timed) + 45)]
    return entries + pick(CITIES, CITY_LIMIT)


def main():
    times, tickets = load_times()
    service = DATA / "service.csv"
    calls = {day: {} for day in DAYS}      # trains a day at each station
    if service.exists():
        rows = pd.read_csv(service)
        calls = {day: dict(zip(rows["code"], rows[day].tolist())) for day in DAYS}
    trains = calls["sat"]
    stations = Stations(pd.read_csv(DATA / "stations.csv"), trains)
    areas = dict(pd.read_csv(DATA / "areas.csv", keep_default_na=False).values) if (DATA / "areas.csv").exists() else {}
    swc, short, slow = load_swc(), load_swc("swc_short.csv"), load_slowways()
    centres = region_centres(swc, stations)
    tfl = tfl_lines(stations)
    today = date.today().isoformat()

    out_file = DATA / "walks.json"
    added, listed = {}, {}
    if out_file.exists():
        before = json.loads(out_file.read_text(encoding="utf-8"))
        added = {w["id"]: w["date_added"] for w in before}
        if not os.environ.get("LISTS_READ"):        # the source lists weren't read this time
            listed = {w["id"]: w["last_listed"] for w in before}
    over = pd.read_csv(DATA / "overrides.csv", dtype=str, keep_default_na=False)
    overrides = {r["id"]: r for r in over.to_dict("records")}

    out, review = [], []
    for w in swc + short + slow:
        fix = overrides.get(w["id"])
        if fix:
            start, end = stations.by_code[fix["start_code"]], stations.by_code[fix["end_code"]]
            kind, why = ("circular" if start is end else "linear"), None
        elif "stations" in w:
            kind = start = end = None
            why = "no station near the start and finish"
            if all(w["stations"]):
                start, end = (main_station(stations.by_code[c], stations) for c in w["stations"])
                kind, why = ("circular" if start is end else "linear"), None
        elif w["source"] == "Slow Ways":
            start, end, why = settle_places(w, stations)
            kind = "linear"
        else:
            kind, start, end, why = settle(w, centres.get(w["region"]), stations)
        if not why:
            runs = [day for day in DAYS if 0 not in (calls[day].get(start["code"]), calls[day].get(end["code"]))]
            if not runs:
                why = "no trains at one of the stations"
        if why:
            review.append({"id": w["id"], "title": w["title"], "region": w["region"],
                           "reason": why, "url": w["url"]})
            continue
        if not w["region"]:
            w["region"] = areas.get(start["code"]) or areas.get(end["code"]) or None
        hubs = hub_entries(w, start, end, times, tickets, stations)
        out.append({
            "id": w["id"], "title": w["title"], "url": w["url"], "source": w["source"],
            "date_added": added.get(w["id"], today), "last_listed": listed.get(w["id"], today),
            "start_station": start["name"], "start_code": start["code"],
            "start_lat": start["lat"], "start_lon": start["lon"],
            "end_station": end["name"], "end_code": end["code"],
            "end_lat": end["lat"], "end_lon": end["lon"],
            "region": w["region"], "protected_area": w["protected_area"],
            "hubs": hubs,
            # Only when both ends are on the TfL network.
            "tfl": {"start": tfl[start["code"]], "end": tfl[end["code"]]}
                   if start["code"] in tfl and end["code"] in tfl else None,
            "runs": runs,
            "few_trains": [{"station": s["name"], **{day: calls[day][s["code"]] for day in DAYS}}
                           for s in ([start] if start is end else [start, end])
                           if min(calls[day].get(s["code"], 999) for day in DAYS) < FEW_TRAINS],
            "one_ticket": None if w["region"] == "London" or not hubs else any(h["ticket_to"] for h in hubs),
            "route_type": kind, "distance_km": w["distance_km"], "ascent_m": w["ascent_m"],
            "est_hours": round((w["distance_km"] / 5 + (w["ascent_m"] or w["distance_km"] * TYPICAL_CLIMB) / 600) * 2) / 2,
            "difficulty": difficulty(w["distance_km"], w["ascent_m"]),
            "source_difficulty": w["source_difficulty"],
            "shorter_options": None, "terrain_notes": [], "landscape": w["landscape"],
            "pub_at_finish": None, "nearby_campsites": [],
        })

    # A sudden drop means a source has gone wrong, not that the walks have gone.
    if len(out) < 0.9 * len(added):
        sys.exit(f"Only {len(out)} walks, down from {len(added)}. Not saving.")
    out_file.write_text("[\n" + ",\n".join(json.dumps(w, ensure_ascii=False) for w in out) + "\n]\n",
                        encoding="utf-8")
    pd.DataFrame(review, columns=["id", "title", "region", "reason", "url"]).to_csv(DATA / "review.csv", index=False)
    print(f"Saved {len(out)} walks to {out_file}; {len(review)} need a look in data/review.csv")


if __name__ == "__main__":
    main()
