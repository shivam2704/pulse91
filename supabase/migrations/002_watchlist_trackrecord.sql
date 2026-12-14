-- =========================================================================
-- Pulse91 Migration 002: Watchlist Alerts & Monday Top 15 Track Record
-- Idempotent migration (safe on repeated startup runs).
-- =========================================================================

-- 1. Per-User Watchlist & Smart Telegram Alert Triggers
CREATE TABLE IF NOT EXISTS watchlist (
    id BIGSERIAL PRIMARY KEY,
    account_id TEXT NOT NULL,
    symbol TEXT NOT NULL,
    alert_on_pivot BOOLEAN NOT NULL DEFAULT TRUE,
    alert_on_score BOOLEAN NOT NULL DEFAULT TRUE,
    min_score NUMERIC(5, 2) NOT NULL DEFAULT 80.00,
    last_pivot_alert_at TIMESTAMPTZ,
    last_score_alert_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE (account_id, symbol)
);

CREATE INDEX IF NOT EXISTS idx_watchlist_account ON watchlist(account_id);
CREATE INDEX IF NOT EXISTS idx_watchlist_symbol ON watchlist(symbol);

-- 2. Monday 08:00 AM Master Weekly Snapshots (Global Benchmark History)
CREATE TABLE IF NOT EXISTS monday_snapshots (
    id BIGSERIAL PRIMARY KEY,
    scan_date DATE UNIQUE NOT NULL,
    week_label TEXT NOT NULL,
    nifty_entry_ltp NUMERIC(12, 2) NOT NULL,
    picks JSONB NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_monday_snapshots_date ON monday_snapshots(scan_date DESC);

-- 3. Row-Level Security (Idempotent Policies)
ALTER TABLE watchlist ENABLE ROW LEVEL SECURITY;
ALTER TABLE monday_snapshots ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Allow authenticated watchlist" ON watchlist;
CREATE POLICY "Allow authenticated watchlist" ON watchlist
    FOR ALL USING (
        account_id = auth.uid()::text
        OR auth.role() = 'service_role'
        OR auth.role() = 'anon'
    );

DROP POLICY IF EXISTS "Allow read monday snapshots" ON monday_snapshots;
CREATE POLICY "Allow read monday snapshots" ON monday_snapshots
    FOR ALL USING (true);
