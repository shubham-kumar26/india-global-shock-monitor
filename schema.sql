-- India Global Shock Monitor: database schema (Neon PostgreSQL)
-- Run once:  psql "$DATABASE_URL" -f schema.sql
-- Safe to re-run: every table uses IF NOT EXISTS.

-- 1. The 8 commodities. hs_codes holds every HS code that belongs to the commodity
--    (for example, edible oils = soybean, palm and sunflower oil).
CREATE TABLE IF NOT EXISTS commodities (
    commodity_id  TEXT PRIMARY KEY,          -- short id, e.g. 'crude'
    name          TEXT NOT NULL,
    hs_codes      TEXT[] NOT NULL,           -- e.g. {'1507','1511','1512'}
    direction     TEXT NOT NULL CHECK (direction IN ('import', 'export', 'both'))
);

-- 2. Monthly trade flows from TradeStat, one row per HS code, country and direction.
CREATE TABLE IF NOT EXISTS trade_monthly (
    month          DATE NOT NULL,            -- first day of the month
    commodity_id   TEXT NOT NULL REFERENCES commodities (commodity_id),
    hs_code        TEXT NOT NULL,
    country        TEXT NOT NULL,
    direction      TEXT NOT NULL CHECK (direction IN ('import', 'export')),
    value_usd_mn   NUMERIC,                  -- value in US$ million (keep ONE unit everywhere)
    quantity       NUMERIC,
    quantity_unit  TEXT,
    downloaded_on  DATE NOT NULL DEFAULT CURRENT_DATE,  -- recent months are provisional
    PRIMARY KEY (month, hs_code, country, direction)
);

-- 3. Monthly world commodity prices (World Bank Pink Sheet).
CREATE TABLE IF NOT EXISTS commodity_prices (
    month          DATE NOT NULL,
    commodity_id   TEXT NOT NULL REFERENCES commodities (commodity_id),
    series         TEXT NOT NULL,            -- e.g. 'Crude oil, Brent'
    price          NUMERIC,
    unit           TEXT,
    PRIMARY KEY (month, series)
);

-- 4. Daily rupee rate (USD/INR).
CREATE TABLE IF NOT EXISTS fx_daily (
    date      DATE PRIMARY KEY,
    usd_inr   NUMERIC NOT NULL,
    source    TEXT NOT NULL                  -- 'yfinance' or 'RBI'
);

-- 5. The 26 stocks plus the Nifty 50 index.
CREATE TABLE IF NOT EXISTS companies (
    ticker            TEXT PRIMARY KEY,      -- Yahoo Finance ticker, e.g. 'ONGC.NS'
    company_name      TEXT NOT NULL,
    sector            TEXT NOT NULL,
    linked_commodity  TEXT REFERENCES commodities (commodity_id),
    oil_role          TEXT                   -- optional tag, e.g. 'producer' or 'refiner'
);

-- 6. Daily stock prices.
CREATE TABLE IF NOT EXISTS stock_prices (
    date       DATE NOT NULL,
    ticker     TEXT NOT NULL REFERENCES companies (ticker),
    open       NUMERIC,
    high       NUMERIC,
    low        NUMERIC,
    close      NUMERIC,
    adj_close  NUMERIC,
    volume     BIGINT,
    PRIMARY KEY (date, ticker)
);

-- 7. Shock events (filled in week 3).
CREATE TABLE IF NOT EXISTS events (
    event_id    SERIAL PRIMARY KEY,
    name        TEXT NOT NULL,
    start_date  DATE NOT NULL,
    end_date    DATE,
    type        TEXT CHECK (type IN ('war', 'sanctions', 'tariffs', 'shipping', 'supply_cut', 'other')),
    notes       TEXT
);

CREATE INDEX IF NOT EXISTS idx_trade_commodity_month ON trade_monthly (commodity_id, month);
CREATE INDEX IF NOT EXISTS idx_stock_prices_ticker_date ON stock_prices (ticker, date);
