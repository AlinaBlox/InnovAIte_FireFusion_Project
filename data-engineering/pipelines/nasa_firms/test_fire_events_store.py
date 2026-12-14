"""
Database tests for the shared Fire_Events rules (fire_events_store.py).

These need a real PostgreSQL 15+ database, because the rules rely on
ON CONFLICT and NULLS NOT DISTINCT. Point FIRMS_TEST_DATABASE_URL at an
empty test database to run them, e.g.

    FIRMS_TEST_DATABASE_URL=postgresql+psycopg2://postgres@localhost:5432/firms_test \
        pytest test_fire_events_store.py

Without it they are skipped. Never point it at a shared database: each test
drops and recreates "Fire_Events".
"""

import os
import sys
from pathlib import Path

import pandas as pd
import pytest

sqlalchemy = pytest.importorskip("sqlalchemy")
if not hasattr(sqlalchemy, "create_engine"):  # stubbed by another test module
    pytest.skip("real SQLAlchemy not available", allow_module_level=True)

from sqlalchemy import create_engine, text  # noqa: E402

DB_URL = os.environ.get("FIRMS_TEST_DATABASE_URL")
if not DB_URL:
    pytest.skip("FIRMS_TEST_DATABASE_URL not set", allow_module_level=True)

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fire_events_store as store  # noqa: E402

HIST = "NASA FIRMS"
LIVE = "VIIRS_SNPP_NRT"


@pytest.fixture
def engine():
    eng = create_engine(DB_URL)
    with eng.begin() as c:
        c.execute(text('DROP TABLE IF EXISTS "Fire_Events"'))
        store.ensure_schema(c)
    yield eng
    eng.dispose()


def det(lat, lon, day, time=None, conf=60, rating="n", source=HIST):
    return {
        "latitude": lat,
        "longitude": lon,
        "event_date": day,
        "event_time_utc": f"{day}T{time}:00Z" if time else None,
        "confidence_score": conf,
        "confidence_rating": rating,
        "source_system": source,
    }


def load(engine, rows, source):
    df = store.prepare(pd.DataFrame(rows), default_source=source)
    with engine.begin() as c:
        store.ensure_schema(c)
        return store.upsert_detections(c, df)


def rows(engine):
    q = 'SELECT event_id, latitude, event_time_utc, source_system FROM "Fire_Events" ORDER BY event_id'
    return pd.read_sql(text(q), engine)


HISTORICAL = [det(-37.5, 145.2, "2020-01-04", "03:45"), det(-37.5, 145.2, "2020-01-04", "15:30")]
REALTIME = [
    det(-37.9, 146.0, "2026-12-01", "03:45", source=LIVE),
    det(-37.9, 146.0, "2026-12-01", "15:30", source=LIVE),
    det(-36.1, 146.9, "2026-12-01", "04:10", source=LIVE),
]


def test_realtime_then_historical_keeps_realtime_rows(engine):
    """Stefan's case: a historical reload must not clear realtime rows."""
    load(engine, REALTIME, LIVE)
    load(engine, HISTORICAL, HIST)

    out = rows(engine)
    assert (out.source_system == LIVE).sum() == 3
    assert (out.source_system == HIST).sum() == 2


def test_historical_then_realtime_keeps_both(engine):
    load(engine, HISTORICAL, HIST)
    load(engine, REALTIME, LIVE)

    out = rows(engine)
    assert len(out) == 5
    assert out.event_id.is_unique


def test_load_order_gives_same_result(engine):
    load(engine, REALTIME, LIVE)
    load(engine, HISTORICAL, HIST)
    a = rows(engine).drop(columns="event_id").sort_values(["latitude", "event_time_utc"]).reset_index(drop=True)

    with engine.begin() as c:
        c.execute(text('DROP TABLE "Fire_Events"'))
    load(engine, HISTORICAL, HIST)
    load(engine, REALTIME, LIVE)
    b = rows(engine).drop(columns="event_id").sort_values(["latitude", "event_time_utc"]).reset_index(drop=True)

    pd.testing.assert_frame_equal(a, b)


