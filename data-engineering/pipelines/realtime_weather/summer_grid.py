"""Offline coverage audit. Never promote an ICON neighbour to an exact match."""
import argparse
import json
from collections import Counter
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path

from capture_matched import DAY, MODELS, SITES, VARIABLES, capture
from capture_summer import BRIDGE, DEC, END, ICON, IFS, NOV, SUMMER, days, read
from grid_survey import candidates, inside, rectangles, repeat, survey
from matched_weather import distance, half_days, rain_class, score, series_for_day
from recent_weather_check import UNITS


def coordinates(records, count):
    if len(records) != count:
        raise ValueError("Location count changed")
    positions = []
    for i, record in enumerate(records):
        if record.get("location_id", 0) != i or record["utc_offset_seconds"] != 0:
            raise ValueError("Location order or UTC changed")
        positions.append((record["latitude"], record["longitude"]))
    return tuple(positions)


def validate_grid(records, targets, model):
    points = coordinates(records, len(targets))
    if points != tuple(pair[int(model == ICON)] for pair in targets.values()):
        raise ValueError(f"Unmapped grid change for {model}")


def crosswalk(boxes, points):
    result = {}
    for (cell, (_, y, x)), point in zip(SITES.items(), points, strict=True):
        matches = [key for key, box in boxes.items() if inside(box, *point)]
        if len(matches) != 1:
            raise ValueError("Missing or ambiguous receiving polygon")
        result[cell] = dict(target=(y, x), returned=point, receiving_cell=matches[0],
                            offset_km=distance((y, x), point))
    return result


def original(folder, previous, model, day):
    if NOV <= day < NOV + 15 * DAY:
        return capture(previous, model, day)
    return read(folder, model, day)


def transition(folder, previous, boxes):
    changes = []
    last = None
    for day in days(BRIDGE, END):
        records = original(folder, previous, ICON, day)
        points = coordinates(records, len(SITES))
        if points != last:
            changes.append(dict(valid_from=str(day), run=str(day-DAY),
                                mapping=crosswalk(boxes, points)))
            last = points
        changes[-1]["valid_through"] = str(day)
    return changes


def missing_run(payload, model, day):
    if not isinstance(payload, dict):
        return False
    names = {ICON: "dwd_icon_global_native_model_level", IFS: IFS}
    reason = ("The requested model run is not available. "
              f"Model: {names[model]}, run: {day-DAY}T00:00Z")
    if payload.get("error") is not True or payload.get("reason") != reason:
        raise ValueError("Unexpected provider error")
    return True


def extract(record, model, day, base):
    # The missing ICON run reports undefined units. Never score an empty day.
    offset = 24 * (day-base).days
    span = slice(offset, offset+24)
    series = record["hourly"]
    if all(series[name][span] == [None]*24 for name in VARIABLES.get(model, UNITS)):
        start = datetime.combine(day, datetime.min.time())
        stamps = [(start+timedelta(hours=h)).isoformat(timespec="minutes") for h in range(24)]
        if series["time"][span] != stamps or record["utc_offset_seconds"] != 0:
            raise ValueError("Misdated null day")
        return None
    return series_for_day(record, model, day, base)


def audit(load, targets, start, end):
    coverage, paired, ifs_only = [], [], []

    @lru_cache(maxsize=6)
    def checked(model, day):
        records = load(model, day)
        if missing_run(records, model, day):
            return None
        validate_grid(records, targets, model)
        return records

    for day in days(start, end):
        batch = start + ((day-start).days // 15) * 15 * DAY
        for i, cell in enumerate(targets):
            ref, estimates, absent = {}, {}, {}
            for model in (*VARIABLES, *MODELS):
                forecast = model in MODELS
                valid = day if forecast else batch
                records = checked(model, valid)
                if records is None:
                    absent[model] = "run_unavailable"
                    continue
                block = extract(records[i], model, day, valid-DAY)
                if block is None:
                    absent[model] = "null_day"
                elif forecast:
                    estimates[model] = half_days(block, quarantine=True)
                else:
                    ref.update(block)
            actual = None if absent.keys() & VARIABLES.keys() else half_days(ref)
            for h in range(2):
                issues = dict(absent)
                for model, values in estimates.items():
                    if values[h] is None:
                        issues[model] = "negative_rain"
                window = dict(cell=cell, start=f"{day}T{12*h:02}:00Z", run=f"{day-DAY}T00:00Z")
                coverage.append(dict(**window, issues=issues))
                if actual is None or IFS in issues:
                    continue
                row = dict(**window, reference=actual[h], rain=rain_class(actual[h]["precip_mm_12h"]),
                           ecmwf_ifs025=estimates[IFS][h])
                ifs_only.append(row)
                if not issues:
                    paired.append(dict(**row, icon_global=estimates[ICON][h]))
    return coverage, paired, ifs_only


def report(coverage, paired):
    missing = Counter(f"{m}/{reason}" for r in coverage for m, reason in r["issues"].items())
    if len(paired) != sum(not r["issues"] for r in coverage):
        raise ValueError("Incomplete pairing")
    groups = {"all": paired}
    for r in paired:
        for label in (r["cell"], r["rain"], r["start"][11:13]+"Z"):
            groups.setdefault(label, []).append(r)
    return dict(total=len(coverage), excluded=len(coverage)-len(paired), issues=dict(missing),
                scores={key: score(rows) for key, rows in groups.items() if rows})


def run(folder, previous, geometry):
    boxes = rectangles(geometry)
    changes = transition(folder, previous, boxes)
    targets = survey(folder, boxes, NOV)
    if not targets or targets != survey(folder, boxes, DEC):
        raise ValueError("Survey changed")
    for cell, (point, icon) in targets.items():
        if not inside(boxes[cell], *point) or not inside(boxes[cell], *icon):
            raise ValueError("Outside receiving polygon")
    result = dict(transition=changes, surveyed=len(candidates(boxes)), targets=targets,
                  offsets_km={k: distance(*v) for k, v in targets.items()})
    historic = {gid: ((y, x), (y, x)) for gid, (_, y, x) in SITES.items()}
    shifted = {gid: (v["target"], v["returned"]) for gid, v in changes[-1]["mapping"].items()}

    def existing(m, d):
        return original(folder, previous, m, d)

    def rerun(m, d):
        return repeat(folder, targets, m, d)

    for label, first, stop in (("prior_summer", SUMMER, date(2026, 3, 1)),
                               ("november", NOV, DEC), ("december", DEC, END)):
        coverage, pairs, independent = audit(existing, historic if first == SUMMER else shifted,
                                             first, stop)
        group = dict(original_coverage=coverage, original_diagnostic=report(coverage, pairs),
                     ifs_exact_count=len(independent))
        if first != SUMMER:
            same, rows, _ = audit(rerun, targets, first, stop)
            group.update(same_cell=report(same, rows), same_cell_coverage=same, paired=rows)
        result[label] = group
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("folder", "previous", "geometry"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    print(json.dumps(run(args.folder, args.previous, args.geometry), allow_nan=False, indent=1))
