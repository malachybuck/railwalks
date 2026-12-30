"""
Step 3: journey times from the London terminals and other big cities, worked out from the real timetable.

Uses the national rail timetable published by Transitous (converted by Planar
Network). For each terminal and each station in data/walks.json it finds the
typical trip on a Saturday, Sunday and weekday morning, and which single day return would cover a
station-to-station walk.

Saves:
  data/times.csv    day, terminal, station, minutes, trains an hour, changes, operator
  data/tickets.csv  terminal, start, finish, station the return ticket should be to
  data/from/        the same from every other station (see all_stations.py)
  data/service.csv  how many trains call at each station on a Saturday, a Sunday and a weekday

Run:  python scripts/get_times.py --service    (just service.csv, needed to match stations)
      python scripts/get_times.py
"""

import csv
import heapq
import io
import json
import math
import statistics
import sys
import zipfile
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import requests
from numba import njit

URL = "https://api.transitous.org/gtfs/gb_national-rail.gtfs.zip"
AGENT = "Railwalks/0.1 (non-commercial; +https://github.com/malachybuck/railwalks)"
ZIP = Path("cache/gb_rail.zip")
DATA = Path("data")

# Morning departures to look at, in minutes. Sunday trains start later, and on
# weekdays off-peak day returns aren't usually valid until about 9:30.
LEAVE = {"sat": (8 * 60, 11 * 60), "sun": (9 * 60, 12 * 60), "wd": (9 * 60 + 30, 12 * 60 + 30)}
LATEST = 18 * 60
MAX_DAYS = 10             # Saturdays, Sundays and weekdays to look at (of each)
CHANGE, CHANGE_LONDON = 5, 10   # minutes allowed to change trains
MAX_MINS = 240
KEEP_MINS = 240           # longest journey worth saving
SPARE_KM = 4.8            # tickets are valid up to 3 miles over the shortest route
HUB_CRS = {
    "London Charing Cross": "CHX", "London Cannon Street": "CST", "London Euston": "EUS",
    "London Fenchurch Street": "FST", "London Kings Cross": "KGX", "London Bridge": "LBG",
    "London Liverpool Street": "LST", "Moorgate": "MOG", "London Marylebone": "MYB",
    "London Paddington": "PAD", "London St Pancras": "STP", "London Victoria": "VIC",
    "London Waterloo": "WAT", "London Blackfriars": "BFR",
    "Birmingham New Street": "BHM", "Bristol Temple Meads": "BRI", "Cardiff Central": "CDF",
    "Edinburgh Waverley": "EDB", "Exeter St Davids": "EXD", "Glasgow Central": "GLC",
    "Glasgow Queen Street": "GLQ", "Leeds": "LDS", "Liverpool Lime Street": "LIV",
    "Manchester Piccadilly": "MAN", "Newcastle": "NCL", "Nottingham": "NOT",
    "Sheffield": "SHF", "York": "YRK",
}


def minutes(hms):
    h, m, _ = hms.split(":")
    return int(h) * 60 + int(m)


def table(z, name):
    return csv.DictReader(io.TextIOWrapper(z.open(name + ".txt"), "utf-8-sig"))


def download():
    ZIP.parent.mkdir(exist_ok=True)
    if not ZIP.exists():
        r = requests.get(URL, headers={"User-Agent": AGENT}, timeout=300)
        r.raise_for_status()
        ZIP.write_bytes(r.content)
    return zipfile.ZipFile(ZIP)


def days_to_check(z, kind):
    """The Saturdays, Sundays or weekdays the timetable covers, skipping Christmas and
    New Year. For weekdays, a different one each week: Monday, then Tuesday, and so on."""
    info = next(table(z, "feed_info"))
    parse = lambda s: datetime.strptime(s, "%Y%m%d").date()
    day, last = max(parse(info["feed_start_date"]), date.today()), parse(info["feed_end_date"])
    days = []
    while day <= last:
        wanted = {"sat": 5, "sun": 6, "wd": day.isocalendar().week % 5}[kind]
        if day.weekday() == wanted and not (day.month == 12 and day.day > 20) and not (day.month == 1 and day.day < 5):
            days.append(day)
        day += timedelta(1)
    return days[:MAX_DAYS]


def running(z, day):
    ymd, name = day.strftime("%Y%m%d"), day.strftime("%A").lower()
    on = {r["service_id"] for r in table(z, "calendar")
          if r[name] == "1" and r["start_date"] <= ymd <= r["end_date"]}
    for r in table(z, "calendar_dates"):
        if r["date"] == ymd:
            (on.add if r["exception_type"] == "1" else on.discard)(r["service_id"])
    return on


