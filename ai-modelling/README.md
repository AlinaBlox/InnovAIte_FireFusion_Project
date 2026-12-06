# FireFusion — AI Modelling

The AI modelling component of the FireFusion project. This module handles all machine learning work for the system — including geospatial data ingestion from ERA5, bushfire risk forecasting, misinformation detection, a lightweight FastAPI for serving predictions, and integration with LLM APIs.

---

## Folder Structure

```
ai-modelling/
├── api/                        # FastAPI app for model serving
│   ├── config/                 # YAML configuration for model registry
│   ├── inference/              # Inference logic called by routers
│   ├── routers/                # Endpoint modules (health, predict)
│   ├── schemas/                # Pydantic request/response models
│   ├── __init__.py
│   ├── main.py                 # Application entrypoint
│   └── model_loader.py         # Loads and caches trained models
│
├── notebooks/                  # Jupyter notebooks for research & exploration
│   ├── exploratory/            # Data exploration and EDA notebooks
│   ├── images/                 # Figures and plots generated from notebooks
│   ├── research/               # Research and experimental notebooks
│   └── ERA5_Land_Dataset_Documentation.md
│
├── src/                        # Core ML source code
│   ├── data/                   # ETL and data preprocessing
│   │   ├── bushfire/           # Bushfire-specific data scripts
│   │   └── storage/            # Cloud storage utilities (AWS S3)
│   ├── models/                 # Model definitions and architecture
│   │   ├── bushfire/           # Bushfire forecasting models
│   │   └── misinformation/     # Misinformation detection models
│   ├── training/               # Training scripts and pipelines
│   │   └── LSTM/               # LSTM-specific training scripts
│   ├── utils/                  # Shared helper functions
│   └── __init__.py
│
├── tests/                      # Unit and integration tests
├── README.md
├── pr-template.md              # Pull request template for this stream
└── requirements.txt            # Python dependencies
```

---

## `api/` — Model Serving Layer

A lightweight **FastAPI** application that exposes trained models as HTTP endpoints for consumption by the backend and other services.

### Top-level scripts

| Script | Purpose |
|---|---|
| `main.py` | Application entrypoint. Initialises the FastAPI app, registers the `health` and `predict` routers, and triggers `load_models()` on startup via the lifespan context manager. Run with `uvicorn api.main:app --reload --host 0.0.0.0 --port 8080`. |
| `model_loader.py` | Loads and caches enabled model checkpoints declared in `config/models.yaml` at startup. Provides `get_model(model_id)`, `list_models()`, `default_model_id_for_domain()`, `is_ready()`, and `load_errors()` for routers and inference modules. Supports `placeholder`, `deberta_sequence_binary`, `deberta_multitask`, and `bushfire_forecaster` model kinds. |

### `api/routers/`

| Script | Purpose |
|---|---|
| `health.py` | Liveness and readiness probes. Exposes `GET /health` (returns `{"status": "ok"}`) and `GET /ready` (returns readiness state and any model load errors). |
| `predict.py` | Defines the `POST /predict/misinformation` endpoint for misinformation detection, `POST /predict/bushfire/forecast` for bushfire forecasting, and `GET /predict/models` for listing loaded models. Uses `model_loader.py` to resolve the appropriate models for inference. |
| `__init__.py` | Marks `routers/` as a Python package. |

### `api/schemas/`

| Script | Purpose |
|---|---|
| `misinformation.py` | Defines Pydantic request and response schemas for misinformation detection. `MisinformationPostIn` validates incoming social media post data. `MisinformationPostOut` defines the structured response containing post details, model information, and task predictions (`TaskPrediction`), including each task's label, confidence, and class probabilities. |
| `bushfire.py` | Defines Pydantic request and validation schemas for bushfire forecasting, including `ForecastRequest` used by `POST /predict/bushfire/forecast`. |

### `api/inference/`

| Script | Purpose |
|---|---|
| `misinformation.py` | Handles misinformation inference using the loaded DeBERTa model. Supports multitask classification through `classify_multitask()` and binary classification through `classify_text()`. Returns structured post information, model details, and task predictions. |
| `bushfire_forecaster.py` | Handles inference for the bushfire forecasting model, using the loaded forecaster and validated input data to generate predictions. |
| `__init__.py` | Exports `predict_misinformation` as the public inference entrypoint for the package. |

---

## `src/` — Core ML Codebase

### `src/data/bushfire/`

ETL and preprocessing scripts for geospatial bushfire data ingested from Google Earth Engine (GEE) and the ERA5 Land dataset.

