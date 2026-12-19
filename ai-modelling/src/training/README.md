# Overview

This folder contains the training pipelines used for the FireFusion AI modelling system.

The module includes:
- Bushfire fire-occurrence prediction (ConvLSTM, per-cell fire probability)
- Environmental forecasting model training
- Transformer fine-tuning for misinformation detection
- Time-series preprocessing and evaluation workflows
- Model checkpoint and scaler generation

The training scripts are designed for:
- reproducible experiments
- time-aware dataset splitting
- leakage prevention
- scalable GPU training
- model checkpointing and evaluation

# Folder Structure

| File / Folder | Purpose |
|---|---|
| `deberta_train.py` | Fine-tuning pipeline for DeBERTa misinformation detection |
| `ts_convlstm_forecaster_train.py` | ConvLSTM spatiotemporal forecasting training pipeline |
| `tune_convlstm.py` | Uses Optuna to tune hyperparameters for the baseline ConvLSTM bushfire fire-occurrence prediction model (without attention, BiLSTM or BiConvLSTM). |
| `LSTM/` | Contains `ts_forecaster_train.py`, the multivariate LSTM training pipeline for forecasting environmental variables using 60 input timesteps and a 2-timestep prediction horizon. |

# 1. DeBERTa Misinformation Fine-Tuning

## File
```text
deberta_train.py
```

This script fine-tunes:
```text
microsoft/deberta-v3-large
```

for binary misinformation classification.

The model is trained on JSON datasets containing:
- claim text
- misinformation labels

## Features

### Transformer Fine-Tuning
- Hugging Face Transformers
- mixed precision training
- gradient accumulation
- gradient checkpointing

### Evaluation
Validation metrics include:
- accuracy
- macro F1-score
- precision
- recall

### Early Stopping
Training stops automatically when validation performance no longer improves.

### Outputs
The pipeline saves:
- model checkpoints
- tokenizer files
- training metadata

---

# 2. ConvLSTM Spatiotemporal Forecasting

## File
```text
ts_convlstm_forecaster_train.py
```

This pipeline trains a ConvLSTM model using gridded environmental data
and spatiotemporal climate sequences to predict fire occurrence.

The model uses 30 input timesteps to predict the probability of fire
(`is_burning`) for each grid cell one timestep ahead.

---

# ConvLSTM Workflow

```text
Environmental CSV Data
        ↓
Grid Formatting
        ↓
Spatial Tensor Construction
        ↓
Sliding Window Sequences
        ↓
ConvLSTM Training
        ↓
Forecast Prediction
```

---

## Key Features

### Grid Construction
Environmental CSV data is converted into:
```text
[n_timesteps, height, width, n_features]
```

tensor format.

### Land Masking
The model excludes:
- ocean cells
- invalid spatial regions

during loss computation.

### Temporal Forecasting
The ConvLSTM uses 30 input timesteps of gridded data to predict:
- the probability of fire occurrence (`is_burning`) for each grid cell
- one future timestep (`HORIZON = 1`)

### Metrics
- **PR-AUC (Average Precision):** Primary threshold-independent metric for evaluating fire-occurrence predictions and comparing model performance.
- **F2-score:** Classification metric that places greater emphasis on recall, helping evaluate how well the model detects fire occurrences.
- **Threshold selection:** The classification threshold is selected using validation F2 and then applied during test evaluation.

# Running Training Pipelines

From the project root:

## DeBERTa Fine-Tuning
```bash
python src/training/deberta_train.py --train data/train.json --output-dir checkpoints/misinfo-deberta
```

## ConvLSTM Forecasting
```bash
python -m src.training.ts_convlstm_forecaster_train
```

# Notes

- Most training scripts assume ERA5-Land environmental datasets are already preprocessed.
- Forecasting pipelines rely heavily on consistent temporal ordering.
- Spatial models require properly aligned grid structures.
- Model checkpoints are saved under:
```text
src/models/bushfire/checkpoints/
```