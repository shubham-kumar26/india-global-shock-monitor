-- Week 5 analysis: sector risk classifier, for both targets (direction and turbulence).
-- Run after risk_classifier.py. Paste one query at a time into the Neon SQL Editor.

-- R1. Every model on validation (used to choose) and test (the fair score), for both targets.
--     AUC 0.5 = random. A model is only useful if it beats the baselines on the test period.
SELECT target, model, split, n, ROUND(100 * base_rate, 0) AS base_rate_pct,
       ROUND(auc, 2) AS auc, ROUND(pr_auc, 2) AS pr_auc,
       ROUND(100 * prec_top10, 0) AS top10_precision_pct
FROM risk_model_metrics
ORDER BY target, split DESC, auc DESC;

-- R2. Current risk rankings (latest week), both targets side by side.
SELECT d.sector,
       ROUND(100 * t.prob, 0) AS turbulence_risk_pct,
       ROUND(100 * d.prob, 0) AS direction_risk_pct
FROM risk_predictions d
JOIN risk_predictions t ON t.sector = d.sector AND t.week = d.week
     AND t.target = 'turbulence' AND t.split = 'live'
WHERE d.target = 'direction' AND d.split = 'live'
ORDER BY t.prob DESC;

-- R3. Is the turbulence score honest? Test-period sector-weeks in five bands by predicted risk:
--     the actual turbulent share should rise from band 1 to band 5.
WITH chosen AS (SELECT model FROM risk_predictions
                WHERE target = 'turbulence' AND split = 'live' LIMIT 1),
t AS (
    SELECT p.*, NTILE(5) OVER (ORDER BY p.prob) AS band
    FROM risk_predictions p JOIN chosen c ON p.model = c.model
    WHERE p.target = 'turbulence' AND p.split = 'test'
)
SELECT band, COUNT(*) AS sector_weeks,
       ROUND(100 * AVG(prob), 0) AS avg_predicted_pct,
       ROUND(100.0 * AVG(CASE WHEN label THEN 1 ELSE 0 END), 0) AS actual_turbulent_pct,
       ROUND(AVG(outcome), 2) AS avg_next_4wk_daily_vol_pct
FROM t
GROUP BY band
ORDER BY band;

-- R4. Inputs each chosen model relies on most.
SELECT target, feature, ROUND(importance, 4) AS auc_drop_when_shuffled
FROM risk_feature_importance
WHERE importance > 0
ORDER BY target, importance DESC;

-- R5. Turbulence by sector on the test period: how often each sector was turbulent,
--     and how often it really was in the weeks the model rated riskiest for it.
WITH chosen AS (SELECT model FROM risk_predictions
                WHERE target = 'turbulence' AND split = 'live' LIMIT 1)
SELECT p.sector, COUNT(*) AS weeks,
       ROUND(100.0 * AVG(CASE WHEN p.label THEN 1 ELSE 0 END), 0) AS actual_turbulent_pct,
       ROUND(100 * AVG(p.prob), 0) AS avg_predicted_pct,
       ROUND(100.0 * AVG(CASE WHEN p.label THEN 1 ELSE 0 END) FILTER (
             WHERE p.prob >= (SELECT PERCENTILE_CONT(0.8) WITHIN GROUP (ORDER BY q.prob)
                              FROM risk_predictions q
                              WHERE q.target = 'turbulence' AND q.model = p.model
                                AND q.split = 'test' AND q.sector = p.sector)), 0)
           AS turbulent_pct_in_its_top20_weeks
FROM risk_predictions p JOIN chosen c ON p.model = c.model
WHERE p.target = 'turbulence' AND p.split = 'test'
GROUP BY p.sector, p.model
ORDER BY actual_turbulent_pct DESC;
