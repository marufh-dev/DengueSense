"""Community reporting, voting, and private photo signed-URL routes."""

import math
import uuid
from datetime import datetime, timedelta, timezone
from flask import Blueprint, g, jsonify, request
from app.auth import get_optional_user, require_auth
from app.db import get_service_client
from app.district_lookup import is_uuid, resolve_district
from app.rate_limit import rate_limit

reports_bp = Blueprint("reports", __name__)

VALID_REPORT_TYPES = {
    "WATERLOGGING",
    "STAGNANT_WATER",
    "MOSQUITO_ACTIVITY",
    "SUSPECTED_DENGUE_REPORT",
}
ALLOWED_MIME_TYPES = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}
MAX_PHOTO_BYTES = 5 * 1024 * 1024  # 5 MB

def _detect_image_mime(raw: bytes) -> str | None:
    if raw.startswith(b"\xff\xd8\xff"): return "image/jpeg"
    if raw.startswith(b"\x89PNG\r\n\x1a\n"): return "image/png"
    if len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP": return "image/webp"
    return None
# C7: a report pin must lie (roughly) inside its selected district. District
# boundaries are irregular, so the check is centroid distance vs the
# district's equivalent radius from its area, plus a 30 km buffer for
# border pins and rounded (generalized) coordinates.
_PIN_BUFFER_KM = 30.0
_PIN_MAX_DISTANCE_KM = 75.0  # fallback when the district has no area
_PIN_DISTANCE_CAP_KM = 90.0  # largest district needs ~74 km; cap bad area data
# Plausible Bangladesh envelope (actual extent ~20.6-26.6N, 88.0-92.7E,
# with a small margin for border/coastal pins and rounded coords).
_BD_LAT_RANGE = (20.3, 26.8)
_BD_LON_RANGE = (87.9, 92.8)


def _coordinates_within_bangladesh(lat: float, lon: float) -> bool:
    return (
        math.isfinite(lat)
        and math.isfinite(lon)
        and _BD_LAT_RANGE[0] <= lat <= _BD_LAT_RANGE[1]
        and _BD_LON_RANGE[0] <= lon <= _BD_LON_RANGE[1]
    )


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon / 2) ** 2
    )
    return 2 * r * math.asin(math.sqrt(a))


def _pin_within_district(
    lat: float,
    lon: float,
    centroid_lat: float | None,
    centroid_lon: float | None,
    area_sq_km: float | None,
) -> bool:
    if centroid_lat is None or centroid_lon is None:
        return True  # cannot validate without a centroid; do not block
    try:
        centroid_lat, centroid_lon = float(centroid_lat), float(centroid_lon)
    except (TypeError, ValueError):
        return True
    if not (math.isfinite(centroid_lat) and math.isfinite(centroid_lon)):
        return True
    allowed = _PIN_MAX_DISTANCE_KM
    if area_sq_km:
        try:
            area = float(area_sq_km)
            if math.isfinite(area) and area > 0:
                allowed = math.sqrt(area / math.pi) + _PIN_BUFFER_KM
        except (TypeError, ValueError):
            pass
    allowed = min(allowed, _PIN_DISTANCE_CAP_KM)
    return _haversine_km(lat, lon, centroid_lat, centroid_lon) <= allowed


