# Architecture — DengueSense

## System Components
1. **React + Vite SPA (`frontend/`):**
   - Plain CSS3 design system (`src/styles/tokens.css`, `src/styles/global.css`) following `DESIGN.md`.
   - Interactive 64-district Leaflet choropleth map (`react-leaflet`) + Recharts trend visualizations.
   - Supabase JS Auth client for citizen registration/login/session persistence.
2. **Flask REST API (`backend/`):**
   - Modular Blueprints (`health`, `districts`, `reports`, `moderation`, `alerts`, `data_health`).
   - Server-side JWT verification & role enforcement (`citizen`, `moderator`, `admin`) via Supabase Auth + `user_profiles`.
   - Explainable V1 Environmental Dengue Suitability Engine (`risk_engine.py`).
3. **Supabase PostgreSQL + PostGIS:**
   - Spatial GIST indexes; schema/policy SQL kept under `docs/sql/` and `data/`.
   - Private `report-photos` Storage bucket with short-lived signed URLs (signed-in only).
4. **Data Ingestion Pipeline (`scripts/` + cron-job.org):**
   - Daily 07:00 Asia/Dhaka Open-Meteo Weather & Air Quality ingestion across all 64 district centroids, triggered via the secret-protected cron endpoint. GitHub Actions is the backup path only (08:00 Asia/Dhaka, gated on today's ingestion not having landed yet), so the two schedulers never ingest the same day twice.
