"""
Find likely static heat sources (factories, gas plants, etc.) in Victoria
from the FIRMS archive.

Why
---
The archive files tell us when a detection is a static land source
(type = 2), but the live NRT feed has no `type` column. So we build a list of
spots that NASA keeps marking as static, year after year, and the live
pipeline can FLAG (not delete) detections at those spots.

How
---
- Read the FIRMS country yearly CSVs (same files and Victoria filter as
  backfill_firms_archive.py). All satellites are used here: more data gives a
  better list of spots.
- Snap static (type 2) detections to a small grid (default 0.005 degrees,
  about 500 m, roughly one VIIRS pixel plus a little).
- Keep a cell only if it shows up as static in at least --min-years
  different years and has at least --min-detections static detections.
- For each kept spot, also count the vegetation-fire (type 0) detections in
  the same cell, so reviewers can see if real fires happen there too.
- Drop a spot if its real fires outnumber its static detections by more than
  --max-vegetation-ratio (default 2). Those places are mostly real fires, and
  flagging them could hide genuine bushfires (agreed with Full-Stack).

Nothing is deleted or written to the database. The output is a CSV for the
team to review.

Usage
-----
    python find_static_spots.py --input-dir ../nasa_firms/backfill_raw --out static_spots.csv
"""

import argparse
import logging
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import backfill_firms_archive as backfill  # noqa: E402

log = logging.getLogger("firms_static_spots")

STATIC_TYPE = 2
VEGETATION_TYPE = 0

COLUMNS = [
    "spot_id", "latitude", "longitude", "years_seen", "first_year", "last_year",
    "static_detections", "vegetation_detections", "satellites",
]


def to_cell(series, cell_size):
    """Index of the grid cell a coordinate falls in."""
    return np.floor(series.to_numpy(float) / cell_size).astype(np.int64)


def find_spots(df, cell_size=0.005, min_years=3, min_detections=10, max_vegetation_ratio=2.0):
    """Return one row per spot that looks like a static heat source."""
    if df.empty:
        return pd.DataFrame(columns=COLUMNS)

    df = df.copy()
    df["year"] = pd.to_datetime(df["acq_date"]).dt.year
    df["cell_lat"] = to_cell(df["latitude"], cell_size)
    df["cell_lon"] = to_cell(df["longitude"], cell_size)
    cell = ["cell_lat", "cell_lon"]

    static = df[df["type"] == STATIC_TYPE]
    if static.empty:
        return pd.DataFrame(columns=COLUMNS)

    spots = static.groupby(cell).agg(
        latitude=("latitude", "mean"),
        longitude=("longitude", "mean"),
        years_seen=("year", "nunique"),
        first_year=("year", "min"),
        last_year=("year", "max"),
        static_detections=("year", "size"),
        satellites=("satellite", lambda s: ",".join(sorted(s.unique()))),
    ).reset_index()

    spots = spots[(spots["years_seen"] >= min_years) & (spots["static_detections"] >= min_detections)]

    vegetation = df[df["type"] == VEGETATION_TYPE].groupby(cell).size().rename("vegetation_detections")
    spots = spots.merge(vegetation, how="left", left_on=cell, right_index=True)
    spots["vegetation_detections"] = spots["vegetation_detections"].fillna(0).astype(int)

    mostly_real = spots["vegetation_detections"] > max_vegetation_ratio * spots["static_detections"]
    if mostly_real.any():
        log.info(f"Left out {int(mostly_real.sum())} spot(s) where real fires outnumber static "
                 f"detections more than {max_vegetation_ratio:g} to 1")
        spots = spots[~mostly_real]

    spots = spots.sort_values("static_detections", ascending=False).reset_index(drop=True)
    spots["spot_id"] = [f"S{i:03d}" for i in range(1, len(spots) + 1)]
    spots["latitude"] = spots["latitude"].round(4)
    spots["longitude"] = spots["longitude"].round(4)
    return spots[COLUMNS]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--input-dir", required=True, help="Folder with the FIRMS yearly CSVs")
    parser.add_argument("--out", default="static_spots.csv", help="Where to save the list")
    parser.add_argument("--cell-size", type=float, default=0.005, help="Grid size in degrees (default 0.005, about 500 m)")
    parser.add_argument("--min-years", type=int, default=3, help="Static in at least this many different years")
    parser.add_argument("--min-detections", type=int, default=10, help="At least this many static detections")
    parser.add_argument("--max-vegetation-ratio", type=float, default=2.0,
                        help="Leave out spots with more than this many real fires per static detection (default 2)")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

    files = backfill.find_files(args.input_dir, products=tuple(backfill.PRODUCTS))
    if not files:
        log.error("No FIRMS yearly files found")
        return 1

    df = backfill.read_all(files, backfill.live.load_victoria_boundary())
    years = sorted(pd.to_datetime(df["acq_date"]).dt.year.unique())
    spots = find_spots(df, args.cell_size, args.min_years, args.min_detections, args.max_vegetation_ratio)
    spots.to_csv(args.out, index=False)

    static_total = int((df["type"] == STATIC_TYPE).sum())
    covered = int(spots["static_detections"].sum())
    print(f"\nYears read: {', '.join(map(str, years))}")
    print(f"Static detections in Victoria: {static_total:,}")
    print(f"Spots found: {len(spots)} (covering {covered:,} of them, "
          f"{100 * covered / static_total if static_total else 0:.0f}%)")
    print(f"Saved to {args.out}\n")
    print(spots.head(15).to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
