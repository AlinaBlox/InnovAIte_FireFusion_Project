"""
Unit tests for persistence_predictions() in src/evaluation/metrics.py

Run with: pytest ai-modelling/tests/test_persistence_baseline.py -v
"""

import numpy as np
import pytest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.evaluation.metrics import (
    compute_metrics,
    flatten_valid,
    persistence_predictions,
)


def make_label_grid():
    """
    Tiny 6-timestep, 2x2 label grid with a known fire history:
      - cell (0, 0) burns at t=2, 3, 4 (a fire that persists)
      - cell (1, 1) burns at t=4 only (a new ignition)
    """
    grid = np.zeros((6, 2, 2, 1), dtype=np.float32)
    grid[2:5, 0, 0, 0] = 1.0
    grid[4, 1, 1, 0] = 1.0
    return grid


def test_shapes_match_dataset_windows():
    grid = make_label_grid()
    y_true, y_pred = persistence_predictions(grid, input_steps=3, horizon=1)

    # 6 timesteps - 3 input steps - 1 horizon + 1 = 3 windows
    assert y_true.shape == (3, 1, 2, 2, 1)
    assert y_pred.shape == (3, 1, 2, 2, 1)


def test_targets_and_predictions_are_aligned():
    grid = make_label_grid()
    y_true, y_pred = persistence_predictions(grid, input_steps=3, horizon=1)

    for i in range(3):
        # Target is the timestep right after the input window
        np.testing.assert_array_equal(y_true[i, 0], grid[i + 3])
        # Prediction is the last input timestep
        np.testing.assert_array_equal(y_pred[i, 0], grid[i + 2])


def test_persisting_fire_is_caught_new_ignition_is_missed():
    grid = make_label_grid()
    y_true, y_pred = persistence_predictions(grid, input_steps=3, horizon=1)
    mask = np.ones((2, 2), dtype=bool)

    t, p = flatten_valid(y_true, y_pred, mask)
    m = compute_metrics(t, p, threshold=0.5)

    # Targets t=3, 4, 5. Cell (0,0) burning at t=3 and t=4 is predicted from
    # t=2 and t=3 (2 hits). The new ignition at (1,1) t=4 is missed (1 miss).
    # Prediction for t=5 from t=4 flags (0,0) and (1,1), neither burns (2 false alarms).
    assert m["tp"] == 2
    assert m["fn"] == 1
    assert m["fp"] == 2


def test_horizon_two_repeats_last_input():
    grid = make_label_grid()
    y_true, y_pred = persistence_predictions(grid, input_steps=3, horizon=2)

    assert y_pred.shape == (2, 2, 2, 2, 1)
    np.testing.assert_array_equal(y_pred[0, 0], y_pred[0, 1])


def test_too_few_timesteps_raises():
    grid = make_label_grid()
    with pytest.raises(ValueError):
        persistence_predictions(grid, input_steps=6, horizon=1)
