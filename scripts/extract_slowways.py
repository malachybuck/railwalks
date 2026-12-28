"""
Reads the Slow Ways list of station-to-station routes (one page, compiled by a
Slow Ways member) and saves the basic facts to data/sources/slowways.csv.
"""
import re, sys
from collections import Counter
from pathlib import Path
import pandas as pd, requests
from bs4 import BeautifulSoup

URL = "https://beta.slowways.org/user/waylist/station-to-station-slowways/14706"
AGENT = "RailWalksIndex/0.1 (non-commercial walk directory; +https://github.com/malachybuck/railwalks)"
OUT = Path("data/sources/slowways.csv")
r = requests.get(URL, headers={"User-Agent": AGENT}, timeout=300); r.raise_for_status()
soup = BeautifulSoup(r.text, "html.parser")
rows = []
for tr in soup.find("table").find_all("tr"):
    td = tr.find_all("td", recursive=False)
    a = td and td[0].find("a", href=True)
    if not a:
        if td: print("SKIP", " ".join(tr.get_text(" ").split())[:200])
        continue
    cells = [" ".join(c.get_text(" ").split()) for c in td]
    if len(rows) < 6: print("CELLS", [c[:160] for c in cells])
    rows.append({"route": a.get_text(strip=True), "url": a["href"], **{f"c{i}": c[:200] for i, c in enumerate(cells[1:], 1)},
                 "stars": len(td[4].select("svg.rated")) if len(td) > 4 else ""})
print("ROWS", len(rows), Counter(len(tr.find_all("td", recursive=False)) for tr in soup.find("table").find_all("tr")))
pd.DataFrame(rows).to_csv(OUT, index=False)
txt = r.text
for pat in (r"latlng|lat[\"']?\s*[:=]", r"L\.marker\([^;]{0,200}", r"L\.circle[^;]{0,200}", r"settlement[^<]{0,160}", r"geojson[^<]{0,200}", r"51\.\d{3,}"):
    m = list(re.finditer(pat, txt, re.I)); print("PAT", pat, len(m))
    for x in m[:4]: print("   ", re.sub(r"\s+", " ", txt[max(0, x.start()-120):x.end()+160])[:420])
