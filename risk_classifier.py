"""Week 5: sector risk classifier. Each Friday, for each of the 10 sectors, it answers two questions
(targets) about the next 4 weeks:
  direction  = will the sector do more than 3% worse than the Nifty?
  turbulence = will the sector have unusually large daily swings (top 25% of its own 2017-2022
               history)? Volatility tends to persist, so this is usually more predictable.

Run:  python risk_classifier.py

Why weekly sector rows instead of events: 26 events x 10 sectors is far too few rows to train a
model. Every sector-week since 2017 gives about 5,000 rows, and shocks are part of that data.

Inputs known at the time of each prediction (no look-ahead)
- Recent moves: Brent, USD/INR, gold and the Nifty over 1 and 4 weeks, and how unusual the
  4-week Brent and rupee moves were compared with the previous year.
- Market stress: Nifty volatility over the last 12 weeks.
- Sector state: the sector's return vs the Nifty over 4 and 12 weeks, and its volatility.
- Sector exposures: oil, rupee, gold and market betas from the previous 104 weeks only, and the
  "exposure hit" (betas x recent factor moves).
- Which sector it is.

Honest testing
- Time split: train 2017-2022, validation 2023-2024 (to choose a model), test 2025 onwards
  (touched once). The 4 weeks before each split are dropped, because their labels overlap the next period.
- Baselines the models must beat. Direction: each sector's historical high-risk rate, and an
  exposure rule (rank by the "exposure hit" alone, the week 4 logic). Turbulence: the sector's
  historical rate, and a persistence rule (recent volatility, i.e. "stormy now = stormy next").

Outputs: risk_predictions, risk_model_metrics and risk_feature_importance (all replaced each run),
plus a summary and the current week's risk ranking.
"""
import warnings

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from db import connect, upsert
from sensitivity import FACTORS, NIFTY, load, weekly_returns

warnings.filterwarnings("ignore", message="pandas only supports SQLAlchemy")

HORIZON_WEEKS = 4
THRESHOLD = -0.03          # high risk = more than 3% worse than the Nifty over the next 4 weeks
BETA_WEEKS = 104
VAL_START, TEST_START = pd.Timestamp("2023-01-01"), pd.Timestamp("2025-01-01")
NUMERIC = ["brent_1w", "brent_4w", "brent_z", "inr_1w", "inr_4w", "inr_z", "gold_4w",
           "nifty_1w", "nifty_4w", "nifty_vol_12w", "sec_rel_4w", "sec_rel_12w", "sec_vol_12w",
           "beta_mkt", "beta_oil", "beta_inr", "beta_gold", "exposure_hit"]
VOL_FEATURES = ["sec_vol_20d", "nifty_vol_20d"]     # daily volatility over the last 20 trading days
TURBULENCE_PCTL = 0.75


def rolling_betas(y: pd.Series, X: pd.DataFrame) -> pd.DataFrame:
    """Betas from the previous BETA_WEEKS weeks only, for each week."""
    data = pd.concat([y.rename("y"), X], axis=1).dropna()
    Xa = np.column_stack([np.ones(len(data)), data[FACTORS].to_numpy()])
    ya = data.y.to_numpy()
    out = {}
    for i in range(BETA_WEEKS, len(data) + 1):
        coef = np.linalg.lstsq(Xa[i - BETA_WEEKS:i], ya[i - BETA_WEEKS:i], rcond=None)[0]
        out[data.index[i - 1]] = coef[1:]
    return pd.DataFrame.from_dict(out, orient="index",
                                  columns=["beta_mkt", "beta_oil", "beta_inr", "beta_gold"])


