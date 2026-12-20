-- Week 3 tables: daily commodity prices, shock detector output and event-study results.
-- Safe to re-run. Run with:  python run_sql.py schema_week3.sql

-- Daily Brent and gold futures (yfinance), used by the shock detector.
CREATE TABLE IF NOT EXISTS commodity_daily (
    date    DATE NOT NULL,
    series  TEXT NOT NULL,          -- 'brent' or 'gold'
    close   NUMERIC NOT NULL,
    PRIMARY KEY (date, series)
);

-- One row per NSE trading day: the Isolation Forest score and whether the day was flagged.
CREATE TABLE IF NOT EXISTS shock_days (
    date         DATE PRIMARY KEY,
    score        NUMERIC NOT NULL,  -- higher = more unusual
    is_shock     BOOLEAN NOT NULL,
    top_driver   TEXT,              -- the feature furthest from normal that day
    brent_ret    NUMERIC,           -- 1-day % changes, for reading the output
    gold_ret     NUMERIC,
    usdinr_ret   NUMERIC,
    nifty_ret    NUMERIC
);

-- Flagged days grouped into episodes, each matched to a known event where possible.
CREATE TABLE IF NOT EXISTS shock_episodes (
    episode_id   INTEGER PRIMARY KEY,
    start_date   DATE NOT NULL,
    end_date     DATE NOT NULL,
    peak_date    DATE NOT NULL,
    shock_days   INTEGER NOT NULL,
    peak_score   NUMERIC NOT NULL,
    top_driver   TEXT,
    event_id     INTEGER REFERENCES events (event_id)
);

-- One row per event and stock: returns after the event, compared with the Nifty.
CREATE TABLE IF NOT EXISTS event_returns (
    event_id       INTEGER NOT NULL REFERENCES events (event_id),
    ticker         TEXT NOT NULL REFERENCES companies (ticker),
    base_date      DATE NOT NULL,   -- last trading day before the event
    ret_5d         NUMERIC,         -- % change after 5, 20 and 60 trading days
    ret_20d        NUMERIC,
    ret_60d        NUMERIC,
    abn_5d         NUMERIC,         -- same, minus the Nifty's change (market-adjusted)
    abn_20d        NUMERIC,
    abn_60d        NUMERIC,
    max_drawdown   NUMERIC,         -- worst % fall below the base price within 60 days
    recovery_days  INTEGER,         -- trading days to get back to the base price (0 = never fell)
    recovered      BOOLEAN,         -- FALSE = still below the base price at the end of the data or 250 days
    days_available INTEGER,         -- trading days of data after the event
    PRIMARY KEY (event_id, ticker)
);

-- Event names must be unique so load_events.py can re-run without duplicates.
CREATE UNIQUE INDEX IF NOT EXISTS idx_events_name ON events (name);
