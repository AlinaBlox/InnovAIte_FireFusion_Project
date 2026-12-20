"""One-cell weather feasibility check. No database, model calls or production payloads."""
import argparse
import hashlib
import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import fmean
from urllib.parse import urlencode
from urllib.request import urlopen

UTC = timezone.utc
HOUR = timedelta(hours=1)
WINDOWS = 30
# Recovered FireFusion training polygon +3227-906, west/south/east/north.
BOUNDS = (144.9431710926848, -37.6492897584674, 144.9880868568908, -37.61371853903599)
WEST, SOUTH, EAST, NORTH = BOUNDS
LAT, LON = (SOUTH + NORTH) / 2, (WEST + EAST) / 2
MODELS = ("ecmwf_ifs025", "gfs_global", "icon_global")
UNITS = {"temperature_2m": "°C", "dew_point_2m": "°C", "precipitation": "mm",
         "wind_speed_10m": "m/s", "wind_direction_10m": "°",
         "shortwave_radiation": "W/m²", "surface_temperature": "°C"}
COLUMNS = ["air_c", "dew_c", "mean_hourly_rain_and_snow_m", "u_ms", "v_ms",
           "mean_accumulated_solar_j_m2", "surface_proxy_c"]


def stamp(dt):
    return dt.strftime("%Y-%m-%dT%H:%M")


def timeline(end):
    if end.utcoffset() != timedelta(0) or end.hour not in (0, 12) or end != end.replace(
            minute=0, second=0, microsecond=0):
        raise ValueError("Expected an exclusive 00 or 12 UTC boundary")
    first = end - WINDOWS * 12 * HOUR
    # Keep a full prior UTC cycle for replay. At a noon start only 11 prior
    # hours affect the first window, but the full capture is still checked.
    warmup = first.replace(hour=0) - 23 * HOUR
    return [warmup + i * HOUR for i in range((end - warmup) // HOUR)]


def source_url(model, hours):
    return "https://api.open-meteo.com/v1/forecast?" + urlencode({
        "latitude": LAT, "longitude": LON, "hourly": ",".join(UNITS),
        "wind_speed_unit": "ms", "timezone": "GMT", "models": model,
        "start_hour": stamp(hours[0]), "end_hour": stamp(hours[-1])})


def number(x):
    return type(x) in (float, int) and math.isfinite(x) and abs(x) != 9999


def compare(data, hours):
    series = data["hourly"]
    if data["utc_offset_seconds"] != 0 or series["time"] != list(map(stamp, hours)):
        raise ValueError("Missing, duplicated, out of order or non-UTC hours")
    for field, unit in UNITS.items():
        values = series[field]
        if data["hourly_units"][field] != unit or len(values) != len(hours):
            raise ValueError(f"Unexpected units or sample count for {field}")
        if not all(map(number, values)):
            raise ValueError(f"Invalid or missing {field}")
    lat, lon = data["latitude"], data["longitude"]
    if not (number(lat) and number(lon) and -90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError("Missing model grid coordinates")
    accum = 0.0
    rows = []
    for i, hour in enumerate(hours):
        temp, dew, rain, speed, direction, solar, surface = (series[k][i] for k in UNITS)
        if min(rain, speed, solar) < 0 or not 0 <= direction <= 360:
            raise ValueError(f"Invalid physical reading at {hour}")
        # Preceding-hour mean flux to energy. Reset at the first hour ENDING at 01.
        if hour.hour == 1:
            accum = 0.0
        accum += solar * 3600
        angle = math.radians(direction)
        rows.append((temp, dew, rain / 1000, -speed * math.sin(angle),
                     -speed * math.cos(angle), accum, surface))
    # Match the training script's mean of 12 hourly timestamps, including rain.
    windows = []
    for start in range(len(hours) - 12 * WINDOWS, len(hours), 12):
        values = [round(fmean(col), 10) for col in zip(*rows[start:start + 12])]
        windows.append({"start_utc": stamp(hours[start]) + "Z", "values": values})
    a = (math.sin(math.radians(lat - LAT) / 2) ** 2 +
         math.cos(math.radians(lat)) * math.cos(math.radians(LAT)) *
         math.sin(math.radians(lon - LON) / 2) ** 2)
    return {"provider_lat_lon": [lat, lon],
            "distance_from_requested_centre_km": round(12742 * math.asin(math.sqrt(a)), 3),
            "reported_elevation_m": data.get("elevation"),
            "provider_point_inside_polygon": SOUTH <= lat <= NORTH and WEST <= lon <= EAST,
            "windows": windows}


def run(directory, end, fetch):
    hours = timeline(end)
    if fetch and end > datetime.now(UTC):
        raise ValueError("Future cutoff")
    if fetch:
        directory.mkdir(parents=True, exist_ok=False)
    report = {"grid_id": "+3227-906", "requested_lat_lon": [LAT, LON],
              "bounds_wsen": BOUNDS, "end_exclusive_utc": stamp(end) + "Z",
              "source": "Open-Meteo forecast model histories, CC BY 4.0",
              "scope": "Diagnostic only. Surface proxy, unvalidated grid and no fire history.",
              "ready_for_inference": False, "columns": COLUMNS, "models": {}}
    for model in MODELS:
        url = source_url(model, hours)
        path = directory / (model + ".json")
        if fetch:
            with urlopen(url, timeout=30) as response:
                data = json.load(response)
            capture = {"url": url, "retrieved_utc": datetime.now(UTC).isoformat(), "data": data}
            path.write_text(json.dumps(capture, allow_nan=False) + "\n", encoding="utf-8")
        raw = path.read_bytes()
        capture = json.loads(raw)
        if capture["url"] != url:
            raise ValueError(f"Different request in {path}")
        report["models"][model] = {
            "capture_sha256": hashlib.sha256(raw).hexdigest(),
            "retrieved_utc": capture["retrieved_utc"], "hour_count": len(hours),
            **compare(capture["data"], hours)}
    # Pairwise spread is a disagreement diagnostic, not error against observations.
    series = [entry["windows"] for entry in report["models"].values()]
    spread = dict.fromkeys(COLUMNS, 0.0)
    for window in zip(*series):
        fields = zip(*(row["values"] for row in window))
        for name, values in zip(COLUMNS, fields):
            spread[name] = max(spread[name], round(max(values) - min(values), 10))
    report["max_intermodel_range"] = spread
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="Capture folder, new for --fetch")
    parser.add_argument("--end", required=True, help="Exclusive UTC cutoff YYYY-MM-DDTHH")
    parser.add_argument("--fetch", action="store_true", help="Fetch once instead of replaying")
    args = parser.parse_args()
    cutoff = datetime.strptime(args.end, "%Y-%m-%dT%H").replace(tzinfo=UTC)
    print(json.dumps(run(args.directory, cutoff, args.fetch), indent=2, allow_nan=False))
