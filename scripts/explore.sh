UA="Railwalks/0.1 (non-commercial; +https://github.com/malachybuck/railwalks)"
U=https://api.transitous.org/gtfs/gb_national-rail.gtfs.zip
curl -sSIL -A "$UA" $U | grep -iE '^HTTP|length|modified'
curl -sSL -A "$UA" -o gb.zip $U; unzip -l gb.zip
for f in agency trips stops stop_times calendar calendar_dates feed_info transfers routes; do echo "== $f"; unzip -p gb.zip $f.txt 2>/dev/null | head -4; done
curl -sSL -A "$UA" https://raw.githubusercontent.com/public-transport/transitous/main/feeds/gb.json
python3 - <<'P'
import csv,io,zipfile,collections as c
z=zipfile.ZipFile('gb.zip'); R=lambda f:csv.DictReader(io.TextIOWrapper(z.open(f+'.txt'),'utf-8-sig'))
print('types',c.Counter(r['route_type'] for r in R('routes')))
st=list(R('stops')); print(len(st)); print([s for s in st if 'lewes' in s['stop_name'].lower() or s['stop_name'].lower().startswith('london victoria')][:9])
if 'calendar.txt' in z.namelist():
    cal=list(R('calendar')); print('range',min(x['start_date'] for x in cal),max(x['end_date'] for x in cal))
if 'calendar_dates.txt' in z.namelist():
    d=c.Counter(x['date']+':'+x['exception_type'] for x in R('calendar_dates')); print('dates',min(d),max(d),len(d))
import json
nap=list(csv.DictReader(open('data/stations.csv')))
print('tram/ug sample',[ (s['stop_id'],s['stop_name']) for s in st[::300]])
P
