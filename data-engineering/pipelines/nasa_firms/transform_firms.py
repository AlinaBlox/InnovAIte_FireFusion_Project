"""
Transform historical NASA FIRMS detections into the Fire_Events CSV.

Keeps every valid detection's confidence rating and UTC detection time:

- Confidence: MODIS reports a number (0-100) but VIIRS reports a letter
  (l / n / h). Letters are mapped to a score (low=30, nominal=60, high=90,
  the same mapping as realtime_ingest_firms.py) instead of being dropped,
  and the original rating is kept in `confidence_rating`.
- Time: FIRMS gives `acq_time` as HHMM in UTC (e.g. 345 = 03:45). It is
  combined with `acq_date` into `event_time_utc` so a detection can be
  checked against a forecast window (e.g. 12 hours). A malformed time
  (345.5, inf, 2575) leaves `event_time_utc` blank but keeps the detection.
- Invalid confidence values (inf, out of 0-100, text) are dropped with a
  warning instead of stopping the export.
- Exact repeats are removed, but detections at the same spot, day and
  confidence are kept when their UTC times differ.

Usage:
    python transform_firms.py [--input RAW_CSV] [--output PROCESSED_CSV]
"""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_INPUT = SCRIPT_DIR / "../../data/raw/firms_data.csv"
DEFAULT_OUTPUT = SCRIPT_DIR / "../../data/processed/fire_events.csv"

# Black Summer period
START_DATE = "2019-01-01"
END_DATE = "2020-05-31"

# VIIRS letter ratings -> score (matches realtime_ingest_firms.py)
CONFIDENCE_MAPPING = {
    "l": 30,
    "low": 30,
    "n": 60,
    "nominal": 60,
    "h": 90,
    "high": 90,
}

OUTPUT_COLUMNS = [
    "event_id",
    "weather_id",
    "topo_id",
    "fuel_id",
    "facility_id",
    "latitude",
    "longitude",
    "event_date",
    "event_time_utc",
    "confidence_score",
    "confidence_rating",
    "source_system",
]


def parse_confidence(confidence: pd.Series) -> pd.Series:
    """Return a numeric score for MODIS numbers and VIIRS letters.

    Values that aren't a known letter or a finite number from 0 to 100
    (e.g. "inf", "-5", "abc") become NaN instead of crashing the export.
    """
    text = confidence.astype(str).str.strip().str.lower()
    mapped = text.map(CONFIDENCE_MAPPING)
    numeric = pd.to_numeric(confidence, errors="coerce").astype("float64")
    numeric = numeric.where(np.isfinite(numeric) & numeric.between(0, 100))
    return mapped.fillna(numeric)


def parse_utc_time(acq_date: pd.Series, acq_time: pd.Series) -> pd.Series:
    """Combine acq_date and HHMM acq_time into a UTC timestamp.

    acq_time must be a whole number from 0 to 2359 with minutes below 60.
    Anything else (345.5, inf, 2575, -1, text) gives a blank timestamp,
    but the detection itself is kept.
    """
    hhmm = pd.to_numeric(acq_time, errors="coerce").astype("float64")
    hours = np.floor(hhmm / 100)
    minutes = hhmm - hours * 100
    valid = (
        np.isfinite(hhmm)
        & (hhmm == np.floor(hhmm))
        & hhmm.between(0, 2359)
        & (minutes < 60)
    )

    timestamp = (
        acq_date
        + pd.to_timedelta(hours.where(valid), unit="h")
        + pd.to_timedelta(minutes.where(valid), unit="m")
    )
    return timestamp.dt.tz_localize("UTC")


def transform_firms(df: pd.DataFrame) -> pd.DataFrame:
    """Clean raw FIRMS rows and build the Fire_Events table."""
    # Remove duplicate header rows (if any)
    df = df[df["acq_date"] != "acq_date"].copy()

    # Dates
    df["acq_date"] = pd.to_datetime(df["acq_date"], errors="coerce")
    df = df.dropna(subset=["acq_date"])
    print("Valid dates:", len(df))

    df = df[(df["acq_date"] >= START_DATE) & (df["acq_date"] <= END_DATE)]
    print("Rows after date filtering:", len(df))

    # Coordinates and confidence
    df["latitude"] = pd.to_numeric(df["latitude"], errors="coerce")
    df["longitude"] = pd.to_numeric(df["longitude"], errors="coerce")
    df["confidence_rating"] = df["confidence"].astype(str).str.strip()
    df["confidence_score"] = parse_confidence(df["confidence"])

    bad_confidence = df["confidence_score"].isna().sum()
    if bad_confidence:
        print(f"Warning: dropping {bad_confidence} detections with an invalid confidence value.")

    df = df.dropna(subset=["latitude", "longitude", "confidence_score"])
    print("Rows after cleaning:", len(df))

    # UTC detection time
    if "acq_time" in df.columns:
        df["event_time_utc"] = parse_utc_time(df["acq_date"], df["acq_time"])
    else:
        df["event_time_utc"] = pd.NaT

    missing_time = df["event_time_utc"].isna().sum()
    if missing_time:
        print(f"Warning: {missing_time} detections have no valid acq_time.")

    # Drop exact repeats only. Detections at the same spot, day and
    # confidence are kept when their UTC times differ (they are separate
    # satellite passes). Matches the Fire_Events unique index in the loaders.
    before = len(df)
    df = df.drop_duplicates(
        subset=["latitude", "longitude", "acq_date", "event_time_utc", "confidence_score"]
    )
    if before != len(df):
        print(f"Removed {before - len(df)} exact duplicate detections.")

    # Reset the index so columns line up row-for-row in the new table.
    df = df.reset_index(drop=True)

    fire_df = pd.DataFrame(index=df.index)
    fire_df["event_id"] = range(1, len(df) + 1)

    # Foreign keys (left NULL for integration phase)
    fire_df["weather_id"] = None
    fire_df["topo_id"] = None
    fire_df["fuel_id"] = None
    fire_df["facility_id"] = None

    fire_df["latitude"] = df["latitude"]
    fire_df["longitude"] = df["longitude"]
    fire_df["event_date"] = df["acq_date"].dt.date
    fire_df["event_time_utc"] = df["event_time_utc"].dt.strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
    fire_df["confidence_score"] = df["confidence_score"].round().astype("Int64")
    fire_df["confidence_rating"] = df["confidence_rating"]
    fire_df["source_system"] = "NASA FIRMS"

    return fire_df[OUTPUT_COLUMNS]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    raw = pd.read_csv(args.input, low_memory=False)
    print("Raw data loaded. Rows:", len(raw))

    fire_df = transform_firms(raw)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    fire_df.to_csv(args.output, index=False)

    print("\nFire_Events table created successfully!")
    print("Saved at:", args.output)
    print("\nPreview:")
    print(fire_df.head())


if __name__ == "__main__":
    main()
