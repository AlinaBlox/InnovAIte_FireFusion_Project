import argparse
import csv
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[2] / "src/data/bushfire"
WEATHER_FIELDS = (
    "era5land_temperature_2m_c",
    "era5_dewpoint_temperature_2m_c",
    "era5_total_precipitation",
    "era5_u_component_of_wind_10m",
    "era5_v_component_of_wind_10m",
    "era5land_surface_solar_radiation_downwards",
    "era5land_skin_temperature_c",
)
MISSING = {"", "na", "nan", "null", "none", "n/a", "<na>", "#n/a", "#na",
           "#n/a n/a", "-nan", "1.#ind", "-1.#ind", "1.#qnan", "-1.#qnan"}
STEP = timedelta(hours=12)
INPUT_STEPS = 30
HORIZONS = (1, 2, 6, 14)


def polygon_bounds(value):
    points = [point for ring in json.loads(value)["coordinates"] for point in ring]
    longitudes = [float(point[0]) for point in points]
    latitudes = [float(point[1]) for point in points]
    return min(longitudes), min(latitudes), max(longitudes), max(latitudes)


def read_weather(path):
    # Each timestamp holds one byte per encountered cell: absent, all NA, or data.
    states = defaultdict(bytearray)
    time_cache = {}
    geometry_cache = {}
    cells = {}
    row_count = invalid = duplicates = duplicates_with_different_validity = 0
    with path.open(newline="") as source:
        reader = csv.reader(source)
        header = next(reader)
        date_col, geo_col = (header.index(name) for name in ("datetime", ".geo"))
        features = [header.index(name) for name in WEATHER_FIELDS]
        for row_count, row in enumerate(reader, 1):
            if row_count % 2_000_000 == 0:
                print(f"{row_count:,} weather rows scanned", file=sys.stderr, flush=True)
            raw_time = row[date_col]
            if raw_time not in time_cache:
                time_cache[raw_time] = datetime.fromisoformat(raw_time)
            time = time_cache[raw_time]
            row_states = states[time]
            geometry = row[geo_col]
            if geometry not in geometry_cache:
                try:
                    bounds = polygon_bounds(geometry)
                except (KeyError, ValueError, TypeError, IndexError):
                    geometry_cache[geometry] = None
                else:
                    geometry_cache[geometry] = cells.setdefault(bounds[:2], (len(cells), bounds))
            cell = geometry_cache[geometry]
            if cell is None:
                invalid += 1
                continue
            cell_id = cell[0]
            if len(row_states) <= cell_id:
                row_states.extend(bytes(cell_id + 1 - len(row_states)))
            value = 1
            for column in features:
                if row[column].strip().lower() not in MISSING:
                    float(row[column])
                    value = 2
                    break
            if row_states[cell_id]:
                duplicates += 1
                duplicates_with_different_validity += row_states[cell_id] != value
            row_states[cell_id] = value

    timestamps = sorted(states)
    if any(end - start != STEP for start, end in zip(timestamps, timestamps[1:])):
        raise ValueError("Weather timestamps must be a gap-free sequence at 12-hour intervals.")
    if any(time.tzinfo is not None for time in timestamps):
        raise ValueError("Expected timezone-naive timestamps representing UTC.")
    longitudes = {lon: index for index, lon in enumerate(sorted({lon for lon, _ in cells}))}
    latitudes = {lat: index for index, lat in enumerate(sorted({lat for _, lat in cells}))}
    grid = {(longitudes[lon], latitudes[lat]): cell for (lon, lat), cell in cells.items()}
    valid = bytearray(len(cells))
    weather_counts = []
    for timestamp in timestamps:
        row_states = states[timestamp]
        weather_counts.append(row_states.count(2))
        for cell_id, value in enumerate(row_states):
            if value == 2:
                valid[cell_id] = 1
    metadata = {
        "weather_rows": row_count,
        "weather_distinct_raw_times": len(time_cache),
        "weather_invalid_geometries": invalid,
        "weather_duplicate_cell_times": duplicates,
        "weather_duplicate_changes_validity": duplicates_with_different_validity,
        "extent_lon_lat": [
            min(cell[1][0] for cell in cells.values()),
            min(cell[1][1] for cell in cells.values()),
            max(cell[1][2] for cell in cells.values()),
            max(cell[1][3] for cell in cells.values()),
        ],
        "grid_rows": len(latitudes),
        "grid_columns": len(longitudes),
        "cells_with_geometry": len(grid),
        "valid_cells": valid.count(1),
        "weather_valid_cell_times": sum(weather_counts),
        "min_weather_cells_per_time": min(weather_counts),
        "max_weather_cells_per_time": max(weather_counts),
        "first_time": timestamps[0].isoformat(),
        "last_time": timestamps[-1].isoformat(),
        "timestamps": len(timestamps),
    }
    return timestamps, states, grid, valid, metadata


