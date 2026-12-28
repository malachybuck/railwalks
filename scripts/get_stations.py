"""
Step 2: build the master station list.

Downloads the national NaPTAN stops file (free, no account needed),
keeps only active railway stations and Tube/DLR/tram stations,
tidies the names and saves a small file: data/stations.csv

Run:  pip install pandas requests
      python scripts/get_stations.py
"""

import math
import re
import sys
from pathlib import Path

import pandas as pd
import requests

NAPTAN_URL = "https://naptan.api.dft.gov.uk/v1/access-nodes?dataFormat=csv"
OUT_DIR = Path("data")
RAW_FILE = OUT_DIR / "naptan_raw.csv"   # cached copy so re-runs don't re-download
OUT_FILE = OUT_DIR / "stations.csv"
MIN_RAIL_STATIONS = 2000

# RLY = railway station, MET = Tube / DLR / tram / metro station
# (both are the "access area" record, i.e. one row per station, not per entrance or platform)
KEEP_TYPES = {"RLY": "rail", "MET": "metro"}

# Suffixes NaPTAN adds to station names, which we strip for display and matching
NAME_SUFFIXES = [
    r" Rail Station$", r" Railway Station$", r" Underground Station$",
    r" DLR Station$", r" Tram Stop$", r" Metro Station$", r" Station$",
]


def download(force=False):
    OUT_DIR.mkdir(exist_ok=True)
    if RAW_FILE.exists() and not force:
        print(f"Using cached {RAW_FILE} (delete it to re-download)")
        return
    print("Downloading NaPTAN (about 100 MB, may take a minute)...")
    r = requests.get(NAPTAN_URL, timeout=300)
    r.raise_for_status()
    RAW_FILE.write_bytes(r.content)
    print(f"Saved {RAW_FILE}")


def clean_name(name):
    for suffix in NAME_SUFFIXES:
        if re.search(suffix, name):       # only once, or Battersea Power Station loses its "Station"
            return re.sub(suffix, "", name).strip()
    return name.strip()


def metro_kind(original_name, stop_type):
    if stop_type == "RLY":
        return "rail"
    n = original_name.lower()
    if "underground" in n:
        return "underground"
    if "dlr" in n:
        return "dlr"
    if "tram" in n:
        return "tram"
    return "metro"


def merge_repeats(df, max_km=1.0):
    """Big stations have several records (Clapham Junction has five). Keep one row
    for each group with the same name and type within max_km of each other,
    listing every code in all_codes."""
    keep = []
    for _, group in df.sort_values("code").groupby(["name", "kind"], sort=False):
        places = []
        for row in group.to_dict("records"):
            for place in places:
                km = math.hypot((row["lat"] - place["lat"]) * 111,
                                (row["lon"] - place["lon"]) * 111 * math.cos(math.radians(row["lat"])))
                if km <= max_km:
                    place["all_codes"] += " " + row["code"]
                    break
            else:
                places.append({**row, "all_codes": row["code"]})
        keep += places
    return pd.DataFrame(keep)


def build():
    df = pd.read_csv(RAW_FILE, dtype=str, low_memory=False)

    df = df[df["StopType"].isin(KEEP_TYPES)]
    df = df[df["Status"].str.lower().eq("active")]

    out = pd.DataFrame({
        "code": df["ATCOCode"],
        "name": df["CommonName"].map(clean_name),
        "naptan_name": df["CommonName"],
        "kind": [metro_kind(n, t) for n, t in zip(df["CommonName"], df["StopType"])],
        "locality": df.get("LocalityName"),
        "lat": pd.to_numeric(df["Latitude"], errors="coerce").round(5),
        "lon": pd.to_numeric(df["Longitude"], errors="coerce").round(5),
    })

    missing = out["lat"].isna() | out["lon"].isna()
    if missing.any():
        print(f"Dropping {missing.sum()} stations with no coordinates")
        out = out[~missing]

    # Base name without bracketed area, e.g. "Gillingham (Kent)" -> "Gillingham".
    # Walk websites usually write the base name, so matching uses this.
    out["base_name"] = out["name"].str.replace(r"\s*\(.*?\)", "", regex=True).str.strip()

    out = merge_repeats(out)

    # Flag names shared by more than one station (e.g. Gillingham, Kent vs Dorset)
    # so the matching step knows to check location, not just the name.
    rail_names = out[out["kind"] == "rail"]["base_name"]
    dupes = set(rail_names[rail_names.duplicated(keep=False)])
    out["shared_name"] = out["base_name"].isin(dupes) & (out["kind"] == "rail")

    # The real file has roughly 2,500+ railway stations. Far fewer means a bad download.
    rail_count = int((out["kind"] == "rail").sum())
    if rail_count < MIN_RAIL_STATIONS:
        sys.exit(f"Only {rail_count} railway stations found, so something is wrong. Not saving.")

    out = out.sort_values(["kind", "name"]).reset_index(drop=True)
    out.to_csv(OUT_FILE, index=False)

    print(f"\nSaved {len(out)} stations to {OUT_FILE}")
    print(out["kind"].value_counts().to_string())
    print(f"\nRail station names used more than once: {len(dupes)}")
    if dupes:
        print("  e.g. " + ", ".join(sorted(dupes)[:10]))


if __name__ == "__main__":
    download()
    build()
