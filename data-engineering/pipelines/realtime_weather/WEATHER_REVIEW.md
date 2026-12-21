# Review the FireFusion weather comparison

Can a recent forecast supply weather inputs comparable to FireFusion's training archive? The [one-cell pilot](RECENT_WEATHER.md) checks the conversions. The [eight-cell benchmark](MATCHED_WEATHER.md) compares ICON and IFS at coincident points. The [summer investigation](SUMMER_GRID.md) checks what changed when those points moved.

**Start with step 1.** It runs on a clean checkout. Step 2 reproduces the measured results for reviewers who have the private snapshot. Neither command calls Open-Meteo, writes to Supabase or runs the fire model.

## 1. Run the tests from the repository root

Use CPython 3.10–3.14 and its standard library. No pip install, credentials, environment file or external data are needed. On Windows, replace `python3` with `py -3` if necessary.

```sh
python3 -B -m unittest discover -s data-engineering/pipelines/realtime_weather -p "test_*.py"
```

Expect **31 tests** and `OK`. If the count is zero, check the working directory and test pattern. These tests use generated inputs. They check UTC alignment, weather conversions, location changes, missing values, rainfall exclusions, scoring and replay failures. They cannot confirm the historical measurements.

## 2. Replay the saved observations

Ask the PR author for the **21 December 2026 weather review snapshot** through the team's approved data channel. It includes training exports and stays outside Git. No download is configured. Keep the original ZIP intact in the parent directory of your checkout, or replace the quoted path below with its full local path.

```sh
python3 -B data-engineering/pipelines/realtime_weather/replay_weather.py "../weather-review-2026-12-21.zip"
```

The replay verifies the ZIP's SHA-256 before extracting into a temporary folder. It recalculates four reports and compares parsed JSON values with the saved reports. Different math libraries can round sine and cosine differently. Only unrounded `u_ms` and `v_ms` components allow an absolute difference of up to 1e-12 m/s. Scores, counts, coordinates and all other fields must match exactly. The temporary files are removed on exit. A successful run prints the following.

```text
PASS comparison.json
PASS overlap.json
PASS benchmark.json
PASS report.json
Paired half-days
Exact matches 720
November 230
December 103
```

| ZIP directory | Contents | Check |
| --- | --- | --- |
| `pilot/` | Three forecast histories and two archive responses | 30 half-days per model, 16 with references |
| `matched/` | 130 dated forecast and archive responses, including the 2021 control | 720 exact pairs plus a separate 236 shifted November pairs |
| `summer/` | 420 responses, including unavailable runs, two surveys and the four-site repeat | 230 of 240 November and 103 of 152 December pairs |
| `geometry/` | `era5.csv.gz` and `era5land.csv.gz` for 1 January 2021 | Original geometry and exporter values |
| `expected/` | Four saved JSON reports | Comparison targets only |

The original snapshot SHA-256 is `f4dc82bcf0ca1f12e0f5d752c72c7542a3c40fb693ac73b1d845cead2522063f`. A missing file means the path or snapshot is unavailable. A digest mismatch means the file differs from the original, including a repacked ZIP. Obtain the original copy. If a report differs, record the failing filename, Python version, platform and commit before investigating. Do not replace the saved reports.

## 3. Interpret the two November counts

The first comparison retained 236 half-days at the eight original sites from 1–15 November after excluding four negative-rain pairs. Seven ICON points had crossed cell boundaries. The second selected four polygons containing both points and retained 230 half-days over **all of November**. The samples overlap. Adding their counts or treating either as an exact coordinate match would misstate the evidence.

Only 1–13 December contributed paired summer scores. All five wet half-days came from one site. IFS caught all five with two false alarms. ICON caught four with none. This supports testing IFS for archive compatibility and keeping ICON as a comparator. A source decision still needs more summer data and evaluation on held-out fires.

## Optional fresh acquisition

Use the capture programs only when collecting new evidence. `--fetch` makes network requests. Historical responses can change. A new capture cannot substitute for the fixed ZIP. Use a new work folder outside Git and retain the originals. From `data-engineering/pipelines/realtime_weather`, run the following with a POSIX shell and an absolute path to the original geometry directory.

```sh
set -eu
geometry="/absolute/path/to/geometry"
work=$(mktemp -d)
echo "$work"
python3 -B capture_matched.py "$work/matched" "$geometry/era5land.csv.gz" --fetch
python3 -B matched_weather.py "$work/matched" "$geometry" > "$work/benchmark.json"
python3 -B capture_summer.py "$work/summer" --fetch
python3 -B grid_survey.py "$work/summer" "$geometry/era5land.csv.gz" --fetch
python3 -B summer_grid.py "$work/summer" "$work/matched" "$geometry/era5land.csv.gz" > "$work/report.json"
```

These fixed-date jobs can make 550 requests before retries. Check provider limits first. To resume a failed download, rerun that capture command with the same work directory. Inspect any provider, coordinate or missing-data errors before interpreting results. The [pilot](RECENT_WEATHER.md) uses a different endpoint and cutoff.

Weather data from [Open-Meteo](https://open-meteo.com/), DWD and ECMWF, transformed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
