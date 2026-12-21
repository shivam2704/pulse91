-- 005_order_safety_and_audit.sql
-- Adds idempotency keys, broker correlation tags, SL protection tracking,
-- and immutable order audit logging for safe live/sandbox execution.

ALTER TABLE public.orders
    ADD COLUMN IF NOT EXISTS idempotency_key TEXT UNIQUE,
    ADD COLUMN IF NOT EXISTS client_order_tag TEXT,
    ADD COLUMN IF NOT EXISTS sl_order_id TEXT,
    ADD COLUMN IF NOT EXISTS sl_status TEXT DEFAULT 'PENDING';

CREATE INDEX IF NOT EXISTS idx_orders_account_status
    ON public.orders (account_id, status);

CREATE INDEX IF NOT EXISTS idx_orders_client_tag
    ON public.orders (client_order_tag);

CREATE TABLE IF NOT EXISTS public.order_audit_log (
    id BIGSERIAL PRIMARY KEY,
    account_id TEXT NOT NULL,
    order_id TEXT,
    idempotency_key TEXT,
    event_type TEXT NOT NULL,
    details JSONB DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_order_audit_account_created
    ON public.order_audit_log (account_id, created_at DESC);

ALTER TABLE public.order_audit_log ENABLE ROW LEVEL SECURITY;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE schemaname = 'public' AND tablename = 'order_audit_log' AND policyname = 'order_audit_log_select_own'
    ) THEN
        CREATE POLICY order_audit_log_select_own
            ON public.order_audit_log
            FOR SELECT
            USING (auth.uid()::text = account_id);
    END IF;
END $$;
