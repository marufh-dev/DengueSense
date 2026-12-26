"""Public aggregate-only status route (Phase 1 public proof).

Everything returned here is an aggregate: counts, risk-tier totals, and
ingestion freshness. No individual community report, location, photo,
user, or operational error detail is ever included, so the endpoint is
safe to call without authentication.
"""

from flask import Blueprint, jsonify

from app.config import Config
from app.db import get_service_client
from app.impact import build_bulletin, get_impact_counters
from app.rate_limit import rate_limit
from app.risk_scores import get_latest_risk_by_district, get_latest_score_date

public_bp = Blueprint("public", __name__)


@public_bp.route("/api/public/status", methods=["GET"])
def public_status():
    """Aggregate system status for the public summary/status strip."""
    try:
        svc = get_service_client()

        districts = svc.table("districts").select("id").execute().data or []
        district_ids = {d["id"] for d in districts}

        latest_risk = get_latest_risk_by_district(svc)
        summary = {"LOW": 0, "MODERATE": 0, "HIGH": 0, "CRITICAL": 0, "NO DATA": 0}
        for district_id in district_ids:
            row = latest_risk.get(district_id)
            level = row["risk_level"] if row else "NO DATA"
            summary[level] = summary.get(level, 0) + 1

        log_rows = (
            svc.table("ingestion_logs")
            .select("status, districts_updated, completed_at")
            .order("started_at", desc=True)
            .limit(1)
            .execute()
            .data
            or []
        )
        latest_ingestion = log_rows[0] if log_rows else None

        # Total approved reports ever, matching the per-district counts in
        # routes/districts.py and the summary page's "(TOTAL)" label. An
        # earlier version filtered expires_at > now (active only), which
        # made this counter disagree with the district totals.
        approved = (
            svc.table("crowd_reports")
            .select("id", count="exact")
            .eq("status", "APPROVED")
            .limit(1)
            .execute()
        )

        return jsonify({
            "status": "ok",
            "database": "connected",
            "districts_count": len(district_ids),
            "districts_with_data": len(district_ids) - summary["NO DATA"],
            "risk_summary": summary,
            "approved_reports_count": approved.count or 0,
            "latest_score_date": get_latest_score_date(svc),
            "latest_ingestion": latest_ingestion,
            "model_version": Config.MODEL_VERSION,
        }), 200
    except Exception:
        return jsonify({
            "status": "degraded",
            "database": "unavailable",
            "districts_count": 0,
            "districts_with_data": 0,
            "risk_summary": {"LOW": 0, "MODERATE": 0, "HIGH": 0, "CRITICAL": 0, "NO DATA": 0},
            "approved_reports_count": 0,
            "latest_score_date": None,
            "latest_ingestion": None,
            "model_version": Config.MODEL_VERSION,
        }), 503


@public_bp.route("/api/public/impact", methods=["GET"])
@rate_limit(60, 60, key_prefix="public_impact")
def public_impact():
    """Phase 4 aggregate impact counters (live counts, zeros honest)."""
    try:
        return jsonify(get_impact_counters(get_service_client())), 200
    except Exception:
        return jsonify({"error": "Impact counters temporarily unavailable"}), 503


@public_bp.route("/api/public/bulletin/latest", methods=["GET"])
@rate_limit(60, 60, key_prefix="public_bulletin")
def public_bulletin_latest():
    """Weekly bulletin DRAFT from real data; human approval before posting."""
    try:
        return jsonify(build_bulletin(get_service_client())), 200
    except Exception:
        return jsonify({"error": "Bulletin temporarily unavailable"}), 503
