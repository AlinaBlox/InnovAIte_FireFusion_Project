"""
Backfill historical NASA FIRMS detections into Fire_Incident_Record.

Why
---
The forecasting model trains on 10 years (2016-2025). The processed files
cover 2018-2022, so the missing years are loaded here. As agreed with the
Data Engineering lead, historical data goes into the same table as the live
feed (Fire_Incident_Record) with record_type = 'HISTORICAL', not into the old
Fire_Events table.

Source
------
FIRMS Archive Download -> "Country Yearly Summary" CSVs for Australia
(standard processing):
    https://firms.modaps.eosdis.nasa.gov/data/country/<product>/<year>/<product>_<year>_Australia.csv

    product        satellite codes kept   coverage
    modis          Terra, Aqua            2000 -
    viirs-snpp     N (Suomi NPP)          2012 -
    viirs-jpss1    N20 (NOAA-20)          Apr 2018 -

By default only MODIS and VIIRS S-NPP are loaded, for every year (agreed
with Bushfire Forecasting and AI Modelling). NOAA-20 only starts in 2018 and
nearly doubles the detections, so mixing it in would make later years look
busier than earlier ones. NOAA-21 rows are always dropped. Use --products to
change this.

What it does
------------
Same rules as the live pipeline (extract_firms.py): Victoria boundary
filter, 0.05 degree grid snapping into Location_Registry, UTC acquisition
time into Time_Registry, raw coordinates kept, and the same unique key
(lat, lon, acq_date, acq_time, satellite), so re-running adds nothing.

MODIS files have `brightness` / `bright_t31` instead of `bright_ti4` /
`bright_ti5`; they are stored in brightness_ti4 / brightness_ti5.

Date range
----------
The existing processed files cover July 2018 to July 2022, so part of 2018
and 2022 is missing too. Use --start / --end (inclusive) to load only the
gap from those yearly files, e.g.

    --years 2018 --end 2018-06-30
    --years 2022 --start 2022-08-01

Detection type
--------------
FIRMS marks each detection with a `type`: 0 vegetation fire, 1 active
volcano, 2 other static land source (e.g. industry), 3 offshore. By default
only vegetation fires (type 0) are kept, as agreed with Bushfire Forecasting.
Use --keep-types to change this. The summary prints the count of each type
before filtering.

Usage
-----
Dry run (default): reads the files, prints detections per year and
satellite, writes nothing to the database.

    python backfill_firms_archive.py --input-dir ../nasa_firms/backfill_raw

Load (same SUPABASE_HOST / _DB / _USER / _PORT settings as extract_firms.py).
The password must come from the SUPABASE_PASSWORD environment variable; this
script never falls back to a password written in code:

    export SUPABASE_PASSWORD=...   # your own credentials
    python backfill_firms_archive.py --input-dir ../nasa_firms/backfill_raw --load
"""

import argparse
import logging
import os
import re
import sys
from datetime import timezone
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import extract_firms as live  # noqa: E402  (reuse grid, region and boundary rules)

log = logging.getLogger("firms_backfill")

PIPELINE_NAME = "firms_historical_backfill"
RECORD_TYPE = "HISTORICAL"
SOURCE = "NASA_FIRMS"

# File product -> satellite codes allowed from it.
PRODUCTS = {
    "modis": {"Terra", "Aqua"},
    "viirs-snpp": {"N"},
    "viirs-jpss1": {"N20"},
}

FILE_PATTERN = re.compile(r"^(modis|viirs-snpp|viirs-jpss1)_(\d{4})_Australia\.csv$")

# Victoria bounding box (west, south, east, north), slightly padded. A cheap
# first cut before the exact boundary polygon, which is slow on all of Australia.
VIC_BOX = (140.8, -39.3, 150.1, -33.8)

KEY = ["latitude", "longitude", "acq_date", "acq_time", "satellite"]

COLUMNS = [
    "latitude", "longitude", "bright_ti4", "bright_ti5", "scan", "track",
    "acq_date", "acq_time", "satellite", "instrument", "confidence",
    "version", "frp", "daynight", "type", "product",
]

