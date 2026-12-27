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
import re
from datetime import date
from pathlib import Path

import pandas as pd

DATA = Path("data")
HUBS = {
    "CHX": "London Charing Cross", "CST": "London Cannon Street", "EUS": "London Euston",
    "FST": "London Fenchurch Street", "KGX": "London Kings Cross", "LBG": "London Bridge",
    "LST": "London Liverpool Street", "MOG": "Moorgate", "MYB": "London Marylebone",
    "PAD": "London Paddington", "STP": "London St Pancras", "VIC": "London Victoria",
    "WAT": "London Waterloo", "BFR": "London Blackfriars",
}   # CLJ, ECR and SRA (Clapham Junction, East Croydon, Stratford) are calling points, not terminals
ABROAD = {"Algarve", "Northern France"}
HERITAGE = re.compile(r"(Railway|Tramway)\)$|^Corfe Castle$")   # not on the national network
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
    def __init__(self, df):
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
    if km > 20 or (ascent or 0) > 700:
        return "Challenging"
    return "Easy" if km < 14 else "Moderate"


def number(text):
    try:
        return float(text)
    except ValueError:
        return None


def load_walks():
    df = pd.read_csv(DATA / "sources/swc.csv", dtype=str, keep_default_na=False)
    walks = []
    for r in df.to_dict("records"):
        km, ascent, effort = number(r["distance_km"]), number(r["ascent_m"]), number(r["effort"])
        # 0 means "not given", and some of the list's climb figures are inflated: it has
        # 970 m for Amberley to Pulborough, where the walk's own page says 514 m.
        # So drop any figure too steep to believe for the area.
        limit = 60 if r["region"] in UPLAND else 33
        walks.append({**r, "id": "swc-" + re.sub(r"[^a-z0-9]+", "-", r["code"].lower()).removeprefix("swc-"),
                      "distance_km": km,
                      "ascent_m": int(ascent) if ascent and ascent <= km * limit else None,
                      "effort": int(effort) if effort else None})
    return walks


def load_times():
    """Journey times and tickets from get_times.py, if it has been run."""
    if not (DATA / "times.csv").exists():
        return {}, {}
    times = pd.read_csv(DATA / "times.csv", keep_default_na=False).to_dict("records")
    tickets = pd.read_csv(DATA / "tickets.csv", keep_default_na=False).to_dict("records")
    return ({(t["hub"], t["station_code"]): t for t in times},
            {(t["hub"], t["start_code"], t["end_code"]): t["ticket_to"] for t in tickets})


def hub_entries(walk, start, end, times, tickets, stations):
    entries = []
    for code in walk["hub_codes"].split():
        if code not in HUBS:
            continue
        t = times.get((HUBS[code], start["code"]), {})
        # Inside London people tap in and out, so a day return isn't relevant.
        to = "" if walk["region"] == "London" else (
            start["code"] if start is end else tickets.get((HUBS[code], start["code"], end["code"]), ""))
        entries.append({"hub": HUBS[code], "journey_mins": t.get("mins"), "changes": t.get("changes"),
                        "trains_per_hour": t.get("per_hour"), "operator": t.get("operator") or None,
                        "ticket_to": stations.by_code[to]["name"] if to else None})
    # The club's list has a few terminals that make no sense for the walk, such as
    # Waterloo for Wolverton. Drop any with no sensible train, or
    # that is far slower than another one listed.
    timed = [e["journey_mins"] for e in entries if e["journey_mins"]]
    if not timed:
        return entries
    return [e for e in entries if e["journey_mins"]
            and not (e["changes"] >= 2 and e["journey_mins"] > min(timed) + 45)]


def main():
    times, tickets = load_times()
    stations = Stations(pd.read_csv(DATA / "stations.csv"))
    walks = [w for w in load_walks() if w["region"] not in ABROAD]
    centres = region_centres(walks, stations)
    today = date.today().isoformat()

    out_file = DATA / "walks.json"
    added = {}
    if out_file.exists():
        added = {w["id"]: w["date_added"] for w in json.loads(out_file.read_text(encoding="utf-8"))}
    over = pd.read_csv(DATA / "overrides.csv", dtype=str, keep_default_na=False)
    overrides = {r["id"]: r for r in over.to_dict("records")}

    out, review = [], []
    for w in walks:
        fix = overrides.get(w["id"])
        if fix:
            start, end = stations.by_code[fix["start_code"]], stations.by_code[fix["end_code"]]
            kind, why = ("circular" if start is end else "linear"), None
        else:
            kind, start, end, why = settle(w, centres.get(w["region"]), stations)
        if why:
            review.append({"id": w["id"], "title": w["title"], "region": w["region"],
                           "reason": why, "url": w["url"]})
            continue
        tags = [t.strip() for t in w["tags"].split(",") if t.strip()]
        parks = [t.replace(" NP", " National Park") for t in tags if re.search(r" (NP|National Park)$", t)]
        hubs = hub_entries(w, start, end, times, tickets, stations)
        out.append({
            "id": w["id"], "title": w["title"], "url": w["url"], "source": "Saturday Walkers Club",
            "date_added": added.get(w["id"], today), "last_checked": today,
            "start_station": start["name"], "start_code": start["code"],
            "start_lat": start["lat"], "start_lon": start["lon"],
            "end_station": end["name"], "end_code": end["code"],
            "end_lat": end["lat"], "end_lon": end["lon"],
            "region": w["region"], "protected_area": parks[0] if parks else None,
            "hubs": hubs,
            "one_ticket": None if w["region"] == "London" or not hubs else any(h["ticket_to"] for h in hubs),
            "route_type": kind, "distance_km": w["distance_km"], "ascent_m": w["ascent_m"],
            "est_hours": round((w["distance_km"] / 5 + (w["ascent_m"] or w["distance_km"] * TYPICAL_CLIMB) / 600) * 2) / 2,
            "difficulty": difficulty(w["distance_km"], w["ascent_m"]),
            "source_difficulty": f"{w['effort']}/10" if w["effort"] else None,
            "shorter_options": None, "terrain_notes": [],
            "landscape": list(dict.fromkeys(LANDSCAPE[t.lower()] for t in tags if t.lower() in LANDSCAPE)),
            "pub_at_finish": None, "nearby_campsites": [],
        })

    out_file.write_text("[\n" + ",\n".join(json.dumps(w, ensure_ascii=False) for w in out) + "\n]\n",
                        encoding="utf-8")
    pd.DataFrame(review, columns=["id", "title", "region", "reason", "url"]).to_csv(DATA / "review.csv", index=False)
    print(f"Saved {len(out)} walks to {out_file}; {len(review)} need a look in data/review.csv")


if __name__ == "__main__":
    main()
