"""Public 14-day EDSI outlook routes (Phase 3).

Aggregate/environmental data only — no report, user, or operational
detail. Compute-on-request with a 6h in-memory cache (see
app/forecast.py for the upstream call budget). Upstream failure with
no cached copy returns 503 with an empty outlook so district pages
degrade gracefully instead of crashing.
"""

import uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from flask import Blueprint, jsonify

from app.config import Config
from app.db import get_service_client
from app.forecast import (
    ATTRIBUTION,
    DISCLAIMER,
    ForecastUnavailable,
    compute_outlook,
    get_forecast_weather,
)
from app.forecast_snapshots import get_scorecard, is_missing_table_error, observed_rain_by_district
from app.rate_limit import rate_limit
from app.risk_scores import get_latest_risk_by_district

forecast_bp = Blueprint("forecast", __name__)
DHAKA_TZ = ZoneInfo("Asia/Dhaka")
DISTRICT_FIELDS = "id, district_code, name_en, name_bn, division, centroid_lat, centroid_lon"


_observed_rain = observed_rain_by_district


@forecast_bp.route("/api/districts/<district_id>/forecast", methods=["GET"])
@rate_limit(60, 60, key_prefix="forecast")
def district_forecast(district_id: str):
    try:
        uuid.UUID(str(district_id))
    except (ValueError, TypeError):
        return jsonify({"error": "District not found"}), 404
    svc = get_service_client()
    d_res = (
        svc.table("districts").select(DISTRICT_FIELDS)
        .eq("id", district_id).maybe_single().execute()
    )
    if not d_res or not d_res.data:
        return jsonify({"error": "District not found"}), 404
    district = d_res.data
    today = datetime.now(DHAKA_TZ).date()
    try:
        weather, stale = get_forecast_weather(
            [(district["centroid_lat"], district["centroid_lon"])], today
        )
    except ForecastUnavailable:
        return jsonify({
            "district": district, "outlook": [], "model_version": Config.MODEL_VERSION,
            "disclaimer": DISCLAIMER, "attribution": ATTRIBUTION,
            "error": "Forecast temporarily unavailable",
        }), 503
    observed = _observed_rain(svc, [district_id], today).get(district_id, {})
    outlook = compute_outlook(observed, weather[0]["days"], today)
    return jsonify({
        "district": district,
        "generated_at": weather[0]["fetched_at"],
        "stale": stale,
        "horizon_days": len(outlook),
        "outlook": outlook,
        "model_version": Config.MODEL_VERSION,
        "disclaimer": DISCLAIMER,
        "attribution": ATTRIBUTION,
    }), 200


@forecast_bp.route("/api/forecast/summary", methods=["GET"])
@rate_limit(60, 60, key_prefix="forecast_summary")
def forecast_summary():
    """Top rising districts over the next 14 days (chunked upstream calls, 16 locations each)."""
    svc = get_service_client()
    districts = (
        svc.table("districts").select(DISTRICT_FIELDS).order("name_en").execute().data or []
    )
    today = datetime.now(DHAKA_TZ).date()
    try:
        weather, stale = get_forecast_weather(
            [(d["centroid_lat"], d["centroid_lon"]) for d in districts], today
        )
    except ForecastUnavailable:
        return jsonify({
            "rising": [], "model_version": Config.MODEL_VERSION,
            "disclaimer": DISCLAIMER, "attribution": ATTRIBUTION,
            "error": "Forecast temporarily unavailable",
        }), 503
    observed = _observed_rain(svc, None, today)
    latest_risk = get_latest_risk_by_district(svc)
    items = []
    for district, loc_weather in zip(districts, weather):
        outlook = compute_outlook(observed.get(district["id"], {}), loc_weather["days"], today)
        scored = [o for o in outlook if o["environmental_score"] is not None]
        if not scored:
            continue
        current = (latest_risk.get(district["id"]) or {}).get("environmental_score")
        day14 = scored[-1]
        peak = max(scored, key=lambda o: o["environmental_score"])
        items.append({
            "district_id": district["id"],
            "name_en": district["name_en"],
            "name_bn": district["name_bn"],
            "division": district["division"],
            "current_score": current,
            "day14_score": day14["environmental_score"],
            "day14_risk_level": day14["risk_level"],
            "delta_14d": round(day14["environmental_score"] - current, 2)
            if current is not None else None,
            "peak_score": peak["environmental_score"],
            "peak_date": peak["date"],
            "top_driver_day14": day14["top_driver"],
            "confidence_day14": day14["confidence"],
        })
    rising = sorted(
        [i for i in items if i["delta_14d"] is not None],
        key=lambda i: i["delta_14d"], reverse=True,
    )[:10]
    return jsonify({
        "generated_at": weather[0]["fetched_at"] if weather else None,
        "stale": stale,
        "districts_count": len(items),
        "rising": rising,
        "model_version": Config.MODEL_VERSION,
        "disclaimer": DISCLAIMER,
        "attribution": ATTRIBUTION,
    }), 200


@forecast_bp.route("/api/forecast/scorecard", methods=["GET"])
@rate_limit(60, 60, key_prefix="forecast_scorecard")
def forecast_scorecard():
    """Prospective scorecard: locked outlooks vs actual stored EDSI.

    Before the forecast_snapshots table is created (owner-run SQL) this
    returns an honest not_started empty state, not an error.
    """
    svc = get_service_client()
    try:
        return jsonify(get_scorecard(svc)), 200
    except Exception as exc:
        if is_missing_table_error(exc):
            return jsonify({
                "status": "not_started",
                "snapshots_count": 0,
                "issued_dates_count": 0,
                "first_issued_date": None,
                "last_issued_date": None,
                "gap_count": 0,
                "gaps": [],
                "matured_pairs": 0,
                "overall": {"n": 0, "mae": None, "spearman": None},
                "by_horizon": [],
                "model_version": Config.MODEL_VERSION,
                "note": "Forecast logging starts after deploy and table creation; first matured scores in 14 days.",
            }), 200
        return jsonify({"error": "Scorecard temporarily unavailable"}), 503
