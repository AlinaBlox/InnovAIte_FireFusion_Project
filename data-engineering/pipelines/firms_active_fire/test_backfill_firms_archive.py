"""
Tests for backfill_firms_archive.py.

The unit tests use small made-up FIRMS files. The database test needs a real
PostgreSQL database with schema.sql applied; point FIRMS_BACKFILL_TEST_DB at
an empty test database to run it (it is skipped otherwise). Never point it at
a shared database: it recreates the tables.
"""

import os
import sys
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import box

sys.path.insert(0, str(Path(__file__).resolve().parent))
import backfill_firms_archive as backfill  # noqa: E402

# A box over central Victoria stands in for the real boundary.
BOUNDARY = gpd.GeoDataFrame(geometry=[box(144.0, -38.0, 146.0, -36.0)], crs="EPSG:4326")

MODIS_HEADER = "latitude,longitude,brightness,scan,track,acq_date,acq_time,satellite,instrument,confidence,version,bright_t31,frp,daynight,type"
VIIRS_HEADER = "latitude,longitude,bright_ti4,scan,track,acq_date,acq_time,satellite,instrument,confidence,version,bright_ti5,frp,daynight,type"


def write(folder, name, header, rows):
    path = folder / name
    path.write_text(header + "\n" + "\n".join(rows) + "\n")
    return path


@pytest.fixture
def files(tmp_path):
    write(tmp_path, "modis_2016_Australia.csv", MODIS_HEADER, [
        "-37.1,145.1,320.5,1.0,1.0,2016-01-03,0027,Terra,MODIS,54,6.2,300.1,10.0,D,0",
        "-37.2,145.2,330.5,1.0,1.0,2016-01-05,430,Aqua,MODIS,82,6.2,301.1,20.0,D,0",   # time without leading 0
        "-31.0,151.0,330.5,1.0,1.0,2016-01-05,0430,Aqua,MODIS,82,6.2,301.1,20.0,D,0",  # NSW, outside
    ])
    write(tmp_path, "viirs-snpp_2016_Australia.csv", VIIRS_HEADER, [
        "-37.3,145.3,340.0,0.5,0.5,2016-02-01,0313,N,VIIRS,n,2,300.0,5.0,D,0",
        "-37.3,145.3,340.0,0.5,0.5,2016-02-01,0313,N,VIIRS,n,2,300.0,5.0,D,0",          # exact repeat
        "-37.4,145.4,340.0,0.5,0.5,2016-02-01,2561,N,VIIRS,l,2,300.0,5.0,N,0",          # bad time
    ])
    write(tmp_path, "viirs-jpss1_2024_Australia.csv", VIIRS_HEADER, [
        "-37.5,145.5,350.0,0.5,0.5,2024-12-31,2359,N20,VIIRS,h,2,300.0,9.0,N,0",
        "-37.6,145.6,350.0,0.5,0.5,2024-12-31,1200,N21,VIIRS,h,2,300.0,9.0,D,0",        # NOAA-21, not wanted
    ])
    write(tmp_path, "notes.csv", "a,b", ["1,2"])                                         # not a FIRMS file
    return tmp_path


def read(folder, years=None):
    return backfill.read_all(backfill.find_files(folder, years, tuple(backfill.PRODUCTS)), BOUNDARY)


def test_finds_only_firms_yearly_files(files):
    everything = tuple(backfill.PRODUCTS)
    names = [p.name for p, _ in backfill.find_files(files, products=everything)]
    assert names == ["modis_2016_Australia.csv", "viirs-jpss1_2024_Australia.csv", "viirs-snpp_2016_Australia.csv"]
    assert [p.name for p, _ in backfill.find_files(files, {2024}, everything)] == ["viirs-jpss1_2024_Australia.csv"]


def test_default_is_modis_and_snpp_only(files):
    """Agreed with Forecasting: no NOAA-20, so every year uses the same satellites."""
    names = [p.name for p, _ in backfill.find_files(files)]
    assert names == ["modis_2016_Australia.csv", "viirs-snpp_2016_Australia.csv"]


def test_modis_brightness_maps_to_live_columns(files):
    df = backfill.read_archive_file(files / "modis_2016_Australia.csv", "modis")
    assert df["bright_ti4"].tolist()[:2] == [320.5, 330.5]
    assert df["bright_ti5"].tolist()[:2] == [300.1, 301.1]


def test_other_satellites_are_dropped(files):
    df = backfill.read_archive_file(files / "viirs-jpss1_2024_Australia.csv", "viirs-jpss1")
    assert df["satellite"].tolist() == ["N20"]


def test_victoria_filter_cleaning_and_utc_time(files):
    df = read(files)

    # NSW row, the bad time, the repeat and NOAA-21 are gone.
    assert len(df) == 4
    assert sorted(df["satellite"]) == ["Aqua", "N", "N20", "Terra"]

    aqua = df[df["satellite"] == "Aqua"].iloc[0]
    assert aqua["acq_time"] == "0430"
    assert aqua["event_time_utc"] == pd.Timestamp("2016-01-05 04:30", tz="UTC")

    late = df[df["satellite"] == "N20"].iloc[0]
    assert late["event_time_utc"] == pd.Timestamp("2024-12-31 23:59", tz="UTC")


def test_summary_counts_per_year_and_satellite(files):
    table = backfill.summarise(read(files))
    assert table.loc[2016, "total"] == 3
    assert table.loc[2016, "N20"] == 0
    assert table.loc[2024, "N20"] == 1


