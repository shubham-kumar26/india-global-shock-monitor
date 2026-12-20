"""Week 3, step 4: event study. For every event and every stock, measure how the price moved
after the event, compared with the Nifty, and how long it took to recover.

Run:  python event_study.py

Output: the event_returns table (one row per event and stock), plus a short summary.

Definitions
- Base price: the stock's close on the last trading day before the event started.
- Return after N days: % change from the base price after 5, 20 and 60 trading days.
- Abnormal return: the stock's return minus the Nifty's return over the same days. A negative
  number means the stock did worse than the market, so the event hit it harder than average.
- Max drawdown: the worst % fall below the base price before the stock recovered (or within
  250 trading days if it never did), so a later, unrelated crash is not blamed on the event.
- Recovery days: trading days until the stock closed back at or above the base price after
  falling below it (0 = never fell below it). If that has not happened within 250 trading days
  or by the end of the data, recovered is FALSE.
"""
import warnings

import numpy as np
import pandas as pd

from db import connect, upsert

# pandas warns about psycopg connections, but reading with them works fine.
warnings.filterwarnings("ignore", message="pandas only supports SQLAlchemy")

HORIZONS = (5, 20, 60)
RECOVERY_CAP = 250
NIFTY = "^NSEI"


def pct(x):
    return None if x is None or pd.isna(x) else round(float(x) * 100, 3)


def study(prices: pd.DataFrame, event_id: int, start) -> list[tuple]:
    before = prices.index[prices.index < start]
    if before.empty:
        return []
    base_date = before[-1]
    i0 = prices.index.get_loc(base_date)
    n_after = len(prices) - 1 - i0
    nifty = prices[NIFTY].to_numpy()

    def ret(series, h):
        if i0 + h >= len(series) or np.isnan(series[i0]) or np.isnan(series[i0 + h]):
            return None
        return series[i0 + h] / series[i0] - 1

    rows = []
    for ticker in prices.columns:
        p = prices[ticker].to_numpy()
        if np.isnan(p[i0]):
            continue                       # not listed yet on the base date
        rets = [ret(p, h) for h in HORIZONS]
        nrets = [ret(nifty, h) for h in HORIZONS]
        abns = [None if r is None or n is None else r - n for r, n in zip(rets, nrets)]

        after = p[i0 + 1: i0 + 1 + RECOVERY_CAP]
        below = np.where(after < p[i0])[0]
        if below.size == 0:
            recovery, recovered = (0, True) if after.size else (None, None)
        else:
            back = np.where(after[below[0]:] >= p[i0])[0]
            if back.size:
                recovery, recovered = int(below[0] + back[0] + 1), True
            else:
                recovery, recovered = None, False

        # Worst fall before recovering (or within 250 days if it never recovered), so a later,
        # unrelated crash is not blamed on this event.
        dd_days = recovery if recovered and recovery else RECOVERY_CAP
        window = after[:dd_days] / p[i0] - 1
        window = window[~np.isnan(window)]
        drawdown = min(window.min(), 0.0) if window.size else None

        rows.append((event_id, ticker, base_date.date(), *map(pct, rets), *map(pct, abns),
                     pct(drawdown), recovery, recovered, int(n_after)))
    return rows


def main() -> None:
    with connect() as conn:
        prices = pd.read_sql(
            "SELECT date, ticker, COALESCE(adj_close, close) AS price FROM stock_prices",
            conn)
        events = pd.read_sql("SELECT event_id, name, start_date FROM events ORDER BY start_date",
                             conn)
        prices["date"] = pd.to_datetime(prices.date)
        prices = prices.pivot(index="date", columns="ticker", values="price").astype(float)
        prices = prices[prices[NIFTY].notna()].sort_index()     # NSE trading days only

        rows = []
        for e in events.itertuples():
            rows += study(prices, e.event_id, pd.Timestamp(e.start_date))

        cols = ["event_id", "ticker", "base_date", "ret_5d", "ret_20d", "ret_60d",
                "abn_5d", "abn_20d", "abn_60d", "max_drawdown", "recovery_days",
                "recovered", "days_available"]
        n = upsert(conn, "event_returns", cols, rows, key=["event_id", "ticker"])

    df = pd.DataFrame(rows, columns=cols)
    print(f"Loaded {n} event-stock rows for {df.event_id.nunique()} events.\n")
    names = events.set_index("event_id").name
    nifty = df[df.ticker == NIFTY].set_index("event_id")
    print(f"{'event':48}  {'Nifty 20d %':>11}  {'drawdown %':>10}  {'recovery days':>13}")
    for eid, r in nifty.iterrows():
        rec = "not yet" if r.recovered is False else ("" if r.recovery_days is None
                                                       else int(r.recovery_days))
        r20 = "" if r.ret_20d is None or pd.isna(r.ret_20d) else f"{r.ret_20d:.1f}"
        print(f"{names[eid][:48]:48}  {r20:>11}  {r.max_drawdown:>10.1f}  {rec!s:>13}")


if __name__ == "__main__":
    main()