def read_detections(path, timestamps):
    times = {time: index for index, time in enumerate(timestamps)}
    detections = []
    years = Counter()
    outside_time = 0
    with path.open(newline="") as source:
        for row in csv.DictReader(source):
            date = datetime.fromisoformat(row["datetime"])
            daynight = int(row["daynight"])
            if daynight not in (0, 1) or date.time() != datetime.min.time():
                raise ValueError("Expected daily satellite dates and daynight of 0 or 1.")
            if row["is_burning"] != "1":
                raise ValueError("Expected the detection export to contain positive rows only.")
            years[date.year] += 1
            time = times.get(date + daynight * STEP)
            if time is None:
                outside_time += 1
            else:
                detections.append((time, int(row["cell_x"]), int(row["cell_y"]),
                                   float(row["longitude"]), float(row["latitude"])))
    return detections, {"detection_rows_by_year": years, "outside_weather_time": outside_time}


def place_detections(detections, weather, y_offset):
    timestamps, states, grid, valid, metadata = weather
    positives = [set() for _ in timestamps]
    distance_km = []
    counts = Counter()
    for time, x, y, lon, lat in detections:
        y += y_offset
        if not (0 <= x < metadata["grid_columns"] and 0 <= y < metadata["grid_rows"]):
            counts["outside_rectangle"] += 1
            continue
        cell = grid.get((x, y))
        if cell is None or not valid[cell[0]]:
            counts["outside_static_mask"] += 1
            continue
        cell_id, (west, south, east, north) = cell
        counts["inside_mask_rows"] += 1
        counts["duplicate_positive_rows"] += cell_id in positives[time]
        positives[time].add(cell_id)
        time_states = states[timestamps[time]]
        counts["without_weather_at_detection_time"] += (
            cell_id >= len(time_states) or time_states[cell_id] != 2
        )
        # Approximate distance between the reported detection and weather-cell centers.
        east_km = ((west + east) / 2 - lon) * 111.2 * math.cos(math.radians(lat))
        north_km = ((south + north) / 2 - lat) * 111.2
        distance_km.append(math.hypot(east_km, north_km))
    counts["unique_positives"] = sum(map(len, positives))
    if distance_km:
        counts["median_center_distance_km"] = round(median(distance_km), 3)
    return positives, counts


def summary(indices, positives, cells):
    positive_count = sum(len(positives[index]) for index in indices)
    return {"times": len(indices), "positives": positive_count, "examples": len(indices) * cells}


def analyse(timestamps, positives, cells, season_months):
    train_val = int(len(timestamps) * 0.9)
    train = int(train_val * 0.85)
    splits = {"train": (0, train), "validation": (train, train_val),
              "test": (train_val, len(timestamps))}
    raw = {}
    targets = {}
    horizons = {}
    for name, (start, end) in splits.items():
        raw[name] = summary(range(start, end), positives, cells)
        targets[name] = summary(range(start + INPUT_STEPS, end), positives, cells)
        horizon_results = {}
        for steps in HORIZONS:
            native = range(start + INPUT_STEPS, end - steps + 1)
            common = range(start + INPUT_STEPS, end - max(HORIZONS) + 1)
            if not common:
                raise ValueError(f"{name} has too few observations for the common horizon.")
            horizon_results[steps] = {
                "native": {"times": len(native), "examples": len(native) * cells,
                           "positives": 0},
                "common": {"times": len(common), "examples": len(common) * cells,
                           "positives": 0},
                "distinct_positive_cells": 0,
            }
            distinct = set()
            for index in native:
                within_horizon = set().union(*positives[index:index + steps])
                size = len(within_horizon)
                horizon_results[steps]["native"]["positives"] += size
                distinct.update(within_horizon)
                if index in common:
                    horizon_results[steps]["common"]["positives"] += size
            horizon_results[steps]["distinct_positive_cells"] = len(distinct)
        horizons[name] = horizon_results

    year = range(len(timestamps))
    train_targets = range(INPUT_STEPS, train)
    comparisons = {}
    for name, indices in (("year", year), ("train_targets", train_targets)):
        comparisons[name] = {
            "all": summary(indices, positives, cells),
            "in_season": summary([i for i in indices if timestamps[i].month in season_months],
                                 positives, cells),
            "out_of_season": summary([i for i in indices if timestamps[i].month not in season_months],
                                     positives, cells),
        }
    return raw, targets, comparisons, horizons, splits