def test_grid_matches_live_pipeline(files):
    df = backfill.add_grid(read(files))
    live = backfill.live
    for r in df.itertuples():
        assert (r.grid_lat, r.grid_lon) == live.snap_to_grid(r.latitude, r.longitude)
        assert r.region == live.assign_region(r.grid_lat, r.grid_lon)


def test_load_refuses_without_password(files, monkeypatch, caplog):
    monkeypatch.delenv("SUPABASE_PASSWORD", raising=False)
    monkeypatch.setattr(backfill.live, "load_victoria_boundary", lambda: BOUNDARY)
    assert backfill.main(["--input-dir", str(files), "--load"]) == 1
    assert "SUPABASE_PASSWORD" in caplog.text


@pytest.fixture
def gap_years(tmp_path):
    """2018 and 2022 files, where only part of the year is missing."""
    write(tmp_path, "viirs-snpp_2018_Australia.csv", VIIRS_HEADER, [
        "-37.1,145.1,340.0,0.5,0.5,2018-03-10,0300,N,VIIRS,n,2,300.0,5.0,D,0",
        "-37.2,145.2,340.0,0.5,0.5,2018-06-30,2359,N,VIIRS,n,2,300.0,5.0,N,2",   # static source
        "-37.3,145.3,340.0,0.5,0.5,2018-07-01,0000,N,VIIRS,n,2,300.0,5.0,N,0",   # already covered
    ])
    write(tmp_path, "viirs-snpp_2022_Australia.csv", VIIRS_HEADER, [
        "-37.4,145.4,340.0,0.5,0.5,2022-07-31,0300,N,VIIRS,n,2,300.0,5.0,D,0",   # already covered
        "-37.5,145.5,340.0,0.5,0.5,2022-08-01,0000,N,VIIRS,h,2,300.0,5.0,N,0",
    ])
    return tmp_path


def test_type_is_kept_and_counted(gap_years):
    df = read(gap_years)
    assert df["type"].tolist().count(2) == 1
    types = backfill.summarise_types(df).set_index("type")
    assert types.loc[0, "detections"] == 4
    assert types.loc[2, "meaning"] == "other static land source"


def test_date_range_keeps_only_the_gap(gap_years):
    from datetime import date

    df = read(gap_years)
    early = backfill.apply_filters(df[df["acq_date"] < date(2019, 1, 1)], end=date(2018, 6, 30))
    late = backfill.apply_filters(df[df["acq_date"] > date(2019, 1, 1)], start=date(2022, 8, 1))
    assert [str(d) for d in early["acq_date"]] == ["2018-03-10", "2018-06-30"]
    assert [str(d) for d in late["acq_date"]] == ["2022-08-01"]


def test_keep_vegetation_fires_only(gap_years):
    df = backfill.apply_filters(read(gap_years), keep_types=backfill.DEFAULT_KEEP_TYPES)
    assert set(df["type"]) == {0}
    assert len(df) == 4


def test_nothing_left_after_filtering_does_not_crash(gap_years, monkeypatch, capsys):
    """Stefan's review: an empty result used to raise IndexError in load()."""
    from datetime import date

    empty = backfill.apply_filters(read(gap_years), start=date(2030, 1, 1))
    assert empty.empty
    assert backfill.load(empty, connection=None) == 0

    monkeypatch.setattr(backfill.live, "load_victoria_boundary", lambda: BOUNDARY)
    monkeypatch.setenv("SUPABASE_PASSWORD", "unused")
    args = ["--input-dir", str(gap_years), "--start", "2030-01-01", "--load"]
    assert backfill.main(args) == 0
    assert "No detections left" in capsys.readouterr().out


DB_URL = os.environ.get("FIRMS_BACKFILL_TEST_DB")


@pytest.mark.skipif(not DB_URL, reason="FIRMS_BACKFILL_TEST_DB not set")
def test_load_is_idempotent_and_keeps_live_rows(files):
    psycopg2 = pytest.importorskip("psycopg2")
    schema = (Path(__file__).parent / "schema.sql").read_text()
    df = read(files)

    with psycopg2.connect(DB_URL) as conn:
        with conn.cursor() as cur:
            cur.execute(schema)
            # One live row that the backfill also contains (same pixel and time).
            cur.execute("INSERT INTO Location_Registry (grid_latitude, grid_longitude) VALUES (0, 0) RETURNING location_id")
            lid = cur.fetchone()[0]
            cur.execute("INSERT INTO Time_Registry (datetime_record) VALUES ('2016-01-03 00:27+00') RETURNING time_id")
            tid = cur.fetchone()[0]
            cur.execute("""INSERT INTO Fire_Incident_Record (location_id, time_id, original_latitude,
                original_longitude, record_type, source, satellite, acq_date, acq_time)
                VALUES (%s, %s, -37.1, 145.1, 'ACTIVE', 'NASA_FIRMS', 'Terra', '2016-01-03', '0027')""", (lid, tid))
        conn.commit()

        assert backfill.load(df, conn) == 3
        assert backfill.load(df, conn) == 0

        with conn.cursor() as cur:
            cur.execute("SELECT record_type, count(*) FROM Fire_Incident_Record GROUP BY 1 ORDER BY 1")
            assert cur.fetchall() == [("ACTIVE", 1), ("HISTORICAL", 3)]
            cur.execute("""SELECT count(*) FROM Fire_Incident_Record r JOIN Time_Registry t USING (time_id)
                           WHERE to_char(t.datetime_record AT TIME ZONE 'UTC', 'HH24MI') <> r.acq_time""")
            assert cur.fetchone()[0] == 0
