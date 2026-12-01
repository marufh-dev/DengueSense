#!/usr/bin/env python3
"""Freshness watchdog for the daily ingestion pipeline (C1).

The daily ingestion workflow can fail silently: if a scheduled run never
starts (e.g. GitHub auto-disables the schedule, or the job dies before
writing an ingestion_logs row), /api/data-health simply shows the last
old successful log and every risk score goes stale with no signal.

This script is run by .github/workflows/stale-data-watchdog.yml every day
after the ingestion window. It checks the newest successful ingestion log
and the newest risk score; if either is stale it writes a failed
ingestion_logs row (job_name ``open_meteo_freshness_watchdog``) so the
staleness is visible in /api/data-health, and exits non-zero so the
workflow run itself shows as failed in the Actions tab.

Usage: python scripts/check_ingestion_freshness.py [--max-age-hours 36]
Requires SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY in the environment.
"""

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from app.db import get_service_client  # noqa: E402

MAX_AGE_HOURS_DEFAULT = 36


def _parse_dt(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def main() -> int:
    parser = argparse.ArgumentParser(description="Check ingestion freshness.")
    parser.add_argument("--max-age-hours", type=int, default=MAX_AGE_HOURS_DEFAULT)
    args = parser.parse_args()

    svc = get_service_client()
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=args.max_age_hours)
    problems: list[str] = []

    logs = (
        svc.table("ingestion_logs")
        .select("status, started_at, completed_at, job_name")
        .eq("status", "success")
        .order("started_at", desc=True)
        .limit(1)
        .execute()
        .data
        or []
    )
    latest_success = _parse_dt((logs[0].get("completed_at") or logs[0].get("started_at")) if logs else None)
    if latest_success is None:
        problems.append("no successful ingestion log found")
    elif latest_success < cutoff:
        problems.append(
            f"latest successful ingestion was {latest_success.isoformat()} "
            f"({(now - latest_success).total_seconds() / 3600:.1f}h ago)"
        )

    scores = (
        svc.table("daily_risk_scores")
        .select("score_date")
        .order("score_date", desc=True)
        .limit(1)
        .execute()
        .data
        or []
    )
    latest_score = scores[0]["score_date"] if scores else None
    if latest_score is None:
        problems.append("no risk scores found")
    elif datetime.fromisoformat(latest_score).date() < (now - timedelta(days=2)).date():
        problems.append(f"latest risk score date is {latest_score}")

    result = {
        "status": "fresh" if not problems else "stale",
        "latest_successful_ingestion": latest_success.isoformat() if latest_success else None,
        "latest_score_date": latest_score,
        "problems": problems,
    }
    print(json.dumps(result, indent=2))

    if problems:
        # Leave a visible failed row so /api/data-health shows the gap.
        try:
            svc.table("ingestion_logs").insert({
                "job_name": "open_meteo_freshness_watchdog",
                "status": "failed",
                "districts_updated": 0,
                "records_upserted": 0,
                "error_summary": "Stale data: " + "; ".join(problems),
                "completed_at": now.isoformat(),
            }).execute()
        except Exception as exc:  # noqa: BLE001 - watchdog must still exit 1
            print(f"Could not record watchdog failure log: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
