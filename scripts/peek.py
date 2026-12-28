import re
from urllib.parse import urljoin
from bs4 import BeautifulSoup
from fetch_swc import make_session, check_robots, fetch, polite_wait, BASE
s = make_session(); check_robots(s)
for kind in ("short-walk", "city-walk"):
    x = BeautifulSoup(fetch(s, f"{BASE}/{kind}/"), "html.parser")
    for r in x.find_all("tr"):
        td = r.find_all("td")
        if len(td) != 9 or not td[3].find("a", href=True): continue
        polite_wait(); u = urljoin(BASE, td[3].a["href"]); h = fetch(s, u)
        print("##", td[2].get("data-text"), "|", td[3].get_text(" ", strip=True), "|", td[0].get_text(strip=True), "|", td[4].get_text(strip=True), "|", td[8].get("data-text", ""))
        if not h: continue
        p = BeautifulSoup(h, "html.parser")
        for row in p.find_all(["tr", "dt"]):
            c = [" ".join(q.get_text(" ").split()) for q in row.find_all(["th", "td"], recursive=False)] or [row.get_text(" ", strip=True), (row.find_next_sibling("dd") or row).get_text(" ", strip=True)]
            if len(c) > 1 and re.match(r"(travel|transport|start|finish|end|out|back|train|getting|by |length|tube|station|return)", c[0].lower()):
                print("   ", c[0][:20], "=", " ".join(c[1:])[:210])
        print("    COORD", sorted(set(re.findall(r"5\d\.\d{3,6}\s*,\s*-?\d\.\d{3,6}", h)))[:3])
