# Privacy & Security Practices — DengueSense

1. **Zero-Trust Server Verification:** Every protected Flask endpoint verifies the Supabase JWT via `anon.auth.get_user(token)` and reads `user_profiles.role` from the database. Client-supplied user IDs or roles are never trusted.
2. **Database Access Control:** Private tables (`alert_subscriptions`, `notification_history`, `user_profiles`) are scoped to the owning user, and `trg_prevent_role_escalation` blocks non-admins from changing roles. Database policy posture is reviewed periodically; this document does not claim a blanket policy state for every table.
3. **Coordinate Privacy:** Anonymous API responses are aggregate-only — no individual report descriptions, coordinates, or photos. Signed-in report views return coordinates rounded to 2 decimal places (~1.1 km); exact coordinates are never returned by the public API.
4. **Private Photo Storage:** Citizen uploads go to the private `report-photos` bucket (`5 MB` max, JPEG/PNG/WebP only) and are served to signed-in users exclusively via short-lived (120s) signed URLs.
5. **Transport & Browser Security:** Restricted CORS allowlist, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Cache-Control: no-store` on sensitive endpoints, and `sourcemap: false` on Vite production builds.
