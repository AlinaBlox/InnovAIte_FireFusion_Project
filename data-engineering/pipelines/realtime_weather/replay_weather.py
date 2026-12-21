"""Replay the four December 2026 reports from the private, fixed review snapshot."""
import argparse
import hashlib
import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import fmean
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import matched_weather
import recent_weather_check as pilot
import summer_grid

SNAPSHOT_SHA256 = "f4dc82bcf0ca1f12e0f5d752c72c7542a3c40fb693ac73b1d845cead2522063f"


def pilot_overlap(folder, comparison):
    """Compare 16 pilot half-days with the two hourly archive captures."""
    start = datetime(2026, 12, 5, 12, tzinfo=timezone.utc)
    stamps = [pilot.stamp(start + timedelta(hours=i)) for i in range(-12, 204)]
    points, hourly = {}, {}
    for model, names in (("era5_land", ("temperature_2m",)),
                         ("era5", ("dew_point_2m", "precipitation", "wind_speed_10m",
                                   "wind_direction_10m"))):
        record = json.loads((folder / f"{model}.json").read_bytes())["data"]
        if record["utc_offset_seconds"] != 0 or record["hourly"]["time"] != stamps:
            raise ValueError(f"Unexpected archive hours in {model}")
        points[model] = [record["latitude"], record["longitude"]]
        for name in names:
            values = record["hourly"][name]
            if (record["hourly_units"][name] != pilot.UNITS[name]
                    or len(values) != len(stamps) or not all(map(pilot.number, values))):
                raise ValueError(f"Invalid archive field {name}")
            hourly[name] = values

    refs = []
    for j in range(12, 204, 12):
        span = slice(j, j + 12)
        wind = list(zip(hourly["wind_speed_10m"][span], hourly["wind_direction_10m"][span]))
        refs.append([fmean(hourly["temperature_2m"][span]), fmean(hourly["dew_point_2m"][span]),
                     fmean(hourly["precipitation"][span]) / 1000,
                     fmean(-s * math.sin(math.radians(d)) for s, d in wind),
                     fmean(-s * math.cos(math.radians(d)) for s, d in wind)])
    errors = {}
    for model, data in comparison["models"].items():
        windows = data["windows"][:len(refs)]
        if [w["start_utc"] for w in windows] != [s+"Z" for s in stamps[12:204:12]]:
            raise ValueError(f"Pilot window mismatch in {model}")
        errors[model] = {
            field: round(fmean(abs(w["values"][i] - ref[i]) for w, ref in zip(windows, refs)), 9)
            for i, field in enumerate(pilot.COLUMNS[:5])}
    return dict(source="Open-Meteo archive, CC BY 4.0. Point comparison only.",
                reference_lat_lon=points, first_start_utc=pilot.stamp(start)+"Z",
                end_exclusive_utc=(start + timedelta(hours=192)).isoformat(),
                count=len(refs), mae_by_model=errors)


def compare_values(actual, expected, path, *, raw_wind=False):
    """Permit platform rounding only for unrounded wind components, never scores."""
    if type(actual) is type(expected):
        if isinstance(actual, dict) and actual.keys() == expected.keys():
            # Raw half-days carry a numeric precipitation total. Pilot MAEs
            # also use u_ms and v_ms, but have no such total.
            row = isinstance(expected.get("precip_mm_12h"), (float, int))
            for key, value in expected.items():
                compare_values(actual[key], value, f"{path}.{key}",
                               raw_wind=row and key in ("u_ms", "v_ms"))
            return
        if isinstance(actual, list) and len(actual) == len(expected):
            for index, value in enumerate(expected):
                compare_values(actual[index], value, f"{path}[{index}]")
            return
        if actual == expected:
            return
        if (raw_wind and isinstance(actual, float)
                and math.isclose(actual, expected, rel_tol=0, abs_tol=1e-12)):
            return
    raise ValueError(f"Recomputed report differs at {path}")


def verify(root, name, report):
    expected = json.loads((root / "expected" / name).read_bytes())
    # Normalise tuple coordinates and integer keys to the JSON representation.
    actual = json.loads(json.dumps(report, allow_nan=False))
    compare_values(actual, expected, name)
    print(f"PASS {name}")


def replay(snapshot):
    with snapshot.open("rb") as stream, TemporaryDirectory() as tmp:
        if hashlib.sha256(stream.read()).hexdigest() != SNAPSHOT_SHA256:
            raise ValueError("Wrong or damaged weather-review-2026-12-21.zip")
        root = Path(tmp)
        with ZipFile(stream) as bundle:
            bundle.extractall(root)
        end = datetime(2026, 12, 20, 12, tzinfo=timezone.utc)
        comparison = pilot.run(root / "pilot", end, fetch=False)
        verify(root, "comparison.json", comparison)
        verify(root, "overlap.json", pilot_overlap(root / "pilot", comparison))
        matched = matched_weather.main(root / "matched", root / "geometry")
        verify(root, "benchmark.json", matched)
        summer = summer_grid.run(root / "summer", root / "matched",
                                 root / "geometry" / "era5land.csv.gz")
        verify(root, "report.json", summer)
        print("Paired half-days")
        print("Exact matches", matched["scores"]["matched/overall"]["n"])
        for month in ("november", "december"):
            print(month.capitalize(), len(summer[month]["paired"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path, help="Local weather-review-2026-12-21.zip")
    replay(parser.parse_args().snapshot)
