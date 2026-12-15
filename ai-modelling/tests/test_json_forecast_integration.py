"""Task 1 integration using the real deployed ConvLSTM checkpoint, no pickle scaler."""
from dataclasses import replace
import sys
import types
import warnings

import numpy as np
import pytest
import torch
from numpy.testing import assert_allclose
from sklearn.preprocessing import StandardScaler

from src.models.bushfire.ts_convlstm_forecaster import ForecasterConfig
from src.models.bushfire.scaler_bundle import load_scaler_bundle


def test_real_checkpoint_forecast_and_api(tmp_path, monkeypatch):
    # Avoid invoking unrestricted pickle deserialization in the model loader.
    original_load = torch.load
    def load_restricted(*args, **kwargs):
        assert kwargs.get('weights_only') is False  # existing shared loader signature
        kwargs['weights_only'] = True
        with torch.serialization.safe_globals([ForecasterConfig]):
            return original_load(*args, **kwargs)
    monkeypatch.setattr(torch, 'load', load_restricted)

    # HF/Transformers isn't installed in this test environment; stub only
    # unrelated misinformation imports, not the real bushfire API or model.
    hf = types.ModuleType('transformers')
    for name in ('AutoConfig', 'AutoModel', 'AutoModelForSequenceClassification', 'AutoTokenizer'):
        setattr(hf, name, type(name, (), {}))
    monkeypatch.setitem(sys.modules, 'transformers', hf)

    from api import model_loader
    from api.inference.bushfire_forecaster import predict_bushfire_forecast, _apply_scaler
    from fastapi.testclient import TestClient
    from api.main import app

    from pathlib import Path
    model_file = Path(__file__).resolve().parents[1] / 'src/models/bushfire/checkpoints/convlstm_forecaster.pth'
    scaler_file = Path(__file__).resolve().parents[1] / 'src/models/bushfire/checkpoints/convlstm_scaler.json'
    cfg = tmp_path / 'config'
    cfg.mkdir()
    (cfg/'models.yaml').write_text('models:\n  - id: bushfire-forecaster-v1\n    domain: bushfire\n    kind: bushfire_forecaster\n    enabled: true\n    checkpoint: '+model_file.as_posix()+'\n    scaler_checkpoint: '+scaler_file.as_posix()+'\n')
    monkeypatch.setattr(model_loader, '_API_DIR', tmp_path)

    b = load_scaler_bundle(scaler_file)
    sklearn_scaler = StandardScaler()
    sklearn_scaler.mean_ = np.array(b['scaler'].mean_)
    sklearn_scaler.scale_ = np.array(b['scaler'].scale_)
    sklearn_scaler.var_ = np.array(b['scaler'].scale_) ** 2
    sklearn_scaler.n_features_in_ = 7
    sklearn_scaler.n_samples_seen_ = 20

    rng = np.random.default_rng(44)
    inputs = rng.normal(size=(2, 30, 8)).astype('float32')
    inputs[..., :7] = inputs[..., :7] * np.asarray(b['scaler'].scale_, dtype='float32') + np.asarray(b['scaler'].mean_,dtype='float32')
    inputs[..., 7] = 0
    inputs[0, -1, 7] = 1
    scaled_new = _apply_scaler(inputs, b['scaler'], 7)
    scaled_old = _apply_scaler(inputs, sklearn_scaler, 7)
    assert_allclose(scaled_new, scaled_old, rtol=1e-6, atol=1e-6)
    assert_allclose(scaled_new[..., 7], inputs[..., 7])

    features=[]
    for idx in range(2):
        features.append(dict(type='Feature', geometry=dict(type='Point',coordinates=[144.0, -37.0]),
            properties=dict(id=f'cell-{idx}', observations=inputs[idx].tolist())))
    request=dict(type='FeatureCollection',features=features,feature_names=b['input_channel_order'])
    with warnings.catch_warnings(record=True) as captured:
        warnings.simplefilter('always')
        with TestClient(app) as client:
            ready=client.get('/ready')
            assert ready.status_code==200,ready.text
            assert ready.json() == {'ready': True, 'load_errors': []}
            actual=client.post('/predict/bushfire/forecast', json=request)
            assert actual.status_code==200, actual.text
            result=actual.json()
            loaded=model_loader.get_model('bushfire-forecaster-v1')
            assert loaded.metadata['grid_shape']==(142,200)
            assert loaded.metadata['fire_threshold']==pytest.approx(0.877643346786499)
            assert loaded.metadata['input_channel_order']==b['input_channel_order']
            old_bundle=replace(loaded, scaler=sklearn_scaler)
            expected=predict_bushfire_forecast(request, old_bundle)
        assert not any('InconsistentVersionWarning' in str(w.category) for w in captured)
    assert len(result['features'])==2
    for new,old in zip(result['features'],expected['features']):
        assert_allclose(new['properties']['fire_probability'],old['properties']['fire_probability'],rtol=1e-6,atol=1e-6)
        assert new['properties']['is_burning_predicted']==old['properties']['is_burning_predicted']
        assert new['properties']['fire_threshold']==pytest.approx(b['fire_threshold'])