@njit
def earliest(start, ready_at, dep, arr, u, v, trip, on_ok, off_ok, change, n_stations, n_trips, limit):
    """Connection scan: earliest arrival and number of trains used, for every station."""
    best = np.full(n_stations, 99999, np.int32)
    legs = np.full(n_stations, 99, np.int32)
    aboard = np.full(n_trips, 99, np.int32)
    best[start], legs[start] = ready_at, 0
    for i in range(np.searchsorted(dep, ready_at), len(dep)):
        if dep[i] > limit:
            break
        t, a, b = trip[i], u[i], v[i]
        if on_ok[i]:
            need = best[a] + (0 if a == start else change[a])
            if need <= dep[i] and legs[a] + 1 < aboard[t]:
                aboard[t] = legs[a] + 1
        if aboard[t] < 99 and off_ok[i]:
            if arr[i] < best[b] or (arr[i] == best[b] and aboard[t] < legs[b]):
                best[b], legs[b] = arr[i], aboard[t]
    return best, legs


def not_overtaken(trips):
    """Drop any train that leaves earlier but arrives no sooner than a later one."""
    keep, soonest = [], 99999
    for t in sorted(set(trips), key=lambda t: (-t[0], t[1])):
        if t[1] < soonest:
            keep.append(t)
            soonest = t[1]
    return keep


# ---------- the shape of the network, for tickets ----------

def shortest(graph, a, b=None, limit=1e9, skip=None):
    dist, prev, heap = {a: 0.0}, {}, [(0.0, a)]
    while heap:
        d, x = heapq.heappop(heap)
        if x == b:
            break
        if d > dist[x]:
            continue
        for y, w in graph[x].items():
            if skip and {x, y} == skip:
                continue
            if d + w < dist.get(y, 1e9) and d + w <= limit:
                dist[y], prev[y] = d + w, x
                heapq.heappush(heap, (d + w, y))
    return dist, prev


def path_to(prev, b):
    out = [b]
    while b in prev:
        b = prev[b]
        out.append(b)
    return out


def build_network(pairs, place):
    """Keep only links between neighbouring stations: a fast train's jump from A to C
    is dropped when stopping trains show the way there through B."""
    graph = defaultdict(dict)
    for a, b in pairs:
        (la, oa), (lb, ob) = place[a], place[b]
        km = math.hypot((la - lb) * 111.2, (oa - ob) * 111.2 * math.cos(math.radians(la)))
        graph[a][b] = graph[b][a] = max(km, 0.05)
    links = sorted(((w, a, b) for a in graph for b, w in graph[a].items() if a < b), reverse=True)
    for w, a, b in links:
        reach = w * 1.25 + 1
        dist, _ = shortest(graph, a, b, reach, {a, b})
        if dist.get(b, 1e9) <= reach:
            del graph[a][b], graph[b][a]
    return graph


SEEN = {}


def routes_from(graph, a):
    if a not in SEEN:
        SEEN[a] = shortest(graph, a)
    return SEEN[a]


def ticket_to(graph, hub, start, end):
    """The station a day return should be to so that it covers both ends, or None."""
    from_hub, prev = routes_from(graph, hub)
    if start not in from_hub or end not in from_hub:
        return None
    near, far = (start, end) if from_hub[start] <= from_hub[end] else (end, start)
    onward, prev2 = routes_from(graph, near)
    if from_hub[near] + onward.get(far, 1e9) > from_hub[far] + SPARE_KM:
        return None
    # Doubling back along the same line isn't allowed.
    if set(path_to(prev, near)) & set(path_to(prev2, far)) != {near}:
        return None
    return far


# ---------- main ----------

def match_codes(codes, station, crs, place):
    """Link our station codes to the timetable's."""
    to_crs = {}
    for c in codes:
        s = station.loc[c]
        if s["kind"] != "rail":
            continue
        found = [crs[x] for x in s["all_codes"].split() if x in crs]
        if not found:       # a few stations have a different code in the timetable
            near = min((math.hypot(la - s["lat"], (lo - s["lon"]) * 0.63) * 111.2, k) for k, (la, lo) in place.items())
            found = [near[1]] if near[0] < 0.5 else []
        if found:
            to_crs[c] = found[0]
    return to_crs


