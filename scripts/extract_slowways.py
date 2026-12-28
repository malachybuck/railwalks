"""
Reads the Slow Ways list of station-to-station routes and saves the basic facts
to data/sources/slowways.csv. It is one page, compiled by a Slow Ways member.
"""

import re
import sys
from pathlib import Path

import pandas as pd
import requests
from bs4 import BeautifulSoup

URL = "https://beta.slowways.org/user/waylist/station-to-station-slowways/14706"
AGENT = "RailWalksIndex/0.1 (non-commercial walk directory; +https://github.com/malachybuck/railwalks)"
OUT = Path("data/sources/slowways.csv")
HEADINGS = ["Route", "Slow Way", "Distance", "Reviews", "Rating", "Grade", "Verified", "GPX Download",
            "Better Route Option"]


def main():
    r = requests.get(URL, headers={"User-Agent": AGENT}, timeout=300)
    r.raise_for_status()
    table = BeautifulSoup(r.text, "html.parser").find("table")
    headings = [th.get_text(" ", strip=True) for th in table.find_all("th")]
    if headings != HEADINGS:
        sys.exit(f"The Slow Ways page layout has changed. Headings are now {headings}")
    rows = []
    for tr in table.find_all("tr"):
        td = tr.find_all("td", recursive=False)
        link = td and td[0].find("a", href=True)
        if not link:            # headings, and routes that have been withdrawn
            continue
        text = [" ".join(c.get_text(" ").split()) for c in td]
        places = text[1].split("—")
        km = re.search(r"([\d.]+)\s*km", text[2])
        if len(places) != 2 or not km:
            continue
        reviews = re.match(r"\d+", text[3])
        rows.append({
            "code": link["href"].rstrip("/").rsplit("/", 1)[1], "route": link.get_text(strip=True),
            "url": link["href"], "start": places[0].strip(), "end": places[1].strip(),
            "distance_km": km.group(1), "reviews": reviews.group() if reviews else 0,
            "stars": len(td[4].select("svg.rated")),
            "verified": int(text[6].startswith("Verified")),
            "better_option": int(text[8].startswith("Yes")),
        })
    if len(rows) < 1000:
        sys.exit(f"Only {len(rows)} routes found, so something is wrong. Not saving.")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(OUT, index=False)
    print(f"Saved {len(rows)} Slow Ways routes to {OUT}")


if __name__ == "__main__":
    main()
