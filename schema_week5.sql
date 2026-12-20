-- Week 5 tables: sector risk classifier results, for two questions (targets):
--   direction  = will the sector do more than 3% worse than the Nifty over the next 4 weeks?
--   turbulence = will the sector have unusually large daily swings over the next 4 weeks?
-- This file drops and recreates the week 5 tables. risk_classifier.py refills them.
-- Run with:  python run_sql.py schema_week5.sql

DROP TABLE IF EXISTS risk_predictions;
DROP TABLE IF EXISTS risk_model_metrics;
DROP TABLE IF EXISTS risk_feature_importance;

-- One row per target, week, sector and model.
CREATE TABLE risk_predictions (
    target    TEXT NOT NULL,       -- 'direction' or 'turbulence'
    week      DATE NOT NULL,       -- Friday the prediction is made
    sector    TEXT NOT NULL,
    model     TEXT NOT NULL,
    split     TEXT NOT NULL,       -- validation (2023-2024), test (2025 on) or live (latest week)
    prob      NUMERIC,             -- risk score (a probability for the ML models)
    label     BOOLEAN,             -- what actually happened (NULL for live)
    outcome   NUMERIC,             -- direction: next-4-week return vs the Nifty, %
                                   -- turbulence: next-4-week daily volatility, %
    PRIMARY KEY (target, week, sector, model)
);

-- Accuracy of every model on the validation and test periods.
CREATE TABLE risk_model_metrics (
    target      TEXT NOT NULL,
    model       TEXT NOT NULL,
    split       TEXT NOT NULL,
    n           INTEGER,
    base_rate   NUMERIC,           -- share of sector-weeks that were high risk
    auc         NUMERIC,           -- 0.5 = random, 1.0 = perfect ranking
    pr_auc      NUMERIC,           -- compare with base_rate
    prec_top10  NUMERIC,           -- of the 10% riskiest-looking sector-weeks, share that really were
    PRIMARY KEY (target, model, split)
);

-- Which inputs the chosen model relies on most (permutation importance on the validation period).
CREATE TABLE risk_feature_importance (
    target      TEXT NOT NULL,
    feature     TEXT NOT NULL,
    importance  NUMERIC,           -- drop in validation AUC when the feature is shuffled
    PRIMARY KEY (target, feature)
);
