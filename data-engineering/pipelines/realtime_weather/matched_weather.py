"""Paired diagnostic, offline only. Never constructs a FireFusion prediction."""
import argparse
import csv
import gzip
import hashlib
import json
import math
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from statistics import fmean

from capture_matched import (CONTROL_DATE, DAY, MODELS, SITES, STARTS, VARIABLES,
                             capture, verify_polygons)
from recent_weather_check import UNITS, number

FIELDS = ("air_c", "dew_c", "precip_mm_12h", "u_ms", "v_ms", "solar_proxy_mj_m2")
ERA_HASH = "24f6ab82c078fd77f351a676abb8aa86021e76bcb9453a134ca5c805e144c9ad"


def series_for_day(record, model, day, base):
    # Require exactly the contiguous timestamps used, plus the solar warm-up.
    offset = (day - base).days * 24
    series = record["hourly"]
    start = datetime.combine(day, datetime.min.time())
    stamps = [(start + timedelta(hours=i)).isoformat(timespec="minutes") for i in range(-23, 24)]
    span = slice(offset - 23, offset + 24)
    if series["time"][span] != stamps or record["utc_offset_seconds"] != 0:
        raise ValueError(f"Unexpected UTC hours for {model} {day}")
    result = {}
    for name in VARIABLES.get(model, UNITS):
        if record["hourly_units"][name] != UNITS[name]:
            raise ValueError(f"Wrong units for {name}")
        # Only the solar calculation needs readings before the valid day.
        values = series[name][span]
        used = values if name == "shortwave_radiation" else values[23:]
        if len(values) != 47 or not all(map(number, used)):
            raise ValueError(f"Incomplete {name} in {model} for {day}")
        if name in ("wind_speed_10m", "shortwave_radiation") and min(used) < 0:
            raise ValueError(f"Negative {name}")
        if name == "wind_direction_10m" and not all(0 <= x <= 360 for x in used):
            raise ValueError("Invalid direction")
        result[name] = values
    return result


def half_days(data, *, quarantine=False):
    # Index 23 is 00 UTC. At 00 close the previous day, then restart at 01.
    flux = data["shortwave_radiation"]
    energy = [sum(flux[:24])] + [sum(flux[24:i + 1]) for i in range(24, 47)]
    output = []
    for shift in (0, 12):
        span = slice(23 + shift, 35 + shift)
        if min(data["precipitation"][span]) < 0:
            if not quarantine:
                raise ValueError("Negative precipitation")
            output.append(None)
            continue
        wind = list(zip(data["wind_speed_10m"][span], data["wind_direction_10m"][span]))
        row = dict(air_c=fmean(data["temperature_2m"][span]),
                   dew_c=fmean(data["dew_point_2m"][span]),
                   precip_mm_12h=round(sum(data["precipitation"][span]), 6),
                   u_ms=fmean(-s * math.sin(math.radians(d)) for s, d in wind),
                   v_ms=fmean(-s * math.cos(math.radians(d)) for s, d in wind),
                   solar_proxy_mj_m2=fmean(energy[shift:shift + 12]) * .0036)
        # Symmetric conversion back to the exporter's mean hourly amount in metres.
        row["mean_hourly_precip_m"] = row["precip_mm_12h"] / 12000
        if "surface_temperature" in data:
            row["surface_proxy_c"] = fmean(data["surface_temperature"][span])
        output.append(row)
    return output


def references(folder, start):
    return {name: capture(folder, name, start) for name in VARIABLES}


def ref_windows(ref, index, day, start):
    source = {}
    for name, records in ref.items():
        source.update(series_for_day(records[index], name, day, start - DAY))
    return half_days(source)


def rain_class(mm):
    if mm >= 5:
        return "wet_5plus"
    if mm >= 1:
        return "wet_1_to_5"
    return "dry" if mm == 0 else "trace"


def distance(point, source):
    y, x = map(math.radians, point)
    b, a = map(math.radians, source)
    h = math.sin((y-b)/2)**2 + math.cos(y)*math.cos(b)*math.sin((x-a)/2)**2
    return round(12742 * math.asin(math.sqrt(h)), 3)


