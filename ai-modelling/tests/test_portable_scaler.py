
"""Tests for the portable JSON-compatible scaler."""

import unittest

import numpy as np
from numpy.testing import assert_allclose, assert_array_equal
from sklearn.preprocessing import StandardScaler

from src.models.bushfire.portable_scaler import PortableScaler


class TestPortableScaler(unittest.TestCase):

    def setUp(self):
        # Representative training data with seven weather features.
        self.training_data = np.array(
            [
                [15.0, 8.0, 0.0, 2.0, -1.0, 120.0, 18.0],
                [25.0, 12.0, 0.5, 4.0, 2.0, 240.0, 28.0],
                [35.0, 18.0, 1.2, -3.0, 5.0, 360.0, 38.0],
                [20.0, 10.0, 0.1, 1.0, 0.0, 180.0, 23.0],
            ],
            dtype=np.float64,
        )

        self.sklearn_scaler = StandardScaler()
        self.sklearn_scaler.fit(self.training_data)

        self.portable_scaler = PortableScaler(
            mean=self.sklearn_scaler.mean_.tolist(),
            scale=self.sklearn_scaler.scale_.tolist(),
        )

    def test_float64_matches_sklearn(self):
        values = np.array(
            [
                [22.0, 11.0, 0.3, 3.0, -2.0, 200.0, 26.0],
                [30.0, 15.0, 0.8, -1.0, 3.0, 300.0, 33.0],
            ],
            dtype=np.float64,
        )

        expected = self.sklearn_scaler.transform(values)
        actual = self.portable_scaler.transform(values)

        assert_allclose(actual, expected, rtol=1e-12, atol=1e-12)

    def test_float32_matches_sklearn(self):
        values = np.array(
            [
                [22.0, 11.0, 0.3, 3.0, -2.0, 200.0, 26.0],
                [30.0, 15.0, 0.8, -1.0, 3.0, 300.0, 33.0],
            ],
            dtype=np.float32,
        )

        expected = self.sklearn_scaler.transform(values)
        actual = self.portable_scaler.transform(values)

        self.assertEqual(actual.dtype, np.float32)
        assert_allclose(actual, expected, rtol=1e-6, atol=1e-6)

    def test_input_is_not_modified(self):
        values = self.training_data.copy()
        original = values.copy()

        self.portable_scaler.transform(values)

        assert_array_equal(values, original)

    def test_nan_handling_matches_sklearn(self):
        values = self.training_data.copy()
        values[0, 0] = np.nan

        expected = self.sklearn_scaler.transform(values)
        actual = self.portable_scaler.transform(values)

        assert_allclose(actual, expected, equal_nan=True)

    def test_constant_feature(self):
        training = np.array(
            [[5.0, 10.0], [5.0, 20.0], [5.0, 30.0]]
        )

        sklearn_scaler = StandardScaler().fit(training)
        portable = PortableScaler(
            sklearn_scaler.mean_,
            sklearn_scaler.scale_,
        )

        expected = sklearn_scaler.transform(training)
        actual = portable.transform(training)

        assert_allclose(actual, expected, rtol=1e-12, atol=1e-12)

    def test_wrong_feature_count(self):
        values = np.ones((3, 5), dtype=np.float64)

        with self.assertRaises(ValueError):
            self.portable_scaler.transform(values)

    def test_invalid_scaler_parameters(self):
        with self.assertRaises(ValueError):
            PortableScaler([1.0, 2.0], [1.0])

        with self.assertRaises(ValueError):
            PortableScaler([1.0], [0.0])

        with self.assertRaises(ValueError):
            PortableScaler([1.0], [-1.0])

    def test_invalid_input_dimensions(self):
        values = np.ones(7, dtype=np.float64)

        with self.assertRaises(ValueError):
            self.portable_scaler.transform(values)

    def test_infinite_input_rejected(self):
        values = self.training_data.copy()
        values[0, 0] = np.inf

        with self.assertRaises(ValueError):
            self.portable_scaler.transform(values)


if __name__ == "__main__":
    unittest.main()
