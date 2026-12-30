"""
Saves which TfL lines call at each station (Tube, DLR, Overground, Elizabeth
line and trams) to data/tfl.csv, from TfL's open data. Powered by TfL Open Data.
"""

import time
from pathlib import Path

import pandas as pd
import requests

API = "https://api.tfl.gov.uk"
AGENT = "RailWalksIndex/0.1 (non-commercial walk directory; +https://github.com/malachybuck/railwalks)"
MODES = "tube,dlr,overground,elizabeth-line,tram"
OUT = Path("data/tfl.csv")


def get(path):
    r = requests.get(API + path, headers={"User-Agent": AGENT}, timeout=60)
    r.raise_for_status()
    time.sleep(1)
    return r.json()


def main():
    stops = {}
    lines = get(f"/Line/Mode/{MODES}")
    for line in lines:
        name = line["name"]
        if line["modeName"] in ("tube", "overground"):
            name += " line"
        for s in get(f"/Line/{line['id']}/StopPoints"):
            stop = stops.setdefault(s["naptanId"], {"code": s["naptanId"], "name": s["commonName"],
                                                    "lat": round(s["lat"], 5), "lon": round(s["lon"], 5), "lines": []})
            if name not in stop["lines"]:
                stop["lines"].append(name)
    if len(lines) < 15 or len(stops) < 400:
        raise SystemExit(f"Only {len(lines)} lines and {len(stops)} stations, so something is wrong. Not saving.")
    rows = [{**s, "lines": "|".join(sorted(s["lines"]))} for s in sorted(stops.values(), key=lambda s: s["code"])]
    pd.DataFrame(rows).to_csv(OUT, index=False)
    print(f"Saved {len(rows)} TfL stations on {len(lines)} lines to {OUT}")


if __name__ == "__main__":
    main()
