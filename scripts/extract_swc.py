"""
Step 4b: pull the basic facts out of the saved Saturday Walkers Club list page.

Saves one row per walk to data/sources/swc.csv. Facts and links only: the
club's descriptions are deliberately left out.
"""

import sys
from pathlib import Path
from urllib.parse import urljoin

import pandas as pd
from bs4 import BeautifulSoup

LIST_FILE = Path("cache/swc/walk_list.html")
OUT_FILE = Path("data/sources/swc.csv")
HEADINGS = ["Region", "Star", "#", "Walk", "Km", "Effort", "Ht. gain", "Description", "London"]


def read_rows(html):
    """The walks in one of the club's list pages."""
    soup = BeautifulSoup(html, "html.parser")
    headings = [th.get_text(" ", strip=True) for th in soup.find_all("th")][:9]
    if headings != HEADINGS:
        sys.exit(f"The list page layout has changed. Headings are now {headings}")

    rows = []
    for tr in soup.find_all("tr"):
        td = tr.find_all("td")
        if len(td) != 9 or not td[3].find("a", href=True):
            continue
        text = [c.get_text(" ", strip=True) for c in td]
        rows.append({
            "code": td[2].get("data-text", "").strip(),
            "title": text[3],
            "url": urljoin("https://www.walkingclub.org.uk", td[3].a["href"]),
            "region": text[0],
            "distance_km": text[4],
            "effort": text[5],
            "ascent_m": td[6].get("data-text", "").strip(),
            "tags": td[1].get("data-text", "").strip().partition(" ")[2],
            "hub_codes": td[8].get("data-text", "").strip(),
            "hub_labels": text[8],
        })

    return rows


def main():
    rows = read_rows(LIST_FILE.read_text(encoding="utf-8"))
    if len(rows) < 400:
        sys.exit(f"Only {len(rows)} walks found, so something is wrong. Not saving.")
    OUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(OUT_FILE, index=False)
    print(f"Saved {len(rows)} walks to {OUT_FILE}")


if __name__ == "__main__":
    main()