def test_repeated_replay_adds_nothing(engine):
    load(engine, HISTORICAL, HIST)
    load(engine, REALTIME, LIVE)
    count = len(rows(engine))

    assert load(engine, HISTORICAL, HIST) == 0
    assert load(engine, REALTIME, LIVE) == 0
    assert load(engine, HISTORICAL + REALTIME, HIST) == 0
    assert len(rows(engine)) == count


def test_older_blank_time_row_gets_time_filled_not_duplicated(engine):
    """Stefan's second case: replaying an older detection with a blank time."""
    load(engine, [det(-37.5, 145.2, "2020-01-04", None)], HIST)
    old_id = rows(engine).event_id.iloc[0]

    load(engine, [det(-37.5, 145.2, "2020-01-04", "03:45")], HIST)

    out = rows(engine)
    assert len(out) == 1
    assert out.event_id.iloc[0] == old_id
    assert out.event_time_utc.iloc[0] == pd.Timestamp("2020-01-04 03:45", tz="UTC")


def test_blank_row_takes_earliest_time_and_later_pass_is_added(engine):
    load(engine, [det(-37.5, 145.2, "2020-01-04", None)], HIST)
    old_id = rows(engine).event_id.iloc[0]

    load(engine, [det(-37.5, 145.2, "2020-01-04", "15:30"), det(-37.5, 145.2, "2020-01-04", "03:45")], HIST)

    out = rows(engine).sort_values("event_time_utc").reset_index(drop=True)
    assert len(out) == 2
    assert out.event_id.iloc[0] == old_id
    assert out.event_time_utc.tolist() == [
        pd.Timestamp("2020-01-04 03:45", tz="UTC"),
        pd.Timestamp("2020-01-04 15:30", tz="UTC"),
    ]


def test_blank_time_detection_not_added_when_timed_row_exists(engine):
    load(engine, [det(-37.5, 145.2, "2020-01-04", "03:45")], HIST)
    assert load(engine, [det(-37.5, 145.2, "2020-01-04", None)], HIST) == 0
    assert len(rows(engine)) == 1


def test_blank_and_timed_in_same_batch_store_one_row(engine):
    load(engine, [det(-37.5, 145.2, "2020-01-04", None), det(-37.5, 145.2, "2020-01-04", "03:45")], HIST)

    out = rows(engine)
    assert len(out) == 1
    assert out.event_time_utc.notna().all()


def test_upgrade_from_old_table_with_old_index_and_duplicates(engine):
    """A table left by the old realtime loader is upgraded in place."""
    with engine.begin() as c:
        c.execute(text('DROP TABLE "Fire_Events"'))
        c.execute(text('''CREATE TABLE "Fire_Events" (event_id INTEGER PRIMARY KEY, weather_id INTEGER,
            topo_id INTEGER, fuel_id INTEGER, facility_id INTEGER, latitude DOUBLE PRECISION NOT NULL,
            longitude DOUBLE PRECISION NOT NULL, event_date DATE NOT NULL, confidence_score INTEGER,
            source_system VARCHAR(100) NOT NULL)'''))
        c.execute(text('''INSERT INTO "Fire_Events" VALUES
            (1,NULL,NULL,NULL,NULL,-37.5,145.2,'2020-01-04',60,'NASA FIRMS'),
            (2,NULL,NULL,NULL,NULL,-37.5,145.2,'2020-01-04',60,'NASA FIRMS')'''))
        c.execute(text('CREATE INDEX uq_fire_events_realtime ON "Fire_Events" (latitude)'))

    load(engine, [det(-37.5, 145.2, "2020-01-04", "03:45")], HIST)

    out = rows(engine)
    assert len(out) == 1
    assert out.event_id.iloc[0] == 1
    assert out.event_time_utc.notna().all()


def detail(engine):
    q = '''SELECT event_id, event_time_utc, confidence_rating, weather_id
           FROM "Fire_Events" ORDER BY event_time_utc NULLS FIRST, event_id'''
    return pd.read_sql(text(q), engine)


