"""Prospective forecast snapshot logging + scorecard (Phase 3.5).

Every successful daily ingestion locks that day's all-64 14-day EDSI
outlook into forecast_snapshots (896 rows). First write wins
(ignore-duplicates on the unique key) so a locked forecast can never
be overwritten — that immutability is the prospective proof. Only a
fresh Open-Meteo fetch generated today (Asia/Dhaka) may be locked;
stale cache is skipped, never locked.

Failure isolation: snapshot problems (table not created yet, upstream
down, insert error) are reported in the returned status dict and must
never fail ingestion.

The scorecard compares matured locked scores against the actual EDSI
stored for the target date. DGHS admission scoring comes later, when
admissions data for the target period exists.
"""

import logging
import math
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from app.config import Config
from app.forecast import compute_outlook, get_forecast_weather

logger = logging.getLogger(__name__)
DHAKA_TZ = ZoneInfo("Asia/Dhaka")
TABLE = "forecast_snapshots"
UNIQUE_KEY = "issued_date,district_id,target_date,model_version"
DISTRICT_FIELDS = "id, district_code, name_en, name_bn, division, centroid_lat, centroid_lon"
MIN_N_SPEARMAN = 10


def observed_rain_by_district(svc, district_ids, today: date) -> dict[str, dict[str, float]]:
    """Stored rainfall per district/date over the rolling window.

    Mirrors ingestion: 'current' instantaneous rows are excluded.
    Paginated past Supabase's 1000-row cap (64 x 29 = 1856 rows).
    """
    since = (today - timedelta(days=Config.RAINFALL_LAG_DAYS)).isoformat()
    rows: list[dict] = []
    page = 0
    while True:
        query = (
            svc.table("daily_weather_metrics")
            .select("district_id, recorded_date, observation_type, rainfall_mm")
            .gte("recorded_date", since)
            .lte("recorded_date", today.isoformat())
            .order("recorded_date", desc=True)
            .range(page * 1000, (page + 1) * 1000 - 1)
        )
        if district_ids is not None:
            query = query.in_("district_id", district_ids)
        batch = query.execute().data or []
        rows.extend(batch)
        if len(batch) < 1000:
            break
        page += 1
    by_district: dict[str, dict[str, float]] = {}
    for row in rows:
        if row.get("observation_type") == "current" or row.get("rainfall_mm") is None:
            continue
        by_district.setdefault(row["district_id"], {}).setdefault(
            row["recorded_date"], row["rainfall_mm"]
        )
    return by_district


def build_snapshot_rows(districts, weather, observed, issued_date: date) -> list[dict[str, Any]]:
    """Pure row construction: 64 districts x 14 horizons = 896 rows."""
    rows = []
    for district, loc_weather in zip(districts, weather):
        outlook = compute_outlook(
            observed.get(district["id"], {}), loc_weather["days"], issued_date
        )
        for day in outlook:
            rows.append({
                "issued_date": issued_date.isoformat(),
                "district_id": district["id"],
                "target_date": day["date"],
                "horizon_days": day["horizon_days"],
                "score": day["environmental_score"],
                "tier": day["risk_level"],
                "factor_contributions": day["factor_contributions"],
                "inputs": {
                    **day["inputs"],
                    "top_driver": day["top_driver"],
                    "observed_rain_days": day["observed_rain_days"],
                    "forecast_rain_days": day.get("forecast_rain_days"),
                    "missing_rain_days": day["missing_rain_days"],
                },
                "confidence": day["confidence"],
                "model_version": Config.MODEL_VERSION,
            })
    return rows


def lock_forecast_snapshots(svc, today: date | None = None) -> dict[str, Any]:
    """Lock today's outlook. Never raises; returns a status dict."""
    today = today or datetime.now(DHAKA_TZ).date()
    try:
        districts = (
            svc.table("districts").select(DISTRICT_FIELDS)
            .order("name_en").execute().data or []
        )
        if not districts:
            return {"status": "skipped", "reason": "no districts", "rows": 0}
        weather, stale = get_forecast_weather(
            [(d["centroid_lat"], d["centroid_lon"]) for d in districts], today
        )
        fetched_at = weather[0].get("fetched_at") if weather else None
        fetched_date = None
        if fetched_at:
            try:
                fetched_date = datetime.fromisoformat(fetched_at).astimezone(DHAKA_TZ).date()
            except ValueError:
                fetched_date = None
        if stale or fetched_date != today:
            reason = "stale forecast" if stale else f"forecast generated {fetched_date}, not today"
            logger.warning("Forecast snapshot skipped: %s", reason)
            return {"status": "skipped", "reason": reason, "rows": 0}
        observed = observed_rain_by_district(svc, None, today)
        rows = build_snapshot_rows(districts, weather, observed, today)
        inserted = 0
        for i in range(0, len(rows), 500):
            chunk = rows[i:i + 500]
            result = (
                svc.table(TABLE)
                .upsert(chunk, on_conflict=UNIQUE_KEY, ignore_duplicates=True)
                .execute()
            )
            inserted += len(result.data or [])
        status = {
            "status": "locked",
            "issued_date": today.isoformat(),
            "rows_submitted": len(rows),
            "rows_inserted": inserted,
            "rows_ignored_duplicate": len(rows) - inserted,
        }
        logger.info("Forecast snapshots: %s", status)
        return status
    except Exception as exc:  # table missing, upstream down, etc.
        logger.warning("Forecast snapshot locking failed (ingestion unaffected): %s", exc)
        return {"status": "failed", "reason": str(exc)[:300], "rows": 0}


