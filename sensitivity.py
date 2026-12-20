"""Week 4: regression sensitivity. How much does each stock and sector move when oil, the rupee
or gold moves, after allowing for the overall market?

Run:  python sensitivity.py

Outputs (all fully replaced on every run):
- sensitivity          one row per stock and per sector, for the full period and for 2015-2025
- sensitivity_rolling  two-year rolling oil, rupee and market sensitivities per sector
- event_predictions    predicted vs actual 20-day sector moves after each event

Method
- Weekly returns (Friday to Friday). Brent trades while the NSE is closed, so daily returns would
  link Monday's oil move to the wrong NSE day. Weekly returns avoid that timing problem.
- Model, for every stock and for each sector's equal-weighted average:
      stock return = a + b_mkt x Nifty + b_oil x Brent + b_inr x USD/INR + b_gold x gold + error
- t-statistics use Newey-West standard errors, which allow for volatility that clusters.
- Out-of-sample test: betas fitted on 2015-2025 only predict how each sector moved in the
  20 trading days after the 2026 events. Pre-2026 events are reported separately (in-sample).
"""
import warnings

import numpy as np
import pandas as pd
import statsmodels.api as sm

from clean import despike_frame
from db import connect, upsert

warnings.filterwarnings("ignore", message="pandas only supports SQLAlchemy")

FACTORS = ["nifty", "brent", "usdinr", "gold"]
ROLL_WEEKS = 104
TRAIN_END = pd.Timestamp("2025-12-31")
NIFTY = "^NSEI"
HORIZON = 20     # trading days, same as the event study


def load(conn):
    stocks = pd.read_sql("SELECT date, ticker, COALESCE(adj_close, close) AS p FROM stock_prices", conn)
    stocks["date"] = pd.to_datetime(stocks.date)
    stocks = stocks.pivot(index="date", columns="ticker", values="p").astype(float).sort_index()
    stocks = stocks[stocks[NIFTY].notna()]
    fx = pd.read_sql("SELECT date, usd_inr AS usdinr FROM fx_daily", conn, index_col="date")
    com = pd.read_sql("SELECT date, series, close FROM commodity_daily", conn)
    com = com.pivot(index="date", columns="series", values="close")
    for df in (fx, com):
        df.index = pd.to_datetime(df.index)
    fx, _ = despike_frame(fx.astype(float).sort_index(), ["usdinr"])       # drop one-day data errors
    com, _ = despike_frame(com.astype(float).sort_index(), ["brent", "gold"])
    others = fx.join(com, how="outer").astype(float).sort_index().ffill(limit=5)
    factors = others.reindex(stocks.index, method="ffill")
    factors["nifty"] = stocks[NIFTY]
    companies = pd.read_sql("SELECT ticker, sector FROM companies", conn)
    events = pd.read_sql("SELECT event_id, name, start_date FROM events ORDER BY start_date", conn)
    actual = pd.read_sql(
        "SELECT r.event_id, c.sector, AVG(r.abn_20d) AS actual_abn FROM event_returns r "
        "JOIN companies c USING (ticker) WHERE r.ticker <> '^NSEI' AND r.abn_20d IS NOT NULL "
        "GROUP BY r.event_id, c.sector", conn)
    return stocks, factors[FACTORS], companies, events, actual


def weekly_returns(prices: pd.DataFrame) -> pd.DataFrame:
    weekly = prices.resample("W-FRI").last()
    return weekly.pct_change(fill_method=None)


def fit(y: pd.Series, X: pd.DataFrame):
    data = pd.concat([y.rename("y"), X], axis=1).dropna()
    if len(data) < 52:
        return None
    model = sm.OLS(data.y, sm.add_constant(data[FACTORS]))
    res = model.fit(cov_type="HAC", cov_kwds={"maxlags": 4})
    return res, len(data)


def result_row(level, unit, sector, sample, fitted):
    res, n = fitted
    b, t = res.params, res.tvalues
    r = lambda x: round(float(x), 4)
    return (level, unit, sector, sample, n, r(b.nifty), r(b.brent), r(t.brent), r(b.usdinr),
            r(t.usdinr), r(b.gold), r(t.gold), r(res.rsquared))


