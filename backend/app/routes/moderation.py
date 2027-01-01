"""Moderator and administrator report review routes."""

import logging
from flask import Blueprint, g, jsonify, request
from app.auth import require_role
from app.db import get_service_client
from app.district_lookup import is_uuid
from app.ingestion import recompute_risk_scores

moderation_bp = Blueprint("moderation", __name__)
logger = logging.getLogger("denguesense.moderation")


@moderation_bp.route("/api/moderation/reports", methods=["GET"])
@require_role("moderator", "admin")
def list_moderation_reports():
    svc = get_service_client()
    status_filter = request.args.get("status", "PENDING").strip().upper()
    priority_filter = request.args.get("priority", "").strip().upper()
    query = svc.table("crowd_reports").select(
        "id, user_id, district_id, report_type, latitude, longitude, description, photo_path, status, is_rain_event, congestion_level, priority, moderator_notes, expires_at, created_at, districts(name_en, name_bn, division)"
    )
    # Invalid filters must not silently drop the filter and return
    # every report (incl. raw coords) to the moderator queue.
    if status_filter not in {"PENDING", "APPROVED", "REJECTED", "EXPIRED", "ALL"}:
        return jsonify({"error": "Invalid status filter"}), 400
    if priority_filter not in {"", "ALL", "STANDARD", "HIGH_WATERLOGGING_ALERT"}:
        return jsonify({"error": "Invalid priority filter"}), 400
    if status_filter != "ALL":
        query = query.eq("status", status_filter)
    if priority_filter in {"STANDARD", "HIGH_WATERLOGGING_ALERT"}:
        query = query.eq("priority", priority_filter)
    res = query.order("created_at", desc=True).limit(100).execute()
    return jsonify({"reports": res.data or []}), 200


@moderation_bp.route("/api/moderation/reports/<report_id>", methods=["POST"])
@require_role("moderator", "admin")
def moderate_report(report_id: str):
    svc = get_service_client()
    moderator = g.current_user
    body = request.get_json(silent=True) or {}
    action = str(body.get("action", "")).strip().upper()
    notes = str(body.get("notes", "")).strip()[:500]

    if action not in {"APPROVE", "REJECT"}:
        return jsonify({"error": "action must be APPROVE or REJECT"}), 400

    if not is_uuid(report_id):
        return jsonify({"error": "Report not found"}), 404
    rep = svc.table("crowd_reports").select("id, status, district_id").eq("id", report_id).maybe_single().execute()
    if not rep or not rep.data:
        return jsonify({"error": "Report not found"}), 404

    prev_status = rep.data["status"]
    new_status = "APPROVED" if action == "APPROVE" else "REJECTED"

    # Retest fix (bug 6): decided reports must not be re-decided. The
    # moderation page used to show APPROVE/REJECT on APPROVED reports,
    # and re-approving silently wrote a duplicate audit-history row.
    if prev_status != "PENDING":
        return jsonify({
            "error": f"Report has already been decided ({prev_status})."
        }), 409

    updated = svc.table("crowd_reports").update({
        "status": new_status, "moderator_notes": notes or None,
    }).eq("id", report_id).eq("status", "PENDING").execute()
    if not updated.data:
        return jsonify({"error": "Report has already been decided."}), 409

    svc.table("moderation_audit_history").insert({
        "report_id": report_id,
        "moderator_id": moderator["id"],
        "previous_status": prev_status,
        "new_status": new_status,
        "notes": notes or None,
    }).execute()

    # Update community signal scores
    risk_warning = None
    try:
        recompute_risk_scores()
    except Exception as exc:
        # C21: previously a bare `except: pass` hid recompute failures,
        # so the moderator saw success even though the community signal
        # had not updated. Log it and surface a warning in the response.
        logger.exception("Risk recompute failed after moderating report %s", report_id)
        risk_warning = (
            "Report status was updated, but risk scores could not be "
            "refreshed. Do not retry this moderation action (already decided); "
            "trigger ingestion again from Admin."
        )

    response = {
        "report_id": report_id,
        "previous_status": prev_status,
        "new_status": new_status,
    }
    if risk_warning:
        response["risk_recompute_warning"] = risk_warning
    return jsonify(response), 200
