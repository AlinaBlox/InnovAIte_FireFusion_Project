# Sprint 1 report — Data-side options for bushfire class imbalance

**Recommendation for Sprint 2**

Compare November–April training targets with a full-year training baseline on the same statewide grid. Keep the 12 hour horizon, the loss to be selected by the team, and the label alignment consistent across both runs. The seasonal filter increased the positive rate by 1.87× in the 2021 training targets, retaining 39.8% of examples and 74.5% of positives. April accounts for most of that gain, so repeat the comparison on additional years before adopting the filter.

## Baseline and label coverage

The analysis counted satellite-positive cell–time pairs on a 12-hour grid. After excluding 730 weather rows with unusable geometry, all 14257 cells in the trainer's static weather mask had weather data at all 730 timestamps. An example is one cell at one timestamp. A positive requires a recorded detection in the filtered satellite export.

Applying `cell_y - 1` reduced the median detection-to-cell-centre distance from 3.983 km to under 1m and reduced detections outside the mask from 30 to 15. With that correction applied, shifting `cell_x` one column in either direction raised the median distance to about 3.98 km and matched fewer detections. The analysis uses the original `cell_x`. The uncorrected training split contained 976 positives (0.012268%), which provides a reference for the original trainer indexing.

| Split or coverage | 12-hour timestamps | Positives | Examples | Positive rate |
| --- | ---: | ---: | ---: | ---: |
| Train, all timestamps | 558 | 991 | 7,955,406 | 0.012457% |
| Validation, all timestamps | 99 | 48 | 1,411,443 | 0.003401% |
| Test, all timestamps | 73 | 74 | 1,040,761 | 0.007110% |
| Train, eligible targets | 528 | 987 | 7,527,696 | 0.013112% |
| Validation, eligible targets | 69 | 34 | 983,733 | 0.003456% |
| Test, eligible targets | 43 | 60 | 613,051 | 0.009787% |
| Full observed grid, 2021 | 730 | 1,113 | 10,407,610 | 0.010694% |
| Observed cells within CFA districts, 2021 | 730 | 1,112 | 10,401,040 | 0.010691% |

The splits were chronological. Training ended on 6 October, validation ran from 7 October through 25 November, and test ran from 25 November through 31 December. The first 30 steps in each split are input history. Only 34 validation positives remained as eligible targets, so check the dates and positive counts for the proposed two-year split before tuning on validation PR-AUC.

Of 117 historical fire records with ignition in 2021, 35 had matched satellite detections (29.9%), 81 received an imputed same-day duration (69.2%), and one was flagged as a coverage gap (0.9%). These are event-level counts. A cell–time pair with zero recorded detections may still have experienced burning.

## Seasonal windows

| Scope | Window | Positives | Examples | Positive rate | Examples kept | Positives kept |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Full grid | All of 2021 | 1,113 | 10,407,610 | 0.010694% | 100% | 100% |
| Full grid | November–April | 833 | 5,161,034 | 0.016140% | 49.59% | 74.84% |
| Full grid | November–March | 341 | 4,305,614 | 0.007920% | 41.37% | 30.64% |
| Full grid | December–March | 316 | 3,450,194 | 0.009159% | 33.15% | 28.39% |
| Training targets | All eligible dates | 987 | 7,527,696 | 0.013112% | 100% | 100% |
| Training targets | November–April | 735 | 2,993,970 | 0.024549% | 39.77% | 74.47% |
| Training targets | November–March | 243 | 2,138,550 | 0.011363% | 28.41% | 24.62% |
| Training targets | December–March | 243 | 2,138,550 | 0.011363% | 28.41% | 24.62% |

Comparing November–April with November–March isolates April, which supplied 492 positives in both the annual grid and the training targets. November added 25 annual positives and fell outside the training split, so the two narrower windows produced identical training counts. Both narrower windows reduced the positive rate relative to the corresponding unfiltered baseline.

## CFA district ranking

Districts are ranked using all 558 training timestamps, including input history. The statewide estimate is limited to observed cells whose centres fall within the nine districts. Nine centres were outside the downloaded polygons, and no centre matched multiple districts.

