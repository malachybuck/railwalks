UA="Railwalks/0.1 (non-commercial; +https://github.com/malachybuck/railwalks)"
curl -sSL -A "$UA" https://transitous.org/api/ | grep -oE '<a [^>]*href="[^"]*"[^>]*>[^<]{0,60}' | grep -iE 'gtfs|dataset|here|wiki|data' 
curl -sSL -A "$UA" https://api.transitous.org/gtfs/ | grep -oE 'gb_[^"<> ]+' | sort -u
curl -sSIL -A "$UA" https://api.transitous.org/gtfs/gb_great-britain.gtfs.zip | grep -iE '^HTTP|length|modified'
curl -sSL -A "$UA" -o gb.zip https://api.transitous.org/gtfs/gb_great-britain.gtfs.zip; ls -la gb.zip; unzip -l gb.zip
for f in agency routes trips stops stop_times calendar calendar_dates feed_info transfers; do echo "== $f"; unzip -p gb.zip $f.txt 2>/dev/null | head -4; done
echo "== route types"; unzip -p gb.zip routes.txt | python3 -c "
import csv,sys,collections as c
print(c.Counter(r['route_type'] for r in csv.DictReader(sys.stdin)))"
echo "== lewes"; unzip -p gb.zip stops.txt | grep -iE 'lewes( |,|\")' | head -12
unzip -p gb.zip stops.txt | grep -iE 'london victoria|9100VICTRI|,VIC,' | head
