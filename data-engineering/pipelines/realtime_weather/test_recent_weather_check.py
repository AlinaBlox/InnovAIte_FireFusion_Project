"""Offline contract checks for the read-only weather comparison."""
import json
import unittest
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import recent_weather_check as check


class WeatherTest(unittest.TestCase):
    def setUp(self):
        self.end = datetime(2026, 12, 20, tzinfo=check.UTC)
        self.hours = check.timeline(self.end)
        self.hourly = {k: [1.] * len(self.hours) for k in check.UNITS}
        self.hourly["time"] = list(map(check.stamp, self.hours))
        self.data = {"utc_offset_seconds": 0, "hourly": self.hourly,
                     "hourly_units": check.UNITS.copy(), "latitude": check.LAT,
                     "longitude": check.LON}

    def result(self):
        return check.compare(self.data, self.hours)

    def test_midnight_solar_and_rain(self):
        out = self.result()
        self.assertTrue(out["provider_point_inside_polygon"])
        rows = out["windows"]
        self.assertEqual(len(rows), 30)
        self.assertEqual(rows[0]["start_utc"], "2026-12-05T00:00Z")
        self.assertEqual(rows[-1]["start_utc"], "2026-12-19T12:00Z")
        self.assertEqual(rows[0]["values"][2], .001)
        self.assertEqual(rows[0]["values"][5], (24 + sum(range(1, 12))) * 3600 / 12)
        self.assertEqual(rows[1]["values"][5], 17.5 * 3600)
        self.assertEqual(rows[0]["values"], rows[2]["values"])

    def test_noon_and_wind_components_before_mean(self):
        self.hours = check.timeline(self.end + 12 * check.HOUR)
        for k in check.UNITS:
            self.hourly[k] = [1.] * len(self.hours)
        self.hourly["time"] = list(map(check.stamp, self.hours))
        self.hourly["wind_direction_10m"][-12:] = [0, 90] * 6
        self.hourly["temperature_2m"][-12:] = [2.] * 12
        self.data["longitude"] = check.EAST + 0.01
        out = self.result()
        self.assertFalse(out["provider_point_inside_polygon"])
        last = out["windows"][-1]
        self.assertEqual(last["start_utc"], "2026-12-20T00:00Z")
        self.assertEqual(last["values"][3:5], [-.5, -.5])
        self.assertEqual(last["values"][0], 2.)
        self.assertEqual(last["values"][-1], 1.)
        self.assertEqual(out["windows"][0]["values"][5], 17.5 * 3600)

    def test_bad_hours(self):
        with self.assertRaises(ValueError):
            check.timeline(self.end + check.HOUR)
        self.hourly["time"][0] = self.hourly["time"][1]
        with self.assertRaises(ValueError):
            self.result()
        self.hourly["time"].pop()
        with self.assertRaises(ValueError):
            self.result()

    def test_units_and_timezone(self):
        self.data["utc_offset_seconds"] = 3600
        with self.assertRaises(ValueError):
            self.result()
        self.data["utc_offset_seconds"] = 0
        self.data["hourly_units"]["wind_speed_10m"] = "km/h"
        with self.assertRaises(ValueError):
            self.result()

    def test_bad_values(self):
        for value in (None, True, float("nan"), 9999, -9999, -1, float("inf")):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.hourly["shortwave_radiation"][0] = value
                self.result()
        self.hourly["shortwave_radiation"][0] = 1.
        self.hourly["surface_temperature"].pop()
        with self.assertRaises(ValueError):
            self.result()

    def test_replay_and_request_identity(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            self.data["elevation"] = 154
            for i, model in enumerate(check.MODELS):
                self.hourly["temperature_2m"] = [float(i)] * len(self.hours)
                url = check.source_url(model, self.hours)
                self.assertIn("end_hour=2026-12-19T23%3A00", url)
                path = folder / (model + ".json")
                path.write_text(json.dumps({"url": url, "retrieved_utc": self.end.isoformat(),
                                            "data": self.data}), encoding="utf-8")
            result = check.run(folder, self.end, False)
            self.assertFalse(result["ready_for_inference"])
            self.assertEqual(result["max_intermodel_range"]["air_c"], 2)
            self.assertEqual(result["max_intermodel_range"]["dew_c"], 0)
            self.assertEqual(result["models"][model]["distance_from_requested_centre_km"], 0)
            self.assertEqual(result["models"][model]["reported_elevation_m"], 154)
            with self.assertRaisesRegex(ValueError, "Different request"):
                check.run(folder, self.end + 12 * check.HOUR, False)


if __name__ == "__main__":
    unittest.main()
