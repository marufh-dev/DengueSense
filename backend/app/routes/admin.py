"""Admin dashboard and system management routes."""

import hmac
import logging
from flask import Blueprint, g, jsonify, request
from app.auth import require_role
from app.config import Config
from app.db import get_service_client
from app.district_lookup import is_uuid
from app.ingestion import ingest_weather
from app.risk_scores import get_latest_risk_by_district
from app.notifications import (
    dispatch_high_risk_alerts,
    dispatch_custom_advisory,
    get_advisory_recipients_preview,
)

logger = logging.getLogger("denguesense.admin")
admin_bp = Blueprint("admin", __name__)
VALID_ROLES = {"citizen", "moderator", "admin"}


def _parse_bool(value, default=True):
    """bool("false") is True in Python; parse JSON-ish flags honestly."""
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        v = value.strip().lower()
        if v in {"true", "1", "yes", "on"}:
            return True
        if v in {"false", "0", "no", "off", ""}:
            return False
    return default


def _parse_days_back(value, default=1):
    if isinstance(value, bool):
        return default
    try:
        days = int(value)
    except (TypeError, ValueError):
        return default
    return max(1, min(14, days))


@admin_bp.route("/api/admin/overview", methods=["GET"])
@require_role("admin")
def get_admin_overview():
    svc = get_service_client()

    # Total users
    users_res = svc.table("user_profiles").select("id", count="exact").limit(1).execute()
    total_users = users_res.count or 0

    # Total reports
    reports_res = svc.table("crowd_reports").select("id", count="exact").limit(1).execute()
    total_reports = reports_res.count or 0
    pending_res = svc.table("crowd_reports").select("id", count="exact").eq("status", "PENDING").limit(1).execute()
    pending_reports = pending_res.count or 0

    # Active alert subscriptions
    subs_res = svc.table("alert_subscriptions").select("id", count="exact").eq("is_active", True).execute()
    active_subs = subs_res.count or 0

    # Ingestion logs
    logs = (
        svc.table("ingestion_logs")
        .select("id, job_name, status, districts_updated, records_upserted, missing_districts, error_summary, started_at, completed_at")
        .order("started_at", desc=True)
        .limit(5)
        .execute()
        .data
    )

    # Latest risk score count. C14: previously the newest 64 rows were
    # counted, which double-counts districts with several recent scores
    # and misses districts whose latest score is older. Use the true
    # latest row per district.
    latest_risk = get_latest_risk_by_district(svc)
    districts_with_risk = len(latest_risk)
    high_critical_count = sum(
        1 for r in latest_risk.values() if r.get("risk_level") in ("HIGH", "CRITICAL")
    )

    return jsonify({
        "overview": {
            "total_users": total_users,
            "total_reports": total_reports,
            "pending_reports": pending_reports,
            "active_alert_subs": active_subs,
            "districts_monitored": districts_with_risk,
            "high_critical_districts": high_critical_count,
            "latest_ingest": logs[0] if logs else None,
            "recent_logs": logs or [],
        }
    }), 200


@admin_bp.route("/api/admin/users", methods=["GET"])
@require_role("admin")
def list_admin_users():
    svc = get_service_client()
    profiles = []
    for page in range(10):
        batch = (svc.table("user_profiles")
            .select("id, display_name, role, created_at, updated_at")
            .order("created_at", desc=False)
            .range(page*1000, (page+1)*1000-1).execute().data) or []
        profiles.extend(batch)
        if len(batch) < 1000: break

    # Map auth email
    email_map = {}
    try:
        users_resp = svc.auth.admin.list_users()
        user_list = getattr(users_resp, "users", users_resp) or []
        for u in user_list:
            u_id = str(getattr(u, "id", ""))
            u_email = getattr(u, "email", "")
            if u_id:
                email_map[u_id] = u_email
    except Exception as exc:
        logger.warning("Could not list auth users: %s", exc)

    enriched = []
    for p in profiles:
        p_id = str(p.get("id"))
        enriched.append({
            "id": p_id,
            "display_name": p.get("display_name") or "User",
            "email": email_map.get(p_id, "—"),
            "role": p.get("role", "citizen"),
            "created_at": p.get("created_at"),
        })

    return jsonify({"users": enriched}), 200


@admin_bp.route("/api/admin/users/<user_id>/role", methods=["PATCH"])
@require_role("admin")
def update_user_role(user_id: str):
    svc = get_service_client()
    current_admin = g.current_user
    body = request.get_json(silent=True) or {}
    new_role = str(body.get("role", "")).strip().lower()

    if not is_uuid(user_id):
        return jsonify({"error": "User profile not found."}), 404
    if new_role not in VALID_ROLES:
        return jsonify({"error": f"Invalid role. Must be one of: {', '.join(sorted(VALID_ROLES))}"}), 400

    # Prevent admin from demoting themselves if they are the only admin
    if user_id == current_admin["id"] and new_role != "admin":
        admin_count_res = svc.table("user_profiles").select("id", count="exact").eq("role", "admin").execute()
        if (admin_count_res.count or len(admin_count_res.data or [])) <= 1:
            return jsonify({"error": "Cannot demote the only remaining administrator."}), 400

    update_res = (
        svc.table("user_profiles")
        .update({"role": new_role})
        .eq("id", user_id)
        .execute()
    )
    if not update_res.data:
        return jsonify({"error": "User profile not found."}), 404

    return jsonify({"user": update_res.data[0], "message": f"Role updated to {new_role}."}), 200


