"""Offline tests for the frozen summer comparison."""
import csv
import gzip
import json
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from capture_matched import DAY, SITES, UNITS
from capture_summer import DEC, ICON, IFS, SUMMER, jobs
from grid_survey import candidates, inside, query, rectangles, repeat_jobs, survey
from summer_grid import audit, crosswalk, extract, missing_run, report, validate_grid


def record(day, model, point, value=0):
    start = datetime.combine(day-DAY, datetime.min.time())
    times = [(start + timedelta(hours=i)).isoformat(timespec="minutes") for i in range(48)]
    return dict(latitude=point[0], longitude=point[1], utc_offset_seconds=0,
                hourly_units=dict(UNITS), hourly=dict(time=times, **{k: [value]*48 for k in UNITS}))


class SummerTests(unittest.TestCase):
    def setUp(self):
        self.cell = (0.0, 0.0)
        self.native = (0.01, 0.01)
        self.targets = {"site": (self.cell, self.native)}

    def load(self, model, day):
        return record(day, model, self.native if model == ICON else self.cell),

    def test_calendar(self):
        self.assertEqual(len(set(jobs())), 312)
        self.assertEqual(len(set(repeat_jobs())), 106)
        self.assertEqual(sum(day < DEC.replace(month=3) and m == ICON for m, day in jobs()), 90)

    def test_strict_containment(self):
        box = (-0.02, -0.02, 0.02, 0.02)
        self.assertFalse(inside(box, 0.02, 0))
        self.assertEqual(candidates({"site": box}), {"site": self.cell})
        with self.assertRaises(ValueError):
            crosswalk({"site": box, "duplicate": box}, [self.cell]*len(SITES))

    def test_registration(self):
        validate_grid(self.load(ICON, DEC), self.targets, ICON)
        with self.assertRaises(ValueError):
            validate_grid(self.load(ICON, DEC), self.targets, IFS)
        with self.assertRaises(ValueError):
            validate_grid(self.load(IFS, DEC), self.targets, ICON)

    def test_only_training_rectangles(self):
        ring = [[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]
        crossed = [ring[i] for i in (0, 2, 1, 3, 4)]
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "geometry.gz"
            with gzip.open(path, "wt", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(["grid_id", "datetime", "skin_temperature_c", ".geo"])
                for key, value, points in [("site", "0", ring), ("bad", "2", crossed),
                                           ("absent", "", ring)]:
                    writer.writerow([key, "2021-01-01 00:00", value,
                                     json.dumps(dict(type="Polygon", coordinates=[points]))])
            with self.assertRaises(ValueError):
                rectangles(path)
            with patch("grid_survey.verify_polygons"):
                self.assertEqual(rectangles(path), {"site": (0, 0, 1, 1)})

    def test_survey_checks_request_and_order(self):
        boxes = {"site": (-0.02, -0.02, 0.02, 0.02)}
        url = query(ICON, DEC, [self.cell], True)
        params = parse_qs(urlsplit(url).query)
        self.assertEqual(params["run"], ["2026-11-30T00:00"])
        self.assertEqual(params["cell_selection"], ["nearest"])
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            data, = self.load(ICON, DEC)
            for request, index in [(url, 0), (url, 1), (url+"x", 0)]:
                data["location_id"] = index
                with gzip.open(folder / f"survey-{DEC}.json.gz", "wt") as f:
                    json.dump(dict(url=request, data=[data]), f)
                if request == url and index == 0:
                    self.assertEqual(survey(folder, boxes, DEC), self.targets)
                else:
                    with self.assertRaises(ValueError):
                        survey(folder, boxes, DEC)

    def test_provider_errors(self):
        error = dict(error=True, reason="The requested model run is not available. "
                     "Model: ecmwf_ifs025, run: 2025-11-30T00:00Z")
        self.assertTrue(missing_run(error, IFS, SUMMER))
        with self.assertRaises(ValueError):
            missing_run(error, IFS, SUMMER+DAY)
        with self.assertRaises(ValueError):
            missing_run(dict(error=True, reason="rate limit"), ICON, SUMMER)

    def test_null_vs_partial(self):
        data = record(DEC, ICON, self.native, None)
        data["hourly_units"]["temperature_2m"] = "undefined"
        self.assertIsNone(extract(data, ICON, DEC, DEC-DAY))
        data["hourly"]["temperature_2m"][24] = 0
        with self.assertRaises(ValueError):
            extract(data, ICON, DEC, DEC-DAY)
        data = record(DEC, ICON, self.native, None)
        data["hourly"]["time"][24] = "2020-01-01T00:00"
        with self.assertRaises(ValueError):
            extract(data, ICON, DEC, DEC-DAY)

    def test_missing_icon_preserves_ifs_only(self):
        def load(m, d):
            if m == ICON:
                return record(d, m, self.native, None),
            return self.load(m, d)
        coverage, paired, independent = audit(load, self.targets, DEC, DEC+DAY)
        self.assertEqual(len(independent), 2)
        self.assertEqual(paired, [])
        self.assertEqual(report(coverage, paired)["issues"], {"icon_global/null_day": 2})

    def test_negative_quarantines_one_pair(self):
        def load(m, d):
            data, = self.load(m, d)
            if m == IFS:
                data["hourly"]["precipitation"][36] = -0.03
            return data,
        coverage, paired, _ = audit(load, self.targets, DEC, DEC+DAY)
        self.assertEqual(coverage[1]["issues"], {IFS: "negative_rain"})
        self.assertEqual(len(paired), 1)
        self.assertEqual(paired[0]["start"], "2026-12-01T00:00Z")
        self.assertEqual(report(coverage, paired)["scores"]["all"]["n"], 1)
        with self.assertRaises(ValueError):
            report(coverage, [])

    def test_shared_outage_is_counted_once(self):
        def load(m, d):
            if m in ("era5", "era5_land"):
                return record(d, m, self.cell, None),
            return self.load(m, d)
        coverage, paired, independent = audit(load, self.targets, DEC, DEC+DAY)
        self.assertEqual(report(coverage, paired)["excluded"], 2)
        self.assertFalse(independent)
        self.assertFalse(paired)
