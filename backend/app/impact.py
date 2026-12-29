"""Phase 4 impact counters + weekly bulletin draft (aggregate-only).

Honesty rules (plan Phase 4): every number here is counted from real
rows in existing tables at request time. Nothing is estimated, seeded,
or rounded up. A counter whose source table is missing/empty reports
0 or null with a note — never an invented figure. No PII ever leaves
this module: subscriber user_ids are read only to count distinct
people and are discarded before returning.

The bulletin is a DRAFT for human approval. Nothing in this module
posts, sends, or schedules anything anywhere.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta
from typing import Any, Callable
from zoneinfo import ZoneInfo

from app.config import Config
from app.forecast import ForecastUnavailable, compute_outlook, get_forecast_weather
from app.forecast_snapshots import is_missing_table_error, observed_rain_by_district
from app.risk_scores import get_latest_risk_by_district, get_latest_score_date

logger = logging.getLogger(__name__)
DHAKA_TZ = ZoneInfo("Asia/Dhaka")
_PAGE = 1000
_MAX_PAGES = 10

# Held-out validation result, Phase 2 (validation/results.json,
# recalibration_recall test 2025-2026). Hard-coded because the backend
# deploy does not ship the validation data files; keep in sync with
# /validation if the model version changes.
VALIDATION = {
    "model_version": "v1.2-recall-calibrated",
    "test_period": "2025-2026",
    "outbreak_auc": 0.736,
    "recall_at_alert": 0.770,
    "precision_at_alert": 0.410,
    "source": "DGHS hospital admissions via Kaggle CC BY-SA 4.0 dataset; see /validation",
}

PREVENTION_ACTIONS = {
    "en": [
        "Empty or cover water containers, buckets, tyres and flower pots every week — Aedes mosquitoes breed in clean standing water.",
        "Use mosquito nets / repellent, especially in early morning and late afternoon.",
        "Seek medical care early for high fever; do not take NSAID painkillers (e.g. ibuprofen) without a doctor's advice.",
        "Report waterlogging or stagnant water in your area on DengueSense so neighbours can act.",
    ],
    "bn": [
        "প্রতি সপ্তাহে পানির পাত্র, বালতি, টায়ার ও ফুলের টব খালি করুন বা ঢেকে রাখুন — এডিস মশা পরিষ্কার জমে থাকা পানিতে বংশবৃদ্ধি করে।",
        "মশারি / মশা তাড়ানোর ক্রিম ব্যবহার করুন, বিশেষ করে ভোরে ও বিকেলে।",
        "তীব্র জ্বর হলে দ্রুত চিকিৎসা নিন; ডাক্তারের পরামর্শ ছাড়া NSAID ব্যথানাশক (যেমন আইবুপ্রোফেন) খাবেন না।",
        "আপনার এলাকার জলাবদ্ধতা বা জমে থাকা পানি DengueSense-এ রিপোর্ট করুন, যাতে প্রতিবেশীরা ব্যবস্থা নিতে পারে।",
    ],
}


def _paged(svc: Any, table: str, columns: str, filters: Callable[[Any], Any] | None = None) -> list[dict]:
    rows: list[dict] = []
    for page in range(_MAX_PAGES):
        query = svc.table(table).select(columns)
        if filters:
            query = filters(query)
        batch = query.range(page * _PAGE, (page + 1) * _PAGE - 1).execute().data or []
        rows.extend(batch)
        if len(batch) < _PAGE:
            break
    return rows


def _count(svc: Any, table: str, filters: Callable[[Any], Any] | None = None) -> int:
    query = svc.table(table).select("id", count="exact")
    if filters:
        query = filters(query)
    res = query.limit(1).execute()
    return res.count or 0


def _ingestion_stats(svc: Any, today: date) -> dict[str, Any]:
    """Days live + consecutive-day streak from successful ingestion logs.

    Falls back to the first stored score date when no success logs
    exist. Dates are Asia/Dhaka calendar days.
    """
    logs = _paged(
        svc, "ingestion_logs", "status, completed_at",
        lambda q: q.eq("status", "success"),
    )
    success_dates: set[date] = set()
    for row in logs:
        raw = row.get("completed_at")
        if not raw:
            continue
        try:
            dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        except ValueError:
            continue
        success_dates.add(dt.astimezone(DHAKA_TZ).date())

    if not success_dates:
        first_score = None
        rows = (
            svc.table("daily_risk_scores").select("score_date")
            .order("score_date", desc=False).limit(1).execute().data or []
        )
        if rows:
            first_score = rows[0]["score_date"]
        days_live = None
        if first_score:
            days_live = (today - date.fromisoformat(str(first_score)[:10])).days + 1
        return {
            "days_live": days_live,
            "ingestion_success_days": 0,
            "ingestion_streak_days": 0,
            "first_ingestion_date": first_score,
            "latest_ingestion_date": get_latest_score_date(svc),
            "basis": "first stored score date (no successful ingestion logs found)",
        }

    latest = max(success_dates)
    streak = 0
    cursor = latest
    while cursor in success_dates:
        streak += 1
        cursor -= timedelta(days=1)
    first = min(success_dates)
    return {
        "days_live": (today - first).days + 1,
        "ingestion_success_days": len(success_dates),
        "ingestion_streak_days": streak,
        "first_ingestion_date": first.isoformat(),
        "latest_ingestion_date": latest.isoformat(),
        "basis": "successful daily ingestion logs (Asia/Dhaka dates)",
    }


def get_impact_counters(svc: Any, today: date | None = None) -> dict[str, Any]:
    """Aggregate-only public impact counters. No PII in the result."""
    today = today or datetime.now(DHAKA_TZ).date()
    notes: list[str] = []

    districts_total = _count(svc, "districts")
    latest_date = get_latest_score_date(svc)
    districts_count = 0
    if latest_date:
        scored_rows = _paged(
            svc, "daily_risk_scores", "district_id, environmental_score",
            lambda q: q.eq("score_date", latest_date),
        )
        districts_count = len({r["district_id"] for r in scored_rows if r.get("district_id") and r.get("environmental_score") is not None})

    # Distinct active subscribers; user_ids counted then discarded.
    sub_rows = _paged(
        svc, "alert_subscriptions", "user_id, district_id",
        lambda q: q.eq("is_active", True),
    )
    alert_subscribers = len({r["user_id"] for r in sub_rows if r.get("user_id")})
    alert_subscriptions = len(sub_rows)
    subscriber_districts = len({r["district_id"] for r in sub_rows if r.get("district_id")})

    # Delivered alerts are recorded in notification_history with
    # status='sent' only when genuinely delivered (notifications.py C8).
    alerts_delivered = _count(
        svc, "notification_history", lambda q: q.eq("status", "sent")
    )

    approved_rows = _paged(
        svc, "crowd_reports", "district_id",
        lambda q: q.eq("status", "APPROVED"),
    )
    verified_reports = len(approved_rows)
    report_districts = len({r["district_id"] for r in approved_rows if r.get("district_id")})

    try:
        forecasts_locked = _count(svc, "forecast_snapshots")
    except Exception as exc:
        if is_missing_table_error(exc):
            forecasts_locked = 0
            notes.append("forecast snapshot logging table not created yet")
        else:
            raise

    ingestion = _ingestion_stats(svc, today)

    return {
        "generated_at": datetime.now(DHAKA_TZ).isoformat(),
        "model_version": Config.MODEL_VERSION,
        "districts_covered": districts_count,
        "districts_total": districts_total,
        "latest_score_date": latest_date,
        "alert_subscribers": alert_subscribers,
        "alert_subscriptions": alert_subscriptions,
        "subscriber_districts": subscriber_districts,
        "alerts_delivered": alerts_delivered,
        "verified_reports": verified_reports,
        "districts_with_verified_reports": report_districts,
        "forecasts_locked": forecasts_locked,
        **ingestion,
        "notes": notes,
        "honesty": (
            "All counters are live counts from system records at request "
            "time. Zero means zero — no estimates or seeded numbers."
        ),
    }


def _risers(
    svc: Any, districts: list[dict], latest_risk: dict, today: date
) -> tuple[list[dict], list[dict], str | None]:
    """(risers, outlook, note) over the next 14 days, forecast engine.

    ``risers`` holds ONLY positive day-14 deltas (empty when
    suitability is falling everywhere); ``outlook`` is the top-5 by
    delta regardless of sign, so the bulletin text can still report a
    falling outlook honestly instead of claiming it is unavailable.
    """
    try:
        weather, _stale = get_forecast_weather(
            [(d["centroid_lat"], d["centroid_lon"]) for d in districts], today
        )
    except ForecastUnavailable:
        return [], [], "14-day outlook temporarily unavailable (upstream weather)"
    observed = observed_rain_by_district(svc, None, today)
    items = []
    for district, loc_weather in zip(districts, weather):
        outlook = compute_outlook(observed.get(district["id"], {}), loc_weather["days"], today)
        scored = [o for o in outlook if o["environmental_score"] is not None]
        current = (latest_risk.get(district["id"]) or {}).get("environmental_score")
        # Exact horizon-14 only: never label an earlier day's score day14.
        day14 = next((o for o in scored if o.get("horizon_days") == 14), None)
        if day14 is None or current is None:
            continue
        peak = max(scored, key=lambda o: o["environmental_score"])
        items.append({
            "district_id": district["id"],
            "name_en": district["name_en"],
            "name_bn": district.get("name_bn"),
            "division": district.get("division"),
            "current_score": current,
            "day14_score": day14["environmental_score"],
            "day14_risk_level": day14["risk_level"],
            "delta_14d": round(day14["environmental_score"] - current, 2),
            "peak_score": peak["environmental_score"],
            "peak_date": peak["date"],
        })
    items.sort(key=lambda i: i["delta_14d"], reverse=True)
    outlook = items[:5]
    return [i for i in outlook if i["delta_14d"] > 0], outlook, None


def _scores_on(svc: Any, score_date: str) -> dict[str, float]:
    rows = _paged(
        svc, "daily_risk_scores", "district_id, environmental_score",
        lambda q: q.eq("score_date", score_date),
    )
    return {
        r["district_id"]: r["environmental_score"]
        for r in rows if r.get("environmental_score") is not None
    }


def build_bulletin(svc: Any, today: date | None = None) -> dict[str, Any]:
    """Weekly bulletin DRAFT (Bangla + English) from real data only.

    Human approval is required before posting anywhere; this function
    never publishes. Missing inputs degrade to explicit notes.
    """
    today = today or datetime.now(DHAKA_TZ).date()
    districts = (
        svc.table("districts")
        .select("id, name_en, name_bn, division, centroid_lat, centroid_lon")
        .order("name_en").execute().data or []
    )
    by_id = {d["id"]: d for d in districts}
    latest_risk = get_latest_risk_by_district(svc)
    latest_date = get_latest_score_date(svc)

    ranked = sorted(
        (
            (did, row) for did, row in latest_risk.items()
            if row.get("environmental_score") is not None and did in by_id
        ),
        key=lambda kv: kv[1]["environmental_score"], reverse=True,
    )
    top5 = [{
        "district_id": did,
        "name_en": by_id[did]["name_en"],
        "name_bn": by_id[did].get("name_bn"),
        "division": by_id[did].get("division"),
        "score": row["environmental_score"],
        "risk_level": row["risk_level"],
        "score_date": row.get("score_date"),
    } for did, row in ranked[:5]]

    tier_counts = {"LOW": 0, "MODERATE": 0, "HIGH": 0, "CRITICAL": 0, "NO DATA": 0}
    for d in districts:
        row = latest_risk.get(d["id"])
        level = row["risk_level"] if row else "NO DATA"
        tier_counts[level] = tier_counts.get(level, 0) + 1

    # Change vs 7 days before the latest score date, if history exists.
    change_note = None
    week_ago_date = None
    if latest_date:
        target = date.fromisoformat(str(latest_date)[:10]) - timedelta(days=7)
        week_ago = _scores_on(svc, target.isoformat())
        if week_ago:
            week_ago_date = target.isoformat()
            for item in top5:
                prev = week_ago.get(item["district_id"])
                item["score_7d_ago"] = prev
                item["change_7d"] = (
                    round(item["score"] - prev, 2) if prev is not None else None
                )
        else:
            change_note = f"no stored scores for {target.isoformat()} (7 days before latest)"
    else:
        change_note = "no stored scores yet"

    risers, outlook_14d, riser_note = _risers(svc, districts, latest_risk, today)
    impact = get_impact_counters(svc, today)

    bulletin = {
        "status": "draft",
        "requires_human_approval": True,
        "generated_at": datetime.now(DHAKA_TZ).isoformat(),
        "date": today.isoformat(),
        "latest_score_date": latest_date,
        "week_ago_date": week_ago_date,
        "model_version": Config.MODEL_VERSION,
        "districts_covered": len({did for did,row in latest_risk.items() if did in by_id and row.get("environmental_score") is not None and str(row.get("score_date"))[:10]==str(latest_date)[:10]}),
        "districts_total": len(districts),
        "tier_counts": tier_counts,
        "top5_risk_districts": top5,
        "biggest_risers_14d": risers,
        "outlook_14d": outlook_14d,
        "prevention_actions": PREVENTION_ACTIONS,
        "validation": VALIDATION,
        "impact": {
            k: impact[k] for k in (
                "alert_subscribers", "alerts_delivered", "verified_reports",
                "districts_with_verified_reports", "forecasts_locked",
                "days_live", "ingestion_streak_days",
            )
        },
        "notes": [n for n in (change_note, riser_note) if n],
        "disclaimer": (
            "EDSI is weather-based environmental suitability for dengue, "
            "backtested against DGHS hospital admissions — not a forecast "
            "of confirmed cases."
        ),
    }
    bulletin["text_en"] = _render_text(bulletin, "en")
    bulletin["text_bn"] = _render_text(bulletin, "bn")
    return bulletin


def _fmt_change(item: dict, bn: bool = False) -> str:
    change = item.get("change_7d")
    if change is None:
        return ""
    sign = "+" if change > 0 else ""
    if bn:
        return f" (৭ দিন আগের তুলনায় {sign}{change})"
    return f" ({sign}{change} vs 7 days ago)"


def _render_text(b: dict, lang: str) -> str:
    bn = lang == "bn"
    lines: list[str] = []
    if bn:
        lines.append(f"🦟 DengueSense সাপ্তাহিক বুলেটিন — {b['date']}")
        lines.append(
            f"সারা দেশে {b['districts_covered']} জেলার পরিবেশগত ডেঙ্গু উপযোগিতা (EDSI) "
            f"হালনাগাদ হয়েছে ({b['latest_score_date'] or '—'})।"
        )
        lines.append("")
        lines.append("সর্বোচ্চ উপযোগিতার ৫ জেলা:")
    else:
        lines.append(f"🦟 DengueSense Weekly Bulletin — {b['date']}")
        lines.append(
            f"Environmental dengue suitability (EDSI) updated for "
            f"{b['districts_covered']} districts ({b['latest_score_date'] or '—'})."
        )
        lines.append("")
        lines.append("Top 5 highest-suitability districts:")
    for i, item in enumerate(b["top5_risk_districts"], 1):
        name = item["name_bn"] if bn and item.get("name_bn") else item["name_en"]
        lines.append(
            f"{i}. {name} — {item['score']}/100 ({item['risk_level']}){_fmt_change(item, bn)}"
        )
    if not b["top5_risk_districts"]:
        lines.append("—" if not bn else "এখনো কোনো তথ্য নেই।")

    lines.append("")
    _outlook = b.get("outlook_14d")
    if _outlook is None:
        _outlook = b["biggest_risers_14d"]
    _deltas = [(i.get("delta_14d") or 0) for i in _outlook]
    if _deltas and all(d > 0 for d in _deltas):
        heading = ("আগামী ১৪ দিনে সবচেয়ে বেশি বাড়তে পারে:" if bn
                   else "Biggest risers over the next 14 days:")
    elif _deltas and all(d < 0 for d in _deltas):
        heading = ("আগামী ১৪ দিনের আউটলুক (উপযোগিতা কমছে):" if bn
                   else "14-day outlook (suitability falling):")
    else:  # empty, mixed, or flat — neutral, never claim a direction
        heading = "আগামী ১৪ দিনের আউটলুক:" if bn else "14-day outlook:"
    lines.append(heading)
    if _outlook:
        for item in _outlook:
            name = item["name_bn"] if bn and item.get("name_bn") else item["name_en"]
            peak = (
                f"(সর্বোচ্চ {item['peak_score']}, {item['peak_date']})" if bn
                else f"(peak {item['peak_score']} on {item['peak_date']})"
            )
            lines.append(
                f"• {name}: {item['current_score']} → {item['day14_score']} {peak}"
            )
    else:
        lines.append("Outlook unavailable this week." if not bn
                     else "এই সপ্তাহে আউটলুক পাওয়া যাচ্ছে না।")

    lines.append("")
    lines.append("এই সপ্তাহে যা করবেন:" if bn else "What to do this week:")
    for action in b["prevention_actions"][lang]:
        lines.append(f"• {action}")

    v = b["validation"]
    lines.append("")
    if bn:
        lines.append(
            f"যাচাইকরণ: DGHS হাসপাতাল ভর্তির বিপরীতে {v['test_period']} পরীক্ষায় "
            f"প্রাদুর্ভাব শনাক্তে AUC {v['outbreak_auc']} (বিস্তারিত: /validation)। "
            "EDSI পরিবেশগত উপযোগিতার সূচক — নিশ্চিত রোগীর পূর্বাভাস নয়।"
        )
        lines.append("লাইভ ম্যাপ ও জেলার তথ্য: denguesense-flax.vercel.app/summary")
    else:
        lines.append(
            f"Validation: outbreak-detection AUC {v['outbreak_auc']} on "
            f"{v['test_period']} held-out DGHS hospital admissions "
            "(details: /validation). EDSI is environmental suitability — "
            "not a forecast of confirmed cases."
        )
        lines.append("Live map and district data: denguesense-flax.vercel.app/summary")
    return "\n".join(lines)
