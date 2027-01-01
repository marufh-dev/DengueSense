"""Districts, environmental suitability risk, and historical weather routes."""

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from flask import Blueprint, jsonify, request
from app.auth import get_optional_user
from app.config import Config
from app.db import get_service_client
from app.district_lookup import resolve_district
from app.risk_scores import get_latest_risk_by_district, normalize_risk_row

_DISTRICT_FIELDS = (
    "id, district_code, name_en, name_bn, division, "
    "centroid_lat, centroid_lon, area_sq_km"
)

districts_bp = Blueprint("districts", __name__)
DHAKA_TZ = ZoneInfo("Asia/Dhaka")


@districts_bp.route("/api/districts", methods=["GET"])
def list_districts():
    svc = get_service_client()
    division = request.args.get("division", "").strip()
    query = svc.table("districts").select(
        "id, district_code, name_en, name_bn, division, centroid_lat, centroid_lon, area_sq_km"
    ).order("name_en")
    if division:
        query = query.eq("division", division)
    res = query.execute()
    return jsonify({"districts": res.data, "count": len(res.data)}), 200


@districts_bp.route("/api/districts/risk", methods=["GET"])
def list_districts_risk():
    svc = get_service_client()
    districts = (
        svc.table("districts")
        .select("id, district_code, name_en, name_bn, division, centroid_lat, centroid_lon, area_sq_km")
        .order("name_en")
        .execute()
        .data
    )

    # Latest risk score per district. C13: previously this fetched only
    # the newest 200 rows and de-duplicated, so any district whose latest
    # score was older than the newest 200 rows showed as "NO DATA".
    # get_latest_risk_by_district paginates until every district has a row.
    latest_risk = get_latest_risk_by_district(svc)

    # Count active approved reports per district (expired excluded,
    # matching /api/reports active_total).
    reports = (
        svc.table("crowd_reports")
        .select("district_id, report_type")
        .eq("status", "APPROVED")
        .gt("expires_at", datetime.now(timezone.utc).isoformat())
        .execute()
        .data
    )
    report_counts: dict[str, int] = {}
    for rep in reports:
        did = rep["district_id"]
        report_counts[did] = report_counts.get(did, 0) + 1

    items = []
    summary = {"LOW": 0, "MODERATE": 0, "HIGH": 0, "CRITICAL": 0, "NO DATA": 0}
    for d in districts:
        rk = latest_risk.get(d["id"])
        level = rk["risk_level"] if rk else "NO DATA"
        summary[level] = summary.get(level, 0) + 1
        items.append({
            **d,
            "environmental_score": rk["environmental_score"] if rk else None,
            "community_signal_score": rk["community_signal_score"] if rk else 0,
            "risk_level": level,
            "score_date": rk["score_date"] if rk else None,
            "score_explanation": rk["score_explanation"] if rk else {"status": "NO DATA"},
            "approved_reports_count": report_counts.get(d["id"], 0),
        })

    return jsonify({
        "districts": items,
        "total_districts": len(items),
        "summary": summary,
        "model_version": Config.MODEL_VERSION,
    }), 200


