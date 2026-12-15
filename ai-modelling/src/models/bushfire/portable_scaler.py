
"""Portable NumPy implementation of a fitted StandardScaler.

The scaler's fitted parameters can be stored in JSON, avoiding the need
to deserialize a pickled scikit-learn object during inference.
"""

import numpy as np


class PortableScaler:
    """Apply the transformation of an already-fitted StandardScaler."""

    def __init__(self, mean, scale):
        self.mean_ = np.asarray(mean, dtype=np.float64)
        self.scale_ = np.asarray(scale, dtype=np.float64)

        if self.mean_.ndim != 1 or self.scale_.ndim != 1:
            raise ValueError("mean and scale must be one-dimensional")

        if self.mean_.size == 0:
            raise ValueError("Scaler must contain at least one feature")

        if self.mean_.shape != self.scale_.shape:
            raise ValueError("mean and scale must have the same length")

        if not np.all(np.isfinite(self.mean_)):
            raise ValueError("mean must contain only finite values")

        if not np.all(np.isfinite(self.scale_)) or np.any(self.scale_ <= 0):
            raise ValueError("scale must contain positive, finite values")

        self.n_features_in_ = int(self.mean_.size)

    def transform(self, x):
        """Standardise a two-dimensional array without changing the input."""
        values = np.asarray(x)

        if values.ndim != 2:
            raise ValueError("Expected a two-dimensional input array")

        if values.shape[1] != self.n_features_in_:
            raise ValueError(
                f"Expected {self.n_features_in_} features, "
                f"received {values.shape[1]}"
            )

        if values.dtype not in (np.dtype("float32"), np.dtype("float64")):
            raise ValueError("Input must have float32 or float64 dtype")

        if np.any(np.isinf(values)):
            raise ValueError("Input contains infinity")

        result = values.copy()
        result -= self.mean_
        result /= self.scale_

        return result
