# Burning-cell analysis

The analysis counts positive cell–time pairs at 12-hour intervals. It uses the trainer's static weather mask. A cell with at least one weather feature available at any timestamp contributes to the denominator at every timestamp. A pair is positive when the satellite export records a detection for that cell and timestamp.

The 2021 analysis uses `cell_y - 1` because it reduced the median distance between reported and matched cell centres from 3.983 km to under 1 m. With that correction applied, shifting `cell_x` one column in either direction raised the median distance to about 3.98 km and matched fewer detections. The analysis keeps the original `cell_x`. The JSON also reports counts with both original indices in `split_raw_uncorrected`, matching the trainer at the time of the analysis.

From the repository root, with the weather and satellite CSVs in their default locations:

```bash
python3 ai-modelling/notebooks/exploratory/burning_cell_analysis.py > /tmp/burning-cell-counts.json
```

The default season includes all six months from November through April as an initial window for Victoria's fire season. In the 2021 training targets, it retained 735 positive pairs at a rate of 0.0245%. Adding `--season-months 12 1 2 3` selects December–March, which retained 243 positive pairs at a rate of 0.0114%.

For each forecast start, the analysis counts a cell once if it has a detection in any of the next *k* 12-hour steps. The 24-hour label combines the +12h and +24h steps. The trainer keeps a separate target for each forecast step.

| 2021 positive cell–time pairs | Train | Validation | Test |
| --- | ---: | ---: | ---: |
| All timestamps (`split_raw`) | 991 | 48 | 74 |
| Eligible targets after 30 history steps (`split_targets`) | 987 | 34 | 60 |

The validation split has 34 positive targets. Before tuning with validation PR-AUC, check the dates and eligible positive counts for the proposed two-year split.

For the regional ranking, run the same script with `--from-counts /tmp/burning-cell-counts.json --districts PATH`. This requires Shapely 2 and a WGS84 GeoJSON of the nine CFA districts. The statewide estimate covers the observed grid cells whose centres fall within those districts.
