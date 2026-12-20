"""Find training rectangles containing both a shared half-degree node and its ICON neighbour."""
import argparse
import csv
import gzip
import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode

from capture_matched import DAY, MODELS, VARIABLES, get, verify_polygons
from capture_summer import DEC, END, ICON, NOV, days, url_for


def rectangles(geometry):
    verify_polygons(geometry)  # Verifies the complete uncompressed source hash.
    boxes = {}
    with gzip.open(geometry, "rt", newline="") as f:
        for row in csv.DictReader(f):
            if row["datetime"] != "2021-01-01 00:00" or not row["skin_temperature_c"]:
                continue
            geom = json.loads(row[".geo"])
            if geom["type"] != "Polygon" or len(geom["coordinates"]) != 1:
                continue
            ring = geom["coordinates"][0]
            xs, ys = zip(*ring)
            w, s, e, n = min(xs), min(ys), max(xs), max(ys)
            if (len(ring) == 5 and ring[0] == ring[-1]
                    and set(zip(xs, ys)) == {(w, s), (w, n), (e, s), (e, n)}
                    and all(x == a or y == b for (x, y), (a, b) in zip(ring, ring[1:]))):
                boxes[row["grid_id"]] = (w, s, e, n)
    return boxes


def inside(box, y, x):
    w, s, e, n = box
    return w < x < e and s < y < n


def candidates(boxes):
    result = {}
    for cell, box in boxes.items():
        w, s, e, n = box
        point = (round(s+n)/2, round(w+e)/2)
        if inside(box, *point):
            result[cell] = point
    return result


def query(model, day, points, probe=False):
    base, params = url_for(model, day).split("?")
    p = dict(parse_qsl(params))
    p.update(latitude=",".join(str(y) for y, x in points),
             longitude=",".join(str(x) for y, x in points),
             elevation=",".join(["nan"] * len(points)))
    if probe:
        p["hourly"] = "temperature_2m"
    return base + "?" + urlencode(p)


def survey(folder, boxes, day, fetch=False):
    targets = candidates(boxes)
    url = query(ICON, day, targets.values(), True)
    path = folder / f"survey-{day}.json.gz"
    if fetch and not path.exists():
        data = get(url)
        with gzip.open(path, "xt") as f:
            json.dump(dict(url=url, data=data), f, allow_nan=False)
    with gzip.open(path, "rt") as f:
        payload = json.load(f)
    data = payload["data"]
    if payload["url"] != url or len(data) != len(targets):
        raise ValueError("Survey mismatch")
    matches = {}
    for i, (cell, record) in enumerate(zip(targets, data)):
        if record.get("location_id", 0) != i or record["utc_offset_seconds"] != 0:
            raise ValueError("Survey order or timezone changed")
        point = record["latitude"], record["longitude"]
        if inside(boxes[cell], *point):
            matches[cell] = (targets[cell], point)
    return matches


def repeat_jobs():
    for start in (NOV, NOV + 15 * DAY, DEC, DEC + 15 * DAY):
        for model in VARIABLES:
            yield model, start
    for day in days(NOV, END):
        for model in MODELS:
            yield model, day


def repeat(folder, targets, model, day, fetch=False):
    url = query(model, day, [v[0] for v in targets.values()])
    path = folder / f"repeat-{model}-{day}.json.gz"
    if fetch and not path.exists():
        data = get(url)
        with gzip.open(path, "xt") as f:
            json.dump(dict(url=url, retrieved_utc=datetime.now(timezone.utc).isoformat(),
                           data=data), f, allow_nan=False)
        time.sleep(1.2)
    with gzip.open(path, "rt") as f:
        payload = json.load(f)
    if payload["url"] != url:
        raise ValueError("Repeat request mismatch")
    return payload["data"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("geometry", type=Path)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    boxes = rectangles(args.geometry)
    print(len(boxes), len(candidates(boxes)), flush=True)
    targets = survey(args.folder, boxes, NOV, args.fetch)
    if not targets or targets != survey(args.folder, boxes, DEC, args.fetch):
        raise ValueError("No stable survey")

    def run(job):
        records = repeat(args.folder, targets, *job, args.fetch)
        print(*job, len(records), flush=True)

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(run, repeat_jobs()))