def _ranks(values: list[float]) -> list[float]:
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        avg = (i + j) / 2 + 1
        for k in range(i, j + 1):
            ranks[order[k]] = avg
        i = j + 1
    return ranks


def spearman(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) < MIN_N_SPEARMAN:
        return None
    rx, ry = _ranks(xs), _ranks(ys)
    n = len(xs)
    mx, my = sum(rx) / n, sum(ry) / n
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    den = math.sqrt(sum((a - mx) ** 2 for a in rx) * sum((b - my) ** 2 for b in ry))
    if den == 0:
        return None
    return round(num / den, 4)


def compute_scorecard(snapshots: list[dict], actuals: dict[tuple[str, str], float],
                      today: date) -> dict[str, Any]:
    """Pure scorecard math over locked snapshots vs actual stored EDSI."""
    issued = sorted({s["issued_date"] for s in snapshots})
    gaps: list[str] = []
    if issued:
        first, last = date.fromisoformat(issued[0]), date.fromisoformat(issued[-1])
        present = set(issued)
        day = first
        while day <= last:
            if day.isoformat() not in present:
                gaps.append(day.isoformat())
            day += timedelta(days=1)
    by_horizon: dict[int, list[tuple[float, float]]] = {}
    for s in snapshots:
        if s.get("score") is None or s["target_date"] > today.isoformat():
            continue
        actual = actuals.get((s["district_id"], s["target_date"]))
        if actual is None:
            continue
        by_horizon.setdefault(s["horizon_days"], []).append((float(s["score"]), float(actual)))
    horizons = []
    all_pairs: list[tuple[float, float]] = []
    for horizon in sorted(by_horizon):
        pairs = by_horizon[horizon]
        all_pairs.extend(pairs)
        horizons.append({
            "horizon_days": horizon,
            "n": len(pairs),
            "mae": round(sum(abs(a - b) for a, b in pairs) / len(pairs), 2),
            "spearman": spearman([a for a, _ in pairs], [b for _, b in pairs]),
        })
    matured = len(all_pairs)
    return {
        "status": "ok" if snapshots else "not_started",
        "snapshots_count": len(snapshots),
        "issued_dates_count": len(issued),
        "first_issued_date": issued[0] if issued else None,
        "last_issued_date": issued[-1] if issued else None,
        "gap_count": len(gaps),
        "gaps": gaps[:31],
        "matured_pairs": matured,
        "overall": {
            "n": matured,
            "mae": round(sum(abs(a - b) for a, b in all_pairs) / matured, 2) if matured else None,
            "spearman": spearman([a for a, _ in all_pairs], [b for _, b in all_pairs]),
        },
        "by_horizon": horizons,
        "note": (
            "Locked outlook scores vs actual stored EDSI on the target date. "
            "DGHS admission scoring follows when admissions data for the "
            "target period is available."
        ),
    }


def _fetch_all(svc, table: str, fields: str, filters=None) -> list[dict]:
    rows: list[dict] = []
    page = 0
    while True:
        query = svc.table(table).select(fields)
        if filters:
            query = filters(query)
        batch = query.range(page * 1000, (page + 1) * 1000 - 1).execute().data or []
        rows.extend(batch)
        if len(batch) < 1000:
            break
        page += 1
    return rows


def get_scorecard(svc, today: date | None = None) -> dict[str, Any]:
    today = today or datetime.now(DHAKA_TZ).date()
    snapshots = _fetch_all(
        svc, TABLE, "issued_date, district_id, target_date, horizon_days, score, model_version"
    )
    actual_rows = _fetch_all(
        svc, "daily_risk_scores", "district_id, score_date, environmental_score",
        filters=lambda q: q.lte("score_date", today.isoformat()),
    )
    actuals = {
        (r["district_id"], r["score_date"]): r["environmental_score"]
        for r in actual_rows if r.get("environmental_score") is not None
    }
    card = compute_scorecard(snapshots, actuals, today)
    card["model_version"] = Config.MODEL_VERSION
    return card


def is_missing_table_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return TABLE in msg and any(
        token in msg for token in ("does not exist", "not found", "pgrst205", "42p01", "schema cache")
    )
