-- DengueSense forecast snapshot logging (Phase 3.5, approved 2026-12-26)
--
-- HOW TO RUN (Maruf, one time):
--   1. Supabase Dashboard -> your DengueSense project -> SQL Editor
--   2. Paste this whole file and click Run.
--   3. Check the verification SELECT at the bottom returns the table
--      with row_count = 0 (rows appear after the next 07:00 ingestion
--      once this code is deployed).
-- Safe to re-run: every statement is idempotent. It creates ONE new
-- table and touches no existing data.
--
-- Purpose: each successful daily ingestion locks that day's all-64
-- 14-day EDSI outlook here (896 rows/day). First write wins
-- (unique key + ignore-duplicates in the backend), so a locked
-- forecast can never be overwritten — prospective proof, scored
-- later against actual EDSI and DGHS admissions.
--
-- Access: RLS enabled with NO policies for anon/authenticated and
-- grants revoked — only the backend service role can read/write.
-- The public scorecard is served aggregate-only via
-- GET /api/forecast/scorecard.

create table if not exists public.forecast_snapshots (
    id bigint generated always as identity primary key,
    issued_date date not null,
    district_id uuid not null references public.districts (id),
    target_date date not null,
    horizon_days int not null check (horizon_days between 1 and 14),
    score numeric,
    tier text not null,
    factor_contributions jsonb,
    inputs jsonb,
    confidence text not null,
    model_version text not null,
    created_at timestamptz not null default now(),
    constraint forecast_snapshots_unique_lock
        unique (issued_date, district_id, target_date, model_version)
);

create index if not exists idx_forecast_snapshots_issued_date
    on public.forecast_snapshots (issued_date);
create index if not exists idx_forecast_snapshots_district_target
    on public.forecast_snapshots (district_id, target_date);

alter table public.forecast_snapshots enable row level security;

-- Deny-all for direct API roles: no policies are created, and table
-- privileges are revoked so anon/authenticated cannot read or write
-- even if a permissive policy is added later by mistake. The backend
-- service role bypasses RLS and keeps full access.
revoke all on public.forecast_snapshots from anon, authenticated, public;

-- Verification: table exists, RLS on, current row count.
select
    c.relname as table_name,
    c.relrowsecurity as rls_enabled,
    (select count(*) from public.forecast_snapshots) as row_count
from pg_class c
join pg_namespace n on n.oid = c.relnamespace
where n.nspname = 'public' and c.relname = 'forecast_snapshots';