@reports_bp.route("/api/reports", methods=["GET"])
def list_reports():
    """Return paginated approved community reports (plus own reports if authenticated).

    Phase 1 privacy gate: anonymous callers receive aggregates only
    (total + counts by type) — never individual descriptions,
    coordinates, or photo flags. Report-level rows require sign-in;
    signed-in responses expose generalized coordinates only (never raw
    residential coords).
    """
    svc = get_service_client()
    user = get_optional_user()
    if not user:
        if request.args.get("mine", "").lower() == "true":
            return jsonify({"error": "Authentication required"}), 401
        rows = (
            svc.table("crowd_reports")
            .select("report_type")
            .eq("status", "APPROVED")
            .gt("expires_at", datetime.now(timezone.utc).isoformat())
            .execute()
            .data
            or []
        )
        by_type: dict[str, int] = {}
        for row in rows:
            by_type[row["report_type"]] = by_type.get(row["report_type"], 0) + 1
        approved_total = svc.table("crowd_reports").select("id", count="exact").eq("status", "APPROVED").limit(1).execute().count or 0
        return jsonify({
            "reports": [],
            "total": len(rows),
            "active_total": len(rows),
            "total_approved": approved_total,
            "by_type": by_type,
            "aggregate_only": True,
            "page": 1,
            "limit": 0,
        }), 200
    district_id = request.args.get("district_id", "").strip()
    report_type = request.args.get("report_type", "").strip()
    priority = request.args.get("priority", "").strip().upper()
    mine = request.args.get("mine", "").lower() == "true"

    try:
        page = max(1, int(request.args.get("page", "1")))
        limit = max(1, min(50, int(request.args.get("limit", "20"))))
    except ValueError:
        page, limit = 1, 20

    offset = (page - 1) * limit
    query = svc.table("crowd_reports").select(
        "id, district_id, report_type, generalized_lat, generalized_lon, description, photo_path, status, is_rain_event, congestion_level, priority, expires_at, created_at, districts(name_en, name_bn, division)",
        count="exact",
    )

    if mine and user:
        query = query.eq("user_id", user["id"])
    else:
        query = query.eq("status", "APPROVED").gt("expires_at", datetime.now(timezone.utc).isoformat())

    if district_id:
        if not is_uuid(district_id):
            return jsonify({"error": "Invalid district_id"}), 400
        query = query.eq("district_id", district_id)
    if report_type and report_type in VALID_REPORT_TYPES:
        query = query.eq("report_type", report_type)
    if priority in {"STANDARD", "HIGH_WATERLOGGING_ALERT"}:
        query = query.eq("priority", priority)

    res = query.order("created_at", desc=True).range(offset, offset + limit - 1).execute()
    rows = res.data or []

    # Attach vote counts
    report_ids = [r["id"] for r in rows]
    vote_totals: dict[str, int] = {}
    if report_ids:
        votes = svc.table("report_votes").select("report_id, vote").in_("report_id", report_ids).execute().data
        for v in votes:
            rid = v["report_id"]
            vote_totals[rid] = vote_totals.get(rid, 0) + int(v["vote"])

    items = []
    for r in rows:
        items.append({
            "id": r["id"],
            "district_id": r["district_id"],
            "district_name": (r.get("districts") or {}).get("name_en"),
            "district_name_bn": (r.get("districts") or {}).get("name_bn"),
            "division": (r.get("districts") or {}).get("division"),
            "report_type": r["report_type"],
            "latitude": r["generalized_lat"],
            "longitude": r["generalized_lon"],
            "description": r["description"],
            "has_photo": bool(r.get("photo_path")),
            "status": r["status"],
            "is_rain_event": bool(r.get("is_rain_event", False)),
            "congestion_level": r.get("congestion_level") or "NONE",
            "priority": r.get("priority") or "STANDARD",
            "is_high_waterlogging_alert": (r.get("priority") or "STANDARD") == "HIGH_WATERLOGGING_ALERT",
            "votes": vote_totals.get(r["id"], 0),
            "expires_at": r["expires_at"],
            "created_at": r["created_at"],
        })

    return jsonify({
        "reports": items,
        "page": page,
        "limit": limit,
        "total": res.count or len(items),
    }), 200


