"""Portable scaler JSON format and deployed ConvLSTM contract tests."""
import json
from pathlib import Path

import numpy as np
import pytest
from numpy.testing import assert_allclose
from sklearn.preprocessing import StandardScaler

from src.models.bushfire.scaler_bundle import load_scaler_bundle, save_scaler_bundle
from src.models.bushfire.portable_scaler import PortableScaler

DEPLOYED = Path(__file__).resolve().parents[1] / 'src/models/bushfire/checkpoints/convlstm_scaler.json'


def metadata(n=3):
    names = [f'weather_{i}' for i in range(n)]
    return dict(weather_features=names, fire_input_channels=['is_burning'],
                input_channel_order=names+['is_burning'],
                input_steps=30, horizon=1, grid_shape=[2, 3], fire_threshold=0.7)


def test_training_export_round_trip_matches_sklearn(tmp_path):
    rng = np.random.default_rng(24)
    values = rng.normal(size=(100, 3))
    values[:, 0] = 4.0  # constant feature, scale must be 1
    values[::17, 1] = np.nan  # per-feature sample counts
    fitted = StandardScaler().fit(values)
    path = tmp_path / 'scaler.json'
    save_scaler_bundle(path, fitted, metadata())
    contents = json.loads(path.read_text(encoding='utf-8'))
    assert contents['format_version'] == 1
    assert contents['grid_shape'] == [2, 3]
    assert contents['scaler']['n_samples_seen'] == np.asarray(fitted.n_samples_seen_).tolist()
    loaded = load_scaler_bundle(path)
    assert isinstance(loaded['scaler'], PortableScaler)
    samples = np.array([[4.0, 1.3, -2.0], [4.0, np.nan, 0.6]], dtype=np.float32)
    assert_allclose(loaded['scaler'].transform(samples), fitted.transform(samples),
                    atol=1e-6, rtol=1e-6, equal_nan=True)


def test_deployed_metadata_and_scaler_parameters():
    bundle = load_scaler_bundle(DEPLOYED)
    assert bundle['grid_shape'] == [142, 200]
    assert bundle['input_steps'] == 30
    assert bundle['horizon'] == 1
    assert bundle['fire_threshold'] == pytest.approx(0.877643346786499)
    assert len(bundle['weather_features']) == 7
    assert bundle['input_channel_order'] == bundle['weather_features'] + ['is_burning']
    assert bundle['scaler'].n_features_in_ == 7
    assert np.all(np.isfinite(bundle['scaler'].mean_))
    assert np.all(bundle['scaler'].scale_ > 0)


@pytest.mark.parametrize('edit', [
    lambda b: b.update(format_version=8),
    lambda b: b.update(grid_shape=None),
    lambda b: b.update(fire_threshold=1.5),
    lambda b: b.update(horizon=0),
    lambda b: b.update(weather_features=['wrong']),
    lambda b: b['scaler'].update(n_features_in=100),
    lambda b: b.update(input_channel_order=['wrong']),
    lambda b: b['scaler'].update(scale=[0.0] * 7),
])
def test_rejects_invalid_metadata(tmp_path, edit):
    b = json.loads(DEPLOYED.read_text())
    edit(b)
    path = tmp_path / 'invalid.json'
    path.write_text(json.dumps(b))
    with pytest.raises((ValueError, KeyError, TypeError)):
        load_scaler_bundle(path)


def test_export_rejects_invalid_metadata_without_writing(tmp_path):
    fit = StandardScaler().fit(np.array([[1., 2., 3.], [2., 3., 4.]]))
    bad = metadata()
    bad['grid_shape'] = None
    target = tmp_path / 'bad.json'
    with pytest.raises(ValueError, match='grid_shape'):
        save_scaler_bundle(target, fit, bad)
    assert not target.exists()


def test_export_rejects_override_of_scaler_metadata(tmp_path):
    fit = StandardScaler().fit(np.array([[1., 2., 3.], [2., 3., 4.]]))
    bad = metadata()
    bad['scaler'] = {'mean': []}
    with pytest.raises(ValueError, match='override'):
        save_scaler_bundle(tmp_path / 'bad.json', fit, bad)
