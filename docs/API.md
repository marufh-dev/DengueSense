# DengueSense Public API

Base URL: `https://denguesense-api.onrender.com`

All endpoints below are public, read-only, and aggregate/environmental
only. No individual community report, photo, user, or operational error
detail is ever returned without authentication. EDSI is an
environmental suitability index (0–100), **not** a dengue case forecast
or infection probability. Measured backtest performance, including
where EDSI loses to baselines, is published at `/validation` on the
website and in `validation/README.md`.

Model: `v1.2-recall-calibrated` — rain 0.50 / temperature 0.25 /
humidity 0.25, rainfall summed over t−28..t, tiers LOW <60,
MODERATE 60–69.9, HIGH 70–94.9, CRITICAL ≥95.

## Rate limits & fair use

- Forecast endpoints: 60 requests/minute per IP (HTTP 429 beyond that).
- Outlooks are computed on request and cached server-side for 6 hours;
  the all-district summary is 4 chunked upstream weather calls
  (16 locations each) per cache window. Please cache responses on your side too and do not poll
  faster than hourly — scores change at most daily (07:00 Asia/Dhaka
  ingestion) and outlooks at most every 6 hours.
- Weather data by [Open-Meteo.com](https://open-meteo.com) under
  CC BY 4.0; attribution is required if you redistribute it.
- Upstream routing note (2026-12-26): the API host's shared egress IP
  exhausted Open-Meteo's free daily quota through other tenants
  (HTTP 429 "Daily API request limit exceeded"), so forecast weather
  fetches route through a Vercel serverless proxy
  (`frontend/api/weather-proxy.js`, Bangladesh-bounds + 16-location
  validated, 6h edge cache). Backend default proxy URL is in
  `backend/app/forecast.py`; override with `FORECAST_PROXY_URL`
  (empty string = direct Open-Meteo, e.g. local dev). Daily ingestion
  (archive + forecast + air-quality) routes the same way through
  `frontend/api/open-meteo-proxy.js` — fixed mode enum
  (`archive|forecast|air`, never a client-supplied host), allowlisted
  parameters/variables, Bangladesh bounds, 16-location cap, edge cache
  (archive 24h, forecast/air 1h); override with
  `OPEN_METEO_PROXY_URL` (empty string = direct).
- Validation dataset: "Daily District-Level Dengue Dataset of
  Bangladesh" (Kaggle, CC BY-SA 4.0), DGHS-sourced admissions; see
  `validation/README.md` for citation and cross-checks.

## Endpoints

### `GET /api/public/status`
Aggregate system status: district counts, risk-tier totals, latest
ingestion, model version, total approved reports.

### `GET /api/public/impact`
Phase 4 aggregate impact counters, counted live from system records
at request time (60/min/IP): `districts_covered`,
`alert_subscribers` (distinct active subscribers — no emails/chat
ids), `alert_subscriptions`, `subscriber_districts`,
`alerts_delivered` (notification_history rows with status `sent`,
recorded only on genuine delivery), `verified_reports` (approved
community reports), `districts_with_verified_reports`,
`forecasts_locked` (forecast_snapshots rows; 0 with a note before
the table exists), `days_live`, `ingestion_success_days`,
`ingestion_streak_days`, `first/latest_ingestion_date`, `basis`,
`model_version`, `notes`. Zeros are honest zeros — no estimates.

### `GET /api/public/bulletin/latest`
Weekly bulletin **draft** generated from real data (60/min/IP):
top-5 highest-suitability districts with tiers and 7-day change
(when score history exists), biggest 14-day risers, tier counts,
prevention actions, validation one-liner (AUC 0.736, held-out
2025–2026 DGHS admissions), impact snapshot, and ready-to-paste
`text_en` / `text_bn`. Always `status: "draft"` with
`requires_human_approval: true` — nothing is auto-posted anywhere.
Missing inputs (no week-ago scores, outlook upstream down) degrade
to explicit `notes`, never invented numbers.

### `GET /api/districts`
All 64 districts. Optional `?division=<name>` filter.
Returns `{districts: [{id, district_code, name_en, name_bn, division,
centroid_lat, centroid_lon, area_sq_km}], count}`.

### `GET /api/districts/risk`
Latest EDSI per district with `score_explanation`, including Phase 3
why-high fields:

```json
{
  "environmental_score": 64.2,
  "risk_level": "MODERATE",
  "score_explanation": {
    "model_version": "v1.2-recall-calibrated",
    "weights": {"rainfall": 0.5, "temperature": 0.25, "humidity": 0.25},
    "components": {
      "temperature_suitability": 0.61,
      "humidity_suitability": 0.93,
      "rainfall_suitability": 0.72
    },
    "factor_contributions": {"rainfall": 36.0, "temperature": 15.25, "humidity": 23.25},
    "why_high": {"top_driver": "rainfall", "factor_contributions": {"rainfall": 36.0, "temperature": 15.25, "humidity": 23.25}},
    "inputs": {
      "latest_temp_c": 26.4,
      "latest_humidity_pct": 84,
      "cumulative_rainfall_window_mm": 132.5,
      "rain_window_lag_days": 28,
      "rainfall_observation_days": 29
    },
    "data_freshness_date": "2026-12-26"
  }
}
```

`factor_contributions` are additive points per factor
(weight × suitability × 100) and sum to the score (±rounding).

### `GET /api/districts/{id}`
District detail: latest risk, weather, air quality, and approved-report
**count** for anonymous callers (report details require sign-in).
Non-UUID or unknown ids return 404.

### `GET /api/districts/{id}/history?days=30`
Weather / air-quality / risk history (`days` clamped to 7–180) with a
`coverage` object stating the actual first/last dates present.

### `GET /api/districts/{id}/forecast`
14-day weather-based EDSI outlook (t+1..t+14, Asia/Dhaka). The rolling
28-day rainfall window combines observed stored rainfall for past days
with Open-Meteo forecast rainfall as the window rolls; temperature and
humidity come from the forecast day. Missing observed history is
counted (`missing_rain_days`) and reflected in `confidence`
(`high`/`medium`/`low`) — never silently zero-filled. If the upstream
forecast is unavailable and no cached copy exists, returns HTTP 503
with an empty `outlook` array; a stale cached copy is served with
`"stale": true` instead of failing.

Example day object (real shape; values illustrative):

```json
{
  "district": {"id": "…", "name_en": "Dhaka", "name_bn": "ঢাকা"},
  "generated_at": "2026-12-26T12:03:49+06:00",
  "stale": false,
  "horizon_days": 14,
  "outlook": [
    {
      "date": "2026-12-27",
      "horizon_days": 1,
      "environmental_score": 41.3,
      "risk_level": "LOW",
      "factor_contributions": {"rainfall": 9.0, "temperature": 9.11, "humidity": 23.17},
      "top_driver": "humidity",
      "inputs": {
        "temp_mean_c": 20.1,
        "humidity_mean_pct": 83,
        "forecast_rainfall_mm": 0.0,
        "cumulative_rainfall_window_mm": 18.4,
        "rain_window_lag_days": 28
      },
      "observed_rain_days": 28,
      "forecast_rain_days": 1,
      "missing_rain_days": 0,
      "confidence": "high"
    }
  ],
  "model_version": "v1.2-recall-calibrated",
  "disclaimer": "Weather-based environmental suitability outlook (EDSI v1.2), not a dengue case forecast. Uncertainty grows with horizon; see /validation for measured backtest performance.",
  "attribution": "Weather data by Open-Meteo.com (CC BY 4.0)"
}
```

### `GET /api/forecast/summary`
Top 10 districts by projected EDSI change at day 14 vs the current
score, computed for all 64 districts in chunked upstream weather calls (16 locations each) per
6-hour cache window:

```json
{
  "districts_count": 64,
  "rising": [
    {
      "district_id": "…", "name_en": "…", "name_bn": "…", "division": "…",
      "current_score": 38.1, "day14_score": 52.6, "day14_risk_level": "LOW",
      "delta_14d": 14.5, "peak_score": 55.0, "peak_date": "2027-01-05",
      "top_driver_day14": "rainfall", "confidence_day14": "medium"
    }
  ],
  "model_version": "v1.2-recall-calibrated",
  "disclaimer": "…",
  "attribution": "Weather data by Open-Meteo.com (CC BY 4.0)"
}
```

### `GET /api/forecast/scorecard`
Prospective scorecard: every successful daily ingestion locks that
day's all-64 14-day outlook immutably (first write wins; stale
forecasts are never locked). This endpoint returns aggregate counts,
issue-date range/gaps, and — for target dates that have passed —
locked score vs actual stored EDSI: MAE and Spearman ρ overall and
by horizon (`spearman` is `null` below n=10). Before logging starts
(deploy + owner-run table SQL in
`docs/sql/2026-12-26-forecast-snapshots.sql`) it returns
`"status": "not_started"` with zero counts; first matured scores
appear 14 days after logging begins. DGHS admission scoring follows
when admissions data for the target period exists.

```json
{
  "status": "ok",
  "snapshots_count": 12544,
  "issued_dates_count": 14,
  "first_issued_date": "2026-12-27",
  "last_issued_date": "2027-01-09",
  "gap_count": 0,
  "gaps": [],
  "matured_pairs": 64,
  "overall": {"n": 64, "mae": 4.21, "spearman": 0.83},
  "by_horizon": [{"horizon_days": 1, "n": 64, "mae": 4.21, "spearman": 0.83}],
  "model_version": "v1.2-recall-calibrated",
  "note": "Locked outlook scores vs actual stored EDSI on the target date. ..."
}
```

### `GET /api/reports`
Anonymous: aggregate counts only. Report-level fields require sign-in.

### `GET /api/health`
Service/database health and district count.

## Errors
JSON `{"error": "…"}` with 404 (unknown district/route), 429 (rate
limit), or 503 (forecast/status temporarily unavailable, with an
empty-but-well-formed payload where documented above).