@reports_bp.route("/api/reports", methods=["POST"])
@require_auth
@rate_limit(max_requests=5, window_seconds=3600, key_prefix="create_report")
def create_report():
    """Submit a new community report (supports JSON or multipart/form-data with photo)."""
    svc = get_service_client()
    user = g.current_user

    if request.content_type and "multipart/form-data" in request.content_type:
        data = request.form
        photo_file = request.files.get("photo")
    else:
        data = request.get_json(silent=True) or {}
        photo_file = None

    district_id = str(data.get("district_id", "")).strip()
    report_type = str(data.get("report_type", "")).strip().upper()
    description = str(data.get("description", "")).strip()

    if report_type not in VALID_REPORT_TYPES:
        return jsonify({"error": "Invalid report_type"}), 400
    if not (10 <= len(description) <= 1000):
        return jsonify({"error": "Description must be between 10 and 1000 characters"}), 400

    try:
        lat = float(data.get("latitude"))
        lon = float(data.get("longitude"))
    except (TypeError, ValueError):
        return jsonify({"error": "Valid latitude and longitude are required"}), 400

    if not _coordinates_within_bangladesh(lat, lon):
        return jsonify({"error": "Coordinates must be within Bangladesh"}), 400

    # Verify district exists. Accepts a UUID or a name slug; an
    # unresolvable id is a clean 400, never a PostgREST UUID-cast 500.
    district = resolve_district(
        svc, district_id, "id, name_en, centroid_lat, centroid_lon, area_sq_km"
    )
    if not district:
        return jsonify({"error": "Invalid district_id"}), 400
    district_id = district["id"]

    # C7: the pin must lie inside the selected district. Previously only
    # "inside Bangladesh" was checked, so a Bagerhat-area pin could be
    # filed under Dhaka (~150 km away) and feed Dhaka's community signal.
    if not _pin_within_district(
        lat,
        lon,
        district.get("centroid_lat"),
        district.get("centroid_lon"),
        district.get("area_sq_km"),
    ):
        return jsonify({
            "error": (
                "The pin is outside the selected district "
                f"({district.get('name_en')}). Please place the pin inside "
                "that district, or select the district the pin falls in."
            )
        }), 400

    # Duplicate prevention: same user + district + type within 24 hours
    since_24h = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
    dup = (
        svc.table("crowd_reports")
        .select("id")
        .eq("user_id", user["id"])
        .eq("district_id", district_id)
        .eq("report_type", report_type)
        .gte("created_at", since_24h)
        .limit(1)
        .execute()
    )
    if dup.data:
        return jsonify({"error": "Duplicate report: you already submitted this category for this district in the last 24 hours"}), 409

    # Optional photo validation & private upload
    photo_path = None
    if photo_file and photo_file.filename:
        mime = (photo_file.mimetype or "").lower()
        if mime not in ALLOWED_MIME_TYPES:
            return jsonify({"error": "Unsupported image type. Allowed: JPEG, PNG, WebP"}), 400
        raw_bytes = photo_file.read(MAX_PHOTO_BYTES + 1)
        if len(raw_bytes) > MAX_PHOTO_BYTES:
            return jsonify({"error": "Photo exceeds 5 MB limit"}), 400
        if _detect_image_mime(raw_bytes) != mime:
            return jsonify({"error": "Photo content does not match its image type"}), 400
        ext = ALLOWED_MIME_TYPES[mime]
        photo_path = f"{user['id']}/{uuid.uuid4()}.{ext}"
        svc.storage.from_("report-photos").upload(
            photo_path,
            raw_bytes,
            {"content-type": mime},
        )

    # Privacy: round public coordinates to ~1.1 km (2 decimal places)
    gen_lat = round(lat, 2)
    gen_lon = round(lon, 2)
    expires_at = (datetime.now(timezone.utc) + timedelta(days=14)).isoformat()

    congestion_level = str(data.get("congestion_level", "NONE")).strip().upper()
    if congestion_level not in {"NONE", "MODERATE", "SEVERE_STANDSTILL"}:
        congestion_level = "NONE"

    # Multi-sensor correlation: Check user observation and recent meteorological rainfall
    user_rain_obs = str(data.get("is_rain_event", "")).strip().lower() in ("true", "1", "yes")
    meteorological_rain = False
    try:
        latest_weather = (
            svc.table("daily_weather_metrics")
            .select("rainfall_mm")
            .eq("district_id", district_id)
            .order("recorded_date", desc=True)
            .limit(1)
            .execute()
        )
        if latest_weather.data and latest_weather.data[0].get("rainfall_mm") is not None:
            meteorological_rain = float(latest_weather.data[0]["rainfall_mm"]) >= 5.0
    except Exception:
        pass

    is_rain_event = user_rain_obs or meteorological_rain

    # Evaluate waterlogging & standstill anomaly priority:
    if (
        congestion_level == "SEVERE_STANDSTILL"
        or (congestion_level == "MODERATE" and is_rain_event)
        or (report_type == "WATERLOGGING" and is_rain_event)
    ):
        priority = "HIGH_WATERLOGGING_ALERT"
    else:
        priority = "STANDARD"

    try:
        inserted = (
            svc.table("crowd_reports")
            .insert({
                "user_id": user["id"], "district_id": district_id,
                "report_type": report_type, "latitude": lat, "longitude": lon,
                "location_geom": f"SRID=4326;POINT({lon} {lat})",
                "generalized_lat": gen_lat, "generalized_lon": gen_lon,
                "description": description, "photo_path": photo_path,
                "is_rain_event": is_rain_event, "congestion_level": congestion_level,
                "priority": priority, "status": "PENDING", "expires_at": expires_at,
            }).execute().data[0]
        )
    except Exception:
        if photo_path:
            try: svc.storage.from_("report-photos").remove([photo_path])
            except Exception: pass
        raise

    return jsonify({
        "report": {
            "id": inserted["id"],
            "district_id": inserted["district_id"],
            "report_type": inserted["report_type"],
            "latitude": inserted["generalized_lat"],
            "longitude": inserted["generalized_lon"],
            "is_rain_event": inserted.get("is_rain_event", is_rain_event),
            "congestion_level": inserted.get("congestion_level", congestion_level),
            "priority": inserted.get("priority", priority),
            "status": inserted["status"],
            "expires_at": inserted["expires_at"],
            "created_at": inserted["created_at"],
        },
        "message": "Report submitted and awaiting moderation.",
    }), 201


