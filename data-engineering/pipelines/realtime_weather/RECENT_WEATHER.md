# Can recent forecasts supply the FireFusion weather history?

**Use for offline comparison only.** The existing fetcher requests current readings at five points. This separate check requests hourly forecast histories for one training polygon. It never writes to Supabase, calls inference or substitutes weather for fire labels.

## Reproduce the check

Use the [review guide](WEATHER_REVIEW.md) to run the tests or replay the saved pilot and archive scores. For a fresh capture only, run the commands below from this folder in a POSIX shell. Use a recent, completed 00 or 12 UTC cutoff instead of the example if the rolling forecast endpoint no longer serves that date. The two runs below compare the three forecast histories. The original archive comparison is included in the fixed snapshot replay.

```sh
set -eu
work=$(mktemp -d)
echo "$work"
end=2026-12-20T12
python3 -B recent_weather_check.py "$work/capture" --end "$end" --fetch > "$work/comparison.json"
python3 -B recent_weather_check.py "$work/capture" --end "$end" > "$work/replay.json"
cmp "$work/comparison.json" "$work/replay.json"
```

The prototype requests [Open-Meteo](https://open-meteo.com/en/docs) forecast histories for ECMWF IFS 0.25°, GFS Global and ICON Global. These are stitched model outputs. Their validity timestamps do not establish when each value became available. Use a run archive with issue times before evaluating historical forecast skill. Data credit goes to [Open-Meteo](https://open-meteo.com/) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The values below are transformed.

## How the seven fields are compared

The [checkpoint scaler](../../../ai-modelling/src/models/bushfire/checkpoints/convlstm_scaler.json) sets the order. The [ERA5](../../../ai-modelling/src/data/bushfire/era5/era5_dataset.py) and [ERA5-Land](../../../ai-modelling/src/data/bushfire/era5-land/era5_land_dataset_extraction.js) exporters average hourly timestamps in each UTC interval, including the start and excluding the end. Hours labelled 00 through 11 form the first half. Precipitation and radiation refer to the preceding hour.

| Training field | Hourly source and conversion before the 12-value mean |
| --- | --- |
| Land air temperature | temperature_2m in °C |
| Dew point | dew_point_2m in °C |
| Total precipitation | precipitation in mm divided by 1,000 for metres. Keep the mean of hourly amounts, not a 12-hour total. |
| Eastward wind | −speed × sin(direction) in m/s |
| Northward wind | −speed × cos(direction) in m/s. Convert meteorological degrees to radians before both calculations. |
| Land downward solar energy | Multiply shortwave_radiation in W/m² by 3,600 and accumulate in J/m². The 00 UTC value closes the previous day. Restart at 01 UTC. This emulates the exported accumulation convention but has no measured equivalence yet. |
| Land skin temperature | surface_temperature in °C is a diagnostic proxy only. Its equivalence to ERA5-Land skin temperature is unconfirmed. |

See ECMWF on [wind conventions](https://confluence.ecmwf.int/pages/viewpage.action?pageId=690456538) and [midnight accumulations](https://confluence.ecmwf.int/pages/viewpage.action?pageId=754221247). Earth Engine distinguishes the [accumulated and hourly bands](https://developers.google.com/earth-engine/datasets/catalog/ECMWF_ERA5_LAND_HOURLY). The comparison also needs a separate, verified historical `is_burning` value per cell and interval for inference. Unknown coverage cannot justify a zero.

## Pilot decision

The 30 half-days starting 5 December 2026 at 12 UTC ended on 20 December at 12 UTC. Each model supplied 395 complete timestamps including 35 warm-up hours. All three returned points outside the bounds of +3227-906. These point estimates do not reproduce the training polygon reduction.

The requests used the provider defaults for cell selection and elevation. The reported elevation was 154 m throughout. Each distance below measures point separation from the requested centre, not the coverage of the provider grid. The 35 warm-up hours include 24 that are discarded at the solar reset. A one-hour shift around 00/01 UTC can move strong Australian daytime radiation into the wrong accumulation. Verify each model's native time resolution and interpolation before using this conversion.

For the first 16 windows, fetch [archive](https://open-meteo.com/en/docs/historical-weather-api) hourly series at the same target from 5 to 13 December 2026 inclusive, UTC, wind in m/s. Specify era5_land for air and era5 for dew point, precipitation and wind. Keep 5 Dec 12 through 13 Dec 11 UTC, apply the table above, then average the absolute differences between corresponding half-day means. Convert the precipitation differences to mm/h for display.

| Model | Distance km | Air °C | Dew °C | Precipitation mm/h | East m/s | North m/s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| ICON Global | 6.53 | 0.78 | 0.65 | 0.0094 | 0.70 | 0.51 |
| ECMWF IFS | 13.52 | 1.07 | 1.66 | 0.0185 | 0.43 | 0.48 |
| GFS Global | 3.58 | 0.88 | 2.63 | 0.0245 | 0.82 | 0.63 |

The ERA5 point shares IFS coordinates, possibly favouring its wind results. Only 3.2 mm fell in the ERA5 series over this comparison period. Solar and skin have no archive score. The maximum differences between models over all 30 windows were 6.89 MJ/m² for accumulated solar and 6.28 °C for the surface proxy. Those differences measure disagreement only. Capture around 21:52 UTC gives no guarantee of availability at the noon cutoff.

The [eight-site comparison](MATCHED_WEATHER.md) and [summer check](SUMMER_GRID.md) extend this pilot. Verify the grid mapping, skin definition, solar calculation and fire coverage with Forecasting before considering a shared load.
