"""
Adds the Saturday Walkers Club's short walks and city walks.

Their titles don't name stations, so this uses the start and finish positions on
each walk's page to find the nearest station. Results are kept in
data/sources/swc_short.csv, and a page is only read the first time it appears.
"""

import math
import re
from pathlib import Path
from urllib.parse import urljoin

import pandas as pd
from bs4 import BeautifulSoup

from extract_swc import read_rows
from fetch_swc import BASE, check_robots, fetch, make_session, polite_wait

OUT = Path("data/sources/swc_short.csv")
LISTS = ["short-walk", "city-walk"]
MAX_KM = 0.9          # furthest a station can be from the start or finish
KINDS = {"rail", "underground", "dlr"}
POSITION = re.compile(r"(-?\d{1,2}\.\d{3,})\s*(?:,|%2C)\s*(-?\d{1,2}\.\d{3,})")


def positions(soup):
    """Start and finish positions, from the page's 'By Car' map links."""
    row = next((tr for tr in soup.find_all("tr")
                if " ".join(tr.stripped_strings).startswith("By Car")), None)
    if row is None:
        return None, None
    found, label = {}, None
    for piece in row.descendants:
        if isinstance(piece, str):
            word = re.search(r"\b(Start|Finish)\b", piece)
            label = word.group(1) if word else label
        elif piece.name == "a" and label and label not in found:
            m = POSITION.search(piece.get("href", ""))
            if m:
                found[label] = (float(m.group(1)), float(m.group(2)))
    return found.get("Start"), found.get("Finish")


def nearest(position, stations, text):
    """The closest station, preferring one that the page mentions by name."""
    if not position:
        return None, None
    near = []
    for s in stations:
        km = math.hypot((s["lat"] - position[0]) * 111.2,
                        (s["lon"] - position[1]) * 111.2 * math.cos(math.radians(position[0])))
        if km <= MAX_KM:
            named = s["base_name"].replace("London ", "").lower() in text
            near.append((not named, round(km, 1), s["kind"] != "rail", km, s))
    return min(near, key=lambda n: n[:4])[3:][::-1] if near else (None, None)


def main():
    stations = [s for s in pd.read_csv("data/stations.csv").to_dict("records") if s["kind"] in KINDS]
    names = {s["code"]: s["name"] for s in stations}
    old = {}
    if OUT.exists():
        old = {r["code"]: r for r in pd.read_csv(OUT, dtype=str, keep_default_na=False).to_dict("records")}
    session = make_session()
    check_robots(session)
    rows = []
    for name in LISTS:
        html = fetch(session, f"{BASE}/{name}/")
        for r in read_rows(html or ""):
            known = old.get(r["code"])
            if known:
                r.update({k: known[k] for k in ("start_code", "end_code", "station_km")})
            else:
                polite_wait()
                page = fetch(session, urljoin(BASE, r["url"]))
                if not page:
                    continue
                soup = BeautifulSoup(page, "html.parser")
                text = " ".join(soup.get_text(" ").split()).lower()
                start, finish = positions(soup)
                a, km_a = nearest(start, stations, text)
                b, km_b = nearest(finish, stations, text) if finish else (a, km_a)
                r.update({"start_code": a["code"] if a else "", "end_code": b["code"] if b else "",
                          "station_km": round(max(km_a, km_b), 2) if a and b else ""})
                print(f"{r['code']:9} {r['title'][:45]:45} {names.get(r['start_code'], '-')} > "
                      f"{names.get(r['end_code'], '-')} {r['station_km']} {'' if finish else '(no separate finish)'}")
            rows.append(r)
    if len(rows) < max(50, 0.8 * len(old)):
        raise SystemExit(f"Only {len(rows)} short walks found, so something is wrong. Not saving.")
    pd.DataFrame(rows).to_csv(OUT, index=False)
    print(f"Saved {len(rows)} short and city walks to {OUT}")


if __name__ == "__main__":
    main()
