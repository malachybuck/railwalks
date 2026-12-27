"""
Prints a short outline of the Saturday Walkers Club list page: headings,
regions, station codes and a few sample rows. Useful if the layout changes.
Text is cut short, because this output appears in a public log.
"""

from collections import Counter
from pathlib import Path

from bs4 import BeautifulSoup

soup = BeautifulSoup(Path("cache/swc/walk_list.html").read_text(encoding="utf-8"), "html.parser")
rows = [tr for tr in soup.find_all("tr") if tr.find("td") and tr.find("a", href=True)]
print("HEADINGS:", [th.get_text(" ", strip=True) for th in soup.find_all("th")][:30])
print("ROWS:", len(rows), "CELLS PER ROW:", Counter(len(r.find_all("td")) for r in rows))
print("REGIONS:", Counter(r.find("td").get_text(strip=True) for r in rows))
print("LAST CELL:", Counter(w for r in rows for w in r.find_all("td")[-1].get_text(" ", strip=True).split()))
for sel in soup.find_all("select"):
    print("SELECT:", [(o.get("value"), o.get_text(strip=True)[:30]) for o in sel.find_all("option")][:60])
for r in rows[::60]:
    print("SAMPLE:", [(td.get("data-text", "-")[:60], td.get_text(" ", strip=True)[:45]) for td in r.find_all("td")])
print("TITLES:", " ; ".join(r.find("a", href=True).get_text(" ", strip=True) for r in rows))
