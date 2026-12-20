-- Week 3 analysis: shock detector quality, event impacts, sector winners and losers, recovery.
-- Run after detect_shocks.py and event_study.py. Paste one query at a time into the Neon SQL Editor,
-- or run the whole file with:  python run_sql.py week3_analysis.sql

-- A1. Every shock episode the detector found, with the event it matched (if any).
SELECT s.episode_id, s.start_date, s.end_date, s.shock_days, s.peak_date,
       ROUND(s.peak_score, 3) AS peak_score, s.top_driver,
       COALESCE(e.name, '-- no known event') AS matched_event
FROM shock_episodes s
LEFT JOIN events e USING (event_id)
ORDER BY s.start_date;

-- A2. Detector quality.
--     precision = share of episodes that match a known event (how many alerts were real)
--     recall    = share of known events in the data range that the detector caught
WITH rng AS (SELECT MIN(date) AS lo, MAX(date) AS hi FROM shock_days),
in_range AS (SELECT e.event_id FROM events e, rng WHERE e.start_date BETWEEN rng.lo AND rng.hi)
SELECT
    (SELECT COUNT(*) FROM shock_episodes) AS episodes,
    (SELECT COUNT(*) FROM shock_episodes WHERE event_id IS NOT NULL) AS matched_episodes,
    ROUND(100.0 * (SELECT COUNT(*) FROM shock_episodes WHERE event_id IS NOT NULL)
          / NULLIF((SELECT COUNT(*) FROM shock_episodes), 0), 1) AS precision_pct,
    (SELECT COUNT(*) FROM in_range) AS known_events,
    (SELECT COUNT(DISTINCT event_id) FROM shock_episodes
      WHERE event_id IN (SELECT event_id FROM in_range)) AS events_detected,
    ROUND(100.0 * (SELECT COUNT(DISTINCT event_id) FROM shock_episodes
                    WHERE event_id IN (SELECT event_id FROM in_range))
          / NULLIF((SELECT COUNT(*) FROM in_range), 0), 1) AS recall_pct;

-- A3. Known events the detector missed (quiet events, or ones markets had priced in).
SELECT e.name, e.start_date, e.type
FROM events e
WHERE e.start_date BETWEEN (SELECT MIN(date) FROM shock_days) AND (SELECT MAX(date) FROM shock_days)
  AND e.event_id NOT IN (SELECT event_id FROM shock_episodes WHERE event_id IS NOT NULL)
ORDER BY e.start_date;

-- A4. The 15 most unusual single days, with what moved.
SELECT date, ROUND(score, 3) AS score, top_driver,
       ROUND(brent_ret, 1) AS brent_pct, ROUND(gold_ret, 1) AS gold_pct,
       ROUND(usdinr_ret, 2) AS usdinr_pct, ROUND(nifty_ret, 1) AS nifty_pct
FROM shock_days
ORDER BY score DESC
LIMIT 15;

-- B1. Each event's first-month impact on Brent, the rupee and the Nifty.
--     Brent and USD/INR: last close before the event vs about 4 weeks later.
SELECT e.name, e.start_date, e.type,
       ROUND(100 * (b1.close / b0.close - 1), 1) AS brent_4wk_pct,
       ROUND(100 * (f1.usd_inr / f0.usd_inr - 1), 2) AS usdinr_4wk_pct,
       n.ret_20d AS nifty_20d_pct,
       n.max_drawdown AS nifty_drawdown_pct
FROM events e
LEFT JOIN LATERAL (SELECT close FROM commodity_daily WHERE series = 'brent' AND date < e.start_date
                   ORDER BY date DESC LIMIT 1) b0 ON TRUE
LEFT JOIN LATERAL (SELECT close FROM commodity_daily WHERE series = 'brent'
                   AND date <= e.start_date + 28 ORDER BY date DESC LIMIT 1) b1 ON TRUE
LEFT JOIN LATERAL (SELECT usd_inr FROM fx_daily WHERE date < e.start_date
                   ORDER BY date DESC LIMIT 1) f0 ON TRUE
LEFT JOIN LATERAL (SELECT usd_inr FROM fx_daily WHERE date <= e.start_date + 28
                   ORDER BY date DESC LIMIT 1) f1 ON TRUE
LEFT JOIN event_returns n ON n.event_id = e.event_id AND n.ticker = '^NSEI'
ORDER BY e.start_date;

