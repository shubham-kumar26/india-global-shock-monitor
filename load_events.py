"""Week 3, step 1: load the list of known global shocks into the events table.

Run:  python load_events.py

Edit data/events.csv to add or correct events, then re-run. Events are matched by name,
so re-running updates them instead of creating duplicates.
"""
import pandas as pd

from db import connect, upsert


def main() -> None:
    df = pd.read_csv("data/events.csv", dtype=str).fillna("")
    rows = [
        (r.name, r.start_date, r.end_date or None, r.type, r.notes or None)
        for r in df.itertuples()
    ]
    with connect() as conn:
        n = upsert(conn, "events", ["name", "start_date", "end_date", "type", "notes"],
                   rows, key=["name"])
    print(f"Loaded {n} events.")


if __name__ == "__main__":
    main()
