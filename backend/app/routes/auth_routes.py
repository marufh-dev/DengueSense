"""Authenticated user profile route and notification settings."""

import logging
from flask import Blueprint, g, jsonify, request
from app.auth import require_auth
from app.db import get_service_client
from app.notifications import send_email_message
from app.rate_limit import rate_limit

logger = logging.getLogger("denguesense.auth")
auth_bp = Blueprint("auth", __name__)
VALID_AVATARS = {
    "avatar-shield",
    "avatar-user",
    "avatar-compass",
    "avatar-activity",
    "avatar-zap",
    "avatar-award",
}
VALID_CHANNELS = {"email", "telegram"}


@auth_bp.route("/api/auth/me", methods=["GET"])
@require_auth
def me():
    user = g.current_user
    svc = get_service_client()
    
    # Query latest user subscription settings for email and telegram
    sub = (
        svc.table("alert_subscriptions")
        .select("email, telegram_chat_id, notification_channels, district_id")
        .eq("user_id", user["id"])
        .order("created_at", desc=True)
        .limit(1)
        .execute()
    )
    latest_sub = sub.data[0] if sub.data else {}

    # Query user profile and auth metadata
    try:
        user_auth = svc.auth.admin.get_user_by_id(user["id"])
        user_obj = getattr(user_auth, "user", user_auth)
        umeta = getattr(user_obj, "user_metadata", {}) or {}
    except Exception:
        umeta = {}

    prof = (
        svc.table("user_profiles")
        .select("id, display_name, role, preferred_district_id, avatar_id")
        .eq("id", user["id"])
        .maybe_single()
        .execute()
    )
    pdata = prof.data if prof and prof.data else {}

    avatar_id = pdata.get("avatar_id") or umeta.get("avatar_id") or "avatar-shield"
    display_name = pdata.get("display_name") or umeta.get("display_name") or user.get("display_name") or "Citizen"

    return jsonify({
        "id": user["id"],
        "email": user["email"],
        "role": pdata.get("role") or user.get("role") or "citizen",
        "display_name": display_name,
        "preferred_district_id": pdata.get("preferred_district_id"),
        "avatar_id": avatar_id,
        "preferred_email": latest_sub.get("email") or user["email"],
        "telegram_chat_id": latest_sub.get("telegram_chat_id") or "",
        "notification_channels": latest_sub.get("notification_channels") or ["email"],
    }), 200


@auth_bp.route("/api/auth/profile", methods=["PUT"])
@require_auth
def update_profile():
    user = g.current_user
    # C18: request.get_json() raises on a non-JSON body and Flask returned
    # 500. Use silent parsing and return 400 for a missing/invalid body.
    data = request.get_json(silent=True)
    if data is None or not isinstance(data, dict):
        return jsonify({"error": "Request body must be valid JSON"}), 400
    svc = get_service_client()

    display_name = str(data.get("display_name", "")).strip()[:100]
    avatar_id = str(data.get("avatar_id", "avatar-shield")).strip()
    if avatar_id not in VALID_AVATARS:
        avatar_id = "avatar-shield"
    preferred_district_id = data.get("preferred_district_id")
    preferred_email = str(data.get("preferred_email", "")).strip().lower() or user["email"]
    if "@" not in preferred_email or "." not in preferred_email.split("@")[-1]:
        return jsonify({"error": "Please provide a valid preferred email address"}), 400
    telegram_chat_id = str(data.get("telegram_chat_id", "")).strip()[:64]
    raw_channels = data.get("notification_channels")
    if not isinstance(raw_channels, list):
        raw_channels = ["email"]
    channels = [c for c in raw_channels if c in VALID_CHANNELS] or ["email"]

    # Persist avatar_id and display_name into Supabase Auth user_metadata
    try:
        svc.auth.admin.update_user_by_id(
            user["id"],
            {"user_metadata": {"display_name": display_name, "avatar_id": avatar_id}}
        )
    except Exception:
        pass

    # Update or insert user profile in Supabase database
    profile_payload = {
        "id": user["id"],
        "display_name": display_name,
        "preferred_district_id": preferred_district_id or None,
        "avatar_id": avatar_id,
    }
    svc.table("user_profiles").upsert(profile_payload, on_conflict="id").execute()

    # Sync alert subscriptions to ensure notifications arrive to preferred email & telegram
    existing_subs = (
        svc.table("alert_subscriptions")
        .select("id, district_id")
        .eq("user_id", user["id"])
        .execute()
    )
    if existing_subs.data:
        for s in existing_subs.data:
            svc.table("alert_subscriptions").update({
                "email": preferred_email,
                "telegram_chat_id": telegram_chat_id or None,
                "notification_channels": channels,
            }).eq("id", s["id"]).execute()
    else:
        # Create a subscription for the user's chosen district only.
        # C22: previously every new user without a preferred district was
        # silently subscribed to Pirojpur (hardcoded by name). No district
        # is assigned unless the user chose one.
        default_dist_id = preferred_district_id

        if default_dist_id:
            svc.table("alert_subscriptions").insert({
                "user_id": user["id"],
                "district_id": default_dist_id,
                "radius_km": 10,
                "notification_channels": channels,
                "email": preferred_email,
                "telegram_chat_id": telegram_chat_id or None,
                "is_active": True,
            }).execute()

    return jsonify({
        "status": "success",
        "message": "Profile and notification channels updated successfully",
        "profile": {
            "display_name": display_name,
            "avatar_id": avatar_id,
            "preferred_email": preferred_email,
            "telegram_chat_id": telegram_chat_id,
            "notification_channels": channels,
        }
    }), 200