-- B2. For each event, the two hardest-hit and two best-performing sectors
--     (average 20-day abnormal return of the sector's stocks vs the Nifty).
WITH sector_move AS (
    SELECT r.event_id, c.sector, ROUND(AVG(r.abn_20d), 1) AS avg_abn_20d, COUNT(*) AS stocks
    FROM event_returns r JOIN companies c USING (ticker)
    WHERE r.ticker <> '^NSEI' AND r.abn_20d IS NOT NULL
    GROUP BY r.event_id, c.sector
),
ranked AS (
    SELECT *, ROW_NUMBER() OVER (PARTITION BY event_id ORDER BY avg_abn_20d) AS worst_rank,
              ROW_NUMBER() OVER (PARTITION BY event_id ORDER BY avg_abn_20d DESC) AS best_rank
    FROM sector_move
)
SELECT e.name, e.start_date,
       CASE WHEN worst_rank <= 2 THEN 'hit hardest' ELSE 'did best' END AS side,
       sector, avg_abn_20d, stocks
FROM ranked JOIN events e USING (event_id)
WHERE worst_rank <= 2 OR best_rank <= 2
ORDER BY e.start_date, side DESC, avg_abn_20d;

-- B3. Which sectors suffer in which kind of shock? Average 20-day abnormal return
--     by event type and sector, with how often the sector underperformed the Nifty.
SELECT e.type, c.sector,
       ROUND(AVG(r.abn_20d), 1) AS avg_abn_20d,
       ROUND(100.0 * AVG(CASE WHEN r.abn_20d < 0 THEN 1 ELSE 0 END), 0) AS pct_underperformed,
       COUNT(DISTINCT r.event_id) AS events
FROM event_returns r
JOIN companies c USING (ticker)
JOIN events e USING (event_id)
WHERE r.ticker <> '^NSEI' AND r.abn_20d IS NOT NULL
GROUP BY e.type, c.sector
ORDER BY e.type, avg_abn_20d;

-- B4. Oil producers vs refiners vs oil consumers in oil-related shocks (wars, supply cuts,
--     sanctions and shipping). Expectation: producers gain, consumers lose.
SELECT c.oil_role,
       ROUND(AVG(r.abn_5d), 1) AS avg_abn_5d,
       ROUND(AVG(r.abn_20d), 1) AS avg_abn_20d,
       ROUND(AVG(r.abn_60d), 1) AS avg_abn_60d,
       ROUND(100.0 * AVG(CASE WHEN r.abn_20d < 0 THEN 1 ELSE 0 END), 0) AS pct_underperformed,
       COUNT(*) AS event_stock_pairs
FROM event_returns r
JOIN companies c USING (ticker)
JOIN events e USING (event_id)
WHERE c.oil_role IS NOT NULL
  AND e.type IN ('war', 'supply_cut', 'sanctions', 'shipping')
GROUP BY c.oil_role
ORDER BY avg_abn_20d;

-- B5. Recovery by sector: typical fall and how long it takes to get back.
--     Only rows where the stock fell below its base price, and only events with 250+ days of data
--     (so recent events with no time to recover do not distort the numbers).
--     The median counts only falls that recovered. pct_recovered_in_250d shows how many did.
SELECT c.sector,
       COUNT(*) AS falls,
       ROUND(AVG(r.max_drawdown), 1) AS avg_drawdown_pct,
       PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY r.recovery_days) AS median_days_if_recovered,
       ROUND(100.0 * AVG(CASE WHEN r.recovered THEN 1 ELSE 0 END), 0) AS pct_recovered_in_250d
FROM event_returns r
JOIN companies c USING (ticker)
WHERE r.recovery_days IS DISTINCT FROM 0
  AND r.days_available >= 250
GROUP BY c.sector
ORDER BY median_days_if_recovered DESC NULLS FIRST;

-- B6. Market recovery after each event: the Nifty's worst fall and days to recover.
SELECT e.name, e.start_date, r.max_drawdown AS nifty_drawdown_pct,
       CASE WHEN r.recovered IS FALSE THEN 'not yet'
            ELSE r.recovery_days::text END AS recovery_trading_days,
       r.days_available
FROM event_returns r JOIN events e USING (event_id)
WHERE r.ticker = '^NSEI'
ORDER BY r.max_drawdown;

-- C1. Trade impact with the one-month lag found in week 2: India's crude import bill in the
--     month before the event vs one and two months after.
WITH crude AS (
    SELECT month, SUM(value_usd_mn) AS bill
    FROM trade_monthly
    WHERE commodity_id = 'crude' AND direction = 'import'
    GROUP BY month
)
SELECT e.name, e.start_date,
       ROUND(c0.bill) AS bill_month_before,
       ROUND(c1.bill) AS bill_plus_1m,
       ROUND(c2.bill) AS bill_plus_2m,
       ROUND(100 * (c1.bill / c0.bill - 1), 1) AS chg_plus_1m_pct,
       ROUND(100 * (c2.bill / c0.bill - 1), 1) AS chg_plus_2m_pct
FROM events e
LEFT JOIN crude c0 ON c0.month = (date_trunc('month', e.start_date) - INTERVAL '1 month')::date
LEFT JOIN crude c1 ON c1.month = (date_trunc('month', e.start_date) + INTERVAL '1 month')::date
LEFT JOIN crude c2 ON c2.month = (date_trunc('month', e.start_date) + INTERVAL '2 months')::date
WHERE e.type IN ('war', 'supply_cut', 'sanctions', 'shipping')
ORDER BY e.start_date;
