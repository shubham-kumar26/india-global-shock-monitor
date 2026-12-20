-- Week 4 tables: how sensitive each stock and sector is to oil, the rupee and gold.
-- Safe to re-run. Run with:  python run_sql.py schema_week4.sql

-- One row per stock or sector and sample period: regression results on weekly returns.
-- A beta of -0.10 for oil means: when Brent rises 10% in a week, the stock tends to move
-- 1% less than its market link alone would suggest.
CREATE TABLE IF NOT EXISTS sensitivity (
    level      TEXT NOT NULL,       -- 'stock' or 'sector'
    unit       TEXT NOT NULL,       -- ticker, or sector name
    sector     TEXT,
    sample     TEXT NOT NULL,       -- 'full' (2015 to now) or 'to_2025' (used to test 2026)
    n_weeks    INTEGER,
    beta_mkt   NUMERIC,             -- sensitivity to the Nifty
    beta_oil   NUMERIC,             -- sensitivity to Brent
    t_oil      NUMERIC,             -- t-statistic (beyond about +-2 suggests a real effect)
    beta_inr   NUMERIC,             -- sensitivity to USD/INR (positive = gains when the rupee weakens)
    t_inr      NUMERIC,
    beta_gold  NUMERIC,
    t_gold     NUMERIC,
    r2         NUMERIC,             -- share of weekly moves the four factors explain
    PRIMARY KEY (level, unit, sample)
);

-- Two-year rolling sensitivities per sector, to see how they change over time.
CREATE TABLE IF NOT EXISTS sensitivity_rolling (
    sector     TEXT NOT NULL,
    week_end   DATE NOT NULL,       -- last week of the 104-week window
    beta_mkt   NUMERIC,
    beta_oil   NUMERIC,
    beta_inr   NUMERIC,
    PRIMARY KEY (sector, week_end)
);

-- For each event and sector: the move the regression predicted vs what actually happened.
CREATE TABLE IF NOT EXISTS event_predictions (
    event_id       INTEGER NOT NULL REFERENCES events (event_id),
    sector         TEXT NOT NULL,
    predicted_abn  NUMERIC,         -- predicted 20-day return vs the Nifty, %
    actual_abn     NUMERIC,         -- actual average 20-day return vs the Nifty, % (from event_returns)
    out_of_sample  BOOLEAN,         -- TRUE = event after the data the model was fitted on
    PRIMARY KEY (event_id, sector)
);
