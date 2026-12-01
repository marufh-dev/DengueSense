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

_PAGE_SIZE = 1000
_MAX_PAGES = 10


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
            latest.setdefault(r["district_id"], r)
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
