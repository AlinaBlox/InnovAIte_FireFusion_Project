"""
Tests for transform_live_firms_data() in realtime_ingest_firms.py.

The realtime feed writes to the same Fire_Events table as the historical
loader, so it must follow the same rules: invalid values don't crash it,
and detections that differ only by UTC time are both kept.

No network or database is used. requests, dotenv and the DB connection are
stubbed so only the transform runs.
"""

import importlib.util
import math
import sys
import types
from pathlib import Path

import pandas as pd

_DIR = Path(__file__).resolve().parent

# Stub modules the transform doesn't need, so the test runs without a DB.
for _name in ["requests", "dotenv", "sqlalchemy", "db_connection"]:
    if _name not in sys.modules:
        _stub = types.ModuleType(_name)
        _stub.load_dotenv = lambda *a, **k: None
        _stub.text = lambda sql: sql
        _stub.get_db_engine = lambda: None
        sys.modules[_name] = _stub

if str(_DIR) not in sys.path:
    sys.path.insert(0, str(_DIR))

_spec = importlib.util.spec_from_file_location(
    "realtime_ingest_firms", _DIR / "realtime_ingest_firms.py"
)
realtime = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(realtime)


def _raw(rows):
    return pd.DataFrame(
        rows,
        columns=["latitude", "longitude", "acq_date", "acq_time", "confidence"],
    )


def test_keeps_utc_time_and_rating():
    out = realtime.transform_live_firms_data(
        _raw([[-37.5, 145.2, "2026-12-01", 345, "n"]])
    )

    assert len(out) == 1
    assert out["event_time_utc"].iloc[0] == pd.Timestamp("2026-12-01 03:45", tz="UTC")
    assert out["confidence_score"].iloc[0] == 60
    assert out["confidence_rating"].iloc[0] == "n"


def test_same_spot_different_times_both_kept():
    out = realtime.transform_live_firms_data(_raw([
        [-37.5, 145.2, "2026-12-01", 345, "n"],
        [-37.5, 145.2, "2026-12-01", 1530, "n"],
    ]))

    assert len(out) == 2


def test_exact_repeat_in_api_response_removed():
    out = realtime.transform_live_firms_data(_raw([
        [-37.5, 145.2, "2026-12-01", 345, "n"],
        [-37.5, 145.2, "2026-12-01", 345, "n"],
    ]))

    assert len(out) == 1


def test_inf_confidence_and_fractional_time_do_not_crash():
    out = realtime.transform_live_firms_data(_raw([
        [-37.5, 145.2, "2026-12-01", 345, "inf"],    # dropped
        [-37.6, 145.3, "2026-12-01", 345.5, "h"],    # kept, blank time
        [-37.7, 145.4, "2026-12-01", 400, math.inf], # dropped
    ]))

    assert len(out) == 1
    assert out["confidence_score"].iloc[0] == 90
    assert pd.isna(out["event_time_utc"].iloc[0])
