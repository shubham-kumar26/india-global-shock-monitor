-- Week 1 checks. Run:  psql "$DATABASE_URL" -f check_week1.sql

-- 1. Row counts in every table.
SELECT 'commodities' AS table_name, COUNT(*) FROM commodities
UNION ALL SELECT 'companies', COUNT(*) FROM companies
UNION ALL SELECT 'stock_prices', COUNT(*) FROM stock_prices
UNION ALL SELECT 'fx_daily', COUNT(*) FROM fx_daily
UNION ALL SELECT 'commodity_prices', COUNT(*) FROM commodity_prices
UNION ALL SELECT 'trade_monthly', COUNT(*) FROM trade_monthly;

-- 2. Date coverage per stock (spot missing or short histories).
SELECT ticker, MIN(date) AS first_day, MAX(date) AS last_day, COUNT(*) AS days
FROM stock_prices
GROUP BY ticker
ORDER BY days;

-- 3. The week 1 test query: India's monthly crude import value by its top 5 source countries,
--    2020 onwards, using a CTE and a window function.
WITH ranked AS (
    SELECT country,
           SUM(value_usd_mn) AS total_usd_mn,
           RANK() OVER (ORDER BY SUM(value_usd_mn) DESC) AS rnk
    FROM trade_monthly
    WHERE commodity_id = 'crude' AND direction = 'import' AND month >= DATE '2020-01-01'
    GROUP BY country
)
SELECT t.month, t.country, SUM(t.value_usd_mn) AS value_usd_mn
FROM trade_monthly t
JOIN ranked r ON r.country = t.country AND r.rnk <= 5
WHERE t.commodity_id = 'crude' AND t.direction = 'import' AND t.month >= DATE '2020-01-01'
GROUP BY t.month, t.country
ORDER BY t.month, value_usd_mn DESC;
