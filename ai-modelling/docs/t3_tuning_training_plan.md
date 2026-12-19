# FireFusion Bushfire Forecasting Stream

## From tuning to trained model: steps and decisions

![Tuning and training plan: steps and decisions](images/t3_tuning_training_plan_flowchart.png)

We have a total of 200 GPU hours on an NVIDIA L4 (24 GB VRAM, a Google Cloud g2 machine) for tuning and training for the bushfire forecasting stream.

| Step | GPU hours |
| --- | --- |
| L4 timing trials | ~5 |
| Loss comparison | ~6 |
| Tuning (4 variants × 10 trials × ~2 h) | ~80 |
| Final training on 10 years (4 variants, est.) | ~60 |
| Contingency (reruns, crashes, mainly BiConvLSTM) | 25 |
| Spare (e.g. more trials) | ~24 |
| **Total** | **200** |

**1. Update script**

**src/training/tune_convlstm.py**

- *Score*: maximise val PR-AUC (no more Tversky loss as the score) - Tversky's alpha itself gets tuned so it would be misleading to use this (beta is 1-alpha). It also makes the 3 losses comparable: their loss values are on different scales, so they can only be compared on a shared metric like PR-AUC.
- *Epochs*: up to 40 per trial, patience 10, no pruning or early stopping before epoch 25, so trials get past the "predict nothing" plateau - because only 0.01% of cells are burning, the model first learns to predict "no fire" everywhere, and the loss stays stuck near 0.999 for many epochs before it starts learning. Val PR-AUC is calculated every epoch and used for pruning (reported via `trial.report()`, with `MedianPruner(n_warmup_steps=25)`), for patience and for choosing the best epoch, so everything matches the score. Early stopping only applies from epoch 25 (a minimum-epoch floor): the patience counter runs from epoch 1, but a trial can only be stopped from epoch 25 onwards. A trial with no improvement since epoch 15 or earlier therefore stops at epoch 25, while one that improves later keeps going until patience runs out.
  - This happened in Run 6: it sat at 0.999 for about 20 epochs, then broke out and dropped to 0.32
  - Currently each trial stops after at most 15 epochs, or earlier if nothing improves for 5, which is often before the model has started learning.
- Add a way to *choose which model variant* to tune, at the moment M1 baseline is hardcoded (attention="none", use_bilstm=False, use_biconvlstm=False)
- Add a way to *choose the loss*: Tversky, Focal, or weighted BCE (MaskedFocalLoss with gamma=0). Needed for the loss comparison below.
- *Sampler*: use optuna.samplers.TPESampler(n_startup_trials=5, seed=42). Optuna's default picks the first 10 trials at random, so with only 10–13 trials it would barely learn from results. 5 random trials, then the rest guided by results, at 10 or 13 trials alike. The seed makes trial choices repeatable.
- *Record F2 per trial:* store each trial's val F2 at its best threshold (find_best_threshold in metrics.py), so trials can be compared against the persistence bar.

**2. Persistence baseline**

**(src\evaluation\metrics.py)**

The persistence baseline is implemented as `persistence_predictions()` in `src/evaluation/metrics.py`, with unit tests in `tests/test_persistence_baseline.py`. It predicts that a cell burning at the last input timestep is still burning at the next timestep, using the same windows as the model.

