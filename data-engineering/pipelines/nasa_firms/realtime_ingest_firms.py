import os
from io import StringIO
from datetime import datetime, timezone

import pandas as pd
import requests
from dotenv import load_dotenv

from db_connection import get_db_engine
from transform_firms import parse_confidence, parse_utc_time
from fire_events_store import ensure_schema, prepare, upsert_detections


# Bounding boxes use: west,south,east,north
AUSTRALIA_BBOX = "112.0,-44.0,154.0,-10.0"
VICTORIA_BBOX = "140.9,-39.2,150.0,-33.9"

DEFAULT_SOURCE = "VIIRS_SNPP_NRT"
DEFAULT_DAY_RANGE = 1

BASE_URL = "https://firms.modaps.eosdis.nasa.gov/api/area/csv"


# Table schema, indexes and load rules are shared with the historical loader
# (load_to_postgres.py) in fire_events_store.py.


def fetch_firms_live_data(
    area_coordinates: str = VICTORIA_BBOX,
    source: str = DEFAULT_SOURCE,
    day_range: int = DEFAULT_DAY_RANGE
) -> pd.DataFrame:
    load_dotenv()

    map_key = os.getenv("FIRMS_MAP_KEY")

    if not map_key:
        raise ValueError("FIRMS_MAP_KEY is missing. Please add it to your .env file.")

    if day_range < 1 or day_range > 5:
        raise ValueError("NASA FIRMS day_range must be between 1 and 5.")

    url = f"{BASE_URL}/{map_key}/{source}/{area_coordinates}/{day_range}"

    print(f"Fetching live FIRMS data from source: {source}")
    print(f"Area: {area_coordinates}")
    print(f"Day range: {day_range}")

    response = requests.get(url, timeout=60)
    response.raise_for_status()

    if not response.text.strip():
        print("No data returned from NASA FIRMS.")
        return pd.DataFrame()

    df = pd.read_csv(StringIO(response.text))

    print(f"Rows fetched from FIRMS: {len(df)}")

    return df


def transform_live_firms_data(
    df: pd.DataFrame,
    source: str = DEFAULT_SOURCE
) -> pd.DataFrame:
    output_columns = [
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
        "source_system"
    ]

    if df.empty:
        return pd.DataFrame(columns=output_columns)

    required_columns = ["latitude", "longitude", "acq_date", "confidence"]
    missing_columns = [col for col in required_columns if col not in df.columns]

    if missing_columns:
        raise ValueError(f"Missing required FIRMS columns: {missing_columns}")

    df = df.copy()

    df["latitude"] = pd.to_numeric(df["latitude"], errors="coerce")
    df["longitude"] = pd.to_numeric(df["longitude"], errors="coerce")
    acq_date = pd.to_datetime(df["acq_date"], errors="coerce")
    df["event_date"] = acq_date.dt.date

    # Same validation as the historical pipeline: letters are mapped to a
    # score, and inf / out-of-range values become NaN instead of crashing.
    df["confidence_score"] = parse_confidence(df["confidence"]).round()
    df["confidence_rating"] = df["confidence"].astype(str).str.strip()

    # Malformed acq_time (345.5, 2575, inf) leaves the time blank.
    if "acq_time" in df.columns:
        df["event_time_utc"] = parse_utc_time(acq_date, df["acq_time"])
    else:
        df["event_time_utc"] = pd.NaT

    df = df.reset_index(drop=True)
    fire_df = pd.DataFrame(index=df.index)

    fire_df["weather_id"] = pd.Series([None] * len(df), dtype="Int64")
    fire_df["topo_id"] = pd.Series([None] * len(df), dtype="Int64")
    fire_df["fuel_id"] = pd.Series([None] * len(df), dtype="Int64")
    fire_df["facility_id"] = pd.Series([None] * len(df), dtype="Int64")

    fire_df["latitude"] = df["latitude"]
    fire_df["longitude"] = df["longitude"]
    fire_df["event_date"] = df["event_date"]
    fire_df["event_time_utc"] = df["event_time_utc"]
    fire_df["confidence_rating"] = df["confidence_rating"]
    fire_df["confidence_score"] = pd.to_numeric(
        df["confidence_score"],
        errors="coerce"
    ).astype("Int64")

    fire_df["source_system"] = f"NASA FIRMS {source}"

    fire_df = fire_df.dropna(
        subset=["latitude", "longitude", "event_date", "confidence_score"]
    )

    fire_df = fire_df[output_columns]

    # Remove exact repeats inside the API response before loading. UTC time
    # is part of the key so separate satellite passes are both kept.
    fire_df = fire_df.drop_duplicates(
        subset=[
            "latitude",
            "longitude",
            "event_date",
            "event_time_utc",
            "confidence_score",
            "source_system"
        ]
    )

    print(f"Rows after transformation: {len(fire_df)}")

    return fire_df


def insert_live_fire_events(fire_df: pd.DataFrame, engine=None) -> int:
    """Add live detections using the shared Fire_Events rules."""
    if fire_df.empty:
        print("No records to insert.")
        return 0

    engine = engine or get_db_engine()
    df = prepare(fire_df, default_source=DEFAULT_SOURCE)

    with engine.begin() as connection:
        ensure_schema(connection)
        added = upsert_detections(connection, df)

    print(f"Live FIRMS data loaded. New rows added: {added}")
    return added


def run_realtime_ingestion(
    area_coordinates: str = VICTORIA_BBOX,
    source: str = DEFAULT_SOURCE,
    day_range: int = DEFAULT_DAY_RANGE
) -> None:
    print("=" * 60)
    print("Starting NASA FIRMS real-time ingestion")
    print(f"Run time UTC: {datetime.now(timezone.utc)}")
    print("=" * 60)

    raw_df = fetch_firms_live_data(
        area_coordinates=area_coordinates,
        source=source,
        day_range=day_range
    )

    fire_df = transform_live_firms_data(
        raw_df,
        source=source
    )

    insert_live_fire_events(fire_df)

    print("=" * 60)
    print("NASA FIRMS real-time ingestion completed")
    print("=" * 60)


if __name__ == "__main__":
    run_realtime_ingestion(
        area_coordinates=VICTORIA_BBOX,
        source=DEFAULT_SOURCE,
        day_range=1
    )