"""Step 2: download daily stock prices (26 stocks + Nifty 50) and the USD/INR rate, then load them.

Run:  python fetch_market.py                 (full history from 2015)
      python fetch_market.py --since 2026-12-01   (only recent days, for daily refresh)

Re-running is safe: existing dates are updated, not duplicated.
"""
import argparse
import time

import pandas as pd
import yfinance as yf

from db import connect, upsert

START = "2015-01-01"
FX_TICKER = "INR=X"   # Yahoo's USD/INR rate. The RBI reference rate can replace it later.


def clean_number(value):
    return None if pd.isna(value) else float(value)


def fetch_stock(ticker: str, start: str) -> list[tuple]:
    df = yf.download(ticker, start=start, auto_adjust=False, progress=False, multi_level_index=False)
    if df.empty:
        print(f"  {ticker}: no data returned (check the ticker on NSE)")
        return []
    rows = []
    for day, r in df.iterrows():
        rows.append((
            day.date(), ticker,
            clean_number(r.get("Open")), clean_number(r.get("High")),
            clean_number(r.get("Low")), clean_number(r.get("Close")),
            clean_number(r.get("Adj Close")),
            None if pd.isna(r.get("Volume")) else int(r.get("Volume")),
        ))
    first, last = df.index.min().date(), df.index.max().date()
    print(f"  {ticker}: {len(rows)} days ({first} to {last})")
    return rows


def fetch_fx(start: str) -> list[tuple]:
    df = yf.download(FX_TICKER, start=start, auto_adjust=False, progress=False, multi_level_index=False)
    rows = [(day.date(), float(r["Close"]), "yfinance")
            for day, r in df.iterrows() if not pd.isna(r["Close"])]
    print(f"  USD/INR: {len(rows)} days")
    return rows


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--since", default=START, help="first date to download (YYYY-MM-DD)")
    args = parser.parse_args()

    tickers = pd.read_csv("data/companies.csv")["ticker"].tolist()
    price_cols = ["date", "ticker", "open", "high", "low", "close", "adj_close", "volume"]

    with connect() as conn:
        total, empty = 0, []
        for ticker in tickers:
            rows = fetch_stock(ticker, args.since)
            if not rows:
                empty.append(ticker)
            total += upsert(conn, "stock_prices", price_cols, rows, key=["date", "ticker"])
            time.sleep(1)   # be polite to the data source
        fx = upsert(conn, "fx_daily", ["date", "usd_inr", "source"], fetch_fx(args.since),
                    key=["date"])
    print(f"Done: {total} stock-price rows and {fx} USD/INR rows loaded.")
    # Fail loudly if the source is down, so the scheduled job is marked as failed.
    if len(empty) > len(tickers) / 2 or fx == 0:
        raise SystemExit(f"Download problem: no data for {len(empty)} of {len(tickers)} tickers"
                         f"{' and no USD/INR rows' if fx == 0 else ''}.")


if __name__ == "__main__":
    main()
