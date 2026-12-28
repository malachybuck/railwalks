import re, sys
from collections import Counter
from urllib.parse import urljoin, urlparse
from bs4 import BeautifulSoup
from fetch_swc import make_session, check_robots, fetch, polite_wait, BASE, LIST_URL
s = make_session(); check_robots(s)
html = fetch(s, LIST_URL); soup = BeautifulSoup(html, "html.parser")
inrows = {id(a) for tr in soup.find_all("tr") for a in tr.find_all("a")}
nav = {}
for a in soup.find_all("a", href=True):
    if id(a) not in inrows: nav.setdefault(urljoin(LIST_URL, a["href"]), a.get_text(" ", strip=True)[:50])
for u, t in nav.items():
    if "walkingclub" in u: print("NAV", u, "|", t)
seen = 0
for u, t in nav.items():
    p = urlparse(u)
    if "walkingclub.org.uk" in p.netloc and not p.query and not p.fragment and re.search(r"short|city|cities|evening|london", (p.path + t).lower()) and seen < 7:
        seen += 1; polite_wait(); h = fetch(s, u)
        if not h: continue
        x = BeautifulSoup(h, "html.parser"); rows = [r for r in x.find_all("tr") if r.find("td") and r.find("a", href=True)]
        print("PAGE", u, "| title:", x.title and x.title.get_text(strip=True)[:90], "| rows", len(rows), Counter(len(r.find_all("td")) for r in rows))
        print("  HEAD", [c.get_text(" ", strip=True) for c in x.find_all("th")][:12])
        for r in rows[:3] + rows[len(rows)//2:len(rows)//2+3]: print("  ROW", [(c.get("data-text", "-")[:25], c.get_text(" ", strip=True)[:40]) for c in r.find_all("td")], r.find("a", href=True)["href"])
