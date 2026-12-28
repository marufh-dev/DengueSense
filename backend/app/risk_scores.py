"""Helpers for reading the latest risk score per district.

PostgREST (Supabase) caps a single query at 1000 rows by default, so a
``.limit(200)`` / ``.limit(64)`` query ordered by ``score_date`` desc and
then de-duplicated in Python silently drops districts whose latest score
is older than the newest N rows (see C13/C14). These helpers paginate
through the scores newest-first and stop as soon as every known district
has a row, so the result is the true latest score per district.
"""

from __future__ import annotations

from typing import Any

from app.risk_engine import classify_risk_level

_PAGE_SIZE = 1000
_MAX_PAGES = 10


def normalize_risk_row(row: dict[str, Any] | None) -> dict[str, Any] | None:
    """Copy of a stored score row with the tier re-derived from the score.

    Audit fix (2026-12-28): rows written under older tier cutoffs can
    carry a ``risk_level`` that disagrees with the v1.2 tiers
    (60/70/95) for their ``environmental_score`` (e.g. 61.5 labelled
    HIGH). The score is the source of truth, so every API surface
    re-derives the label at read time instead of trusting the stored
    one. ``score_explanation.status`` is kept in sync when present.
    """
    if not row:
        return row
    normalized = dict(row)
    level = classify_risk_level(normalized.get("environmental_score"))
    normalized["risk_level"] = level
    explanation = normalized.get("score_explanation")
    if isinstance(explanation, dict) and "status" in explanation:
        normalized["score_explanation"] = {**explanation, "status": level}
    return normalized


def get_latest_risk_by_district(svc: Any) -> dict[str, dict[str, Any]]:
    """Return ``{district_id: latest daily_risk_scores row}`` for all districts."""
    district_ids = {
        d["id"]
        for d in (
            svc.table("districts").select("id").execute().data or []
        )
    }
    latest: dict[str, dict[str, Any]] = {}
    for page in range(_MAX_PAGES):
        rows = (
            svc.table("daily_risk_scores")
            .select(
                "district_id, score_date, environmental_score, "
                "community_signal_score, risk_level, model_version, "
                "score_explanation"
            )
            .order("score_date", desc=True)
            .range(page * _PAGE_SIZE, (page + 1) * _PAGE_SIZE - 1)
            .execute()
            .data
            or []
        )
        for r in rows:
            latest.setdefault(r["district_id"], normalize_risk_row(r))
        if not rows or len(rows) < _PAGE_SIZE:
            break
        if district_ids and district_ids <= set(latest):
            break
    return latest


def get_latest_score_date(svc: Any) -> str | None:
    """Return the newest ``score_date`` present in daily_risk_scores, or None."""
    rows = (
        svc.table("daily_risk_scores")
        .select("score_date")
        .order("score_date", desc=True)
        .limit(1)
        .execute()
        .data
        or []
    )
    return rows[0]["score_date"] if rows else None