def build_dataset(stocks, factors, companies) -> pd.DataFrame:
    f_wk = weekly_returns(factors)
    s_wk = weekly_returns(stocks.drop(columns=[NIFTY]))
    sector_of = companies.set_index("ticker").sector
    sectors = sorted(s for s in sector_of.unique() if s != "Market index")

    daily = stocks.pct_change(fill_method=None)
    nifty_vol = daily[NIFTY].rolling(20, min_periods=15).std()

    f_lvl = factors.resample("W-FRI").last()
    common = pd.DataFrame(index=f_wk.index)
    for name, col in (("brent", "brent"), ("inr", "usdinr"), ("gold", "gold"), ("nifty", "nifty")):
        common[f"{name}_1w"] = f_wk[col]
        common[f"{name}_4w"] = f_lvl[col].pct_change(4, fill_method=None)
    for name in ("brent", "inr"):
        # 4-week move in units of a typical 4-week move over the previous year
        common[f"{name}_z"] = common[f"{name}_4w"] / (common[f"{name}_1w"].rolling(52).std().shift(1) * 2)
    common["nifty_vol_12w"] = common.nifty_1w.rolling(12).std()
    common["nifty_vol_20d"] = nifty_vol.resample("W-FRI").last()
    nifty_fwd = f_lvl.nifty.shift(-HORIZON_WEEKS) / f_lvl.nifty - 1

    frames = []
    for s in sectors:
        ret = s_wk[[t for t in s_wk.columns if sector_of.get(t) == s]].mean(axis=1)
        level = (1 + ret.fillna(0)).cumprod().where(ret.notna().cumsum() > 0)
        df = common.copy()
        df["sector"] = s
        df["sec_rel_4w"] = level.pct_change(4, fill_method=None) - common.nifty_4w
        df["sec_rel_12w"] = level.pct_change(12, fill_method=None) - f_lvl.nifty.pct_change(12, fill_method=None)
        df["sec_vol_12w"] = ret.rolling(12).std()
        df = df.join(rolling_betas(ret, f_wk))
        df["exposure_hit"] = ((df.beta_mkt - 1) * df.nifty_4w + df.beta_oil * df.brent_4w
                              + df.beta_inr * df.inr_4w + df.beta_gold * df.gold_4w)
        df["fwd_rel"] = (level.shift(-HORIZON_WEEKS) / level - 1) - nifty_fwd
        members = [t for t in daily.columns if sector_of.get(t) == s]
        d_ret = daily[members].mean(axis=1)
        roll = d_ret.rolling(20, min_periods=15).std()
        df["sec_vol_20d"] = roll.resample("W-FRI").last()
        df["fwd_vol"] = roll.shift(-20).resample("W-FRI").last()     # next 20 trading days
        frames.append(df)
    data = pd.concat(frames).rename_axis("week").reset_index()
    data = data.replace([np.inf, -np.inf], np.nan).dropna(subset=NUMERIC + VOL_FEATURES)
    return data


def models(numeric):
    pre = ColumnTransformer([("num", StandardScaler(), numeric),
                             ("sec", OneHotEncoder(handle_unknown="ignore"), ["sector"])])
    tree_pre = ColumnTransformer([("num", "passthrough", numeric),
                                  ("sec", OneHotEncoder(handle_unknown="ignore"), ["sector"])])
    return {
        "logistic": Pipeline([("pre", pre), ("m", LogisticRegression(C=0.5, max_iter=2000))]),
        "random_forest": Pipeline([("pre", tree_pre), ("m", RandomForestClassifier(
            n_estimators=400, min_samples_leaf=25, max_features="sqrt",
            class_weight="balanced_subsample", random_state=42, n_jobs=-1))]),
        "gradient_boosting": Pipeline([("pre", tree_pre), ("m", HistGradientBoostingClassifier(
            max_depth=3, learning_rate=0.05, max_iter=300, l2_regularization=1.0,
            random_state=42))]),
    }


def metrics(y, score) -> dict:
    y = np.asarray(y, dtype=bool)
    k = max(int(len(y) * 0.10), 1)
    top = np.argsort(-np.asarray(score))[:k]
    return {"n": len(y), "base_rate": y.mean(), "auc": roc_auc_score(y, score),
            "pr_auc": average_precision_score(y, score), "prec_top10": y[top].mean()}