TYPE_NAMES = {0: "vegetation fire", 1: "active volcano", 2: "other static land source", 3: "offshore"}

# Agreed with Bushfire Forecasting / AI Modelling: same satellites every year,
# vegetation fires only.
DEFAULT_PRODUCTS = ("modis", "viirs-snpp")
DEFAULT_KEEP_TYPES = (0,)


def find_files(input_dir, years=None, products=DEFAULT_PRODUCTS):
    """Archive CSVs in input_dir for the chosen products, optionally limited to some years."""
    files = []
    for path in sorted(Path(input_dir).glob("*.csv")):
        match = FILE_PATTERN.match(path.name)
        if not match:
            log.warning(f"Skipping {path.name}: not a FIRMS country yearly file")
            continue
        if years and int(match.group(2)) not in years:
            continue
        if match.group(1) not in products:
            log.info(f"Skipping {path.name}: {match.group(1)} not in --products")
            continue
        files.append((path, match.group(1)))
    return files


def read_archive_file(path, product):
    """Read one yearly file into the live pipeline's column names."""
    df = pd.read_csv(path, dtype={"acq_time": str, "confidence": str, "version": str, "satellite": str})
    df = df.rename(columns={"brightness": "bright_ti4", "bright_t31": "bright_ti5"})
    df["product"] = product

    allowed = PRODUCTS[product]
    dropped = ~df["satellite"].isin(allowed)
    if dropped.any():
        log.warning(f"{path.name}: dropping {int(dropped.sum())} rows from other satellites "
                    f"({sorted(df.loc[dropped, 'satellite'].unique())})")
        df = df[~dropped]

    for col in COLUMNS:
        if col not in df.columns:
            df[col] = pd.NA
    return df[COLUMNS]


