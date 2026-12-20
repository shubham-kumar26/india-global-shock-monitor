"""Week 3, step 3: find unusual market days with an Isolation Forest, group them into episodes
and match each episode to a known event.

Run:  python detect_shocks.py                 (version 2 settings, saves results to Neon)
      python detect_shocks.py --compare       (offline test of settings, saves nothing)
      python detect_shocks.py --features raw --contamination 0.03
      python detect_shocks.py --method maxmove      (simple baseline instead of the model)

Inputs (from Neon): Nifty 50 (stock_prices), USD/INR (fx_daily), Brent and gold (commodity_daily).
Outputs: the shock_days and shock_episodes tables (fully replaced on every run), plus a summary.

How it works
1. For every NSE trading day, compute 1-day and 5-day % changes in Brent, gold, USD/INR and the Nifty.
2. Version 2 ("scaled" features): divide each change by how volatile that series was over the
   previous 60 trading days. A 3% oil move in a calm month is then unusual, while the same move
   in the middle of COVID is not. Version 1 ("raw") used the plain changes, so the COVID months
   used up most of the alert budget and quieter shocks such as Abqaiq were missed.
3. An Isolation Forest scores each day by how easy it is to separate from the rest. No labels are
   used: the model never sees the events list, so matching against it afterwards is a fair test.
4. Flagged days less than a week apart are grouped into one episode.
5. An episode matches an event if they overlap: the event window runs from 3 days before the
   event's start to 14 days after it. One long episode can cover several events.
"""
import argparse
import warnings

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

from clean import despike_frame
from db import connect

# pandas warns about psycopg connections, but reading with them works fine.
warnings.filterwarnings("ignore", message="pandas only supports SQLAlchemy")

GAP_TRADING_DAYS = 5     # flagged days closer than this belong to the same episode
VOL_WINDOW = 60          # trading days of history used to judge "normal" volatility
WINDOW_BEFORE = pd.Timedelta(days=3)    # event window: 3 days before the start...
WINDOW_AFTER = pd.Timedelta(days=14)    # ...to 14 days after it
LABELS = {"brent": "Brent", "gold": "Gold", "usdinr": "USD/INR", "nifty": "Nifty"}


def load_prices(conn) -> pd.DataFrame:
    nifty = pd.read_sql(
        "SELECT date, COALESCE(adj_close, close) AS nifty FROM stock_prices "
        "WHERE ticker = '^NSEI' ORDER BY date", conn, index_col="date")
    fx = pd.read_sql("SELECT date, usd_inr AS usdinr FROM fx_daily ORDER BY date", conn,
                     index_col="date")
    com = pd.read_sql("SELECT date, series, close FROM commodity_daily", conn)
    com = com.pivot(index="date", columns="series", values="close")
    for df in (nifty, fx, com):
        df.index = pd.to_datetime(df.index)
    # Use NSE trading days. Carry other markets' last price forward over local holidays.
    # Remove one-day data errors (spikes that fully reverse the next day) before scoring.
    fx, removed_fx = despike_frame(fx.astype(float).sort_index(), ["usdinr"])
    com, removed_com = despike_frame(com.astype(float).sort_index(), ["brent", "gold"])
    for col, days in {**removed_fx, **removed_com}.items():
        print(f"Ignored {len(days)} one-day data error(s) in {LABELS[col]}: "
              + ", ".join(str(d.date()) for d in days))
    others = fx.join(com, how="outer").astype(float).sort_index().ffill(limit=5)
    prices = nifty.astype(float).join(others.reindex(nifty.index, method="ffill"))
    missing = [s for s in LABELS if s not in prices.columns]
    if missing:
        raise SystemExit(f"Missing series: {missing}. Run fetch_daily_commodities.py first.")
    return prices[list(LABELS)]


