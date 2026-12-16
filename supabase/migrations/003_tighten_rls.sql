-- Tighten RLS: remove permissive `OR auth.role() = 'anon'` so only the authenticated user or service_role can access rows.

DO $$
DECLARE
    tbl TEXT;
BEGIN
    FOREACH tbl IN ARRAY ARRAY['portfolio', 'holdings', 'positions', 'orders', 'watchlist'] LOOP
        EXECUTE format('DROP POLICY IF EXISTS "User isolation on %s" ON %I;', tbl, tbl);
        EXECUTE format('DROP POLICY IF EXISTS "%s_isolation" ON %I;', tbl, tbl);
        EXECUTE format(
            'CREATE POLICY "Strict user isolation on %s" ON %I FOR ALL USING (account_id = auth.uid()::text OR auth.role() = ''service_role'') WITH CHECK (account_id = auth.uid()::text OR auth.role() = ''service_role'');',
            tbl, tbl
        );
    END LOOP;
END $$;
