-- India Global Shock Monitor: week 2 (trade analysis and dependency risk score)
--
-- How to run: paste ONE query at a time into the Neon SQL Editor and click Run.
-- Part A creates three views (saved queries) that the later queries and the dashboard reuse.
-- Run Part A once; after that, run any query in Parts B to E as often as you like.
--
-- Notes
--   * Values are in US$ million (TradeStat).
--   * Full calendar years are 2015 to 2025. 2026 has data to October only, so it is compared
--     "year to date" (January to October) rather than as a full year.
--   * Recent TradeStat months are provisional and can be revised.


-- =====================================================================================
-- PART A: VIEWS (run once)
-- =====================================================================================

-- A1. Monthly totals per commodity and direction (all countries added together).
CREATE OR REPLACE VIEW v_trade_monthly_total AS
SELECT month, commodity_id, direction, SUM(value_usd_mn) AS value_usd_mn
FROM trade_monthly
GROUP BY month, commodity_id, direction;

-- A2. Annual value per commodity, direction and country (full years only).
CREATE OR REPLACE VIEW v_trade_annual_country AS
SELECT EXTRACT(YEAR FROM month)::int AS year, commodity_id, direction, country,
       SUM(value_usd_mn) AS value_usd_mn
FROM trade_monthly
WHERE month < DATE '2026-01-01'
GROUP BY 1, 2, 3, 4;

-- A3. Dependency risk score per commodity, direction and year.
--     share  = a country's % of that year's total
--     HHI    = sum of squared % shares (0 to 10,000). Higher = more concentrated.
--              Common thresholds: below 1,500 low, 1,500 to 2,500 moderate, above 2,500 high.
CREATE OR REPLACE VIEW v_dependency AS
WITH shares AS (
    SELECT year, commodity_id, direction, country, value_usd_mn,
           100.0 * value_usd_mn / NULLIF(SUM(value_usd_mn) OVER (PARTITION BY year, commodity_id, direction), 0) AS share_pct,
           ROW_NUMBER() OVER (PARTITION BY year, commodity_id, direction ORDER BY value_usd_mn DESC) AS rnk
    FROM v_trade_annual_country
    WHERE value_usd_mn > 0
)
SELECT year, commodity_id, direction,
       COUNT(*)                                             AS countries,
       ROUND(SUM(share_pct * share_pct))                    AS hhi,
       ROUND(MAX(CASE WHEN rnk = 1 THEN share_pct END), 1)  AS top1_share_pct,
       MAX(CASE WHEN rnk = 1 THEN country END)              AS top1_country,
       ROUND(SUM(CASE WHEN rnk <= 3 THEN share_pct END), 1) AS top3_share_pct,
       CASE WHEN SUM(share_pct * share_pct) > 2500 THEN 'High'
            WHEN SUM(share_pct * share_pct) >= 1500 THEN 'Moderate'
            ELSE 'Low' END                                  AS concentration
FROM shares
GROUP BY year, commodity_id, direction;


-- =====================================================================================
-- PART B: TRENDS
-- =====================================================================================

-- B1. Annual value per commodity with year-on-year growth (window function LAG).
WITH annual AS (
    SELECT EXTRACT(YEAR FROM month)::int AS year, commodity_id, direction,
           SUM(value_usd_mn) AS value_usd_mn
    FROM v_trade_monthly_total
    WHERE month < DATE '2026-01-01'
    GROUP BY 1, 2, 3
)
SELECT year, commodity_id, direction,
       ROUND(value_usd_mn) AS value_usd_mn,
       ROUND(100.0 * (value_usd_mn - LAG(value_usd_mn) OVER w) / NULLIF(LAG(value_usd_mn) OVER w, 0), 1) AS yoy_growth_pct
FROM annual
WINDOW w AS (PARTITION BY commodity_id, direction ORDER BY year)
ORDER BY commodity_id, direction, year;

-- B2. 2026 so far vs the same months of 2025 (January to October).
SELECT commodity_id, direction,
       ROUND(SUM(value_usd_mn) FILTER (WHERE month BETWEEN '2025-01-01' AND '2025-10-01')) AS jan_oct_2025,
       ROUND(SUM(value_usd_mn) FILTER (WHERE month BETWEEN '2026-01-01' AND '2026-10-01')) AS jan_oct_2026,
       ROUND(100.0 * (SUM(value_usd_mn) FILTER (WHERE month BETWEEN '2026-01-01' AND '2026-10-01'))
             / NULLIF(SUM(value_usd_mn) FILTER (WHERE month BETWEEN '2025-01-01' AND '2025-10-01'), 0) - 100, 1) AS change_pct
FROM v_trade_monthly_total
GROUP BY commodity_id, direction
ORDER BY change_pct DESC NULLS LAST;

-- B3. Monthly value with a rolling 12-month total (smooths out seasonal swings).
SELECT month, commodity_id, direction,
       ROUND(value_usd_mn) AS value_usd_mn,
       ROUND(SUM(value_usd_mn) OVER (PARTITION BY commodity_id, direction ORDER BY month
                                     ROWS BETWEEN 11 PRECEDING AND CURRENT ROW)) AS rolling_12m_usd_mn
FROM v_trade_monthly_total
WHERE commodity_id = 'crude'          -- change to any commodity_id
ORDER BY month;

-- B4. Electronics trade balance by year (exports minus imports).
SELECT EXTRACT(YEAR FROM month)::int AS year,
       ROUND(SUM(value_usd_mn) FILTER (WHERE direction = 'export')) AS exports_usd_mn,
       ROUND(SUM(value_usd_mn) FILTER (WHERE direction = 'import')) AS imports_usd_mn,
       ROUND(SUM(CASE WHEN direction = 'export' THEN value_usd_mn ELSE -value_usd_mn END)) AS balance_usd_mn
