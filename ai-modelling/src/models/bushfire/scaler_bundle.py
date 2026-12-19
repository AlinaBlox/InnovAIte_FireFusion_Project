
"""Read and write portable ConvLSTM scaler bundles in JSON format."""

import json
from pathlib import Path

import numpy as np

from src.models.bushfire.portable_scaler import PortableScaler


def load_scaler_bundle(path):
    """Load a portable JSON scaler and its forecasting metadata."""
    path = Path(path)
    bundle = json.loads(path.read_text(encoding="utf-8"))

    return _parse_scaler_bundle(bundle)


def _parse_scaler_bundle(bundle):
    """Validate an in-memory JSON bundle and rebuild its portable scaler."""
    if not isinstance(bundle, dict):
        raise ValueError("Scaler bundle must be a JSON object")

    if bundle.get("format_version") != 1:
        raise ValueError("Unsupported scaler bundle format_version")

    scaler_data = bundle.get("scaler")
    if not isinstance(scaler_data, dict):
        raise ValueError("Missing scaler object")

    if scaler_data.get("type") != "StandardScaler":
        raise ValueError("Expected a StandardScaler parameter bundle")

    scaler = PortableScaler(
        mean=scaler_data["mean"],
        scale=scaler_data["scale"],
    )

    if scaler_data.get("n_features_in") != scaler.n_features_in_:
        raise ValueError("Scaler feature count does not match mean/scale")

    weather_features = bundle.get("weather_features")
    if (
        not isinstance(weather_features, list)
        or len(weather_features) != scaler.n_features_in_
        or not all(isinstance(f, str) for f in weather_features)
    ):
        raise ValueError("Invalid weather_features metadata")

    input_channels = bundle.get("input_channel_order")
    fire_channels = bundle.get("fire_input_channels")

    if (
        not isinstance(fire_channels, list)
        or not isinstance(input_channels, list)
        or input_channels != weather_features + fire_channels
    ):
        raise ValueError("Input channel metadata is inconsistent")

    grid_shape = bundle.get("grid_shape")
    if (
        not isinstance(grid_shape, list)
        or len(grid_shape) != 2
        or not all(type(d) is int and d > 0 for d in grid_shape)
    ):
        raise ValueError("Invalid grid_shape metadata")

    for field in ("input_steps", "horizon"):
        value = bundle.get(field)
        if type(value) is not int or value <= 0:
            raise ValueError(f"Invalid {field} metadata")

    threshold = bundle.get("fire_threshold")
    if (
        type(threshold) not in (int, float)
        or not np.isfinite(threshold)
        or not 0 <= threshold <= 1
    ):
        raise ValueError("Invalid fire_threshold metadata")

    result = dict(bundle)
    result["scaler"] = scaler
    return result


def save_scaler_bundle(path, scaler, metadata):
    """Save a fitted StandardScaler and metadata without pickle."""
    path = Path(path)

    mean = np.asarray(scaler.mean_, dtype=np.float64)
    scale = np.asarray(scaler.scale_, dtype=np.float64)

    # Validate numerical parameters before saving them.
    PortableScaler(mean, scale)

    scaler_data = {
        "type": "StandardScaler",
        "mean": mean.tolist(),
        "scale": scale.tolist(),
        "var": np.asarray(scaler.var_, dtype=np.float64).tolist(),
        "n_features_in": int(scaler.n_features_in_),
        "n_samples_seen": np.asarray(
            scaler.n_samples_seen_
        ).tolist(),
    }

    if "scaler" in metadata or "format_version" in metadata:
        raise ValueError("metadata cannot override scaler or format_version")

    bundle = {
        "format_version": 1,
        "scaler": scaler_data,
        **metadata,
    }

    # Check JSON serialisability before writing. Validate the very same
    # structure that the API will read, so training cannot emit a bad bundle.
    validated = json.loads(json.dumps(bundle, allow_nan=False))
    _parse_scaler_bundle(validated)

    path.write_text(
        json.dumps(validated, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )
