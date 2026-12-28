"""For walks that could use one of several stations, count which one the walk's own page names."""
import re, time
import pandas as pd, requests
from bs4 import BeautifulSoup
from fetch_swc import make_session, check_robots, fetch, polite_wait
r = pd.read_csv("data/review.csv"); s = make_session(); check_robots(s)
names = sorted(pd.read_csv("data/stations.csv").query("kind=='rail'").name.unique(), key=len, reverse=True)
for w in r[r.reason.str.startswith("could be")].itertuples():
    html = fetch(s, w.url)
    text = " ".join(BeautifulSoup(html or "", "html.parser").get_text(" ").split())
    cands = {p for x in w.reason[9:].split(" / ") for p in x.split(" to ")}
    print(f"## {w.id} | {w.title} | {w.reason[9:]}")
    print("  counts:", {c: len(re.findall(re.escape(c.split(' (')[0]), text)) for c in sorted(cands)})
    for row in BeautifulSoup(html or "", "html.parser").find_all("tr"):
        cells = list(row.stripped_strings)
        if cells and cells[0] in ("Travel", "Transport", "Length"):
            t = " ".join(cells[1:])
            for m in list(re.finditer(r"station|return to|ticket", t))[:5]:
                print("   ", cells[0], "…" + t[max(0, m.start() - 55):m.end() + 35] + "…")
    polite_wait()
