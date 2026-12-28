"""
Works out which county each railway station is in, using postcodes.io (free, open
data). Saves data/areas.csv. Only looks up stations it hasn't seen before.
"""

from pathlib import Path

import pandas as pd
import requests

OUT = Path("data/areas.csv")
# Districts that aren't under a county council, mapped to the county people know.
COUNTIES = {
    "Bedfordshire": "Bedford, Central Bedfordshire, Luton",
    "Berkshire": "Bracknell Forest, Reading, Slough, West Berkshire, Windsor and Maidenhead, Wokingham",
    "Buckinghamshire": "Buckinghamshire, Milton Keynes",
    "Cambridgeshire": "Peterborough", "Cheshire": "Cheshire East, Cheshire West and Chester, Halton, Warrington",
    "Cornwall": "Cornwall, Isles of Scilly", "Cumbria": "Cumberland, Westmorland and Furness",
    "Derbyshire": "Derby", "Devon": "Plymouth, Torbay",
    "Dorset": "Dorset",
    "County Durham": "County Durham, Darlington, Hartlepool, Stockton-on-Tees",
    "East Riding": "East Riding of Yorkshire",
    "East Sussex": "Brighton and Hove", "Essex": "Southend-on-Sea, Thurrock",
    "Gloucestershire": "South Gloucestershire",
    "Greater Manchester": "Bolton, Bury, Manchester, Oldham, Rochdale, Salford, Stockport, Tameside, Trafford, Wigan",
    "Hampshire": "Portsmouth, Southampton", 
    "Isle of Wight": "Isle of Wight", "Kent": "Medway",
    "Lancashire": "Blackburn with Darwen, Blackpool", "Leicestershire": "Leicester",
    "Lincolnshire": "North Lincolnshire, North East Lincolnshire",
    "Merseyside": "Knowsley, Liverpool, Sefton, St. Helens, Wirral",
    "Northamptonshire": "North Northamptonshire, West Northamptonshire",
    "Northumberland": "Northumberland",
    "North Yorkshire": "North Yorkshire, York, Middlesbrough, Redcar and Cleveland",
    "Nottinghamshire": "Nottingham", "Rutland": "Rutland",
    "Shropshire": "Shropshire, Telford and Wrekin",
    "Somerset": "Somerset, Bath and North East Somerset, North Somerset",
    "South Yorkshire": "Barnsley, Doncaster, Rotherham, Sheffield", "Staffordshire": "Stoke-on-Trent",
    "Tyne and Wear": "Gateshead, Newcastle upon Tyne, North Tyneside, South Tyneside, Sunderland",
    "West Midlands": "Birmingham, Coventry, Dudley, Sandwell, Solihull, Walsall, Wolverhampton",
    "West Yorkshire": "Bradford, Calderdale, Kirklees, Leeds, Wakefield",
    "Wiltshire": "Wiltshire, Swindon",
}
# These have commas in their official names.
WHOLE = {"Bristol, City of": "Bristol", "Bournemouth, Christchurch and Poole": "Dorset",
         "Kingston upon Hull, City of": "East Riding", "Herefordshire, County of": "Herefordshire"}
DISTRICT = {d: c for c, ds in COUNTIES.items() for d in ds.split(", ")} | WHOLE


def area(p):
    if p["country"] in ("Scotland", "Wales"):
        return p["country"]
    if p["region"] == "London":
        return "London"
    return p["admin_county"] or DISTRICT.get(p["admin_district"], "")


def main():
    st = pd.read_csv("data/stations.csv").query("kind == 'rail'")
    known = pd.read_csv(OUT, keep_default_na=False) if OUT.exists() else pd.DataFrame(columns=["code", "area"])
    todo = st[~st["code"].isin(known["code"])]
    rows, odd = [], set()
    for i in range(0, len(todo), 100):
        part = todo.iloc[i:i + 100]
        r = requests.post("https://api.postcodes.io/postcodes", timeout=60, json={"geolocations": [
            {"longitude": a.lon, "latitude": a.lat, "radius": 2000, "limit": 1} for a in part.itertuples()]})
        r.raise_for_status()
        for a, res in zip(part.itertuples(), r.json()["result"]):
            p = (res["result"] or [None])[0]
            name = area(p) if p else ""
            if p and not name:
                odd.add(p["admin_district"])
            rows.append({"code": a.code, "area": name})
    out = pd.concat([known, pd.DataFrame(rows)]) if rows else known
    out.sort_values("code").to_csv(OUT, index=False)
    print(f"{len(out)} stations, {(out['area'] == '').sum()} without an area; districts to add: {sorted(odd)}")


if __name__ == "__main__":
    main()
