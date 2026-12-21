"""Exercise the review path without the private weather snapshot or a network."""
import gzip
import json
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import recent_weather_check as pilot
from capture_matched import save_capture
from replay_weather import compare_values, pilot_overlap, replay, verify


class ReplayTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_damaged_bundle_rejected_before_extraction(self):
        archive = self.root / "wrong.zip"
        archive.write_bytes(b"not a weather snapshot")
        with self.assertRaisesRegex(ValueError, "Wrong or damaged"):
            replay(archive)

    def test_changed_output_is_rejected(self):
        expected = self.root / "expected"
        expected.mkdir()
        (expected / "example.json").write_bytes(b'{"hits": 1}')
        with self.assertRaisesRegex(ValueError, "example.json"):
            verify(self.root, "example.json", {"hits": 0})

    def test_wind_roundoff_is_absolute_and_limited(self):
        for field in ("u_ms", "v_ms"):
            row = {field: 5.0, "precip_mm_12h": 0.0}
            compare_values([{**row, field: 5.0 + 1e-15}], [row], "rows")
            with self.assertRaisesRegex(ValueError, rf"rows\[0\]\.{field}"):
                compare_values([{**row, field: 5.0 + 2e-12}], [row], "rows")
            with self.assertRaisesRegex(ValueError, "mae_by_model"):
                compare_values({field: 5.0 + 1e-15}, {field: 5.0}, "overlap.json.mae_by_model.icon_global")

    def test_scores_nonwind_values_and_types_stay_exact(self):
        for first, second in [({"u_ms": {"mae": 1.0 + 1e-15}}, {"u_ms": {"mae": 1.0}}),
                              ({"precip_mm_12h": 1e-15}, {"precip_mm_12h": 0.0}),
                              ({"hit": True}, {"hit": 1}), ([1], [1, 2]), ({}, {"hit": 0})]:
            with self.subTest(value=first), self.assertRaises(ValueError):
                compare_values(first, second, "report")

    def test_interrupted_capture_can_retry_without_overwrite(self):
        path = self.root / "capture" / "example.json.gz"
        with patch("capture_matched.os.link", side_effect=OSError("interrupted")):
            with self.assertRaises(OSError):
                save_capture(path, "request", [1])
        self.assertFalse(path.exists())
        save_capture(path, "request", [2])
        with self.assertRaises(FileExistsError):
            save_capture(path, "request", [3])
        with gzip.open(path, "rt") as f:
            result = json.load(f)
        self.assertEqual(result["data"], [2])
        self.assertTrue(result["retrieved_utc"].endswith("+00:00"))

    def test_future_live_request_fails_before_network_access(self):
        end = datetime(9998, 1, 1, tzinfo=pilot.UTC)
        with patch("recent_weather_check.urlopen") as request:
            with self.assertRaisesRegex(ValueError, "Future cutoff"):
                pilot.run(self.root / "new", end, fetch=True)
            request.assert_not_called()

    def test_pilot_reference_units_wind_and_hours(self):
        begin = datetime(2026, 12, 5)
        times = [pilot.stamp(begin + timedelta(hours=i)) for i in range(216)]
        values = {"temperature_2m": 20, "dew_point_2m": 10, "precipitation": 2,
                  "wind_speed_10m": 3, "wind_direction_10m": 90}
        series = {k: [v] * 216 for k, v in values.items()}
        data = dict(latitude=-38, longitude=145, utc_offset_seconds=0,
                    hourly_units=pilot.UNITS, hourly=dict(time=times, **series))
        for model in ("era5", "era5_land"):
            (self.root / f"{model}.json").write_text(json.dumps(dict(data=data)), encoding="utf-8")
        rows = [dict(start_utc=t+"Z", values=[21, 10, .002, -3, 0]) for t in times[12:204:12]]
        comparison = {"models": {"sample": {"windows": rows}}}
        result = pilot_overlap(self.root, comparison)
        self.assertEqual(result["count"], 16)
        self.assertEqual(list(result["mae_by_model"]["sample"].values()), [1, 0, 0, 0, 0])
        rows[0]["start_utc"] = rows[1]["start_utc"]
        with self.assertRaisesRegex(ValueError, "window mismatch"):
            pilot_overlap(self.root, comparison)