@admin_bp.route("/api/admin/trigger-ingest", methods=["POST"])
@require_role("admin")
def trigger_ingest():
    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict):
        body = {}
    days_back = _parse_days_back(body.get("days_back", 1), default=1)

    try:
        summary = ingest_weather(days_back=days_back, include_air_quality=True)
        return jsonify({"success": True, "summary": summary}), 200
    except Exception as exc:
        logger.exception("Manual ingestion failed: %s", exc)
        return jsonify({"error": "Manual ingestion failed. Check server logs for details."}), 500


@admin_bp.route("/api/admin/dispatch-alerts", methods=["POST"])
@require_role("admin")
def trigger_alert_dispatch():
    body = request.get_json(silent=True) or {}
    force = _parse_bool(body.get("force", True), default=True)
    try:
        stats = dispatch_high_risk_alerts(force=force)
        return jsonify({"success": True, "stats": stats}), 200
    except Exception as exc:
        logger.exception("Manual alert dispatch failed: %s", exc)
        return jsonify({"error": "Alert dispatch failed. Check server logs for details."}), 500


@admin_bp.route("/api/admin/alert-recipients-preview", methods=["GET"])
@require_role("admin")
def alert_recipients_preview():
    target_type = request.args.get("target_type", "high_risk").strip()
    # C6: district ids are UUID strings, not ints. int(...) on a UUID
    # always failed and dropped the district filter entirely.
    district_id_raw = request.args.get("district_id")
    district_id = district_id_raw.strip() if district_id_raw and district_id_raw.strip() else None
    if district_id and not is_uuid(district_id):
        return jsonify({"error": "Invalid district_id"}), 400
    try:
        preview = get_advisory_recipients_preview(target_type=target_type, district_id=district_id)
        return jsonify({"success": True, "preview": preview}), 200
    except Exception as exc:
        logger.exception("Recipients preview failed: %s", exc)
        return jsonify({"error": "Failed to preview alert recipients."}), 500


@admin_bp.route("/api/admin/dispatch-custom-alert", methods=["POST"])
@require_role("admin")
def trigger_custom_alert_dispatch():
    body = request.get_json(silent=True) or {}
    target_type = str(body.get("target_type", "high_risk")).strip()
    district_id = body.get("district_id")
    if district_id is not None:
        # C6: keep the UUID string untouched (Number()/int() on a UUID
        # yields NaN/None and silently drops the district filter).
        district_id = str(district_id).strip() or None
        if district_id and not is_uuid(district_id):
            return jsonify({"error": "Invalid district_id"}), 400
    risk_level = str(body.get("risk_level", "HIGH")).strip().upper()
    headline = str(body.get("headline", "")).strip()
    custom_message = str(body.get("custom_message", "")).strip()
    force = _parse_bool(body.get("force", True), default=True)

    if not custom_message:
        return jsonify({"error": "Custom advisory message cannot be empty."}), 400

    try:
        stats = dispatch_custom_advisory(
            target_type=target_type,
            district_id=district_id,
            risk_level=risk_level,
            headline=headline,
            custom_message=custom_message,
            force=force,
        )
        return jsonify({"success": True, "stats": stats}), 200
    except Exception as exc:
        logger.exception("Manual custom alert dispatch failed: %s", exc)
        return jsonify({"error": "Custom alert dispatch failed. Check server logs for details."}), 500


@admin_bp.route("/api/cron/daily-ingest", methods=["POST"])
def cron_daily_ingest():
    """Secret-protected endpoint for external cron schedulers (e.g. cron-job.org)."""
    expected = Config.CRON_SECRET
    if not expected:
        return jsonify({"error": "Cron endpoint is not configured"}), 503

    provided = request.headers.get("X-Cron-Secret", "").strip()
    if not provided:
        auth_header = request.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            provided = auth_header[7:].strip()

    if not provided or not hmac.compare_digest(provided, expected):
        return jsonify({"error": "Unauthorized"}), 401

    body = request.get_json(silent=True) or {}
    days_back = _parse_days_back(body.get("days_back", 3), default=3)
    notify = _parse_bool(body.get("notify", True), default=True)

    try:
        summary = ingest_weather(days_back=days_back, include_air_quality=True)
        notifications = dispatch_high_risk_alerts(force=False) if notify else None
        return jsonify({
            "success": summary.get("status") != "failed",
            "summary": summary,
            "notifications": notifications,
        }), 200
    except Exception as exc:
        logger.exception("Scheduled cron ingestion failed: %s", exc)
        return jsonify({"error": "Scheduled ingestion failed"}), 500

