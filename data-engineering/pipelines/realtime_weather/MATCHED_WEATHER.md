# Recent weather across eight Victorian FireFusion cells

**Trial IFS 0.25° first for compatibility with the weather archive. Keep ICON Global as a comparator for dry conditions.** This is a retrospective test. Neither source is ready to feed the bushfire model.

## Decision evidence

Each of eight sites contributed 90 half-days. The same coordinates were returned for ICON, IFS, ERA5 and ERA5-Land inside each FireFusion polygon. Mean absolute error (MAE) measures distance to the archive. Signed bias is forecast minus archive. Negative precipitation bias means the forecast was drier on average.

| Matched field, 720 pairs | ICON MAE | IFS MAE | ICON bias | IFS bias |
| --- | ---: | ---: | ---: | ---: |
| 2 m temperature, °C | 0.898 | 0.685 | −0.326 | −0.328 |
| Dew point, °C | 0.855 | 0.813 | −0.337 | −0.330 |
| Precipitation, mm across 12 hourly readings | 0.601 | 0.534 | −0.416 | −0.089 |
| Eastward wind, m/s | 0.727 | 0.533 | −0.129 | −0.096 |
| Northward wind, m/s | 0.631 | 0.479 | +0.011 | +0.010 |
| Solar proxy, MJ/m² | 0.999 | 0.711 | −0.081 | +0.244 |

IFS was closer on average for all five core fields in both the coastal and inland groups. Individual cells differed. The dew point advantage reversed when July or cell +3217-916 was dropped. The products share locations but have different grid footprints and elevations. IFS and ERA5 share ECMWF modelling lineage, which may favour IFS here. These scores do not establish accuracy against ground observations or improved fire predictions.

### The precipitation trade-off

The archive sets the group. The last two rows are nested within the wet group, so they must not be added again.

| Reference amount | Pairs | ICON MAE, mm | IFS MAE, mm | ICON bias, mm | IFS bias, mm |
| --- | ---: | ---: | ---: | ---: | ---: |
| Dry, 0 mm | 437 | 0.011 | 0.040 | +0.011 | +0.040 |
| Trace, above 0 and below 1 mm | 133 | 0.320 | 0.506 | −0.199 | +0.338 |
| Wet, at least 1 mm | 150 | 2.570 | 1.999 | −1.851 | −0.844 |
| Wet, 1 to below 5 mm | 101 | 1.570 | 1.394 | −0.945 | −0.216 |
| At least 5 mm | 49 | 4.631 | 3.246 | −3.720 | −2.139 |

At 1 mm, IFS detected 126 of 150 wet windows and flagged 32 of 570 drier windows. Of those 32, the archive recorded trace amounts in 27 and zero in five. ICON detected 96 and flagged three, all in the trace group. At 5 mm, the counts were 37 of 49 with nine false alarms for IFS and 24 with six for ICON. Both underestimated the heavier precipitation on average. These thresholds describe precipitation in this sample only. Forecasting should decide how much excess and missing moisture matter for fire predictions.

### What the averages hide

| Subset | Pairs | ICON precipitation MAE, mm | IFS precipitation MAE, mm |
| --- | ---: | ---: | ---: |
| Coastal region | 360 | 0.645 | 0.593 |
| Inland | 360 | 0.556 | 0.476 |
| 00–11 UTC labels | 360 | 0.562 | 0.569 |
| 12–23 UTC labels | 360 | 0.640 | 0.500 |
| November, shifted grid only | 236 | 0.732 | 0.664 |

The 90th percentile absolute precipitation error for wet windows was 5.90 mm for ICON and 3.99 mm for IFS. On the 49 heavier windows, it reached 8.70 and 7.76 mm respectively. The 00 UTC group barely favoured ICON on precipitation MAE, while IFS was closer in the 12 UTC group. Air temperature bias changed from +0.039°C to −0.691°C for ICON and from −0.184°C to −0.471°C for IFS. The split changes both lead time and local time of day, so it cannot isolate the cause.

### Sampling and limits

- Select four coastal-region and four inland polygons from the two archived 1 January 2021 exports. Use one common node strictly inside each rectangle. The sample deliberately favours grid overlap. It is not a representative statewide survey or an area-weighted polygon reduction.
- The initial design used 1–15 May, July and November 2026. After observing a change in ICON coordinates, add 1–15 September for a matched spring block. In November, ICON shifted 2.56–10.22 km and seven of eight points fell outside their polygons. Keep November separate. Ten negative IFS precipitation readings (−0.03 mm each) invalidate four paired windows. Preserve those readings and score only the other 236 for the shifted-grid diagnostic. Never clip negative amounts to zero.
- For each valid day use the previous day's 00 UTC [single forecast run](https://open-meteo.com/en/docs/single-runs-api). Verify labels at leads 24–47 hours and original order. The first precipitation amount spans leads 23–24 and the midnight solar accumulation includes leads 1–24. An hourly response can include interpolated or disaggregated model output. Run initialisation is known. Actual publication latency and availability at a particular cutoff are unknown. Adjacent times and nearby sites are correlated. The 720 pairs are not independent storms. No matched summer forecast period was tested.
- Disable provider downscaling to retain the native grid elevations. In the May sample, ICON points ranged from 1 to 300 m, IFS from 14 to 284 m, ERA5 from 24 to 369 m and ERA5-Land from 13 to 276 m. For example, at +3261-874 the heights were 203, 188, 369 and 188 m respectively. The report records each returned position and elevation by month.
- Request nearest coordinates with elevation correction disabled. The [archive](https://open-meteo.com/en/docs/historical-weather-api) supplies ERA5-Land air temperature and ERA5 dew point, precipitation, wind and shortwave flux. Compare each model separately. Use provider-hour timestamps 00–11 and 12–23 UTC. Each precipitation value covers the preceding hour, so the first 12 amounts cover 23 UTC on the previous day to 11 UTC. This preserves the original export timestamp convention. Divide each 12-value sum in mm by 12,000 for the training feature in metres. Calculate east and north components before averaging, using the [pilot conversions](RECENT_WEATHER.md).
- Reconstruct running solar energy from preceding-hour flux. Use the 23 earlier hours to finish the previous UTC day at 00, then reset at 01. The resulting daily accumulation means are compared to an ERA5 approximation. The model uses ERA5-Land solar. The 2021 control had 0.061 MJ/m² mean absolute difference across 16 comparisons, which cannot establish equivalence in other conditions.
- Surface temperature differs by 0.98°C on average in absolute value between ICON and IFS. Neither is established as ERA5-Land skin temperature. The separate historical fire field `is_burning` still needs verified detection coverage and matching labels for each time and polygon. Never use missing coverage as a negative label.

### Reproduce

Use Python 3.10+ from this folder. The geometry folder contains the recovered, hash-checked files `era5land.csv.gz` and `era5.csv.gz`. Set `CAPTURE` to the saved capture directory and `GEOMETRY` to the 2021 export folder. No network calls are made in replay mode. To repeat capture in a new directory, supply `--fetch` to the second command. Historical providers can revise data.

```sh
python3 -B -m unittest test_recent_weather_check test_matched_weather
python3 -B capture_matched.py "$CAPTURE" "$GEOMETRY/era5land.csv.gz"
python3 -B matched_weather.py "$CAPTURE" "$GEOMETRY" > replay.json
```

Data from [Open-Meteo](https://open-meteo.com/), DWD and ECMWF, transformed for comparison under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The offline check does not access Supabase or invoke inference.
