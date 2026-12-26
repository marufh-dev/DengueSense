"""14-day EDSI weather-suitability outlook (Phase 3).

Compute-on-request, no tables/cron: Open-Meteo forecast (free,
non-commercial, CC BY 4.0) per district centroid, cached in memory
6h with stale-on-error. Multi-location requests are supported, so the
all-64 summary is ONE upstream call per cache window; a single-district
outlook is one call. Worst-case upstream budget if every district page
is viewed every cache window: 64 + 1 calls / 6h ~= 260/day, far under
Open-Meteo's free fair-use limit (10,000/day, 600/min).

Outlook EDSI uses the exact v1.2 scoring: rain summed over the rolling
t-28..t window (observed stored rainfall for past days + forecast
rainfall as the window rolls forward), forecast temp/RH for the day.
Missing observed history is counted and flagged via confidence, never
silently zero-filled. This is a weather-suitability outlook, NOT a
dengue case forecast; uncertainty grows with horizon.
"""

import threading
import time
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import requests

from app.config import Config
from app.risk_engine import (
    classify_risk_level,
    factor_contributions,
    humidity_suitability,
    rainfall_suitability,
    temperature_suitability,
)

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
DHAKA_TZ = ZoneInfo("Asia/Dhaka")
CACHE_TTL_SECONDS = 6 * 3600
HORIZON_DAYS = 14
DISCLAIMER = (
    "Weather-based environmental suitability outlook (EDSI v1.2), not a "
    "dengue case forecast. Uncertainty grows with horizon; see /validation "
    "for measured backtest performance."
)
ATTRIBUTION = "Weather data by Open-Meteo.com (CC BY 4.0)"

_lock = threading.Lock()
_cache: dict[str, dict[str, Any]] = {}


class ForecastUnavailable(Exception):
    pass


def _fetch_open_meteo(locations: list[tuple[float, float]], today: date) -> list[dict[str, Any]]:
    """One multi-location request for t+1..t+14. Returns per-location daily dicts."""
    params = {
        "latitude": ",".join(str(lat) for lat, _ in locations),
        "longitude": ",".join(str(lon) for _, lon in locations),
        "daily": "temperature_2m_mean,relative_humidity_2m_mean,precipitation_sum",
        "start_date": (today + timedelta(days=1)).isoformat(),
        "end_date": (today + timedelta(days=HORIZON_DAYS)).isoformat(),
        "timezone": "Asia/Dhaka",
    }
    resp = requests.get(FORECAST_URL, params=params, timeout=20)
    resp.raise_for_status()
    payload = resp.json()
    if isinstance(payload, dict):
        payload = [payload]
    if len(payload) != len(locations):
        raise ForecastUnavailable("Open-Meteo returned unexpected location count")
    out = []
    for loc in payload:
        daily = loc.get("daily") or {}
        days = []
        for i, dstr in enumerate(daily.get("time") or []):
            days.append({
                "date": dstr,
                "temp_mean": (daily.get("temperature_2m_mean") or [None] * 99)[i],
                "humidity_mean": (daily.get("relative_humidity_2m_mean") or [None] * 99)[i],
                "rainfall_mm": (daily.get("precipitation_sum") or [None] * 99)[i],
            })
        out.append({"days": days, "fetched_at": datetime.now(DHAKA_TZ).isoformat()})
    return out


def get_forecast_weather(
    locations: list[tuple[float, float]], today: date | None = None
) -> tuple[list[dict[str, Any]], bool]:
    """Cached forecast weather. Returns (per-location days, stale_flag).

    Raises ForecastUnavailable only when there is no cached copy at all
    and the upstream call fails.
    """
    today = today or datetime.now(DHAKA_TZ).date()
    key = f"{today.isoformat()}|" + ";".join(f"{lat:.4f},{lon:.4f}" for lat, lon in locations)
    now = time.monotonic()
    with _lock:
        entry = _cache.get(key)
        if entry and now - entry["stored_at"] < CACHE_TTL_SECONDS:
            return entry["data"], False
    try:
        data = _fetch_open_meteo(locations, today)
    except Exception as exc:
        with _lock:
            entry = _cache.get(key)
        if entry:
            return entry["data"], True
        raise ForecastUnavailable(str(exc)) from exc
    with _lock:
        # Bound cache size (district entries + summary entry).
        if len(_cache) > 200:
            _cache.clear()
        _cache[key] = {"data": data, "stored_at": now}
    return data, False


def _confidence(observed_days: int, window_days: int, horizon: int) -> str:
    coverage = observed_days / window_days if window_days else 0
    if coverage >= 0.85 and horizon <= 7:
        return "high"
    if coverage >= 0.5 and horizon <= 10:
        return "medium"
    return "low"


def compute_outlook(
    observed_rain_by_date: dict[str, float],
    forecast_days: list[dict[str, Any]],
    today: date,
) -> list[dict[str, Any]]:
    """Pure outlook math: rolling t-28..t rain window, v1.2 scoring."""
    lag = Config.RAINFALL_LAG_DAYS
    forecast_rain = {
        d["date"]: d["rainfall_mm"] for d in forecast_days if d.get("rainfall_mm") is not None
    }
    outlook = []
    for horizon, fday in enumerate(forecast_days[:HORIZON_DAYS], start=1):
        fdate = date.fromisoformat(fday["date"])
        window = [fdate - timedelta(days=lag - i) for i in range(lag + 1)]
        rain_sum = 0.0
        observed_days = forecast_days_in_window = missing_days = 0
        for wday in window:
            key = wday.isoformat()
            if wday <= today and key in observed_rain_by_date:
                rain_sum += observed_rain_by_date[key]
                observed_days += 1
            elif key in forecast_rain:
                rain_sum += forecast_rain[key]
                forecast_days_in_window += 1
            else:
                missing_days += 1
        temp, rh = fday.get("temp_mean"), fday.get("humidity_mean")
        if temp is None or rh is None or (observed_days + forecast_days_in_window) == 0:
            outlook.append({
                "date": fday["date"], "horizon_days": horizon,
                "environmental_score": None, "risk_level": "NO DATA",
                "factor_contributions": None, "top_driver": None,
                "inputs": {"temp_mean_c": temp, "humidity_mean_pct": rh,
                           "cumulative_rainfall_window_mm": None},
                "observed_rain_days": observed_days, "missing_rain_days": missing_days,
                "confidence": "low",
            })
            continue
        s_r = rainfall_suitability(rain_sum)
        s_t = temperature_suitability(temp)
        s_h = humidity_suitability(rh)
        score = round(min(100.0, max(0.0, 100.0 * (
            Config.ENV_WEIGHT_RAINFALL * s_r
            + Config.ENV_WEIGHT_TEMPERATURE * s_t
            + Config.ENV_WEIGHT_HUMIDITY * s_h
        ))), 2)
        contributions = factor_contributions(s_r, s_t, s_h)
        outlook.append({
            "date": fday["date"],
            "horizon_days": horizon,
            "environmental_score": score,
            "risk_level": classify_risk_level(score),
            "factor_contributions": contributions,
            "top_driver": max(contributions, key=contributions.get),
            "inputs": {
                "temp_mean_c": temp,
                "humidity_mean_pct": rh,
                "forecast_rainfall_mm": fday.get("rainfall_mm"),
                "cumulative_rainfall_window_mm": round(rain_sum, 2),
                "rain_window_lag_days": lag,
            },
            "observed_rain_days": observed_days,
            "forecast_rain_days": forecast_days_in_window,
            "missing_rain_days": missing_days,
            "confidence": _confidence(observed_days, lag + 1, horizon),
        })
    return outlook