def clean(df):
    """Types, UTC time and duplicates, matching the live loader."""
    df = df.copy()
    df["latitude"] = pd.to_numeric(df["latitude"], errors="coerce")
    df["longitude"] = pd.to_numeric(df["longitude"], errors="coerce")
    df["acq_date"] = pd.to_datetime(df["acq_date"], errors="coerce").dt.date
    df["acq_time"] = df["acq_time"].astype(str).str.strip().str.zfill(4)
    for col in ["bright_ti4", "bright_ti5", "scan", "track", "frp"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df["type"] = pd.to_numeric(df["type"], errors="coerce").astype("Int64")

    valid_time = df["acq_time"].str.fullmatch(r"\d{4}")
    hh = pd.to_numeric(df["acq_time"].str[:2], errors="coerce")
    mm = pd.to_numeric(df["acq_time"].str[2:], errors="coerce")
    valid_time &= (hh < 24) & (mm < 60)

    bad = df[["latitude", "longitude", "acq_date"]].isna().any(axis=1) | ~valid_time
    if bad.any():
        log.warning(f"Dropping {int(bad.sum())} rows with missing coordinates, date or a bad acq_time")
        df = df[~bad]

    before = len(df)
    df = df.drop_duplicates(subset=KEY).reset_index(drop=True)
    if len(df) < before:
        log.info(f"Dropped {before - len(df)} exact duplicate detections")

    df["event_time_utc"] = pd.to_datetime(
        df["acq_date"].astype(str) + " " + df["acq_time"].str[:2] + ":" + df["acq_time"].str[2:],
        utc=True,
    )
    return df


def inside_victoria(df, boundary):
    """
    Same test as extract_firms.filter_to_victoria_boundary (point intersects
    the boundary), but with a prepared polygon so millions of points are fast.
    """
    import shapely

    shape = boundary.to_crs("EPSG:4326").union_all()
    shapely.prepare(shape)
    inside = shapely.intersects_xy(shape, df["longitude"].to_numpy(float), df["latitude"].to_numpy(float))
    return df[inside].copy()


def apply_filters(df, start=None, end=None, keep_types=None):
    """Keep acq_date within [start, end] and only the given FIRMS types."""
    keep = pd.Series(True, index=df.index)
    if start is not None:
        keep &= df["acq_date"] >= start
    if end is not None:
        keep &= df["acq_date"] <= end
    if keep_types is not None:
        keep &= df["type"].isin(list(keep_types))
    if not keep.all():
        log.info(f"Filters left {int(keep.sum())} of {len(df)} detections")
    return df[keep].reset_index(drop=True)


def read_all(files, boundary):
    """Read, filter to Victoria and clean every file."""
    frames = []
    for path, product in files:
        raw = read_archive_file(path, product)
        west, south, east, north = VIC_BOX
        lat = pd.to_numeric(raw["latitude"], errors="coerce")
        lon = pd.to_numeric(raw["longitude"], errors="coerce")
        near = raw[lat.between(south, north) & lon.between(west, east)]
        vic = inside_victoria(near, boundary)
        log.info(f"{path.name}: {len(raw)} rows in Australia, {len(vic)} in Victoria")
        frames.append(vic)
    if not frames:
        return pd.DataFrame(columns=COLUMNS + ["event_time_utc"])
    return clean(pd.concat(frames, ignore_index=True))


def summarise(df):
    """Detections per year and satellite, for the year-to-year comparison."""
    if df.empty:
        return pd.DataFrame()
    years = pd.to_datetime(df["acq_date"]).dt.year.rename("year")
    table = df.groupby([years, df["satellite"]]).size().unstack(fill_value=0)
    table["total"] = table.sum(axis=1)
    return table


def summarise_types(df):
    """Detections per FIRMS type (vegetation fire, static source, ...)."""
    if df.empty:
        return pd.DataFrame()
    counts = df["type"].value_counts(dropna=False).sort_index()
    return pd.DataFrame({
        "type": counts.index,
        "meaning": [TYPE_NAMES.get(t, "unknown") if pd.notna(t) else "missing" for t in counts.index],
        "detections": counts.values,
    })


def add_grid(df):
    """Snap to the live grid and tag the region, as extract_firms.py does."""
    df = df.copy()
    snapped = [live.snap_to_grid(lat, lon) for lat, lon in zip(df["latitude"], df["longitude"])]
    df["grid_lat"] = [s[0] for s in snapped]
    df["grid_lon"] = [s[1] for s in snapped]
    regions = {}
    for lat, lon in set(snapped):
        regions[(lat, lon)] = live.assign_region(lat, lon)
    df["region"] = [regions[s] for s in snapped]
    return df


def _none(value):
    return None if pd.isna(value) else value


def load(df, connection, page_size=5000):
    """
    Insert into Location_Registry, Time_Registry and Fire_Incident_Record.

    Uses batched inserts and ON CONFLICT DO NOTHING on the same keys as the
    live loader, so re-running is safe. Returns the number of new records.
    """
    from psycopg2.extras import execute_values

    if df.empty:
        log.info("No detections to load")
        return 0

    df = add_grid(df)
    cur = connection.cursor()

    run_id = live.start_run_log(cur, PIPELINE_NAME, sorted(df["product"].unique()))
    connection.commit()

    try:
        # Locations: add any new grid cells, then look up every id.
        cells = df[["grid_lat", "grid_lon", "region"]].drop_duplicates(["grid_lat", "grid_lon"])
        execute_values(
            cur,
            """INSERT INTO Location_Registry (grid_latitude, grid_longitude, region_name)
               VALUES %s ON CONFLICT (grid_latitude, grid_longitude) DO NOTHING""",
            list(cells.itertuples(index=False, name=None)),
            page_size=page_size,
        )
        cur.execute("SELECT location_id, grid_latitude, grid_longitude FROM Location_Registry")
        location_ids = {(round(lat, 5), round(lon, 5)): lid for lid, lat, lon in cur.fetchall()}

        # Times: same, keyed by the UTC acquisition time.
        times = df["event_time_utc"].drop_duplicates().sort_values()
        execute_values(
            cur,
            """INSERT INTO Time_Registry (datetime_record, season)
               VALUES %s ON CONFLICT (datetime_record) DO NOTHING""",
            [(t.to_pydatetime(), live.derive_season(t)) for t in times],
            page_size=page_size,
        )
        cur.execute(
            "SELECT time_id, datetime_record FROM Time_Registry WHERE datetime_record BETWEEN %s AND %s",
            (times.iloc[0].to_pydatetime(), times.iloc[-1].to_pydatetime()),
        )
        time_ids = {pd.Timestamp(dt).tz_convert(timezone.utc): tid for tid, dt in cur.fetchall()}

        rows = []
        for r in df.itertuples(index=False):
            rows.append((
                location_ids[(round(r.grid_lat, 5), round(r.grid_lon, 5))],
                time_ids[r.event_time_utc],
                float(r.latitude), float(r.longitude),
                RECORD_TYPE, SOURCE, r.satellite, r.instrument, r.acq_date, r.acq_time,
                _none(r.bright_ti4), _none(r.bright_ti5), _none(r.frp), _none(r.scan), _none(r.track),
                _none(r.confidence), _none(r.daynight), _none(r.version),
            ))

        inserted = execute_values(
            cur,
            """INSERT INTO Fire_Incident_Record (
                   location_id, time_id, original_latitude, original_longitude,
                   record_type, source, satellite, instrument, acq_date, acq_time,
                   brightness_ti4, brightness_ti5, frp, scan, track,
                   confidence, daynight, version)
               VALUES %s
               ON CONFLICT (original_latitude, original_longitude, acq_date, acq_time, satellite)
               DO NOTHING
               RETURNING 1""",
            rows,
            page_size=page_size,
            fetch=True,
        )
        inserted = len(inserted)
        connection.commit()
        live.finish_run_log(cur, run_id, "SUCCESS", sorted(df["product"].unique()),
                            len(df), inserted, len(df) - inserted)
        connection.commit()
        log.info(f"Loaded {inserted} new records ({len(df) - inserted} already there)")
        return inserted
    except Exception as e:
        connection.rollback()
        live.finish_run_log(cur, run_id, "FAILED", [], len(df), 0, 0, str(e))
        connection.commit()
        raise
    finally:
        cur.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--input-dir", required=True, help="Folder with the FIRMS yearly CSVs")
    parser.add_argument("--years", type=int, nargs="*", help="Only these years (default: all files)")
    parser.add_argument("--start", type=pd.Timestamp, help="Only detections on or after this date (YYYY-MM-DD)")
    parser.add_argument("--end", type=pd.Timestamp, help="Only detections on or before this date (YYYY-MM-DD)")
    parser.add_argument("--products", nargs="+", choices=sorted(PRODUCTS), default=list(DEFAULT_PRODUCTS),
                        help="Satellite products to load (default: modis viirs-snpp)")
    parser.add_argument("--keep-types", type=int, nargs="+", choices=sorted(TYPE_NAMES),
                        default=list(DEFAULT_KEEP_TYPES),
                        help="FIRMS types to keep (default: 0, vegetation fires only)")
    parser.add_argument("--summary-csv", help="Also save the per-year counts to this CSV")
    parser.add_argument("--load", action="store_true", help="Write to the database (default: dry run)")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

    files = find_files(args.input_dir, set(args.years) if args.years else None, args.products)
    if not files:
        log.error("No FIRMS yearly files found")
        return 1

    df = read_all(files, live.load_victoria_boundary())
    print("\nDetections by FIRMS type, before filtering:\n")
    print(summarise_types(df).to_string(index=False))
    df = apply_filters(
        df,
        start=args.start.date() if args.start is not None else None,
        end=args.end.date() if args.end is not None else None,
        keep_types=args.keep_types,
    )
    if df.empty:
        print("\nNo detections left after filtering, nothing to load.")
        return 0

    table = summarise(df)
    print("\nDetections in Victoria per year and satellite:\n")
    print(table.to_string())
    if args.summary_csv:
        table.to_csv(args.summary_csv)

    if not args.load:
        print("\nDry run, nothing written. Add --load to write to the database.")
        return 0

    password = os.environ.get("SUPABASE_PASSWORD")
    if not password:
        log.error("Set SUPABASE_PASSWORD to load (nothing was written)")
        return 1

    import psycopg2
    config = dict(live.DB_CONFIG, password=password, sslmode=os.environ.get("PGSSLMODE", "require"))
    with psycopg2.connect(**config) as connection:
        load(df, connection)
    return 0


if __name__ == "__main__":
    sys.exit(main())