def run_target(target: str, data: pd.DataFrame, events: pd.DataFrame):
    gap = pd.Timedelta(weeks=HORIZON_WEEKS)
    data = data.copy()
    is_train = data.week < VAL_START - gap
    if target == "direction":
        numeric = NUMERIC
        data["outcome"] = data.fwd_rel * 100
        data["label"] = np.where(data.fwd_rel.notna(), data.fwd_rel < THRESHOLD, np.nan)
    else:
        numeric = NUMERIC + VOL_FEATURES
        data["outcome"] = data.fwd_vol * 100
        # "Unusually turbulent" = above the sector's own 75th percentile in the training years only.
        cut = data[is_train].groupby("sector").fwd_vol.quantile(TURBULENCE_PCTL)
        data["label"] = np.where(data.fwd_vol.notna(), data.fwd_vol > data.sector.map(cut), np.nan)
        data["vol_ratio"] = data.sec_vol_20d / data.sector.map(cut)

    labelled = data[data.label.notna()].copy()
    labelled["label"] = labelled.label.astype(bool)
    train = labelled[labelled.week < VAL_START - gap]
    val = labelled[(labelled.week >= VAL_START) & (labelled.week < TEST_START - gap)]
    test = labelled[labelled.week >= TEST_START]
    live = data[data.week == data.week.max()]
    cols = numeric + ["sector"]

    scores, metric_rows, pred_rows = {}, [], []
    base = train.groupby("sector").label.mean()
    for split, part in (("validation", val), ("test", test)):
        scores[("sector_base_rate", split)] = part.sector.map(base).fillna(train.label.mean()).to_numpy()
        if target == "direction":
            scores[("exposure_rule", split)] = -part.exposure_hit.to_numpy()
        else:
            scores[("persistence_rule", split)] = part.vol_ratio.to_numpy()
    fitted = {}
    for name, model in models(numeric).items():
        model.fit(train[cols], train.label)
        fitted[name] = model
        for split, part in (("validation", val), ("test", test)):
            scores[(name, split)] = model.predict_proba(part[cols])[:, 1]

    for (name, split), sc in scores.items():
        part = val if split == "validation" else test
        m = metrics(part.label, sc)
        metric_rows.append((target, name, split, m["n"], round(m["base_rate"], 4), round(m["auc"], 4),
                            round(m["pr_auc"], 4), round(m["prec_top10"], 4)))
        pred_rows += [(target, w.date(), s, name, split, round(float(p), 5), bool(l), round(float(o), 3))
                      for w, s, p, l, o in zip(part.week, part.sector, sc, part.label, part.outcome)]

    # Choose the ML model on validation AUC only, then refit it on everything for the live ranking.
    ml = [r for r in metric_rows if r[2] == "validation" and r[1] in fitted]
    best = max(ml, key=lambda r: r[5])[1]
    imp = permutation_importance(fitted[best], val[cols], val.label, scoring="roc_auc",
                                 n_repeats=5, random_state=42)
    importance = sorted(zip(cols, imp.importances_mean), key=lambda x: -x[1])
    final = models(numeric)[best].fit(labelled[cols], labelled.label)
    live_prob = final.predict_proba(live[cols])[:, 1]
    pred_rows += [(target, w.date(), s, best, "live", round(float(p), 5), None, None)
                  for w, s, p in zip(live.week, live.sector, live_prob)]
    if target == "turbulence":
        # The persistence rule matched the ML models on test, so the dashboard shows it too.
        pred_rows += [(target, w.date(), s, "persistence_rule", "live", round(float(r), 5), None,
                       round(float(v) * 100, 3))
                      for w, s, r, v in zip(live.week, live.sector, live.vol_ratio, live.sec_vol_20d)]

    # Summary
    question = ("more than 3% worse than the Nifty over the next 4 weeks" if target == "direction"
                else "daily swings in the top 25% of the sector's own 2017-2022 history, next 4 weeks")
    print(f"\n{'=' * 90}\nTARGET: {target.upper()}  (high risk = {question})")
    print(f"{len(labelled)} labelled sector-weeks. Train {len(train)}, validation {len(val)}, test {len(test)}.\n")
    print(f"{'model':18}  {'split':10}  {'base rate':>9}  {'AUC':>5}  {'PR-AUC':>6}  {'top-10% precision':>17}")
    for r in sorted(metric_rows, key=lambda r: (r[2] != "validation", -r[5])):
        print(f"{r[1]:18}  {r[2]:10}  {r[4]:>9.0%}  {r[5]:>5.2f}  {r[6]:>6.2f}  {r[7]:>17.0%}")
    print(f"\nChosen on validation AUC: {best}. Most important inputs (drop in validation AUC when shuffled):")
    for f, v in importance[:8]:
        print(f"  {f:16} {v:+.4f}")

    unit = "vs the Nifty" if target == "direction" else "daily volatility"
    test_best = test.assign(prob=scores[(best, "test")])
    for e in events[pd.to_datetime(events.start_date) >= TEST_START].itertuples():
        wk = test_best[test_best.week >= pd.Timestamp(e.start_date)].week.min()
        if pd.isna(wk):
            continue
        g = test_best[test_best.week == wk].sort_values("prob", ascending=False)
        print(f"\n{e.name} (week of {wk.date()}): {best} risk vs actual next-4-week {unit}")
        for r in g.itertuples():
            flag = "  <- high risk" if r.label else ""
            print(f"  {r.sector:26}  risk {r.prob:>4.0%}   actual {r.outcome:>6.2f}%{flag}")

    print(f"\nCurrent {target} risk ranking (week of {live.week.max().date()}, {best} refitted on all data):")
    for s, p in sorted(zip(live.sector, live_prob), key=lambda x: -x[1]):
        print(f"  {s:26}  {p:>4.0%}")

    return metric_rows, pred_rows, [(target, f, round(float(v), 5)) for f, v in importance]


def main() -> None:
    with connect() as conn:
        stocks, factors, companies, events, _ = load(conn)
        data = build_dataset(stocks, factors, companies)
        metric_rows, pred_rows, imp_rows = [], [], []
        for target in ("direction", "turbulence"):
            m, p, i = run_target(target, data, events)
            metric_rows += m
            pred_rows += p
            imp_rows += i

        with conn.cursor() as cur:
            for t in ("risk_predictions", "risk_model_metrics", "risk_feature_importance"):
                cur.execute(f"DELETE FROM {t}")
        conn.commit()
        upsert(conn, "risk_predictions",
               ["target", "week", "sector", "model", "split", "prob", "label", "outcome"],
               pred_rows, key=["target", "week", "sector", "model"])
        upsert(conn, "risk_model_metrics",
               ["target", "model", "split", "n", "base_rate", "auc", "pr_auc", "prec_top10"],
               metric_rows, key=["target", "model", "split"])
        upsert(conn, "risk_feature_importance", ["target", "feature", "importance"],
               imp_rows, key=["target", "feature"])
    print("\nSaved results for both targets.")


if __name__ == "__main__":
    main()
