"""
Load the historical FIRMS CSV into the shared "Fire_Events" table.

The realtime pipeline writes to the same table, so this loader no longer
truncates it. Rows are added with the shared rules in fire_events_store.py:
realtime rows are kept, reloading the same CSV adds nothing, and older rows
with a blank UTC time are reconciled instead of duplicated.

event_id values from the CSV are not used; the table assigns them so they
don't clash with realtime rows.
"""

import pandas as pd

from db_connection import get_db_engine
from fire_events_store import ensure_schema, prepare, upsert_detections

CSV_PATH = "../../data/processed/fire_events.csv"
SOURCE = "NASA FIRMS"


def load_fire_events(csv_path: str = CSV_PATH, engine=None) -> int:
    engine = engine or get_db_engine()

    df = prepare(pd.read_csv(csv_path), default_source=SOURCE)

    with engine.begin() as connection:
        ensure_schema(connection)
        added = upsert_detections(connection, df)

    print("Fire_Events table loaded successfully.")
    print(f"Rows in CSV: {len(df)} | new rows added: {added}")
    return added


if __name__ == "__main__":
    load_fire_events()