def main() -> None:
    with connect() as conn:
        stocks, factors, companies, events, actual = load(conn)
        sector_of = companies.set_index("ticker").sector
        f_wk = weekly_returns(factors)
        s_wk = weekly_returns(stocks.drop(columns=[NIFTY]))

        # Sector portfolios: equal-weighted average of the sector's stocks each week.
        sectors = sorted(s for s in sector_of.unique() if s != "Market index")
        sec_wk = pd.DataFrame({s: s_wk[[t for t in s_wk.columns if sector_of.get(t) == s]].mean(axis=1)
                               for s in sectors})

        rows, betas_train = [], {}
        for sample, end in (("full", None), ("to_2025", TRAIN_END)):
            X = f_wk if end is None else f_wk[f_wk.index <= end]
            for t in s_wk.columns:
                fitted = fit(s_wk[t], X)
                if fitted:
                    rows.append(result_row("stock", t, sector_of.get(t), sample, fitted))
            for s in sectors:
                fitted = fit(sec_wk[s], X)
                if fitted:
                    rows.append(result_row("sector", s, s, sample, fitted))
                    if sample == "to_2025":
                        betas_train[s] = fitted[0].params

        # Rolling two-year sector sensitivities (plain least squares, no t-statistics needed).
        rolling = []
        for s in sectors:
            data = pd.concat([sec_wk[s].rename("y"), f_wk], axis=1).dropna()
            Xa = np.column_stack([np.ones(len(data)), data[FACTORS].to_numpy()])
            ya = data.y.to_numpy()
            for i in range(ROLL_WEEKS, len(data) + 1, 4):        # every 4 weeks
                coef = np.linalg.lstsq(Xa[i - ROLL_WEEKS:i], ya[i - ROLL_WEEKS:i], rcond=None)[0]
                rolling.append((s, data.index[i - 1].date(), round(float(coef[1]), 4),
                                round(float(coef[2]), 4), round(float(coef[3]), 4)))

        # Predicted vs actual 20-day sector moves after each event, using betas fitted to 2025.
        preds = []
        for e in events.itertuples():
            before = factors.index[factors.index < pd.Timestamp(e.start_date)]
            if before.empty:
                continue
            i0 = factors.index.get_loc(before[-1])
            if i0 + HORIZON >= len(factors):
                continue
            move = factors.iloc[i0 + HORIZON] / factors.iloc[i0] - 1
            for s, b in betas_train.items():
                pred = ((b.nifty - 1) * move.nifty + b.brent * move.brent
                        + b.usdinr * move.usdinr + b.gold * move.gold) * 100
                act = actual[(actual.event_id == e.event_id) & (actual.sector == s)].actual_abn
                preds.append((e.event_id, s, round(float(pred), 3),
                              None if act.empty else round(float(act.iloc[0]), 3),
                              bool(pd.Timestamp(e.start_date) > TRAIN_END)))

        with conn.cursor() as cur:
            cur.execute("DELETE FROM sensitivity")
            cur.execute("DELETE FROM sensitivity_rolling")
            cur.execute("DELETE FROM event_predictions")
        conn.commit()
        upsert(conn, "sensitivity",
               ["level", "unit", "sector", "sample", "n_weeks", "beta_mkt", "beta_oil", "t_oil",
                "beta_inr", "t_inr", "beta_gold", "t_gold", "r2"], rows,
               key=["level", "unit", "sample"])
        upsert(conn, "sensitivity_rolling", ["sector", "week_end", "beta_mkt", "beta_oil", "beta_inr"],
               rolling, key=["sector", "week_end"])
        upsert(conn, "event_predictions",
               ["event_id", "sector", "predicted_abn", "actual_abn", "out_of_sample"], preds,
               key=["event_id", "sector"])

    # Summary
    res = pd.DataFrame(rows, columns=["level", "unit", "sector", "sample", "n", "b_mkt", "b_oil",
                                      "t_oil", "b_inr", "t_inr", "b_gold", "t_gold", "r2"])
    sec = res[(res.level == "sector") & (res["sample"] == "full")].sort_values("b_oil")
    print(f"Fitted {len(res)} regressions on weekly returns "
          f"({f_wk.index.min().date()} to {f_wk.index.max().date()}).\n")
    print("Sector sensitivities, full period (betas per 1% move; t beyond +-2 suggests a real effect)")
    print(f"{'sector':26}  {'market':>6}  {'oil':>6}  {'t':>5}  {'rupee':>6}  {'t':>5}  "
          f"{'gold':>6}  {'t':>5}  {'R2':>5}")
    for r in sec.itertuples():
        print(f"{r.unit:26}  {r.b_mkt:>6.2f}  {r.b_oil:>6.3f}  {r.t_oil:>5.1f}  {r.b_inr:>6.2f}  "
              f"{r.t_inr:>5.1f}  {r.b_gold:>6.3f}  {r.t_gold:>5.1f}  {r.r2:>5.2f}")

    p = pd.DataFrame(preds, columns=["event_id", "sector", "pred", "act", "oos"]).dropna()
    for oos, label in ((False, "In-sample events (2015-2025)"), (True, "Out-of-sample events (2026)")):
        q = p[p.oos == oos]
        if len(q) < 3:
            continue
        corr = q.pred.corr(q.act)
        sign = (np.sign(q.pred) == np.sign(q.act)).mean()
        print(f"\n{label}: {len(q)} event-sector pairs. Correlation of predicted and actual "
              f"moves {corr:.2f}; direction right {sign:.0%} of the time.")
    q = p[p.oos].merge(events[["event_id", "name"]], on="event_id")
    for name, g in q.groupby("name", sort=False):
        print(f"\n{name}: predicted vs actual 20-day move vs the Nifty, %")
        for r in g.sort_values("act").itertuples():
            print(f"  {r.sector:26}  predicted {r.pred:>6.1f}   actual {r.act:>6.1f}")


if __name__ == "__main__":
    main()
