import argparse
import json
from collections import Counter
from pathlib import Path

parser = argparse.ArgumentParser(description="Summarise 2021 historical fire detection coverage.")
parser.add_argument(
    "--input",
    type=Path,
    default=Path(__file__).with_name("unified_historic_fire_dataset.geojson"),
    help="Path to the historical fire GeoJSON (defaults to the file beside this script).",
)
args = parser.parse_args()
if not args.input.is_file():
    parser.error(f"File not found: {args.input}. Use --input to point to the historical fire GeoJSON.")

with args.input.open(encoding="utf-8-sig") as source:
    data = json.load(source)

counts = Counter()
for feature in data["features"]:
    props = feature["properties"]
    if str(props.get("ignition_date", ""))[:4] == "2021":
        counts[props.get("detection_status") or "missing"] += 1

print(f"Fire event records with ignition in 2021: {sum(counts.values())}")
for status, count in counts.most_common():
    print(f"{status}: {count}")
