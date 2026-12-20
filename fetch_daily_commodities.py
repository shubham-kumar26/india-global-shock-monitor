"""Week 3, step 2: download daily Brent and gold prices (yfinance) for the shock detector.

Run:  python fetch_daily_commodities.py                  (full history from 2015)
      python fetch_daily_commodities.py --since 2026-12-01

The Pink Sheet prices are monthly. The detector works on daily data, so it needs these.
Re-running is safe: existing dates are updated, not duplicated.
"""
import argparse
import time

import pandas as pd
import yfinance as yf

from db import connect, upsert

START = "2015-01-01"
SERIES = {"brent": "BZ=F", "gold": "GC=F"}   # Yahoo front-month futures


def fetch(series: str, ticker: str, start: str) -> list[tuple]:
    df = yf.download(ticker, start=start, auto_adjust=False, progress=False, multi_level_index=False)
    rows = [(day.date(), series, float(r["Close"]))
            for day, r in df.iterrows() if not pd.isna(r["Close"]) and r["Close"] > 0]
    if rows:
        print(f"  {series} ({ticker}): {len(rows)} days ({rows[0][0]} to {rows[-1][0]})")
    else:
        print(f"  {series} ({ticker}): no data returned")
    return rows


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--since", default=START, help="first date to download (YYYY-MM-DD)")
    args = parser.parse_args()

    with connect() as conn:
        total, empty = 0, []
        for series, ticker in SERIES.items():
            rows = fetch(series, ticker, args.since)
            if not rows:
                empty.append(series)
            total += upsert(conn, "commodity_daily", ["date", "series", "close"], rows,
                            key=["date", "series"])
            time.sleep(1)
    print(f"Done: {total} daily commodity rows loaded.")
    if empty:      # fail loudly so the scheduled job is marked as failed
        raise SystemExit(f"Download problem: no data for {', '.join(empty)}.")


if __name__ == "__main__":
    main()