@reports_bp.route("/api/reports/<report_id>/vote", methods=["POST"])
@require_auth
@rate_limit(max_requests=30, window_seconds=3600, key_prefix="vote_report")
def vote_report(report_id: str):
    """Support or downvote an approved report (one vote per user per report)."""
    svc = get_service_client()
    user = g.current_user
    body = request.get_json(silent=True) or {}
    vote_val = body.get("vote", 1)
    if vote_val not in (1, -1):
        return jsonify({"error": "vote must be 1 or -1"}), 400

    try:
        uuid.UUID(str(report_id))
    except (ValueError, TypeError):
        return jsonify({"error": "Report not found"}), 404
    rep = svc.table("crowd_reports").select("id, status").eq("id", report_id).maybe_single().execute()
    if not rep or not rep.data or rep.data["status"] != "APPROVED":
        return jsonify({"error": "Report not found"}), 404

    existing = (
        svc.table("report_votes")
        .select("id")
        .eq("report_id", report_id)
        .eq("user_id", user["id"])
        .maybe_single()
        .execute()
    )
    if existing and existing.data:
        return jsonify({"error": "You have already voted on this report"}), 409

    svc.table("report_votes").insert({
        "report_id": report_id,
        "user_id": user["id"],
        "vote": vote_val,
    }).execute()

    votes = svc.table("report_votes").select("vote").eq("report_id", report_id).execute().data
    total = sum(int(v["vote"]) for v in votes)
    return jsonify({"report_id": report_id, "votes": total}), 201


@reports_bp.route("/api/reports/<report_id>/photo", methods=["GET"])
def get_report_photo(report_id: str):
    """Return a short-lived signed URL to signed-in users only.

    Phase 1 privacy gate: photos are never served anonymously, even for
    approved reports. Signed-in users may view approved report photos;
    pending/rejected photos stay owner/moderator/admin only.
    """
    if not get_optional_user():
        return jsonify({"error": "Authentication required"}), 401
    try:
        uuid.UUID(str(report_id))
    except (ValueError, TypeError):
        return jsonify({"error": "Photo not found"}), 404
    svc = get_service_client()
    user = get_optional_user()
    rep = (
        svc.table("crowd_reports")
        .select("id, user_id, status, photo_path")
        .eq("id", report_id)
        .maybe_single()
        .execute()
    )
    if not rep or not rep.data or not rep.data.get("photo_path"):
        return jsonify({"error": "Photo not found"}), 404

    row = rep.data
    is_owner = user and user["id"] == row["user_id"]
    is_mod = user and user.get("role") in ("moderator", "admin")
    if row["status"] != "APPROVED" and not is_owner and not is_mod:
        return jsonify({"error": "Photo not found"}), 404

    try:
        signed = svc.storage.from_("report-photos").create_signed_url(row["photo_path"], 120)
    except Exception as exc:
        return jsonify({"error": f"Photo could not be loaded: {exc}"}), 502
    url = (signed or {}).get("signedURL") or (signed or {}).get("signedUrl")
    if not url:
        # C15: previously signed_url: null was returned with HTTP 200 and
        # the frontend silently did nothing. Surface the failure.
        return jsonify({"error": "Photo could not be loaded. Please try again later."}), 502
    return jsonify({"signed_url": url, "expires_in": 120}), 200