def build_features(prices: pd.DataFrame, mode: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Returns (model features, plain % changes for the output table)."""
    logp = np.log(prices)
    raw = {}
    for s in LABELS:
        raw[f"{s}_1d"] = logp[s].diff()
        raw[f"{s}_5d"] = logp[s].diff(5)
    raw = pd.DataFrame(raw)
    if mode == "raw":
        feats = raw
    else:
        # Volatility of the previous 60 days only (shift(1)), so a shock does not hide itself.
        vol = raw.rolling(VOL_WINDOW, min_periods=40).std().shift(1)
        feats = raw / vol
    feats = feats.replace([np.inf, -np.inf], np.nan).dropna()
    return feats, raw.loc[feats.index]


def describe_driver(row: pd.Series, med: pd.Series, mad: pd.Series) -> str:
    z = (row - med) / mad
    col = z.abs().idxmax()
    series, window = col.split("_")
    direction = "up" if z[col] > 0 else "down"
    return f"{LABELS[series]} {'1-day' if window == '1d' else '5-day'} {direction}"


def score_days(X: pd.DataFrame, contamination: float, method: str = "iforest") -> pd.DataFrame:
    """iforest = Isolation Forest. maxmove = simple baseline: a day's score is its single
    biggest move (in robust standard units) across the 8 features."""
    days = pd.DataFrame(index=X.index)
    if method == "maxmove":
        med = X.median()
        mad = (X - med).abs().median() * 1.4826
        days["score"] = ((X - med) / mad).abs().max(axis=1)
        days["is_shock"] = days.score >= days.score.quantile(1 - contamination)
        return days
    model = IsolationForest(n_estimators=300, contamination=contamination, random_state=42)
    model.fit(X)
    days["score"] = -model.score_samples(X)          # higher = more unusual
    days["is_shock"] = model.predict(X) == -1
    return days


def group_episodes(days: pd.DataFrame) -> list[pd.DataFrame]:
    flagged = days[days.is_shock]
    if flagged.empty:
        return []
    positions = days.index.get_indexer(flagged.index)
    breaks = np.where(np.diff(positions) > GAP_TRADING_DAYS)[0] + 1
    return [flagged.iloc[part] for part in np.split(np.arange(len(flagged)), breaks)]


def overlapping_events(start, end, events: pd.DataFrame) -> pd.DataFrame:
    """Events whose window (start - 3 days to start + 14 days) overlaps the episode."""
    hits = events[(events.start_date - WINDOW_BEFORE <= end) &
                  (events.start_date + WINDOW_AFTER >= start)]
    return hits.assign(gap=(hits.start_date - start).abs()).sort_values("gap")


def evaluate(episodes: list[pd.DataFrame], events: pd.DataFrame, lo, hi) -> dict:
    in_range = events[(events.start_date >= lo) & (events.start_date <= hi)]
    matched_eps, found = 0, set()
    for ep in episodes:
        hits = overlapping_events(ep.index.min(), ep.index.max(), events)
        if not hits.empty:
            matched_eps += 1
            found |= set(hits.event_id)
    found &= set(in_range.event_id)
    return {"episodes": len(episodes), "matched": matched_eps, "found": found,
            "known": len(in_range), "in_range": in_range,
            "precision": matched_eps / max(len(episodes), 1),
            "recall": len(found) / max(len(in_range), 1)}


def event_percentiles(days: pd.DataFrame, events: pd.DataFrame) -> pd.Series:
    """For each event, how unusual its most unusual day was (percentile of all days, 0-100)."""
    pct = days.score.rank(pct=True) * 100
    out = {}
    for e in events.itertuples():
        w = pct[(pct.index >= e.start_date - WINDOW_BEFORE) &
                (pct.index <= e.start_date + WINDOW_AFTER)]
        out[e.event_id] = w.max() if not w.empty else np.nan
    return pd.Series(out)


def compare(prices: pd.DataFrame, events: pd.DataFrame) -> None:
    print("Offline test of detector settings (nothing is saved):\n")
    print(f"{'features':8}  {'method':8}  {'flag %':>6}  {'days':>4}  {'episodes':>8}  "
          f"{'precision':>9}  {'recall':>6}")
    configs = [("raw", "iforest"), ("scaled", "iforest"), ("scaled", "maxmove")]
    pcts = {}
    for mode, method in configs:
        X, _ = build_features(prices, mode)
        for c in (0.01, 0.02, 0.03, 0.05):
            days = score_days(X, c, method)
            r = evaluate(group_episodes(days), events, X.index.min(), X.index.max())
            print(f"{mode:8}  {method:8}  {c:>6.0%}  {int(days.is_shock.sum()):>4}  "
                  f"{r['episodes']:>8}  {r['precision']:>9.0%}  {len(r['found']):>2}/{r['known']:<3}")
        pcts[f"{mode}/{method}"] = event_percentiles(days, events)

    # Which events produced unusual days at all? 97+ means "in the top 3% of all days".
    X, raw = build_features(prices, "scaled")
    med = X.median()
    mad = (X - med).abs().median() * 1.4826
    print("\nHow unusual was each event's most unusual day? (percentile of all days, 100 = most unusual)")
    print(f"{'event':48}  {'raw/IF':>6}  {'scaled/IF':>9}  {'maxmove':>7}  biggest move in window")
    for e in events.sort_values("start_date").itertuples():
        w = X[(X.index >= e.start_date - WINDOW_BEFORE) & (X.index <= e.start_date + WINDOW_AFTER)]
        if w.empty:
            continue
        z = ((w - med) / mad)
        day, col = z.abs().stack().idxmax()
        series, window = col.split("_")
        move = np.expm1(raw.loc[day, col]) * 100
        label = f"{LABELS[series]} {window} {move:+.1f}% on {day.date()}"
        vals = [pcts[k].get(e.event_id, np.nan) for k in ("raw/iforest", "scaled/iforest", "scaled/maxmove")]
        print(f"{e.name[:48]:48}  {vals[0]:>6.0f}  {vals[1]:>9.0f}  {vals[2]:>7.0f}  {label}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--features", choices=["scaled", "raw"], default="scaled",
                        help="scaled = version 2 (default), raw = version 1")
    parser.add_argument("--contamination", type=float, default=0.03,
                        help="share of days to flag as shocks (default 0.03 = 3%%)")
    parser.add_argument("--method", choices=["iforest", "maxmove"], default="iforest",
                        help="iforest = Isolation Forest (default), maxmove = simple baseline")
    parser.add_argument("--compare", action="store_true",
                        help="test raw vs scaled at several alert levels, save nothing")
    args = parser.parse_args()

    with connect() as conn:
        prices = load_prices(conn)
        events = pd.read_sql("SELECT event_id, name, start_date FROM events", conn)
        events["start_date"] = pd.to_datetime(events.start_date)

        if args.compare:
            compare(prices, events)
            return

        X, raw = build_features(prices, args.features)
        days = score_days(X, args.contamination, args.method)
        med = X.median()
        mad = (X - med).abs().median() * 1.4826           # robust spread, ignores the shocks
        days["top_driver"] = [describe_driver(X.loc[d], med, mad) if f else None
                              for d, f in days.is_shock.items()]
        rets = np.expm1(raw[[f"{s}_1d" for s in LABELS]]) * 100
        rets.columns = [f"{s}_ret" for s in LABELS]
        days = days.join(rets)

        groups = group_episodes(days)
        episodes = []
        for i, ep in enumerate(groups, start=1):
            peak = ep.score.idxmax()
            start, end = ep.index.min(), ep.index.max()
            hits = overlapping_events(start, end, events)
            episodes.append((i, start.date(), end.date(), peak.date(), len(ep),
                             round(float(ep.score.max()), 4), ep.loc[peak, "top_driver"],
                             None if hits.empty else int(hits.iloc[0].event_id),
                             list(hits.name)))

        with conn.cursor() as cur:
            cur.execute("DELETE FROM shock_episodes")
            cur.execute("DELETE FROM shock_days")
            cur.executemany(
                "INSERT INTO shock_days (date, score, is_shock, top_driver, brent_ret, "
                "gold_ret, usdinr_ret, nifty_ret) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                [(d.date(), round(float(r.score), 4), bool(r.is_shock), r.top_driver,
                  *(round(float(r[f"{s}_ret"]), 3) for s in LABELS))
                 for d, r in days.iterrows()])
            cur.executemany(
                "INSERT INTO shock_episodes (episode_id, start_date, end_date, peak_date, "
                "shock_days, peak_score, top_driver, event_id) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)", [e[:8] for e in episodes])
        conn.commit()

    r = evaluate(groups, events, X.index.min(), X.index.max())
    print(f"Features: {args.features}, method: {args.method}. Scored {len(days)} trading days "
          f"({X.index.min().date()} to {X.index.max().date()}); flagged "
          f"{int(days.is_shock.sum())} as shocks in {len(episodes)} episodes.\n")
    print(f"{'#':>3}  {'start':10}  {'end':10}  {'days':>4}  {'driver':22}  matched event(s)")
    for e in episodes:
        print(f"{e[0]:>3}  {e[1]}  {e[2]}  {e[4]:>4}  {(e[6] or ''):22}  "
              f"{'; '.join(e[8]) or '-- no known event (check the news)'}")
    print(f"\nPrecision: {r['matched']}/{r['episodes']} episodes match a known event "
          f"({r['precision']:.0%}).")
    print(f"Recall:    {len(r['found'])}/{r['known']} known events were detected "
          f"({r['recall']:.0%}).")
    missed = r["in_range"][~r["in_range"].event_id.isin(r["found"])]
    if not missed.empty:
        print("Missed events: " + "; ".join(missed.sort_values("start_date").name))


if __name__ == "__main__":
    main()
