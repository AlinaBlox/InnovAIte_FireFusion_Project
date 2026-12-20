"""Tests for find_static_spots.py, using small made-up detections."""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import find_static_spots as spots  # noqa: E402


def det(lat, lon, year, kind, satellite="N"):
    return {"latitude": lat, "longitude": lon, "acq_date": f"{year}-03-01", "type": kind, "satellite": satellite}


def frame(rows):
    return pd.DataFrame(rows)


def test_keeps_a_spot_seen_as_static_across_years():
    rows = [det(-37.8325, 144.7880, y, 2) for y in (2016, 2017, 2018) for _ in range(4)]
    out = spots.find_spots(frame(rows))
    assert len(out) == 1
    assert out.loc[0, "years_seen"] == 3
    assert out.loc[0, "static_detections"] == 12


def test_drops_a_spot_seen_in_too_few_years():
    rows = [det(-37.8325, 144.7880, y, 2) for y in (2016, 2017) for _ in range(10)]
    assert spots.find_spots(frame(rows)).empty


def test_drops_a_spot_with_too_few_detections():
    rows = [det(-37.8325, 144.7880, y, 2) for y in (2016, 2017, 2018)]
    assert spots.find_spots(frame(rows)).empty


def test_counts_real_fires_at_the_same_spot():
    rows = [det(-37.8325, 144.7880, y, 2) for y in (2016, 2017, 2018) for _ in range(4)]
    rows += [det(-37.8326, 144.7881, 2019, 0)] * 3          # same cell, vegetation fire
    rows += [det(-36.5000, 146.0000, 2019, 0)] * 5          # somewhere else
    out = spots.find_spots(frame(rows))
    assert out.loc[0, "vegetation_detections"] == 3


def test_nothing_static_gives_an_empty_list():
    assert spots.find_spots(frame([det(-37.0, 145.0, 2016, 0)])).empty
    assert spots.find_spots(pd.DataFrame()).empty


def test_leaves_out_a_spot_that_is_mostly_real_fires():
    """Like S014: more than twice as many real fires as static ones."""
    rows = [det(-38.0628, 142.6672, y, 2) for y in (2018, 2023, 2025) for _ in range(4)]   # 12 static
    rows += [det(-38.0628, 142.6672, 2020, 0)] * 25                                        # 25 real
    assert spots.find_spots(frame(rows)).empty
    assert len(spots.find_spots(frame(rows), max_vegetation_ratio=3)) == 1


def test_keeps_a_spot_with_about_as_many_real_fires():
    """Like S008/S009: roughly equal, so it stays and gets flagged."""
    rows = [det(-37.7839, 144.7281, y, 2) for y in (2016, 2017, 2018) for _ in range(4)]   # 12 static
    rows += [det(-37.7839, 144.7281, 2020, 0)] * 13                                        # 13 real
    out = spots.find_spots(frame(rows))
    assert len(out) == 1
    assert out.loc[0, "vegetation_detections"] == 13
