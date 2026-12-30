"""
Journey times to every walk from every railway station, for the "from" box.
Called by get_times.py, which has already read the timetable.

Saves one small file per station, so the site only loads the one it needs:
  data/from/index.json       [[code, name, trains], ...] for the search box, busiest first when names tie
  data/from/LEW-times.json   {"to": {walk start: [sat, sun, weekday]}, "one": {"start>finish": 0 or 1}}

Each day is [minutes, trains an hour, changes], or 0 if there's no usual train.
10 is added to the changes if the trip crosses London between terminals.
In "one", 0 means a day return to the walk's start covers both ends, 1 to its finish.
"""

import json
import math
import shutil
import statistics
from collections import defaultdict
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from numba import njit

import get_times as gt

OUT = Path("data/from")
SAVE_MINS = 120       # longest journey worth offering
CROSSED = 100         # added to the count of trains used once a trip crosses London
TERMINALS = ["BFR", "CHX", "CST", "EUS", "FST", "KGX", "LBG", "LST", "MOG", "MYB", "PAD", "STP", "VIC", "WAT"]
CTX = {}              # shared with the worker processes


def crossing(place):
    """Minutes between London terminals: on foot if close, otherwise by Tube."""
    out = np.zeros((len(TERMINALS), len(TERMINALS)), np.int32)
    for i, a in enumerate(TERMINALS):
        for j, b in enumerate(TERMINALS):
            (la, oa), (lb, ob) = place[a], place[b]
            km = math.hypot((la - lb) * 111.2, (oa - ob) * 69.3)
            out[i, j] = round(max(gt.CHANGE_LONDON, min(5 + 15 * km, 20 + 4 * km)))
    return out