@auth_bp.route("/api/auth/register", methods=["POST"])
@rate_limit(max_requests=15, window_seconds=3600, key_prefix="register")
def register():
    """Register a new user via Supabase Admin API (auto-confirmed, no 30/hr signup cap)."""
    data = request.get_json(silent=True) or {}
    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", "")).strip()
    display_name = str(data.get("display_name", "")).strip()[:100] or "Citizen"

    if not email or "@" not in email or "." not in email.split("@")[-1]:
        return jsonify({"error": "A valid email address is required"}), 400
    if len(password) < 8:
        return jsonify({"error": "Password must be at least 8 characters"}), 400

    svc = get_service_client()

    try:
        # Create user directly via Supabase Service Role with email pre-confirmed
        res = svc.auth.admin.create_user({
            "email": email,
            "password": password,
            "email_confirm": True,
            "user_metadata": {
                "display_name": display_name,
                "avatar_id": "avatar-shield",
            }
        })
        user_obj = getattr(res, "user", res)
        uid = getattr(user_obj, "id", None) or (res.get("id") if isinstance(res, dict) else None)

        # Upsert profile in user_profiles table
        if uid:
            svc.table("user_profiles").upsert({
                "id": uid,
                "display_name": display_name,
                "role": "citizen",
                "avatar_id": "avatar-shield",
            }, on_conflict="id").execute()

        # Send welcome email via our live Resend / SMTP gateway
        try:
            welcome_subject = "Welcome to DengueSense — Bangladesh Early Warning Platform"
            welcome_body = (
                f"Hello {display_name},\n\n"
                "Your DengueSense citizen account has been successfully created and verified!\n\n"
                "You can now:\n"
                "• Monitor daily meteorological dengue suitability (EDSI) across all 64 districts\n"
                "• Submit local waterlogging & mosquito breeding reports\n"
                "• Subscribe to district alert broadcasts via Email and Telegram\n\n"
                "Access the live platform anytime: https://denguesense-flax.vercel.app\n\n"
                "— National Dengue Telemetry Directorate"
            )
            send_email_message(email, welcome_subject, welcome_body)
        except Exception:
            pass

        return jsonify({
            "status": "success",
            "message": "Account created successfully! You can sign in immediately.",
            "user": {
                "id": str(uid) if uid else None,
                "email": email,
                "display_name": display_name,
            }
        }), 201
    except Exception as exc:
        err_msg = str(exc)
        if "registered" in err_msg.lower() or "unique constraint" in err_msg.lower() or "already exists" in err_msg.lower():
            return jsonify({"error": "An account with this email already exists. Please sign in."}), 409
        logger.exception("Registration error for %s: %s", email, exc)
        return jsonify({"error": "Could not create account. Please check your details and try again."}), 400

