# Tuning and Tracking Approach

> **Status:** Planned, not yet implemented. Implementation is tracked on the Planner card "[Tuning Trials | Internal] Configure tuning script & run 2 short validation trials". This doc will be updated once tracking is in place.

## Decision

We will use **Optuna** to search hyperparameters and **Weights & Biases (W&B)** to track and compare runs, using our existing W&B academic account.

What gets tuned, the search spaces and the GPU budget are set out in the [T3 tuning and training plan](t3_tuning_training_plan.md). This document covers how runs are searched and tracked, and why this approach was chosen.

## Context

- We are tuning 4 ConvLSTM variants (M1 baseline, BiLSTM, BiConvLSTM, attention) after first comparing 3 losses (Tversky, Focal, weighted BCE) on the M1 baseline.
- Only about 0.01% of cells are burning, so loss and accuracy are poor guides to quality. Trials are scored on validation PR-AUC, with F2 compared against the persistence baseline.
- We have 200 GPU hours on a GCP g2 machine (NVIDIA L4), so runs and time used need to be visible as tuning progresses.
- The Bushfire and Misinformation streams need to log experiments to one shared place.

## How it works

1. `prepare_data()` loads, splits and scales the data once per study.
2. Optuna's TPE sampler picks a config for each trial, as set out in the plan.
3. `train_and_evaluate(config)` in `tune_convlstm.py` trains one model and returns its validation scores. It never touches the test set.
4. Validation PR-AUC is calculated every epoch and drives every stopping decision, so they all match the score the study maximises:
   - **Pruning:** a per-epoch callback reports it to Optuna with `trial.report()`, and `MedianPruner(n_warmup_steps=25)` prunes weak trials from epoch 25.
   - **Early stopping:** patience 10, with the counter running from epoch 1, but a trial can only stop from epoch 25 onwards (a minimum-epoch floor). Trials run for up to 40 epochs.
   - **Best epoch:** the epoch with the highest validation PR-AUC. Its scores are the trial's result.

   The same callback logs these values to W&B.
5. Each trial becomes one W&B run with its full config attached. Runs are grouped by study (loss comparison, then one group per variant).

**Logged per run:** the config; the dataset version and input features; training loss and validation PR-AUC for each epoch; the `compute_metrics()` output (`pr_auc`, `f2`, `precision`, `recall`, `threshold`, `tp`/`fp`/`fn`); and `best_epoch` and `runtime_min`. The persistence F2 is logged with each study as the bar to beat. Total `runtime_min` shows GPU hours used against the 200-hour budget.

Tracking is optional: the script still runs without a W&B login.

The Misinformation stream's Hugging Face training can log to the same W&B account by setting `report_to="wandb"`. Shared naming conventions are covered in the separate shared-setup card.

## Where tracking fits in the plan

| Plan step | What tracking provides |
| --- | --- |
| Smoke test all 4 variants (Sprint 1, local) | Runs log to a separate smoke-test group, or W&B is switched off, so test runs don't mix with real results |
| Pick tuning data (area × years) | Each run records its dataset version and region, so results stay tied to the data they came from |
| L4 timing trials | `runtime_min` per run gives the hours-per-trial figure that decides whether to keep or trim the search space |
| Loss comparison on M1 | The 3 runs are logged as their own group and compared on validation PR-AUC to pick the loss |
| Tune all 4 variants | One group per variant, with trials compared on the dashboard and GPU hours tracked against the budget |
| Review tuning results | The dashboard shows each variant's best trial against the persistence F2 bar, to decide which go to final training |
| Final training on 10 years | Final runs should also be logged. This needs tracking added to `ts_convlstm_forecaster_train.py`, not only the tuning script |
| Test once | Test metrics are logged once per final model, separately from tuning, and recorded in the training log |

## Why it suits the project

- **Effort:** it builds on the existing Optuna script. The main change is adding logging, not rewriting the search.
- **Cost:** no extra cost, because the W&B academic account is already set up.
- **Pipeline fit:** it works with our PyTorch training functions and the shared `metrics.py` as they are, keeps Optuna's TPE sampler and pruning, and supports both streams' frameworks.
- **Portability:** the same script runs locally for smoke tests and on the GCP g2 machine for the real studies. Only the W&B API key needs setting up, stored as a secret (Secret Manager on GCP) rather than in code.

## How this supports the T3 roadmap

- **Delivers roadmap item 1.3:** the prepared Optuna script is the planned tuning tool. This adds tracking so every trial is recorded and comparable, not just a best-params JSON.
- **Covers the 1.6 optimisation work:** the loss comparison, loss tuning, threshold selection, the variant studies and the persistence comparison all appear as logged, comparable runs.
- **Handles changing data:** each run records its dataset version and input features, so results stay comparable as new inputs (1.2) and longer training data (1.4) are added.
- **Protects the GPU budget:** runtime per run is tracked, so the team can see whether spare hours remain for the plan's optional extras.
- **Continuity:** runs are stored in the team W&B account, so the next trimester inherits the full history. Final runs recorded in `bushfire_forecaster_training_logs.md` can link to their W&B runs.
- **Shared with Misinformation:** their backbone comparisons (DeBERTa, RoBERTa, Qwen3) can log to the same account.

## Options considered

| Option | Changes needed | Search and pruning | Local smoke tests | Comparing trials | Verdict |
| --- | --- | --- | --- | --- | --- |
| **Optuna + W&B** (chosen) | Add tracking to the existing Optuna script | Keeps the plan's TPE sampler and pruning | Yes, same script locally and on GCP | W&B runs table and charts | Chosen |
| **W&B Sweeps** | Rewrite the search as a sweep config and agent | Replaces Optuna's TPE sampler and pruning | Yes | Same as Optuna + W&B | No benefit over Optuna + W&B for our setup |
| **Vertex AI (Vizier + Experiments)** | Containerise training and run as custom jobs | Replaced by Vizier | No, tied to GCP | Weaker | Pay-per-use on top of our allocation, and harder to test locally |

## Tracking changes to the script

These sit alongside the script changes in the tuning plan:

- Add an `on_epoch_end` callback to `train_and_evaluate(config)` that reports validation PR-AUC to Optuna and logs to W&B.
- Use validation PR-AUC, not validation loss, for pruning, patience and choosing the best epoch, so all three match the score the study maximises.
- Apply the minimum-epoch floor: the patience counter runs from epoch 1, but neither pruning nor early stopping can end a trial before epoch 25.
- Log one W&B run per trial, grouped by study, with config, dataset version, metrics, `best_epoch` and `runtime_min`.
- Log the persistence F2 with each study.
- Make W&B optional, so the script runs without a login.

## When to revisit

Revisit Vertex AI if tuning outgrows a single GCP VM and needs managed, large-scale jobs.
