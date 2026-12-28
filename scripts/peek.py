import requests, collections, re
from bs4 import BeautifulSoup
UA={"User-Agent":"RailWalksIndex/0.1 (non-commercial walk directory; +https://github.com/malachybuck/railwalks)"}
r=requests.get("https://beta.slowways.org/user/waylist/station-to-station-slowways/14706",headers=UA,timeout=300)
print("STATUS",r.status_code,len(r.text),r.url)
s=BeautifulSoup(r.text,"html.parser")
print("TITLE",s.title and s.title.get_text(strip=True))
for t in s.find_all("table"): print("TABLE",t.get("id"),t.get("class"),len(t.find_all("tr")),[h.get_text(" ",strip=True) for h in t.find_all("th")][:12])
rows=[x for x in s.find_all("tr") if x.find("td")]
for x in rows[:4]+rows[500:502]: print("ROW",re.sub(r"\s+"," ",str(x))[:1500])
print("HEAD",re.sub(r"\s+"," ",s.get_text(" "))[:1500])
print("SCRIPTS",[x.get("src") for x in s.find_all("script") if x.get("src")])
