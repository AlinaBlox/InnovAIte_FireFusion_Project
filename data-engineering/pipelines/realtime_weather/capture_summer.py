"""Preserve dated summer coverage and the ICON transition. No project credentials."""
import argparse
import gzip
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.error import HTTPError

from capture_matched import DAY, MODELS, VARIABLES, get, request_url

ICON, IFS = MODELS
SUMMER = date(2025, 12, 1)
NOV = date(2026, 11, 1)
DEC = date(2026, 12, 1)
END = date(2026, 12, 20)  # exclusive, last full day available at capture
BRIDGE = date(2026, 9, 16)


def days(start, end):
    for i in range((end - start).days):
        yield start + i * DAY


def jobs():
    # Use the same 15-day reference batches as the original experiment.
    for start in (DEC, DEC + 15 * DAY, NOV + 15 * DAY):
        for model in VARIABLES:
            yield model, start
    for day in days(DEC, END):
        for model in MODELS:
            yield model, day
    for day in days(NOV + 15 * DAY, DEC):
        for model in MODELS:
            yield model, day
    for day in days(BRIDGE, NOV):
        yield ICON, day
    for i in range(6):
        for model in VARIABLES:
            yield model, SUMMER + i * 15 * DAY
    for day in days(SUMMER, date(2026, 3, 1)):
        for model in MODELS:
            yield model, day


def url_for(model, day):
    url = request_url(model, day)
    if day == DEC + 15 * DAY and model in VARIABLES:
        url = url.replace("end_date=2026-12-30", "end_date=2026-12-19")
    return url


def read(folder, model, day, fetch=False):
    url = url_for(model, day)
    file = folder / f"{model}-{day}.json.gz"
    if fetch and not file.exists():
        try:
            data = get(url)
        except HTTPError as err:
            if err.code != 400 or model not in MODELS:
                raise
            data = json.load(err)
            if not data.get("reason", "").startswith("The requested model run is not available."):
                raise
        payload = dict(url=url, retrieved_utc=datetime.now(timezone.utc).isoformat(), data=data)
        with NamedTemporaryFile(dir=folder) as tmp:
            tmp.write(gzip.compress(json.dumps(payload, allow_nan=False).encode(), mtime=0))
            tmp.flush()
            os.link(tmp.name, file)
        time.sleep(1.1)
    with gzip.open(file, "rt") as f:
        payload = json.load(f)
    if payload["url"] != url:
        raise ValueError(f"Wrong request {file}")
    return payload["data"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    args.folder.mkdir(parents=True, exist_ok=True)

    def check(job):
        model, day = job
        try:
            records = read(args.folder, model, day, args.fetch)
            print(model, day, "unavailable" if isinstance(records, dict) else len(records), flush=True)
            return True
        except (OSError, ValueError) as err:
            print(model, day, str(err), flush=True)
            return False

    with ThreadPoolExecutor(max_workers=3) as pool:
        if not all(list(pool.map(check, jobs()))):
            raise SystemExit("Some captures missing, check log before resuming")
