# DengueSense Full Audit & Debugging Report

**Date:** December 2, 2026  
**Live Website:** [https://denguesense-flax.vercel.app](https://denguesense-flax.vercel.app)  
**Live API:** [https://denguesense-api.onrender.com/api/health](https://denguesense-api.onrender.com/api/health)  
**GitHub Repo:** [https://github.com/marufh-dev/DengueSense](https://github.com/marufh-dev/DengueSense)

This report explains every problem found across your code, live website, database, deployments, and GitHub repository in simple words, along with what was already cleaned up and what you should fix next.

---

## 1. Biggest / Urgent Problems (Fix These First)

### 1.1 18 Core Files on GitHub `main` Are Corrupted (Saved as Base64 Text)
- **What happened:** In Pull Request #2 (`Fix all retest bugs`), 18 files were accidentally saved as encoded Base64 text (a single long line of random-looking letters like `IiIi...`) instead of normal Python, JavaScript, and CSS code.
- **Affected files:**
  - **Backend:** `backend/app/notifications.py`, `backend/app/routes/alerts.py`, `backend/app/routes/districts.py`, `backend/app/routes/moderation.py`, `backend/app/routes/reports.py`, `backend/tests/test_retest_fixes.py`
  - **Frontend:** `frontend/src/components/BangladeshMap.jsx`, `frontend/src/components/Navbar.jsx`, `frontend/src/context/LanguageContext.jsx`, `frontend/src/pages/AdminPage.jsx`, `frontend/src/pages/CommunityReportsPage.jsx`, `frontend/src/pages/DashboardPage.jsx`, `frontend/src/pages/DistrictDetailPage.jsx`, `frontend/src/pages/MapPage.jsx`, `frontend/src/pages/ModerationPage.jsx`, `frontend/src/pages/MyAlertsPage.jsx`, `frontend/src/pages/TriagePage.jsx`, `frontend/src/styles/global.css`
- **Why the live website still works right now:** Vercel and Render are still running an older build from *before* PR #2 broke `main`. If you redeploy `main` right now without decoding these 18 files, both the frontend and backend builds will crash.

### 1.2 GitHub Actions Is Not Running & Weather Data Is 5 Days Old
- **What we found:** GitHub Actions shows **0 workflow runs** (`total_count: 0`). None of your 4 workflows (`ci.yml`, `daily_ingest.yml`, `keepalive.yml`, `stale-data-watchdog.yml`) are running.
- **Impact:**
  - The daily weather and dengue risk update (`daily_ingest.yml`) has not run since **November 27, 2026** (`2026-11-27 00:47 UTC`), so all risk scores on the live site are **5 days stale**.
  - The keepalive ping (`keepalive.yml`) and stale-data watchdog (`stale-data-watchdog.yml`) are also inactive.
- **How to fix:** Go to your GitHub repo **Settings → Actions → General** and make sure GitHub Actions is enabled, and verify that `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, `TELEGRAM_BOT_TOKEN`, and SMTP secrets are set in **Settings → Secrets and variables → Actions**.

---

## 2. Live Website & Feature Bugs (Tested Across All Roles)

We tested the live site in a real browser (desktop `1280px` and mobile `375px`) across **Public (logged out)**, **Citizen**, **Moderator**, and **Admin** accounts.

### What Works Well
- **0 JavaScript crashes** across all pages and all 4 user states.
- **0 broken images** and **0 horizontal overflow** (scrolling sideways) on both desktop and mobile.
- **Role-Based Access Control (RBAC) works properly:**
  - Citizens are blocked from `/moderation` and `/admin`.
  - Moderators are blocked from `/admin`.
  - Admins can access `/admin`, overview stats, user role management, ingestion logs, and advisory broadcast previews.
- **API & CORS:** Render API (`/api/health`, `/api/districts/risk`, `/api/data-health`, etc.) responded `200 OK` and properly blocks unknown origins while allowing `https://denguesense-flax.vercel.app`.

### Bugs Found on the Live Site
1. **Public pages force users to log in (`frontend/src/App.jsx`):**
   - `README.md` says `/`, `/map`, `/districts/:id`, `/reports`, `/triage`, `/prevention`, and `/methodology` are public pages.
   - However, in `App.jsx`, every single route is wrapped in `<ProtectedRoute>`, so anyone who is not logged in gets forced to `/login`.
2. **District dropdown is empty on `/profile` (Citizen):**
   - Under `PREFERRED PRIMARY DISTRICT`, the dropdown only shows `"— Select a District —"` with **0 districts**, so users cannot choose their home district.
3. **Moderation buttons stay active on already-approved reports (`/moderation`):**
   - On reports that are already `APPROVED`, both `APPROVE` and `REJECT` buttons remain clickable. (This was supposed to be fixed in PR #2, which is currently stuck in the Base64-corrupted commit.)
4. **Test/gibberish data in production database:**
   - There is an approved report with gibberish text (`"abshadbhasdbahsbdahsdb"`) in Dhaka visible on `/` and `/reports`.
5. **Browser DevTools form warnings:**
   - Several form fields on `/`, `/districts/...`, `/moderation`, and `/admin` are missing `id` or `name` attributes (triggers browser autofill/accessibility warnings).

---

## 3. UI / UX & Bangla Translation Issues

1. **Missing Bangla (`BN`) translations on `/`:**
   - When switched to Bangla, these items stay in English:
     - Role badge: `CITIZEN`
     - GPS banner: `PRECISE GPS LOCKED`, `PIROJPUR (Pirojpur Sadar Subdistrict (8500))`, `Accuracy ±149m · Boundary Verified`, `Switch:`
     - Division names in tables and dropdowns (`Barishal`, `Chattogram`, `Dhaka`)
     - Air quality line: `Air Quality (2026-11-27): PM2.5 57.15 µg/m³ · US AQI 161`
     - Report category badge: `WATERLOGGING`
2. **Small formatting/text bugs:**
   - Missing space before Bengali brackets in the district drawer: `Pirojpur(পিরোজপুর)` and `Dhaka(ঢাকা)` instead of `Pirojpur (পিরোজপুর)`.
   - On `/triage`, the label `PLATELETS (×10³/ΜL, OPTIONAL)` turns `µL` into uppercase `ΜL` because of CSS `text-transform: uppercase`.

---

## 4. Security Issues (Code, Supabase Database, Vercel, Render)

### 4.1 Supabase Database & Auth
1. **`public.spatial_ref_sys` has Row Level Security (RLS) disabled (Critical Advisory):**
   - This PostGIS system table is in the `public` schema without RLS, meaning anyone with your public `anon` key can read/query it via Supabase's API.
2. **Exact home GPS coordinates can be read directly from `crowd_reports`:**
   - Your Flask backend rounds coordinates to 2 decimal places (`generalized_lat`, `generalized_lon`) to protect user privacy.
   - **However**, the Supabase RLS policy `"Read approved or own or mod reports"` allows anyone with the public `anon` key to query `crowd_reports` directly via Supabase PostgREST and read the exact `latitude` and `longitude` columns of `APPROVED` reports.
   - **Fix:** Restrict `SELECT` on `crowd_reports` for `anon`/`authenticated` (or expose a view/column-level grant that hides `latitude`, `longitude`, and `location_geom`).
3. **6 `SECURITY DEFINER` functions are callable by the public (`anon` & `authenticated`):**
   - `handle_new_user()`, `is_moderator_or_admin()`, `prevent_role_self_escalation()`, and `st_estimatedextent(...)` (3 overloads) can be called via `/rest/v1/rpc/...`. Revoke `EXECUTE` from `anon` and `authenticated` where not needed.
4. **Leaked Password Protection is disabled in Supabase Auth:**
   - Enable HaveIBeenPwned password checking in Supabase Auth settings so users cannot register with leaked passwords.
5. **PostGIS extension is in `public` schema:**
   - Supabase recommends moving `postgis` to an `extensions` schema.
6. **Database performance warnings:**
   - 12 foreign keys have no covering index, and 9 RLS policies re-evaluate `auth.uid()` per row instead of using `(select auth.uid())`.

### 4.2 Backend API (`backend/` on Render)
1. **Signup (`/api/auth/register`) has no rate limit & sends unverified emails:**
   - Anyone can spam `/api/auth/register` to create fake accounts (which are auto-confirmed with `email_confirm: True`) and trigger welcome emails to arbitrary people's email addresses.
   - Minimum password length is only 6 characters (recommended: 8–12+).
2. **Profile update (`/api/auth/profile`) skips input validation:**
   - `preferred_email`, `notification_channels`, `avatar_id`, and `display_name` length are saved without validating format or allowed values.
3. **Internal error messages leaked to users:**
   - `admin.py` and `auth_routes.py` return `str(exc)` directly in HTTP 400/500 responses, which can expose internal database or Supabase details.
4. **Rate limiter (`rate_limit.py`) limitations on Render:**
   - Uses in-memory Python dictionaries, so limits are not shared across Gunicorn's 2 workers and reset on restart. Also, behind Render's proxy, `request.remote_addr` can be the proxy IP unless `ProxyFix` is configured.
5. **Frontend dependencies (`npm audit`):**
   - **0 vulnerabilities** found in `frontend/package.json`.

### 4.3 Vercel & Render Deployment Notes
- **Missing security headers in `frontend/vercel.json`:**
  - `X-Content-Type-Options`, `X-Frame-Options`, and `Referrer-Policy` are set, but `Content-Security-Policy` and `Strict-Transport-Security` are missing.
- **Platform access note:**
  - **Vercel:** Sign-in to the Vercel plugin was not completed during this session, so Vercel dashboard build logs could not be checked directly.
  - **Render:** No Render plugin exists in the marketplace, so Render was checked via its live API endpoints and `render.yaml`.

---

## 5. GitHub Repository Cleanup (Completed)

Here is what was cleaned up on your GitHub repository (`marufh-dev/DengueSense`):
- **Removed other contributor (`Saif` / `nazmushsaif`):** Rewrote git history so all commits on `main` are authored by you (`marufh-dev` / `MD MARUF HOSSAIN`) and force-pushed `main`. *(Note: GitHub's Contributors tab may take a little time to refresh its cache.)*
- **Deleted unnecessary branches:** Deleted `dev`, `fix/audit-bugs-dec-2026`, and `fix/retest-bugs-dec-2026`. Only `main` remains.
- **Deleted unnecessary file:** Removed `Dump-Code.ps1` (a personal 493-line PowerShell script with hardcoded `C:\Users\LENOVO\...` paths).
- **Pull Requests & Actions kept/noted:**
  - Pull Requests `#1` and `#2` are already **Closed**. GitHub does not allow deleting closed PRs.
  - `.github/workflows/*.yml` (`ci.yml`, `daily_ingest.yml`, `keepalive.yml`, `stale-data-watchdog.yml`) were kept because your project needs them once GitHub Actions is enabled.

---

## 6. Recommended Next Steps (In Order)

1. **Decode the 18 Base64-corrupted files on `main`** so `npm run build` and `pytest` pass again.
2. **Enable GitHub Actions** and verify your repository secrets so `daily_ingest.yml` updates the 5-day-stale weather data.
3. **Fix Supabase security:** Enable leaked password protection, restrict `crowd_reports` raw `latitude`/`longitude` from `anon` PostgREST queries, and lock down `SECURITY DEFINER` RPC permissions.
4. **Fix the 3 live app bugs:** Make public routes actually public (if intended), fix the empty district dropdown in `/profile`, and add `@rate_limit` + email verification to `/api/auth/register`.
5. **Remove the test gibberish report** (`"abshadbhasdbahsbdahsdb"`) from `crowd_reports` in Supabase.