def collect(folder, sites):
    rows, grids, exclusions = [], {}, []
    for start in STARTS:
        cohort = "november_shift" if start.month == 11 else "matched"
        ref = references(folder, start)
        for day_index in range(15):
            day = start + day_index * DAY
            forecasts = {m: capture(folder, m, day) for m in MODELS}
            for index, (gid, (group, lat, lon)) in enumerate(SITES.items()):
                w, s, e, n = sites[gid]["bounds_wsen"]
                estimates, grid, negatives = {}, {}, {}
                for model, records in (ref | forecasts).items():
                    data = records[index]
                    point = [data["latitude"], data["longitude"]]
                    grid[model] = dict(point=point, elevation=data.get("elevation"),
                                       offset_km=distance((lat, lon), point),
                                       inside=w < point[1] < e and s < point[0] < n)
                    if model in MODELS:
                        series = series_for_day(data, model, day, day - DAY)
                        estimates[model] = half_days(series, quarantine=cohort == "november_shift")
                        negatives[model] = {h: x for h, x in enumerate(series["precipitation"][23:])
                                            if x < 0}
                grid_id = f"{start:%Y-%m}/{gid}"
                if grids.setdefault(grid_id, grid) != grid:
                    raise ValueError(f"Grid changed within block {grid_id}")
                if cohort == "matched" and not all(
                        g["inside"] and g["point"] == [lat, lon] for g in grid.values()):
                    raise ValueError("Off-grid observation in matched set")
                for i, actual in enumerate(ref_windows(ref, index, day, start)):
                    if any(estimates[m][i] is None for m in MODELS):
                        excluded = {m: {h: x for h, x in bad.items() if h // 12 == i}
                                    for m, bad in negatives.items()}
                        exclusions.append(dict(cell=gid, start=f"{day}T{i*12:02}:00Z",
                                               negative_precip_mm_by_utc_hour=excluded))
                        continue
                    rows.append(dict(cohort=cohort, cell=gid, group=group,
                                     start=f"{day}T{i*12:02}:00Z", run=f"{day-DAY}T00:00Z",
                                     rain=rain_class(actual["precip_mm_12h"]), reference=actual,
                                     **{m: estimates[m][i] for m in MODELS}))
    return rows, grids, exclusions


def errors(values):
    magnitudes = sorted(map(abs, values))
    return dict(mae=round(fmean(magnitudes), 6), bias=round(fmean(values), 6),
                p90_abs=round(magnitudes[math.ceil(.9 * len(values)) - 1], 6))


def score(rows):
    result = {"n": len(rows)}
    for model in MODELS:
        result[model] = {field: errors([r[model][field] - r["reference"][field] for r in rows])
                         for field in FIELDS}
        for threshold in (1, 5):
            counts = dict(hit=0, miss=0, false_alarm=0, correct_negative=0)
            for row in rows:
                observed = row["reference"]["precip_mm_12h"] >= threshold
                predicted = row[model]["precip_mm_12h"] >= threshold
                label = ("hit" if predicted else "miss") if observed else (
                    "false_alarm" if predicted else "correct_negative")
                counts[label] += 1
            result[model][f"rain_{threshold}mm"] = counts
    result["surface_disagreement_c"] = errors([
        r[MODELS[0]]["surface_proxy_c"] - r[MODELS[1]]["surface_proxy_c"] for r in rows])
    return result


def summarize(rows):
    groups = defaultdict(list)
    for r in rows:
        labels = ["overall", r["rain"], r["group"], r["start"][:7], r["cell"],
                  r["start"][11:13] + "UTC"]
        if r["rain"].startswith("wet_"):
            labels.extend(["wet", r["group"] + "_wet"])
        for label in labels:
            groups[r["cohort"] + "/" + label].append(r)
    return {key: score(group) for key, group in sorted(groups.items())}


def control(folder, geometry):
    # Check the point-reference method on the recovered FireFusion export day.
    columns = {"era5": ["dewpoint_temperature_2m_c", "total_precipitation",
                        "u_component_of_wind_10m", "v_component_of_wind_10m"],
               "era5land": ["temperature_2m_c", "surface_solar_radiation_downwards",
                            "skin_temperature_c"]}
    products = {}
    for name, fields in columns.items():
        path = geometry / (name + ".csv.gz")
        if name == "era5":
            with gzip.open(path) as f:
                if hashlib.sha256(f.read()).hexdigest() != ERA_HASH:
                    raise ValueError("Changed control export")
        with gzip.open(path, "rt", newline="") as stream:
            products[name] = {(r["grid_id"], r["datetime"]): [float(r[f]) for f in fields]
                              for r in csv.DictReader(stream) if r["grid_id"] in SITES}
    ref = references(folder, CONTROL_DATE)
    diffs = defaultdict(list)
    for index, gid in enumerate(SITES):
        for i, row in enumerate(ref_windows(ref, index, CONTROL_DATE, CONTROL_DATE)):
            key = gid, f"{CONTROL_DATE} {12*i:02}:00"
            dew, rain, u, v = products["era5"][key]
            air, solar, skin = products["era5land"][key]
            actual = [air, dew, rain * 12000, u, v, solar / 1e6]
            if not all(map(number, actual + [skin])) or solar == 9999:
                raise ValueError("Missing control field")
            for field, value in zip(FIELDS, actual):
                diffs[field].append(row[field] - value)
    return {k: errors(v) for k, v in diffs.items()}


def main(folder, geometry):
    sites = verify_polygons(geometry / "era5land.csv.gz")
    rows, grids, exclusions = collect(folder, sites)
    return dict(scope="Retrospective weather comparison, no prediction", sites=sites, grids=grids,
                archive_minus_export_2021=control(folder, geometry), scores=summarize(rows),
                exclusions=exclusions, windows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("geometry", type=Path)
    args = parser.parse_args()
    print(json.dumps(main(args.folder, args.geometry), allow_nan=False, separators=(",", ":")))
