-- Week 6: a log of automatic updates, so the dashboard can show when data was last refreshed.
-- Safe to re-run. Run with:  python run_sql.py schema_week6.sql

CREATE TABLE IF NOT EXISTS update_log (
    run_id     SERIAL PRIMARY KEY,
    run_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    mode       TEXT NOT NULL,          -- daily, weekly or monthly
    step       TEXT NOT NULL,          -- the script that ran
    status     TEXT NOT NULL,          -- ok or failed
    seconds    NUMERIC,
    message    TEXT                    -- last lines of output, or the error
);

CREATE INDEX IF NOT EXISTS idx_update_log_run_at ON update_log (run_at DESC);