@districts_bp.route("/api/districts/<district_id>", methods=["GET"])
def get_district_detail(district_id: str):
    # UUID or name slug (/api/districts/dhaka); unknown ids are 404,
    # never a PostgREST UUID-cast 500 (C4).
    svc = get_service_client()
    district = resolve_district(svc, district_id, _DISTRICT_FIELDS)
    if not district:
        return jsonify({"error": "District not found"}), 404
    district_id = district["id"]  # resolved UUID for downstream queries

    risk_res = (
        svc.table("daily_risk_scores")
        .select("*")
        .eq("district_id", district_id)
        .order("score_date", desc=True)
        .limit(1)
        .execute()
    )
    weather_res = (
        svc.table("daily_weather_metrics")
        .select("recorded_date, observation_type, temp_mean, temp_max, temp_min, humidity_mean, rainfall_mm, wind_speed, soil_moisture")
        .eq("district_id", district_id)
        .order("recorded_date", desc=True)
        .limit(1)
        .execute()
    )
    aq_res = (
        svc.table("air_quality_metrics")
        .select("recorded_date, pm2_5, pm10, european_aqi, us_aqi")
        .eq("district_id", district_id)
        .order("recorded_date", desc=True)
        .limit(1)
        .execute()
    )
    # Phase 1 privacy gate: individual community reports (description +
    # generalized coordinates) are signed-in only. Anonymous callers get
    # the aggregate count, never report-level fields.
    user = get_optional_user()
    if user:
        reports_res = (
            svc.table("crowd_reports")
            .select("id, report_type, generalized_lat, generalized_lon, description, status, is_rain_event, congestion_level, priority, created_at, expires_at")
            .eq("district_id", district_id)
            .eq("status", "APPROVED")
            .gt("expires_at", datetime.now(timezone.utc).isoformat())
            .order("created_at", desc=True)
            .limit(20)
            .execute()
        )
        approved_reports = reports_res.data or []
        approved_reports_count = len(approved_reports)
    else:
        count_res = (
            svc.table("crowd_reports")
            .select("id", count="exact")
            .eq("district_id", district_id)
            .eq("status", "APPROVED")
            .gt("expires_at", datetime.now(timezone.utc).isoformat())
            .limit(1)
            .execute()
        )
        approved_reports = []
        approved_reports_count = count_res.count or 0

    return jsonify({
        "district": district,
        # Tier re-derived from the score (60/70/95), not the stored label.
        "latest_risk": normalize_risk_row(risk_res.data[0]) if risk_res.data else None,
        "latest_weather": weather_res.data[0] if weather_res.data else None,
        "latest_air_quality": aq_res.data[0] if aq_res.data else None,
        "approved_reports": approved_reports,
        "approved_reports_count": approved_reports_count,
    }), 200


def _dedupe_weather_by_date(rows: list[dict]) -> list[dict]:
    """Collapse weather rows to one per recorded_date.

    Retest fix (bug 4): the same date can appear twice — once as a
    'reanalysis' row and once as the 'current' observation — so charts
    plotted duplicate x-values and the visible span looked shorter than
    the data. Prefer the 'current' observation when both exist.
    """
    best: dict[str, dict] = {}
    for row in rows or []:
        date = row.get("recorded_date")
        if not date:
            continue
        existing = best.get(date)
        if existing is None or row.get("observation_type") == "current":
            best[date] = row
    return [best[date] for date in sorted(best)]


@districts_bp.route("/api/districts/<district_id>/history", methods=["GET"])
def get_district_history(district_id: str):
    svc = get_service_client()
    district = resolve_district(svc, district_id, "id, name_en")
    if not district:
        return jsonify({"error": "District not found"}), 404
    district_id = district["id"]

    try:
        days = int(request.args.get("days", "30"))
    except ValueError:
        days = 30
    days = max(7, min(180, days))
    # Inclusive gte window: days=30 means today + previous 29 dates,
    # not 31 dates (today-30 .. today).
    since = (datetime.now(DHAKA_TZ).date() - timedelta(days=days - 1)).isoformat()

    weather = (
        svc.table("daily_weather_metrics")
        .select("recorded_date, observation_type, temp_mean, temp_max, temp_min, humidity_mean, rainfall_mm, wind_speed, soil_moisture")
        .eq("district_id", district_id)
        .gte("recorded_date", since)
        .order("recorded_date", desc=False)
        .execute()
        .data
    )
    # Retest fix (bug 4): one row per date, 'current' wins over 'reanalysis'.
    weather = _dedupe_weather_by_date(weather)
    aq = (
        svc.table("air_quality_metrics")
        .select("recorded_date, pm2_5, pm10, european_aqi, us_aqi")
        .eq("district_id", district_id)
        .gte("recorded_date", since)
        .order("recorded_date", desc=False)
        .execute()
        .data
    )
    risk = (
        svc.table("daily_risk_scores")
        .select("score_date, environmental_score, community_signal_score, risk_level")
        .eq("district_id", district_id)
        .gte("score_date", since)
        .order("score_date", desc=False)
        .execute()
        .data
    )

    def _span(rows, key):
        dates = [r.get(key) for r in (rows or []) if r.get(key)]
        return {"first": min(dates), "last": max(dates), "days": len(dates)} if dates else None

    return jsonify({
        "district": district,
        "days": days,
        "weather_history": weather,
        "air_quality_history": aq,
        "risk_history": [normalize_risk_row(r) for r in (risk or [])],
        # Retest fix (bug 4): tell the frontend the actual coverage, so a
        # 30/90-day request over sparse data (risk scores exist only for
        # the days ingestion ran) never silently reads as a full range.
        "coverage": {
            "weather": _span(weather, "recorded_date"),
            "air_quality": _span(aq, "recorded_date"),
            "risk": _span(risk, "score_date"),
        },
    }), 200
