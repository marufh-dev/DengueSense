"""Data health, ingestion logs, and source provenance routes."""

from flask import Blueprint, jsonify

from app.auth import get_optional_user
from app.db import get_service_client

data_health_bp = Blueprint("data_health", __name__)


@data_health_bp.route("/api/data-health", methods=["GET"])
def get_data_health():
    """Ingestion freshness + data-source provenance.

    Anonymous callers get aggregate freshness only (latest log status,
    districts updated, completion time) plus public source provenance.
    Operational detail (error summaries, missing districts, log history)
    requires sign-in.
    """
    svc = get_service_client()
    user = get_optional_user()
    if user:
        logs = (
            svc.table("ingestion_logs")
            .select("id, job_name, status, districts_updated, records_upserted, missing_districts, error_summary, started_at, completed_at")
            .order("started_at", desc=True)
            .limit(10)
            .execute()
            .data
            or []
        )
        latest_log = logs[0] if logs else None
        recent_logs = logs
    else:
        logs = (
            svc.table("ingestion_logs")
            .select("status, districts_updated, completed_at")
            .order("started_at", desc=True)
            .limit(1)
            .execute()
            .data
            or []
        )
        latest_log = logs[0] if logs else None
        recent_logs = []
    sources = (
        svc.table("data_sources")
        .select("id, source_name, dataset_name, source_url, license, attribution, description, active")
        .order("source_name")
        .execute()
        .data
    )
    return jsonify({
        "latest_log": latest_log,
        "recent_logs": recent_logs,
        "data_sources": sources or [],
    }), 200