| Script | Purpose |
|---|---|
| `era5/era5_dataset.py` | Fetches and processes ERA5 reanalysis climate data (temperature, wind, radiation, soil moisture) used as input features for the bushfire models. |
| `era5-land/era5_land_dataset_extraction.js` | Google Earth Engine JavaScript script for extracting ERA5-Land dataset time series from GEE. |
| `cams/cams-dataset.py` | Implements ingestion of CAMS (Copernicus Atmosphere Monitoring Service) atmospheric data as an additional data source. |
| `climate/climate_dataset.py` | General climate dataset loading and preparation utilities shared across data sources. |
| `gee-api/gee_api.py` | Python wrapper for authenticating and querying the Google Earth Engine API. |
| `preprocessing.py` | Data cleaning and preprocessing pipeline: handles missing values, type coercion, and timestep alignment across datasets. |
| `transforms.py` | Feature transformation utilities: scaling, normalisation, and resampling of geospatial time series. |


### `src/data/storage/`

| Script | Purpose |
|---|---|
| `s3-bucket/s3_connection.py` | AWS S3 utility using `boto3` to create an S3 client, list buckets and objects, upload and download files, read and delete objects, and generate presigned URLs. Requires valid AWS credentials and bucket configuration. |

### `src/models/bushfire/`

Bushfire risk prediction model definitions and architecture code.

| Script / Folder | Purpose |
|---|---|
| `ts_convlstm_forecaster.py` | ConvLSTM model architecture for spatiotemporal forecasting of fire conditions across a grid. |
| `LSTM forecaster/` | Subfolder containing the full LSTM forecasting model implementation. |
| `checkpoints/` | Contains saved model weights (`.pth`), scaler artifacts (`.pkl`), and checkpoint documentation for the bushfire forecasting models. |

### `src/models/misinformation/`

Misinformation detection model definitions using transformer-based NLP.

| Script | Purpose |
|---|---|
| `deberta.py` | Defines the DeBERTa models for binary and multitask misinformation classification. Includes `classify_text()` for binary predictions, `MultiTaskDeberta` and `classify_multitask()` for misinformation, urgency, and humanitarian predictions, along with checkpoint loading and saving utilities. |
| `llm_client.py` | Client for calling external LLM APIs (OpenAI / Google Gemini) to support narrative analysis and alternative misinformation detection approaches. |

### `src/training/`

Training scripts for all model types.

| Script / Folder | Purpose |
|---|---|
| `deberta_train.py` | Fine-tuning script for binary DeBERTa misinformation classification using labelled training data. Evaluates classification performance and saves the trained model. |
| `deberta_multitask_train.py` | Trains a multitask DeBERTa model with shared encoding and separate classification heads for misinformation, urgency, and humanitarian tasks. Supports optional LoRA fine-tuning. |
| `ts_convlstm_forecaster_train.py` | Training script for the ConvLSTM spatiotemporal forecaster. |
| `LSTM/ts_forecaster_train.py` | Full training pipeline for the multivariate LSTM time-series forecaster. Loads ERA5 climate features, scales data, creates sliding-window sequences (60-step input → 2-step horizon), trains with early stopping, evaluates on the test set in original units (MAE, RMSE, MAPE per feature), and saves the trained model and scaler to `checkpoints/`. |

### `src/utils/`

| Script | Purpose |
|---|---|
| `visualizers.py` | Plotting and visualisation utilities for model outputs, training curves, and geospatial data. Used across notebooks and evaluation scripts. |

---

## Dependencies

| Category | Libraries |
|---|---|
| Geospatial | `earthengine-api >= 1.0.0` |
| Data | `pandas >= 2.2.0`, `numpy >= 1.26.0` |
| ML | `scikit-learn >= 1.4.0` |
| Visualisation | `matplotlib >= 3.8.0` |
| Notebooks | `ipython >= 8.20.0` |
| LLM | `openai`, `google-genai` |
| Testing | `pytest >= 8.0.0` |

---

## Quick Start

### 1. Set up a virtual environment

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Run the API locally

```bash
cd ai-modelling
uvicorn api.main:app --reload --host 0.0.0.0 --port 8080
```

- Liveness check: `GET http://localhost:8080/health`
- Readiness check: `GET http://localhost:8080/ready`
- Predict: `POST http://localhost:8080/predict`

### 3. Run training

```bash
# Bushfire LSTM forecaster
python src/training/LSTM/ts_forecaster_train.py

# Binary misinformation DeBERTa classifier
python src/training/deberta_train.py --train data/train.json --output-dir checkpoints/misinfo-deberta
```

### 4. Run tests

```bash
pytest tests/
```

---

## Contributing

Please use `pr-template.md` when opening pull requests against this module.
