#!/usr/bin/env python3
"""Gate for the GitHub Actions backup ingestion run.

Production ingestion is cron-job.org at 07:00 Asia/Dhaka (primary).
GitHub Actions is only the backup: it runs at 08:00 Asia/Dhaka and must
NOT ingest again when the primary already succeeded, otherwise the same
day is ingested twice (duplicate logs and duplicate alert dispatch).

This script asks the public bulletin endpoint for the latest score date
and district coverage. It writes ``already_ingested=true`` to
$GITHUB_OUTPUT only when today's (Asia/Dhaka) scores already cover all
64 districts. Any other outcome -- stale date, partial coverage, API
unreachable, malformed payload -- writes ``already_ingested=false`` so
the backup run proceeds. Failing open is deliberate: a duplicate run is
recoverable, a silently missed day is not.

Stdlib only, so the workflow can run it before installing dependencies.
"""

import json
import os
import sys
import urllib.request
from datetime import datetime, timedelta, timezone

API_BASE = os.environ.get(
    "DENGUESENSE_API_BASE", "https://denguesense-api.onrender.com"
).rstrip("/")
DHAKA = timezone(timedelta(hours=6))
TOTAL_DISTRICTS = 64


def decide(payload, today_dhaka):
    """True only when payload proves today's full-coverage ingestion."""
    if not isinstance(payload, dict):
        return False
    if payload.get("latest_score_date") != today_dhaka.isoformat():
        return False
    try:
        covered = int(payload.get("districts_covered"))
    except (TypeError, ValueError):
        return False
    return covered >= TOTAL_DISTRICTS


def fetch_bulletin():
    request = urllib.request.Request(
        f"{API_BASE}/api/public/bulletin/latest",
        headers={"User-Agent": "denguesense-backup-gate"},
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.loads(response.read().decode("utf-8"))


def main() -> int:
    today_dhaka = datetime.now(DHAKA).date()
    try:
        payload = fetch_bulletin()
        already = decide(payload, today_dhaka)
        detail = (
            f"latest_score_date={payload.get('latest_score_date')} "
            f"districts_covered={payload.get('districts_covered')} "
            f"today_dhaka={today_dhaka.isoformat()}"
        )
    except Exception as exc:  # noqa: BLE001 - gate must fail open
        already = False
        detail = f"bulletin check failed ({exc}); backup ingestion will run"

    print(f"already_ingested={str(already).lower()} ({detail})")
    output_path = os.environ.get("GITHUB_OUTPUT")
    if output_path:
        with open(output_path, "a", encoding="utf-8") as handle:
            handle.write(f"already_ingested={str(already).lower()}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
