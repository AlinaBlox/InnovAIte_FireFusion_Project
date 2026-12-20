# Summer coverage and the ICON coordinate change

Use the four rematched cells for a limited comparison only. The IFS, ERA5 and ERA5-Land coordinates coincide there. ICON is in the same training polygon, 1.58–3.69 km from that point. Do not combine these results with the [earlier exact matches](MATCHED_WEATHER.md).

## What changed

For the eight original requests, the first observed change was the 3 October 2026 00 UTC run, valid 4 October at leads 24–47 h. The coordinates held through 19 December. These are observations of the API responses for those requests. They do not establish why the provider changed coordinates or when a run became public.

| Original cell | Cell containing returned ICON point | Offset in km |
| --- | --- | ---: |
| +3183-931 | +3184-932 | 5.639 |
| +3239-931 | +3239-931 | 3.691 |
| +3217-916 | +3216-916 | 3.554 |
| +3283-916 | +3286-916 | 10.218 |
| +3161-820 | +3161-819 | 2.839 |
| +3217-874 | +3216-874 | 2.561 |
| +3261-874 | +3262-874 | 2.691 |
| +3172-902 | +3172-903 | 3.784 |

Keep the original ID on the request and store the receiving ID separately. Changing the IDs of IFS and the archive to follow ICON would associate weather with the wrong training cell. The original eight-site scores after the shift are diagnostics only.

Of 14,002 eligible training rectangles with a skin reading in the source snapshot, 95 contained a half-degree node. At both 1 November and 1 December, four also contained the returned ICON point. These were +3139-833, +3150-847, +3172-833 and +3239-931. Each daily forecast and each archive batch had to return the expected points in order. Reject ambiguous boundaries and unrecognised changes. This is a point comparison with different native elevations and model footprints. No interpolation or polygon averaging was used.

## Coverage and rainfall

All 90 dates from 1 December 2025 to 28 February 2026 had archive values at the original eight sites. Both forecast models returned run-unavailable errors for every date. All 180 replies are retained. The current summer stops at 19 December 2026, the last full UTC date at capture.

| Four-site comparison | November | 1–19 December |
| --- | ---: | ---: |
| Eligible half-days | 230 / 240 | 103 / 152 |
| Negative IFS precipitation | 10 | 1 |
| Empty ICON day | 0 | 8 |
| Missing references | 0 | 40 |
| Wet periods detected by IFS / ICON | 27 / 21 of 38 | 5 / 4 of 5 |
| False wet classifications by IFS / ICON | 9 / 3 | 2 / 0 |
| Precipitation MAE in mm, IFS / ICON | 0.947 / 0.936 | 0.090 / 0.057 |
| Air temperature MAE in °C, IFS / ICON | 0.710 / 0.811 | 0.551 / 0.828 |

The 1 mm threshold applies to twelve preceding-hour amounts using the exporter’s labels. Negative rainfall excludes the affected pair. The 14 December ICON response was empty and both references were empty on 15–19 December, so December comparisons cover 1–13 only. Missing data were never scored as zero. The five wet half-days were all at +3239-931 on 6, 8 and 9 December. Without that cell November wet hits were 9/20 for IFS and 10/20 for ICON. There is no evidence here of a general summer winner.

Trial IFS first for point alignment and archive compatibility. Retain ICON as a comparator given its lower rainfall error and fewer false alarms. IFS and ERA5 share ECMWF lineage. Solar and surface proxies, historical fire state and publication timing still need validation. Repeat on new dates and evaluate actual held-out fires before integration.

## Offline reproduction

Use Python 3.10+ from this folder with the frozen captures, previous benchmark captures and original geometry. The script reads a fixed snapshot. Use a separate directory for any later recapture because reference availability changes.

```sh
python3 -B -m unittest test_recent_weather_check test_matched_weather test_summer_grid
python3 -B summer_grid.py "$CAPTURE" "$PREVIOUS" "$GEOMETRY" > replay.json
cmp replay.json "$REPORT"
```

The capture utilities take the new capture directory as their first argument. The grid survey also takes the geometry file. They use the network only with explicit `--fetch`. The sources are [Open-Meteo single runs](https://open-meteo.com/en/docs/single-runs-api) and [historical weather](https://open-meteo.com/en/docs/historical-weather-api) from DWD and ECMWF, transformed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
