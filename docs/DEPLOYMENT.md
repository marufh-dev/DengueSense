# Deployment & Operations Guide

## Production Endpoints
- **Frontend (Vercel):** `https://denguesense-flax.vercel.app`
- **Backend API (Render):** `https://denguesense-api.onrender.com`
- **Database & Auth (Supabase):** `https://sxyplbnkktyizspphfbi.supabase.co` (`ap-northeast-2`)
- **Repository (GitHub):** `https://github.com/marufh-dev/DengueSense`

## Environment Variables
### Vercel (`frontend/`)
- `VITE_SUPABASE_URL`
- `VITE_SUPABASE_ANON_KEY`
- `VITE_API_BASE_URL=https://denguesense-api.onrender.com`

### Render (`render.yaml`)
- `FLASK_ENV=production`
- `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`
- `ALLOWED_ORIGINS=https://denguesense-flax.vercel.app,http://localhost:5173`

### Production scheduling (cron-job.org + UptimeRobot)
- Daily ingestion: cron-job.org calls the secret-protected `POST /api/cron/daily-ingest` at 07:00 Asia/Dhaka.
- Keep-alive: cron-job.org pings `/api/health` every 10 minutes; UptimeRobot monitors the API and website every 5 minutes.
- GitHub Actions is backup only: `daily_ingest.yml` runs 08:00 Asia/Dhaka and skips itself when today's 64-district ingestion already landed (`scripts/check_today_ingested.py`); `stale-data-watchdog.yml` checks freshness at 08:30; `keepalive.yml` is manual-dispatch only. Do not create duplicate jobs.

## Maintenance
- **Manual Ingestion / Backfill:**
  ```bash
  .venv/bin/python scripts/ingest_weather.py --days 7 --notify
  ```
- **Keep Render Free Tier Warm:** cron-job.org pings `/api/health` every 10 minutes; UptimeRobot provides independent uptime alerts.