def test_filled_blank_row_keeps_time_and_rating_from_same_input(engine):
    """Stefan's fourth-review case 1: time and rating must come from one row."""
    load(engine, [det(-37.5, 145.2, "2020-01-04", None, rating=None)], HIST)
    old_id = rows(engine).event_id.iloc[0]

    load(engine, [
        det(-37.5, 145.2, "2020-01-04", "03:45", rating="n"),
        det(-37.5, 145.2, "2020-01-04", "15:30", rating="60"),
    ], HIST)

    out = detail(engine)
    assert len(out) == 2
    assert out.event_id.iloc[0] == old_id
    assert out.event_time_utc.tolist() == [
        pd.Timestamp("2020-01-04 03:45", tz="UTC"),
        pd.Timestamp("2020-01-04 15:30", tz="UTC"),
    ]
    assert out.confidence_rating.tolist() == ["n", "60"]


def test_removing_blank_copy_keeps_its_weather_link(engine):
    """Stefan's fourth-review case 2: the surviving row keeps weather_id."""
    with engine.begin() as c:
        c.execute(text('''INSERT INTO "Fire_Events"
            (event_id, weather_id, latitude, longitude, event_date, event_time_utc,
             confidence_score, confidence_rating, source_system) VALUES
            (1, 81,   -37.5, 145.2, '2020-01-04', NULL,                      60, NULL, 'NASA FIRMS'),
            (2, NULL, -37.5, 145.2, '2020-01-04', '2020-01-04T03:45:00Z', 60, 'n',  'NASA FIRMS')'''))

    load(engine, [det(-37.5, 145.2, "2020-01-04", "03:45")], HIST)

    out = detail(engine)
    assert len(out) == 1
    assert out.event_id.iloc[0] == 2
    assert out.weather_id.iloc[0] == 81


def test_removing_exact_duplicate_keeps_its_weather_link(engine):
    """Same idea for exact repeats cleaned up when an old table is upgraded."""
    with engine.begin() as c:
        c.execute(text('DROP TABLE "Fire_Events"'))
        c.execute(text('''CREATE TABLE "Fire_Events" (event_id INTEGER PRIMARY KEY, weather_id INTEGER,
            topo_id INTEGER, fuel_id INTEGER, facility_id INTEGER, latitude DOUBLE PRECISION NOT NULL,
            longitude DOUBLE PRECISION NOT NULL, event_date DATE NOT NULL, confidence_score INTEGER,
            source_system VARCHAR(100) NOT NULL)'''))
        c.execute(text('''INSERT INTO "Fire_Events" VALUES
            (1,NULL,NULL,NULL,NULL,-37.5,145.2,'2020-01-04',60,'NASA FIRMS'),
            (2,81,  NULL,NULL,NULL,-37.5,145.2,'2020-01-04',60,'NASA FIRMS')'''))

    load(engine, [det(-37.5, 145.2, "2020-01-04", "03:45")], HIST)

    out = detail(engine)
    assert len(out) == 1
    assert out.event_id.iloc[0] == 1
    assert out.weather_id.iloc[0] == 81


ORDER_CASE_BLANK = [det(-37.5, 145.2, "2020-01-04", None, rating="60")]
ORDER_CASE_TIMED = [
    det(-37.5, 145.2, "2020-01-04", "03:45", rating="n"),
    det(-37.5, 145.2, "2020-01-04", "15:30", rating="60"),
]


def ratings_by_time(engine):
    out = detail(engine)
    return list(zip(out.event_time_utc.dt.strftime("%H:%M"), out.confidence_rating))


@pytest.mark.parametrize("blank_first", [True, False])
def test_rating_does_not_depend_on_load_order(engine, blank_first):
    """Stefan's fifth-review case: an untimed row that already has a rating."""
    batches = [ORDER_CASE_BLANK, ORDER_CASE_TIMED] if blank_first else [ORDER_CASE_TIMED, ORDER_CASE_BLANK]
    for batch in batches:
        load(engine, batch, HIST)
    load(engine, ORDER_CASE_TIMED, HIST)  # replaying the timed rows changes nothing

    assert ratings_by_time(engine) == [("03:45", "n"), ("15:30", "60")]