def rank_districts(results, path):
    from shapely.geometry import Point, shape
    from shapely.ops import unary_union
    from shapely.strtree import STRtree
    from shapely.validation import make_valid

    district_parts = defaultdict(list)
    with path.open() as source:
        for feature in json.load(source)["features"]:
            properties = {key.lower(): value for key, value in feature["properties"].items()}
            name = properties["tfb_district"]
            district_parts[name].append(make_valid(shape(feature["geometry"])))
    names = sorted(district_parts)
    if len(names) != 9:
        raise ValueError(f"Expected nine CFA districts, found {len(names)}.")
    tree = STRtree([unary_union(district_parts[name]) for name in names])
    cells = Counter()
    train_positives = Counter()
    year_positives = Counter()
    unmatched = "Outside district polygons"
    ties = 0
    for lon, lat, train_count, year_count in results["regional_cells"]:
        matches = tree.query(Point(lon, lat), predicate="covered_by")
        ties += len(matches) > 1
        name = names[min(matches)] if len(matches) else unmatched
        cells[name] += 1
        train_positives[name] += train_count
        year_positives[name] += year_count

    train_times = results["split_raw"]["train"]["times"]
    all_times = results["weather"]["timestamps"]
    districts = [
        {"name": name, "cells": cells[name], "positives": train_positives[name],
         "examples": cells[name] * train_times}
        for name in names
    ]
    districts.sort(key=lambda region: region["positives"] / max(1, region["examples"]),
                   reverse=True)
    return {
        "districts": districts,
        "multiple_district_matches": ties,
        "unmatched_cells": cells[unmatched],
        "unmatched_train_positives": train_positives[unmatched],
        "statewide_sample_examples": (sum(cells.values()) - cells[unmatched]) * all_times,
        "statewide_sample_positives": sum(year_positives.values()) - year_positives[unmatched],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--weather", type=Path, default=ROOT / "forecaster_test_data.csv")
    parser.add_argument("--satellite", type=Path, default=ROOT / "historic_fire/unified_fire_data"
                        / "satellite_detections_within_fires.csv")
    # November-April seems to be the best season
    parser.add_argument("--season-months", type=int, nargs="+", default=[11, 12, 1, 2, 3, 4],
                        choices=range(1, 13))
    parser.add_argument("--districts", type=Path, help="CFA district polygons in WGS84 GeoJSON")
    parser.add_argument("--from-counts", type=Path,
                        help="Use JSON from a previous run to rank districts without reading CSVs")
    args = parser.parse_args()
    if args.from_counts:
        if not args.districts:
            parser.error("--from-counts requires --districts")
        with args.from_counts.open() as source:
            results = json.load(source)
        print(json.dumps(rank_districts(results, args.districts)))
        return

    weather = read_weather(args.weather)
    timestamps, _, grid, valid_mask, metadata = weather
    detections, satellite = read_detections(args.satellite, timestamps)
    adjusted_positives, adjusted = place_detections(detections, weather, -1)
    raw_positives, unadjusted = place_detections(detections, weather, 0)
    cells = metadata["valid_cells"]
    split_raw, split_targets, seasonal, horizon, splits = analyse(
        timestamps, adjusted_positives, cells, set(args.season_months))
    raw_index_splits = {
        name: summary(range(start, end), raw_positives, cells)
        for name, (start, end) in splits.items()
    }
    split_dates = {
        name: [timestamps[start].isoformat(), timestamps[end - 1].isoformat()]
        for name, (start, end) in splits.items()
    }
    train_counts = Counter(
        cell_id for labels in adjusted_positives[:splits["train"][1]] for cell_id in labels
    )
    year_counts = Counter(cell_id for labels in adjusted_positives for cell_id in labels)
    regional_input = [
        [(west + east) / 2, (south + north) / 2, train_counts[cell_id], year_counts[cell_id]]
        for cell_id, (west, south, east, north) in grid.values() if valid_mask[cell_id]
    ]
    results = {
        "weather": metadata, "satellite": satellite, "alignment": {"y_minus_1": adjusted,
                                                                   "unchanged": unadjusted},
        "date_ranges": split_dates, "season_months": args.season_months,
        "split_raw_uncorrected": raw_index_splits,
        "split_raw": split_raw, "split_targets": split_targets,
        "seasonality": seasonal, "horizons": horizon, "regional_cells": regional_input,
    }
    if args.districts:
        results["regional_ranking"] = rank_districts(results, args.districts)
    print(json.dumps(results, separators=(",", ":")))


if __name__ == "__main__":
    main()
