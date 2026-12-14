"""
Tests for transform_firms.py (historical FIRMS -> Fire_Events CSV).

Covers the Sprint 1 fix: keep confidence ratings (including VIIRS letters)
and the UTC detection time, and keep columns aligned row-for-row.

Note: Victoria filtering is a separate task (Victoria filter), so both the
Victorian and the NSW detection are expected to come through here.
"""

import importlib.util
from pathlib import Path

import pandas as pd

_MODULE_PATH = Path(__file__).resolve().parent / "transform_firms.py"
_spec = importlib.util.spec_from_file_location("transform_firms", _MODULE_PATH)
transform_firms = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(transform_firms)


def _raw(rows):
    return pd.DataFrame(
        rows,
        columns=["latitude", "longitude", "acq_date", "acq_time", "confidence"],
    )


def test_letter_confidence_rows_are_kept():
    raw = _raw([
        [-37.50, 145.20, "2020-01-04", 345, "n"],   # Victoria
        [-33.70, 150.30, "2020-01-04", 1520, "h"],  # NSW
    ])
    out = transform_firms.transform_firms(raw)

    assert len(out) == 2
    assert out["confidence_rating"].tolist() == ["n", "h"]
    assert out["confidence_score"].tolist() == [60, 90]


def test_numeric_and_word_confidence():
    raw = _raw([
        [-37.5, 145.2, "2020-01-04", 100, "85"],
        [-37.6, 145.3, "2020-01-04", 100, "Low"],
    ])
    out = transform_firms.transform_firms(raw)

    assert out["confidence_score"].tolist() == [85, 30]
    assert out["confidence_rating"].tolist() == ["85", "Low"]


def test_utc_time_is_kept_and_zero_padded():
    raw = _raw([
        [-37.5, 145.2, "2020-01-04", 345, "n"],   # 03:45 UTC
        [-37.6, 145.3, "2020-01-04", 5, "n"],     # 00:05 UTC
        [-37.7, 145.4, "2020-01-04", 2359, "n"],  # 23:59 UTC
    ])
    out = transform_firms.transform_firms(raw)

    assert out["event_time_utc"].tolist() == [
        "2020-01-04T03:45:00Z",
        "2020-01-04T00:05:00Z",
        "2020-01-04T23:59:00Z",
    ]
    assert out["event_date"].astype(str).tolist() == ["2020-01-04"] * 3


def test_invalid_time_keeps_row_with_blank_time():
    raw = _raw([[-37.5, 145.2, "2020-01-04", 2575, "n"]])
    out = transform_firms.transform_firms(raw)

    assert len(out) == 1
    assert pd.isna(out["event_time_utc"].iloc[0])


def test_columns_stay_aligned_after_rows_are_dropped():
    raw = _raw([
        [-37.1, 145.1, "2018-06-01", 100, "n"],  # outside date range
        [-37.2, 145.2, "not-a-date", 100, "n"],  # invalid date
        [-37.3, 145.3, "2020-01-04", 600, "h"],
        [None, 145.4, "2020-01-04", 700, "n"],   # missing latitude
        [-37.5, 145.5, "2020-01-05", 800, "l"],
    ])
    out = transform_firms.transform_firms(raw)

    assert out["event_id"].tolist() == [1, 2]
    assert out["latitude"].tolist() == [-37.3, -37.5]
    assert out["longitude"].tolist() == [145.3, 145.5]
    assert out["event_time_utc"].tolist() == [
        "2020-01-04T06:00:00Z",
        "2020-01-05T08:00:00Z",
    ]
    assert out["confidence_rating"].tolist() == ["h", "l"]


def test_output_columns():
    raw = _raw([[-37.5, 145.2, "2020-01-04", 345, "n"]])
    out = transform_firms.transform_firms(raw)
    assert list(out.columns) == transform_firms.OUTPUT_COLUMNS


# --- Review feedback on PR #288 -------------------------------------------

import math

import pytest


@pytest.mark.parametrize(
    "bad_time",
    [345.5, math.inf, -math.inf, -1, 2400, 2575, 160, "abc", None],
    ids=["fractional", "inf", "-inf", "negative", "2400", "2575",
         "minutes-60", "text", "missing"],
)
def test_malformed_acq_time_keeps_detection_with_blank_time(bad_time):
    """A malformed acq_time must not abort the export (lisaying83)."""
    raw = _raw([
        [-37.5, 145.2, "2020-01-04", bad_time, "n"],
        [-37.6, 145.3, "2020-01-04", 345, "n"],
    ])
    out = transform_firms.transform_firms(raw)

    assert len(out) == 2
    assert pd.isna(out["event_time_utc"].iloc[0])
    assert out["event_time_utc"].iloc[1] == "2020-01-04T03:45:00Z"


def test_boundary_times_are_valid():
    raw = _raw([
        [-37.5, 145.2, "2020-01-04", 0, "n"],
        [-37.6, 145.3, "2020-01-04", 2359.0, "n"],  # whole-number float
    ])
    out = transform_firms.transform_firms(raw)

    assert out["event_time_utc"].tolist() == [
        "2020-01-04T00:00:00Z",
        "2020-01-04T23:59:00Z",
    ]


@pytest.mark.parametrize(
    "bad_confidence",
    ["inf", "-inf", math.inf, 150, -5, "abc", None],
    ids=["inf-text", "-inf-text", "inf", "over-100", "negative", "text", "missing"],
)
def test_invalid_confidence_does_not_stop_export(bad_confidence):
    """inf / out-of-range confidence is dropped instead of crashing (stefan-mcf)."""
    raw = _raw([
        [-37.5, 145.2, "2020-01-04", 345, bad_confidence],
        [-37.6, 145.3, "2020-01-04", 400, "h"],
    ])
    out = transform_firms.transform_firms(raw)

    assert len(out) == 1
    assert out["confidence_rating"].tolist() == ["h"]
    assert out["confidence_score"].tolist() == [90]


def test_same_spot_day_confidence_different_times_both_kept():
    """Separate satellite passes are separate detections (stefan-mcf)."""
    raw = _raw([
        [-37.5, 145.2, "2020-01-04", 345, "n"],
        [-37.5, 145.2, "2020-01-04", 1530, "n"],
    ])
    out = transform_firms.transform_firms(raw)

    assert len(out) == 2
    assert out["event_time_utc"].tolist() == [
        "2020-01-04T03:45:00Z",
        "2020-01-04T15:30:00Z",
    ]


def test_exact_duplicate_detection_is_removed():
    raw = _raw([
        [-37.5, 145.2, "2020-01-04", 345, "n"],
        [-37.5, 145.2, "2020-01-04", 345, "n"],
    ])
    out = transform_firms.transform_firms(raw)

    assert len(out) == 1
    assert out["event_id"].tolist() == [1]