**Then we score it on the validation data and use its F2 as the bar to beat** (its PR-AUC isn't meaningful, since persistence only predicts 0 or 1):

```python
from src.training.tune_convlstm import prepare_data
from src.evaluation.metrics import persistence_predictions, flatten_valid, compute_metrics

data = prepare_data()
y_true, y_pred = persistence_predictions(data["val_labels"], input_steps=30)
mask = data["valid_mask_tensor"].numpy()

t, p = flatten_valid(y_true, y_pred, mask)
m = compute_metrics(t, p, threshold=0.5)
print(f"TP {m['tp']}  FP {m['fp']}  FN {m['fn']}")
print(f"Precision {m['precision']:.4f}  Recall {m['recall']:.4f}  F2 {m['f2']:.4f}")
```

**3. Loss comparison**

Before the tuning studies, we run the M1 baseline once with each of the 3 losses, at their default settings, on the tuning data:

- Tversky (alpha 0.3, beta 0.7)
- Focal (alpha 0.85, gamma 2)
- Weighted BCE (Focal with gamma 0)

It is estimated that this takes about 6 GPU hours. The loss with the best validation PR-AUC is used for all tuning studies, and only that loss's own setting is tuned.

**4. Search Space Options**

**src/training/tune_convlstm.py**

Currently we have the following search space in the optuna script:

```python
hidden_size_1 = trial.suggest_int("hidden_size_1", 16, 64, step=16)
hidden_size_2 = trial.suggest_int("hidden_size_2", 8, 32, step=8)
dropout = trial.suggest_float("dropout", 0.0, 0.5)
learning_rate = trial.suggest_float("learning_rate", 1e-4, 1e-2, log=True)
batch_size = trial.suggest_categorical("batch_size", [4, 8, 16, 32])
tversky_alpha = trial.suggest_float("tversky_alpha", 0.1, 0.5)
input_steps = trial.suggest_int("input_steps", 10, 40, step=5)
```

The following changes are proposed on the basis that we tune on the full grid with 2 years of data:

| Setting | Values | Reason |
| --- | --- | --- |
| batch_size | 2, 4, 8 | **Why tune:** the biggest effect in the training log came from batch size (batch 1 reached val loss 0.32, batch 8 stayed stuck at 0.96 on the same data). **Why these values:** with ~1,090 training windows on 2 years, they give about 545, 270 and 135 updates per epoch, enough to get past the "predict nothing" plateau. Batch 1 is dropped because it's very slow on more data, and 16+ gives too few updates |
| learning_rate | 0.0003 to 0.003 (log scale) | **Why tune:** it sets how big each update step is, and the best value depends on batch size, so the two need tuning together. **Why these values:** centred on the current default of 0.001. Very high values like 0.01 risk unstable training with small batches. Log scale means Optuna tries 0.0004, 0.001 and 0.002 evenly instead of mostly large numbers |
| Tversky alpha<br>*(if Tversky wins)* | 0.2 to 0.5 | **Why tune:** sets how much the model cares about missed fires vs false alarms during training, a main idea from last trimester. **Why these values:** below 0.5 punishes missed fires more, which suits a warning system. The default 0.3 sits in the middle |
| Focal gamma<br>*(if Focal wins)* | 1, 2, 3 | **Why tune:** controls how strongly the loss ignores easy "no fire" cells and focuses on hard, rare fire cells. **Why these values:** the script's typical range is 1–5 and the default is 2. Values above 3 rarely help and can make training unstable |
| Weighted BCE alpha<br>*(if weighted BCE wins)* | 0.75 to 0.95 | **Why tune:** sets how much more fire cells count than non-fire cells. **Why these values:** centred on the default 0.85. Higher means more weight on fires, but too high causes false alarms everywhere |
| bilstm_hidden_size (BiLSTM)/ biconvlstm_hidden_size (BiConvLSTM) | 4, 8, 16 | **Why tune:** it's the size of the BiLSTM or BiConvLSTM layer, the main thing that makes this variant different from M1. **Why these values:** half, equal to and double the default of 8 (small values also keep memory in check, since BiConvLSTM variant is the heaviest). |
| footprint (attention) | 5, 7 | **Why tune:** it sets how big a neighbourhood each cell pays attention to, the core of the attention mechanism. **Why these values:** 7 is the default. 5 tests whether a smaller, cheaper neighbourhood works as well |

The following settings are proposed to stay fixed during tuning:

| Setting | Fixed at | Reason |
| --- | --- | --- |
| dropout | 0.2 | **Why not tune:** it prevents memorising, but these models are small and struggle to *learn*, not to overfit, so it's unlikely to make a big difference. **Why this value:** the default every run so far has used |
| hidden_size_1 / hidden_size_2 | 32 / 16 | **Why not tune:** these set the size of the main ConvLSTM layers, shared by all 4 variants. Fixing them keeps results comparable with every earlier run and keeps the variant comparison about the extra parts. **Why these values:** the defaults used in all runs so far |
| Optimizer | Adam | **Why not tune:** the standard choice for this kind of model. The learning rate, which is tuned, matters far more |
| Other setting of the winning loss | Tversky beta = 1 − alpha; Focal alpha = 0.85; weighted BCE gamma = 0 | **Why not tune:** only one setting per loss fits in ~10 trials. Tversky beta follows automatically from alpha, and Focal alpha is already set close to the class balance |
| biconvlstm_kernel_size (BiConvLSTM) | 3 | **Why not tune:** only one extra setting per variant fits. Hidden size is the bigger lever, and a bigger kernel also costs more memory on the heaviest variant |
| dilation, share_planes (attention) | 1, 8 | **Why not tune:** only one extra setting per variant fits, and footprint is the core of how attention looks at neighbours. These are finer details |

If tuning needs fewer hours than estimated, the following additions are proposed, in order of priority:

**1. More trials per variant.** Increase from 10 to as many as the spare hours allow (e.g. 13 trials uses the ~24 spare hours left after all planned steps at ~2 hours per trial). After the first 5 random trials, every extra trial is guided by earlier results, so more trials make the search more reliable. This is worth more than adding settings.

**2. input_steps: 15, 20, 30.** It sets how much history the model sees (7.5 to 15 days). It plausibly matters for fire, e.g. how long a dry spell has lasted, and it was varied in earlier runs but never tested properly. The catch: persistence and the validation windows change with it, so we'd recalculate the persistence bar for each value. That's cheap, since it's just a function call.

**3. Model size: hidden_size_1 / hidden_size_2 (16, 32, 64 / 8, 16, 32).** With more years of data, bigger models might finally pay off. Small data was a good reason to keep them small, but that's changing.

**4. The winning loss's second setting,** e.g. Focal's alpha alongside gamma.

**Other option to use spare hours:** retrain the final model(s) with **3 different random seeds**. With only ~60 fire cells in the test period, one run can look good or bad by luck. Three seeds show whether a result is real. The earlier training-log analysis recommended exactly this. This is likely too computationally expensive for this trimester, so it's recommended as future work.
