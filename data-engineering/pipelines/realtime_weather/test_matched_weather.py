"""Offline regression tests for colocation, matched hours and paired scoring."""
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from capture_matched import MODELS, SITES, STARTS, UNITS, capture, check_sites, jobs, request_url
from matched_weather import DAY, FIELDS, distance, errors, half_days, rain_class, series_for_day, summarize


class MatchedTests(unittest.TestCase):
    def setUp(self):
        self.start = STARTS[0]
        self.base = self.start - DAY
        self.hourly = {k: [1.] * 48 for k in UNITS}
        self.hourly["time"] = [(datetime.combine(self.base, datetime.min.time()) +
                                timedelta(hours=i)).isoformat(timespec="minutes") for i in range(48)]
        self.record = dict(hourly=self.hourly, hourly_units=UNITS.copy(), utc_offset_seconds=0)
        self.sites = [dict(location_id=i, latitude=lat, longitude=lon, utc_offset_seconds=0)
                      for i, (_, lat, lon) in enumerate(SITES.values())]

    def windows(self):
        return half_days(series_for_day(self.record, MODELS[0], self.start, self.base))

    def test_same_day_offsets_and_units(self):
        self.hourly["temperature_2m"] = [20.] * 24 + [0.] * 12 + [13.] * 12
        self.hourly["shortwave_radiation"][0] = None
        self.hourly["wind_direction_10m"] = [0., 90.] * 24
        first, second = self.windows()
        self.assertEqual((first["air_c"], second["air_c"]), (0., 13.))
        self.assertEqual(first["precip_mm_12h"], 12.)
        self.assertEqual(first["mean_hourly_precip_m"], .001)
        self.assertAlmostEqual(first["u_ms"], -.5)
        self.assertAlmostEqual(first["v_ms"], -.5)
        self.assertAlmostEqual(first["solar_proxy_mj_m2"], 7.5 * .0036)
        self.assertAlmostEqual(second["solar_proxy_mj_m2"], 17.5 * .0036)

    def test_invalid_data(self):
        for field, value in (("temperature_2m", None), ("surface_temperature", -9999),
                             ("precipitation", -1), ("shortwave_radiation", float("inf")),
                             ("wind_direction_10m", 361), ("time", self.hourly["time"][23])):
            previous = self.hourly[field][24]
            self.hourly[field][24] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.windows()
            self.hourly[field][24] = previous
        self.record["hourly_units"]["wind_speed_10m"] = "km/h"
        with self.assertRaises(ValueError):
            self.windows()

    def test_shift_excluded_from_matched_runs(self):
        check_sites(self.sites, MODELS[0], self.start)
        self.sites[0]["latitude"] += .05
        with self.assertRaises(ValueError):
            check_sites(self.sites, MODELS[0], self.start)
        check_sites(self.sites, MODELS[0], STARTS[-1])
        with self.assertRaises(ValueError):
            check_sites(self.sites, MODELS[1], STARTS[-1])
        with self.assertRaises(ValueError):
            check_sites(self.sites[::-1], MODELS[0], STARTS[-1])
        self.assertAlmostEqual(distance((0, 0), (0, 1)), 111.195, places=3)

    def test_negative_rain_quarantines_only_the_affected_half(self):
        self.hourly["precipitation"][13] = -.03
        self.assertEqual(self.windows()[0]["precip_mm_12h"], 12)
        self.hourly["precipitation"][36] = -.03
        data = series_for_day(self.record, MODELS[1], self.start, self.base)
        with self.assertRaises(ValueError):
            half_days(data)
        first, second = half_days(data, quarantine=True)
        self.assertEqual(first["precip_mm_12h"], 12)
        self.assertIsNone(second)

    def test_no_missing_or_repeated_requests(self):
        urls = {request_url(m, day) for m, day in jobs()}
        self.assertEqual(len(urls), 130)
        self.assertTrue(all("cell_selection=nearest" in url for url in urls))
        self.assertIn("run=2026-04-30T00%3A00", request_url(MODELS[0], self.start))
        self.assertNotIn("run=", request_url("era5", self.start))

    def test_capture_replays_without_refetch(self):
        with TemporaryDirectory() as temp, patch("capture_matched.time.sleep"), patch(
                "capture_matched.get", return_value=self.sites) as get:
            folder = Path(temp)
            for _ in range(2):
                self.assertEqual(capture(folder, MODELS[0], self.start, True), self.sites)
            get.assert_called_once()
            self.assertEqual(len(list(folder.iterdir())), 1)
            with self.assertRaises(FileNotFoundError):
                capture(folder, MODELS[1], self.start)

    def test_rain_bias_and_percentile(self):
        self.assertEqual([rain_class(x) for x in (0, .99, 1, 5)],
                         ["dry", "trace", "wet_1_to_5", "wet_5plus"])
        self.assertEqual(errors([-2, 1]), dict(mae=1.5, bias=-.5, p90_abs=2))
        self.assertEqual(errors(list(range(1, 11)))["p90_abs"], 9)

    def test_pairing_counts_and_cohorts(self):
        def weather(mm):
            return dict(dict.fromkeys(FIELDS, 1.), precip_mm_12h=mm, surface_proxy_c=2.)
        rows = [dict(cohort=cohort, cell="A", group="coastal", start="2026-05-01T00:00Z",
                     rain=rain_class(ref), reference=weather(ref),
                     icon_global=weather(guess), ecmwf_ifs025=weather(ref))
                for cohort in ("matched", "november_shift")
                for ref, guess in [(1, 0), (5, 5), (0, 1), (0, 0)]]
        summary = summarize(rows)
        self.assertEqual(summary["matched/overall"]["n"], 4)
        self.assertEqual(summary["matched/00UTC"]["n"], 4)
        self.assertEqual(summary["matched/overall"]["icon_global"]["rain_5mm"]["hit"], 1)
        self.assertEqual(summary["matched/overall"]["surface_disagreement_c"]["mae"], 0)
        self.assertEqual(summary["matched/wet"]["n"], 2)
        self.assertEqual(summary["matched/overall"]["icon_global"]["rain_1mm"],
                         dict(hit=1, miss=1, false_alarm=1, correct_negative=1))
        self.assertEqual(summary["matched/wet"]["ecmwf_ifs025"]["precip_mm_12h"]["mae"], 0)


if __name__ == "__main__":
    unittest.main()
