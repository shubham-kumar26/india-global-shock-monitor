"""Offline tests for the India Global Shock Monitor (no database needed).

Run from the project folder:  pip install pytest  &&  pytest -q
"""
import os
import sys

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import clean                       # noqa: E402
import detect_shocks as ds         # noqa: E402
import sensitivity                 # noqa: E402


def calm_series(n=120, seed=0):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2024-01-01", periods=n)
    return pd.Series(100 * np.exp(np.cumsum(rng.normal(0, 0.005, n))), index=idx)


# ---------- clean.py ----------
def test_bad_tick_is_removed():
    p = calm_series()
    day = p.index[80]
    p.iloc[80] = p.iloc[79] * 1.15   # one-day jump up, back to normal the next day
    cleaned, days = clean.despike(p)
    assert day in days
    assert abs(cleaned.loc[day] / p.iloc[79] - 1) < 1e-9   # replaced by the previous price


def test_real_shock_is_kept():
    p = calm_series()
    p.iloc[80:] *= 1.15           # jump that stays (no reversal)
    cleaned, days = clean.despike(p)
    assert len(days) == 0
    assert cleaned.equals(p)


def test_despike_frame_only_reports_columns_with_spikes():
    df = pd.DataFrame({"a": calm_series(), "b": calm_series(seed=1)})
    df.iloc[80, 0] = df.iloc[79, 0] * 1.2
    _, removed = clean.despike_frame(df, ["a", "b", "missing"])
    assert list(removed) == ["a"]


# ---------- detect_shocks.py ----------
def test_group_episodes_merges_close_days_and_splits_far_days():
    idx = pd.bdate_range("2024-01-01", periods=60)
    days = pd.DataFrame({"score": 0.0, "is_shock": False}, index=idx)
    for i in (10, 11, 13, 40):    # 10-13 are one episode, 40 is another
        days.iloc[i, days.columns.get_loc("is_shock")] = True
    eps = ds.group_episodes(days)
    assert [len(e) for e in eps] == [3, 1]


def test_group_episodes_empty():
    idx = pd.bdate_range("2024-01-01", periods=10)
    assert ds.group_episodes(pd.DataFrame({"score": 0.0, "is_shock": False}, index=idx)) == []


def test_maxmove_flags_the_biggest_day():
    rng = np.random.default_rng(1)
    idx = pd.bdate_range("2024-01-01", periods=200)
    X = pd.DataFrame(rng.normal(0, 1, (200, 4)), index=idx, columns=list("abcd"))
    X.iloc[100, 0] = 12
    out = ds.score_days(X, contamination=0.02, method="maxmove")
    assert out.is_shock.sum() >= 1
    assert out.score.idxmax() == idx[100]
    assert out.loc[idx[100], "is_shock"]


def test_overlapping_events_uses_the_window():
    events = pd.DataFrame({"event_id": [1, 2],
                           "start_date": pd.to_datetime(["2024-03-01", "2024-09-01"])})
    hits = ds.overlapping_events(pd.Timestamp("2024-03-05"), pd.Timestamp("2024-03-07"), events)
    assert list(hits.event_id) == [1]
    far = ds.overlapping_events(pd.Timestamp("2024-06-01"), pd.Timestamp("2024-06-02"), events)
    assert far.empty


def test_evaluate_precision_and_recall():
    events = pd.DataFrame({"event_id": [1, 2],
                           "start_date": pd.to_datetime(["2024-03-01", "2024-09-01"])})
    idx = pd.bdate_range("2024-03-04", periods=2)
    matched = pd.DataFrame({"score": 1.0, "is_shock": True}, index=idx)
    idx2 = pd.bdate_range("2024-06-03", periods=1)
    unmatched = pd.DataFrame({"score": 1.0, "is_shock": True}, index=idx2)
    res = ds.evaluate([matched, unmatched], events,
                      pd.Timestamp("2024-01-01"), pd.Timestamp("2024-12-31"))
    assert res["precision"] == pytest.approx(0.5)
    assert res["recall"] == pytest.approx(0.5)


def test_build_features_has_no_missing_or_infinite_values():
    idx = pd.bdate_range("2023-01-01", periods=200)
    prices = pd.DataFrame({k: calm_series(200, seed=i).to_numpy() for i, k in enumerate(ds.LABELS)},
                          index=idx)
    feats, raw = ds.build_features(prices, mode="scaled")
    assert np.isfinite(feats.to_numpy()).all()
    assert list(feats.index) == list(raw.index)


# ---------- sensitivity.py ----------
def test_weekly_returns_uses_friday_close():
    idx = pd.bdate_range("2024-01-01", periods=15)       # three full weeks
    prices = pd.DataFrame({"x": np.arange(100.0, 115.0)}, index=idx)
    wk = sensitivity.weekly_returns(prices)
    assert len(wk) == 3 and np.isnan(wk.iloc[0, 0])
    assert wk.iloc[1, 0] == pytest.approx(109 / 104 - 1)   # Friday 12 Jan vs Friday 5 Jan
