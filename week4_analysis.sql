-- Week 4 analysis: oil, rupee and gold sensitivity by sector and stock, stability over time,
-- a what-if scenario calculator and a check of predicted vs actual event moves.
-- Run after sensitivity.py. Paste one query at a time into the Neon SQL Editor.

-- S1. Sector sensitivities, full period, most oil-hurt first.
--     beta_oil -0.10 = when Brent rises 10% in a week, the sector does about 1% worse.
--     beta_inr 0.30  = when the rupee weakens 1% against the dollar, the sector does 0.3% better.
SELECT unit AS sector, n_weeks,
       ROUND(beta_mkt, 2) AS beta_mkt,
       ROUND(beta_oil, 3) AS beta_oil, ROUND(t_oil, 1) AS t_oil,
       ROUND(beta_inr, 2) AS beta_inr, ROUND(t_inr, 1) AS t_inr,
       ROUND(beta_gold, 3) AS beta_gold, ROUND(t_gold, 1) AS t_gold,
       ROUND(r2, 2) AS r2
FROM sensitivity
WHERE level = 'sector' AND sample = 'full'
ORDER BY beta_oil;

-- S2. Individual stocks with a clear oil or rupee effect (|t| above 2).
SELECT s.unit AS ticker, c.company_name, s.sector,
       ROUND(s.beta_oil, 3) AS beta_oil, ROUND(s.t_oil, 1) AS t_oil,
       ROUND(s.beta_inr, 2) AS beta_inr, ROUND(s.t_inr, 1) AS t_inr
FROM sensitivity s
JOIN companies c ON c.ticker = s.unit
WHERE s.level = 'stock' AND s.sample = 'full'
  AND (ABS(s.t_oil) > 2 OR ABS(s.t_inr) > 2)
ORDER BY s.beta_oil;

-- S3. Oil producers vs refiners vs consumers: average oil sensitivity of their stocks.
SELECT c.oil_role,
       COUNT(*) AS stocks,
       ROUND(AVG(s.beta_oil), 3) AS avg_beta_oil,
       SUM(CASE WHEN s.t_oil < -2 THEN 1 ELSE 0 END) AS clearly_hurt,
       SUM(CASE WHEN s.t_oil > 2 THEN 1 ELSE 0 END) AS clearly_helped
FROM sensitivity s
JOIN companies c ON c.ticker = s.unit
WHERE s.level = 'stock' AND s.sample = 'full' AND c.oil_role IS NOT NULL
GROUP BY c.oil_role
ORDER BY avg_beta_oil;

-- S4. Has each sector's oil and rupee sensitivity changed? First two-year window vs latest.
WITH first_w AS (
    SELECT DISTINCT ON (sector) sector, week_end, beta_oil, beta_inr
    FROM sensitivity_rolling ORDER BY sector, week_end
),
last_w AS (
    SELECT DISTINCT ON (sector) sector, week_end, beta_oil, beta_inr
    FROM sensitivity_rolling ORDER BY sector, week_end DESC
)
SELECT f.sector,
       f.week_end AS first_window_end, ROUND(f.beta_oil, 3) AS oil_then, ROUND(l.beta_oil, 3) AS oil_now,
       ROUND(f.beta_inr, 2) AS rupee_then, ROUND(l.beta_inr, 2) AS rupee_now,
       l.week_end AS latest_window_end
FROM first_w f JOIN last_w l USING (sector)
ORDER BY l.beta_oil;

-- S5. What-if scenario calculator. Edit the numbers in "scenario", then run.
--     Example: Brent +20%, rupee 3% weaker (USD/INR +3%), Nifty -5%, gold +5%.
WITH scenario AS (
    SELECT 0.20 AS brent, 0.03 AS usdinr, -0.05 AS nifty, 0.05 AS gold
)
SELECT s.unit AS sector,
       ROUND(100 * (s.beta_mkt * sc.nifty + s.beta_oil * sc.brent
                    + s.beta_inr * sc.usdinr + s.beta_gold * sc.gold), 1) AS expected_move_pct,
       ROUND(100 * ((s.beta_mkt - 1) * sc.nifty + s.beta_oil * sc.brent
                    + s.beta_inr * sc.usdinr + s.beta_gold * sc.gold), 1) AS vs_nifty_pct
FROM sensitivity s CROSS JOIN scenario sc
WHERE s.level = 'sector' AND s.sample = 'full'
ORDER BY vs_nifty_pct;

-- S6. How well did the betas predict sector moves after events?
--     In-sample = events inside the fitting period. Out-of-sample = the 2026 events (fair test).
SELECT CASE WHEN out_of_sample THEN 'out-of-sample (2026)' ELSE 'in-sample (2015-2025)' END AS test,
       COUNT(*) AS event_sector_pairs,
       ROUND(CORR(predicted_abn, actual_abn)::numeric, 2) AS correlation,
       ROUND(100.0 * AVG(CASE WHEN SIGN(predicted_abn) = SIGN(actual_abn) THEN 1 ELSE 0 END), 0)
           AS direction_right_pct,
       ROUND(AVG(ABS(predicted_abn - actual_abn)), 1) AS avg_error_pct,
       ROUND(AVG(ABS(actual_abn)), 1) AS avg_actual_size_pct
FROM event_predictions
WHERE actual_abn IS NOT NULL
GROUP BY out_of_sample;

-- S7. Predicted vs actual for each 2026 event and sector.
SELECT e.name, p.sector, ROUND(p.predicted_abn, 1) AS predicted_pct, ROUND(p.actual_abn, 1) AS actual_pct
FROM event_predictions p JOIN events e USING (event_id)
WHERE p.out_of_sample
ORDER BY e.start_date, p.actual_abn;
