-- DengueSense Supabase Security & Performance Hardening
-- Run this in Supabase Dashboard -> SQL Editor

-- 1. Protect crowd_reports raw coordinates from anon PostgREST queries
DROP POLICY IF EXISTS "Read approved or own or mod reports" ON public.crowd_reports;
CREATE POLICY "Read own or mod reports" ON public.crowd_reports
  FOR SELECT
  USING (((select auth.uid()) = user_id) OR is_moderator_or_admin());

-- 2. Optimize auth_rls_initplan policies to use (select auth.uid())
DROP POLICY IF EXISTS "Authenticated users insert own pending reports" ON public.crowd_reports;
CREATE POLICY "Authenticated users insert own pending reports" ON public.crowd_reports
  FOR INSERT
  WITH CHECK (((select auth.uid()) = user_id) AND (status = 'PENDING'::text));

DROP POLICY IF EXISTS "Users read own profile" ON public.user_profiles;
CREATE POLICY "Users read own profile" ON public.user_profiles
  FOR SELECT
  USING (((select auth.uid()) = id) OR is_moderator_or_admin());

DROP POLICY IF EXISTS "Users update own profile" ON public.user_profiles;
CREATE POLICY "Users update own profile" ON public.user_profiles
  FOR UPDATE
  USING ((select auth.uid()) = id)
  WITH CHECK ((select auth.uid()) = id);

DROP POLICY IF EXISTS "Authenticated users insert own vote" ON public.report_votes;
CREATE POLICY "Authenticated users insert own vote" ON public.report_votes
  FOR INSERT
  WITH CHECK ((select auth.uid()) = user_id);

DROP POLICY IF EXISTS "Users delete own vote" ON public.report_votes;
CREATE POLICY "Users delete own vote" ON public.report_votes
  FOR DELETE
  USING ((select auth.uid()) = user_id);

DROP POLICY IF EXISTS "Users manage own alerts" ON public.alert_subscriptions;
CREATE POLICY "Users manage own alerts" ON public.alert_subscriptions
  FOR ALL
  USING ((select auth.uid()) = user_id)
  WITH CHECK ((select auth.uid()) = user_id);

DROP POLICY IF EXISTS "Users read own notifications" ON public.notification_history;
CREATE POLICY "Users read own notifications" ON public.notification_history
  FOR SELECT
  USING (((select auth.uid()) = user_id) OR is_moderator_or_admin());

DROP POLICY IF EXISTS "Moderators insert audit history" ON public.moderation_audit_history;
CREATE POLICY "Moderators insert audit history" ON public.moderation_audit_history
  FOR INSERT
  WITH CHECK (is_moderator_or_admin() AND ((select auth.uid()) = moderator_id));

-- 3. Restrict unnecessary EXECUTE on SECURITY DEFINER functions
REVOKE EXECUTE ON FUNCTION public.handle_new_user() FROM anon, authenticated, public;
REVOKE EXECUTE ON FUNCTION public.prevent_role_self_escalation() FROM anon, authenticated, public;
REVOKE EXECUTE ON FUNCTION public.is_moderator_or_admin() FROM anon, public;

-- 4. Add covering indexes for unindexed foreign keys
CREATE INDEX IF NOT EXISTS idx_air_quality_source_id ON public.air_quality_metrics (source_id);
CREATE INDEX IF NOT EXISTS idx_alert_subs_district_id ON public.alert_subscriptions (district_id);
CREATE INDEX IF NOT EXISTS idx_crowd_reports_user_id ON public.crowd_reports (user_id);
CREATE INDEX IF NOT EXISTS idx_weather_source_id ON public.daily_weather_metrics (source_id);
CREATE INDEX IF NOT EXISTS idx_epi_obs_source_id ON public.epidemiological_observations (source_id);
CREATE INDEX IF NOT EXISTS idx_ingestion_logs_source_id ON public.ingestion_logs (source_id);
CREATE INDEX IF NOT EXISTS idx_mod_audit_moderator_id ON public.moderation_audit_history (moderator_id);
CREATE INDEX IF NOT EXISTS idx_mod_audit_report_id ON public.moderation_audit_history (report_id);
CREATE INDEX IF NOT EXISTS idx_notif_history_district_id ON public.notification_history (district_id);
CREATE INDEX IF NOT EXISTS idx_notif_history_user_id ON public.notification_history (user_id);
CREATE INDEX IF NOT EXISTS idx_report_votes_user_id ON public.report_votes (user_id);
CREATE INDEX IF NOT EXISTS idx_user_profiles_pref_district ON public.user_profiles (preferred_district_id);
