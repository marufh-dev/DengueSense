-- DengueSense RLS hardening (approved by Maruf 2026-12-28)
--
-- Diagnostic 2026-12-28: 15/16 public tables have RLS + sound policies.
-- Only spatial_ref_sys (PostGIS system table) has RLS disabled — that is
-- the Supabase rls_disabled_in_public critical warning. Separately, anon
-- and authenticated hold full table grants incl. TRUNCATE on every table;
-- TRUNCATE bypasses RLS, so it must be revoked.
--
-- Safe/idempotent: no data touched, app reads/writes via service role and
-- existing policies are unaffected.

-- 1. spatial_ref_sys: RLS on, public SELECT only (reference data),
--    no write grants for API roles.
alter table public.spatial_ref_sys enable row level security;

drop policy if exists "Public read spatial_ref_sys" on public.spatial_ref_sys;
create policy "Public read spatial_ref_sys"
    on public.spatial_ref_sys
    for select
    to anon, authenticated
    using (true);

revoke insert, update, delete, truncate, references, trigger
    on public.spatial_ref_sys from anon, authenticated, public;

-- 2. Every public table: revoke TRUNCATE/REFERENCES/TRIGGER from API
--    roles (never needed by PostgREST clients; TRUNCATE bypasses RLS).
do $$
declare
    t record;
begin
    for t in
        select tablename from pg_tables where schemaname = 'public'
    loop
        execute format(
            'revoke truncate, references, trigger on public.%I from anon, authenticated, public',
            t.tablename
        );
    end loop;
end $$;

-- Verification: no RLS-disabled public tables remain.
select c.relname as table_name, c.relrowsecurity as rls_enabled
from pg_class c
join pg_namespace n on n.oid = c.relnamespace
where n.nspname = 'public' and c.relkind = 'r' and not c.relrowsecurity;
-- Expected: 0 rows.
