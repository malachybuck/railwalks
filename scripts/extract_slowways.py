"""
Reads the Slow Ways list of station-to-station routes and saves the basic facts
to data/sources/slowways.csv. It is one page, compiled by a Slow Ways member.
"""

import re
import sys
import time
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
    for attempt in range(1, 5):       # the page is big and doesn't always load first time
        r = requests.get(URL, headers={"User-Agent": AGENT}, timeout=300)
        if r.status_code in (401, 403, 429):
            sys.exit(f"Slow Ways refused us (HTTP {r.status_code}). Stopping.")
        soup = BeautifulSoup(r.text, "html.parser")
        table = soup.find("table")
        if r.ok and table:
            break
        print(f"No list in the page (HTTP {r.status_code}, {len(r.text)} characters): "
              + " ".join(soup.get_text(" ").split())[:200])
        if attempt == 4:
            sys.exit("Slow Ways didn't send the list. Try again later.")
        time.sleep(60 * attempt)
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
