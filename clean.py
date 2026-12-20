"""Remove one-day price errors ("spikes") from daily market series before analysis.

A day is treated as a data error when:
  1. its move is unusually large for that series: more than 5 times the typical daily move
     over the previous 60 days (median absolute move), and
  2. the next day reverses at least 70% of it, in the opposite direction.

Real shocks rarely reverse almost completely the next day (Abqaiq: Brent +14.6%, then about -6%,
so it is kept). A bad tick from the data source usually does (USD/INR jumps, then comes straight back).
The flagged price is replaced by the previous day's price. The database itself is not changed.
"""
import numpy as np
import pandas as pd

SIZE_MULTIPLE = 5.0
REVERSAL_SHARE = 0.7
WINDOW = 60


def spike_days(prices: pd.Series) -> pd.Index:
    p = prices.dropna().astype(float)
    r = np.log(p).diff()
    typical = r.abs().rolling(WINDOW, min_periods=20).median().shift(1)
    nxt = r.shift(-1)
    is_spike = ((r.abs() > SIZE_MULTIPLE * typical)
                & (np.sign(nxt) == -np.sign(r))
                & (nxt.abs() >= REVERSAL_SHARE * r.abs()))
    return p.index[is_spike.fillna(False).to_numpy()]


def despike(prices: pd.Series) -> tuple[pd.Series, pd.Index]:
    """Returns the cleaned series and the dates that were replaced."""
    days = spike_days(prices)
    cleaned = prices.copy()
    cleaned.loc[days] = np.nan
    return cleaned.ffill(), days


def despike_frame(df: pd.DataFrame, columns) -> tuple[pd.DataFrame, dict]:
    out, removed = df.copy(), {}
    for col in columns:
        if col in out.columns:
            out[col], days = despike(out[col])
            if len(days):
                removed[col] = days
    return out, removed