FROM v_trade_monthly_total
WHERE commodity_id = 'electronics' AND month < DATE '2026-01-01'
GROUP BY 1
ORDER BY 1;


-- =====================================================================================
-- PART C: TOP COUNTRIES
-- =====================================================================================

-- C1. Top 5 countries per commodity in each year, with their share (RANK).
WITH ranked AS (
    SELECT year, commodity_id, direction, country, value_usd_mn,
           100.0 * value_usd_mn / SUM(value_usd_mn) OVER (PARTITION BY year, commodity_id, direction) AS share_pct,
           RANK() OVER (PARTITION BY year, commodity_id, direction ORDER BY value_usd_mn DESC) AS rnk
    FROM v_trade_annual_country
)
SELECT year, commodity_id, direction, rnk, country,
       ROUND(value_usd_mn) AS value_usd_mn, ROUND(share_pct, 1) AS share_pct
FROM ranked
WHERE rnk <= 5 AND year IN (2019, 2021, 2023, 2025)
ORDER BY commodity_id, direction, year, rnk;

-- C2. Biggest shifts in country share, 2021 vs 2025 (who gained and who lost).
WITH share AS (
    SELECT year, commodity_id, direction, country,
           100.0 * value_usd_mn / SUM(value_usd_mn) OVER (PARTITION BY year, commodity_id, direction) AS share_pct
    FROM v_trade_annual_country
    WHERE year IN (2021, 2025)
),
pivot AS (
    SELECT commodity_id, direction, country,
           COALESCE(MAX(share_pct) FILTER (WHERE year = 2021), 0) AS share_2021,
           COALESCE(MAX(share_pct) FILTER (WHERE year = 2025), 0) AS share_2025
    FROM share
    GROUP BY 1, 2, 3
),
ranked AS (
    SELECT *, share_2025 - share_2021 AS change_pts,
           ROW_NUMBER() OVER (PARTITION BY commodity_id, direction ORDER BY ABS(share_2025 - share_2021) DESC) AS rn
    FROM pivot
)
SELECT commodity_id, direction, country,
       ROUND(share_2021, 1) AS share_2021_pct, ROUND(share_2025, 1) AS share_2025_pct,
       ROUND(change_pts, 1) AS change_pts
FROM ranked
WHERE rn <= 3
ORDER BY commodity_id, direction, ABS(change_pts) DESC;

-- C3. Crude oil: share of the top source countries every year (good for a stacked chart).
WITH crude AS (
    SELECT year, country, value_usd_mn,
           100.0 * value_usd_mn / SUM(value_usd_mn) OVER (PARTITION BY year) AS share_pct
    FROM v_trade_annual_country
    WHERE commodity_id = 'crude' AND direction = 'import'
)
SELECT year, country, ROUND(share_pct, 1) AS share_pct
FROM crude
WHERE country IN (SELECT country FROM v_trade_annual_country
                  WHERE commodity_id = 'crude' AND direction = 'import' AND year = 2025
                  ORDER BY value_usd_mn DESC LIMIT 6)
ORDER BY country, year;


-- =====================================================================================
-- PART D: DEPENDENCY RISK SCORE
-- =====================================================================================

-- D1. Latest full year (2025): every import ranked from most to least concentrated.
SELECT commodity_id, direction, countries, hhi, concentration,
       top1_country, top1_share_pct, top3_share_pct
FROM v_dependency
WHERE year = 2025
ORDER BY hhi DESC;

-- D2. How concentration changed over time for each commodity (HHI by year).
SELECT year, commodity_id, direction, hhi, concentration, top1_country, top1_share_pct
FROM v_dependency
ORDER BY commodity_id, direction, year;

-- D3. Change in concentration, 2019 vs 2025 (did India diversify or concentrate?).
SELECT a.commodity_id, a.direction,
       a.hhi AS hhi_2019, b.hhi AS hhi_2025, b.hhi - a.hhi AS hhi_change,
       a.top1_country AS top_2019, b.top1_country AS top_2025
FROM v_dependency a
JOIN v_dependency b USING (commodity_id, direction)
WHERE a.year = 2019 AND b.year = 2025
ORDER BY hhi_change DESC;


-- =====================================================================================
-- PART E: PRICES vs TRADE
-- =====================================================================================

-- E1. Does the import bill follow world prices? Correlation of monthly import value
--     with the world price, per commodity (1 = move together perfectly, 0 = unrelated).
WITH price AS (
    SELECT month, commodity_id, AVG(price) AS price
    FROM commodity_prices
    GROUP BY month, commodity_id
)
SELECT t.commodity_id,
       COUNT(*) AS months,
       ROUND(CORR(t.value_usd_mn, p.price)::numeric, 2) AS corr_value_vs_price
FROM v_trade_monthly_total t
JOIN price p ON p.month = t.month AND p.commodity_id = t.commodity_id
WHERE t.direction = 'import'
GROUP BY t.commodity_id
ORDER BY corr_value_vs_price DESC;

-- E2. Crude oil: monthly import bill next to the Brent price and the rupee.
SELECT t.month,
       ROUND(t.value_usd_mn) AS crude_imports_usd_mn,
       p.price AS brent_usd_per_bbl,
       ROUND(AVG(f.usd_inr), 2) AS avg_usd_inr
FROM v_trade_monthly_total t
JOIN commodity_prices p ON p.month = t.month AND p.series ILIKE 'Crude oil, Brent%'
LEFT JOIN fx_daily f ON DATE_TRUNC('month', f.date) = t.month
WHERE t.commodity_id = 'crude' AND t.direction = 'import'
GROUP BY t.month, t.value_usd_mn, p.price
ORDER BY t.month;