| Rank | District | Cells | Positives | Examples | Positive rate |
| ---: | --- | ---: | ---: | ---: | ---: |
| 1 | North East | 1,483 | 181 | 827,514 | 0.021873% |
| 2 | East Gippsland | 1,327 | 157 | 740,466 | 0.021203% |
| 3 | Northern Country | 1,477 | 132 | 824,166 | 0.016016% |
| 4 | South West | 2,179 | 181 | 1,215,882 | 0.014886% |
| 5 | Wimmera | 1,882 | 148 | 1,050,156 | 0.014093% |
| 6 | Central | 1,372 | 71 | 765,576 | 0.009274% |
| 7 | North Central | 624 | 31 | 348,192 | 0.008903% |
| 8 | West and South Gippsland | 1,269 | 61 | 708,102 | 0.008615% |
| 9 | Mallee | 2,635 | 28 | 1,470,330 | 0.001904% |

North East, East Gippsland and Northern Country met the exploratory shortlist criteria of at least 100 positives and a rate at least 1.25× the training split baseline. Together they retain 30.07% of training split examples and 47.43% of positives, with a combined rate of 0.01965% (1.58× baseline). Use them for regional evaluation while keeping the statewide training grid. Restricting training to these districts would remove about 70% of examples and narrow geographic coverage.

## Forecast horizons

The analysis counts a cell once per forecast start if a detection occurs in any of the next *k* 12-hour steps. The trainer keeps targets separately for each step. Each analysis window stays within its split. The common comparison uses the same 515 training start times for all horizons.

| Horizon | Native positives | Eligible examples kept | Positives at common starts | Positive rate at common starts |
| --- | ---: | ---: | ---: | ---: |
| 12 hours | 987 | 100.00% | 984 | 0.013402% |
| 24 hours | 1,826 | 99.81% | 1,820 | 0.024788% |
| 3 days | 4,702 | 99.05% | 4,693 | 0.063917% |
| 7 days | 10,030 | 97.54% | 10,030 | 0.136605% |

All four native horizons covered the same 446 distinct positive cells. Overlapping windows make each detection eligible at more forecast starts.

During a group meeting, the team informally agreed to keep the Fire Risk Map's 12 hour forecast for T3/2026. A 24-hour forecast will be recorded in the handover as an option for future cohorts.

## Sprint 2 experiment

1. Verify the satellite-to-weather grid alignment before generating benchmark labels. Use the same alignment, selected loss, 12-hour horizon, and statewide grid for the full-year control and November–April variant. Filter by target date while preserving the 30 consecutive input steps for each retained target.
2. Check dates and eligible positives in each proposed chronological split. If validation captures too little fire activity, consider moving its boundaries while keeping validation after training and the final test held out.
3. Compare PR-AUC and report precision and recall at the same operating threshold on identical held-out data. Break out results by season and district with positive counts. The current test targets fall in December, so assessing out-of-season performance requires additional held-out dates. Check whether the April contribution repeats across years.

## Reproduction

`burning_cell_analysis.py` uses weather records and satellite detections to calculate positive cell–time rates by split, compare seasonal windows and forecast horizons, and rank CFA districts when their boundaries are supplied. `summarise_historic_fires.py` counts events with ignition dates in 2021 by detection status, providing context for satellite coverage. Pass the historical fire export `unified_historic_fire_dataset.geojson` with `--input`. The example below uses a copy in `tmp/`. [Unified historical fire dataset](../src/data/bushfire/historic_fire/unified_fire_data/README.md)

Commands run from the repository root with the default weather and satellite CSVs in place. The first command produced the existing November–April baseline. The two narrower windows each scanned 10,408,340 weather rows. The district command reused the baseline JSON and required Shapely 2. The final command summarised coverage from the historical fire GeoJSON.

```bash
python ai-modelling/notebooks/exploratory/burning_cell_analysis.py \
  > tmp/burning-cell-counts.json

python ai-modelling/notebooks/exploratory/burning_cell_analysis.py \
  --season-months 12 1 2 3 \
  > tmp/burning-cell-counts-dec-mar.json

python ai-modelling/notebooks/exploratory/burning_cell_analysis.py \
  --season-months 11 12 1 2 3 \
  > tmp/burning-cell-counts-nov-mar.json

python ai-modelling/notebooks/exploratory/burning_cell_analysis.py \
  --from-counts tmp/burning-cell-counts.json \
  --districts tmp/cfa_districts.geojson \
  > tmp/burning-cell-counts-district.json

python ai-modelling/notebooks/exploratory/summarise_historic_fires.py \
  --input tmp/unified_historic_fire_dataset.geojson
```

The district input was exported as WGS84 GeoJSON with `tfb_district` from the [Vicmap CFA Total Fire Ban Districts layer](https://services-ap1.arcgis.com/P744lA0wf4LlBZ84/arcgis/rest/services/Vicmap_Admin/FeatureServer/1).