@njit
def day_from(start, leaves, dep, arr, u, v, trip, on_ok, off_ok, change, n_trips, targets,
             terminal, term_ids, cross, latest, max_mins, own_change):
    """For one origin and day: the typical trip and the number of useful departures, for each target.
    A trip is minutes * 1000 + trains used."""
    n, m = len(change), len(targets)
    soonest = np.full(m, 99999, np.int32)
    trips = np.zeros((m, len(leaves)), np.int32)
    count = np.zeros(m, np.int32)
    for t0 in leaves:                       # latest first, so overtaken trains are easy to spot
        best = np.full(n, 99999, np.int32)
        legs = np.full(n, 9999, np.int32)
        aboard = np.full(n_trips, 9999, np.int32)
        best[start], legs[start] = t0, 0
        for i in range(np.searchsorted(dep, t0), len(dep)):
            if dep[i] > latest or dep[i] > t0 + max_mins:
                break
            t, a, b = trip[i], u[i], v[i]
            if on_ok[i]:
                need = best[a] + (0 if a == start else change[a])
                if need <= dep[i] and legs[a] + 1 < aboard[t]:
                    aboard[t] = legs[a] + 1
            if aboard[t] < 9999 and off_ok[i]:
                if arr[i] < best[b] or (arr[i] == best[b] and aboard[t] < legs[b]):
                    best[b], legs[b] = arr[i], aboard[t]
                    if terminal[b] >= 0 and legs[b] < 100:
                        for j in range(len(term_ids)):
                            c = term_ids[j]
                            there = arr[i] + cross[terminal[b], j] - own_change
                            if c != b and there < best[c]:
                                best[c], legs[c] = there, legs[b] + 1 + 100
        for k in range(m):
            when = best[targets[k]]
            if when - t0 <= max_mins and when < soonest[k]:
                soonest[k] = when
                trips[k, count[k]] = (when - t0) * 1000 + legs[targets[k]]
                count[k] += 1
    typical = np.zeros(m, np.int32)
    for k in range(m):
        if count[k]:
            typical[k] = np.sort(trips[k, :count[k]])[(count[k] - 1) // 2]
    return typical, count


def direct_trains(origin, kind):
    """{(day, target): [(leaves, arrives), ...]} for trains that need no change."""
    leave_from, leave_by = gt.LEAVE[kind]
    group = CTX["groups"][kind]
    out = defaultdict(list)
    for t, i in CTX["at"].get(origin, []):
        c = CTX["calls"][t]
        x = c[i]
        if not x[4] or not leave_from <= x[2] < leave_by:
            continue
        on = [d for d in CTX["trip_days"][t] if d in group]
        for y in c[i + 1:] if on else []:
            if y[5] and y[3] in CTX["target_no"]:
                for d in on:
                    out[d, y[3]].append((x[2], y[1]))
    return out


def one_station(origin):
    ids, targets = CTX["ids"], CTX["targets"]
    if origin not in ids:
        return origin, None
    start, days = ids[origin], {}
    for kind, group in CTX["groups"].items():
        leave_from, leave_by = gt.LEAVE[kind]
        hours, enough = (leave_by - leave_from) / 60, max(3, len(group) // 3)
        typ, num = [], []
        for d in group:
            a, n_trips = CTX["days"][d]
            here = (a[3] == start) & (a[6] == 1) & (a[0] < leave_by)
            leaves = np.unique(a[0][here])[::-1]
            if len(leaves):
                t, c = day_from(start, leaves, a[0], a[1], a[3], a[4], a[5], a[6], a[7], CTX["change"], n_trips,
                                CTX["target_ids"], CTX["terminal"], CTX["term_ids"], CTX["cross"],
                                gt.LATEST, gt.MAX_MINS, gt.CHANGE_LONDON)
                typ.append(t)
                num.append(c)
        if len(typ) < enough:
            continue
        typ, num = np.array(typ), np.array(num)
        direct = direct_trains(origin, kind)
        for k, s in enumerate(targets):
            has = num[:, k] > 0
            if s == origin or has.sum() < enough:
                continue
            trip = int(np.sort(typ[has, k])[(has.sum() - 1) // 2])
            mins, used = divmod(trip, 1000)
            changes, rate = used % CROSSED - 1 + (10 if used >= CROSSED else 0), float(np.median(num[has, k])) / hours
            through = [gt.not_overtaken(direct[d, s]) for d in group if (d, s) in direct]
            if len(through) >= max(enough, len(group) / 2):
                low = statistics.median_low
                dm = low([low([t[1] - t[0] for t in one]) for one in through])
                dr = statistics.median(len(one) for one in through) / hours
                if dr >= 0.6 and dm <= mins + 15:
                    mins, rate, changes = dm, dr, 0
            if mins <= SAVE_MINS:
                days.setdefault(s, {})[kind] = [mins, round(rate, 1), changes]
    if not days:
        return origin, None
    one = {}
    for a, b, key in CTX["linear"]:
        if a in days:
            far = gt.ticket_to(CTX["graph"], origin, a, b)
            if far:
                one[key] = 0 if far == a else 1
    return origin, {"days": days, "one": one}


def save_all(walks, day_arrays, groups, calls, trip_days, ids, change, graph, to_crs, place, names):
    codes_at = defaultdict(set)
    for w in walks:
        if w["start_code"] in to_crs:
            codes_at[to_crs[w["start_code"]]].add(w["start_code"])
    targets = sorted(c for c in codes_at if c in ids)
    at = defaultdict(list)
    for t, c in calls.items():
        for i, x in enumerate(c[:-1]):
            at[x[3]].append((t, i))
    terminal = np.full(len(ids), -1, np.int32)
    for i, c in enumerate(TERMINALS):
        terminal[ids[c]] = i
    linear = {(to_crs[w["start_code"]], to_crs[w["end_code"]], f"{w['start_code'][4:]}>{w['end_code'][4:]}")
              for w in walks if w["route_type"] == "linear" and w["start_code"] in to_crs and w["end_code"] in to_crs}
    for a, b, _ in linear:                  # work these out once, before the workers start
        gt.routes_from(graph, a)
        gt.routes_from(graph, b)
    CTX.update(ids=ids, targets=targets, target_ids=np.array([ids[c] for c in targets]),
               target_no=set(targets), days=day_arrays, groups=groups, calls=calls, trip_days=trip_days,
               change=change, graph=graph, at=at, terminal=terminal,
               term_ids=np.array([ids[c] for c in TERMINALS]), cross=crossing(place), linear=sorted(linear))

    shutil.rmtree(OUT, ignore_errors=True)
    OUT.mkdir(parents=True)
    index = []
    with Pool() as pool:
        for origin, found in pool.imap_unordered(one_station, sorted(names), chunksize=8):
            if not found and origin not in codes_at:
                continue
            found = found or {"days": {}, "one": {}}
            to = {code[4:]: [d.get(k, 0) for k in groups] for s, d in found["days"].items() for code in codes_at[s]}
            for code in codes_at.get(origin, ()):
                to[code[4:]] = [[0, 0, 0]] * len(groups)      # walks from this very station
            (OUT / f"{origin}-times.json").write_text(
                json.dumps({"to": dict(sorted(to.items())), "one": dict(sorted(found["one"].items()))},
                           separators=(",", ":")) + "\n")
            index.append([origin, names[origin], len(at[origin])])
    if len(index) < 2000:
        raise SystemExit(f"Only {len(index)} stations worked out, so something is wrong.")
    index.sort(key=lambda s: s[1])
    (OUT / "index.json").write_text(json.dumps(index, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    size = sum(f.stat().st_size for f in OUT.iterdir()) / 1e6
    print(f"Saved times from {len(index)} stations ({size:.1f} MB)")
