"""Capture dated Open-Meteo runs at shared grid nodes in FireFusion polygons."""
import argparse
import csv
import gzip
import hashlib
import json
import os
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen

from recent_weather_check import UNITS

# Positions chosen by grid intersection, before comparing any forecast errors.
SITES = {
    "+3183-931": ("coastal", -38.5, 143.0),
    "+3239-931": ("coastal", -38.5, 145.5),
    "+3217-916": ("coastal", -38.0, 144.5),
    "+3283-916": ("coastal", -38.0, 147.5),
    "+3161-820": ("inland", -34.5, 142.0),
    "+3217-874": ("inland", -36.5, 144.5),
    "+3261-874": ("inland", -36.5, 146.5),
    "+3172-902": ("inland", -37.5, 142.5),
}
STARTS = [date(2026, month, 1) for month in (5, 7, 9, 11)]
CONTROL_DATE = date(2021, 1, 1)
MODELS = ("icon_global", "ecmwf_ifs025")
DAY = timedelta(days=1)
SOURCE_HASH = "277d4eb05385ccfa1844e363c57c3b53d74cff072d97566eff1842cad77f28f1"
VARIABLES = {"era5_land": ["temperature_2m"],
             "era5": ["dew_point_2m", "precipitation", "wind_speed_10m",
                      "wind_direction_10m", "shortwave_radiation"]}


def verify_polygons(path):
    with gzip.open(path, "rb") as f:
        if hashlib.sha256(f.read()).hexdigest() != SOURCE_HASH:
            raise ValueError("Unrecognised training geometry source")
    result = {}
    with gzip.open(path, "rt", newline="") as f:
        for row in csv.DictReader(f):
            gid = row["grid_id"]
            if gid not in SITES or row["datetime"] != "2021-01-01 00:00":
                continue
            group, lat, lon = SITES[gid]
            geo = json.loads(row[".geo"])
            ring, = geo["coordinates"]
            x, y = zip(*ring)
            w, s, e, n = min(x), min(y), max(x), max(y)
            corners = {(w, s), (w, n), (e, n), (e, s)}
            if (gid in result or geo["type"] != "Polygon" or len(ring) != 5
                    or set(zip(x, y)) != corners or ring[0] != ring[-1]
                    or not (w < lon < e and s < lat < n)
                    or not row["skin_temperature_c"]):
                raise ValueError(f"Invalid site {gid}")
            result[gid] = dict(group=group, point=[lat, lon], bounds_wsen=[w, s, e, n])
    if result.keys() != SITES.keys():
        raise ValueError("Missing FireFusion cell")
    return result


def request_url(model, day):
    single = model in MODELS
    if single:
        base = "https://single-runs-api.open-meteo.com/v1/forecast"
        params = {"run": f"{day - DAY}T00:00"}
    else:
        base = "https://archive-api.open-meteo.com/v1/archive"
        params = {"start_date": day - DAY, "end_date": day + 14 * DAY}
    params.update(latitude=",".join(str(p[1]) for p in SITES.values()),
                  longitude=",".join(str(p[2]) for p in SITES.values()),
                  cell_selection="nearest", elevation=",".join(["nan"] * len(SITES)),
                  timezone="GMT", wind_speed_unit="ms", models=model,
                  hourly=",".join(UNITS if single else VARIABLES[model]))
    return base + "?" + urlencode(params)


def jobs():
    for model in VARIABLES:
        yield model, CONTROL_DATE
    for start in STARTS:
        for model in VARIABLES:
            yield model, start
        for i in range(15):
            for model in MODELS:
                yield model, start + i * DAY


def check_sites(records, model, day):
    if len(records) != len(SITES):
        raise ValueError("Location count changed")
    for i, (record, (_, lat, lon)) in enumerate(zip(records, SITES.values())):
        dy, dx = record["latitude"] - lat, record["longitude"] - lon
        # Retain November ICON as a separate grid-shift diagnostic only.
        limit = 0.15 if model == "icon_global" and day.month == 11 else 0
        if (record.get("location_id", 0) != i or record["utc_offset_seconds"] != 0
                or not (abs(dy) <= limit and abs(dx) <= limit)):
            raise ValueError(f"Position or UTC mismatch for location {i}")


def get(url):
    for attempt in range(3):
        try:
            with urlopen(url, timeout=45) as response:
                return json.load(response)
        except (URLError, TimeoutError) as exc:
            if isinstance(exc, HTTPError) and exc.code < 500:
                raise
            if attempt == 2:
                raise
            time.sleep(3 * (attempt + 1))


def save_capture(file, url, records):
    """Publish a complete capture once. Interrupted writes must not become cache hits."""
    payload = dict(url=url, retrieved_utc=datetime.now(timezone.utc).isoformat(), data=records)
    encoded = json.dumps(payload, allow_nan=False, separators=(",", ":")).encode()
    file.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=file.parent) as tmp:
        tmp.write(gzip.compress(encoded, mtime=0))
        tmp.flush()
        os.link(tmp.name, file)


def capture(folder, model, day, fetch=False):
    url = request_url(model, day)
    file = folder / f"{model}-{day}.json.gz"
    if fetch and not file.exists():
        records = get(url)
        check_sites(records, model, day)
        save_capture(file, url, records)
        time.sleep(1.1)
    with gzip.open(file, "rt", encoding="utf-8") as f:
        payload = json.load(f)
    if payload["url"] != url:
        raise ValueError(f"Request mismatch in {file}")
    check_sites(payload["data"], model, day)
    return payload["data"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("geometry", type=Path)
    parser.add_argument("--fetch", action="store_true", help="Fetch missing captures only")
    args = parser.parse_args()
    sites = verify_polygons(args.geometry)
    args.folder.mkdir(parents=True, exist_ok=True)
    for source, valid_date in jobs():
        capture(args.folder, source, valid_date, args.fetch)
        print(source, valid_date, len(sites), flush=True)