def main():
    walks = json.loads((DATA / "walks.json").read_text(encoding="utf-8"))
    z = download()
    days, groups = [], {}
    for kind in LEAVE:
        found = days_to_check(z, kind)
        if len(found) < 3:
            sys.exit(f"The timetable covers too few days ({kind}). Not saving.")
        print(f"Days ({kind}):", ", ".join(map(str, found)))
        groups[kind] = range(len(days), len(days) + len(found))
        days += found

    crs, place = {}, {}
    for r in table(z, "stops"):
        if r["stop_code"]:
            crs[r["stop_id"]] = r["stop_code"]
            place.setdefault(r["stop_code"], (float(r["stop_lat"]), float(r["stop_lon"])))
    station = pd.read_csv(DATA / "stations.csv").set_index("code")
    service_only = "--service" in sys.argv
    codes = set(station.index) if service_only else {c for w in walks for c in (w["start_code"], w["end_code"])}
    to_crs = match_codes(codes, station, crs, place)
    print(f"{len(to_crs)} of {len(codes)} stations are in the timetable")

    trains = {r["route_id"] for r in table(z, "routes") if r["route_type"] == "2"}
    agency = {r["agency_id"]: r["agency_name"] for r in table(z, "agency")}
    route_agency = {r["route_id"]: agency.get(r["agency_id"], "") for r in table(z, "routes")}
    on_day = [running(z, d) for d in days]
    trip_days, trip_op = {}, {}
    for r in table(z, "trips"):
        if r["route_id"] in trains:
            which = [i for i, on in enumerate(on_day) if r["service_id"] in on]
            if which:
                trip_days[r["trip_id"]] = which
                trip_op[r["trip_id"]] = route_agency[r["route_id"]]

    calls = defaultdict(list)
    for r in table(z, "stop_times"):
        if r["trip_id"] in trip_days and r["stop_id"] in crs:
            a, d = r["arrival_time"] or r["departure_time"], r["departure_time"] or r["arrival_time"]
            calls[r["trip_id"]].append((int(r["stop_sequence"]), minutes(a), minutes(d), crs[r["stop_id"]],
                                        r["pickup_type"] != "1", r["drop_off_type"] != "1"))
    if service_only:
        count = {day: Counter() for day in groups}
        for t, c in calls.items():
            for x in {x[3] for x in c}:
                for day, group in groups.items():
                    count[day][x] += sum(d in group for d in trip_days[t])
        rows = [(c, *(round(count[day][k] / len(group)) for day, group in groups.items()))
                for c, k in sorted(to_crs.items())]
        pd.DataFrame(rows, columns=["code", *groups]).to_csv(DATA / "service.csv", index=False)
        print(f"Saved {len(rows)} stations to data/service.csv")
        return

    pairs, every = set(), set()     # tickets use the normal Saturday network, not Sunday diversions
    for t, c in calls.items():
        c.sort()
        links = {tuple(sorted((x[3], y[3]))) for x, y in zip(c, c[1:]) if x[3] != y[3]}
        every |= links
        if trip_days[t][0] in groups["sat"]:
            pairs |= links
    print(f"{len(calls)} trains, {len(pairs)} links")

    ids = {c: i for i, c in enumerate(sorted({x for p in every for x in p}))}
    change = np.full(len(ids), CHANGE, np.int32)
    for c in HUB_CRS.values():
        change[ids[c]] = CHANGE_LONDON

    wanted = {(h, to_crs[w["start_code"]]) for w in walks for h in HUB_CRS if w["start_code"] in to_crs}
    wanted = {(h, s) for h, s in wanted if HUB_CRS[h] != s}
    hubs = sorted({h for h, _ in wanted})
    out, day_arrays = [], {}
    for day, group in groups.items():
        leave_from, leave_by = LEAVE[day]
        found = defaultdict(lambda: {"any": [], "direct": [], "ops": Counter()})
        for d in group:
            trips = [t for t in calls if d in trip_days[t]]
            rows = []
            direct = defaultdict(list)
            for n, t in enumerate(trips):
                c = calls[t]
                for x, y in zip(c, c[1:]):
                    if x[3] != y[3] and leave_from <= x[2] <= LATEST:
                        rows.append((x[2], y[1], x[0], ids[x[3]], ids[y[3]], n, x[4], y[5]))
                for i, x in enumerate(c):
                    if x[3] in HUB_CRS.values() and x[4] and leave_from <= x[2] < leave_by:
                        for y in c[i + 1:]:
                            if y[5]:
                                direct[x[3], y[3]].append((x[2], y[1], trip_op[t]))
            rows.sort()
            a = np.array(rows, np.int32)
            day_arrays[d] = (np.ascontiguousarray(a.T), len(trips))
            for hub in hubs:
                start = ids[HUB_CRS[hub]]
                leave = sorted({r[0] for r in rows if r[3] == start and r[6] and r[0] < leave_by})
                targets = [s for h, s in wanted if h == hub]
                got = defaultdict(list)
                for t0 in leave:
                    best, legs = earliest(start, t0, a[:, 0], a[:, 1], a[:, 3], a[:, 4], a[:, 5],
                                          a[:, 6], a[:, 7], change, len(ids), len(trips), LATEST)
                    for s in targets:
                        if s in ids and best[ids[s]] - t0 <= MAX_MINS:
                            got[s].append((t0, int(best[ids[s]]), int(legs[ids[s]]) - 1))
                for s in targets:
                    f = found[hub, s]
                    if got[s]:
                        f["any"].append(not_overtaken(got[s]))
                    through = not_overtaken(direct[HUB_CRS[hub], s])
                    if through:
                        f["direct"].append(through)
                        f["ops"].update(op for _, _, op in through)

        hours = (leave_by - leave_from) / 60
        med, typical = statistics.median, statistics.median_low
        enough = max(3, len(group) // 3)     # ignore trips only possible on odd days
        for hub, s in sorted(wanted):
            f = found[hub, s]
            if len(f["any"]) < enough:
                continue
            # Always a real trip, never an average of a direct train and a slow connection.
            mins, changes = typical([typical([(t[1] - t[0], t[2]) for t in one]) for one in f["any"]])
            rate = med(len(one) for one in f["any"]) / hours
            # Prefer the direct train when it runs at least about hourly and isn't much slower.
            if len(f["direct"]) >= max(enough, len(group) / 2):
                dm = typical([typical([t[1] - t[0] for t in one]) for one in f["direct"]])
                dr = med(len(one) for one in f["direct"]) / hours
                if dr >= 0.6 and dm <= mins + 15:
                    mins, rate, changes = dm, dr, 0
            out.append({"day": day, "hub": hub, "crs": s, "mins": mins, "per_hour": round(rate, 1), "changes": changes,
                        "operator": f["ops"].most_common(1)[0][0] if changes == 0 and f["ops"] else ""})
    out = [o for o in out if o["mins"] <= KEEP_MINS]
    print(f"{len(out)} journeys worked out")
    if len(out) < 1000:
        sys.exit("Too many journeys missing. Not saving.")

    graph = build_network(pairs, place)
    print("Network links kept:", sum(len(v) for v in graph.values()) // 2)
    by_crs = defaultdict(list)
    for code, c in to_crs.items():
        by_crs[c].append(code)
    times = pd.DataFrame([{**o, "station_code": code} for o in out for code in sorted(by_crs[o["crs"]])])
    times.to_csv(DATA / "times.csv", index=False)
    (DATA / "info.json").write_text(json.dumps({"times_from": min(days).isoformat(), "times_to": max(days).isoformat(),
                                                "updated": date.today().isoformat()}) + "\n")

    tickets = {}
    reach = defaultdict(list)
    for crs_code, hub in sorted({(o["crs"], o["hub"]) for o in out}):
        reach[crs_code].append(hub)
    for w in walks:
        if w["route_type"] == "linear" and w["start_code"] in to_crs and w["end_code"] in to_crs:
            a, b = to_crs[w["start_code"]], to_crs[w["end_code"]]
            for h in reach[a]:
                far = ticket_to(graph, HUB_CRS[h], a, b)
                if far:
                    tickets[h, w["start_code"], w["end_code"]] = {a: w["start_code"], b: w["end_code"]}[far]
    pd.DataFrame([(*k, v) for k, v in sorted(tickets.items())],
                 columns=["hub", "start_code", "end_code", "ticket_to"]).to_csv(DATA / "tickets.csv", index=False)
    print(f"{len(tickets)} terminal-and-walk pairs work on one return")

    # The same again from every station in the country.
    import all_stations
    rail = station[station["kind"] == "rail"]
    names = {}
    for code, c in sorted(match_codes(set(rail.index), station, crs, place).items()):
        exact = any(crs.get(x) == c for x in rail.loc[code, "all_codes"].split())
        if c not in names or exact:
            names[c] = rail.loc[code, "name"]
    all_stations.save_all(walks, day_arrays, groups, calls, trip_days, ids, change, graph, to_crs, place, names)


if __name__ == "__main__":
    main()
