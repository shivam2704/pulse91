-- Separate global market caches and per-user preferences out of generic `settings` table.

CREATE TABLE IF NOT EXISTS public.market_cache (
    cache_key TEXT PRIMARY KEY,
    payload JSONB NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE public.market_cache ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Public read market_cache" ON public.market_cache;
CREATE POLICY "Public read market_cache" ON public.market_cache
    FOR SELECT USING (true);

DROP POLICY IF EXISTS "Service role write market_cache" ON public.market_cache;
CREATE POLICY "Service role write market_cache" ON public.market_cache
    FOR ALL USING (auth.role() = 'service_role')
    WITH CHECK (auth.role() = 'service_role');


CREATE TABLE IF NOT EXISTS public.user_preferences (
    account_id TEXT PRIMARY KEY,
    autotrader JSONB,
    telegram JSONB,
    whatsapp JSONB,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE public.user_preferences ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Strict user isolation on user_preferences" ON public.user_preferences;
CREATE POLICY "Strict user isolation on user_preferences" ON public.user_preferences
    FOR ALL USING (account_id = auth.uid()::text OR auth.role() = 'service_role')
    WITH CHECK (account_id = auth.uid()::text OR auth.role() = 'service_role');
